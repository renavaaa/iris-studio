"""Uji pintasan papan ketik v2 — butir 4 RENCANA-CTK.md.

v1.5 memasang `bind_all("<Control-z>")` dkk. di `irisstudio.py:330-333`.
Sesi migrasi ke customtkinter tidak membawanya, jadi tombol ↶/↷ masih ada
tapi pintasannya mati. Uji ini memeriksa keempat kombinasi itu hidup lagi.

Yang diperiksa:
  1. Ctrl+Z mengurungkan perubahan draf
  2. Ctrl+Y mengulanginya
  3. Ctrl+Shift+Z juga mengulang (kebiasaan Windows)
  4. pintasan tidak menulis apa pun ke mouse (perangkat tidak disentuh)
  5. pintasan tetap berfungsi walau fokus ada di kotak isian

Jalankan: py -3.12 test_ctk_shortcut.py
"""
from __future__ import annotations

import time

import irisstudio_ctk as v2


def pump(app, n: int = 6):
    end = time.time() + n * 0.03
    while time.time() < end:
        app.update()
        time.sleep(0.005)


def fire(app, seq: str, widget=None):
    """Kirim satu kombinasi tombol ke jendela, seperti pengguna menekannya."""
    (widget or app).event_generate(seq, when="now")
    pump(app, 4)


def main() -> int:
    fails: list[str] = []

    def check(cond, msg):
        print(("  ok   " if cond else "  GAGAL ") + msg)
        if not cond:
            fails.append(msg)

    app = v2.Shell()
    pump(app, 4)
    real_ask = v2.messagebox.askyesno
    v2.messagebox.askyesno = lambda *a, **k: True

    try:
        # ---- 1. Ctrl+Z mengurungkan ----
        app.draft.config["debounce"] = 11
        app._mark_dirty()
        pump(app)
        check(app.draft.config["debounce"] == 11, "perubahan diterapkan ke draf dulu")
        fire(app, "<Control-z>")
        check(app.draft.config["debounce"] != 11,
              f"Ctrl+Z mengurungkan (debounce = {app.draft.config['debounce']})")

        # ---- 2. Ctrl+Y mengulangi ----
        fire(app, "<Control-y>")
        check(app.draft.config["debounce"] == 11,
              f"Ctrl+Y mengulangi (debounce = {app.draft.config['debounce']})")

        # ---- 3. Ctrl+Shift+Z juga mengulang ----
        fire(app, "<Control-z>")
        fire(app, "<Control-Shift-Z>")
        check(app.draft.config["debounce"] == 11,
              f"Ctrl+Shift+Z mengulangi (debounce = {app.draft.config['debounce']})")

        # ---- 4. tidak menyentuh mouse ----
        check(app.mouse is None,
              "pintasan tidak membuka/menulis perangkat")

        # ---- 5. fokus di kotak isian: pintasan tetap jalan ----
        # Entry hanya bisa menerima event kalau halamannya sedang tampil, jadi
        # pindah ke Macro dulu — di sanalah CTkEntry milik v2 berada.
        app.show("macro")
        pump(app, 8)
        entry = None
        for w in _walk(app.pages["macro"]):
            if isinstance(w, v2.ctk.CTkEntry) and w.winfo_ismapped():
                entry = w
                break
        if entry is None:
            check(False, "tidak ada CTkEntry yang tampil di halaman Macro")
        else:
            entry.focus_force()
            pump(app)
            app.draft.config["debounce"] = 3
            app._mark_dirty()
            pump(app)
            fire(app, "<Control-z>", widget=entry)
            check(app.draft.config["debounce"] != 3,
                  "Ctrl+Z tetap jalan saat fokus di kotak isian")

    finally:
        v2.messagebox.askyesno = real_ask
        try:
            app.on_close(force=True)
        except Exception:  # noqa: BLE001
            pass

    print()
    if fails:
        print(f"GAGAL — {len(fails)} pemeriksaan tidak lewat:")
        for f in fails:
            print("  - " + f)
        return 1
    print("LULUS — Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z mengurungkan & mengulang draf")
    return 0


def _walk(widget):
    for ch in widget.winfo_children():
        yield ch
        yield from _walk(ch)


if __name__ == "__main__":
    raise SystemExit(main())
