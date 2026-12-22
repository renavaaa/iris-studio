"""Penyimpanan library macro + slot ke tombol, dipakai halaman Macro dan profil."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import autoswitch as aw
import macro as mc


def macros_dir() -> str:
    d = os.path.join(aw.app_dir(), "macro")
    os.makedirs(d, exist_ok=True)
    return d


def library_path() -> str:
    return os.path.join(macros_dir(), "library.json")


@dataclass
class Library:
    macros: list[mc.Macro] = field(default_factory=list)
    # tombol (indeks 0..5) -> slot macro, hanya untuk tombol yang dipetakan
    triggers: dict[int, int] = field(default_factory=dict)

    # ---- pemuatan ----
    @classmethod
    def load(cls) -> "Library":
        try:
            with open(library_path(), encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return cls()
        macros = [mc.Macro.from_json(m) for m in data.get("macros", [])
                  if isinstance(m, dict)]
        trig = {}
        for k, v in (data.get("triggers") or {}).items():
            try:
                trig[int(k)] = int(v)
            except (TypeError, ValueError):
                continue
        return cls(macros, trig)

    def save(self) -> None:
        p = library_path()
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"macros": [m.to_json() for m in self.macros],
                       "triggers": {str(k): v for k, v in self.triggers.items()}},
                      fh, indent=2, ensure_ascii=False)
        os.replace(tmp, p)

    # ---- operasi ----
    def names(self) -> list[str]:
        return [m.name for m in self.macros]

    def by_name(self, name: str) -> mc.Macro | None:
        for m in self.macros:
            if m.name == name:
                return m
        return None

    def by_slot(self, slot: int) -> mc.Macro | None:
        for m in self.macros:
            if m.slot == slot:
                return m
        return None

    def free_slot(self) -> int:
        used = {m.slot for m in self.macros}
        for s in range(1, mc.MAX_SLOTS):
            if s not in used:
                return s
        return 0

    def add(self, m: mc.Macro) -> None:
        old = self.by_name(m.name)
        if old is not None:
            self.macros.remove(old)
        self.macros.append(m)

    def remove(self, name: str) -> None:
        m = self.by_name(name)
        if m is None:
            return
        self.macros.remove(m)
        for btn, slot in list(self.triggers.items()):
            if slot == m.slot:
                del self.triggers[btn]


def parse_text(text: str) -> list[mc.Action]:
    """Teks -> daftar aksi ketik. Mendukung huruf, angka, spasi, dan shift."""
    acts: list[mc.Action] = []
    for ch in text:
        if ch == "\n":
            acts.append(mc.Action("Enter", "down", 10))
            acts.append(mc.Action("Enter", "up", 30))
            continue
        if ch == " ":
            acts.append(mc.Action("Space", "down", 10))
            acts.append(mc.Action("Space", "up", 20))
            continue
        if ch in mc.SHIFT_CHARS:
            base = mc.SHIFT_CHARS[ch]
            acts.append(mc.Action("LeftShift", "down", 5))
            acts.append(mc.Action(base, "down", 10))
            acts.append(mc.Action(base, "up", 15))
            acts.append(mc.Action("LeftShift", "up", 20))
            continue
        up = ch.upper()
        if up not in mc.KEY_USAGE:
            continue
        need_shift = ch.isalpha() and ch.isupper()
        if need_shift:
            acts.append(mc.Action("LeftShift", "down", 5))
        acts.append(mc.Action(up, "down", 10))
        acts.append(mc.Action(up, "up", 15))
        if need_shift:
            acts.append(mc.Action("LeftShift", "up", 20))
    return acts
