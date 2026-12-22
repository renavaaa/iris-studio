"""Uji halaman Macro lewat widget GUI asli + pemasangan ke mouse.

Sejak Fase 1, "Pasang" hanya mengubah draf; apply_draft() yang menulis isi
slot dan mapping ke mouse.
"""
import time
from unittest import mock

import irisstudio as gui
import macro as mc


def pump(app, sec):
    end = time.time() + sec
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def yes(*a, **k):
    return True


def apply_and_wait(app, limit=180):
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
assert app.mouse and app.mouse.connected, "mouse tidak terhubung"
base = [list(b) for b in app.mouse.buttons]
base_cfg = app.mouse.snapshot()["config"]
print("halaman:", sorted(app.pages))
print("mapping awal:", base)

# bersihkan library supaya uji deterministik
for m in list(app.library.macros):
    if m.name.startswith("uji"):
        app.library.remove(m.name)
app.library.save()
app.refresh_macro_list()

app.show("macro")
pump(app, 0.3)
app.macro_new()
pump(app, 0.2)
app.mc_name.delete(0, "end")
app.mc_name.insert(0, "uji-gui-" + str(int(time.time())))
app.mc_text.delete(0, "end")
app.mc_text.insert(0, "abc")
app.macro_from_text()
pump(app, 0.3)
m = app.current_macro()
print("macro:", m.name, "slot", m.slot, m.summary(), "aksi:", len(m.actions))
assert len(m.actions) == 6, m.actions

app.mc_delay.delete(0, "end")
app.mc_delay.insert(0, "30")
app.macro_add_step("delay")
pump(app, 0.2)
print("langkah di list:", app.mc_steps.size(), "| info:", app.mc_info.cget("text"))
# 7 langkah nyata + 1 baris catatan karena langkah terakhir adalah jeda
assert app.mc_steps.size() == 8, app.mc_steps.size()

# pasang ke Maju: hanya draf
app.mc_btn.current(4)
app.macro_apply()
pump(app, 0.4)
print("draf Maju:", app.draft.buttons[4], "| mouse:", app.mouse.buttons[4])
assert app.draft.buttons[4] == mc.trigger_mapping(m)
assert app.mouse.buttons[4] == base[4]
assert 4 in app.draft.triggers() and app.draft.triggers()[4] == m.slot

print("apply:", apply_and_wait(app))
got = app.mouse.buttons[4]
print("mapping Maju setelah Terapkan:", got)
assert got == mc.trigger_mapping(m), "pemicu tidak terpasang"

app.macro_test_local()
pump(app, 2.0)
print("uji lokal status:", repr(app.status.cget("text")))

# pulihkan
app.mouse.write_buttons(base)
app.mouse.write_config(**base_cfg)
for blk in range(mc.MAX_BLOCKS):
    app.mouse.flush_pending()
    app.mouse._request(0x20, bytes([m.slot, blk, 0]))
print("mapping dipulihkan:", app.mouse.buttons == base)
assert app.mouse.buttons == base

app.library.remove(m.name)
app.library.save()
app.on_close()
print("LULUS")
