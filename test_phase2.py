"""Uji Fase 2: preset dan undo/redo, lewat widget GUI asli.

Urutan yang diuji:
  1. preset mengisi draf, mouse TIDAK berubah, tombol tidak tersentuh
  2. undo membatalkan seluruh preset dalam satu langkah (bukan per field)
  3. redo mengembalikannya
  4. geseran slider berturut-turut digabung jadi satu langkah undo
  5. Terapkan menulis ke mouse, lalu riwayat di-reset (undo nonaktif)
  6. keadaan mouse dipulihkan persis seperti sebelum tes
"""
import time

import draft as dr
import iris_hid as ih
import irisstudio as gui
import preset as ps

ASK = gui.messagebox.askyesno


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def wait_done(app, limit=120.0, prefix=("Diterapkan", "Gagal")):
    end = time.time() + limit
    last = ""
    while time.time() < end:
        app.update()
        time.sleep(0.02)
        txt = app.status.cget("text")
        if txt and txt != last:
            print("   status:", txt)
            last = txt
        if txt.startswith(prefix):
            return txt
    raise AssertionError(f"terlalu lama: status terakhir {last!r}")


def snapshot(m):
    """Semua yang bisa ditulis ulang, termasuk max_dpi/cur_dpi.

    `max_dpi` dan `cur_dpi` ikut disimpan: keduanya bagian dari CMD 0x18 yang
    ditulis `write_config`. Kalau tidak ikut dipulihkan, tes ini meninggalkan
    mouse dengan jumlah tingkat DPI preset terakhir — kebocoran state yang
    sempat terjadi dan hanya terlihat sebagai "max 3" pada run berikutnya.
    """
    cfg = {k: getattr(m.config, k) for k in dr.PERF_KEYS}
    cfg["max_dpi"] = m.config.max_dpi
    cfg["cur_dpi"] = m.config.cur_dpi
    return ([(s.dpi, tuple(s.rgb)) for s in m.dpi],
            [list(b) for b in m.buttons],
            cfg)


app = gui.App()
pump(app, 5.0)
assert app.mouse and app.mouse.connected, "mouse tidak terhubung"
orig = snapshot(app.mouse)
orig_rgb = app.mouse.rgb
print("awal:", orig[0][:2], "| tombol:", orig[1])

gui.messagebox.askyesno = lambda *a, **k: True
try:
    # ---------- 1. halaman Ringkasan punya blok preset ----------
    app.show("home")
    pump(app, 0.3)
    assert hasattr(app, "preset_btns") and len(app.preset_btns) == 4, "tombol preset tidak ada"
    print("preset tersedia:", [p.name for p in ps.PRESETS])

    app.preview_preset("fps")
    pump(app, 0.2)
    print("catatan preset:", app.preset_note.cget("text")[:120])

    before_buttons = [list(b) for b in app.draft.buttons]
    app.apply_preset("fps")
    pump(app, 0.4)
    print("draf setelah preset fps: DPI", [s.dpi for s in app.draft.dpi],
          "| max", app.draft.max_dpi, "| rate", app.draft.config.get("rate_wireless"),
          "| rgb", app.draft.rgb)
    assert app.draft.dpi[0].dpi == 400 and app.draft.max_dpi == 3
    assert app.draft.config["debounce"] == 2 and app.draft.config["motion_sync"] == 1
    assert app.draft.rgb == (1, 255, 5)
    assert [list(b) for b in app.draft.buttons] == before_buttons, "preset mengubah tombol!"
    assert [list(b) for b in app.mouse.buttons] == orig[1], "tombol di mouse berubah"
    assert app.mouse.dpi[0].dpi == orig[0][0][0], "mouse berubah padahal belum Terapkan"
    assert app.mouse.config.debounce == orig[2]["debounce"]
    assert app.preset_marks["fps"].cget("text").startswith("●"), "penanda preset tidak muncul"
    print("bilah:", app.dirty_title.cget("text"))
    print("undo label:", app.btn_undo.cget("state"), "|", app.lbl_hist.cget("text"))

    # ---------- 2. satu undo membatalkan seluruh preset ----------
    n_before = app.history.depth()
    app.undo()
    pump(app, 0.3)
    print("setelah undo: DPI", [s.dpi for s in app.draft.dpi], "| max", app.draft.max_dpi,
          "| rgb", app.draft.rgb, "| depth", app.history.depth(), "(sebelum", n_before, ")")
    assert app.draft.dpi[0].dpi == orig[0][0][0], "undo tidak mengembalikan DPI"
    assert app.draft.config["debounce"] == orig[2]["debounce"], "undo tidak mengembalikan performa"
    assert not app.draft.is_dirty(app.base), "draf masih kotor setelah undo penuh"

    # ---------- 3. redo ----------
    app.redo()
    pump(app, 0.3)
    assert app.draft.dpi[0].dpi == 400 and app.draft.config["debounce"] == 2
    print("redo OK, draf kembali ke preset fps")

    # ---------- 4. geseran slider digabung ----------
    app.undo()          # kembali bersih dulu
    pump(app, 0.3)
    app.show("dpi")
    pump(app, 0.2)
    depth0 = app.history.depth()
    for v in (500, 550, 600, 650, 700, 750):
        app.dpi_sliders[1].set(v, notify=True)
        pump(app, 0.05)
    print("setelah 6 geseran: DPI[1]", app.draft.dpi[1].dpi, "| depth", app.history.depth(),
          "(awal", depth0, ")")
    assert app.history.depth() - depth0 == 1, "geseran tidak digabung jadi satu langkah"
    assert app.draft.dpi[1].dpi == 750
    app.undo()
    pump(app, 0.3)
    print("setelah undo geseran: DPI[1]", app.draft.dpi[1].dpi)
    assert app.draft.dpi[1].dpi == orig[0][1][0], "undo tidak mengembalikan seluruh geseran"

    # ---------- 5. Terapkan: mouse berubah, riwayat di-reset ----------
    app.apply_preset("office")
    pump(app, 0.3)
    app.apply_draft()
    wait_done(app, 150)
    print("mouse setelah Terapkan: DPI", app.mouse.dpi[0].dpi, "| rate",
          app.mouse.config.rate_wireless, "| rgb", app.mouse.rgb)
    assert app.mouse.dpi[0].dpi == 800
    assert app.mouse.config.rate_wireless == 2
    assert app.mouse.rgb == (1, 16, 1)
    assert not app.history.can_undo(), "riwayat tidak di-reset setelah Terapkan"
    assert app.btn_undo.cget("state") == "disabled"
    print("OK: riwayat bersih setelah Terapkan, bilah:", app.dirty_title.cget("text"))

    # ---------- 6. impor profil juga bisa diurungkan ----------
    app.show("dpi")
    pump(app, 0.2)
    app.dpi_sliders[0].set(1000, notify=True)
    pump(app, 0.2)
    assert app.history.can_undo()
    app.undo()
    pump(app, 0.2)
    assert app.draft.dpi[0].dpi == 800
    print("OK: undo setelah Terapkan bekerja pada perubahan baru")
finally:
    gui.messagebox.askyesno = ASK

# ---------- pulihkan mouse ----------
# max_dpi lebih dulu: jumlah tingkat menentukan berapa slot DPI yang dipakai
app.mouse.write_config(max_dpi=orig[2]["max_dpi"], cur_dpi=orig[2]["cur_dpi"])
app.mouse.write_dpi([ih.DpiSlot(d, c) for d, c in orig[0]])
app.mouse.write_config(**orig[2])
app.mouse.write_buttons(orig[1])
if orig_rgb:
    app.mouse.write_rgb(*orig_rgb)
now = snapshot(app.mouse)
same = now[0] == orig[0] and now[1] == orig[1] and now[2] == orig[2]
print("max_dpi:", now[2]["max_dpi"], "->", orig[2]["max_dpi"], "| cur_dpi:",
      now[2]["cur_dpi"], "->", orig[2]["cur_dpi"])
print("dipulihkan:", same, "| rgb:", app.mouse.rgb == orig_rgb if orig_rgb else "n/a")
if orig_rgb is None:
    # Firmware tidak menyediakan pembacaan state lampu, jadi lampu SEBELUM tes
    # tidak diketahui dan tidak bisa dikembalikan. Tes ini menulis lampu preset,
    # jadi sebutkan apa yang tertinggal di mouse — jangan diamkan.
    print("PERHATIAN: state lampu awal tidak bisa dibaca; setelah tes lampu mouse "
          "berada di efek preset terakhir yang diterapkan.")
assert same, "keadaan awal tidak pulih"
app.on_close()
print("\nLULUS")
