"""Uji Fase 4: satu instance, notifikasi async mouse, dan log.

Yang diperiksa:
  - mutex single-instance menolak instance kedua dan melepas saat release
  - log membuat file, menulis baris berwaktu, dan berputar saat besar
  - iris_hid meneruskan laporan async 0x12 ke callback on_notify
    (diuji dengan report sintetis, bentuknya sama dengan yang dikirim mouse)
  - App benar-benar memasang callback itu (bukan `IrisV2()` tanpa on_notify)
  - tombol DPI di mouse menggeser `base.cur_dpi` TANPA menandai draf kotor
    (inilah bug yang membuat Terapkan menulis balik tingkat lama)
  - suntingan pengguna pada tingkat aktif tidak hilang saat mouse ikut berubah

Tidak ada penulisan ke mouse: semua jalur tulis di sini hanya draf/memori.
"""
from __future__ import annotations

import os
import time

fails: list[str] = []


def check(cond, msg):
    print(("OK   " if cond else "GAGAL") + ": " + msg)
    if not cond:
        fails.append(msg)


def pump(app, seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def dr_keys():
    import draft as dr
    return dr.PERF_KEYS


def main() -> int:
    import irislog
    import single

    # ---- 1. log ----
    import tempfile
    tmp = os.path.join(tempfile.mkdtemp(prefix="irislog-"), "iris.log")
    irislog._ready = False
    irislog._path = None
    p = irislog.setup(tmp)
    check(p == tmp, f"log memakai path yang diminta: {p}")
    irislog.log("baris uji 1")
    irislog.log("baris uji 2")
    with open(tmp, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    check(len(lines) == 2, f"dua baris tertulis: {len(lines)}")
    check(lines[0][:4].isdigit() and "baris uji 1" in lines[0],
          f"baris berwaktu: {lines[0]!r}")

    # putaran: file besar dipindah ke .1
    with open(tmp, "a", encoding="utf-8") as fh:
        fh.write("x" * (irislog.MAX_BYTES + 10))
    irislog.log("setelah putaran")
    check(os.path.exists(tmp + ".1"), "log lama diputar ke iris.log.1")
    check(os.path.getsize(tmp) < irislog.MAX_BYTES, "log baru lebih kecil dari batas")

    # ---- 2. single instance ----
    first = single.acquire()
    check(first, "instance pertama diterima")
    second = single.acquire()
    check(not second, "instance kedua ditolak saat mutex masih dipegang")
    single.release()
    third = single.acquire()
    check(third, "setelah release, instance baru diterima lagi")
    single.release()

    # ---- 3. iris_hid meneruskan laporan async ----
    import iris_hid as ih

    got: list[tuple[str, dict]] = []
    mouse = ih.IrisV2(on_notify=lambda kind, data: got.append((kind, data)))
    # keadaan perangkat tiruan supaya draf punya isi (tanpa membuka HID)
    mouse.connected = True
    mouse.dpi = [ih.DpiSlot(d, (255, 255, 255)) for d in (400, 800, 1600)]
    mouse.buttons = [[1, 1, 0], [1, 2, 0], [1, 4, 0], [1, 8, 0], [1, 16, 0], [0, 0, 0]]
    cfg = ih.Config()
    cfg.raw = bytearray(31)
    cfg.max_dpi, cfg.cur_dpi = 3, 0
    cfg.rate_wireless, cfg.rate_usb = 1, 1
    for k in dr_keys():
        setattr(cfg, k, 0)
    mouse.config = cfg
    # bentuk laporan 0x12 sub 0xC1: [report_id, CMD, ?, sub, index, ...]
    report = bytes([ih.REPORT_ID, ih.CMD_NOTIFY, 0x05, 0xC1, 0x00]) + b"\x00" * 59
    mouse._handle_notify(report)
    check(got and got[-1][0] == "dpi" and got[-1][1]["index"] == 0,
          f"laporan DPI diteruskan ke callback: {got[-1] if got else None}")
    check(mouse.config.cur_dpi == 0, f"state internal ikut diperbarui: {mouse.config.cur_dpi}")

    batt = bytes([ih.REPORT_ID, ih.CMD_NOTIFY, 0x06, 0xC4, 14, 0, 1]) + b"\x00" * 57
    mouse._handle_notify(batt)
    check(got[-1][0] == "battery" and got[-1][1]["power"] == 14,
          f"laporan baterai diteruskan: {got[-1]}")

    rate = bytes([ih.REPORT_ID, ih.CMD_NOTIFY, 0x06, 0xC2, 2, 1]) + b"\x00" * 58
    mouse._handle_notify(rate)
    check(got[-1][0] == "rate" and got[-1][1]["wireless"] == 2,
          f"laporan polling diteruskan: {got[-1]}")

    # ---- 4. App memasang callback (bukan IrisV2() tanpa on_notify) ----
    import inspect
    import irisstudio
    src = inspect.getsource(irisstudio.App.connect)
    check("on_notify=self._hid_notify" in src,
          "App.connect membuat IrisV2 dengan on_notify=self._hid_notify")

    # ---- 5. tombol DPI di mouse menggeser base tanpa mengotori draf ----
    real_connect = irisstudio.App.connect
    irisstudio.App.connect = lambda self: None        # jangan buka HID
    irisstudio.App.start_tray = lambda self: None
    irisstudio.App.start_watcher = lambda self: None
    app = irisstudio.App()
    pump(app, 0.8)

    # tiru keadaan terhubung tanpa perangkat
    app.mouse = mouse
    app._set_base_from_mouse(as_session=True)
    pump(app, 0.2)
    base0 = app.base.cur_dpi
    idx = (base0 + 1) % max(1, app.base.max_dpi)
    app._on_hid_notify("dpi", {"index": idx})
    pump(app, 0.2)
    check(app.base.cur_dpi == idx,
          f"base mengikuti tingkat aktif baru dari mouse: {base0} -> {app.base.cur_dpi}")
    check(app.draft.cur_dpi == idx, "draf ikut saat tidak ada suntingan lain")
    check(not app.draft.is_dirty(app.base),
          "draf tetap bersih: perubahan dari mouse bukan 'belum disimpan'")
    check(app.btn_apply.cget("state") == "disabled",
          "tombol Terapkan tetap nonaktif setelah mouse sendiri yang berubah")

    # ---- 6. suntingan tingkat aktif milik pengguna tidak hilang ----
    app.draft.cur_dpi = (idx + 1) % max(1, app.draft.max_dpi)
    app.refresh_dirty()
    mine = app.draft.cur_dpi
    other = (idx + 2) % max(1, app.base.max_dpi)
    app._on_hid_notify("dpi", {"index": other})
    pump(app, 0.2)
    check(app.draft.cur_dpi == mine,
          f"pilihan pengguna di draf dipertahankan: {app.draft.cur_dpi} == {mine}")
    check(app.base.cur_dpi == other, f"base tetap mengikuti mouse: {app.base.cur_dpi}")
    check(app.draft.is_dirty(app.base), "draf tetap tercatat kotor (memang ada selisih)")

    # ---- 7. laporan reset memicu muat ulang, bukan diam ----
    called: list[str] = []
    app.reload = lambda silent=False: called.append("reload")
    app._on_hid_notify("reset", {})
    check(called == ["reload"], f"laporan reset memuat ulang dari mouse: {called}")

    # ---- 8. pengaman: base basi tidak boleh menimpa tingkat DPI mouse ----
    # Skenario nyata: tombol DPI di mouse memindah tingkat aktif tanpa laporan
    # async (terbukti di probe: firmware hanya melaporkan baterai). Tanpa baca
    # ulang sebelum menulis, Terapkan mengirim kembali tingkat lama.
    class FakeMouse:
        def __init__(self, cur):
            self.cfg = ih.Config()
            self.cfg.raw = bytearray(31)
            self.cfg.max_dpi, self.cfg.cur_dpi = 2, cur
            self.cfg.rate_wireless, self.cfg.rate_usb = 1, 1
            for k in dr_keys():
                setattr(self.cfg, k, 0)
            self.dpi = [ih.DpiSlot(d, (255, 255, 255)) for d in (400, 800)]
            self.buttons = [[1, 1, 0], [1, 2, 0], [1, 4, 0], [1, 8, 0], [1, 16, 0], [0, 0, 0]]
            self.connected = True
            self.written = {}
            self.rgb = None
            self.info = ih.Info()

        def read_config(self):
            return self.cfg

        @property
        def config(self):
            return self.cfg

        def write_config(self, **kw):
            self.written.update(kw)

        def write_dpi(self, slots):
            pass

        def write_buttons(self, b):
            pass

    fake = FakeMouse(cur=1)              # mouse SUDAH di tingkat 2
    app.mouse = fake
    app._set_base_from_mouse(as_session=True)
    pump(app, 0.2)
    check(app.base.cur_dpi == 1, f"base awal dari mouse: {app.base.cur_dpi}")

    # pengguna mengubah sesuatu yang lain (bukan tingkat aktif), lalu mouse
    # sendiri berpindah tingkat TANPA laporan async
    app.draft.config["debounce"] = 7
    fake.cfg.cur_dpi = 0                 # perangkat pindah, aplikasi tidak tahu
    app.refresh_dirty()

    import irisstudio as _st
    keep_ask = _st.messagebox.askyesno
    _st.messagebox.askyesno = lambda *a, **k: True
    try:
        app.apply_draft()
        pump(app, 1.5)
    finally:
        _st.messagebox.askyesno = keep_ask

    check("cur_dpi" not in fake.written or fake.written.get("cur_dpi") == 0,
          f"tingkat aktif lama TIDAK ditulis balik ke mouse: {fake.written}")
    check(fake.written.get("debounce") == 7,
          f"perubahan yang diminta pengguna tetap terkirim: {fake.written.get('debounce')}")
    check(app.base.cur_dpi == 0,
          f"base ikut keadaan mouse setelah baca ulang: {app.base.cur_dpi}")

    # ---- 9. kebalikannya: kalau PENGGUNA yang memindah tingkat, tetap ditulis ----
    fake2 = FakeMouse(cur=1)
    app.mouse = fake2
    app._set_base_from_mouse(as_session=True)
    pump(app, 0.2)
    app.draft.cur_dpi = 0                # pengguna memilih tingkat 1
    app.refresh_dirty()
    keep_ask = _st.messagebox.askyesno
    _st.messagebox.askyesno = lambda *a, **k: True
    try:
        app.apply_draft()
        pump(app, 1.5)
    finally:
        _st.messagebox.askyesno = keep_ask
    check(fake2.written.get("cur_dpi") == 0,
          f"pilihan tingkat aktif pengguna tetap dikirim: {fake2.written}")

    app.destroy()
    irisstudio.App.connect = real_connect

    print()
    if fails:
        print(f"{len(fails)} GAGAL:")
        for m in fails:
            print("  -", m)
        return 1
    print("LULUS — semua pemeriksaan Fase 4 lewat (mouse tidak ditulis)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
