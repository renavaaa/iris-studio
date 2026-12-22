"""Palet warna dan helper font IRIS Studio (Fase 3).

Dipisah dari `irisstudio.py` supaya modul tampilan lain (mis. `theme.py`)
bisa memakainya tanpa impor melingkar.
"""
from __future__ import annotations

BG = "#0d1117"
PANEL = "#161b22"
PANEL2 = "#1c2330"
LINE = "#2a3441"
TXT = "#e6edf3"
DIM = "#8b98a5"
ACC = "#4ea8ff"
ACC2 = "#a371f7"
OK = "#3fb950"
WARN = "#d29922"
BAD = "#f85149"

# Warna tombol yang sedang tidak bisa ditekan. Dibedakan dari PANEL2 supaya
# tombol mati terbaca mati, bukan terbaca rusak.
DISABLED_FG = "#54606d"

FONT = "Segoe UI"



def f(size=10, bold=False):
    return (FONT, size, "bold") if bold else (FONT, size)
