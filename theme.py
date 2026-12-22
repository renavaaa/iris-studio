"""Tema gelap untuk widget ttk (Fase 3).

Masalahnya sederhana dan muncul di semua halaman: `ttk.Combobox` memakai tema
bawaan Windows ("vista") yang selalu putih, jadi tiap dropdown tampak seperti
kotak lampu di tengah kartu gelap. `tk` widget (Entry, Button, Label, Listbox)
sudah diwarnai manual di irisstudio; yang tersisa hanya ttk.

Modul ini mengganti tema ke "clam" (satu-satunya tema ttk yang benar-benar
menghormati warna yang kita set) lalu mewarnai TCombobox dan TScrollbar
sekali saja, sehingga kode halaman tidak perlu menyebut nama style.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from palette import ACC, BG, DIM, LINE, PANEL, PANEL2, TXT, f


def apply_ttk(root: tk.Misc) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    # --- Combobox -----------------------------------------------------------
    style.configure(
        "TCombobox",
        fieldbackground=PANEL2,
        background=PANEL2,
        foreground=TXT,
        arrowcolor=DIM,
        bordercolor=LINE,
        lightcolor=PANEL2,
        darkcolor=PANEL2,
        insertcolor=TXT,
        selectbackground=PANEL2,
        selectforeground=TXT,
        padding=(8, 5),
        relief="flat",
        borderwidth=1,
        arrowsize=14,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", PANEL2), ("disabled", PANEL), ("focus", PANEL2)],
        background=[("readonly", PANEL2), ("active", PANEL2), ("disabled", PANEL)],
        foreground=[("readonly", TXT), ("disabled", DIM)],
        arrowcolor=[("active", ACC), ("disabled", "#4a5663")],
        bordercolor=[("focus", ACC), ("active", ACC), ("disabled", LINE)],
        lightcolor=[("focus", ACC)],
        darkcolor=[("focus", ACC)],
        selectbackground=[("readonly", PANEL2)],
        selectforeground=[("readonly", TXT)],
    )

    # Dropdown-nya bukan widget ttk, tapi Tk Listbox di dalam popdown.
    # Tanpa option_add ini, daftar pilihannya tetap putih.
    root.option_add("*TCombobox*Listbox.background", PANEL2)
    root.option_add("*TCombobox*Listbox.foreground", TXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACC)
    root.option_add("*TCombobox*Listbox.selectForeground", "#0b1220")
    root.option_add("*TCombobox*Listbox.borderWidth", 0)
    root.option_add("*TCombobox*Listbox.font", f(9))

    # --- Scrollbar ttk (kalau ada yang memakai) ----------------------------
    for orient in ("Vertical", "Horizontal"):
        style.configure(
            f"{orient}.TScrollbar",
            background=PANEL2,
            troughcolor=BG,
            bordercolor=BG,
            arrowcolor=DIM,
            lightcolor=PANEL2,
            darkcolor=PANEL2,
            width=10,
        )
        style.map(
            f"{orient}.TScrollbar",
            background=[("active", LINE), ("pressed", ACC)],
            arrowcolor=[("active", TXT)],
        )
    return style
