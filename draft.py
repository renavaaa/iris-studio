"""Draf konfigurasi: satu sumber kebenaran sebelum apa pun ditulis ke mouse.

Fase 1 IRIS Studio memisahkan tiga keadaan yang dulu tercampur:

    base          keadaan yang benar-benar ada di mouse (hasil baca / hasil
                  Terapkan terakhir)
    draft         suntingan yang sedang dikerjakan di jendela; TIDAK menyentuh
                  mouse sampai pengguna menekan Terapkan
    session_base  keadaan mouse saat aplikasi dibuka, dipakai tombol
                  "Kembalikan ke saat dibuka"

Semua widget (Ringkasan, DPI, Tombol, Performa, Lampu, Macro) membaca dan
menulis ke Draft yang sama. Tidak ada halaman yang menyimpan salinan sendiri.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import iris_hid as ih
import macro as mc

# Field konfigurasi yang ikut draf. `raw` sengaja tidak ikut: itu buffer mentah
# perangkat dan tidak boleh disunting langsung.
PERF_KEYS = ("rate_wireless", "rate_usb", "lod", "debounce", "sleep",
             "motion_sync", "linear_correction", "power_saving")

# Nama bagian -> label yang ditampilkan di indikator perubahan.
SECTION_LABEL = {
    "DPI": "DPI",
    "Aktif": "Tingkat DPI aktif",
    "Performa": "Performa",
    "Tombol": "Tombol",
    "Lampu": "Lampu",
    "Macro": "Macro",
}

RATE_LABEL = {1: "1000 Hz", 2: "500 Hz", 4: "250 Hz", 8: "125 Hz"}
RATE_VALUE = {v: k for k, v in RATE_LABEL.items()}


def describe_button(b: list[int]) -> str:
    """Fungsi mapping tombol dalam bahasa manusia, untuk kolom 'saat ini'."""
    t, p1, p2 = (list(b) + [0, 0, 0])[:3]
    if t == 0:
        return "nonaktif"
    if t == 1:
        return ih.MOUSE_BTN.get(p1, f"mouse p1={p1}")
    if t == 6:
        loop = mc.LOOP_FROM_VALUE.get(p2, f"{p2}x")
        return f"macro slot {p1} ({loop})"
    return f"{ih.KEY_TYPES.get(t, 'tipe ' + str(t))} (p1={p1}, p2={p2})"


# --------------------------------------------------------------- entri teks
# Daftar teks perubahan untuk panel "belum disimpan". Dibuat di sini supaya
# panel Ringkasan, bilah bawah, dan status memakai kalimat yang sama.
def change_lines(base: "Draft", draft: "Draft") -> list[str]:
    out: list[str] = []
    for i, s in enumerate(draft.dpi):
        if i >= len(base.dpi):
            break
        b = base.dpi[i]
        if s.dpi != b.dpi:
            out.append(f"DPI tingkat {i + 1}: {b.dpi} → {s.dpi}")
        if tuple(s.rgb) != tuple(b.rgb):
            out.append(f"Warna tingkat {i + 1}: "
                       f"#{b.rgb[0]:02x}{b.rgb[1]:02x}{b.rgb[2]:02x} → "
                       f"#{s.rgb[0]:02x}{s.rgb[1]:02x}{s.rgb[2]:02x}")
    if draft.max_dpi != base.max_dpi:
        out.append(f"Jumlah tingkat DPI: {base.max_dpi} → {draft.max_dpi}")
    if draft.cur_dpi != base.cur_dpi:
        out.append(f"Tingkat aktif: {base.cur_dpi + 1} → {draft.cur_dpi + 1}")
    if draft.config.get("rate_wireless") != base.config.get("rate_wireless"):
        out.append("Polling wireless: "
                   f"{RATE_LABEL.get(base.config.get('rate_wireless'), '?')} → "
                   f"{RATE_LABEL.get(draft.config.get('rate_wireless'), '?')}")
    if draft.config.get("rate_usb") != base.config.get("rate_usb"):
        out.append("Polling kabel: "
                   f"{RATE_LABEL.get(base.config.get('rate_usb'), '?')} → "
                   f"{RATE_LABEL.get(draft.config.get('rate_usb'), '?')}")
    if draft.config.get("lod") != base.config.get("lod"):
        out.append(f"LOD: {base.config.get('lod')} mm → {draft.config.get('lod')} mm")
    if draft.config.get("debounce") != base.config.get("debounce"):
        out.append(f"Debounce: {base.config.get('debounce')} → "
                   f"{draft.config.get('debounce')} ms")
    if draft.config.get("sleep") != base.config.get("sleep"):
        out.append(f"Waktu tidur: {base.config.get('sleep')} → "
                   f"{draft.config.get('sleep')} menit")
    for key, label in (("motion_sync", "Motion sync"),
                       ("linear_correction", "Linear correction"),
                       ("power_saving", "Sensor power saving")):
        if draft.config.get(key) != base.config.get(key):
            out.append(f"{label}: "
                       f"{'aktif' if base.config.get(key) else 'nonaktif'} → "
                       f"{'aktif' if draft.config.get(key) else 'nonaktif'}")
    for i in range(min(len(base.buttons), len(draft.buttons))):
        if list(base.buttons[i]) != list(draft.buttons[i]):
            out.append(f"Tombol {i + 1} ({ih.BUTTON_NAMES[i]}): "
                       f"{describe_button(base.buttons[i])} → "
                       f"{describe_button(draft.buttons[i])}")
    if draft.rgb != base.rgb:
        out.append(f"Lampu: {_rgb_text(base.rgb)} → {_rgb_text(draft.rgb)}")
    for slot, m in sorted(draft.pending_macros.items()):
        out.append(f"Isi macro slot {slot}: “{m.name}” ({m.summary()})")
    return out


def _rgb_text(state: Optional[tuple[int, int, int]]) -> str:
    if not state:
        return "belum diketahui"
    eff, br, sp = state
    return (f"{ih.RGB_EFFECTS.get(eff, eff)}, "
            f"{ {16: 'redup', 128: 'sedang', 255: 'terang'}.get(br, br)}, "
            f"{ {1: 'lambat', 3: 'sedang', 5: 'cepat'}.get(sp, sp)}")


# --------------------------------------------------------------------- draft
@dataclass
class Draft:
    dpi: list[ih.DpiSlot] = field(default_factory=list)
    max_dpi: int = 5
    cur_dpi: int = 0
    config: dict = field(default_factory=dict)
    buttons: list[list[int]] = field(default_factory=list)
    rgb: Optional[tuple[int, int, int]] = None
    # slot -> Macro yang isinya harus ditulis ke mouse saat Terapkan
    pending_macros: dict = field(default_factory=dict)

    # ---- pembuatan ----
    @classmethod
    def from_device(cls, mouse: "ih.IrisV2") -> "Draft":
        c = mouse.config
        cfg = {k: getattr(c, k) for k in PERF_KEYS}
        return cls(
            dpi=[ih.DpiSlot(s.dpi, tuple(s.rgb)) for s in mouse.dpi],
            max_dpi=max(1, min(6, c.max_dpi)),
            cur_dpi=c.cur_dpi,
            config=cfg,
            buttons=[list(b) for b in mouse.buttons],
            rgb=tuple(mouse.rgb) if mouse.rgb else None,
        )

    def copy(self) -> "Draft":
        return Draft(
            dpi=[ih.DpiSlot(s.dpi, tuple(s.rgb)) for s in self.dpi],
            max_dpi=self.max_dpi,
            cur_dpi=self.cur_dpi,
            config=dict(self.config),
            buttons=[list(b) for b in self.buttons],
            rgb=tuple(self.rgb) if self.rgb else None,
            pending_macros=dict(self.pending_macros),
        )

    def adopt(self, other: "Draft") -> None:
        """Ganti isi draf ini dengan `other` (dipakai Batal / muat ulang)."""
        self.dpi = [ih.DpiSlot(s.dpi, tuple(s.rgb)) for s in other.dpi]
        self.max_dpi = other.max_dpi
        self.cur_dpi = other.cur_dpi
        self.config = dict(other.config)
        self.buttons = [list(b) for b in other.buttons]
        self.rgb = tuple(other.rgb) if other.rgb else None
        self.pending_macros = dict(other.pending_macros)

    # ---- perubahan ----
    def config_changes(self, base: "Draft") -> dict:
        return {k: v for k, v in self.config.items()
                if base.config.get(k) != v}

    def dpi_changed(self, base: "Draft") -> bool:
        if self.max_dpi != base.max_dpi:
            return True
        a = [(s.dpi, tuple(s.rgb)) for s in self.dpi]
        b = [(s.dpi, tuple(s.rgb)) for s in base.dpi]
        return a != b

    def buttons_changed(self, base: "Draft") -> bool:
        return [list(x) for x in self.buttons] != [list(x) for x in base.buttons]

    def sections(self, base: "Draft") -> list[str]:
        out = []
        if self.dpi_changed(base):
            out.append("DPI")
        if self.cur_dpi != base.cur_dpi:
            out.append("Aktif")
        if self.config_changes(base):
            out.append("Performa")
        if self.buttons_changed(base):
            out.append("Tombol")
        if self.rgb != base.rgb:
            out.append("Lampu")
        if self.pending_macros:
            out.append("Macro")
        return out

    def is_dirty(self, base: "Draft") -> bool:
        return bool(self.sections(base))

    def lines(self, base: "Draft") -> list[str]:
        return change_lines(base, self)

    # ---- turunan ----
    def triggers(self) -> dict[int, int]:
        """Tombol -> slot macro, diturunkan dari mapping (bukan disimpan).

        Halaman Macro dulu menyimpan peta sendiri dan menulis mapping tombol
        langsung; itu sebabnya dua tempat bisa berbeda. Sekarang mapping tombol
        satu-satunya sumber, dan peta ini hanya cerminannya.
        """
        out: dict[int, int] = {}
        for i, b in enumerate(self.buttons):
            if len(b) >= 2 and b[0] == 6:
                out[i] = int(b[1])
        return out

    def active_dpi(self) -> Optional[ih.DpiSlot]:
        if 0 <= self.cur_dpi < len(self.dpi):
            return self.dpi[self.cur_dpi]
        return None
