"""Uji jalur tulis v2 (`apply_draft`) memakai mouse palsu — perangkat tidak disentuh.

Yang diperiksa, semuanya hal yang kalau salah membuat mouse tidak bisa dipakai
atau setelan "kembali sendiri":

  1. tanpa koneksi  -> menolak, tidak ada yang ditulis
  2. tanpa perubahan -> menolak
  3. urutan tulis   -> isi macro DULU, baru mapping tombol
  4. base basi      -> cur_dpi milik mouse tidak ditimpa nilai lama
  5. pilihan pengguna -> cur_dpi TETAP dikirim kalau memang dia yang pindah
  6. pengaman Kiri  -> mapping tanpa klik kiri ditolak sebelum menulis
  7. mapping rusak  -> ditolak sebelum satu byte pun masuk
  8. sesudah sukses -> base ikut isi mouse, draf jadi bersih

Jalankan: py -3.12 test_ctk_apply.py
"""
from __future__ import annotations

import sys

import irisstudio_ctk as v2
import iris_hid as ih
import macro as mc


def pump(app, n: int = 40):
    """Jalankan loop Tk sungguhan selama n * ~30 ms supaya `_drain_ui` ikut
    berputar. `update()` dalam loop rapat tidak memberi waktu antrean 30 ms
    untuk menyala, jadi hasil worker thread tidak pernah sampai."""
    import time
    end = time.time() + n * 0.03
    while time.time() < end:
        app.update()
        time.sleep(0.005)


def keys():
    from draft import PERF_KEYS
    return PERF_KEYS


class FakeMouse:
    """Cukup mirip IrisV2 untuk jalur tulis; mencatat urutan panggilan."""

    def __init__(self, cur=0, max_dpi=5):
        self.cfg = ih.Config()
        self.cfg.raw = bytearray(31)
        self.cfg.max_dpi, self.cfg.cur_dpi = max_dpi, cur
        self.cfg.rate_wireless, self.cfg.rate_usb = 1, 1
        for k in keys():
            setattr(self.cfg, k, 0)
        self.dpi = [ih.DpiSlot(d, (255, 255, 255))
                    for d in (400, 800, 1600, 3200, 6400, 6400)]
        self.buttons = [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [1, 16, 0],
                        [2, 1, 0]]
        self.rgb = (1, 128, 3)
        self.connected = True
        self.info = ih.Info()
        self.calls: list[str] = []
        self.written: dict = {}

    def read_config(self):
        self.calls.append("read_config")
        return self.cfg

    def _send_write(self, cmd, payload, what="", attempts=1, flush=False):
        """Jalur yang dipakai macro.write_macro (CMD 0x20)."""
        self.calls.append("write_macro_block")
        return bytes([0x00, cmd, len(payload), 0x00])

    @property
    def config(self):
        return self.cfg

    def write_config(self, **kw):
        self.calls.append("write_config")
        self.written.update(kw)
        for k, v in kw.items():
            setattr(self.cfg, k, v)

    def write_dpi(self, slots):
        self.calls.append("write_dpi")
        self.dpi = [ih.DpiSlot(s.dpi, tuple(s.rgb)) for s in slots]
        self.cfg.max_dpi = len(slots)

    def write_buttons(self, b):
        self.calls.append("write_buttons")
        if getattr(self, "fail_buttons", False):
            raise RuntimeError("firmware menolak mapping (uji)")
        self.buttons = [list(x) for x in b]

    def refresh_all(self):
        self.calls.append("refresh_all")
        return True

    def write_rgb(self, eff, br, sp):
        self.calls.append("write_rgb")
        self.rgb = (eff, br, sp)


def main() -> int:
    fails: list[str] = []

    def check(cond, msg):
        print(("  ok   " if cond else "  GAGAL ") + msg)
        if not cond:
            fails.append(msg)

    app = v2.Shell()
    pump(app, 20)

    # pesan tidak boleh muncul di tengah tes
    asked: list[str] = []
    real_ask = v2.messagebox.askyesno
    real_err = v2.messagebox.showerror
    v2.messagebox.askyesno = lambda *a, **k: (asked.append(a[1]), True)[1]
    errors: list[str] = []
    v2.messagebox.showerror = lambda *a, **k: errors.append(a[1])

    try:
        # ---- 1. tanpa koneksi -> menolak ----
        app.mouse = None
        app.draft.config["debounce"] = 5
        app.refresh_dirty()
        app.apply_draft()
        pump(app, 6)
        check(not app._busy and "belum terhubung" in app.status.cget("text"),
              f"tanpa koneksi menolak dengan kalimat jelas: {app.status.cget('text')!r}")

        # ---- 2. tanpa perubahan -> menolak ----
        fake = FakeMouse(cur=1)
        app.mouse = fake
        app._set_base_from_mouse(as_session=True)
        pump(app, 6)
        n_ask = len(asked)
        app.apply_draft()
        pump(app, 6)
        check(len(asked) == n_ask and not fake.calls,
              "tanpa perubahan tidak ada dialog dan tidak ada tulisan")

        # ---- 3. urutan: macro sebelum tombol ----
        m = mc.Macro("Tes", slot=1, loop="ulang")
        m.actions = [mc.Action("A", "down", 20), mc.Action("A", "up", 20)]
        app.draft.pending_macros = {1: m}
        app.draft.buttons[3] = mc.trigger_mapping(m)
        app.refresh_dirty()
        fake.calls.clear()
        app.apply_draft()
        pump(app, 60)
        check(fake.calls[:1] == ["read_config"],
              f"baca ulang sebelum menulis: {fake.calls[:3]}")
        i_macro = (fake.calls.index("write_macro_block")
                   if "write_macro_block" in fake.calls else None)
        i_btn = fake.calls.index("write_buttons") if "write_buttons" in fake.calls else None
        check(i_macro is not None, f"isi macro ditulis: {fake.calls}")
        check(i_btn is not None, f"mapping tombol ditulis: {fake.calls}")
        check(i_macro is not None and i_btn is not None and i_macro < i_btn,
              f"isi macro ditulis SEBELUM mapping tombol: {fake.calls}")
        check(app.draft.pending_macros == {}, "pending macro dikosongkan setelah sukses")
        check("Diterapkan" in app.status.cget("text"),
              f"status melaporkan hasil: {app.status.cget('text')!r}")

        # ---- 4. base basi: cur_dpi mouse tidak ditimpa ----
        fake2 = FakeMouse(cur=1)          # mouse di tingkat 2
        app.mouse = fake2
        app._set_base_from_mouse(as_session=True)
        pump(app, 6)
        app.draft.config["debounce"] = 7   # ubah hal lain, bukan tingkat aktif
        fake2.cfg.cur_dpi = 0              # mouse pindah sendiri, tanpa laporan
        app.refresh_dirty()
        app.apply_draft()
        pump(app, 40)
        check(fake2.written.get("debounce") == 7,
              f"perubahan pengguna tetap terkirim: {fake2.written}")
        check("cur_dpi" not in fake2.written,
              f"tingkat aktif lama TIDAK ditulis balik: {fake2.written}")
        check(app.base.cur_dpi == 0,
              f"base ikut keadaan mouse: {app.base.cur_dpi}")

        # ---- 5. pengguna yang memindah tingkat -> tetap ditulis ----
        fake3 = FakeMouse(cur=1)
        app.mouse = fake3
        app._set_base_from_mouse(as_session=True)
        pump(app, 6)
        app.draft.cur_dpi = 0
        app.refresh_dirty()
        app.apply_draft()
        pump(app, 40)
        check(fake3.written.get("cur_dpi") == 0,
              f"pilihan tingkat aktif pengguna dikirim: {fake3.written}")

        # ---- 6. pengaman klik kiri ----
        fake4 = FakeMouse(cur=0)
        app.mouse = fake4
        app._set_base_from_mouse(as_session=True)
        pump(app, 6)
        errors.clear()
        app.draft.buttons[0] = [0, 0, 0]
        app.refresh_dirty()
        app.apply_draft()
        pump(app, 20)
        check(not fake4.calls,
              f"mapping tanpa klik kiri ditolak sebelum menulis: {fake4.calls}")
        check(any("Kiri" in e for e in errors), f"alasannya disebut: {errors}")

        # ---- 7. mapping rusak ----
        app.draft.buttons[0] = [1, 1, 0]
        app.draft.buttons[1] = [1, "Maju", 0]
        app.refresh_dirty()
        fake4.calls.clear()
        app.apply_draft()
        pump(app, 20)
        check(not fake4.calls,
              f"mapping rusak ditolak sebelum menulis: {fake4.calls}")

        # ---- 8. sesudah sukses draf bersih ----
        app.draft.buttons[1] = [1, 4, 0]
        app.draft.config["lod"] = 1
        app.refresh_dirty()
        app.apply_draft()
        pump(app, 60)
        check(not app.draft.is_dirty(app.base),
              f"draf bersih setelah diterapkan: {app.draft.lines(app.base)}")
        check(app.btn_apply.cget("state") == "disabled",
              "tombol Terapkan mati lagi saat tidak ada perubahan")

        # ---- 9. gagal di tengah -> baca ulang dari mouse, bukan dari base ----
        fake5 = FakeMouse(cur=0)
        app.mouse = fake5
        app._set_base_from_mouse(as_session=True)
        pump(app, 6)
        app.draft.config["debounce"] = 9
        app.draft.buttons[2] = [5, 0, 0]
        app.refresh_dirty()
        fake5.fail_buttons = True
        fake5.calls.clear()
        app.apply_draft()
        pump(app, 60)
        check("refresh_all" in fake5.calls,
              f"gagal menulis -> membaca ulang dari mouse: {fake5.calls}")
        check("Gagal menerapkan" in app.status.cget("text"),
              f"kegagalan dilaporkan, bukan didiamkan: {app.status.cget('text')!r}")
        check(not app._busy, "aplikasi tidak terkunci setelah gagal")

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
    print("LULUS — jalur tulis v2 lewat semua pemeriksaan (perangkat tidak disentuh)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
