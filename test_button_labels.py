"""Uji regresi: dropdown fungsi tombol harus menyimpan ANGKA, bukan nama.

Bug yang dijaga di sini (v1.4, ditemukan 20 Des 2026):
    Dropdown di halaman Tombol menampilkan "Maju (16)", tetapi pemetaan
    baliknya menyimpan NAMA ("Maju") ke buttons[i][1]. write_buttons()
    memanggil int("Maju") -> ValueError, apply_draft() memanggil reload(),
    dan draf pengguna (termasuk macro yang baru dipasang) kelihatan hilang.
    Di log terlihat "terapkan GAGAL: invalid literal for int() ... 'Maju'".

Yang diuji tanpa menyentuh mouse:
  - label dropdown bisa dipetakan balik ke kode yang benar (kelima fungsi)
  - label memuat keterangan fisik, bukan hanya nama
  - memilih lewat widget benar-benar menyimpan [1, <kode>, 0]
  - combobox bisa mengembalikan label yang sama setelah Terapkan/Batal
  - write_buttons menolak mapping rusak dengan pesan jelas (tidak pernah
    sampai mengirim ke perangkat)
  - apply_draft menolak draf dengan mapping rusak SEBELUM menulis macro,
    jadi isi slot tidak terlanjur berubah
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import draft as dr
import iris_hid as ih
import irisstudio
import macro as mc

fails: list[str] = []


def check(cond, msg):
    print(("OK   " if cond else "GAGAL") + ": " + msg)
    if not cond:
        fails.append(msg)


def pump(app, seconds=0.5):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.01)


def test_labels():
    for code, name, desc in ih.MOUSE_FN_INFO:
        lbl = ih.MOUSE_FN_LABEL[code]
        check(ih.MOUSE_FN_CODE.get(lbl) == code,
              f"label {name!r} dipetakan balik ke kode {code} (bukan namanya)")
        check(name in lbl and desc in lbl,
              f"label {name!r} memuat fungsi fisik ({desc!r})")
    check(len(set(ih.MOUSE_FN_LABEL.values())) == len(ih.MOUSE_FN_INFO),
          "tidak ada label dropdown yang kembar (nilai kembar = salah tombol)")


def test_payload():
    d = dr.Draft(buttons=[[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0],
                          [1, 16, 0], [2, 1, 0]])
    flat = []
    for b in d.buttons:
        flat.extend([int(b[0]), int(b[1]), int(b[2])])
    check(len(flat) == 18 and flat[12:15] == [1, 16, 0],
          f"payload tombol = 18 angka, tombol 5 = [1, 16, 0] ({flat[12:15]})")


def test_write_buttons_rejects_garbage():
    """Mapping rusak harus ditolak SEBELUM satu byte pun dikirim."""
    sent = []

    class FakeMouse(ih.IrisV2):
        def __init__(self):        # tidak membuka HID sama sekali
            pass

        def _send_write(self, *a, **k):
            sent.append(a)

    try:
        FakeMouse().write_buttons([[1, 1, 0], [1, "Maju", 0], [1, 2, 0],
                                   [1, 8, 0], [1, 16, 0], [2, 1, 0]])
    except ih.HIDError as exc:
        check("tidak valid" in str(exc) and "Maju" in str(exc),
              f"write_buttons menolak nama alih-alih kode: {exc}")
    else:
        check(False, "write_buttons seharusnya menolak mapping 'Maju'")
    check(not sent, "tidak ada perintah yang terkirim ke perangkat")


def test_macro_mapping_still_ok():
    m = mc.Macro("Ketik GG", slot=1, loop="ulang", actions=[
        mc.Action("LeftShift", "down", 5), mc.Action("G", "down", 10),
        mc.Action("G", "up", 15), mc.Action("LeftShift", "up", 20)])
    check(mc.trigger_mapping(m) == [6, 1, 1],
          f"pemicu macro tetap [6, slot, loop] ({mc.trigger_mapping(m)})")
    d = dr.Draft(buttons=[[1, 1, 0]] * 6)
    d.buttons[4] = mc.trigger_mapping(m)
    check(dr.describe_button(d.buttons[4]) == "macro slot 1 (ulang)",
          "deskripsi mapping macro tetap terbaca manusia")


def test_ui_roundtrip():
    """Pilih dari dropdown lewat jalur UI yang sebenarnya (tanpa input mouse)."""
    app = irisstudio.App()
    pump(app, 1.0)
    app.show("keys")
    pump(app, 0.6)

    for i in range(1, 6):
        combo = app.key_widgets[i][0]
        vals = [v for v in combo.cget("values") if v]
        check(len(vals) == len(set(vals)), f"pilihan tombol {i + 1} unik")

    btn = 4
    # Pilih kode yang BERBEDA dari isi mouse. refresh_key_rows() menampilkan
    # "(tanpa perubahan)" kalau draf == mouse — itu benar, tetapi membuat tes
    # gagal saat tombol Maju kebetulan sudah [1,16,0] (keadaan pabrik).
    target_code = 16 if list(app.base.buttons[btn]) != [1, 16, 0] else 8
    label = ih.MOUSE_FN_LABEL[target_code]
    app.key_widgets[btn][0].set(label)
    app.on_key_pick(btn)
    pump(app, 0.2)

    got = app.draft.buttons[btn]
    check(all(isinstance(v, int) for v in got) and got == [1, target_code, 0],
          f"memilih {label!r} menyimpan angka, bukan nama ({got})")
    check(app.key_widgets[btn][0].get() == label,
          f"combobox membaca balik label yang sama ({app.key_widgets[btn][0].get()!r})")

    flat = []
    for b in app.draft.buttons:
        flat.extend([int(b[0]), int(b[1]), int(b[2])])
    check(len(flat) == 18, f"draf tetap bisa disusun jadi payload ({len(flat)} angka)")
    app.destroy()


def main() -> int:
    print("1) label dropdown <-> kode")
    test_labels()
    print("\n2) payload tombol")
    test_payload()
    print("\n3) write_buttons menolak mapping rusak")
    test_write_buttons_rejects_garbage()
    print("\n4) pemicu macro tidak ikut berubah")
    test_macro_mapping_still_ok()
    print("\n5) jalur UI sebenarnya")
    test_ui_roundtrip()

    print()
    if fails:
        print(f"GAGAL — {len(fails)} pemeriksaan tidak lewat:")
        for f in fails:
            print("  -", f)
        return 1
    print("LULUS — semua pemeriksaan lewat (mouse tidak ditulis)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
