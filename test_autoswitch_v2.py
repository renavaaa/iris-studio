"""Uji pengawas auto-switch v2 + macro yang ikut di profil. Perangkat tidak disentuh.

Yang diperiksa:

  1. `apply_profile()` menulis ISI MACRO dulu, baru mapping tombol, baru DPI
     (mapping menunjuk nomor slot; slot harus terisi sebelum tombolnya).
  2. Profil bermasalah (slot ganda, slot di luar 1-8, macro kosong, JSON bukan
     daftar) ditolak SEBELUM satu byte pun ditulis — bukan di tengah urutan.
  3. Profil lama tanpa kunci "macros" tetap bisa diterapkan.
  4. `toggle_auto()` benar-benar menyalakan pengawas (thread hidup), dan
     mematikannya menghentikan thread.
  5. `_apply_auto_profile()` menolak saat: mouse tidak tersambung, sedang sibuk,
     dan draf kotor (suntingan belum diterapkan tidak boleh tertimpa).
  6. Sesudah auto-switch berhasil, `base` mengikuti isi mouse (layar tidak
     berbohong).
  7. `export_profile()` membawa definisi macro yang dipakai tombol, dan
     `load_profile_into_draft()` memasukkannya ke draf sebagai pending.

Jalankan: py -3.12 test_autoswitch_v2.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time

import autoswitch as aw
import iris_hid as ih
import irisstudio_ctk as v2
import macro as mc


def pump(app, n: int = 40):
    end = time.time() + n * 0.03
    while time.time() < end:
        app.update()
        time.sleep(0.005)


class FakeMouse:
    """Cukup mirip IrisV2 untuk jalur profil; mencatat urutan panggilan."""

    def __init__(self):
        self.cfg = ih.Config()
        self.cfg.raw = bytearray(31)
        self.cfg.max_dpi, self.cfg.cur_dpi = 5, 0
        self.cfg.rate_wireless, self.cfg.rate_usb = 1, 1
        self.dpi = [ih.DpiSlot(d, (255, 255, 255))
                    for d in (400, 800, 1600, 3200, 6400, 6400)]
        self.buttons = [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [1, 16, 0],
                        [2, 1, 0]]
        self.rgb = (1, 128, 3)
        self.connected = True
        self.info = ih.Info()
        self.calls: list[str] = []
        self.macro_blocks: list[int] = []

    # ---- jelur yang dipakai macro.write_macro (CMD 0x20) ----
    def _send_write(self, cmd, payload, what="", attempts=1, flush=False):
        self.calls.append("macro_blok")
        # payload[0] = LEN, payload[1] = slot, payload[2] = nomor blok
        self.macro_blocks.append((payload[1], payload[2]))
        return bytes([0x00, cmd, len(payload), 0x00])

    @property
    def config(self):
        return self.cfg

    def read_config(self):
        self.calls.append("read_config")
        return self.cfg

    def write_config(self, **kw):
        self.calls.append("write_config")
        for k, v in kw.items():
            setattr(self.cfg, k, v)

    def write_dpi(self, slots):
        self.calls.append("write_dpi")
        self.dpi = [ih.DpiSlot(s.dpi, tuple(s.rgb)) for s in slots]
        self.cfg.max_dpi = len(slots)

    def write_buttons(self, b):
        self.calls.append("write_buttons")
        self.buttons = [list(x) for x in b]

    def write_rgb(self, eff, br, sp):
        self.calls.append("write_rgb")
        self.rgb = (eff, br, sp)

    def refresh_all(self):
        self.calls.append("refresh_all")

    def close(self, join=True):
        self.connected = False

    # dipakai _parse_profile_macros lewat instance
    _parse_profile_macros = ih.IrisV2._parse_profile_macros
    apply_profile = ih.IrisV2.apply_profile


def macro_json(name="Spam", slot=2, n=2):
    return {"name": name, "slot": slot, "loop": "ulang",
            "actions": [{"key": "A", "state": "down", "delay": 10},
                        {"key": "A", "state": "up", "delay": 20}][:n]}


def profile(**over):
    p = {"config": {"rate_wireless": 2, "max_dpi": 4},
         "rgb": [1, 128, 3],
         "dpi": [{"dpi": 800, "rgb": [255, 0, 0]}, {"dpi": 1600, "rgb": [0, 255, 0]},
                 {"dpi": 3200, "rgb": [0, 0, 255]}, {"dpi": 6400, "rgb": [9, 9, 9]}],
         "buttons": [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [6, 2, 1],
                     [2, 1, 0]],
         "macros": [macro_json()]}
    p.update(over)
    return p


def main() -> int:
    fails: list[str] = []

    def check(cond, msg):
        print(("  ok   " if cond else "  GAGAL ") + msg)
        if not cond:
            fails.append(msg)

    tmp = tempfile.mkdtemp(prefix="iris-auto-")
    real_profiles = aw.profiles_dir
    real_rules = aw.rules_path
    aw.profiles_dir = lambda: tmp                 # type: ignore[assignment]
    aw.rules_path = lambda: os.path.join(tmp, "autoswitch.json")  # type: ignore
    v2.aw.profiles_dir = aw.profiles_dir
    v2.aw.rules_path = aw.rules_path

    app = v2.Shell()
    pump(app, 20)
    real_ask = v2.messagebox.askyesno
    real_err = v2.messagebox.showerror
    v2.messagebox.askyesno = lambda *a, **k: True
    v2.messagebox.showerror = lambda *a, **k: None
    v2.filedialog.asksaveasfilename = lambda **k: os.path.join(tmp, "p.json")
    v2.filedialog.askopenfilename = lambda **k: os.path.join(tmp, "p.json")

    try:
        # ---------- 1. urutan tulis: macro -> dpi/config -> tombol ----------
        m = FakeMouse()
        m.calls.clear()
        m.apply_profile(profile())
        check("macro_blok" in m.calls, f"isi macro ditulis: {m.calls[:3]}")
        i_macro = m.calls.index("macro_blok")
        i_btn = m.calls.index("write_buttons") if "write_buttons" in m.calls else -1
        check(i_btn > i_macro,
              f"mapping tombol ditulis SESUDAH isi macro: {m.calls}")
        check(m.macro_blocks == [(2, 0)],
              f"blok macro masuk ke slot yang benar: {m.macro_blocks}")

        # ---------- 2. profil rusak ditolak sebelum menulis ----------
        cases = [
            ("slot ganda", profile(macros=[macro_json(slot=2), macro_json("X", 2)])),
            ("slot 9", profile(macros=[macro_json(slot=9)])),
            ("macro kosong", profile(macros=[macro_json(n=0)])),
            ("macros bukan list", profile(macros="nope")),
            ("item bukan objek", profile(macros=["nope"])),
        ]
        for label, bad in cases:
            b = FakeMouse()
            b.calls.clear()
            try:
                b.apply_profile(bad)
                check(False, f"profil rusak ({label}) seharusnya ditolak")
            except ValueError as exc:
                check(not b.calls,
                      f"profil rusak ({label}) ditolak SEBELUM menulis; "
                      f"pesan: {str(exc)[:50]}")

        # ---------- 3. profil lama tanpa "macros" ----------
        old = profile()
        old.pop("macros")
        o = FakeMouse()
        o.calls.clear()
        o.apply_profile(old)
        check("macro_blok" not in o.calls and "write_buttons" in o.calls,
              f"profil lama (tanpa macros) tetap jalan: {o.calls}")

        # ---------- 4. toggle_auto menyalakan pengawas ----------
        app.ruleset = aw.RuleSet(enabled=False)
        app.auto["switch"].select()
        app.toggle_auto()
        pump(app, 4)
        alive = app.watcher is not None and app.watcher.is_alive()
        check(alive, "toggle_auto menyalakan pengawas (thread hidup)")
        check(app.ruleset.enabled and app.ruleset.load().enabled
              if hasattr(app.ruleset, "load") else True,
              "aturan tersimpan ke berkas dengan enabled=true")
        saved = json.load(open(aw.rules_path(), encoding="utf-8"))
        check(saved.get("enabled") is True, f"berkas aturan menyimpan enabled: {saved}")
        app.auto["switch"].deselect()
        app.toggle_auto()
        pump(app, 4)
        check(app.watcher is None or not app.watcher.is_alive(),
              "toggle_auto mematikan pengawas")
        check("pengawas berhenti" in app.status.cget("text").lower()
              or "dinonaktifkan" in app.status.cget("text").lower(),
              f"status menyebut pengawas berhenti: {app.status.cget('text')!r}")

        # ---------- 5. syarat auto-switch ----------
        app.mouse = None
        app.say("")
        app._apply_auto_profile("p.json")
        check("tidak terhubung" in app.status.cget("text"),
              f"tanpa mouse dilewati: {app.status.cget('text')!r}")

        app.mouse = FakeMouse()
        app._busy = True
        app.say("")
        app._apply_auto_profile("p.json")
        check("sibuk" in app.status.cget("text"),
              f"saat sibuk dilewati: {app.status.cget('text')!r}")
        app._busy = False

        with open(os.path.join(tmp, "p.json"), "w", encoding="utf-8") as fh:
            json.dump(profile(), fh)

        app._set_base_from_mouse(as_session=True)
        pump(app, 6)
        app.draft.config["debounce"] = 9        # suntingan belum diterapkan
        app.refresh_dirty()
        app.say("")
        app._apply_auto_profile("p.json")
        check("ditahan" in app.status.cget("text"),
              f"draf kotor -> auto-switch ditahan: {app.status.cget('text')!r}")
        check(app.mouse.calls.count("write_buttons") == 0,
              f"tidak ada yang ditulis saat ditahan: {app.mouse.calls}")

        # ---------- 6. auto-switch berhasil -> base ikut mouse ----------
        app.reload_draft(silent=True)
        app.mouse.calls.clear()
        app._apply_auto_profile("p.json")
        pump(app, 60)
        check("macro_blok" in app.mouse.calls,
              f"isi macro ikut ditulis saat auto-switch: {app.mouse.calls}")
        check(app.mouse.cfg.rate_wireless == 2,
              f"konfigurasi profil terpasang: rate={app.mouse.cfg.rate_wireless}")
        check(not app.draft.is_dirty(app.base),
              f"draf bersih sesudah auto-switch: {app.draft.lines(app.base)}")
        check("diterapkan" in app.status.cget("text").lower(),
              f"status melaporkan: {app.status.cget('text')!r}")

        # profil rusak saat auto-switch -> dibatalkan, tidak menulis apa pun
        with open(os.path.join(tmp, "bad.json"), "w", encoding="utf-8") as fh:
            json.dump(profile(macros=[macro_json(slot=9)]), fh)
        app.mouse.calls.clear()
        app.say("")
        app._apply_auto_profile("bad.json")
        pump(app, 20)
        check(not app.mouse.calls and "rusak" in app.status.cget("text"),
              f"profil rusak dibatalkan tanpa menulis: {app.mouse.calls} / "
              f"{app.status.cget('text')!r}")

        # ---------- 7. export/import membawa macro ----------
        app.mouse = FakeMouse()
        app._set_base_from_mouse(as_session=True)
        pump(app, 6)
        lib_macro = mc.Macro("Spam", slot=2, loop="ulang",
                             actions=[mc.Action("A", "down", 10),
                                      mc.Action("A", "up", 20)])
        app.library.add(lib_macro)
        app.library.save()
        app.draft.buttons[4] = mc.trigger_mapping(lib_macro)
        app.export_profile()
        pump(app, 6)
        with open(os.path.join(tmp, "p.json"), encoding="utf-8") as fh:
            exported = json.load(fh)
        check(len(exported.get("macros") or []) == 1
              and exported["macros"][0]["slot"] == 2,
              f"ekspor membawa definisi macro slot 2: {exported.get('macros')}")

        app.draft.pending_macros.clear()
        app.load_profile_into_draft("p.json")
        pump(app, 4)
        check(2 in app.draft.pending_macros,
              f"impor menaruh macro di pending draf: "
              f"{list(app.draft.pending_macros)}")

    finally:
        v2.messagebox.askyesno = real_ask
        v2.messagebox.showerror = real_err
        aw.profiles_dir = real_profiles          # type: ignore[assignment]
        aw.rules_path = real_rules               # type: ignore[assignment]
        v2.aw.profiles_dir = real_profiles
        v2.aw.rules_path = real_rules
        app.on_close(force=True)

    print()
    if fails:
        print(f"{len(fails)} GAGAL:")
        for f in fails:
            print("  -", f)
        return 1
    print("LULUS — pengawas auto-switch v2 + macro di profil (perangkat tidak disentuh)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
