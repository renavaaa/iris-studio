"""Palet Lapis 2 untuk IRIS Studio v2 (customtkinter).

Dipisah dari `palette.py` karena v1.5 masih memakai palet lama dan tidak boleh
ikut berubah. Angka kontras (dihitung, bukan dikira-kira):

    kartu / latar        1.26   (Lapis 1: 1.17, lama: 1.09)
    garis / kartu        1.67
    label mati / latar   3.01   (lama: 2.45)
    teks utama / kartu  12.76

Jangan naik ke Lapis 3 (#212c3a): teks turun ke 11.96 dan kartu mulai terbaca
abu pucat di atas latar hampir hitam.
"""
from __future__ import annotations

BG = "#0d1117"
PANEL = "#1e2733"
PANEL2 = "#27333f"
LINE = "#3b4a5c"
TXT = "#e6edf3"
DIM = "#8b98a5"
ACC = "#4ea8ff"
OK = "#3fb950"
WARN = "#d29922"
BAD = "#f85149"
DISABLED_FG = "#6d7c8c"

# Turunan yang hanya dipakai v2, dihitung dari palet di atas.
ACC_HOVER = "#3f95e8"       # ACC digelapkan sedikit untuk hover tombol utama
ACC_TEXT = "#0d1117"        # teks di atas isi ACC
PANEL_HOVER = "#2f3d4b"     # hover di atas PANEL2

FONT = "Segoe UI"
R = 10          # radius kartu
RB = 7          # radius tombol



# Warna peran tombol: (warna isi, warna teks, warna hover) untuk keadaan hidup
# dan mati. Dipakai satu helper `set_btn_enabled` supaya tombol mati terbaca
# mati, bukan terbaca rusak.
BTN = {
    "primary": {"on": (ACC, ACC_TEXT, ACC_HOVER), "off": (PANEL2, DISABLED_FG, PANEL2)},
    "ghost": {"on": (PANEL, TXT, PANEL2), "off": (PANEL, DISABLED_FG, PANEL)},
    # "quiet" hidup memakai TXT, bukan DIM: teks DIM adalah warna label mati di
    # tema ini, jadi tombol yang hidup tetap terbaca mati (Urungkan/Ulangi
    # terlihat nonaktif padahal riwayatnya ada).
    "quiet": {"on": (PANEL, TXT, PANEL2), "off": (PANEL, DISABLED_FG, PANEL)},
    "warn": {"on": (PANEL2, WARN, PANEL_HOVER), "off": (PANEL2, DISABLED_FG, PANEL2)},
}
