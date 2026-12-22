"""IRIS V2 NearLink (Press Play) - protokol HID.

Dibangun dari reverse-engineering protokol resmi (report ID 0x0B, 64 byte).
Semua komunikasi diserialisasi lewat satu worker thread supaya tidak rebutan
device dengan notifikasi async dari mouse.
"""
from __future__ import annotations

import json
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

try:
    import hid  # hidapi
except Exception as exc:  # pragma: no cover
    hid = None
    _HID_ERR = exc

import irislog
import macro as mc

VID = 0x363C
PIDS = (0xEC06, 0xEC05)      # dongle 2.4G, kabel
USAGE_PAGE = 0xFFA0
USAGE = 0x02
REPORT_ID = 0x0B
REPORT_LEN = 64

# CMD
CMD_NOTIFY = 0x12
CMD_INFO = 0x13
CMD_GET_SLEEP = 0x14
CMD_GET_BUTTONS = 0x15
CMD_SET_BUTTONS = 0x16
CMD_GET_CONFIG = 0x17
CMD_SET_CONFIG = 0x18
CMD_GET_DPI = 0x19
CMD_SET_DPI = 0x1A
CMD_SET_MACRO = 0x20
CMD_SET_MACRO_INFO = 0x21
CMD_SET_COMBO = 0x22
CMD_SET_RGB = 0x28
CMD_FACTORY_RESET = 0x30
CMD_DFU = 0xEF

RATES = {1: 1000, 2: 500, 4: 250, 8: 125}
RATES_INV = {v: k for k, v in RATES.items()}
DPI_MIN, DPI_MAX, DPI_STEP = 50, 26000, 50

BUTTON_NAMES = ["Kiri", "Tengah", "Kanan", "Mundur", "Maju", "Tombol DPI"]

# Label panjang untuk UI: nomor, nama, fungsi asli, dan peringatan.
# Dipakai agar tidak salah pilih tombol saat memasang macro.
BUTTON_INFO = [
    (0, "Kiri", "klik kiri / pilih / tembak",
     "Boleh dipakai macro, TAPI pindahkan dulu klik kiri ke tombol lain — "
     "kalau tidak, mouse tidak punya tombol klik sama sekali."),
    (1, "Tengah", "klik tengah / scroll ditekan",
     "Aman untuk macro, tapi scroll-click jadi hilang."),
    (2, "Kanan", "klik kanan / menu konteks",
     "Aman untuk macro, tapi klik kanan jadi hilang."),
    (3, "Mundur", "tombol samping belakang (Back)",
     "Paling aman untuk macro."),
    (4, "Maju", "tombol samping depan (Forward)",
     "Paling aman untuk macro."),
    (5, "Tombol DPI", "ganti tingkat DPI di bawah scroll",
     "Aman, tapi kamu kehilangan cara cepat ganti DPI."),
]

BUTTON_LABEL = {i: f"{i+1}. {n} — {f}" for i, n, f, _ in BUTTON_INFO}
BUTTON_WARN = {i: w for i, _, _, w in BUTTON_INFO}

KEY_TYPES = {
    0: "Nonaktif",
    1: "Tombol mouse",
    2: "Tombol keyboard",
    3: "Multimedia",
    4: "Macro",
    5: "Fungsi DPI",
    6: "Kombinasi tombol",
}
MOUSE_BTN = {1: "Kiri", 2: "Kanan", 4: "Tengah", 8: "Mundur", 16: "Maju"}

# Label panjang untuk TARGET fungsi tombol (bukan tombol fisiknya). Dipakai
# dropdown di halaman Tombol.
#
# Dulu label dropdown dibuat dengan f"{v} ({k})" dan pemetaan baliknya juga
# f"{v} ({k})" -> v, sehingga yang tersimpan adalah NAMA ("Maju"), bukan kode
# (16). Akibatnya write_buttons() meledak di int("Maju") dan apply_draft
# memanggil reload(), jadi draf pengguna (termasuk macro) kelihatan hilang.
# Sekarang label dan pemetaan baliknya lahir dari SATU daftar ini, supaya
# keduanya tidak bisa berbeda lagi.
MOUSE_FN_INFO = [
    (1, "Kiri", "klik kiri"),
    (2, "Kanan", "klik kanan"),
    (4, "Tengah", "klik tengah / scroll ditekan"),
    (8, "Mundur", "tombol samping belakang (Back)"),
    (16, "Maju", "tombol samping depan (Forward)"),
]
MOUSE_FN_LABEL = {code: f"{name} — {desc}" for code, name, desc in MOUSE_FN_INFO}
MOUSE_FN_CODE = {f"{name} — {desc}": code for code, name, desc in MOUSE_FN_INFO}

# Nilai dari UI resmi (performance.item6):
#   effect 1=Konstan, 2=Napas, 3=Aliran cahaya
#   speed  1=Min, 3=Medium, 5=Max
#   bright 16=Min, 128=Medium, 255=Max
RGB_EFFECTS = {0: "Mati", 1: "Konstan", 2: "Napas", 3: "Aliran cahaya"}
RGB_EFFECTS_INV = {v: k for k, v in RGB_EFFECTS.items()}
RGB_SPEEDS = {"Lambat": 1, "Sedang": 3, "Cepat": 5}
RGB_BRIGHT = {"Redup": 16, "Sedang": 128, "Terang": 255}


class HIDError(RuntimeError):
    pass


def dpi_encode(dpi: int) -> tuple[int, int, int]:
    key = max(1, min(1023, int(dpi) // DPI_STEP - 1))
    lo = key & 0xFF
    hi = (key >> 8) & 0x03
    ex = (hi << 6) | (hi << 2)
    return lo, lo, ex


def dpi_decode(xdpi: int, ydpi: int, ex: int) -> int:
    key = ((ex >> 6) << 8) | xdpi
    return (key + 1) * DPI_STEP


def _ver(lo: int, hi: int) -> str:
    return f"{hi}.{(lo >> 4) & 0xF}.{lo & 0xF}"


@dataclass
class Info:
    mode_wireless: bool = True
    fw_dongle: str = "-"
    fw_mouse: str = "-"
    cid: int = 0
    mid: int = 0
    charging: bool = False
    battery: int = -1
    wireless_connected: bool = False
    profile: int = 0
    raw: bytes = b""


@dataclass
class DpiSlot:
    dpi: int = 800
    rgb: tuple[int, int, int] = (255, 255, 255)


@dataclass
class Config:
    rate_wireless: int = 1
    rate_usb: int = 1
    max_dpi: int = 5
    cur_dpi: int = 0
    lod: int = 1
    debounce: int = 0
    motion_sync: int = 0
    linear_correction: int = 0
    ripple: int = 0
    power_saving: int = 0
    sleep: int = 2
    rgb_effect: int = 0
    rgb_brightness: int = 128
    rgb_speed: int = 128
    raw: bytearray = field(default_factory=bytearray)


class IrisV2:
    """Koneksi ke mouse; semua I/O jalan di thread sendiri."""

    def __init__(self, on_notify: Optional[Callable[[str, dict], None]] = None):
        self._q: "queue.Queue" = queue.Queue()
        self._thr: Optional[threading.Thread] = None
        self._dev = None
        self._alive = False
        self._lock = threading.Lock()
        self._pending: dict[int, list] = {}
        self._path = None
        self._last_tx = 0.0
        self._pending_cmd: Optional[int] = None
        self._pending_box: Optional[list] = None
        self._pending_ev: Optional[threading.Event] = None
        self.on_notify = on_notify or (lambda kind, data: None)
        self.connected = False
        self.info = Info()
        self.config = Config()
        self._rgb: Optional[tuple[int, int, int]] = None
        self.dpi: list[DpiSlot] = []
        self.buttons: list[list[int]] = []
        self.last_error: str = ""

    # ---------- discovery ----------
    @staticmethod
    def scan() -> list[dict]:
        if hid is None:
            raise HIDError(f"hidapi tidak tersedia: {_HID_ERR}")
        found = []
        for pid in PIDS:
            for d in hid.enumerate(VID, pid):
                if d.get("usage_page") == USAGE_PAGE and d.get("usage") == USAGE:
                    found.append(d)
        return found

    # ---------- lifecycle ----------
    def open(self) -> None:
        devs = self.scan()
        if not devs:
            raise HIDError("Mouse IRIS V2 tidak ditemukan. Pastikan dongle/kabel terpasang.")
        d = devs[0]
        dev = hid.device()
        dev.open_path(d["path"])
        dev.set_nonblocking(0)
        self._dev = dev
        self._path = d["path"]
        self.connected = True
        self._alive = True
        self._thr = threading.Thread(target=self._worker, name="iris-hid", daemon=True)
        self._thr.start()
        self.refresh_all()
        irislog.log(f"terhubung PID=0x{d['product_id']:04X} path={self._path!r}")

    def close(self, join: bool = True) -> None:
        self._alive = False
        if join and self._thr and self._thr.is_alive():
            self._thr.join(timeout=1.5)
        self._thr = None
        dev, self._dev = self._dev, None
        self.connected = False
        if dev is not None:
            try:
                dev.close()
            except Exception:
                pass

    # ---------- worker ----------
    def _worker(self):
        """Satu-satunya pembaca device.

        Penting: perintah TIDAK pernah dikirim ulang di sini. Kalau satu
        perintah dikirim dua kali, balasan pertama menjadi "telat" dan terbaca
        sebagai balasan perintah berikutnya (semua perintah macro memakai CMD
        yang sama), sehingga satu penolakan asli berubah menjadi kegagalan
        berantai yang menyesatkan. Pengulangan ditangani pemanggil lewat
        _send_write(), yang mengosongkan antrean lebih dulu.
        """
        while self._alive:
            cmd, payload, want_reply, ev, box = None, b"", False, None, None
            drain = False
            try:
                item = self._q.get(timeout=0.02)
            except queue.Empty:
                item = None
            if item is not None:
                if len(item) == 6:
                    cmd, payload, want_reply, ev, box, drain = item
                else:
                    cmd, payload, want_reply, ev, box = item
                if drain:
                    # buang semua balasan yang tertinggal, lalu lapor selesai
                    dropped = 0
                    while True:
                        try:
                            r = self._dev.read(REPORT_LEN, timeout_ms=15)
                        except Exception:  # noqa: BLE001
                            break
                        if not r:
                            break
                        dropped += 1
                    if box is not None:
                        box.extend([b""] * dropped)
                    if ev is not None:
                        ev.set()
                    continue
                try:
                    self._write(cmd, payload)
                except Exception as exc:  # noqa: BLE001
                    self.last_error = str(exc)
                    if ev is not None:
                        ev.set()
                    continue
                if not want_reply:
                    if ev is not None:
                        ev.set()
                    continue
            # baca apa pun yang masuk (balasan / notifikasi)
            try:
                r = self._dev.read(REPORT_LEN, timeout_ms=60)
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
                irislog.log(f"koneksi HID terputus: {exc}")
                self._alive = False
                break
            if not r:
                continue
            r = bytes(r)
            rcmd = r[1]
            if rcmd == CMD_NOTIFY and len(r) > 4:
                self._handle_notify(r)
                continue
            if self._pending_cmd is not None and rcmd == self._pending_cmd:
                box = self._pending_box
                ev = self._pending_ev
                self._pending_cmd = None
                self._pending_box = None
                self._pending_ev = None
                if box is not None:
                    box.append(r)
                if ev is not None:
                    ev.set()
                continue
            # balasan tak terduga → simpan sebagai notifikasi
            if rcmd != 0:
                self.on_notify("raw", {"report": r.hex()})

    MIN_GAP = 0.045  # firmware 1.0.13 butuh jeda antar perintah

    def _write(self, cmd: int, payload: bytes):
        gap = time.time() - self._last_tx
        if gap < self.MIN_GAP:
            time.sleep(self.MIN_GAP - gap)
        buf = bytes([REPORT_ID, cmd]) + payload
        buf += b"\x00" * (REPORT_LEN - len(buf))
        self._dev.write(buf)
        self._last_tx = time.time()

    def flush_pending(self, wait: float = 0.12) -> int:
        """Buang balasan yang belum terbaca.

        WAJIB lewat worker thread. Membaca device langsung dari thread pemanggil
        membuat dua pembaca bersaing: balasan untuk perintah yang sedang
        ditunggu bisa "dicuri" di sini lalu dibuang, sehingga perintah yang
        sebenarnya berhasil terlihat gagal (0xff palsu).
        """
        if not self.connected:
            return 0
        ev, box = threading.Event(), []
        self._q.put((None, b"", False, ev, box, True))   # None = hanya drain
        ev.wait(wait)
        return len(box)

    def _request(self, cmd: int, payload: bytes = b"", timeout: float = 0.8,
                 retries: int = 0) -> Optional[bytes]:
        """Kirim satu perintah dan tunggu balasannya (satu kirim saja).

        Pengulangan TIDAK dilakukan di sini: perintah yang dikirim dua kali
        meninggalkan balasan pertama di antrean, dan karena banyak perintah
        memakai CMD yang sama balasan itu terbaca sebagai balasan perintah
        berikutnya. Pengulangan ada di _send_write(), yang membersihkan
        antrean lebih dulu.
        """
        if not self.connected:
            raise HIDError("Belum terhubung ke mouse.")
        last = None
        for _ in range(retries + 1):
            ev, box = threading.Event(), []
            self._pending_cmd = cmd
            self._pending_box = box
            self._pending_ev = ev
            self._q.put((cmd, payload, True, ev, box))
            if ev.wait(timeout):
                return box[0] if box else None
            # tidak ada balasan: batalkan pendaftaran supaya balasan telat
            # tidak dianggap milik perintah berikutnya
            self._pending_cmd = None
            self._pending_box = None
            self._pending_ev = None
            last = None
            time.sleep(0.1)
        return last

    # ---------- notify ----------
    def _handle_notify(self, r: bytes):
        sub, val = r[3], r[4]
        if sub == 0xC1:      # perubahan DPI
            self.config.cur_dpi = val
            self.on_notify("dpi", {"index": val})
        elif sub == 0xC4:    # baterai
            self.info.battery = val
            self.info.charging = (not r[5]) and bool(r[6])
            self.on_notify("battery", {"power": val, "charging": self.info.charging})
        elif sub == 0xC2:    # report rate
            self.config.rate_wireless = r[4]
            self.config.rate_usb = r[5]
            self.on_notify("rate", {"wireless": r[4], "usb": r[5]})
        elif sub == 0xC6:
            self.on_notify("sleep", {"sleep": r[5] >= 2})
        elif sub == 0xC7:
            self.on_notify("reset", {})
        else:
            self.on_notify("raw", {"report": r.hex()})

    # ---------- queries ----------
    def refresh_all(self):
        self.read_info()
        self.read_buttons()
        self.read_config()
        self.read_dpi()

    def read_info(self) -> Info:
        r = self._request(CMD_INFO, b"\x00\x00")
        if not r or len(r) < 24:
            raise HIDError("Gagal membaca info perangkat (tidak ada balasan).")
        e = r[1:]
        i = Info()
        i.mode_wireless = e[3] in (0, 1, 4, 5)
        i.fw_dongle = _ver(e[10], e[11])
        i.fw_mouse = _ver(e[12], e[13])
        i.cid = e[14]
        i.mid = e[15]
        i.charging = bool(e[16])
        i.battery = e[17]
        i.wireless_connected = e[19] == 1
        i.profile = e[20]
        i.raw = r
        self.info = i
        return i

    def read_buttons(self) -> list[list[int]]:
        r = self._request(CMD_GET_BUTTONS, b"\x00\x00")
        if not r or len(r) < 22:
            raise HIDError("Gagal membaca mapping tombol.")
        data = r[4:22]
        self.buttons = [list(data[i * 3:i * 3 + 3]) for i in range(6)]
        return self.buttons

    def read_config(self) -> Config:
        r = self._request(CMD_GET_CONFIG, b"\x00\x00")
        if not r or len(r) < 34:
            raise HIDError("Gagal membaca konfigurasi.")
        raw = bytearray(r[4:4 + 31])
        c = Config(raw=raw)
        c.rate_wireless = raw[0]
        c.rate_usb = raw[1]
        c.max_dpi = max(1, raw[2])
        c.cur_dpi = raw[3]
        c.lod = raw[6]
        c.debounce = raw[7]
        c.motion_sync = raw[8]
        c.linear_correction = raw[10]
        c.ripple = raw[11]
        c.power_saving = raw[15]
        c.sleep = raw[25]
        # Offset 27/28/29 pada balasan 0x17 TIDAK bisa dipakai: nilainya bergeser
        # tiap pembacaan di firmware 1.0.13, jadi state lampu tidak bisa dibaca
        # balik dari perangkat. _rgb hanya diisi dari balasan CMD 0x28 (saat
        # aplikasi menulis), dan tetap None sebelum itu. c.rgb_effect sengaja
        # tidak diisi dari raw[27] supaya UI tidak menampilkan nilai palsu.
        self.config = c
        return c

    def read_dpi(self) -> list[DpiSlot]:
        r = self._request(CMD_GET_DPI, b"\x00\x00")
        if not r or len(r) < 40:
            raise HIDError("Gagal membaca konfigurasi DPI.")
        buf = bytearray(r[4:])
        self._dpi_raw = buf
        slots = []
        for i in range(6):
            o = i * 6
            if o + 6 > len(buf):
                break
            slots.append(DpiSlot(dpi_decode(buf[o], buf[o + 1], buf[o + 2]),
                                 (buf[o + 3], buf[o + 4], buf[o + 5])))
        self.dpi = slots
        return slots

    # ---------- writes ----------
    def _send_write(self, cmd: int, payload: bytes, label: str,
                    attempts: int = 4, flush: bool = True) -> bytes:
        """Kirim perintah tulis dan pastikan dibalas.

        Urutan per percobaan: kosongkan antrean balasan → kirim sekali → baca.
        Mengosongkan dulu penting karena firmware 1.0.13 kadang membalas
        terlambat; balasan telat itu akan terbaca sebagai balasan perintah
        berikutnya kalau tidak dibuang (semua perintah macro memakai CMD 0x20).
        Sekaligus menangani kasus "sebelumnya baru membaca": perintah pertama
        kadang bisu dan perlu satu percobaan lagi.
        """
        last = None
        for i in range(attempts):
            if flush:
                self.flush_pending()
            r = self._request(cmd, payload)
            if r is not None:
                if i:
                    irislog.log(f"tulis {label}: berhasil pada percobaan {i + 1}/{attempts}")
                return r
            last = i
            irislog.log(f"tulis {label}: tidak ada balasan (percobaan {i + 1}/{attempts})")
            time.sleep(0.18 * (i + 1))
        irislog.log(f"tulis {label}: GAGAL setelah {attempts} percobaan")
        raise HIDError(f"Mouse tidak membalas saat {label} (setelah {attempts} percobaan).")

    def _read_back(self, fn, attempts: int = 3, label: str = "membaca ulang"):
        """Baca ulang setelah menulis, dengan percobaan ulang.

        Membaca aman diulang (tidak mengubah perangkat), dan firmware 1.0.13
        kadang tidak membalas pembacaan tepat setelah penulisan. Tanpa retry,
        tulisan yang BERHASIL dilaporkan sebagai "Gagal menerapkan" hanya
        karena pembacaan baliknya kebetulan bisu.
        """
        last = None
        for i in range(attempts):
            try:
                return fn()
            except HIDError as exc:
                last = exc
                irislog.log(f"{label}: gagal pada percobaan {i + 1}/{attempts}: {exc}")
                self.flush_pending(0.2)
                time.sleep(0.15 * (i + 1))
        raise HIDError(f"Data tersimpan, tetapi {label} gagal: {last}")

    def write_dpi(self, slots: list[DpiSlot]) -> None:
        """Kirim 6 slot (6 byte/slot: x, y, ex, R, G, B). Payload 48 byte."""
        buf = bytearray(getattr(self, "_dpi_raw", bytearray(60)))
        if len(buf) < 48:
            buf.extend(b"\x00" * (48 - len(buf)))
        for i, s in enumerate(slots[:6]):
            x, y, ex = dpi_encode(s.dpi)
            o = i * 6
            buf[o:o + 3] = bytes([x, y, ex])
            buf[o + 3:o + 6] = bytes(s.rgb)
        self._send_write(CMD_SET_DPI, bytes([48]) + bytes(buf[:48]), "menyimpan DPI")
        time.sleep(0.12)
        self._read_back(self.read_dpi, label="membaca ulang DPI")

    def write_config(self, **changes) -> None:
        c = self.config
        raw = bytearray(c.raw)
        if len(raw) < 31:
            raw.extend(b"\x00" * (31 - len(raw)))
        m = {
            "rate_wireless": (0, "rate_wireless"),
            "rate_usb": (1, "rate_usb"),
            "max_dpi": (2, "max_dpi"),
            "cur_dpi": (3, "cur_dpi"),
            "lod": (6, "lod"),
            "debounce": (7, "debounce"),
            "motion_sync": (8, "motion_sync"),
            "linear_correction": (10, "linear_correction"),
            "ripple": (11, "ripple"),
            "power_saving": (15, "power_saving"),
            "sleep": (25, "sleep"),
        }
        for k, v in changes.items():
            if k in m:
                off = m[k][0]
                raw[off] = int(v) & 0xFF
                setattr(c, m[k][1], int(v))
        # Offset 27/28/29 tidak boleh diambil dari buffer hasil baca (isinya bisa
        # sampah / nilai di luar rentang). Pakai state lampu terakhir yang valid;
        # kalau belum ada, biarkan nilai buffer apa adanya agar LED tak berubah.
        if self._rgb is not None:
            eff, br, sp = self._rgb
            raw[27], raw[28], raw[29] = eff & 0xFF, br & 0xFF, sp & 0xFF
        self._send_write(CMD_SET_CONFIG, bytes([31]) + bytes(raw[:31]), "menyimpan konfigurasi")
        time.sleep(0.12)
        self._read_back(self.read_config, label="membaca ulang konfigurasi")

    @property
    def rgb(self) -> tuple[int, int, int] | None:
        """State lampu terakhir yang diketahui, atau None kalau belum pernah
        ditulis aplikasi ini (perangkat tidak menyediakan cara membacanya)."""
        return self._rgb

    def write_rgb(self, effect: int, brightness: int, speed: int) -> None:
        """Format resmi: payload [3, effect, brightness, speed] pada CMD 0x28.

        Balasan berisi state yang benar-benar diterapkan:
        b[4]=3, b[5]=effect, b[6]=brightness, b[7]=speed.
        """
        eff = max(0, min(255, int(effect)))
        br = max(0, min(255, int(brightness)))
        sp = max(0, min(255, int(speed)))
        r = self._send_write(CMD_SET_RGB, bytes([3, eff, br, sp]), "mengubah lampu")
        if len(r) >= 8 and r[2] == 0x00:
            self._rgb = (r[5], r[6], r[7])
        else:
            self._rgb = (eff, br, sp)
        time.sleep(0.12)
        try:
            self._read_back(self.read_config, label="membaca ulang konfigurasi")
        except HIDError:
            # Lampu SUDAH tertulis (balasan 0x28 yang menentukan). Konfigurasi
            # lain tidak berubah di sini, jadi jangan batalkan hasil tulisan
            # hanya karena pembacaan balik gagal.
            return
        self.config.rgb_effect, self.config.rgb_brightness, self.config.rgb_speed = self._rgb

    def write_buttons(self, buttons: list[list[int]]) -> None:
        flat = []
        for b in buttons[:6]:
            # Jangan pernah sampai ke perangkat dengan nilai bukan angka: satu
            # mapping rusak bisa mematikan klik kiri dan mouse jadi tidak bisa
            # dipakai untuk memperbaikinya. Lebih baik gagal di sini dengan
            # pesan jelas daripada meledak di tengah urutan tulis.
            try:
                flat.extend([int(b[0]), int(b[1]), int(b[2])])
            except (TypeError, ValueError, IndexError):
                raise HIDError(
                    f"mapping tombol tidak valid: {list(b)!r} — batal ditulis, "
                    "mouse tidak diubah.") from None
        self._send_write(CMD_SET_BUTTONS, bytes([18]) + bytes(flat), "menyimpan mapping tombol")
        time.sleep(0.12)
        self._read_back(self.read_buttons, label="membaca ulang mapping tombol")

    def factory_reset(self) -> None:
        self._request(CMD_FACTORY_RESET, bytes([1, 0xFF]), timeout=2.0)
        time.sleep(0.6)
        self.refresh_all()

    # ---------- profile ----------
    def _parse_profile_macros(self, data: dict) -> list:
        """Ambil daftar macro dari profil, atau ValueError kalau ada yang rusak."""
        return mc.parse_profile_macros(data)

    def snapshot(self) -> dict:
        skip = ("raw", "rgb_effect", "rgb_brightness", "rgb_speed")
        return {
            "device": "IRIS V2 NearLink",
            "config": {k: v for k, v in self.config.__dict__.items() if k not in skip},
            "rgb": list(self._rgb) if self._rgb else None,
            "dpi": [{"dpi": s.dpi, "rgb": list(s.rgb)} for s in self.dpi],
            "buttons": self.buttons,
        }

    def apply_profile(self, data: dict) -> None:
        # 0) Isi macro DULU. Mapping tombol menunjuk nomor slot, jadi slot harus
        #    sudah berisi sebelum tombolnya dipetakan — sama urutannya dengan
        #    apply_draft(). Profil lama (tanpa kunci "macros") lewat begitu saja.
        #
        #    Validasi semua definisi sebelum satu byte pun dikirim: kalau blok
        #    ketiga ditolak firmware, blok 1-2 sudah terlanjur menimpa isi slot
        #    lama dan pengguna kehilangan macro tanpa peringatan.
        macros = self._parse_profile_macros(data)
        for m in macros:
            mc.write_macro(self, m)

        dpi = [DpiSlot(d["dpi"], tuple(d["rgb"])) for d in data.get("dpi", [])]
        if dpi:
            # jumlah tingkat aktif harus diset dulu, kalau tidak slot di atasnya
            # tersimpan tetapi tidak bisa dipakai tombol DPI
            if len(dpi) > 0 and self.config.max_dpi != len(dpi):
                self.write_config(max_dpi=len(dpi))
            self.write_dpi(dpi)
        cfg = {k: v for k, v in data.get("config", {}).items() if k != "raw"}
        if cfg:
            self.write_config(**cfg)
        if data.get("buttons"):
            self.write_buttons(data["buttons"])
        if data.get("rgb"):
            self.write_rgb(*data["rgb"])
