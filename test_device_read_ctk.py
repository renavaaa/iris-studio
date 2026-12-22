"""Uji baca ke mouse asli lewat Shell v2 — TANPA menulis apa pun.

Membuka handle HID eksklusif, jadi pastikan tidak ada IRIS Studio lain yang
jalan. Hanya memanggil jalur baca (`connect` → `refresh_all` → `Draft.from_device`)
dan membandingkan hasilnya dengan bacaan iris_hid langsung.

    py -3.12 test_device_read_ctk.py
"""
from __future__ import annotations

import sys
import time

import draft as dr
import iris_hid as ih
import irisstudio_ctk as v2


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        try:
            app.update()
        except Exception:  # noqa: BLE001
            return
        time.sleep(0.02)


def main() -> int:
    fails = []

    def check(name, ok, detail=""):
        print(f"{'OK  ' if ok else 'GAGAL'} {name}{'  ' + detail if detail else ''}")
        if not ok:
            fails.append(name)

    # 1) bacaan langsung dari modul protokol (acuan)
    m = ih.IrisV2()
    m.open()
    try:
        m.refresh_all()
        info = m.info
        direct = dr.Draft.from_device(m)
        print(f"langsung: baterai={info.battery} charging={info.charging} "
              f"wireless={info.mode_wireless} profil={info.profile} "
              f"fw={info.fw_mouse}")
        print(f"          max_dpi={direct.max_dpi} cur_dpi={direct.cur_dpi} "
              f"dpi={[s.dpi for s in direct.dpi]} "
              f"rgb={direct.rgb}")
        print(f"          tombol={direct.buttons}")
        print(f"          config={direct.config}")
    finally:
        m.close(join=False)
        time.sleep(0.6)

    # 2) lewat Shell v2 — baca saja
    app = v2.Shell()
    pump(app, 1.0)
    app.connect()
    end = time.time() + 40
    while time.time() < end:
        pump(app, 0.2)
        if app.mouse is not None and app.status.cget("text").startswith("Terhubung"):
            break
    pump(app, 2.0)

    check("tersambung", app.mouse is not None, repr(app.status.cget("text")))
    if app.mouse is None:
        app.on_close(force=True)
        return 1

    got = app.base
    check("baterai terbaca", app.info()["battery"] is not None,
          f"{app.info()['battery']}% charging={app.info()['charging']}")
    check("max_dpi sama", got.max_dpi == direct.max_dpi,
          f"{got.max_dpi} vs {direct.max_dpi}")
    check("cur_dpi sama", got.cur_dpi == direct.cur_dpi,
          f"{got.cur_dpi} vs {direct.cur_dpi}")
    check("DPI sama", [s.dpi for s in got.dpi] == [s.dpi for s in direct.dpi],
          str([s.dpi for s in got.dpi]))
    check("warna DPI sama",
          [tuple(s.rgb) for s in got.dpi] == [tuple(s.rgb) for s in direct.dpi])
    check("tombol sama", [list(x) for x in got.buttons]
          == [list(x) for x in direct.buttons], str(got.buttons))
    check("lampu sama", got.rgb == direct.rgb, f"{got.rgb} vs {direct.rgb}")
    check("config sama", got.config == direct.config, str(got.config))
    check("draf bersih setelah baca", app.draft.lines(app.base) == [],
          str(app.draft.lines(app.base)[:3]))
    check("tombol Terapkan mati", "disabled"
          in app.btn_apply.cget("state") or app.btn_apply.cget("state") == "disabled",
          app.btn_apply.cget("state"))
    check("tooltip tray ikut terisi", app.tray is not None
          and str(app.info()["battery"]) in (app.tray.tip or ""),
          repr(app.tray.tip if app.tray else None))

    # tidak ada penulisan: status harus tetap "Terhubung..." / "Data dibaca"
    check("tidak ada penulisan", "Diterapkan" not in app.status.cget("text"),
          repr(app.status.cget("text")))

    app.on_close(force=True)
    print()
    if fails:
        print("GAGAL:", ", ".join(fails))
        return 1
    print("LULUS — v2 membaca mouse asli dan hasilnya sama dengan modul protokol")
    return 0


if __name__ == "__main__":
    sys.exit(main())
