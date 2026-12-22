"""Uji alur baru: tombol Kiri TIDAK dikunci.

Yang diperiksa:
  1. dropdown tombol 1 aktif dan bisa diubah (tidak lagi "Terkunci")
  2. Kiri boleh dipakai macro setelah klik kiri dipindah ke Maju
  3. Terapkan lolos kalau masih ada tombol klik kiri (Maju)
  4. Terapkan ditolak kalau semua tombol klik kiri dihilangkan
  5. macro_apply di Kiri ditolak selama belum ada tombol klik kiri lain

Jalankan: py -3.12 test_kiri_bebas.py
"""
from __future__ import annotations

import sys

import irisstudio_ctk as v2
import iris_hid as ih
import macro as mc
import macrolib as mlib
from test_ctk_apply import FakeMouse, pump, keys  # noqa: F401


def main() -> int:
    fails: list[str] = []

    def check(cond, msg):
        print(("  ok   " if cond else "  GAGAL ") + msg)
        if not cond:
            fails.append(msg)

    app = v2.Shell()
    pump(app, 20)

    asked: list[str] = []
    errors: list[str] = []
    real_ask = v2.messagebox.askyesno
    real_err = v2.messagebox.showerror
    v2.messagebox.askyesno = lambda *a, **k: (asked.append(a[1]), True)[1]
    v2.messagebox.showerror = lambda *a, **k: errors.append(a[1])

    try:
        fake = FakeMouse(cur=0)
        app.mouse = fake
        app._set_base_from_mouse(as_session=True)
        pump(app, 6)

        # ---- 1. dropdown tombol 1 aktif ----
        app.show("keys")
        pump(app, 8)
        found = []

        def walk(w):
            for ch in w.winfo_children():
                if ch.__class__.__name__ == "CTkOptionMenu":
                    found.append(ch)
                walk(ch)
        walk(app.pages["keys"])
        check(len(found) >= 6, f"6 dropdown tombol terpasang: {len(found)}")
        m0 = found[0] if found else None
        check(m0 is not None, "baris tombol 1 terpasang")
        if m0 is not None:
            check(str(m0.cget("state")) == "normal",
                  f"dropdown tombol 1 aktif: {m0.cget('state')}")
            check(len(m0.cget("values")) > 1,
                  f"dropdown tombol 1 punya semua pilihan: {len(m0.cget('values'))}")

        # ---- 2a. Kiri dipakai macro saat BELUM ada klik kiri lain -> ditolak ----
        class NoSaveLib(mlib.Library):
            def save(self):        # jangan sentuh macro/library.json sungguhan
                pass

        lib = NoSaveLib()
        app.library = lib
        m = mc.Macro("UjiKiri", slot=7, loop="ulang")
        m.actions = [mc.Action("A", "down", 20)]
        lib.add(m)
        app.macro_sel = m.name
        app.show("macro")
        pump(app, 8)
        check(app.current_macro() is m, "macro uji terpilih di form")
        app.draft.buttons[0] = [1, 2, 0]          # Kiri = klik kanan, klik kiri hilang
        app.draft.buttons[4] = [1, 16, 0]
        app.refresh_dirty()
        errors.clear()
        app._mc("btn").set(ih.BUTTON_LABEL[0])
        app.macro_apply()
        pump(app, 6)
        check(app.draft.buttons[0][0] != 6,
              f"macro di Kiri ditolak selama belum ada klik kiri lain: {app.draft.buttons[0]}")
        check(any("klik kiri" in e for e in errors),
              f"alasan penolakan menyebut klik kiri: {errors[:1]} (status: {app.status.cget('text')!r})")

        # ---- 2b. pindahkan klik kiri ke Maju, lalu Kiri boleh macro ----
        app.draft.buttons[4] = [1, 1, 0]          # Maju = klik kiri
        app.refresh_dirty()
        errors.clear()
        asked.clear()
        app._mc("btn").set(ih.BUTTON_LABEL[0])
        app.macro_apply()
        pump(app, 6)
        check(app.draft.buttons[0][0] == 6,
              f"Kiri jadi pemicu macro setelah klik kiri aman: {app.draft.buttons[0]}")
        check(any("Kiri" in a for a in asked),
              f"ada konfirmasi yang menjelaskan risikonya: {asked[-1][:60] if asked else None}")
        check("Maju" in (asked[-1] if asked else ""),
              "konfirmasi menyebut di mana klik kiri yang baru")

        # ---- 3. Terapkan lolos ----
        fake.calls.clear()
        errors.clear()
        app.apply_draft()
        pump(app, 60)
        check("write_buttons" in fake.calls,
              f"Terapkan menulis mapping: {fake.calls}")
        check(not errors, f"tidak ada penolakan: {errors}")
        check(fake.buttons[0][0] == 6 and fake.buttons[4][:2] == [1, 1],
              f"mouse dapat Kiri=macro, Maju=klik kiri: {fake.buttons[:5]}")

        # ---- 4. semua klik kiri dihapus -> ditolak ----
        app.draft.buttons[0] = [0, 0, 0]
        app.draft.buttons[4] = [1, 16, 0]
        app.draft.pending_macros = {}
        app.refresh_dirty()
        fake.calls.clear()
        errors.clear()
        app.apply_draft()
        pump(app, 20)
        check(not fake.calls, f"tanpa klik kiri ditolak sebelum menulis: {fake.calls}")
        check(any("klik kiri" in e for e in errors),
              f"alasannya disebut: {errors[:1]}")

    finally:
        v2.messagebox.askyesno = real_ask
        v2.messagebox.showerror = real_err
        app.on_close(force=True)

    print()
    if fails:
        print(f"{len(fails)} GAGAL:")
        for f in fails:
            print("  -", f)
        return 1
    print("LULUS — tombol Kiri bebas dipakai, pengaman klik kiri tetap jalan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
