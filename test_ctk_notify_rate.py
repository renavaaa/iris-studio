"""Uji regresi butir 6 dari RENCANA-CTK.md — notifikasi `rate` dan `sleep`.

Yang dijaga:

  * `iris_hid.py:392` mengirim {"wireless": ..., "usb": ...} untuk `rate`.
    v2 dulu hanya punya cabang battery/dpi/reset, jadi polling yang diubah dari
    aplikasi resmi TIDAK masuk ke `base` — dan Terapkan berikutnya menulis balik
    nilai lama, mengembalikan polling pengguna tanpa disentuh.
  * `iris_hid.py:394` mengirim {"sleep": bool} untuk `sleep`. Payload itu
    BUKAN menit: `base.config["sleep"]` berisi 1..120 menit. Kalau bool-nya
    ditulis ke sana, nilai tidur pengguna berubah jadi 1 menit.

Perilaku yang diharapkan (sama dengan v1.5 `_device_changed_rate`):

  1. rate: `base.config` ikut perangkat, `draft.config` ikut HANYA kalau draf
     belum punya perubahan sendiri (kalau ikut menimpa, suntingan pengguna
     hilang diam-diam)
  2. nilai yang tidak berubah tidak dianggap perubahan
  3. halaman Performa langsung menampilkan polling baru (bukan nilai beku)
  4. rate yang masuk saat draf kotor TIDAK menimpa draf, tapi `base` tetap ikut
  5. sleep: `base.config["sleep"]` (menit) tidak boleh jadi 1/0 dari bool

Tidak menyentuh perangkat.

Jalankan: py -3.12 test_ctk_notify_rate.py
"""
from __future__ import annotations

import time

import iris_hid as ih
import draft as dr
import irisstudio_ctk as v2


class FakeMouse:
    """Cukup untuk `_on_hid_notify`: guard-nya hanya memeriksa `self.mouse`."""

    def __init__(self):
        self.connected = True
        self.info = ih.Info()
        self.config = ih.Config()
        self.calls: list[str] = []

    def read_info(self):
        self.calls.append("read_info")
        return self.info

    def refresh_all(self):
        self.calls.append("refresh_all")
        return True

    def close(self, join: bool = True):
        self.connected = False


def pump(app, n: int = 10):
    end = time.time() + n * 0.03
    while time.time() < end:
        app.update()
        time.sleep(0.005)


def main() -> int:
    fails: list[str] = []

    def check(cond, msg):
        print(("  ok   " if cond else "  GAGAL ") + msg)
        if not cond:
            fails.append(msg)

    app = v2.Shell()
    pump(app, 3)
    try:
        app.mouse = FakeMouse()   # tanpa ini _on_hid_notify langsung return
        # Draf bersih, keadaan awal dari data contoh.
        app.base.config["rate_wireless"] = 1     # 1000 Hz
        app.base.config["rate_usb"] = 1
        app.draft.config["rate_wireless"] = 1
        app.draft.config["rate_usb"] = 1
        app.base.config["sleep"] = 10            # 10 menit
        app.draft.config["sleep"] = 10
        app.history.rebase(app.draft)
        app.paint()
        pump(app, 4)

        # ---- 1. rate masuk saat draf bersih
        app._on_hid_notify("rate", {"wireless": 4, "usb": 8})
        pump(app, 6)
        check(app.base.config.get("rate_wireless") == 4,
              f"base ikut polling wireless perangkat (dapat "
              f"{app.base.config.get('rate_wireless')!r}, harusnya 4)")
        check(app.draft.config.get("rate_wireless") == 4,
              f"draf bersih ikut polling baru (dapat "
              f"{app.draft.config.get('rate_wireless')!r})")
        check(app.draft.config.get("rate_usb") == 8,
              f"polling kabel juga ikut (dapat {app.draft.config.get('rate_usb')!r})")
        check(not app.draft.is_dirty(app.base),
              "perubahan dari perangkat TIDAK boleh menandai draf kotor")

        # ---- 3. halaman Performa menampilkan nilai baru, bukan nilai beku
        app.show("perf")
        pump(app, 6)
        shown = app.draft.config.get("rate_wireless")
        check(dr.RATE_LABEL.get(shown) == "250 Hz",
              f"halaman Performa memakai nilai baru: {dr.RATE_LABEL.get(shown)!r}")

        # ---- 2. nilai yang sama bukan perubahan
        said = []
        real_say = app.say
        app.say = lambda *a, **k: said.append(a[0] if a else "")
        app._on_hid_notify("rate", {"wireless": 4, "usb": 8})
        pump(app, 4)
        app.say = real_say
        check(not said, f"rate yang sama tidak memicu pesan: {said}")

        # ---- 4. rate masuk saat draf kotor: base ikut, draf jangan
        app.draft.config["lod"] = 2              # suntingan pengguna
        pump(app, 3)
        app._on_hid_notify("rate", {"wireless": 2, "usb": 2})   # 500 Hz
        pump(app, 6)
        check(app.base.config.get("rate_wireless") == 2,
              f"base tetap ikut perangkat saat draf kotor "
              f"(dapat {app.base.config.get('rate_wireless')!r})")
        check(app.draft.config.get("rate_wireless") == 4,
              f"suntingan draf tidak ditimpa notifikasi "
              f"(dapat {app.draft.config.get('rate_wireless')!r}, harusnya 4)")
        check(app.draft.config.get("lod") == 2, "suntingan LOD pengguna tetap ada")

        # ---- 5. sleep TIDAK boleh menulis menit dari payload boolean
        before = app.base.config.get("sleep")
        app._on_hid_notify("sleep", {"sleep": True})
        pump(app, 4)
        check(app.base.config.get("sleep") == before,
              f"payload sleep boolean tidak mengubah menit "
              f"({before!r} -> {app.base.config.get('sleep')!r})")
        check(app.base.config.get("sleep") == 10,
              f"nilai tidur tetap 10 menit (dapat {app.base.config.get('sleep')!r})")
    finally:
        app.on_close(force=True)

    if fails:
        print("\nGAGAL:")
        for f in fails:
            print("  -", f)
        return 1
    print("\nLULUS — notifikasi rate & sleep ditangani tanpa merusak draf/data.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
