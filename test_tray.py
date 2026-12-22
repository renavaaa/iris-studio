"""Uji tray: start, sembunyikan, buka lagi, menu, lalu keluar."""
import time

import irisstudio as gui


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        app.update()
        time.sleep(0.02)


app = gui.App()
pump(app, 5.0)

print("mouse terhubung:", bool(app.mouse and app.mouse.connected))
print("ico:", app.ico_path, "ada:", bool(app.ico_path))
print("tray obj:", app.tray is not None, "err:", repr(app.tray_err))
print("tray thread alive:", app.tray._thread.is_alive() if app.tray and app.tray._thread else None)
print("tray hwnd:", app.tray.hwnd if app.tray else None)
print("tray label:", repr(app.tray_lbl.cget("text")))
print("window state awal:", app.state(), "hidden:", app._hidden)

# menu tray yang akan ditampilkan
print("menu:", [m[:2] for m in app._tray_menu()])

# 1) klik X -> sembunyi
app.on_close()
pump(app, 1.0)
print("setelah on_close: state", app.state(), "hidden:", app._hidden)

# 2) buka lagi lewat jalur tray
app._tray_call(app.MENU_SHOW)
pump(app, 1.0)
print("setelah MENU_SHOW: state", app.state(), "hidden:", app._hidden)

# 3) toggle auto-switch lewat menu tray
before = app.ruleset.enabled
app._tray_call(app.MENU_AUTO)
pump(app, 1.0)
print(f"auto-switch via tray: {before} -> {app.ruleset.enabled}")
assert app.ruleset.enabled != before

# 4) matikan lagi lewat menu tray
app._tray_call(app.MENU_AUTO)
pump(app, 1.0)
print("auto-switch kembali:", app.ruleset.enabled)

# 5) reload lewat menu tray
app._tray_call(app.MENU_RELOAD)
pump(app, 2.0)
print("status reload:", repr(app.status.cget("text")))

# 6) keluar lewat menu tray
app._tray_call(app.MENU_EXIT)
pump(app, 1.0)
try:
    alive = app.winfo_exists()
except Exception:
    alive = False
print("setelah MENU_EXIT, window masih ada:", bool(alive))
print("LULUS" if (app.tray is None and not alive) else "PERIKSA")
