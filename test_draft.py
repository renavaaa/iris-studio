"""Uji Fase 1: draf, Terapkan, Batal, dan 'kembalikan ke saat dibuka'.

Semua uji memakai widget GUI asli (bukan API langsung), membaca isi mouse
sebelum dan sesudah, lalu mengembalikan keadaan awal. Jalankan hanya dengan
mouse terpasang.
"""
import time

import draft as dr
import iris_hid as ih
import irisstudio as gui


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def wait_done(app, limit=60.0):
    """Pump sampai status bilah menunjukkan selesai, lalu kembalikan teksnya."""
    end = time.time() + limit
    last = ""
    while time.time() < end:
        app.update()
        time.sleep(0.02)
        txt = app.status.cget("text")
        if txt and txt != last:
            print("   status:", txt)
            last = txt
        if txt.startswith("Diterapkan") or txt.startswith("Gagal"):
            return txt
    raise AssertionError(f"terlalu lama: status terakhir {last!r}")


def snapshot(m):
    return ([ (s.dpi, tuple(s.rgb)) for s in m.dpi ],
            [list(b) for b in m.buttons],
            dict((k, getattr(m.config, k)) for k in dr.PERF_KEYS))


app = gui.App()
pump(app, 5.0)
assert app.mouse and app.mouse.connected, "mouse tidak terhubung"

orig = snapshot(app.mouse)
orig_rgb = app.mouse.rgb
print("awal:", orig[0][:2], orig[1], "dirty:", app.draft.is_dirty(app.base))
assert not app.draft.is_dirty(app.base), "draf awal seharusnya bersih"

# ---------- 1. ubah DPI di widget: mouse TIDAK boleh berubah ----------
app.show("dpi")
pump(app, 0.3)
sl = app.dpi_sliders[0]
sl._entry.delete(0, "end")
sl._entry.insert(0, "1234")
app.dpi_entry(0, sl._entry)
pump(app, 0.4)
print("draf DPI[0]:", app.draft.dpi[0].dpi, "| mouse:", app.mouse.dpi[0].dpi)
assert app.draft.dpi[0].dpi == 1250
assert app.mouse.dpi[0].dpi == orig[0][0][0], "mouse berubah padahal belum Terapkan"
assert app.draft.is_dirty(app.base)
assert "DPI" in app.draft.sections(app.base)
print("judul bilah:", app.dirty_title.cget("text"))
print("baris perubahan:", app.draft.lines(app.base))

# ---------- 2. Batal: draf kembali sama dengan mouse ----------
app.discard_draft()
pump(app, 0.3)
assert not app.draft.is_dirty(app.base), "Batal tidak membersihkan draf"
assert app.draft.dpi[0].dpi == orig[0][0][0]
print("OK Batal:", app.dirty_title.cget("text"))

# ---------- 3. ubah performa + lampu, lalu Terapkan ----------
app.show("perf")
pump(app, 0.3)
app.cb_rate_w.set("500 Hz")
app.perf_changed("rate_wireless")
app.sl_debounce.set(12)
app.perf_changed("debounce", 12)
app.show("rgb")
pump(app, 0.2)
app.cb_effect.set("Napas")
app.cb_bright.set("Terang")
app.rgb_changed()
pump(app, 0.3)
print("draf:", app.draft.config.get("rate_wireless"), app.draft.config.get("debounce"),
      app.draft.rgb)
assert app.mouse.config.rate_wireless == orig[2]["rate_wireless"], "mouse berubah sebelum Terapkan"
print("sebelum Terapkan, mouse:", app.mouse.config.rate_wireless, app.mouse.rgb)

with_prompt_ok = True
_orig_ask = gui.messagebox.askyesno
gui.messagebox.askyesno = lambda *a, **k: with_prompt_ok
try:
    app.apply_draft()
    wait_done(app, 90)
finally:
    gui.messagebox.askyesno = _orig_ask
print("setelah Terapkan, mouse:", app.mouse.config.rate_wireless,
      app.mouse.config.debounce, app.mouse.rgb, "| status:", app.status.cget("text"))
assert app.mouse.config.rate_wireless == 2, "polling tidak masuk ke mouse"
assert app.mouse.config.debounce == 12
assert app.mouse.rgb == (2, 255, 3), app.mouse.rgb
assert not app.draft.is_dirty(app.base), "draf masih kotor setelah Terapkan"
print("OK Terapkan; bilah:", app.dirty_title.cget("text"))

# ---------- 4. sesi: ubah, lalu kembali ke saat dibuka ----------
app.show("perf")
pump(app, 0.2)
app.cb_lod.set("2 mm")
app.perf_changed("lod")
pump(app, 0.2)
assert app.draft.config["lod"] == 2
gui.messagebox.askyesno, keep = (lambda *a, **k: True), gui.messagebox.askyesno
try:
    app.revert_to_session()
finally:
    gui.messagebox.askyesno = keep
pump(app, 0.3)
print("setelah Kembalikan ke saat dibuka, LOD draf:", app.draft.config["lod"],
      "| mouse:", app.mouse.config.lod)
assert app.draft.config["lod"] == orig[2]["lod"], "draf tidak kembali ke keadaan sesi"

# ---------- 5. muat ulang dari mouse membersihkan draf ----------
app.cb_lod.set("2 mm")
app.perf_changed("lod")
pump(app, 0.2)
gui.messagebox.askyesno, keep = (lambda *a, **k: True), gui.messagebox.askyesno
try:
    app.reload()
finally:
    gui.messagebox.askyesno = keep
pump(app, 6.0)
print("   status Muat ulang:", app.status.cget("text"))
assert not app.draft.is_dirty(app.base), "Muat ulang tidak menyegarkan draf"
print("OK Muat ulang:", app.dirty_title.cget("text"))

# ---------- 6. macro: pasang ke draf, mouse belum berubah ----------
app.show("macro")
pump(app, 0.3)
app.macro_new()
pump(app, 0.2)
app.mc_name.delete(0, "end")
app.mc_name.insert(0, "uji-fase1-" + str(int(time.time())))
app.mc_text.delete(0, "end")
app.mc_text.insert(0, "x")
app.macro_from_text()
pump(app, 0.3)
m = app.current_macro()
assert m is not None and m.actions
app.mc_btn.current(4)
gui.messagebox.askyesno, keep = (lambda *a, **k: True), gui.messagebox.askyesno
gui.messagebox.showerror, keep_err = (lambda *a, **k: None), gui.messagebox.showerror
try:
    app.macro_apply()
finally:
    gui.messagebox.askyesno = keep
    gui.messagebox.showerror = keep_err
pump(app, 0.5)
print("mapping draf Maju:", app.draft.buttons[4], "| mouse:", app.mouse.buttons[4])
assert app.draft.buttons[4][0] == 6, "pemicu macro tidak ada di draf"
assert app.mouse.buttons[4] != app.draft.buttons[4], "mouse berubah sebelum Terapkan"
assert 4 in app.draft.triggers()
print("catatan pemicu:", app.mc_trigger_note.cget("text"))
assert "slot" in app.mc_trigger_note.cget("text")

gui.messagebox.askyesno, keep = (lambda *a, **k: True), gui.messagebox.askyesno
try:
    app.apply_draft()
    wait_done(app, 120)
finally:
    gui.messagebox.askyesno = keep
print("setelah Terapkan macro, mapping mouse Maju:", app.mouse.buttons[4],
      "| status:", app.status.cget("text"))
assert app.mouse.buttons[4][0] == 6, "macro tidak terpasang di mouse"

# ---------- 7. pulihkan semuanya ----------
app.mouse.write_buttons(orig[1])
app.mouse.write_config(**orig[2])
app.mouse.write_dpi([ih.DpiSlot(d, c) for d, c in orig[0]])
if orig_rgb:
    app.mouse.write_rgb(*orig_rgb)
for blk in range(4):
    app.mouse.flush_pending()
    app.mouse._request(0x20, bytes([m.slot, blk, 0]))
app.library.remove(m.name)
app.library.save()
now = snapshot(app.mouse)
same = (now[0] == orig[0] and now[1] == orig[1] and now[2] == orig[2])
print("dipulihkan:", same, "| rgb:", app.mouse.rgb == orig_rgb if orig_rgb else "n/a")
assert same, "keadaan awal tidak pulih"
assert app.mouse.rgb == orig_rgb if orig_rgb else True
app.on_close()
print("\nLULUS")
