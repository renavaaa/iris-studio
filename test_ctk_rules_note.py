"""Uji regresi butir 5 dari RENCANA-CTK.md — kolom CATATAN di aturan auto-switch.

Bug yang dijaga uji ini: v2 membangun baris aturan hanya dengan kotak exe +
dropdown profil, padahal `aw.Rule` masih punya field `note` dan kepala tabel
mencetak "CATATAN". Akibatnya setiap "Simpan aturan" dari v2 MENGHAPUS catatan
yang ditulis v1.5 — data pengguna hilang tanpa peringatan, dan baru ketahuan
saat pengguna membuka v1.5 lagi.

Yang diperiksa:

  1. baris aturan punya kotak catatan dan isinya = rule.note dari berkas
  2. menyunting catatan lalu "Simpan aturan" menulis nilai itu ke berkas
  3. catatan baris lain tidak ikut kosong/berubah oleh penyimpanan itu
  4. menekan Simpan TANPA memindahkan fokus tetap menyimpan ketikan terakhir
     (v1.5 hanya mengandalkan <FocusOut>; pengguna yang langsung klik "Simpan"
     kehilangan catatannya — mekanisme yang sama dengan bug aslinya)
  5. baris baru dari "+ Baris kosong" juga punya kotak catatan, kosong
  6. tombol Hapus pada satu baris tidak membuang ketikan baris lain

Penting: `refresh_rule_ui()` MENGHANCURKAN semua widget baris, jadi rujukan
widget lama tidak boleh dipakai sesudah `save_rules()`/`_remove_rule()`.
Uji ini selalu mengambil ulang baris dari `app.auto["host"]`.

Tidak menyentuh perangkat. Berkas aturan asli tidak ditimpa: `aw.rules_path`
diarahkan ke berkas sementara.

Jalankan: py -3.12 test_ctk_rules_note.py
"""
from __future__ import annotations

import json
import os
import tempfile
import time

import customtkinter as ctk

import autoswitch as aw
import irisstudio_ctk as v2

TMP = os.path.join(tempfile.gettempdir(), "iris_rules_note_test.json")


def pump(app, n: int = 12):
    end = time.time() + n * 0.03
    while time.time() < end:
        app.update()
        time.sleep(0.005)


def seed(rules):
    with open(TMP, "w", encoding="utf-8") as fh:
        json.dump({"enabled": False, "default_profile": "", "rules": rules},
                  fh, indent=2, ensure_ascii=False)


def disk_notes():
    with open(TMP, encoding="utf-8") as fh:
        data = json.load(fh)
    return {r["exe"]: r.get("note", "") for r in data["rules"]}


def rows(app):
    """Baris aturan yang sedang tampil. Selalu diambil ulang — jangan disimpan."""
    return list(app.auto["host"].winfo_children())


def entries(row):
    """Kotak isian di satu baris: [exe, catatan] (rekursif, urut tampil)."""
    found = []

    def walk(w):
        for child in w.winfo_children():
            if isinstance(child, ctk.CTkEntry):
                found.append(child)
            walk(child)

    walk(row)
    return found


def note_box(app, idx):
    found = entries(rows(app)[idx])
    return found[1] if len(found) >= 2 else None


def main() -> int:
    failures: list[str] = []
    orig = aw.rules_path
    aw.rules_path = lambda: TMP  # noqa: E731
    try:
        seed([
            {"exe": "aces.exe", "profile": "fps.json", "note": "Apex Legends"},
            {"exe": "cs2.exe", "profile": "fps.json", "note": "Counter-Strike 2"},
        ])

        app = v2.Shell()
        app.geometry("1000x680")
        pump(app, 40)
        app.show("auto")
        pump(app, 12)

        if len(rows(app)) != 2:
            failures.append(f"jumlah baris aturan {len(rows(app))}, harusnya 2")

        # 1. kotak catatan ada dan terisi dari berkas
        for idx, expect in ((0, "Apex Legends"), (1, "Counter-Strike 2")):
            box = note_box(app, idx)
            if box is None:
                failures.append(f"baris {idx}: tidak ada kotak catatan — "
                                f"kolom CATATAN tidak dirender")
                continue
            print(f"baris {idx} catatan terbaca: {box.get()!r}")
            if box.get() != expect:
                failures.append(f"baris {idx}: catatan {box.get()!r} != {expect!r}")

        # 2 + 4. sunting TANPA memindahkan fokus, lalu Simpan
        box = note_box(app, 1)
        if box is not None:
            box.delete(0, "end")
            box.insert(0, "  CS2 — kompetitif  ")
        app.save_rules()
        pump(app, 8)
        notes = disk_notes()
        print(f"catatan di berkas sesudah Simpan: {notes}")
        if notes.get("cs2.exe") != "CS2 — kompetitif":
            failures.append("catatan baris 1 tidak tersimpan (butuh FocusOut?) "
                            f"dapat {notes.get('cs2.exe')!r}")
        # 3. baris lain utuh
        if notes.get("aces.exe") != "Apex Legends":
            failures.append(f"catatan baris 0 ikut berubah: {notes.get('aces.exe')!r}")

        # 5. baris baru dari "+ Baris kosong"
        app.add_empty_rule()
        pump(app, 8)
        if not rows(app):
            failures.append("tidak ada baris setelah add_empty_rule")
        else:
            box = note_box(app, len(rows(app)) - 1)
            if box is None:
                failures.append("baris baru tidak punya kotak catatan")
            elif box.get() != "":
                failures.append(f"catatan baris baru harus kosong, dapat {box.get()!r}")

        # 6. Hapus satu baris tidak membuang ketikan baris lain
        seed([
            {"exe": "a.exe", "profile": "", "note": "pertama"},
            {"exe": "b.exe", "profile": "", "note": "kedua"},
        ])
        app.load_rules()
        pump(app, 8)
        box = note_box(app, 0)
        if box is not None:
            box.delete(0, "end")
            box.insert(0, "pertama — disunting")
        app._remove_rule(app.ruleset.rules[1])
        pump(app, 8)
        app.save_rules()
        pump(app, 8)
        notes = disk_notes()
        print(f"catatan sesudah Hapus baris kedua: {notes}")
        if notes.get("a.exe") != "pertama — disunting":
            failures.append(f"ketikan baris 0 hilang saat baris lain dihapus: {notes}")
        if "b.exe" in notes:
            failures.append("baris yang dihapus masih ada di berkas")

        app.on_close(force=True)
    finally:
        aw.rules_path = orig
        try:
            os.remove(TMP)
        except OSError:
            pass

    if failures:
        print("\nGAGAL:")
        for f in failures:
            print("  -", f)
        return 1
    print("\nLULUS: kolom CATATAN dirender, tersimpan, dan tidak menghapus data lain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
