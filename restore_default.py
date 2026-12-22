"""Pemulihan darurat: kembalikan mouse IRIS V2 ke setelan default.

Dipakai kalau mouse sudah tidak bisa diklik (mis. tombol Kiri dipetakan ke
macro). Skrip ini TIDAK butuh GUI dan tidak butuh satu klik pun — cukup
dongle/kabel terpasang, lalu jalankan:

    py -3.12 restore_default.py

Yang dikembalikan:
  - 6 tombol ke fungsi standar (Kiri=klik kiri, dst.)
  - semua slot macro dikosongkan
  - DPI 400/1000/1600/3200/6400 (5 tingkat aktif)
  - polling 1000 Hz, LOD 2 mm, debounce 1 ms, motion sync aktif,
    linear correction mati, sleep 90 menit
  - lampu tidak diubah (tidak bisa dibaca balik; lihat README)
"""
from __future__ import annotations

import sys
import time

import iris_hid as ih

DEFAULT_BUTTONS = [
    [1, 1, 0],    # 1. Kiri   -> klik kiri
    [1, 4, 0],    # 2. Tengah -> klik tengah
    [1, 2, 0],    # 3. Kanan  -> klik kanan
    [1, 8, 0],    # 4. Mundur -> Back
    [1, 16, 0],   # 5. Maju   -> Forward
    [2, 1, 0],    # 6. Tombol DPI
]

DEFAULT_DPI = [
    (400, (255, 255, 0)),
    (1000, (255, 0, 0)),
    (1600, (0, 255, 0)),
    (3200, (0, 0, 255)),
    (6400, (0, 255, 255)),
    (26000, (255, 0, 255)),
]

DEFAULT_CONFIG = dict(
    max_dpi=5, cur_dpi=1, rate_wireless=1, rate_usb=1, lod=2, debounce=1,
    motion_sync=1, linear_correction=0, ripple=2, power_saving=0, sleep=90,
)


def main() -> int:
    try:
        m = ih.IrisV2()
        m.open()
    except Exception as exc:  # noqa: BLE001
        print(f"GAGAL membuka mouse: {exc}")
        print("Pastikan dongle/kabel terpasang, lalu coba lagi.")
        return 1

    print("Sebelum:")
    print("  tombol:", m.buttons)
    print("  dpi   :", [s.dpi for s in m.dpi][:6])

    # 1) tombol — paling penting, dilakukan pertama
    m.write_buttons(DEFAULT_BUTTONS)
    print("\n[1/4] tombol dikembalikan ke standar:", m.buttons)

    # 2) kosongkan semua slot macro supaya tidak ada pemicu tersisa
    cleared = 0
    for slot in range(0, 12):
        for blk in range(4):
            m.flush_pending()
            r = m._request(0x20, bytes([slot, blk, 0]))
            if r and r[3] == 0:
                cleared += 1
    print(f"[2/4] {cleared} blok macro dikosongkan")

    # 3) konfigurasi
    m.write_config(**DEFAULT_CONFIG)
    print("[3/4] konfigurasi dikembalikan")

    # 4) DPI
    m.write_dpi([ih.DpiSlot(d, rgb) for d, rgb in DEFAULT_DPI])
    print("[4/4] DPI dikembalikan")

    m.close()

    # verifikasi lewat koneksi baru
    time.sleep(0.5)
    v = ih.IrisV2()
    v.open()
    ok_btn = v.buttons == DEFAULT_BUTTONS
    ok_dpi = [s.dpi for s in v.dpi][:5] == [400, 1000, 1600, 3200, 6400]
    c = v.config
    ok_cfg = (c.max_dpi == 5 and c.rate_wireless == 1 and c.lod == 2
              and c.debounce == 1 and c.sleep == 90)
    print("\nVerifikasi (koneksi baru):")
    print("  tombol standar :", "OK" if ok_btn else f"BEDA {v.buttons}")
    print("  DPI            :", "OK" if ok_dpi else "BEDA")
    print("  konfigurasi    :", "OK" if ok_cfg else "BEDA")
    print("  baterai        :", v.info.battery, "%")
    v.close()

    if ok_btn and ok_dpi and ok_cfg:
        print("\nSELESAI — mouse sudah default, klik kiri harusnya normal sekarang.")
        return 0
    print("\nPERIKSA — sebagian setelan belum kembali. Jalankan lagi skrip ini.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
