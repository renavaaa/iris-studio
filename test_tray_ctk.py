"""Uji tray IRIS Studio v2 (customtkinter): start, X→sembunyi, buka lagi,
menu, lalu keluar.

Jalankan: py -3.12 test_tray_ctk.py

Catatan: `MENU_AUTO` menulis berkas autoswitch.json sungguhan (itu memang
fungsinya), jadi keadaan awal `enabled` dikembalikan di akhir.
"""
from __future__ import annotations

import sys
import time

import irisstudio_ctk as v2


def pump(app, sec: float):
    end = time.time() + sec
    while time.time() < end:
        try:
            app.update()
        except Exception:  # noqa: BLE001
            return
        time.sleep(0.02)


def main() -> int:
    fails: list[str] = []

    def check(name: str, ok: bool, detail: str = ""):
        print(f"{'OK  ' if ok else 'GAGAL'} {name}{'  ' + detail if detail else ''}")
        if not ok:
            fails.append(name)

    app = v2.Shell()
    app.geometry("1000x680")
    pump(app, 2.5)

    # 1) ikon tray benar-benar terpasang
    check("objek tray ada", app.tray is not None, repr(app.tray_err))
    if app.tray is None:
        app.on_close(force=True)
        return 1
    check("thread tray hidup", bool(app.tray._thread and app.tray._thread.is_alive()))
    check("hwnd tray ada", bool(app.tray.hwnd), str(app.tray.hwnd))
    check("tooltip terisi", bool(app.tray.tip), repr(app.tray.tip))
    check("label sidebar bilang aktif", "aktif" in app.tray_lbl.cget("text"),
          repr(app.tray_lbl.cget("text")))

    # 2) tooltip ikut berubah saat keadaan berubah
    before_tip = app.tray.tip
    app._info["battery"] = 42
    app._sync_tray()
    pump(app, 0.3)
    check("tooltip ikut baterai", "42%" in app.tray.tip,
          f"{before_tip!r} → {app.tray.tip!r}")

    # 3) klik X menyembunyikan, bukan keluar
    app.on_close()
    pump(app, 0.6)
    check("X menyembunyikan", app.state() == "withdrawn" and app._hidden,
          f"state={app.state()}")
    check("proses masih hidup setelah X", app.tray is not None)

    # 4) buka lagi lewat jalur tray
    app._tray_call(app.MENU_SHOW)
    pump(app, 0.6)
    check("MENU_SHOW memunculkan", app.state() == "normal" and not app._hidden,
          f"state={app.state()}")

    # 5) auto-switch lewat menu tray, lalu dikembalikan
    start = app.ruleset.enabled
    app._tray_call(app.MENU_AUTO)
    pump(app, 0.4)
    check("MENU_AUTO membalik saklar", app.ruleset.enabled != start)
    check("saklar di halaman ikut", bool(app.auto["switch"].get())
          == app.ruleset.enabled)
    app._tray_call(app.MENU_AUTO)
    pump(app, 0.4)
    check("MENU_AUTO kembali semula", app.ruleset.enabled == start)

    # 6) reload tanpa koneksi: harus memberi pesan, bukan crash
    app._tray_call(app.MENU_RELOAD)
    pump(app, 0.5)
    check("MENU_RELOAD aman tanpa koneksi", "Sambungkan" in app.status.cget("text"),
          repr(app.status.cget("text")))

    # 7) menu tray berisi item yang dijanjikan
    menu = app._tray_menu()
    labels = [m[1] for m in menu if m[1] != "-"]
    check("menu lengkap", labels == ["Buka IRIS Studio", "Sembunyikan",
                                    "Auto-switch", "Muat ulang dari mouse",
                                    "Keluar"], str(labels))

    # 8) keluar lewat menu tray
    app._tray_call(app.MENU_EXIT)
    pump(app, 0.8)
    try:
        alive = bool(app.winfo_exists())
    except Exception:  # noqa: BLE001
        alive = False
    check("MENU_EXIT menutup jendela", not alive)
    check("tray dilepas saat keluar", app.tray is None)

    print()
    if fails:
        print("GAGAL:", ", ".join(fails))
        return 1
    print("LULUS — tray aktif, X menyembunyikan, menu bekerja, keluar bersih")
    return 0


if __name__ == "__main__":
    sys.exit(main())
