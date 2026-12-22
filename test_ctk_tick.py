"""Uji regresi butir 1 & 2 dari RENCANA-CTK.md — perangkat tidak disentuh.

Yang diperiksa:

  1. notifikasi baterai dari HID memakai kunci `power` (bukan `level`) dan
     benar-benar mengubah angka di layar + tooltip tray
  2. `charging` ikut diperbarui dari notifikasi yang sama
  3. `tick()` membaca ulang info perangkat secara berkala
  4. `tick()` menjadwalkan dirinya lagi (kalau tidak, polling mati sekali jalan)
  5. koneksi hilang saat tick -> status berubah, mouse dilepas, sambung ulang
     dijadwalkan
  6. `disconnect()` yang DISENGAJA tidak boleh memicu sambung ulang otomatis

Jalankan: py -3.12 test_ctk_tick.py
"""
from __future__ import annotations

import time

import irisstudio_ctk as v2
import iris_hid as ih


def pump(app, n: int = 10):
    """Beri waktu antrean UI (30 ms) memutar hasil worker thread."""
    end = time.time() + n * 0.03
    while time.time() < end:
        app.update()
        time.sleep(0.005)


class FakeMouse:
    """Cukup mirip IrisV2 untuk tick: read_info + connected + close."""

    def __init__(self, battery: int = 94):
        self.connected = True
        self.info = ih.Info()
        self.info.battery = battery
        self.info.fw_mouse = "1.0.13"
        self.info.fw_dongle = "1.0.13"
        self.info.cid = 2
        self.info.mid = 1
        self.info.profile = 0
        self.calls: list[str] = []
        self.fail_read = False
        self.closed = False

    def read_info(self):
        self.calls.append("read_info")
        if self.fail_read:
            raise ih.HIDError("perangkat tidak menjawab (uji)")
        return self.info

    def refresh_all(self):
        self.calls.append("refresh_all")
        return True

    def close(self, join: bool = True):
        self.closed = True
        self.connected = False


def main() -> int:
    fails: list[str] = []

    def check(cond, msg):
        print(("  ok   " if cond else "  GAGAL ") + msg)
        if not cond:
            fails.append(msg)

    app = v2.Shell()
    pump(app, 3)

    real_ask = v2.messagebox.askyesno
    v2.messagebox.askyesno = lambda *a, **k: True

    try:
        fake = FakeMouse(battery=94)
        app.mouse = fake
        app._info = dict(v2.DEMO_INFO)

        # ---- 1 & 2. payload notifikasi yang BENAR-BENAR dikirim iris_hid ----
        # iris_hid.py:388 mengirim {"power": val, "charging": ...}
        app._on_hid_notify("battery", {"power": 55, "charging": True})
        pump(app, 3)
        check(app._info.get("battery") == 55,
              f"baterai ikut notifikasi `power` (dapat {app._info.get('battery')!r})")
        check(app._info.get("charging") is True,
              f"status pengisian ikut diperbarui (dapat {app._info.get('charging')!r})")

        # tooltip tray juga harus ikut, bukan hanya angka di halaman
        app.tray = None
        tip = app._tray_tip()
        check("55%" in tip, f"tooltip tray memuat angka terbaru: {tip!r}")

        # ---- 3 & 4. tick membaca ulang + menjadwalkan diri ----
        fake.calls.clear()
        fake.info.battery = 41
        fake.info.profile = 2
        app._want_connected = True   # tick hanya jalan kalau memang ingin tersambung
        app._tick_id = None
        app.tick()
        pump(app, 10)
        check("read_info" in fake.calls, f"tick membaca info perangkat: {fake.calls}")
        check(app._info.get("battery") == 41,
              f"angka baterai ikut hasil tick (dapat {app._info.get('battery')!r})")
        check(app._info.get("profile") == 2,
              f"profil onboard ikut hasil tick (dapat {app._info.get('profile')!r})")
        check(app._tick_id is not None,
              "tick menjadwalkan dirinya lagi (polling tidak mati sekali jalan)")

        # ---- 5. koneksi hilang saat tick ----
        fake.fail_read = True
        app._tick_id = None
        app.tick()
        pump(app, 10)
        check(app.mouse is None, "mouse dilepas setelah koneksi hilang")
        check(app.conn_lbl.cget("text") in ("Terputus", "Menyambung ulang…"),
              f"status di sidebar berubah: {app.conn_lbl.cget('text')!r}")
        check(app._tick_id is not None,
              "sambung ulang dijadwalkan setelah koneksi hilang")
        check(fake.closed, "handle perangkat ditutup, bukan ditinggal terbuka")

        # ---- 6. putus yang disengaja tidak boleh menyambung sendiri ----
        app._cancel_tick()
        fake2 = FakeMouse(battery=80)
        app.mouse = fake2
        app._want_connected = True
        app.disconnect()
        pump(app, 3)
        check(app._want_connected is False,
              "disconnect() mematikan niat tersambung")
        check(app._tick_id is None,
              "disconnect() membatalkan jadwal tick")
        n_before = len(fake2.calls)
        app.tick()
        pump(app, 6)
        check(len(fake2.calls) == n_before,
              f"tick tidak membaca perangkat yang sudah diputus: {fake2.calls}")

    finally:
        app._cancel_tick()
        v2.messagebox.askyesno = real_ask
        try:
            app.destroy()
        except Exception:  # noqa: BLE001
            pass

    print()
    if fails:
        print(f"GAGAL — {len(fails)} pemeriksaan tidak lewat:")
        for f in fails:
            print("  - " + f)
        return 1
    print("LULUS — notifikasi baterai & polling/reconnect v2 bekerja (perangkat tidak disentuh)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
