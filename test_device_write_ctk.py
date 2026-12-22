"""Uji TULIS ke mouse asli lewat jalur `apply_draft()` v2 — dengan pemulihan.

Yang diubah hanya `debounce` (satu field di konfigurasi). Tombol, DPI, lampu, dan
macro TIDAK disentuh: kalau diubah, slot macro tidak bisa dibaca balik dan tidak
bisa dipulihkan karena firmware tidak punya perintah baca isi slot.

Urutan:
  1. baca seluruh keadaan mouse → simpan sebagai acuan (+ cadangan di
     `_backup/device-state-<waktu>.json`).
  2. ubah debounce ke nilai lain yang pasti berbeda, Terapkan, baca balik.
  3. kembalikan debounce semula, Terapkan, baca balik, bandingkan dengan acuan.

Satu handle HID saja: tutup IRIS Studio lain dulu.

    py -3.12 test_device_write_ctk.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import iris_hid as ih
import irisstudio_ctk as v2

HERE = Path(__file__).parent
BACKUP = HERE / "_backup"


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        try:
            app.update()
        except Exception:  # noqa: BLE001
            return
        time.sleep(0.02)


def wait_status(app, prefixes, limit=90):
    end = time.time() + limit
    while time.time() < end:
        pump(app, 0.2)
        txt = app.status.cget("text")
        if any(txt.startswith(p) for p in prefixes):
            return txt
    return app.status.cget("text")


def snapshot() -> dict:
    m = ih.IrisV2()
    m.open()
    try:
        m.refresh_all()
        c = m.read_config()
        return {
            "config": {k: getattr(c, k) for k in (
                "rate_wireless", "rate_usb", "lod", "debounce", "sleep",
                "motion_sync", "linear_correction", "power_saving")},
            "max_dpi": c.max_dpi, "cur_dpi": c.cur_dpi,
            "dpi": [s.dpi for s in m.read_dpi()],
            "buttons": [list(b) for b in m.read_buttons()],
        }
    finally:
        m.close(join=False)
        time.sleep(0.7)


def main() -> int:
    fails = []

    def check(name, ok, detail=""):
        print(f"{'OK  ' if ok else 'GAGAL'} {name}{'  ' + detail if detail else ''}")
        if not ok:
            fails.append(name)

    BACKUP.mkdir(exist_ok=True)
    before = snapshot()
    print("acuan:", before["config"])
    print("       max_dpi", before["max_dpi"], "cur_dpi", before["cur_dpi"],
          "dpi", before["dpi"], "tombol", before["buttons"])
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (BACKUP / f"device-state-{stamp}.json").write_text(
        json.dumps(before, indent=2), encoding="utf-8")
    print("cadangan:", BACKUP / f"device-state-{stamp}.json")

    orig = int(before["config"].get("debounce", 8))
    target = 4 if orig != 4 else 9       # nilai debounce yang pasti berbeda

    app = v2.Shell()
    pump(app, 1.0)
    app.connect()
    wait_status(app, ("Terhubung", "Gagal"), limit=40)
    pump(app, 1.5)
    check("tersambung", app.mouse is not None, repr(app.status.cget("text")))
    if app.mouse is None:
        app.on_close(force=True)
        return 1

    # dialog konfirmasi dijawab "ya" tanpa jendela
    real_ask, real_err = v2.messagebox.askyesno, v2.messagebox.showerror
    v2.messagebox.askyesno = lambda *a, **k: True
    v2.messagebox.showerror = lambda *a, **k: print("   [dialog]", a[-1][:120])
    try:
        # 1) ubah debounce → Terapkan
        app.draft.config["debounce"] = target
        app._mark_dirty()
        check("draf melihat perubahan",
              any("debounce" in x.lower() for x in app.draft.lines(app.base)),
              str(app.draft.lines(app.base)[:2]))
        app.apply_draft()
        txt = wait_status(app, ("Diterapkan", "Gagal"))
        check("terapkan sukses", txt.startswith("Diterapkan"), repr(txt))

        after = snapshot()
        check("debounce masuk ke mouse", after["config"].get("debounce") == target,
              f"{orig} → {after['config'].get('debounce')} (target {target})")
        check("tombol tidak berubah", after["buttons"] == before["buttons"])
        check("DPI tidak berubah", after["dpi"] == before["dpi"])
        check("max_dpi/cur_dpi tidak berubah",
              (after["max_dpi"], after["cur_dpi"]) == (before["max_dpi"],
                                                       before["cur_dpi"]))
        check("draf bersih setelah terapkan", app.draft.lines(app.base) == [],
              str(app.draft.lines(app.base)[:2]))
        check("base ikut keadaan baru",
              app.base.config.get("debounce") == target,
              str(app.base.config.get("debounce")))

        # 2) kembalikan nilai semula
        pump(app, 0.5)
        app.draft.config["debounce"] = orig
        app._mark_dirty()
        app.apply_draft()
        txt = wait_status(app, ("Diterapkan", "Gagal"))
        check("pemulihan sukses", txt.startswith("Diterapkan"), repr(txt))
    finally:
        v2.messagebox.askyesno, v2.messagebox.showerror = real_ask, real_err
        app.on_close(force=True)

    time.sleep(1.0)
    final = snapshot()
    check("debounce kembali semula", final["config"].get("debounce") == orig,
          str(final["config"].get("debounce")))
    check("konfigurasi utuh seperti acuan", final["config"] == before["config"],
          f"{before['config']} vs {final['config']}")
    check("tombol utuh", final["buttons"] == before["buttons"])
    check("DPI utuh", final["dpi"] == before["dpi"])

    print()
    if fails:
        print("GAGAL:", ", ".join(fails))
        return 1
    print("LULUS — v2 menulis ke mouse asli, membaca balik, dan memulihkan keadaan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
