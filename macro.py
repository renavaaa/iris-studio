"""Macro: model data + simpan ke mouse (CMD 0x20) + pemetaan pemicu.

SEMUA encoding di bawah disalin ulang dari Hub web resmi
(hub.pressplayid.com, `useDevices-Clm_MV-U.js`) — BUKAN dari aplikasi
Electron lama, yang memakai protokol berbeda generasi.

  CMD 0x20  payload = [slot, block, stepCount, ...steps]
      step  = [state, code, param, delayLo, delayHi]
              state 1 = tekan, 2 = lepas
              delay  = uint16 LITTLE-endian, satuan ms (0..65535)
              param  = 4 tombol mouse, 8 modifier, 0 tombol biasa
      maks 10 langkah per blok; blok berikutnya menampung sisa.
      stepCount = 0 mengosongkan blok, tetapi Hub TIDAK memakainya.

  Pemicu pada tombol: mapping type 6 "kombinasi"
      [6, slot, loop]
      loop 1   = sekali jalan lalu berhenti,
           250 = jalan hanya selama tombol ditahan,
           251 = ulang terus, tekan tombol itu lagi untuk berhenti,
           252 = ulang terus sampai tombol mana pun ditekan,
           2..249 = n kali.

  Versi lama IRIS Studio memakai delay BIG-endian dan 250 sebagai "sekali".
  Keduanya salah: 10 ms terbaca 2560 ms, dan 250 = HOLD (berhenti begitu
  tombol dilepas). Itu sebabnya macro tersimpan dengan status 0 tetapi
  tidak pernah terlihat berjalan.

  Catatan penting: MOUSE TIDAK BISA MEMBACA BALIK ISI MACRO. Tidak ada perintah
  get untuk macro (0x1F tidak dibalas; 0x21 bukan pembaca). Isi macro hanya
  hidup di aplikasi ini dan di file profil. Karena itu aplikasi selalu menulis
  ulang isi slot dari definisi lokal sebelum memetakan tombol.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------- key tables
# HID usage id untuk tombol keyboard. Buffer yang dikirim ke mouse = [hi, lo].
KEY_USAGE = {
    "A": 0x04, "B": 0x05, "C": 0x06, "D": 0x07, "E": 0x08, "F": 0x09,
    "G": 0x0A, "H": 0x0B, "I": 0x0C, "J": 0x0D, "K": 0x0E, "L": 0x0F,
    "M": 0x10, "N": 0x11, "O": 0x12, "P": 0x13, "Q": 0x14, "R": 0x15,
    "S": 0x16, "T": 0x17, "U": 0x18, "V": 0x19, "W": 0x1A, "X": 0x1B,
    "Y": 0x1C, "Z": 0x1D,
    "1": 0x1E, "2": 0x1F, "3": 0x20, "4": 0x21, "5": 0x22, "6": 0x23,
    "7": 0x24, "8": 0x25, "9": 0x26, "0": 0x27,
    "Enter": 0x28, "Esc": 0x29, "Backspace": 0x2A, "Tab": 0x2B, "Space": 0x2C,
    "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30, "\\": 0x31, ";": 0x33,
    "'": 0x34, "`": 0x35, ",": 0x36, ".": 0x37, "/": 0x38, "CapsLock": 0x39,
    "F1": 0x3A, "F2": 0x3B, "F3": 0x3C, "F4": 0x3D, "F5": 0x3E, "F6": 0x3F,
    "F7": 0x40, "F8": 0x41, "F9": 0x42, "F10": 0x43, "F11": 0x44, "F12": 0x45,
    "Delete": 0x4C, "Home": 0x4A, "End": 0x4D, "PageUp": 0x4B, "PageDown": 0x4E,
    "Right": 0x4F, "Left": 0x50, "Down": 0x51, "Up": 0x52,
    "LeftCtrl": 0xE0, "LeftShift": 0xE1, "LeftAlt": 0xE2, "LeftWin": 0xE3,
    "RightCtrl": 0xE4, "RightShift": 0xE5, "RightAlt": 0xE6, "RightWin": 0xE7,
}

# tombol mouse di dalam macro: pakai kode bitmask yang sama dengan mapping tombol
MOUSE_IN_MACRO = {"Mouse Kiri": 1, "Mouse Kanan": 2, "Mouse Tengah": 4,
                  "Mouse Mundur": 8, "Mouse Maju": 16}

# karakter yang butuh Shift, dipetakan ke tombol dasarnya
SHIFT_CHARS = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6",
               "&": "7", "*": "8", "(": "9", ")": "0", "_": "-", "+": "=",
               "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'", "<": ",",
               ">": ".", "?": "/", "~": "`"}

# Nilai loop dari Hub resmi (useDevices-Clm_MV-U.js, `Rg`):
#   1   = ONCE            -> sekali jalan lalu berhenti
#   250 = HOLD            -> macro hanya jalan selama tombol ditahan
#   251 = UNTIL_SAME_KEY  -> ulang terus sampai tombol yang sama ditekan lagi
#   252 = UNTIL_ANY_KEY   -> ulang terus sampai tombol mana pun ditekan
#
# Versi lama memakai 250 sebagai "sekali jalan". Itu keliru: 250 = HOLD,
# jadi macro berhenti begitu tombol dilepas dan terlihat seperti tidak jalan.
LOOP_ONCE = 1            # sekali jalan lalu berhenti
LOOP_HOLD = 250          # jalan hanya selama tombol ditahan
LOOP_TOGGLE = 251        # ulang terus sampai tombol ini ditekan lagi
LOOP_UNTIL_ANY = 252     # ulang terus sampai tombol mana pun ditekan

LOOP_LABELS = {"ulang": LOOP_ONCE, "tahan": LOOP_HOLD, "toggle": LOOP_TOGGLE}
LOOP_FROM_VALUE = {v: k for k, v in LOOP_LABELS.items()}

# Teks pendek untuk kolom ringkasan. Sengaja TIDAK memakai kalimat panjang:
# label "info" di halaman Macro ikut menentukan lebar kolom kanan, dan kalimat
# panjang membuat halaman meminta 728 px (batas di jendela 920x620 hanya 662).
# Penjelasan lengkapnya ada di baris keterangan bawah combobox Pengulangan.
LOOP_TEXT = {
    "ulang": "sekali jalan",
    "tahan": "selama ditahan",
    "toggle": "ulang terus",
}

# nama lama di library.json -> nama baru.
LOOP_ALIAS = {"sekali": "ulang"}


def normal_loop(name: str) -> str:
    """Samakan nama loop lama/baru. "tahan" lama dipetakan ke "toggle" karena
    252 tidak jalan di perangkat ini — pengguna tidak boleh dapat macro diam."""
    return LOOP_ALIAS.get(name, name)


# Pilihan yang dilihat pengguna di combobox: (label, nilai internal, penjelasan).
# Label sengaja pendek supaya kolom kanan halaman Macro tetap muat di jendela
# minimum 920x620; penjelasan panjangnya ditampilkan sebagai baris keterangan di
# bawah combobox, bukan di dalam dropdown (dropdown selebar 36 karakter membuat
# halaman meminta 728 px > 662 px dan uji layout gagal).
LOOP_CHOICES = [
    ("sekali", "ulang", "Menekan tombol menjalankan macro satu putaran, lalu berhenti sendiri. "
                        "Paling aman, dan ini yang dipakai kalau ragu."),
    ("selama ditahan", "tahan", "Macro berjalan hanya selama tombol ditahan, dan berhenti saat dilepas. "
                               "Cocok untuk macro yang ingin kamu kendalikan dengan lama menekan."),
    ("ulang terus", "toggle", "Macro diulang terus sampai tombol yang sama ditekan lagi. "
                               "Hati-hati: kalau tombolnya tidak ditekan lagi, macro jalan terus."),
    ("3x", "3", "Menekan tombol menjalankan macro 3 putaran, lalu berhenti."),
    ("5x", "5", "Menekan tombol menjalankan macro 5 putaran, lalu berhenti."),
    ("10x", "10", "Menekan tombol menjalankan macro 10 putaran, lalu berhenti."),
]
_LOOP_BY_LABEL = {label: val for label, val, _ in LOOP_CHOICES}
_LOOP_LABEL = {val: label for label, val, _ in LOOP_CHOICES}
_LOOP_HINT = {val: hint for _, val, hint in LOOP_CHOICES}


def loop_hint(name: str) -> str:
    """Penjelasan satu baris untuk pilihan pengulangan."""
    return _LOOP_HINT.get(normal_loop(name), _LOOP_HINT["ulang"])


def loop_label(name: str) -> str:
    """Nama internal -> label combobox."""
    name = normal_loop(name)
    if name in _LOOP_LABEL:
        return _LOOP_LABEL[name]
    try:
        n = int(name)
        return f"{n}x"
    except (TypeError, ValueError):
        return _LOOP_LABEL["ulang"]


def loop_from_label(label: str) -> str:
    """Label combobox -> nama internal. Label tak dikenal = satu putaran."""
    if label in _LOOP_BY_LABEL:
        return _LOOP_BY_LABEL[label]
    label = label.strip()
    if label.endswith("x") and label[:-1].isdigit():
        return str(max(1, min(249, int(label[:-1]))))
    return "ulang"

# Batas dari Hub resmi (capabilities IRIS v2):
#   macro:{slots:8, maxEvents:70, maxDelay:65535}
# Hub memecah langkah per 10 (`fg`: r%10==0 -> blok baru), dan nomor blok
# adalah r/10, jadi 70 event = 7 blok.
#
# Versi lama memakai 6 langkah/blok dan 4 blok (24 langkah). Angka 6 itu
# berasal dari percobaan yang gagal: firmware menolak karena encoding
# langkahnya salah, bukan karena jumlahnya. 10 langkah/blok diterima.
MAX_STEPS_PER_BLOCK = 10
MAX_BLOCKS = 7            # 70 event / 10 per blok
MAX_SLOTS = 8


def encode_key(name: str) -> Optional[tuple]:
    """Nama tombol -> (code, param).

    Encoding ini disalin dari Hub web resmi (hub.pressplayid.com,
    useDevices-Clm_MV-U.js, fungsi `ug`):

        param 4 = tombol mouse   (code = bitmask 1/2/4/8/16)
        param 8 = modifier       (code = HID usage 0xE0..0xE7)
        param 0 = tombol biasa   (code = HID usage)

    Sengaja mengembalikan tuple, bukan 2 byte buffer: `param` adalah field
    tersendiri, bukan bagian dari kode tombol.
    """
    if name in KEY_USAGE:
        usage = KEY_USAGE[name]
        return (usage, 8 if 0xE0 <= usage <= 0xE7 else 0)
    if name in MOUSE_IN_MACRO:
        return (MOUSE_IN_MACRO[name], 4)
    return None


def decode_key(code: int, param: int = 0) -> str:
    """(code, param) -> nama tombol yang bisa dibaca manusia."""
    if param == 4:
        for name, bit in MOUSE_IN_MACRO.items():
            if bit == code:
                return name
        return f"mouse 0x{code:02x}"
    for name, usage in KEY_USAGE.items():
        if usage == code and (usage <= 0xE7):
            return name
    return f"usage 0x{code:02x}"


# ---------------------------------------------------------------- model
@dataclass
class Action:
    key: str = "A"          # nama tombol dari KEY_USAGE / "Mouse Kiri" dsb.
    state: str = "down"     # "down" | "up" | "delay"
    delay: int = 20         # ms setelah aksi ini

    def to_step(self) -> Optional[bytes]:
        if self.state == "delay":
            return None     # delay murni digabung ke delay aksi sebelumnya
        enc = encode_key(self.key)
        if enc is None:
            return None
        code, param = enc
        d = max(0, min(65535, int(self.delay)))
        # delay LITTLE-endian: Hub resmi menulis [lo, hi] (fungsi `cg`).
        # Versi lama menulis big-endian, sehingga 10 ms terbaca 2560 ms.
        return bytes([1 if self.state == "down" else 2,
                      code & 0xFF, param & 0xFF, d & 0xFF, (d >> 8) & 0xFF])

    def describe(self) -> str:
        if self.state == "delay":
            return f"tunggu {self.delay} ms"
        arrow = "↓" if self.state == "down" else "↑"
        return f"{arrow} {self.key}  ({self.delay} ms)"


@dataclass
class Macro:
    name: str = "Macro baru"
    slot: int = 1
    loop: str = "ulang"           # ulang | toggle | angka "3"
    actions: list[Action] = field(default_factory=list)

    # ---- loop ----
    def loop_value(self) -> int:
        name = normal_loop(self.loop)
        if name in LOOP_LABELS:
            return LOOP_LABELS[name]
        try:
            n = int(name)
        except (TypeError, ValueError):
            return LOOP_ONCE
        return max(1, min(249, n))

    def loop_text(self) -> str:
        v = self.loop_value()
        text = LOOP_FROM_VALUE.get(v, f"{v}x")
        return LOOP_TEXT.get(text, text)

    # ---- steps ----
    def steps(self) -> list[bytes]:
        """Daftar step 5-byte, dengan 'delay' murni dilebur ke step sebelumnya."""
        out: list[list[int]] = []
        carry = 0
        for a in self.actions:
            if a.state == "delay":
                carry += max(0, int(a.delay))
                if out:
                    # delay little-endian: lo di byte 3, hi di byte 4
                    total = (out[-1][4] << 8 | out[-1][3]) + carry
                    total = min(65535, total)
                    out[-1][3] = total & 0xFF
                    out[-1][4] = (total >> 8) & 0xFF
                    carry = 0
                continue
            step = a.to_step()
            if step is None:
                continue
            s = list(step)
            if carry:
                total = min(65535, (s[4] << 8 | s[3]) + carry)
                s[3], s[4] = total & 0xFF, (total >> 8) & 0xFF
                carry = 0
            out.append(s)
        return [bytes(s) for s in out]

    def blocks(self) -> list[bytes]:
        """Payload CMD 0x20 per blok, SUDAH termasuk byte LEN di depan.

        Format wire perangkat (diverifikasi dari balasan mentah 0x13/0x15/0x17/0x19):

            [report id] [CMD] [LEN] [payload...]

        `_write()` hanya menempelkan report id + CMD, jadi byte LEN harus
        disediakan pemanggil lewat payload[0] — persis seperti write_config
        yang mengirim bytes([31]) + raw.

        Versi lama lupa ini untuk macro: payload[0] berisi nomor slot, sehingga
        firmware membaca LEN = 1 dan macro tersimpan kosong (status 0).
        """
        steps = self.steps()
        if not steps:
            # blok kosong: LEN = 3 (slot, block, count=0)
            return [bytes([3, self.slot, 0, 0])]
        chunks = [steps[i:i + MAX_STEPS_PER_BLOCK]
                  for i in range(0, len(steps), MAX_STEPS_PER_BLOCK)][:MAX_BLOCKS]
        out = []
        for idx, chunk in enumerate(chunks):
            body = bytes([self.slot, idx, len(chunk)]) + b"".join(chunk)
            out.append(bytes([len(body)]) + body)
        return out

    # ---- serialisasi ----
    def to_json(self) -> dict:
        return {"name": self.name, "slot": self.slot, "loop": self.loop,
                "actions": [{"key": a.key, "state": a.state, "delay": a.delay}
                            for a in self.actions]}

    @classmethod
    def from_json(cls, d: dict) -> "Macro":
        acts = []
        for a in d.get("actions", []):
            if not isinstance(a, dict):
                continue
            acts.append(Action(str(a.get("key", "A")),
                               str(a.get("state", "down")),
                               int(a.get("delay", 20) or 0)))
        return cls(str(d.get("name", "Macro")), int(d.get("slot", 1) or 1),
                   normal_loop(str(d.get("loop", "ulang"))), acts)

    def summary(self) -> str:
        n = len(self.steps())
        cap = MAX_STEPS_PER_BLOCK * MAX_BLOCKS
        extra = f" (dipotong ke {cap})" if n > cap else ""
        text = f"{n} langkah · {self.loop_text()}{extra}"
        # jeda di akhir tidak punya langkah untuk ditempeli, jadi diabaikan
        if self.actions and self.actions[-1].state == "delay":
            text += " · jeda terakhir diabaikan"
        return text

    def pending_delay(self) -> int:
        tail = 0
        for a in reversed(self.actions):
            if a.state != "delay":
                break
            tail += max(0, int(a.delay))
        return tail


# ---------------------------------------------------------------- helper
def quick_macro(text: str, name: str = "") -> Macro:
    """Macro ketik teks: tiap karakter ditulis turun lalu naik, jeda kecil."""
    acts: list[Action] = []
    for ch in text:
        up = ch.upper()
        if up not in KEY_USAGE:
            continue
        shift_needed = ch.isalpha() and ch.isupper()
        if shift_needed:
            acts.append(Action("LeftShift", "down", 5))
        acts.append(Action(up, "down", 5))
        acts.append(Action(up, "up", 5))
        if shift_needed:
            acts.append(Action("LeftShift", "up", 10))
    if text and text[-1].isspace():
        acts.append(Action("Space", "down", 20))
        acts.append(Action("Space", "up", 20))
    return Macro(name or f"Ketik: {text[:20]}", 1, "ulang", acts)


def macro_status_ok(reply) -> bool:
    """Balasan CMD 0x20: [report, cmd, len, status, ...] — status 0 = sukses."""
    return bool(reply) and len(reply) > 3 and reply[3] == 0


def write_macro(mouse, macro: Macro) -> None:
    """Tulis seluruh isi macro ke slot-nya di mouse.

    Urutan disalin dari Hub resmi (`writeMacro` -> `fg` -> `_sendMacroChunk`):

      1. pecah langkah per 10, kirim tiap blok lewat CMD 0x20,
      2. tunggu 100 ms,
      3. baru petakan tombol pemicu ke slot ini.

    PENTING: Hub TIDAK PERNAH mengosongkan blok lebih dulu. Versi lama
    mengirim "kosongkan blok" (count=0) + jeda 450 ms sebelum tiap blok, dan
    itu justru membuat firmware menyimpan jumlah langkah yang salah — macro
    tersimpan (status 0) tetapi tidak pernah lengkap saat dipicu.
    """
    blocks = macro.blocks()

    for i, payload in enumerate(blocks):
        r = mouse._send_write(0x20, payload, f"menulis macro blok {i}",
                              attempts=3, flush=True)
        if not macro_status_ok(r):
            raise RuntimeError(
                f"firmware menolak blok macro {i} (status 0x{r[3]:02x})"
                if r else f"tidak ada balasan untuk blok macro {i}")

    # Hub memberi jeda 100 ms setelah blok terakhir sebelum memetakan tombol,
    # supaya firmware selesai menyimpan isi slot.
    time.sleep(0.10)


def trigger_mapping(macro: Macro) -> list[int]:
    """[6, slot, loop] untuk mapping tombol."""
    return [6, macro.slot, macro.loop_value()]


def parse_profile_macros(data: dict) -> list[Macro]:
    """Daftar macro yang dibawa sebuah profil, atau ValueError kalau ada yang rusak.

    Dijalankan SEBELUM satu byte pun ditulis: kalau blok ketiga ditolak firmware,
    blok 1-2 sudah terlanjur menimpa isi slot lama dan macro pengguna hilang
    tanpa peringatan. Profil tanpa kunci "macros" menghasilkan daftar kosong —
    profil versi lama tetap bisa dipakai.

    Urutan penulisan juga bergantung pada ini: isi slot ditulis lebih dulu,
    baru mapping tombol yang menunjuk nomor slot.
    """
    raw = data.get("macros")
    if not raw:
        return []
    if not isinstance(raw, list):
        raise ValueError('kunci "macros" pada profil bukan daftar')
    out: list[Macro] = []
    seen_slots: set[int] = set()
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"macro #{i + 1} pada profil bukan objek JSON")
        try:
            m = Macro.from_json(item)
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError(f"macro #{i + 1} pada profil rusak: {exc}") from None
        if not 1 <= int(m.slot) <= MAX_SLOTS:
            raise ValueError(f"macro “{m.name}” memakai slot {m.slot}; mouse hanya "
                             f"punya slot 1–{MAX_SLOTS}")
        if m.slot in seen_slots:
            raise ValueError(f"dua macro memperebutkan slot {m.slot} di profil ini")
        seen_slots.add(m.slot)
        steps = m.steps()
        if not steps:
            # Langkah kosong dikirim sebagai count=0, yang berarti "kosongkan
            # blok" — bukan "tidak ada perubahan". Profil yang memuatnya akan
            # MENGHAPUS isi slot di mouse, jadi ditolak utuh.
            raise ValueError(f"macro “{m.name}” tidak punya satu langkah pun "
                             "(akan mengosongkan slot di mouse)")
        cap = MAX_STEPS_PER_BLOCK * MAX_BLOCKS
        if len(steps) > cap:
            raise ValueError(f"macro “{m.name}” punya {len(steps)} langkah; mouse "
                             f"hanya menampung {cap}")
        out.append(m)
    return out
