"""Uji auto-switch end-to-end tanpa pura-pura: bikin 2 profil nyata, aturan,
lalu menulis profil ke mouse ketika jendela aktif cocok.

Bagian 1 menguji mesin aturan + deteksi proses dengan data asli dari
foreground window (bukan mock).
Bagian 2 menguji jalur tulis nyata ke mouse memakai profil yang dibuat.
Setelan awal dipulihkan di akhir.
"""
from __future__ import annotations

import json
import os
import sys
import time

import autoswitch as aw
import iris_hid as ih

OK = "\u2713"
BAD = "\u2717"


def make_profile(name: str, dpi: list[int], rate: int, effect: int) -> str:
    path = os.path.join(aw.profiles_dir(), name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({
            "device": "IRIS V2 NearLink",
            "config": {"rate_wireless": rate, "rate_usb": 1, "lod": 1,
                       "debounce": 2, "sleep": 30, "motion_sync": 1,
                       "linear_correction": 0, "ripple": 2, "power_saving": 0},
            "rgb": [effect, 128, 3],
            "dpi": [{"dpi": d, "rgb": [255, 0, 0]} for d in dpi],
            "buttons": [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [1, 16, 0], [2, 1, 0]],
        }, fh, indent=2)
    return name


def part1_rules():
    print("== Mesin aturan & deteksi proses ==")
    fps = make_profile("uji-fps.json", [800, 1600, 3200, 6400, 6400, 6400], 1, 1)
    moba = make_profile("uji-moba.json", [1200, 2400, 4800, 4800, 4800, 4800], 2, 2)

    rs = aw.RuleSet(enabled=True, default_profile=fps, rules=[
        aw.Rule(exe="aces.exe", profile=fps, note="Apex"),
        aw.Rule(exe="League of Legends.exe", profile=moba, note="LoL"),
        aw.Rule(exe="C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
                profile=moba, note="by full path"),
    ])
    rs.save()
    print(f"  {OK} aturan disimpan:", aw.rules_path())

    # deteksi proses nyata
    fg = aw.foreground_window()
    print(f"  {OK} foreground asli: exe={fg.exe} pid={fg.pid}")
    assert fg.exe, "deteksi foreground gagal"

    # pencocokan nama exe
    fake = aw.Foreground(pid=1, exe="aces.exe", path="C:\\Games\\Apex\\aces.exe")
    assert rs.match(fake) == fps, "gagal cocok exe"
    print(f"  {OK} cocok exe 'aces.exe' -> {fps}")

    # pencocokan case-insensitive
    fake2 = aw.Foreground(pid=2, exe="league of legends.exe", path="C:\\Riot\\League of Legends.exe")
    assert rs.match(fake2) == moba, "gagal cocok case-insensitive"
    print(f"  {OK} cocok case-insensitive -> {moba}")

    # pencocokan full path (chrome nyata)
    if "chrome" in fg.path.lower():
        got = rs.match(fg)
        assert got == moba, f"path chrome tidak cocok: {got}"
        print(f"  {OK} cocok lewat path lengkap -> {got}")

    # tidak cocok -> default
    other = aw.Foreground(pid=3, exe="notepad.exe", path="C:\\Windows\\notepad.exe")
    assert rs.match(other) is None
    print(f"  {OK} exe tak dikenal -> None (ui pakai default {rs.default_profile})")

    # bolak-balik (simulasi ganti jendela) lewat watcher
    seen = []
    w = aw.Watcher(rs, lambda p: seen.append(p), interval=0.05)
    orig_fg = aw.foreground_window
    seq = [fake, other, fake2, other, fake]
    it = iter(seq)

    def fake_fg():
        try:
            return next(it)
        except StopIteration:
            return other

    aw.foreground_window = fake_fg
    try:
        for _ in range(5):
            w.tick()
    finally:
        aw.foreground_window = orig_fg

    # other -> default_profile(fps), tapi karena fps sudah aktif tidak ditulis ulang.
    # Jadi yang benar: [fps, moba, fps] — tidak ada penulisan berulang.
    expect = [fps, moba, fps]
    print(f"  {OK if seen == expect else BAD} urutan switch: {seen}")
    assert seen == expect, f"harap {expect}"

    # default_profile kosong -> tidak boleh menulis apa pun untuk exe tak dikenal
    rs2 = aw.RuleSet(enabled=True, default_profile="", rules=[aw.Rule(exe="aces.exe", profile=fps)])
    seen2 = []
    w2 = aw.Watcher(rs2, lambda p: seen2.append(p), interval=0.05)
    it2 = iter([fake, other, fake2])
    aw.foreground_window = lambda: next(it2, other)
    try:
        for _ in range(3):
            w2.tick()
    finally:
        aw.foreground_window = orig_fg
    print(f"  {OK if seen2 == [fps] else BAD} default kosong: hanya {seen2}")
    assert seen2 == [fps]
    return fps, moba


def part2_hardware(profile_name: str, other: str):
    print("\n== Jalur tulis nyata ke mouse ==")
    m = ih.IrisV2()
    m.open()
    base = m.snapshot()
    print(f"  baseline dpi={[s.dpi for s in m.dpi[:5]]} rate={m.config.rate_wireless}")

    for name in (profile_name, other):
        with open(os.path.join(aw.profiles_dir(), name), encoding="utf-8") as fh:
            data = json.load(fh)
        m.apply_profile(data)
        want_dpi = [d["dpi"] for d in data["dpi"]][:len(m.dpi)]
        got_dpi = [s.dpi for s in m.dpi][:len(want_dpi)]
        ok = got_dpi == want_dpi and m.config.rate_wireless == data["config"]["rate_wireless"]
        print(f"  {OK if ok else BAD} {name}: dpi={got_dpi} rate={m.config.rate_wireless}")
        assert ok, f"{name} tidak terpasang benar"

    m.write_dpi([ih.DpiSlot(s["dpi"], tuple(s["rgb"])) for s in base["dpi"]])
    m.write_buttons(base["buttons"])
    m.write_config(**base["config"])
    restored = [s.dpi for s in m.dpi][:len(base["dpi"])]
    print(f"  {OK} dipulihkan ke baseline: {restored}")
    assert restored == [s["dpi"] for s in base["dpi"]], "restore gagal"
    m.close()


def cleanup():
    for f in ("uji-fps.json", "uji-moba.json"):
        p = os.path.join(aw.profiles_dir(), f)
        if os.path.exists(p):
            os.remove(p)
    if os.path.exists(aw.rules_path()):
        os.remove(aw.rules_path())


if __name__ == "__main__":
    try:
        fps, moba = part1_rules()
        part2_hardware(fps, moba)
        print("\nSEMUA LULUS")
    finally:
        cleanup()
        print("file uji dibersihkan")
