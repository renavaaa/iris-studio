"""Uji end-to-end GUI: menggerakkan widget asli, bukan cuma API.

Sejak Fase 1 widget hanya mengubah draf; tulisan ke mouse terjadi di
apply_draft(). Skrip ini menempuh jalur itu, membaca balik dari mouse, lalu
mengembalikan konfigurasi awal.
"""
import sys
import time

import iris_hid as ih
import irisstudio as gui


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def apply_and_wait(app, limit=120):
    keep = gui.messagebox.askyesno
    gui.messagebox.askyesno = lambda *a, **k: True
    try:
        app.apply_draft()
    finally:
        gui.messagebox.askyesno = keep
    end = time.time() + limit
    while time.time() < end:
        app.update()
        time.sleep(0.02)
        txt = app.status.cget("text")
        if txt.startswith("Diterapkan") or txt.startswith("Gagal"):
            return txt
    return "TIMEOUT"


def main():
    app = gui.App()
    pump(app, 4.0)
    assert app.mouse and app.mouse.connected, "GUI gagal terhubung"
    print("terhubung; baterai", app.mouse.info.battery, "%")

    orig = app.mouse.snapshot()
    orig_rgb = app.mouse.rgb

    # ---- DPI lewat slider + entry ----
    app.show("dpi")
    pump(app, 0.3)
    app.cb_dpi_count.set("6")
    app.on_dpi_count()
    targets = [700, 1400, 2100, 2800, 5600, 12000]
    for i, v in enumerate(targets):
        app.dpi_sliders[i]._entry.delete(0, "end")
        app.dpi_sliders[i]._entry.insert(0, str(v))
        app.dpi_entry(i, app.dpi_sliders[i]._entry)
        pump(app, 0.05)
    print("apply:", apply_and_wait(app))
    got = [s.dpi for s in app.mouse.dpi][:6]
    print("DPI GUI ->", got, "max:", app.mouse.config.max_dpi,
          "OK" if got == targets and app.mouse.config.max_dpi == 6 else "BEDA")
    assert got == targets and app.mouse.config.max_dpi == 6

    # ---- performa lewat combobox + slider + checkbox ----
    app.show("perf")
    pump(app, 0.3)
    app.cb_rate_w.set("500 Hz")
    app.perf_changed("rate_wireless")
    app.cb_rate_u.set("250 Hz")
    app.perf_changed("rate_usb")
    app.cb_lod.set("1 mm")
    app.perf_changed("lod")
    app.sl_debounce.set(8)
    app.perf_changed("debounce", 8)
    app.sl_sleep.set(60)
    app.perf_changed("sleep", 60)
    app.v_motion.set(True)
    app.perf_changed("motion_sync", app.v_motion)
    app.v_linear.set(False)
    app.perf_changed("linear_correction", app.v_linear)
    app.v_power.set(False)
    app.perf_changed("power_saving", app.v_power, True)
    print("apply:", apply_and_wait(app))
    c = app.mouse.config
    got = (c.rate_wireless, c.rate_usb, c.lod, c.debounce, c.sleep,
           c.motion_sync, c.linear_correction, c.power_saving)
    print("PERF GUI ->", got, "OK" if got == (2, 4, 1, 8, 60, 1, 0, 1) else "BEDA")
    assert got == (2, 4, 1, 8, 60, 1, 0, 1)

    # ---- lampu ----
    app.show("rgb")
    pump(app, 0.3)
    app.cb_effect.set("Napas")
    app.cb_speed.set("Cepat")
    app.cb_bright.set("Terang")
    app.rgb_changed()
    print("apply:", apply_and_wait(app))
    print("RGB GUI ->", app.mouse.rgb, "OK" if app.mouse.rgb == (2, 255, 5) else "BEDA")
    assert app.mouse.rgb == (2, 255, 5)

    # ---- kembali ke semula ----
    app.mouse.write_dpi([ih.DpiSlot(s["dpi"], tuple(s["rgb"])) for s in orig["dpi"]])
    app.mouse.write_buttons(orig["buttons"])
    app.mouse.write_config(**orig["config"])
    if orig_rgb:
        app.mouse.write_rgb(*orig_rgb)
    now = app.mouse.snapshot()
    same_dpi = [(s.dpi, s.rgb) for s in app.mouse.dpi] == [(s["dpi"], tuple(s["rgb"])) for s in orig["dpi"]]
    print("DIPULIHKAN dpi:", same_dpi, "rgb:", (app.mouse.rgb == orig_rgb) if orig_rgb else "n/a")
    diff = {k: (orig["config"][k], v) for k, v in now["config"].items() if orig["config"][k] != v}
    print("selisih config setelah pulih:", diff or "tidak ada")
    assert not diff, diff

    app.on_close()


if __name__ == "__main__":
    sys.exit(main())
