"""Preset setelan siap pakai (Fase 2).

Preset hanya mengubah empat hal:

    DPI (nilai + warna tiap tingkat)
    Performa (polling, LOD, debounce, sleep, motion sync, linear correction,
              sensor power saving)
    Lampu (efek, kecerahan, kecepatan)

**Pemetaan tombol sengaja tidak disentuh.** Preset yang ikut menulis mapping
bisa mengubah tombol Kiri jadi macro dan membuat mouse tidak bisa diklik —
persis kecelakaan yang dijaga `apply_draft()`. Karena itu preset aman dipakai
tanpa konfirmasi: semuanya masuk draf dulu, dan baru sampai ke mouse lewat
tombol Terapkan.

Semua angka di bawah dibatasi oleh yang benar-benar diterima firmware:
DPI 50–26000 step 50, jumlah tingkat 1–6, debounce 0–20, sleep 1–120,
polling 1000/500/250/125 Hz, LOD 1/2 mm.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import iris_hid as ih

# Efek lampu: 0 mati, 1 konstan, 2 napas, 3 aliran cahaya
# Kecerahan: 16 redup, 128 sedang, 255 terang · Kecepatan: 1 lambat, 3 sedang, 5 cepat
BRIGHT_LABEL = {16: "redup", 128: "sedang", 255: "terang"}
SPEED_LABEL = {1: "lambat", 3: "sedang", 5: "cepat"}


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    tagline: str
    dpi: tuple[int, ...]
    colors: tuple[tuple[int, int, int], ...]
    config: dict = field(default_factory=dict)
    rgb: tuple[int, int, int] = (1, 128, 3)

    # ---- turunan ----
    def levels(self) -> int:
        return len(self.dpi)

    def hex_for(self, i: int) -> str:
        c = self.colors[min(i, len(self.colors) - 1)]
        return "#%02x%02x%02x" % c

    def dpi_slots(self) -> list[ih.DpiSlot]:
        """Selalu 6 slot; tingkat yang tidak dipakai mengulang nilai terakhir.

        Mouse punya 6 slot penyimpanan; `max_dpi` yang menentukan berapa yang
        aktif. Mengisi sisanya dengan nilai terakhir membuat profil JSON tetap
        kompatibel dengan format lama (yang selalu 6 entri).
        """
        out = []
        for i in range(6):
            idx = min(i, len(self.dpi) - 1)
            out.append(ih.DpiSlot(int(self.dpi[idx]), tuple(self.colors[min(idx, len(self.colors) - 1)])))
        return out

    def detail_lines(self) -> list[str]:
        c = self.config
        rate = {1: "1000", 2: "500", 4: "250", 8: "125"}.get(c.get("rate_wireless"), "?")
        lines = [
            f"DPI: {' / '.join(str(x) for x in self.dpi)} — {self.levels()} tingkat",
            f"Polling: {rate} Hz · LOD {c.get('lod', 1)} mm · Debounce {c.get('debounce', 0)} ms",
            f"Tidur {c.get('sleep', 2)} menit · "
            f"Motion sync {'aktif' if c.get('motion_sync') else 'nonaktif'} · "
            f"Linear correction {'aktif' if c.get('linear_correction') else 'nonaktif'}",
        ]
        eff, br, sp = self.rgb
        lamp = f"Lampu: {ih.RGB_EFFECTS.get(eff, eff)}, " \
               f"{BRIGHT_LABEL.get(br, br)}, {SPEED_LABEL.get(sp, sp)}"
        if c.get("power_saving"):
            lamp += " · sensor hemat daya nonaktif"
        lines.append(lamp)
        return lines


PRESETS: tuple[Preset, ...] = (
    Preset(
        key="fps",
        name="FPS",
        tagline="Bidikan cepat, DPI rendah, polling penuh",
        dpi=(400, 800, 1600),
        colors=((0, 229, 255), (0, 200, 255), (0, 160, 255)),
        config={"rate_wireless": 1, "rate_usb": 1, "lod": 1, "debounce": 2,
                "sleep": 10, "motion_sync": 1, "linear_correction": 0,
                "power_saving": 1},
        rgb=(1, 255, 5),
    ),
    Preset(
        key="moba",
        name="MOBA",
        tagline="Gerak menengah, klik cepat, akurasi stabil",
        dpi=(1200, 2400, 3200),
        colors=((163, 113, 247), (140, 100, 240), (120, 90, 230)),
        config={"rate_wireless": 1, "rate_usb": 1, "lod": 1, "debounce": 4,
                "sleep": 20, "motion_sync": 1, "linear_correction": 0,
                "power_saving": 1},
        rgb=(2, 128, 3),
    ),
    Preset(
        key="office",
        name="Office",
        tagline="Hemat baterai, pointer tenang untuk kerja harian",
        dpi=(800, 1200, 1600),
        colors=((255, 255, 255), (255, 255, 255), (255, 255, 255)),
        config={"rate_wireless": 2, "rate_usb": 2, "lod": 2, "debounce": 8,
                "sleep": 3, "motion_sync": 1, "linear_correction": 1,
                "power_saving": 0},
        rgb=(1, 16, 1),
    ),
    Preset(
        key="design",
        name="Desain",
        tagline="Banyak tingkat, presisi halus untuk editing",
        dpi=(400, 800, 1600, 3200),
        colors=((63, 185, 80), (78, 168, 255), (210, 153, 34), (248, 81, 73)),
        config={"rate_wireless": 1, "rate_usb": 1, "lod": 1, "debounce": 0,
                "sleep": 25, "motion_sync": 1, "linear_correction": 1,
                "power_saving": 1},
        rgb=(1, 128, 3),
    ),
)

BY_KEY = {p.key: p for p in PRESETS}


def apply_to_draft(draft, preset: Preset) -> list[str]:
    """Tulis preset ke draf. Tidak menyentuh mouse, tidak menyentuh tombol.

    Mengembalikan daftar kalimat perubahan supaya UI bisa menampilkan apa yang
    sebenarnya berubah (bukan sekadar "preset dipakai").
    """
    import draft as dr

    before = draft.copy()
    draft.dpi = preset.dpi_slots()
    draft.max_dpi = max(1, min(6, preset.levels()))
    if draft.cur_dpi >= draft.max_dpi:
        draft.cur_dpi = 0
    for k, v in preset.config.items():
        if k in dr.PERF_KEYS:
            draft.config[k] = int(v)
    draft.rgb = tuple(preset.rgb)
    return dr.change_lines(before, draft)


def matches(draft, preset: Preset) -> bool:
    """Apakah draf sekarang sama persis dengan preset ini (untuk penanda)."""
    if draft.max_dpi != preset.levels():
        return False
    for i, s in enumerate(draft.dpi):
        idx = min(i, len(preset.dpi) - 1)
        if int(s.dpi) != int(preset.dpi[idx]):
            return False
        if tuple(s.rgb) != tuple(preset.colors[min(idx, len(preset.colors) - 1)]):
            return False
    for k, v in preset.config.items():
        if draft.config.get(k) != v:
            return False
    return tuple(draft.rgb or ()) == tuple(preset.rgb)


def detect(draft) -> Optional[Preset]:
    for p in PRESETS:
        if matches(draft, p):
            return p
    return None
