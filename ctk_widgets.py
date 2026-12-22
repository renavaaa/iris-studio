"""Widget dasar bersama untuk IRIS Studio v2 (customtkinter, palet Lapis 2).

Dikumpulkan di satu tempat supaya halaman-halaman tidak menyusun ulang warna,
radius, dan lebar tombol sendiri-sendiri — dan supaya satu perbaikan (mis.
tombol mati yang tidak terbaca mati) berlaku di semua halaman.

Aturan penting yang dijaga di sini:

* `Card.content` adalah frame kosong di dalam kartu. Pemanggil bebas memakai
  `pack` ATAU `grid` di dalamnya — tidak pernah keduanya, karena Tk menolak
  dua geometry manager pada satu induk. `Card.body` sudah dipakai `pack` untuk
  label judul, jadi isi yang butuh `grid` memakai `content`.
* Tidak ada `border_color="transparent"`: CTk melempar ValueError. Untuk tile
  yang tidak terpilih, warna garis disamakan dengan warna isinya.
"""
from __future__ import annotations

import customtkinter as ctk

import palette_ctk as P

# Lebar kolom tabel aturan auto-switch. Dipakai BERSAMA oleh kepala tabel
# (ctk_pages.build_auto) dan baris aturan (irisstudio_ctk._append_rule_row):
# kalau keduanya menyimpan angkanya sendiri-sendiri, judul kolom meleset dari
# isinya. Ditaruh di sini karena keduanya sudah mengimpor modul ini — menaruhnya
# di irisstudio_ctk membuat ctk_pages perlu impor balik (siklus).
RULE_COL_W = (160, 160)


# ------------------------------------------------------------------- bangunan
class Card(ctk.CTkFrame):
    def __init__(self, master, title: str | None = None, pad: int = 14, **kw):
        super().__init__(master, fg_color=P.PANEL, corner_radius=P.R,
                         border_width=1, border_color=P.LINE, **kw)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=pad, pady=pad)
        if title:
            ctk.CTkLabel(self.body, text=title.upper(), text_color=P.DIM,
                         font=(P.FONT, 10, "bold"), anchor="w",
                         ).pack(fill="x", pady=(0, 10))
        self.content = ctk.CTkFrame(self.body, fg_color="transparent")
        self.content.pack(fill="both", expand=True)


def title_label(master, text, size=24, color=None, bold=True):
    return ctk.CTkLabel(master, text=text, text_color=color or P.TXT,
                        font=(P.FONT, size, "bold" if bold else "normal"),
                        anchor="w", justify="left")


def sub_label(master, text, size=12, color=None, wrap=None):
    return ctk.CTkLabel(master, text=text, text_color=color or P.DIM,
                        font=(P.FONT, size), anchor="w", justify="left",
                        wraplength=wrap or 0)


def head(master, title, subtitle):
    """Judul halaman + satu baris penjelasan."""
    box = ctk.CTkFrame(master, fg_color="transparent")
    box.pack(fill="x", pady=(0, 12))
    title_label(box, title).pack(fill="x")
    sub_label(box, subtitle).pack(fill="x", pady=(2, 0))
    return box


def mk_btn(master, text, command=None, kind: str = "ghost", width=None,
           height: int = 32, size: int = 12):
    on = P.BTN[kind]["on"]
    return ctk.CTkButton(
        master, text=text, command=command, height=height,
        width=width or (22 + 7 * len(text)), corner_radius=P.RB, border_width=0,
        font=(P.FONT, size, "bold" if kind in ("primary", "ghost") else "normal"),
        fg_color=on[0], text_color=on[1], hover_color=on[2],
        text_color_disabled=P.DISABLED_FG,
    )


def set_btn_enabled(b, enabled: bool, kind: str) -> None:
    """Rupa tombol hidup/mati dalam satu tempat.

    Tkinter tidak punya `disabledbackground`; hanya `state` yang diubah membuat
    tombol utama tetap biru terang dengan teks abu gelap — pengguna membaca itu
    sebagai "tombolnya tidak ada".
    """
    on, off = P.BTN[kind]["on"], P.BTN[kind]["off"]
    col = on if enabled else off
    b.configure(state="normal" if enabled else "disabled",
                fg_color=col[0], text_color=col[1], hover_color=col[2],
                text_color_disabled=P.DISABLED_FG,
                cursor="hand2" if enabled else "arrow")


def option_menu(master, values, width=170, height=32, size=12, command=None):
    vals = [str(v) for v in values] or ["-"]
    return ctk.CTkOptionMenu(
        master, values=vals, width=width, height=height, corner_radius=P.RB,
        font=(P.FONT, size), fg_color=P.PANEL2, button_color=P.PANEL2,
        button_hover_color=P.LINE, text_color=P.TXT,
        dropdown_fg_color=P.PANEL2, dropdown_text_color=P.TXT,
        dropdown_hover_color=P.LINE, command=command,
    )


def entry(master, width=88, height=30, size=12, center=True):
    return ctk.CTkEntry(master, width=width, height=height, corner_radius=P.RB,
                        fg_color=P.PANEL2, border_color=P.LINE, border_width=1,
                        text_color=P.TXT, font=(P.FONT, size),
                        justify="center" if center else "left")


def slider(master, frm, to, steps, command=None, height=18):
    return ctk.CTkSlider(master, from_=frm, to=to, number_of_steps=steps,
                         height=height, button_length=14, corner_radius=9,
                         fg_color=P.PANEL2, progress_color=P.ACC,
                         button_color=P.TXT, button_hover_color=P.ACC,
                         command=command)


def switch(master, text, command=None):
    return ctk.CTkSwitch(master, text=text, onvalue=True, offvalue=False,
                         command=command, font=(P.FONT, 12), text_color=P.TXT,
                         fg_color=P.PANEL2, progress_color=P.ACC,
                         button_color=P.TXT, button_hover_color=P.TXT,
                         border_width=0, corner_radius=9)


def dot(master, color, size=12):
    return ctk.CTkFrame(master, width=size, height=size,
                        corner_radius=size // 2, fg_color=color)


def small(master, text, size=11, color=None, width=None, anchor="w"):
    return ctk.CTkLabel(master, text=text, text_color=color or P.DIM,
                        font=(P.FONT, size), anchor=anchor, justify="left",
                        width=width or 0)


def sep(master, horizontal=True):
    """Garis pemisah 1 px.

    `height`/`width` harus disebut eksplisit: CTkFrame default 200x200, dan
    garis tegak yang diminta `sticky="ns"` tanpa tinggi akan memaksa kartu
    setinggi 200 px — hero Ringkasan jadi 232 px padahal isinya 60 px.
    """
    if horizontal:
        return ctk.CTkFrame(master, height=1, width=1, fg_color=P.LINE)
    return ctk.CTkFrame(master, width=1, height=1, fg_color=P.LINE)


def tile(master, name, tagline, active: bool):
    """Tile preset: isi penuh + garis ACC saat aktif.

    `wraplength` tagline diperbarui saat tile berubah lebar. Angka mati 190
    membuat tagline terpotong tanpa elipsis ketika empat tile berbagi 750 px —
    teksnya hilang, bukan terlihat sempit.
    """
    f = ctk.CTkFrame(master, fg_color=P.PANEL2 if active else P.PANEL,
                     corner_radius=8, border_width=1,
                     border_color=P.ACC if active else P.LINE)
    inner = ctk.CTkFrame(f, fg_color="transparent")
    inner.pack(fill="both", expand=True, padx=11, pady=8)
    ctk.CTkLabel(inner, text=name, text_color=P.TXT,
                 font=(P.FONT, 13, "bold"), anchor="w").pack(fill="x")
    tag = ctk.CTkLabel(inner, text=tagline, text_color=P.DIM, font=(P.FONT, 10),
                       anchor="w", justify="left", wraplength=160)
    tag.pack(fill="x", pady=(1, 5))
    mark = ctk.CTkLabel(inner, text="● sedang dipakai" if active else "",
                        text_color=P.OK if active else P.PANEL2,
                        font=(P.FONT, 10, "bold"), anchor="w")
    mark.pack(fill="x")
    inner.bind("<Configure>",
               lambda e: tag.configure(wraplength=max(90, e.width - 4)))
    return f, mark
