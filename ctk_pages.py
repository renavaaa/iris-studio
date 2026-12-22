"""Halaman-halaman IRIS Studio v2 (customtkinter, palet Lapis 2).

Satu fungsi per halaman: `build_<nama>(sh, parent) -> refresh()`. Semua
membaca dan menulis ke `sh.draft` — tidak ada halaman yang menyimpan salinan
sendiri, dan tidak ada satu pun yang menyentuh perangkat.

Acuan rupa: `mock/mock_b.py` (render `shots/arah_b/*.png`). Yang dipertahankan
dari acuan: kartu PINDAH PANEL + garis LINE + radius 10, judul halaman 24pt,
bilah draf sebagai kartu terpisah di bawah, keadaan terpilih berupa isi penuh.

Yang sengaja diperbaiki dari mock:
  * hero lebih pendek (angka 34pt, tanpa padding berlebih) supaya kartu preset
    tidak terdorong ke bawah lipatan di 1000x680;
  * tile tidak terpilih memakai garis LINE, bukan "transparent" (CTk melempar
    ValueError untuk transparan pada border_color);
  * nav aktif ditentukan `_restyle_nav()`, bukan indeks tetap.
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox

import customtkinter as ctk

import autoswitch as aw
import ctk_widgets as W
import draft as dr
import iris_hid as ih
import macro as mc
import macrolib as mlib
import palette_ctk as P
import preset as ps

MAX_DPI_SLOTS = 6


# ------------------------------------------------------------------- bantuan
def _rate_text(v) -> str:
    return dr.RATE_LABEL.get(int(v), "?") if v else "?"


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(rgb)


def _rgb_from_hex(hx: str):
    hx = hx.lstrip("#")
    return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))


def _guard(fn):
    """Pembungkus refresh: satu halaman yang error tidak boleh menghentikan
    halaman lain, karena `paint()` memanggil semuanya sekaligus."""
    def run():
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            print(f"[paint] {fn.__name__}: {exc}")
    return run


# ============================================================== halaman: home
def build_home(sh, page):
    W.head(page, "Ringkasan",
           "Status perangkat, dan kendali cepat untuk setelan yang sering diubah.")

    # ---- HERO -----------------------------------------------------------
    # Dua kolom: baterai (kiri) dan profil aktif (kanan), dipisah garis tegak.
    # Angka baterai 34pt, bukan 38pt: di 1000x680 blok setinggi itu mendorong
    # kartu preset ke bawah lipatan dan tile terpotong di tengah teks.
    hero = W.Card(page)
    hero.pack(fill="x", pady=(0, 12))
    h = hero.content
    h.grid_columnconfigure(2, weight=1)

    W.small(h, "BATERAI", 10).grid(row=0, column=0, sticky="w")
    batt = ctk.CTkLabel(h, text="—", text_color=P.DIM,
                          font=(P.FONT, 34, "bold"))
    batt.grid(row=1, column=0, sticky="w", padx=(0, 22))
    bar = ctk.CTkProgressBar(h, height=8, corner_radius=4,
                              progress_color=P.OK, fg_color=P.PANEL2, width=210)
    bar.set(0)
    bar.grid(row=2, column=0, sticky="ew", pady=(2, 0))
    batt_note = W.small(h, "belum tersambung", 11)
    batt_note.grid(row=3, column=0, sticky="w", pady=(6, 0))

    divider = W.sep(h, horizontal=False)
    divider.grid(row=0, column=1, rowspan=4, sticky="ns", padx=22, pady=2)

    W.small(h, "PROFIL AKTIF", 10).grid(row=0, column=2, sticky="w")
    prof = ctk.CTkLabel(h, text="—", text_color=P.TXT,
                          font=(P.FONT, 20, "bold"), anchor="w")
    prof.grid(row=1, column=2, sticky="w")
    prof_sub = ctk.CTkLabel(h, text="belum ada data dari mouse", text_color=P.DIM,
                              font=(P.FONT, 12), anchor="w")
    prof_sub.grid(row=2, column=2, sticky="w", pady=(2, 0))
    prof_fw = ctk.CTkLabel(h, text="", text_color=P.DIM, font=(P.FONT, 11),
                             anchor="w")
    prof_fw.grid(row=3, column=2, sticky="w", pady=(4, 0))

    # ---- PRESET ---------------------------------------------------------
    pre = W.Card(page, "Preset cepat")
    pre.pack(fill="x", pady=(0, 12))
    pre_note = W.small(
        pre.content,
        "Satu klik mengisi DPI, performa, dan lampu sekaligus. Tombol tidak "
        "pernah diubah preset, jadi klik kiri tetap aman. Semua masuk draf dulu.",
        11)
    pre_note.pack(fill="x", pady=(0, 12))
    sh.wrap(pre_note, pad=120)

    prow = ctk.CTkFrame(pre.content, fg_color="transparent")
    prow.pack(fill="x")
    for i in range(4):
        prow.grid_columnconfigure(i, weight=1, uniform="preset")

    tiles = {}
    for i, pre_obj in enumerate(ps.PRESETS):
        f, mark = W.tile(prow, pre_obj.name, pre_obj.tagline, False)
        f.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
        # seluruh tile bisa diklik, bukan hanya teksnya
        for w in (f, *f.winfo_children(), *f.winfo_children()[0].winfo_children()):
            w.bind("<Button-1>", lambda e, k=pre_obj.key: sh.apply_preset(k))
            try:
                w.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass
        tiles[pre_obj.key] = (f, mark)

    # Catatan rincian preset dibiarkan tidak terpack sampai ada isinya: label
    # kosong setinggi 28 px hanya menambah tinggi kartu tanpa memberi informasi.
    pre_detail = W.small(pre.content, "", 11)
    sh.wrap(pre_detail, pad=120)

    # ---- KENDALI CEPAT --------------------------------------------------
    qc = W.Card(page, "Kendali cepat")
    qc.pack(fill="x", pady=(0, 12))
    q = qc.content
    q.grid_columnconfigure(3, weight=1)

    levels = ctk.CTkLabel(q, text="Tingkat DPI aktif", text_color=P.DIM,
                            font=(P.FONT, 12), anchor="w", width=150)
    levels.grid(row=0, column=0, sticky="w", pady=4)
    m_level = W.option_menu(q, ["1"], width=170)
    m_level.grid(row=0, column=1, sticky="w", padx=(0, 24))
    m_level.configure(command=lambda v: sh.home_pick_level(v))

    ctk.CTkLabel(q, text="Polling", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=70).grid(row=0, column=2, sticky="w")
    m_rate = W.option_menu(q, list(dr.RATE_LABEL.values()), width=170)
    m_rate.grid(row=0, column=3, sticky="w")
    m_rate.configure(command=lambda v: sh.home_pick_rate(v))

    ctk.CTkLabel(q, text="LOD", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=150).grid(row=1, column=0, sticky="w", pady=4)
    m_lod = W.option_menu(q, ["1 mm", "2 mm"], width=170)
    m_lod.grid(row=1, column=1, sticky="w", padx=(0, 24))
    m_lod.configure(command=lambda v: sh.home_pick_lod(v))

    ctk.CTkLabel(q, text="Lampu", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=70).grid(row=1, column=2, sticky="w")
    m_lamp = W.option_menu(q, list(ih.RGB_EFFECTS.values()), width=170)
    m_lamp.grid(row=1, column=3, sticky="w")
    m_lamp.configure(command=lambda v: sh.home_pick_effect(v))

    # ---- BELUM DISIMPAN -------------------------------------------------
    pend = W.Card(page, "Belum disimpan")
    pend.pack(fill="x")
    pend_note = ctk.CTkLabel(
        pend.content, text="", text_color=P.DIM, font=(P.FONT, 11),
        anchor="w", justify="left")
    pend_note.pack(fill="x")
    sh.wrap(pend_note, pad=120)

    def refresh():
        d = sh.draft
        info = sh.info()
        if info.get("battery") is None:
            batt.configure(text="—", text_color=P.DIM)
            bar.set(0)
            bar.configure(progress_color=P.LINE)
            batt_note.configure(text="belum tersambung")
        else:
            b = info["battery"]
            color = P.OK if b > 50 else (P.WARN if b > 20 else P.BAD)
            batt.configure(text=f"{b}%", text_color=color)
            bar.set(b / 100)
            bar.configure(progress_color=color)
            batt_note.configure(
                text="Sedang diisi (kabel)" if info.get("charging")
                else ("Wireless · NearLink" if info.get("wireless", True) else "Kabel"))

        act = d.active_dpi()
        prof.configure(text=f"Onboard #{info.get('profile', 0) + 1}"
                            if info.get("profile") is not None else "—")
        if act is not None:
            prof_sub.configure(text=f"{act.dpi} DPI · {_rate_text(d.config.get('rate_wireless'))}"
                                    f" · LOD {d.config.get('lod', 1)} mm")
        else:
            prof_sub.configure(text="belum ada data dari mouse")
        if info.get("fw_mouse"):
            prof_fw.configure(text=f"Firmware mouse {info['fw_mouse']} · "
                                   f"dongle {info.get('fw_dongle', '-')}")
        else:
            prof_fw.configure(text="")

        # penanda preset: dihitung dari draf, bukan diingat dari klik terakhir
        for key, (f, mark) in tiles.items():
            pre_obj = ps.BY_KEY[key]
            on = ps.matches(d, pre_obj)
            f.configure(fg_color=P.PANEL2 if on else P.PANEL,
                        border_color=P.ACC if on else P.LINE)
            mark.configure(text="● sedang dipakai" if on else "",
                           text_color=P.OK if on else P.PANEL2)
        if sh.preset_key and sh.preset_key in ps.BY_KEY:
            pre_obj = ps.BY_KEY[sh.preset_key]
            pre_detail.configure(text=f"Preset {pre_obj.name}: "
                                      + " · ".join(pre_obj.detail_lines())
                                      + "  (tombol tidak diubah)")
            if not pre_detail.winfo_manager():
                pre_detail.pack(fill="x", pady=(10, 0))
        elif pre_detail.winfo_manager():
            pre_detail.pack_forget()

        m_level.configure(values=[f"{i + 1}. {d.dpi[i].dpi} DPI"
                                  for i in range(min(len(d.dpi), d.max_dpi))] or ["-"])
        if act is not None:
            m_level.set(f"{d.cur_dpi + 1}. {act.dpi} DPI")
        m_rate.set(_rate_text(d.config.get("rate_wireless")))
        m_lod.set(f"{d.config.get('lod', 1)} mm")
        m_lamp.set(ih.RGB_EFFECTS.get((d.rgb or (1,))[0], "Konstan"))

        lines = d.lines(sh.base)
        if not lines:
            pend_note.configure(
                text="Layar sama dengan isi mouse. Ubah apa saja lewat halaman di "
                     "kiri atau panel cepat di atas — perubahan baru dikirim saat "
                     "kamu menekan Terapkan ke mouse.", text_color=P.DIM)
        else:
            pend_note.configure(text="\n".join("• " + x for x in lines),
                                text_color=P.WARN)

    return _guard(refresh)


# =============================================================== halaman: dpi
def build_dpi(sh, page):
    W.head(page, "DPI",
           "6 tingkat DPI, masing-masing dengan warna indikator sendiri. "
           "Perubahan baru masuk ke mouse lewat Terapkan.")

    card = W.Card(page)
    card.pack(fill="x")
    c = card.content
    c.grid_columnconfigure(1, weight=1)

    ctk.CTkLabel(c, text="Jumlah tingkat aktif", text_color=P.DIM,
                   font=(P.FONT, 12), anchor="w"
                   ).grid(row=0, column=0, sticky="w", pady=(0, 12))
    m_count = W.option_menu(c, [str(i) for i in range(1, MAX_DPI_SLOTS + 1)],
                            width=90, height=30)
    m_count.grid(row=0, column=2, sticky="e", pady=(0, 12))
    m_count.configure(command=lambda v: sh.on_dpi_count(v))

    rows = []
    for i in range(MAX_DPI_SLOTS):
        r = i + 1
        pill = ctk.CTkFrame(c, fg_color="transparent")
        pill.grid(row=r, column=0, sticky="w", pady=6)
        sw = W.dot(pill, P.TXT, 12)
        sw.pack(side="left", pady=2)
        sw.bind("<Button-1>", lambda e, idx=i: sh.pick_color(idx))
        sw.configure(cursor="hand2")
        ctk.CTkLabel(pill, text=f"Tingkat {i + 1}", text_color=P.TXT,
                       font=(P.FONT, 12), anchor="w", width=76
                       ).pack(side="left", padx=(8, 0))

        sl = W.slider(c, ih.DPI_MIN, ih.DPI_MAX,
                      int((ih.DPI_MAX - ih.DPI_MIN) / ih.DPI_STEP))
        sl.grid(row=r, column=1, sticky="ew", padx=(0, 16), pady=6)
        sl.configure(command=lambda v, idx=i: sh.on_dpi(idx, v))

        ent = W.entry(c, width=88, height=30)
        ent.grid(row=r, column=2, sticky="e", pady=6)
        ent.bind("<Return>", lambda e, idx=i: sh.on_dpi_entry(idx))
        ent.bind("<FocusOut>", lambda e, idx=i: sh.on_dpi_entry(idx))
        rows.append((sl, ent, sw))

    note = W.small(page, "Urutan tingkat dipakai tombol DPI di mouse. Warna tiap "
                         "tingkat menjadi warna LED saat tingkat itu aktif.", 11)
    note.pack(fill="x", pady=(10, 0))
    sh.wrap(note, pad=40)
    sh.dpi_rows = rows

    def refresh():
        d = sh.draft
        m_count.set(str(max(1, min(MAX_DPI_SLOTS, d.max_dpi))))
        for i, (sl, ent, sw) in enumerate(rows):
            slot = d.dpi[i] if i < len(d.dpi) else None
            val = slot.dpi if slot else ih.DPI_MIN
            sl.set(val)
            ent.delete(0, "end")
            ent.insert(0, str(val))
            sw.configure(fg_color=_hex(slot.rgb) if slot else P.DISABLED_FG)
            # tingkat di luar jumlah aktif: diredupkan, bukan disembunyikan,
            # supaya urutan dan jumlahnya tetap terbaca
            dim = i >= d.max_dpi
            sl.configure(progress_color=P.PANEL2 if dim else P.ACC,
                         button_color=P.DISABLED_FG if dim else P.TXT)
            ent.configure(text_color=P.DISABLED_FG if dim else P.TXT,
                          border_color=P.LINE)
            sw.configure(fg_color=P.PANEL2 if (dim and slot) else
                         (_hex(slot.rgb) if slot else P.DISABLED_FG))

    return _guard(refresh)


# ============================================================== halaman: keys
def build_keys(sh, page):
    W.head(page, "Tombol",
           "Pemetaan ulang 6 tombol. Satu-satunya tempat mapping tombol diubah "
           "— halaman Macro memakai hasilnya.")

    card = W.Card(page)
    card.pack(fill="x")
    c = card.content
    c.grid_columnconfigure(3, weight=1)

    hdr = ctk.CTkFrame(c, fg_color="transparent")
    hdr.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 6))
    for text, width, side in (("TOMBOL", 150, "left"), ("FUNGSI BARU", 250, "left"),
                              ("FUNGSI DI MOUSE (SEKARANG → DRAF)", 0, "left")):
        ctk.CTkLabel(hdr, text=text, text_color=P.DIM,
                       font=(P.FONT, 10, "bold"), anchor="w",
                       width=width).pack(side=side, padx=(0, 12))

    rows = []
    values = (["(tanpa perubahan)"]
              + [ih.MOUSE_FN_LABEL[c_] for c_, _, _ in ih.MOUSE_FN_INFO]
              + ["Macro (pilih di halaman Macro)", "Nonaktif"])

    for i, (num, bname, func, _warn) in enumerate(ih.BUTTON_INFO):
        r = i + 1
        box = ctk.CTkFrame(c, fg_color="transparent")
        box.grid(row=r, column=0, sticky="w", pady=(6, 0))
        ctk.CTkLabel(box, text=f"{num + 1}. {bname}", text_color=P.TXT,
                       font=(P.FONT, 12, "bold" if num == 0 else "normal"),
                       anchor="w", width=96).pack(anchor="w")
        ctk.CTkLabel(box, text=func, text_color=P.DIM, font=(P.FONT, 10),
                       anchor="w", wraplength=210, justify="left"
                       ).pack(anchor="w")

        m = W.option_menu(c, values, width=250, height=30, size=11)
        m.grid(row=r, column=1, sticky="w", padx=(8, 12), pady=(6, 0))
        m.configure(command=lambda v, idx=i: sh.on_key_pick(idx, v))

        cur = ctk.CTkLabel(c, text="—", text_color=P.DIM, font=(P.FONT, 11),
                             anchor="w", justify="left")
        cur.grid(row=r, column=3, sticky="w", pady=(6, 0))
        sh.wrap(cur, pad=330)
        rows.append((m, cur))

    note = W.small(page, "“Nonaktif” mematikan tombol itu. Aturan yang dijaga: minimal "
                         "satu tombol harus tetap berfungsi sebagai klik kiri — kalau "
                         "semua tombol klik kiri dimatikan, Terapkan ditolak. Pindahkan "
                         "dulu klik kiri ke tombol lain (mis. Maju), baru tombol Kiri "
                         "boleh dipakai untuk macro.", 11)
    note.pack(fill="x", pady=(10, 0))
    sh.wrap(note, pad=40)

    brow = ctk.CTkFrame(page, fg_color="transparent")
    brow.pack(fill="x", pady=(12, 0))
    W.mk_btn(brow, "Muat ulang dari mouse", sh.reload_draft, "ghost"
             ).pack(side="left")
    W.mk_btn(brow, "⟲ Pulihkan tombol standar", sh.restore_default_buttons, "warn"
             ).pack(side="left", padx=8)
    W.mk_btn(brow, "Batalkan perubahan", sh.discard_draft, "ghost"
             ).pack(side="left")

    def refresh():
        d = sh.draft
        for i, (m, cur) in enumerate(rows):
            now_b = list(sh.base.buttons[i]) if i < len(sh.base.buttons) else [0, 0, 0]
            new_b = list(d.buttons[i]) if i < len(d.buttons) else now_b
            changed = now_b != new_b
            now_txt = dr.describe_button(now_b)
            new_txt = dr.describe_button(new_b)
            cur.configure(text=f"{now_txt}  →  {new_txt}" if changed else now_txt,
                          text_color=P.WARN if changed else P.DIM)
            m.configure(state="normal")
            if not changed:
                m.set("(tanpa perubahan)")
            elif new_b[0] == 0:
                m.set("Nonaktif")
            elif new_b[0] == 1:
                m.set(ih.MOUSE_FN_LABEL.get(new_b[1], "(tanpa perubahan)"))
            else:
                m.set("Macro (pilih di halaman Macro)")

    return _guard(refresh)


# ============================================================== halaman: perf
def build_perf(sh, page):
    W.head(page, "Performa",
           "Polling rate, tinggi angkat sensor, dan perilaku daya. Semua masuk "
           "draf dulu — Terapkan untuk mengirim ke mouse.")

    card = W.Card(page, "Sensor & polling")
    card.pack(fill="x")
    c = card.content
    c.grid_columnconfigure(1, weight=1)

    def row_label(r, text):
        ctk.CTkLabel(c, text=text, text_color=P.DIM, font=(P.FONT, 12),
                       anchor="w", width=210
                       ).grid(row=r, column=0, sticky="w", pady=5)

    row_label(0, "Polling rate (wireless)")
    m_rw = W.option_menu(c, list(dr.RATE_LABEL.values()), width=140, height=30)
    m_rw.grid(row=0, column=1, sticky="w", pady=5)
    m_rw.configure(command=lambda v: sh.set_perf("rate_wireless", dr.RATE_VALUE.get(v)))

    row_label(1, "Polling rate (kabel)")
    m_ru = W.option_menu(c, list(dr.RATE_LABEL.values()), width=140, height=30)
    m_ru.grid(row=1, column=1, sticky="w", pady=5)
    m_ru.configure(command=lambda v: sh.set_perf("rate_usb", dr.RATE_VALUE.get(v)))

    row_label(2, "LOD (lift-off distance)")
    m_lod = W.option_menu(c, ["1 mm", "2 mm"], width=140, height=30)
    m_lod.grid(row=2, column=1, sticky="w", pady=5)
    m_lod.configure(command=lambda v: sh.set_perf("lod", int(v.split()[0])))

    row_label(3, "Debounce (ms)")
    sl_deb = W.slider(c, 0, 20, 20)
    sl_deb.grid(row=3, column=1, sticky="ew", pady=(12, 0), padx=(0, 12))
    sl_deb.configure(command=lambda v: sh.set_perf("debounce", int(round(v))))
    lbl_deb = ctk.CTkLabel(c, text="0 ms", text_color=P.TXT,
                             font=(P.FONT, 12, "bold"), anchor="e", width=64)
    lbl_deb.grid(row=3, column=2, sticky="e", pady=(12, 0))

    row_label(4, "Waktu tidur (menit)")
    sl_sleep = W.slider(c, 1, 120, 119)
    sl_sleep.grid(row=4, column=1, sticky="ew", pady=(10, 4), padx=(0, 12))
    sl_sleep.configure(command=lambda v: sh.set_perf("sleep", int(round(v))))
    lbl_sleep = ctk.CTkLabel(c, text="2 mnt", text_color=P.TXT,
                               font=(P.FONT, 12, "bold"), anchor="e", width=64)
    lbl_sleep.grid(row=4, column=2, sticky="e", pady=(10, 4))

    card2 = W.Card(page, "Opsi lanjutan")
    card2.pack(fill="x", pady=(14, 0))
    c2 = card2.content
    switches = {}
    for key, label, note in (
            ("motion_sync", "Motion sync",
             "Menyelaraskan laporan gerak dengan polling; pointer terasa lebih rata."),
            ("linear_correction", "Linear correction",
             "Mengoreksi gerak cepat jadi garis lurus; berguna untuk editor gambar."),
            ("power_saving", "Sensor power saving",
             "Menurunkan daya saat pointer diam — sedikit menambah jeda bangun.")):
        row = ctk.CTkFrame(c2, fg_color="transparent")
        row.pack(fill="x", pady=4)
        sw = W.switch(row, label, command=lambda k=key: sh.set_perf_switch(k))
        sw.pack(side="left")
        W.small(row, note, 11).pack(side="left", padx=(14, 0))
        switches[key] = sw

    brow = ctk.CTkFrame(page, fg_color="transparent")
    brow.pack(fill="x", pady=(16, 0))
    W.mk_btn(brow, "Muat ulang dari mouse", sh.reload_draft, "ghost").pack(side="left")
    W.mk_btn(brow, "Batalkan perubahan", sh.discard_draft, "ghost").pack(side="left", padx=8)

    def refresh():
        d = sh.draft
        m_rw.set(_rate_text(d.config.get("rate_wireless")))
        m_ru.set(_rate_text(d.config.get("rate_usb")))
        m_lod.set(f"{d.config.get('lod', 1)} mm")
        deb = int(d.config.get("debounce", 0))
        sl_deb.set(deb)
        lbl_deb.configure(text=f"{deb} ms")
        slp = int(d.config.get("sleep", 2))
        sl_sleep.set(slp)
        lbl_sleep.configure(text=f"{slp} mnt")
        for key, sw in switches.items():
            if bool(d.config.get(key)):
                sw.select()
            else:
                sw.deselect()

    return _guard(refresh)


# =============================================================== halaman: rgb
def build_rgb(sh, page):
    W.head(page, "Lampu", "Efek, kecerahan, dan kecepatan LED.")

    card = W.Card(page)
    card.pack(fill="x")
    c = card.content
    c.grid_columnconfigure(1, weight=1)

    def row_label(r, text):
        ctk.CTkLabel(c, text=text, text_color=P.DIM, font=(P.FONT, 12),
                       anchor="w", width=210
                       ).grid(row=r, column=0, sticky="w", pady=5)

    row_label(0, "Efek")
    m_eff = W.option_menu(c, ["Konstan", "Napas", "Aliran cahaya", "Mati"],
                          width=170, height=30)
    m_eff.grid(row=0, column=1, sticky="w", pady=5)
    m_eff.configure(command=lambda v: sh.set_rgb(0, v))

    row_label(1, "Kecepatan")
    m_spd = W.option_menu(c, list(ih.RGB_SPEEDS.keys()), width=170, height=30)
    m_spd.grid(row=1, column=1, sticky="w", pady=5)
    m_spd.configure(command=lambda v: sh.set_rgb(2, v))

    row_label(2, "Kecerahan")
    m_bri = W.option_menu(c, list(ih.RGB_BRIGHT.keys()), width=170, height=30)
    m_bri.grid(row=2, column=1, sticky="w", pady=5)
    m_bri.configure(command=lambda v: sh.set_rgb(1, v))

    note = W.small(c, "", 11)
    note.grid(row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))
    sh.wrap(note, pad=130)

    prev = W.Card(page, "Pratinjau tingkat DPI")
    prev.pack(fill="both", expand=True, pady=(14, 0))
    cv = tk.Canvas(prev.content, bg=P.PANEL, highlightthickness=0, height=150)
    cv.pack(fill="both", expand=True)
    cv.bind("<Configure>", lambda e: sh.draw_preview())

    brow = ctk.CTkFrame(page, fg_color="transparent")
    brow.pack(fill="x", pady=(16, 0))
    W.mk_btn(brow, "Muat ulang dari mouse", sh.reload_draft, "ghost").pack(side="left")
    W.mk_btn(brow, "Batalkan perubahan", sh.discard_draft, "ghost").pack(side="left", padx=8)

    def refresh():
        state = sh.draft.rgb
        if state is None:
            # Perangkat tidak bisa ditanya state lampunya; jangan menebak.
            m_eff.set("Konstan")
            m_spd.set("Sedang")
            m_bri.set("Sedang")
            note.configure(
                text="Mouse tidak menyimpan status lampu yang bisa dibaca ulang. "
                     "Nilai di atas adalah pilihan default — Terapkan untuk mengubahnya.",
                text_color=P.WARN)
        else:
            eff, br, sp = state
            m_eff.set(ih.RGB_EFFECTS.get(eff, "Konstan"))
            m_spd.set({1: "Lambat", 3: "Sedang", 5: "Cepat"}.get(sp, "Sedang"))
            m_bri.set({16: "Redup", 128: "Sedang", 255: "Terang"}.get(br, "Sedang"))
            note.configure(
                text="Nilai di bawah adalah pengaturan terakhir yang dikirim aplikasi "
                     "ini. Warna tiap tingkat DPI diatur di halaman DPI.",
                text_color=P.DIM)
        sh.draw_preview()

    sh.prev_canvas = cv
    return _guard(refresh)


# ============================================================= halaman: macro
def build_macro(sh, page):
    W.head(page, "Macro",
           "Rangkaian tombol yang dijalankan oleh mouse sendiri, tersimpan di "
           "memori mouse.")

    foot = W.small(
        page,
        "Isi macro disimpan di mouse dan dijalankan mouse sendiri — tetap bekerja "
        "walau aplikasi ditutup. Mouse tidak bisa membaca balik isi macro, jadi "
        "daftar di sini sumber kebenarannya. “Pasang” hanya mengubah draf; isi "
        "slot baru ditulis saat kamu menekan Terapkan ke mouse.", 11)
    foot.pack(fill="x", pady=(10, 0))
    sh.wrap(foot, pad=40)

    body = ctk.CTkFrame(page, fg_color="transparent")
    body.pack(fill="both", expand=True, before=foot)
    body.grid_columnconfigure(1, weight=1)

    # ---- kolom kiri: daftar -------------------------------------------
    left = W.Card(body, "Daftar macro")
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
    left.configure(width=236)
    list_host = ctk.CTkFrame(left.content, fg_color="transparent")
    list_host.pack(fill="both", expand=True)

    lrow = ctk.CTkFrame(left.content, fg_color="transparent")
    lrow.pack(fill="x", pady=(10, 0))
    W.mk_btn(lrow, "+ Baru", sh.macro_new, "primary", width=88).pack(side="left")
    W.mk_btn(lrow, "Hapus", sh.macro_delete, "warn", width=80).pack(side="left", padx=6)

    # ---- kolom kanan: editor ------------------------------------------
    right = ctk.CTkFrame(body, fg_color="transparent")
    right.grid(row=0, column=1, sticky="nsew")

    ecard = W.Card(right)
    ecard.pack(fill="x")
    e = ecard.content
    e.grid_columnconfigure(1, weight=1)

    ctk.CTkLabel(e, text="Nama", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=110).grid(row=0, column=0, sticky="w", pady=4)
    en_name = W.entry(e, width=170, height=32, center=False)
    en_name.grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)
    en_name.bind("<FocusOut>", lambda ev: sh.macro_sync_form())

    ctk.CTkLabel(e, text="Slot", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=110).grid(row=1, column=0, sticky="w", pady=4)
    m_slot = W.option_menu(e, [str(i) for i in range(1, mc.MAX_SLOTS)],
                           width=90, height=30)
    m_slot.grid(row=1, column=1, sticky="w", pady=4)
    m_slot.configure(command=lambda v: sh.macro_sync_form())

    ctk.CTkLabel(e, text="Pengulangan", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=110).grid(row=2, column=0, sticky="w", pady=4)
    m_loop = W.option_menu(e, [label for label, _, _ in mc.LOOP_CHOICES],
                           width=186, height=30)
    m_loop.grid(row=2, column=1, sticky="w", pady=4)
    m_loop.configure(command=lambda v: sh.macro_sync_form())

    loop_hint = W.small(e, "", 11)
    loop_hint.grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))
    sh.wrap(loop_hint, pad=360, minimum=260)

    ctk.CTkLabel(e, text="Ketik teks", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=110).grid(row=4, column=0, sticky="w", pady=(10, 4))
    en_text = W.entry(e, width=170, height=32, center=False)
    en_text.grid(row=4, column=1, sticky="ew", pady=(10, 4))
    W.mk_btn(e, "Isi langkah", sh.macro_from_text, "ghost", width=104, height=30
             ).grid(row=4, column=2, sticky="e", padx=(8, 0), pady=(10, 4))

    ctk.CTkLabel(e, text="Tambah langkah", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=110).grid(row=5, column=0, sticky="w", pady=4)
    addrow = ctk.CTkFrame(e, fg_color="transparent")
    addrow.grid(row=5, column=1, columnspan=2, sticky="w", pady=4)
    m_key = W.option_menu(addrow, sorted(mc.KEY_USAGE) + list(mc.MOUSE_IN_MACRO),
                          width=130, height=30)
    m_key.pack(side="left")
    m_key.set("A")
    ctk.CTkLabel(addrow, text="jeda", text_color=P.DIM, font=(P.FONT, 12)
                   ).pack(side="left", padx=(12, 4))
    en_delay = W.entry(addrow, width=64, height=30)
    en_delay.pack(side="left")
    en_delay.insert(0, "20")
    ctk.CTkLabel(addrow, text="ms", text_color=P.DIM, font=(P.FONT, 12)
                   ).pack(side="left", padx=(4, 0))

    # Tiga tombol aksi di baris sendiri: satu baris bersama combo + jeda sudah
    # pernah memaksa halaman lebih lebar dari jendela minimum.
    b3 = ctk.CTkFrame(e, fg_color="transparent")
    b3.grid(row=6, column=1, columnspan=2, sticky="w", pady=(6, 0))
    W.mk_btn(b3, "↓ tekan", lambda: sh.macro_add_step("down"), "ghost", width=88
             ).pack(side="left")
    W.mk_btn(b3, "↑ lepas", lambda: sh.macro_add_step("up"), "ghost", width=88
             ).pack(side="left", padx=6)
    W.mk_btn(b3, "⏱ jeda", lambda: sh.macro_add_step("delay"), "ghost", width=88
             ).pack(side="left")

    scard = W.Card(right, "Langkah")
    scard.pack(fill="x", pady=(10, 0))
    steps_host = ctk.CTkFrame(scard.content, fg_color="transparent")
    steps_host.pack(fill="x")
    srow = ctk.CTkFrame(scard.content, fg_color="transparent")
    srow.pack(fill="x", pady=(8, 0))
    W.mk_btn(srow, "Hapus langkah", sh.macro_del_step, "ghost", width=120
             ).pack(side="left")
    W.mk_btn(srow, "Kosongkan", sh.macro_clear_steps, "ghost", width=96
             ).pack(side="left", padx=6)
    mc_info = W.small(srow, "", 11)
    mc_info.pack(side="right")

    tcard = W.Card(right, "Pasang ke tombol")
    tcard.pack(fill="x", pady=(12, 0))
    t = tcard.content
    t.grid_columnconfigure(1, weight=1)
    ctk.CTkLabel(t, text="Tombol", text_color=P.DIM, font=(P.FONT, 12),
                   anchor="w", width=110).grid(row=0, column=0, sticky="w")
    # 300, bukan 430: label tombol memang panjang (menyebut akibatnya), tapi
    # 430 px + kolom label memaksa halaman 788 px — lebih lebar dari host 756
    # dan seluruh kolom kanan terpotong tanpa error.
    m_btn = W.option_menu(t, [ih.BUTTON_LABEL[i] for i in range(6)],
                          width=300, height=30, size=11)
    m_btn.grid(row=0, column=1, sticky="ew")
    m_btn.set(ih.BUTTON_LABEL[4])          # default: Maju (paling aman)
    m_btn.configure(command=lambda v: sh.update_macro_warn())

    warn = W.small(t, "", 11)
    warn.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
    sh.wrap(warn, pad=360, minimum=260)

    brow = ctk.CTkFrame(t, fg_color="transparent")
    brow.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
    W.mk_btn(brow, "Pasang ke tombol (masuk draf)", sh.macro_apply, "primary",
             width=250).pack(side="left")
    brow2 = ctk.CTkFrame(t, fg_color="transparent")
    brow2.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
    W.mk_btn(brow2, "Uji di sini", sh.macro_test_local, "ghost", width=110
             ).pack(side="left")
    W.mk_btn(brow2, "Lepas dari tombol", sh.macro_detach, "ghost", width=150
             ).pack(side="left", padx=6)

    # Halaman ini yang paling mudah melebihi lebar host (dua kolom + tabel
    # langkah). Simpan acuan supaya bisa diperiksa tanpa membuka jendela.
    sh.mc = {
        "list_host": list_host, "steps_host": steps_host,
        "name": en_name, "slot": m_slot, "loop": m_loop, "loop_hint": loop_hint,
        "text": en_text, "key": m_key, "delay": en_delay,
        "btn": m_btn, "warn": warn, "info": mc_info, "rows": [],
    }

    # Pilih macro pertama saat halaman dibangun. Tanpa ini daftar menampilkan
    # "Ketik GG · 8 langkah" sementara panel Langkah berkata "belum ada
    # langkah" — dua bagian layar yang saling bertentangan.
    if not sh.macro_sel and sh.library.macros:
        sh.macro_sel = sh.library.macros[0].name
    sh.refresh_macro_list()
    sh.load_macro_form()
    sh.update_macro_warn()
    sh.update_macro_loop_hint()

    def refresh():
        sh.refresh_macro_list()
        sh.render_steps()
        sh.update_macro_warn()

    return _guard(refresh)


# =========================================================== halaman: profile
def build_profile(sh, page):
    W.head(page, "Profil",
           "Simpan konfigurasi ke file JSON, atau pulihkan dari file.")

    card = W.Card(page)
    card.pack(fill="x")
    note = W.small(card.content,
                   "Profil menyimpan DPI, tombol, performa, dan lampu dalam satu "
                   "file. Yang diekspor adalah draf — apa yang kamu lihat di layar.",
                   11)
    note.pack(fill="x")
    sh.wrap(note, pad=120)
    row = ctk.CTkFrame(card.content, fg_color="transparent")
    row.pack(fill="x", pady=(12, 0))
    W.mk_btn(row, "Ekspor draf…", sh.export_profile, "ghost").pack(side="left")
    W.mk_btn(row, "Buka folder profil", sh.open_profiles_dir, "ghost"
             ).pack(side="left", padx=8)
    W.mk_btn(row, "Impor ke draf…", sh.import_profile, "ghost").pack(side="left")

    lib = W.Card(page, "Profil di folder")
    lib.pack(fill="both", expand=True, pady=(14, 0))
    head_row = ctk.CTkFrame(lib.content, fg_color="transparent")
    head_row.pack(fill="x", pady=(0, 6))
    ctk.CTkLabel(head_row, text="NAMA FILE", text_color=P.DIM,
                   font=(P.FONT, 10, "bold"), anchor="w", width=200
                   ).pack(side="left")
    ctk.CTkLabel(head_row, text="ISI", text_color=P.DIM,
                   font=(P.FONT, 10, "bold"), anchor="w"
                   ).pack(side="left")

    pf_host = ctk.CTkFrame(lib.content, fg_color="transparent")
    pf_host.pack(fill="x")
    pf_lbl = W.small(lib.content, "", 10)
    pf_lbl.pack(fill="x", pady=(10, 0))
    sh.pf = {"host": pf_host, "lbl": pf_lbl}

    def refresh():
        sh.refresh_profile_list()

    return _guard(refresh)


# ============================================================== halaman: auto
def build_auto(sh, page):
    W.head(page, "Auto-switch",
           "Profil ditulis otomatis saat aplikasi di depan berganti. Aturannya "
           "dicocokkan dari nama exe, bukan judul jendela.")

    card = W.Card(page, "Aturan")
    card.pack(fill="x")
    c = card.content

    top = ctk.CTkFrame(c, fg_color="transparent")
    top.pack(fill="x")
    ctk.CTkLabel(top, text="Profil bawaan (kalau tidak ada aturan yang cocok)",
                   text_color=P.DIM, font=(P.FONT, 12), anchor="w"
                   ).pack(side="left")
    m_def = W.option_menu(top, ["(tidak ada)"], width=220, height=30)
    m_def.pack(side="right")
    m_def.configure(command=lambda v: sh.auto_set_default(v))

    hdr = ctk.CTkFrame(c, fg_color="transparent")
    hdr.pack(fill="x", pady=(14, 4))
    # Lebar diambil dari ctk_widgets.RULE_COL_W — angka yang sama dipakai
    # baris aturan, supaya judul kolom tidak meleset dari isinya.
    for text, width in (("NAMA EXE", W.RULE_COL_W[0]), ("PROFIL", W.RULE_COL_W[1])):
        ctk.CTkLabel(hdr, text=text, text_color=P.DIM, font=(P.FONT, 10, "bold"),
                       anchor="w", width=width).pack(side="left", padx=(0, 10))
    ctk.CTkLabel(hdr, text="CATATAN (di bawah tiap baris)", text_color=P.DIM,
                 font=(P.FONT, 10, "bold"), anchor="w").pack(side="left")

    rules_host = ctk.CTkFrame(c, fg_color="transparent")
    rules_host.pack(fill="x")

    row = ctk.CTkFrame(c, fg_color="transparent")
    row.pack(fill="x", pady=(10, 0))
    W.mk_btn(row, "+ Baris kosong", sh.add_empty_rule, "ghost").pack(side="left")
    W.mk_btn(row, "+ Tambah dari aplikasi aktif", sh.add_from_foreground, "ghost"
             ).pack(side="left", padx=8)

    act = W.Card(page, "Status")
    act.pack(fill="x", pady=(14, 0))
    sw = W.switch(act.content, "Aktifkan auto-switch", command=sh.toggle_auto)
    sw.pack(side="left")
    auto_lbl = W.small(act.content, "", 11)
    auto_lbl.pack(side="left", padx=(14, 0))
    sh.wrap(auto_lbl, pad=280, minimum=220)

    # Baris kedua: apa yang pengawas lakukan terakhir kali. Tanpa ini, pertanyaan
    # "kenapa profil tidak berganti?" tidak punya jawaban di layar.
    stat_row = ctk.CTkFrame(act.content, fg_color="transparent")
    stat_row.pack(fill="x", pady=(10, 0))
    W.small(stat_row, "Pengawas:", 11).pack(side="left")
    status_lbl = W.small(stat_row, "belum berjalan.", 11, color=P.DISABLED_FG)
    status_lbl.pack(side="left", padx=(8, 0))
    sh.wrap(status_lbl, pad=320, minimum=240)

    brow = ctk.CTkFrame(page, fg_color="transparent")
    brow.pack(fill="x", pady=(10, 0))
    W.mk_btn(brow, "Simpan aturan", sh.save_rules, "primary", width=150
             ).pack(side="left")
    W.mk_btn(brow, "Muat ulang aturan", sh.load_rules, "ghost", width=150
             ).pack(side="left", padx=8)

    note = W.small(page,
                   "Pengawas berjalan di aplikasi ini dan menerapkan profil "
                   "(termasuk isi macro) tiap ~1 detik.", 11)
    note.pack(fill="x", pady=(8, 0))
    sh.wrap(note, pad=40)
    # Ruang bawah: label ini digulung dua baris pada lebar sempit, dan tanpa
    # jarak ia menempel ke tepi bawah host sehingga baris keduanya terpotong.
    ctk.CTkFrame(page, fg_color="transparent", height=18).pack(fill="x")

    sh.auto = {"default": m_def, "host": rules_host, "switch": sw, "lbl": auto_lbl,
               "status": status_lbl}

    def refresh():
        sh.refresh_rule_ui()

    return _guard(refresh)


PAGES = {
    "home": build_home,
    "dpi": build_dpi,
    "keys": build_keys,
    "perf": build_perf,
    "rgb": build_rgb,
    "macro": build_macro,
    "profile": build_profile,
    "auto": build_auto,
}
