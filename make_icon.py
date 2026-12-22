"""Buat ikon aplikasi (.ico) tanpa dependensi.

Ikon digambar manual sebagai bitmap 32-bit BGRA lalu dibungkus dalam format
ICO (ICONDIR + BITMAPINFOHEADER + pixel + AND mask). Dipakai build_exe.py dan
dibuat otomatis saat aplikasi jalan bila file belum ada.

Bentuk: cakram gelap, cincin violet, bunga iris enam kelopak (violet memucat ke
arah ujung) dengan titik ambar di pusat.

Geometri ditulis analitik, bukan tempel-tempel elips: satu fungsi `_shade`
menentukan warna tiap titik, jadi semua ukuran (16 sampai 256) memakai bentuk
yang sama persis. Untuk mengubah bentuk, ubah konstanta di blok PARAMETER —
jangan menambah bentuk baru di dalam `_shade`.

Kenapa enam kelopak: pada 16x16 (ukuran taskbar) tiga kelopak menyatu jadi
gumpalan dan terbaca semanggi. Enam kelopak dengan celah gelap di antaranya
tetap terbaca sebagai bunga. Cincin harus tetap ada meski tipis; tanpa cincin
cakram gelap menghilang di latar gelap Windows.
"""
from __future__ import annotations

import math
import os
import struct

SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
SS = 4  # supersampling per sisi untuk anti-alias

# --- PARAMETER BENTUK -------------------------------------------------------
# Semua jarak dalam satuan u = r / Rout (Rout = setengah sisi ikon).
DISC = 0.94          # tepi cakram gelap
RING_IN = 0.855      # tepi dalam cincin violet
PETAL_TIP = 0.775    # ujung terjauh kelopak (harus < RING_IN)
PETAL_BASE = 0.055   # kelopak mulai dari dekat pusat
PETAL_SPAN = 25.0    # setengah lebar sudut kelopak maksimum (derajat)
HUB = 0.185          # jari-jari titik ambar
N_PETAL = 6

BG = (0x0d, 0x11, 0x17)      # #0d1117
RING = (0x7c, 0x5c, 0xff)    # #7c5cff violet bunga iris
P_IN = (0x8a, 0x68, 0xff)    # kelopak dekat pusat
P_OUT = (0xb4, 0x9d, 0xff)   # kelopak dekat ujung (lebih terang)
AMBER = (0xf5, 0xc6, 0x52)   # #f5c652 pusat bunga
# ---------------------------------------------------------------------------


def _ang_dist(a: float, axis: float) -> float:
    """Jarak sudut terpendek antara a dan axis (radian, 0..pi)."""
    d = abs((a - axis) % (2 * math.pi))
    return min(d, 2 * math.pi - d)


def _petal_halfwidth(t: float) -> float:
    """Setengah lebar sudut kelopak pada posisi radial t (0 = pangkal)."""
    if t <= 0.0 or t >= 1.0:
        return 0.0
    span = math.radians(PETAL_SPAN)
    # melebar cepat lalu menutup membulat di ujung
    return span * (t ** 0.42) * ((1.0 - t ** 3.2) ** 0.62)


def _shade(x: float, y: float, n: float):
    """Warna RGBA (alpha 0-1) untuk satu titik; None kalau di luar cakram."""
    c = (n - 1) / 2.0
    dx, dy = x - c, y - c
    r = math.hypot(dx, dy)
    u = r / (n / 2.0)

    if u > DISC + 0.045:
        return None
    alpha = 1.0 if u <= DISC else max(0.0, (DISC + 0.045 - u) / 0.09)

    if u >= RING_IN:
        col = RING
    elif u <= HUB:
        col = AMBER
    else:
        a = math.atan2(dy, dx) % (2 * math.pi)
        t = (u - PETAL_BASE) / (PETAL_TIP - PETAL_BASE)
        inside = False
        if 0.0 < t < 1.0:
            hw = _petal_halfwidth(t)
            if hw > 0.0:
                for k in range(N_PETAL):
                    axis = -math.pi / 2 + k * (2 * math.pi / N_PETAL)
                    if _ang_dist(a, axis) <= hw:
                        inside = True
                        break
        if inside:
            f = max(0.0, min(1.0, (t - 0.15) / 0.85))
            col = tuple(int(round(i + (o - i) * f)) for i, o in zip(P_IN, P_OUT))
        else:
            col = BG
            # semburat violet tipis di sisi dalam cincin supaya tidak rata
            if u > RING_IN - 0.10:
                k = (u - (RING_IN - 0.10)) / 0.10
                col = tuple(int(round(b + (s - b) * 0.25 * k)) for b, s in zip(col, RING))
    return col + (alpha,)


def _pixel(x: int, y: int, n: int):
    """Supersampling SS x SS, hasil BGRA 0-255."""
    acc = [0.0, 0.0, 0.0, 0.0]
    for sy in range(SS):
        for sx in range(SS):
            res = _shade(x + (sx + 0.5) / SS - 0.5, y + (sy + 0.5) / SS - 0.5, n)
            if res is None:
                continue
            r, g, b, a = res
            acc[0] += r * a
            acc[1] += g * a
            acc[2] += b * a
            acc[3] += a
    if acc[3] <= 0:
        return (0, 0, 0, 0)
    a = acc[3] / (SS * SS)
    return (int(round(acc[2] / acc[3])), int(round(acc[1] / acc[3])),
            int(round(acc[0] / acc[3])), int(round(255 * a)))


def _grid(n: int):
    return [[_pixel(x, y, n) for x in range(n)] for y in range(n)]


def _bmp(n: int) -> bytes:
    g = _grid(n)
    pixels = bytearray()
    for y in range(n - 1, -1, -1):           # BMP bottom-up
        for x in range(n):
            pixels += bytes(g[y][x])
    mask_row = ((n + 31) // 32) * 4
    mask = bytearray()
    for y in range(n - 1, -1, -1):
        bits = bytearray(mask_row)
        for x in range(n):
            if g[y][x][3] == 0:
                bits[x // 8] |= 0x80 >> (x % 8)
        mask += bits
    header = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0,
                         len(pixels), 0, 0, 0, 0)
    return header + bytes(pixels) + bytes(mask)


def write_ico(path: str, sizes=SIZES) -> str:
    images = [(n, _bmp(n)) for n in sizes]
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for n, data in images:
        entries += struct.pack("<BBBBHHII",
                               0 if n >= 256 else n,
                               0 if n >= 256 else n,
                               0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    with open(path, "wb") as fh:
        fh.write(struct.pack("<HHH", 0, 1, len(images)) + entries + blobs)
    return path


def write_png(path: str, n: int = 128) -> str:
    """Render satu ukuran ke PNG (pratinjau)."""
    import zlib
    g = _grid(n)
    rows = bytearray()
    for y in range(n):
        rows += b"\x00"
        for x in range(n):
            b, gg, r, a = g[y][x]
            rows += bytes((r, gg, b, a))

    def chunk(tag: bytes, data: bytes) -> bytes:
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return path


def ensure_icon(folder: str) -> str:
    path = os.path.join(folder, "iris.ico")
    if not os.path.exists(path) or os.path.getsize(path) < 2000:
        try:
            write_ico(path)
        except Exception:  # noqa: BLE001
            return ""
    return path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    ico = write_ico(os.path.join(here, "iris.ico"))
    png = write_png(os.path.join(here, "icon-preview.png"), 128)
    print(ico, os.path.getsize(ico), "bytes")
    print(png, os.path.getsize(png), "bytes")
