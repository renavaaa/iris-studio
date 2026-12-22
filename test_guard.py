"""Uji pengaman: tombol Kiri tidak boleh dipakai untuk macro atau diganti.

Sejak Fase 1, semua penulisan lewat apply_draft(). Pengaman ada di dua lapis:
saat memasang (macro_apply) dan saat menerapkan (apply_draft).
"""
import time
from unittest import mock

import irisstudio as gui


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def yes(*a, **k):
    return True


def apply_and_wait(app, limit=120):
    with mock.patch.object(gui.messagebox, "askyesno", side_effect=yes):
        app.apply_draft()
    end = time.time() + limit
    while time.time() < end:
        app.update()
        time.sleep(0.02)
        txt = app.status.cget("text")
        if txt.startswith("Diterapkan") or txt.startswith("Gagal"):
            return txt
    return "TIMEOUT"


app = gui.App()
pump(app, 4.5)
assert app.mouse and app.mouse.connected
base = [list(b) for b in app.mouse.buttons]
print("mapping awal:", base)

# siapkan macro
app.show("macro")
pump(app, 0.2)
app.macro_new()
pump(app, 0.2)
app.mc_name.delete(0, "end")
app.mc_name.insert(0, "uji-aman-" + str(int(time.time())))
app.mc_text.delete(0, "end")
app.mc_text.insert(0, "a")
app.macro_from_text()
pump(app, 0.3)
m = app.current_macro()
assert m is not None and m.actions

# 1) pilih tombol Kiri (indeks 0) -> harus DITOLAK
app.mc_btn.current(0)
app.update_macro_warn()
print("warna label peringatan:", app.mc_warn.cget("fg"), "| teks:", app.mc_warn.cget("text")[:40])
assert app.mc_warn.cget("fg") == gui.BAD

with mock.patch.object(gui.messagebox, "showerror") as err:
    app.macro_apply()
    pump(app, 0.5)
    called = err.called
    msg = err.call_args[0][1] if called else ""
print("showerror dipanggil:", called)
assert called, "tombol Kiri seharusnya ditolak"
assert "Kiri" in msg
assert app.draft.buttons[0] == base[0], "draf tombol Kiri berubah padahal ditolak"
print("OK: tombol Kiri ditolak")

# 2) pilih tombol Aman (Maju, indeks 4) -> lolos tanpa konfirmasi, masuk draf
app.mc_btn.current(4)
app.update_macro_warn()
with mock.patch.object(gui.messagebox, "askyesno") as ask:
    app.macro_apply()
    pump(app, 0.5)
    asked = ask.called
print("konfirmasi untuk Maju:", asked, "(harap False)")
assert not asked, "tombol aman tidak perlu konfirmasi"
print("draf Maju:", app.draft.buttons[4], "| mouse masih:", app.mouse.buttons[4])
assert app.draft.buttons[4][0] == 6
assert app.mouse.buttons[4] == base[4], "mouse berubah sebelum Terapkan"

print("apply:", apply_and_wait(app))
print("mapping Maju di mouse:", app.mouse.buttons[4])
assert app.mouse.buttons[4][0] == 6

# 3) halaman Tombol: dropdown tombol Kiri harus nonaktif, dan menulis
#    mapping tanpa klik kiri harus ditolak oleh apply_draft
app.show("keys")
pump(app, 0.3)
combo0 = app.key_widgets[0][0]
print("state dropdown tombol 1:", str(combo0.cget("state")))
assert str(combo0.cget("state")) == "disabled", "dropdown Kiri harus nonaktif"

app.draft.buttons[0] = [0, 0, 0]
with mock.patch.object(gui.messagebox, "showerror") as err2, \
        mock.patch.object(gui.messagebox, "askyesno", side_effect=yes):
    app.apply_draft()
    pump(app, 0.5)
    rejected = err2.called
print("Terapkan tanpa klik kiri ditolak:", rejected)
assert rejected, "mapping tanpa klik kiri seharusnya ditolak"
assert app.mouse.buttons[0] == base[0], "mouse berubah padahal ditolak"

# 4) pulihkan tombol standar lewat tombol darurat (draf -> Terapkan)
app.discard_draft()
app.show("keys")
pump(app, 0.2)
with mock.patch.object(gui.messagebox, "askyesno", side_effect=yes):
    app.restore_default_buttons()
pump(app, 0.3)
print("draf setelah Pulihkan tombol standar:", app.draft.buttons)
assert app.draft.buttons == [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [1, 16, 0], [2, 1, 0]]
print("apply:", apply_and_wait(app))
print("mouse setelah pulihkan:", app.mouse.buttons)
assert app.mouse.buttons == [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [1, 16, 0], [2, 1, 0]]
print("OK: pulihkan tombol standar bekerja penuh")

# bersihkan
app.library.remove(m.name)
app.library.save()
app.mouse.write_buttons(base)
for blk in range(4):
    app.mouse.flush_pending()
    app.mouse._request(0x20, bytes([m.slot, blk, 0]))
app.on_close()
print("\nLULUS")
