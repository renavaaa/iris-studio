"""Uji Fase 3: tema ttk, tata letak adaptif, dan daftar profil.

Yang diuji tanpa menyentuh mouse sama sekali:
  - tema ttk benar-benar gelap (combobox tidak putih)
  - tidak ada halaman yang meminta lebar lebih besar dari jendela
    (penyebab isi terpotong / terdorong keluar)
  - label paragraf membungkus mengikuti lebar jendela, dan ikut berubah
    saat jendela diperkecil
  - daftar profil menampilkan file nyata di folder profil
  - tiap kontrol utama masih mengubah DRAF (bukan mouse)
  - Ctrl+Z tetap bekerja setelah tema diganti
"""
from __future__ import annotations

import os
import time

SECTIONS = ("home", "dpi", "keys", "perf", "rgb", "macro", "profile", "auto")
fails: list[str] = []


def check(cond, msg):
    print(("OK   " if cond else "GAGAL") + ": " + msg)
    if not cond:
        fails.append(msg)


def pump(app, seconds=0.4):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def main() -> int:
    import theme as th
    import irisstudio

    app = irisstudio.App()
    pump(app, 1.0)

    # ---- 1. tema ttk ----
    style = th.apply_ttk(app)
    check(style.theme_use() == "clam", f"tema ttk = clam (bukan vista): {style.theme_use()}")
    fb = style.lookup("TCombobox", "fieldbackground")
    check(fb and fb.lower() not in ("white", "#ffffff", "systemwindow"),
          f"latar combobox gelap: {fb}")
    # Popdown combobox bukan widget ttk: ia Listbox Tk di dalam window
    # .!combobox.popdown, diwarnai lewat option_add. Periksa objek aslinya,
    # karena option database tidak menyimpan entri bertanda bintang seperti itu.
    from tkinter import ttk
    probe = ttk.Combobox(app, values=["a", "b"], state="readonly")
    probe.place(x=0, y=0, width=80)
    pump(app, 0.2)
    pop = str(app.tk.call("ttk::combobox::PopdownWindow", str(probe)))
    lb_bg = str(app.tk.call(pop + ".f.l", "cget", "-background"))
    lb_sel = str(app.tk.call(pop + ".f.l", "cget", "-selectbackground"))
    check(lb_bg.lower() not in ("white", "#ffffff", "systemwindow"),
          f"latar daftar dropdown gelap: {lb_bg} (pilihan: {lb_sel})")
    probe.destroy()

    # ---- 2. tidak ada halaman yang lebih lebar dari jendela ----
    # Dua ukuran: default 1000x680 dan minimum 920x620. Jendela minimum adalah
    # kasus terburuk — di situlah halaman paling mudah melebar keluar.
    for (gw, gh) in ((1000, 680), (920, 620)):
        app.geometry(f"{gw}x{gh}")
        pump(app, 1.0)
        canvas_w = app.cv.winfo_width()
        print(f"lebar canvas @ {gw}x{gh}: {canvas_w}")
        for key in SECTIONS:
            app.show(key)
            pump(app, 0.35)
            req = app.pages[key].winfo_reqwidth()
            check(req <= canvas_w + 2,
                  f"@{gw} halaman {key}: lebar diminta {req} <= canvas {canvas_w}")
    app.geometry("1000x680")
    pump(app, 0.9)

    # ---- 3. wraplength mengikuti lebar, bukan angka mati ----
    app.show("home")
    pump(app, 0.4)
    wrapped = list(app._wrapped)
    check(len(wrapped) > 5, f"label paragraf terdaftar untuk pembungkusan: {len(wrapped)}")
    before = [int(lbl.cget("wraplength")) for lbl in wrapped]
    app.geometry("820x680")
    pump(app, 1.2)
    after = [int(lbl.cget("wraplength")) for lbl in wrapped]
    check(before != after, f"wraplength berubah saat jendela diperkecil: {before[0]} -> {after[0]}")
    app.geometry("1000x680")
    pump(app, 0.8)
    app.show("home")
    pump(app, 0.3)

    # ---- 4. daftar profil ----
    import autoswitch as aw
    app.show("profile")
    pump(app, 0.4)
    files = aw.list_profiles()
    rows = len(app.pf_host.winfo_children())
    check(rows >= len(files), f"daftar profil menampilkan {rows} baris untuk {len(files)} file")
    if files:
        summ = app._profile_summary(files[0])
        check(bool(summ) and "tidak bisa dibaca" not in summ,
              f"ringkasan profil {files[0]}: {summ}")

    # ---- 5. kontrol masih mengubah draf, bukan mouse ----
    app.show("dpi")
    pump(app, 0.4)
    old = app.draft.dpi[0].dpi
    app.dpi_sliders[0].set(1350, notify=True)
    pump(app, 0.3)
    check(app.draft.dpi[0].dpi == 1350 and app.draft.dpi[0].dpi != old,
          f"slider DPI mengubah draf: {old} -> {app.draft.dpi[0].dpi}")
    check(app.draft.is_dirty(app.base), "draf tercatat kotor setelah suntingan")
    check(app.btn_apply.cget("state") == "normal", "tombol Terapkan aktif saat ada perubahan")

    # ---- 6. undo tetap bekerja setelah tema diganti ----
    app.undo()
    pump(app, 0.3)
    check(app.draft.dpi[0].dpi == old, f"undo mengembalikan DPI: {app.draft.dpi[0].dpi}")

    # ---- 7. tombol nonaktif terlihat nonaktif ----
    app.discard_draft()
    pump(app, 0.4)
    check(app.btn_apply.cget("state") == "disabled", "Terapkan nonaktif saat draf bersih")
    # Tombol nonaktif harus terlihat nonaktif. Yang benar-benar berubah adalah
    # LATAR-nya (ACC biru → PANEL2 abu), karena tkinter tidak punya
    # disabledbackground: `disabledforeground` saja meninggalkan tombol biru
    # terang dengan teks gelap yang terbaca seperti tombol rusak. Membandingkan
    # `disabledforeground` dengan `fg` tidak menguji apa pun — set_btn_enabled
    # memang menyetel keduanya sama saat tombol dimatikan.
    on_bg = app.btn_apply._on[0]
    off_bg = app.btn_apply._off[0]
    check(on_bg != off_bg, f"latar tombol nonaktif berbeda dari aktif: {on_bg} -> {off_bg}")
    check(str(app.btn_apply.cget("bg")) == str(off_bg),
          f"latar tombol saat ini = warna nonaktif: {app.btn_apply.cget('bg')}")

    # kembalikan draf ke isi mouse; mouse tidak pernah ditulis di tes ini
    app.discard_draft()
    pump(app, 0.3)
    app.destroy()

    print()
    if fails:
        print(f"{len(fails)} GAGAL:")
        for m in fails:
            print("  -", m)
        return 1
    print("LULUS — semua pemeriksaan Fase 3 lewat (mouse tidak ditulis)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
