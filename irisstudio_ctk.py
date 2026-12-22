"""IRIS Studio v2 — customtkinter, palet Lapis 2 (Arah B).

Status migrasi (jalan 2: cangkang dulu, lalu halaman):

    cangkang    sidebar, host halaman, bilah draf, footer      SELESAI
    halaman     Ringkasan, DPI, Tombol, Performa, Lampu, Macro,
                Profil, Auto-switch                            SELESAI (rupa + draf)
    jalur tulis `apply_draft()` — urutan & 3 pengaman disalin dari v1.5   SELESAI
    koneksi     tombol di sidebar (tidak otomatis) — baca + tulis
    satu inst.  named mutex, sama seperti v1.5                        SELESAI
    tray        ikon + menu, klik X menyembunyikan                     SELESAI
    pengawas    auto-switch: thread pemantau jendela aktif + penulisan        SELESAI
                profil ke mouse (kecuali: lihat README §Batasan)

v1.5 memakai named mutex yang SAMA (`Local\\IrisStudioSingleInstance`), jadi v2
dan v1.5 tidak bisa terbuka bersamaan. Itu memang yang diinginkan — dua penulis
ke satu handle HID membuat setelan saling menimpa.

Jalankan:
    pyw irisstudio_ctk.py            data contoh (tidak menyentuh perangkat)
    pyw irisstudio_ctk.py --device   sambungkan baca-saja saat dibuka
"""
from __future__ import annotations

import os
import json
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox

import customtkinter as ctk

import autoswitch as aw
import ctk_pages
import ctk_widgets as W
import draft as dr
import history as hist
import iris_hid as ih
import irislog
import macro as mc
import macrolib as mlib
import palette_ctk as P
import preset as ps
import single
import tray
from macrotester import run_steps_locally

APP = "IRIS Studio"
VER = "2.0"
STAGE = "v2"

PAGES = [
    ("home", "Ringkasan"),
    ("dpi", "DPI"),
    ("keys", "Tombol"),
    ("perf", "Performa"),
    ("rgb", "Lampu"),
    ("macro", "Macro"),
    ("profile", "Profil"),
    ("auto", "Auto-switch"),
]

# Lebar kolom tabel aturan auto-switch ada di ctk_widgets.RULE_COL_W supaya
# kepala tabel dan baris aturan tidak pernah berbeda angka.

# Data contoh: disalin dari bacaan perangkat sungguhan (baterai 94%, firmware
# 1.0.13, profil onboard #1). Dipakai supaya rupa halaman bisa dinilai tanpa
# membuka handle HID — jadi v1.5 boleh jalan bersamaan.
DEMO_INFO = {"battery": 94, "charging": False, "wireless": True,
             "fw_mouse": "1.0.13", "fw_dongle": "1.0.13", "profile": 0,
             "cid": 2, "mid": 1}


def demo_draft() -> dr.Draft:
    return dr.Draft(
        dpi=[ih.DpiSlot(v, c) for v, c in
             ((400, (240, 192, 0)), (1000, (229, 83, 75)), (1600, (63, 185, 80)),
              (3200, (78, 168, 255)), (6400, (57, 197, 207)), (6400, (57, 197, 207)))],
        max_dpi=5, cur_dpi=2,
        config={"rate_wireless": 1, "rate_usb": 1, "lod": 1, "debounce": 8,
                "sleep": 10, "motion_sync": 1, "linear_correction": 0,
                "power_saving": 0},
        buttons=[[1, 1, 0], [1, 4, 0], [1, 2, 0], [6, 1, 250], [5, 0, 0], [6, 2, 251]],
        rgb=(3, 128, 3),
    )


_UI_Q: "queue.Queue" = queue.Queue()


def bg_call(fn, on_done=None, on_err=None):
    """Pekerjaan perangkat di thread lain, hasilnya diantrikan ke thread UI.

    Memanggil `widget.after()` dari worker thread adalah crash Tkinter yang
    paling sering terjadi di aplikasi jenis ini — jadi antreannya di sini.
    """
    def run():
        try:
            res = fn()
        except Exception as exc:  # noqa: BLE001
            _UI_Q.put((on_err, exc))
            return
        if on_done:
            _UI_Q.put((on_done, res))

    threading.Thread(target=run, daemon=True).start()


# =========================================================================== shell
class Shell(ctk.CTk):
    def __init__(self, device: bool = False):
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=P.BG)
        self.title(f"{APP} v{VER} — NearLink")
        self.geometry("1000x680")
        self.minsize(920, 620)
        try:
            import make_icon
            self.ico_path = make_icon.ensure_icon(aw.app_dir())
            if self.ico_path:
                self.iconbitmap(self.ico_path)
        except Exception:  # noqa: BLE001
            self.ico_path = ""

        irislog.setup()
        irislog.log(f"mulai {APP} v{VER} (customtkinter)")

        self.mouse: ih.IrisV2 | None = None
        self._info = dict(DEMO_INFO)
        # Niat tersambung: beda dengan "sedang tersambung". Tick memakai ini
        # supaya putus yang DISENGAJA tidak disambung ulang otomatis, sementara
        # putus karena kabel lepas tetap dicoba lagi.
        self._want_connected = False
        self._tick_id = None
        self._tick_fail = 0
        self.watcher: aw.Watcher | None = None
        self.fg_now: aw.Foreground = aw.Foreground()
        self._closing = False
        self._busy = False
        self._painting = False
        self._hidden = False
        self.tray: tray.TrayIcon | None = None
        self.tray_err = ""
        self._wrapped: list[tuple] = []
        self._refreshers: dict[str, callable] = {}
        self._page = "home"
        self.pages: dict[str, ctk.CTkFrame] = {}
        self.nav: dict[str, ctk.CTkButton] = {}
        self.preset_key = ""
        self.dpi_rows: list = []
        self.mc: dict = {}
        self.pf: dict = {}
        self.auto: dict = {}
        self.rule_rows: list[tuple] = []
        self.switches: dict = {}
        self.prev_canvas = None
        self.macro_sel = ""
        self.library = mlib.Library.load()
        self.ruleset = aw.RuleSet.load()

        self.base = demo_draft()
        self.session = self.base.copy()
        self.draft = self.base.copy()
        self.history = hist.History()
        self.history.rebase(self.draft)
        best = ps.detect(self.draft)
        self.preset_key = best.key if best else ""

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main()
        for key, _label in PAGES:
            self._build_page(key)
        self.show("home")
        # IRIS_START_PAGE membuka halaman tertentu saat launch — dipakai skrip
        # capture exe; tanpa ini, foto per halaman butuh klik koordinat, dan
        # klik koordinat pernah memotret halaman yang salah.
        start_page = os.environ.get("IRIS_START_PAGE")
        if start_page in self.pages:
            self.show(start_page)
        self.paint()
        self._drain_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        # Pintasan papan ketik: hanya menyentuh DRAF, tidak pernah mouse.
        # v1.5 memasang ini (`irisstudio.py:330-333`); sesi migrasi melewatkannya,
        # jadi tombol ↶/↷ bisa diklik tapi Ctrl+Z/Ctrl+Y tidak bereaksi.
        # bind_all dipakai supaya pintasan tetap jalan saat fokus ada di kotak
        # isian — kalau di-bind ke jendela saja, CTkEntry menelannya.
        self.bind_all("<Control-z>", lambda e: self.undo())
        self.bind_all("<Control-Z>", lambda e: self.undo())
        self.bind_all("<Control-y>", lambda e: self.redo())
        self.bind_all("<Control-Shift-Z>", lambda e: self.redo())
        # Tray di thread sendiri; jangan sentuh Tk dari sana. Callback-nya
        # masuk lewat _UI_Q, sama seperti notifikasi HID.
        self.after(900, self.start_tray)
        # Pengawas auto-switch dinyalakan HANYA kalau aturannya memang diaktifkan
        # — thread yang memanggil Win32 tiap detik tanpa dipakai itu pemborosan,
        # dan tiap tick mengantre ke UI.
        if self.ruleset.enabled:
            self.after(1200, self.start_watcher)
        if device:
            self.after(300, self.connect)

    # --------------------------------------------------------------- sidebar
    def _build_sidebar(self):
        side = ctk.CTkFrame(self, fg_color=P.PANEL, corner_radius=0, width=214)
        side.grid(row=0, column=0, sticky="nsw")
        side.grid_propagate(False)

        head = ctk.CTkFrame(side, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(20, 16))
        ctk.CTkLabel(head, text="IRIS", text_color=P.TXT,
                     font=(P.FONT, 20, "bold"), anchor="w").pack(fill="x")
        ctk.CTkLabel(head, text=f"STUDIO  v{VER}", text_color=P.ACC,
                     font=(P.FONT, 10, "bold"), anchor="w").pack(fill="x")

        nav_host = ctk.CTkFrame(side, fg_color="transparent")
        nav_host.pack(fill="x")
        for key, label in PAGES:
            b = ctk.CTkButton(
                nav_host, text="  " + label, anchor="w", height=38,
                corner_radius=P.RB, font=(P.FONT, 13),
                fg_color="transparent", text_color=P.DIM,
                hover_color=P.PANEL2, border_width=0,
                command=lambda k=key: self.show(k),
            )
            b.pack(fill="x", padx=10, pady=2)
            self.nav[key] = b

        # Footer harus di-pack SEBELUM pengisi yang expand. Kalau pengisi
        # (expand=True) di-pack lebih dulu, ia menelan seluruh sisa tinggi dan
        # footer — termasuk tombol Sambungkan — mendapat 0 px dan tidak pernah
        # terlihat.
        foot = ctk.CTkFrame(side, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=18, pady=(0, 16))

        row = ctk.CTkFrame(foot, fg_color="transparent")
        row.pack(fill="x")
        self.dot = ctk.CTkFrame(row, width=10, height=10, corner_radius=5,
                                fg_color=P.WARN)
        self.dot.pack(side="left", pady=2)
        self.conn_lbl = ctk.CTkLabel(row, text="Data contoh", text_color=P.DIM,
                                     font=(P.FONT, 12), anchor="w")
        self.conn_lbl.pack(side="left", padx=(8, 0))

        self.conn_btn = W.mk_btn(foot, "Sambungkan", self.connect,
                                 "quiet", height=28, size=11)
        self.conn_btn.pack(fill="x", pady=(8, 0))

        self.auto_lbl = ctk.CTkLabel(foot, text="", text_color=P.DISABLED_FG,
                                     font=(P.FONT, 11), anchor="w",
                                     justify="left", wraplength=170)
        self.auto_lbl.pack(fill="x", pady=(8, 0))
        self.tray_lbl = ctk.CTkLabel(foot, text="Satu instance dijaga · tray menyusul",
                                     text_color=P.DISABLED_FG, font=(P.FONT, 11),
                                     anchor="w", justify="left", wraplength=170)
        self.tray_lbl.pack(fill="x", pady=(4, 0))
        self._paint_auto_label()

        ctk.CTkFrame(side, fg_color="transparent").pack(side="top", fill="both",
                                                       expand=True)

    # ------------------------------------------------------------------ main
    def _build_main(self):
        main = ctk.CTkFrame(self, fg_color=P.BG, corner_radius=0)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(0, weight=1)

        self.host = ctk.CTkScrollableFrame(
            main, fg_color=P.BG, corner_radius=0,
            scrollbar_button_color=P.LINE, scrollbar_button_hover_color=P.ACC,
            scrollbar_fg_color=P.BG,
        )
        self.host.grid(row=0, column=0, sticky="nsew", padx=(24, 8), pady=(20, 4))
        # add="+": CTkScrollableFrame memasang <Configure> miliknya sendiri untuk
        # mengisi `scrollregion`. bind tanpa "+" MENGGANTIKANNYA, dan akibatnya
        # scrollregion tetap kosong: halaman setinggi 1084 px di host 485 px
        # tidak bisa digulir dan isinya terpotong tanpa scrollbar.
        self.host.bind("<Configure>", self._reflow, add="+")
        self._autohide_scrollbar()

        self._build_draft_bar(main)
        self._build_footer(main)

    def _autohide_scrollbar(self):
        """Sembunyikan scrollbar host kalau isi halaman muat.

        CTkScrollableFrame selalu menampilkan scrollbarnya; di halaman pendek
        garis abu permanen di kanan terbaca "masih ada isi di bawah".
        """
        canvas = self.host._parent_canvas
        sbar = self.host._scrollbar
        orig = canvas.cget("yscrollcommand")

        def on_scroll(first, last):
            if orig:
                self.tk.call(orig, first, last)
            fits = float(first) <= 0.0 and float(last) >= 1.0
            try:
                if fits and sbar.winfo_ismapped():
                    sbar.grid_remove()
                elif not fits and not sbar.winfo_ismapped():
                    sbar.grid()
            except Exception:  # noqa: BLE001
                pass

        canvas.configure(yscrollcommand=on_scroll)

    def _build_draft_bar(self, main):
        bar = ctk.CTkFrame(main, fg_color=P.PANEL, corner_radius=P.R,
                           border_width=1, border_color=P.LINE)
        bar.grid(row=1, column=0, sticky="ew", padx=18, pady=(6, 0))
        self.draft_bar = bar
        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=(8, 7))

        row1 = ctk.CTkFrame(inner, fg_color="transparent")
        row1.pack(fill="x")

        self.btn_undo = W.mk_btn(row1, "↶ Urungkan", self.undo, "quiet")
        self.btn_redo = W.mk_btn(row1, "↷ Ulangi", self.redo, "quiet")
        self.btn_undo.pack(side="left")
        self.btn_redo.pack(side="left", padx=(6, 0))
        self.lbl_hist = ctk.CTkLabel(row1, text="", text_color=P.DIM,
                                     font=(P.FONT, 11), anchor="w")
        self.lbl_hist.pack(side="left", padx=(10, 6))

        # Kanan→kiri: Terapkan paling kanan (paling terlihat), lalu Batal.
        # "Kembalikan ke saat dibuka" pindah ke baris 3 sebagai tautan: lima
        # tombol dalam satu baris tidak muat dan tombol terpanjang terpotong.
        self.btn_apply = W.mk_btn(row1, "Terapkan ke mouse", self.apply_draft,
                                  "primary", width=170, height=34)
        self.btn_apply.pack(side="right")
        self.btn_revert = W.mk_btn(row1, "Batal", self.discard_draft, "ghost", width=80)
        self.btn_revert.pack(side="right", padx=8)

        self.dirty_title = ctk.CTkLabel(inner, text="", text_color=P.DIM,
                                        font=(P.FONT, 12, "bold"), anchor="w",
                                        justify="left", wraplength=820)
        self.dirty_title.pack(fill="x", pady=(7, 0))
        self.dirty_list = ctk.CTkLabel(inner, text="", text_color=P.DIM,
                                       font=(P.FONT, 11), anchor="w",
                                       justify="left", wraplength=820)
        self.dirty_list.pack(fill="x", pady=(3, 0))

        row3 = ctk.CTkFrame(inner, fg_color="transparent")
        row3.pack(fill="x", pady=(5, 0))
        self.btn_session = W.mk_btn(row3, "Kembalikan ke saat dibuka",
                                    self.revert_to_session, "quiet")
        self.btn_session.configure(font=(P.FONT, 11, "underline"), anchor="w")
        self.btn_session.pack(side="left")

        inner.bind("<Configure>",
                   lambda e: self._set_wrap(max(240, inner.winfo_width() - 4)))

    def _build_footer(self, main):
        foot = ctk.CTkFrame(main, fg_color="transparent")
        foot.grid(row=2, column=0, sticky="ew", padx=24, pady=(6, 10))
        foot.grid_columnconfigure(0, weight=1)
        self.status = ctk.CTkLabel(foot, text="", text_color=P.DIM,
                                   font=(P.FONT, 11), anchor="w", justify="left")
        self.status.grid(row=0, column=0, sticky="w")
        self.stage_lbl = ctk.CTkLabel(
            foot, text=f"v{VER} · data contoh · belum tersambung",
            text_color=P.DISABLED_FG, font=(P.FONT, 11), anchor="e")
        self.stage_lbl.grid(row=0, column=1, sticky="e")
        foot.bind("<Configure>",
                  lambda e: self.status.configure(wraplength=max(200, e.width - 360)))

    # --------------------------------------------------------------- halaman
    def _build_page(self, key: str):
        page = ctk.CTkFrame(self.host, fg_color="transparent")
        build = ctk_pages.PAGES.get(key)
        if build:
            refresh = build(self, page)
            if refresh:
                self._refreshers[key] = refresh
        self.pages[key] = page

    def show(self, key: str):
        if key not in self.pages:
            return
        self._page = key
        for k, page in self.pages.items():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        try:
            self.host._parent_canvas.yview_moveto(0.0)
        except Exception:  # noqa: BLE001
            pass
        self._restyle_nav()
        self._paint_page(key)
        self._reflow()

    def _restyle_nav(self):
        for key, b in self.nav.items():
            on = key == self._page
            b.configure(fg_color=P.PANEL2 if on else "transparent",
                        text_color=P.TXT if on else P.DIM,
                        hover_color=P.PANEL2)

    def _paint_page(self, key: str):
        fn = self._refreshers.get(key)
        if fn:
            self._painting = True
            try:
                fn()
            except Exception as exc:  # noqa: BLE001
                print(f"[paint {key}] {exc}")
            finally:
                self._painting = False

    # ------------------------------------------------------ pembungkus teks
    def wrap(self, label, pad: int = 72, minimum: int = 240):
        """Bungkus label mengikuti lebar host, bukan angka mati.

        `wraplength` yang dipatok ikut menaikkan lebar MINIMUM halaman, dan
        halaman yang lebih lebar dari jendela terpotong tanpa error.
        """
        self._wrapped.append((label, pad, minimum))
        self._apply_wrap(label, pad, minimum)
        return label

    def _apply_wrap(self, label, pad, minimum):
        try:
            w = self.host.winfo_width()
            label.configure(wraplength=max(minimum, int(w) - pad))
        except Exception:  # noqa: BLE001
            pass

    def _reflow(self, _ev=None):
        for item in list(self._wrapped):
            self._apply_wrap(*item)
        try:
            inner = self.dirty_title.master
            self._set_wrap(max(240, inner.winfo_width() - 4))
        except Exception:  # noqa: BLE001
            pass

    def _set_wrap(self, width: int):
        self.dirty_title.configure(wraplength=width)
        self.dirty_list.configure(wraplength=width)

    def say(self, msg: str, color: str = P.DIM):
        self.status.configure(text=msg, text_color=color)

    # ================================ draf ================================
    def _set_base(self, base: dr.Draft, as_session: bool = False):
        self.base = base.copy()
        if as_session:
            self.session = base.copy()
        self.draft = self.base.copy()
        self.history.rebase(self.draft)
        best = ps.detect(self.draft)
        self.preset_key = best.key if best else ""
        self.paint()

    def _mark_dirty(self):
        if self._painting:
            return
        self.history.record(self.draft)
        self.paint()

    def paint(self):
        """Gambar ulang semua halaman dari DRAF (bukan dari perangkat)."""
        self._painting = True
        try:
            for key in self.pages:
                fn = self._refreshers.get(key)
                if fn:
                    try:
                        fn()
                    except Exception as exc:  # noqa: BLE001
                        print(f"[paint {key}] {exc}")
        finally:
            self._painting = False
        self.refresh_dirty()

    def refresh_dirty(self):
        h = self.history
        W.set_btn_enabled(self.btn_undo, h.can_undo(), "quiet")
        W.set_btn_enabled(self.btn_redo, h.can_redo(), "quiet")
        bits = []
        if h.can_undo():
            bits.append(f"akan dibatalkan: {h.undo_label()}")
        if h.can_redo():
            bits.append(f"bisa diulang: {h.redo_label()}")
        self.lbl_hist.configure(text="  ·  ".join(bits))

        secs = self.draft.sections(self.base)
        if not secs:
            self.dirty_title.configure(
                text="Belum ada perubahan. Ubah sesuatu dulu, lalu tombol "
                     "Terapkan ke mouse menyala.", text_color=P.DIM)
            self.dirty_list.configure(text="")
            self.dirty_list.pack_forget()
            for b, kind in ((self.btn_apply, "primary"),
                            (self.btn_revert, "ghost"),
                            (self.btn_session, "quiet")):
                W.set_btn_enabled(b, False, kind)
            return

        lines = self.draft.lines(self.base)
        names = " · ".join(dr.SECTION_LABEL.get(s, s) for s in secs)
        self.dirty_title.configure(
            text=f"{len(lines)} perubahan belum disimpan: {names}",
            text_color=P.WARN)
        shown = lines[:4]
        text = "\n".join("• " + (x if len(x) <= 96 else x[:95] + "…") for x in shown)
        if len(lines) > len(shown):
            text += f"\n• … dan {len(lines) - len(shown)} perubahan lain"
        self.dirty_list.configure(text=text)
        if not self.dirty_list.winfo_manager():
            self.dirty_list.pack(fill="x", pady=(3, 0), after=self.dirty_title)
        W.set_btn_enabled(self.btn_apply, True, "primary")
        W.set_btn_enabled(self.btn_revert, True, "ghost")
        W.set_btn_enabled(self.btn_session,
                          self.session.is_dirty(self.base) or self.draft.is_dirty(self.base),
                          "quiet")

    def discard_draft(self):
        if not self.draft.is_dirty(self.base):
            return
        self.draft = self.base.copy()
        self.history.rebase(self.draft)
        self.paint()
        self.say("Perubahan dibatalkan — layar kembali sama dengan isi mouse.")

    def undo(self):
        ok, label = self.history.undo(self.draft)
        if not ok:
            self.say("Tidak ada yang bisa diurungkan.")
            return
        self.paint()
        self.say(f"Diurungkan: {label}. Mouse belum berubah.")

    def redo(self):
        ok, label = self.history.redo(self.draft)
        if not ok:
            self.say("Tidak ada yang bisa diulang.")
            return
        self.paint()
        self.say(f"Diulang: {label}. Mouse belum berubah.")

    def revert_to_session(self):
        if not self.session.is_dirty(self.base) and not self.draft.is_dirty(self.base):
            return
        self.draft = self.session.copy()
        self.history.rebase(self.draft)
        self.paint()
        self.say("Draf kembali ke keadaan saat dibuka. Mouse belum diubah.")

    def require(self) -> bool:
        if not self.mouse or not getattr(self.mouse, "connected", False):
            self.say("Mouse belum terhubung — tekan “Sambungkan” dulu. "
                     "Tidak ada yang dikirim.", P.WARN)
            return False
        return True

    def _set_base_from_mouse(self, as_session: bool = False):
        """Ambil keadaan mouse sebagai acuan baru, lalu gambar ulang."""
        if not self.mouse:
            return
        self._set_base(dr.Draft.from_device(self.mouse), as_session=as_session)

    def apply_draft(self):
        """Satu-satunya jalur tulis dari UI. Urutan dan pengamannya sama
        persis dengan v1.5 — lihat catatan di tiap langkah."""
        if not self.require():
            return
        if self._busy:
            self.say("Masih memproses perintah sebelumnya…", P.WARN)
            return
        need = self.draft.sections(self.base)
        if not need:
            self.say("Tidak ada perubahan untuk diterapkan.")
            return

        lines = self.draft.lines(self.base)
        if not messagebox.askyesno(
                APP,
                "Terapkan perubahan ini ke mouse?\n\n"
                + "\n".join("• " + x for x in lines[:10])
                + (f"\n• … dan {len(lines) - 10} lagi" if len(lines) > 10 else "")
                + "\n\nSedang di tengah permainan? Setelan baru langsung berlaku."):
            return

        snap = self.draft.copy()
        changes = snap.config_changes(self.base)

        # Validasi SEMUA mapping tombol sebelum satu byte pun ditulis. Urutan
        # tulis menaruh macro di depan; mapping rusak akan membuat isi slot
        # terlanjur ditulis lalu proses gagal di tengah.
        bad = []
        for i, b in enumerate(snap.buttons):
            try:
                [int(b[0]), int(b[1]), int(b[2])]
            except (TypeError, ValueError, IndexError):
                bad.append(f"{i + 1}. {list(b)!r}")
        if bad:
            messagebox.showerror(
                APP,
                "Dibatalkan: mapping tombol tidak valid, jadi tidak ada yang "
                "dikirim ke mouse.\n\n" + "\n".join(bad)
                + "\n\nBuka halaman Tombol dan pilih ulang fungsinya.")
            self.say("Dibatalkan: ada mapping tombol yang tidak valid.", P.BAD)
            return

        # Pengaman terakhir: jalur tulis tidak boleh mengirim mapping tanpa klik
        # kiri sama sekali. Tanpa ini mouse tidak bisa diklik dan tidak bisa
        # dipakai untuk memperbaikinya. Kiri sendiri boleh dipindah (mis. klik
        # kiri dipasang di Maju lalu Kiri dipakai untuk macro), asal masih ada
        # tombol yang berfungsi sebagai klik kiri.
        if snap.buttons_changed(self.base):
            if not any(b[0] == 1 and b[1] & 1 for b in snap.buttons):
                messagebox.showerror(
                    APP,
                    "Dibatalkan: tidak ada satu tombol pun yang berfungsi sebagai "
                    "klik kiri.\n\n"
                    "Kalau mapping itu dikirim, mouse tidak punya tombol klik dan "
                    "tidak bisa dipakai untuk memperbaikinya.\n\n"
                    "Pasang dulu “Kiri — klik kiri” di salah satu tombol (mis. Maju), "
                    "baru tombol Kiri boleh dipakai untuk macro.")
                self.say("Dibatalkan: harus ada minimal satu tombol klik kiri.", P.BAD)
                return

        def work():
            wrote = []
            # 0) Baca ulang keadaan yang bisa berubah DI LUAR aplikasi. Tombol
            #    DPI di badan mouse memindahkan tingkat aktif tanpa selalu
            #    melapor (firmware 1.0.13 hanya rutin melaporkan baterai), dan
            #    base yang basi akan menulis balik tingkat lama — pointer
            #    kembali ke DPI sebelumnya tanpa disentuh.
            user_moved_cur = snap.cur_dpi != self.base.cur_dpi
            try:
                fresh = self.mouse.read_config()
            except Exception as exc:  # noqa: BLE001
                irislog.log(f"baca ulang sebelum terapkan gagal: {exc}")
                fresh = None
            if fresh is not None:
                if fresh.max_dpi != self.base.max_dpi:
                    irislog.log(f"max_dpi di mouse {fresh.max_dpi} != base "
                                f"{self.base.max_dpi}; base disesuaikan")
                    self.base.max_dpi = fresh.max_dpi
                if fresh.cur_dpi != self.base.cur_dpi:
                    irislog.log(f"cur_dpi di mouse {fresh.cur_dpi} != base "
                                f"{self.base.cur_dpi}; memakai nilai mouse")
                    self.base.cur_dpi = fresh.cur_dpi
            # Tanpa perubahan dari pengguna, cur_dpi TIDAK pernah ditulis.
            if user_moved_cur:
                changes["cur_dpi"] = snap.cur_dpi
            else:
                changes.pop("cur_dpi", None)

            # 1) isi macro dulu: mapping tombol menunjuk slot, jadi slot harus
            #    sudah berisi sebelum tombolnya dipetakan.
            for slot, m in sorted(snap.pending_macros.items()):
                mc.write_macro(self.mouse, m)
                wrote.append(f"macro slot {slot}")
            # 2) jumlah tingkat DPI ikut konfigurasi, jadi set sebelum DPI
            if snap.max_dpi != self.base.max_dpi:
                changes["max_dpi"] = snap.max_dpi
            # 3) cur_dpi sudah diputuskan di langkah 0 — sengaja tidak dihitung
            #    ulang, karena base sudah disegarkan dari mouse.
            if changes:
                self.mouse.write_config(**changes)
                wrote.append("konfigurasi")
            if snap.dpi_changed(self.base):
                self.mouse.write_dpi(snap.dpi[:snap.max_dpi])
                wrote.append("DPI")
            if snap.buttons_changed(self.base):
                self.mouse.write_buttons(snap.buttons)
                wrote.append("tombol")
            if snap.rgb != self.base.rgb and snap.rgb:
                self.mouse.write_rgb(*snap.rgb)
                wrote.append("lampu")
            return wrote

        def done(wrote):
            self._busy = False
            irislog.log("terapkan: " + (", ".join(wrote) or "tidak ada")
                        + f" ({len(lines)} perubahan)")
            self._set_base_from_mouse()
            self.say("Diterapkan ke mouse: " + (", ".join(wrote) or "tidak ada"), P.OK)

        def err(exc):
            self._busy = False
            irislog.log(f"terapkan GAGAL: {exc}")
            self.say(f"Gagal menerapkan: {exc}", P.BAD)
            # Sebagian mungkin sudah masuk. `base` yang lama TIDAK cukup:
            # draf harus mencerminkan isi mouse yang sebenarnya, dan satu-
            # satunya cara tahu itu membaca ulang dari perangkat.
            # as_session=False: "Kembalikan ke saat dibuka" jangan ikut pindah
            # gara-gara Terapkan yang gagal.
            self._pull_from_device(as_session=False, quiet=True)

        self._busy = True
        self.say("Menerapkan ke mouse…")
        bg_call(work, done, err)

    def reload_draft(self, silent: bool = False):
        self.draft = self.base.copy()
        self.history.rebase(self.draft)
        self.paint()
        if not silent:
            self.say("Draf dimuat ulang dari keadaan terakhir yang dibaca.")

    def info(self) -> dict:
        return self._info

    # ========================= halaman: Ringkasan =========================
    def home_pick_level(self, value: str):
        try:
            idx = int(str(value).split(".")[0]) - 1
        except ValueError:
            return
        if 0 <= idx < len(self.draft.dpi):
            self.draft.cur_dpi = idx
            self._mark_dirty()
            self.say(f"Tingkat DPI aktif (draf) → {idx + 1}. Mouse belum berubah.")

    def home_pick_rate(self, value: str):
        code = dr.RATE_VALUE.get(value)
        if code:
            self.draft.config["rate_wireless"] = code
            self._mark_dirty()

    def home_pick_lod(self, value: str):
        try:
            self.draft.config["lod"] = int(str(value).split()[0])
        except ValueError:
            return
        self._mark_dirty()

    def home_pick_effect(self, value: str):
        state = list(self.draft.rgb or (1, 128, 3))
        state[0] = 0 if value == "Mati" else ih.RGB_EFFECTS_INV.get(value, 1)
        self.draft.rgb = tuple(state)
        self._mark_dirty()

    def apply_preset(self, key: str):
        """Isi draf dari preset. Tidak menyentuh mouse, tidak menyentuh tombol."""
        pre = ps.BY_KEY.get(key)
        if not pre:
            return
        ps.apply_to_draft(self.draft, pre)
        self.preset_key = key
        self._mark_dirty()
        self.say(f"Preset {pre.name} masuk draf (tombol tidak diubah). "
                 f"Tekan Terapkan untuk mengirim.", P.WARN)

    # ============================ halaman: DPI ============================
    def on_dpi_count(self, value: str):
        try:
            n = int(value)
        except (TypeError, ValueError):
            return
        self.draft.max_dpi = max(1, min(6, n))
        if self.draft.cur_dpi >= self.draft.max_dpi:
            self.draft.cur_dpi = self.draft.max_dpi - 1
        self._mark_dirty()

    def pick_color(self, idx: int):
        if idx >= self.draft.max_dpi:
            self.say(f"Tingkat {idx + 1} tidak aktif (jumlah tingkat: "
                     f"{self.draft.max_dpi}).", P.WARN)
            return
        cur = "#%02x%02x%02x" % tuple(self.draft.dpi[idx].rgb) \
            if idx < len(self.draft.dpi) else "#ffffff"
        _rgb, hexv = colorchooser.askcolor(color=cur, title=f"Warna tingkat {idx + 1}")
        if not hexv:
            return
        if idx < len(self.draft.dpi):
            hx = hexv.lstrip("#")
            self.draft.dpi[idx].rgb = tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))
        self._mark_dirty()

    def on_dpi(self, idx: int, value):
        if self._painting or idx >= len(self.draft.dpi):
            return
        v = int(round(float(value) / ih.DPI_STEP) * ih.DPI_STEP)
        v = max(ih.DPI_MIN, min(ih.DPI_MAX, v))
        self.draft.dpi[idx].dpi = v
        if idx < len(self.dpi_rows):
            ent = self.dpi_rows[idx][1]
            ent.delete(0, "end")
            ent.insert(0, str(v))
        self._mark_dirty()

    def on_dpi_entry(self, idx: int):
        if idx >= len(self.dpi_rows) or idx >= len(self.draft.dpi):
            return
        ent = self.dpi_rows[idx][1]
        try:
            v = int(float(ent.get()))
        except Exception:  # noqa: BLE001
            ent.delete(0, "end")
            ent.insert(0, str(self.draft.dpi[idx].dpi))
            return
        v = max(ih.DPI_MIN, min(ih.DPI_MAX, int(round(v / ih.DPI_STEP)) * ih.DPI_STEP))
        self.draft.dpi[idx].dpi = v
        ent.delete(0, "end")
        ent.insert(0, str(v))
        self._mark_dirty()

    # =========================== halaman: Tombol ===========================
    def on_key_pick(self, idx: int, label: str):
        if self._painting:
            return
        if label.startswith("Macro"):
            self.say("Macro dipasang dari halaman Macro (pilih macro, lalu Pasang "
                     "ke tombol). Halaman ini tidak menulis mapping macro sendiri.")
            self._paint_page("keys")
            return
        if idx >= len(self.draft.buttons):
            return
        if label == "(tanpa perubahan)":
            self.draft.buttons[idx] = list(self.base.buttons[idx])
        elif label == "Nonaktif":
            self.draft.buttons[idx] = [0, 0, 0]
        else:
            code = ih.MOUSE_FN_CODE.get(label)
            if code is None:
                self.say(f"Pilihan “{label}” tidak dikenali — tidak ada yang diubah.",
                         P.WARN)
                self._paint_page("keys")
                return
            self.draft.buttons[idx] = [1, code, 0]
        self._mark_dirty()

    def restore_default_buttons(self):
        if not messagebox.askyesno(
                APP,
                "Kembalikan semua tombol ke fungsi standar di draf?\n\n"
                "1. Kiri = klik kiri\n2. Tengah = klik tengah\n3. Kanan = klik kanan\n"
                "4. Mundur = Back\n5. Maju = Forward\n6. Tombol DPI = ganti DPI\n\n"
                "Macro yang menempel di tombol akan dilepas. Perubahan baru benar-benar "
                "masuk ke mouse setelah kamu menekan Terapkan ke mouse.",
                icon="warning"):
            return
        self.draft.buttons = [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [1, 16, 0],
                              [2, 1, 0]]
        self.draft.pending_macros.clear()
        self._mark_dirty()
        self.say("Tombol dikembalikan ke standar di draf — tekan Terapkan ke mouse.",
                 P.WARN)

    # ========================== halaman: Performa ==========================
    def set_perf(self, key: str, value):
        if self._painting or value is None:
            return
        self.draft.config[key] = int(value)
        self._mark_dirty()

    def set_perf_switch(self, key: str):
        sw = self.switches.get(key)
        if sw is None or self._painting:
            return
        self.draft.config[key] = 1 if sw.get() else 0
        self._mark_dirty()

    # =========================== halaman: Lampu ===========================
    def set_rgb(self, slot: int, value: str):
        if self._painting:
            return
        state = list(self.draft.rgb or (1, 128, 3))
        if slot == 0:
            state[0] = 0 if value == "Mati" else ih.RGB_EFFECTS_INV.get(value, 1)
        elif slot == 1:
            state[1] = ih.RGB_BRIGHT.get(value, 128)
        else:
            state[2] = ih.RGB_SPEEDS.get(value, 3)
        self.draft.rgb = tuple(state)
        self._mark_dirty()

    def draw_preview(self):
        """Pratinjau memakai draf, jadi terlihat sebelum dikirim ke mouse."""
        c = self.prev_canvas
        if c is None:
            return
        try:
            c.delete("all")
            w = c.winfo_width() or 620
        except tk.TclError:
            return
        d = self.draft
        n = max(1, len(d.dpi))
        state = d.rgb
        eff = state[0] if state else 1
        slot = min(120, max(56, (w - 20) / n))
        x0 = (w - slot * n) / 2
        for i, s in enumerate(d.dpi):
            x = x0 + i * slot
            active = i == d.cur_dpi and i < d.max_dpi
            hx = "#222833" if eff == 0 else "#%02x%02x%02x" % tuple(s.rgb)
            dim = i >= d.max_dpi
            c.create_oval(x + 8, 18, x + slot - 16, 18 + slot - 40,
                          fill=hx, outline=P.ACC if active else P.LINE,
                          width=2 if active else 1)
            c.create_text(x + slot / 2, 18 + slot - 30, text=str(s.dpi),
                          fill=P.TXT if active else P.DIM,
                          font=(P.FONT, 9, "bold" if active else "normal"))
            if active:
                c.create_text(x + slot / 2, 18 + slot - 14, text="AKTIF",
                              fill=P.ACC, font=(P.FONT, 7, "bold"))
            elif dim:
                c.create_text(x + slot / 2, 18 + slot - 14, text="tidak aktif",
                              fill=P.DIM, font=(P.FONT, 7))

    # =========================== halaman: Macro ===========================
    def _mc(self, key):
        return self.mc.get(key)

    def current_macro(self) -> mc.Macro | None:
        return self.library.by_name(self.macro_sel) if self.macro_sel else None

    def refresh_macro_list(self):
        host = self._mc("list_host")
        if host is None or self._painting and self._paginating():
            return
        for ch in host.winfo_children():
            ch.destroy()
        if not self.library.macros:
            W.small(host, "Belum ada macro. Tekan + Baru untuk membuat yang pertama.",
                    11).pack(fill="x", pady=6)
        for m in self.library.macros:
            on = m.name == self.macro_sel
            f = ctk.CTkFrame(host, fg_color=P.PANEL2 if on else P.PANEL,
                             corner_radius=8, border_width=1,
                             border_color=P.ACC if on else P.LINE)
            f.pack(fill="x", pady=3)
            inner = ctk.CTkFrame(f, fg_color="transparent")
            inner.pack(fill="x", padx=10, pady=8)
            ctk.CTkLabel(inner, text=f"slot {m.slot}", text_color=P.DIM,
                         font=(P.FONT, 10, "bold"), anchor="w").pack(fill="x")
            ctk.CTkLabel(inner, text=m.name, text_color=P.TXT,
                         font=(P.FONT, 13, "bold"), anchor="w").pack(fill="x")
            ctk.CTkLabel(inner, text=f"{len(m.actions)} langkah · {m.loop_text()}",
                         text_color=P.DIM, font=(P.FONT, 10), anchor="w").pack(fill="x")
            for wdg in (f, inner, *inner.winfo_children()):
                wdg.bind("<Button-1>", lambda e, n=m.name: self.select_macro(n))
                try:
                    wdg.configure(cursor="hand2")
                except Exception:  # noqa: BLE001
                    pass

    def _paginating(self):
        return False

    def select_macro(self, name: str):
        self.macro_sel = name
        self.refresh_macro_list()
        self.load_macro_form()

    def load_macro_form(self):
        m = self.current_macro()
        if m is None:
            self.clear_macro_form()
            return
        name = self._mc("name")
        name.delete(0, "end")
        name.insert(0, m.name)
        self._mc("slot").set(str(m.slot))
        self._mc("loop").set(mc.loop_label(m.loop))
        self.render_steps()
        self.update_macro_loop_hint()

    def clear_macro_form(self):
        if self._mc("name") is not None:
            self._mc("name").delete(0, "end")
        if self._mc("slot") is not None:
            self._mc("slot").set("1")
        if self._mc("loop") is not None:
            self._mc("loop").set(mc.loop_label("ulang"))
        self.render_steps()

    def render_steps(self):
        host = self._mc("steps_host")
        if host is None:
            return
        for ch in host.winfo_children():
            ch.destroy()
        m = self.current_macro()
        actions = m.actions if m else []
        if not actions:
            W.small(host, "Belum ada langkah. Tambahkan lewat “Tambah langkah” di atas.",
                    11).pack(fill="x", pady=4)
        for i, a in enumerate(actions, 1):
            row = ctk.CTkFrame(host, fg_color=P.PANEL2, corner_radius=6)
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=f"{i}", text_color=P.DIM, font=(P.FONT, 10),
                         width=22).pack(side="left", padx=(8, 0), pady=5)
            state = {"down": "tekan", "up": "lepas", "delay": "jeda"}.get(a.state, a.state)
            ctk.CTkLabel(row, text=state,
                         text_color=P.WARN if a.state == "down" else P.ACC,
                         font=(P.FONT, 11, "bold"), width=54, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=a.key, text_color=P.TXT, font=(P.FONT, 12, "bold"),
                         width=110, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=f"{a.delay} ms", text_color=P.DIM,
                         font=(P.FONT, 11), anchor="e").pack(side="right", padx=(0, 10))
        if actions and actions[-1].state == "delay":
            W.small(host, "jeda terakhir diabaikan saat ditulis (tidak ada langkah "
                          "sesudahnya)", 10, color=P.WARN).pack(fill="x", pady=(4, 0))
        if m and self._mc("info") is not None:
            self._mc("info").configure(text=m.summary())

    def macro_new(self):
        slot = self.library.free_slot()
        m = mc.Macro(f"Macro {len(self.library.macros) + 1}", slot=slot or 1,
                     loop="ulang")
        self.library.add(m)
        self.library.save()
        self.macro_sel = m.name
        self.refresh_macro_list()
        self.load_macro_form()
        self.say(f"Macro baru dibuat di slot {m.slot}.", P.OK)

    def macro_delete(self):
        m = self.current_macro()
        if m is None:
            return
        if not messagebox.askyesno(
                APP, f"Hapus macro “{m.name}” dari daftar?\n\nSlot di mouse tidak "
                     "dikosongkan, tapi tombol yang memakainya akan dilepas saat "
                     "kamu menekan Pasang lagi."):
            return
        self.library.remove(m.name)
        self.library.save()
        self.macro_sel = ""
        self.refresh_macro_list()
        self.clear_macro_form()
        self.say("Macro dihapus dari daftar.")

    def macro_sync_form(self) -> mc.Macro | None:
        """Form → objek Macro. Mengembalikan None kalau nama bentrok."""
        m = self.current_macro()
        if m is None or self._painting:
            return m
        name = (self._mc("name").get() or "").strip() or m.name
        if name != m.name:
            if self.library.by_name(name) is not None:
                self.say(f"Nama “{name}” sudah dipakai.", P.WARN)
                return None
            m.name = name
            self.macro_sel = name
        try:
            m.slot = max(1, min(mc.MAX_SLOTS - 1, int(self._mc("slot").get() or 1)))
        except (TypeError, ValueError):
            m.slot = 1
        m.loop = mc.loop_from_label(self._mc("loop").get())
        self.library.save()
        self.update_macro_loop_hint()
        return m

    def update_macro_loop_hint(self):
        lbl = self._mc("loop_hint")
        if lbl is None:
            return
        m = self.current_macro()
        lbl.configure(text=mc.loop_hint(m.loop if m else "ulang"))

    def macro_from_text(self):
        m = self.macro_sync_form()
        if m is None:
            self.say("Pilih atau buat macro dulu.", P.WARN)
            return
        text = self._mc("text").get() or ""
        acts = mlib.parse_text(text)
        if not acts:
            self.say("Teks kosong — tidak ada langkah yang ditambahkan.", P.WARN)
            return
        m.actions.extend(acts)
        self.library.save()
        self.render_steps()
        self._mc("text").delete(0, "end")
        self.say(f"{len(acts)} langkah ditambahkan dari teks “{text}”.", P.OK)

    def _step_delay(self) -> int:
        try:
            return max(0, min(65535, int(float(self._mc("delay").get() or 0))))
        except (TypeError, ValueError):
            return 20

    def macro_add_step(self, state: str):
        m = self.macro_sync_form()
        if m is None:
            self.say("Pilih atau buat macro dulu.", P.WARN)
            return
        key = self._mc("key").get() or "A"
        m.actions.append(mc.Action(key, state, self._step_delay()))
        self.library.save()
        self.render_steps()
        self.say(f"Langkah {state} {key} ditambahkan.")

    def macro_del_step(self):
        m = self.current_macro()
        if m is None or not m.actions:
            return
        dropped = m.actions.pop()      # langkah terakhir; tanpa kotak pilih
        self.library.save()
        self.render_steps()
        self.say(f"Langkah terakhir dihapus ({dropped.describe()}).")

    def macro_clear_steps(self):
        m = self.current_macro()
        if m is None or not m.actions:
            return
        if not messagebox.askyesno(APP, f"Kosongkan semua langkah macro “{m.name}”?"):
            return
        m.actions.clear()
        self.library.save()
        self.render_steps()
        self.say("Semua langkah dikosongkan (di daftar, bukan di mouse).")

    def macro_test_local(self):
        m = self.macro_sync_form()
        if m is None or not m.actions:
            self.say("Macro belum punya langkah.", P.WARN)
            return
        run_steps_locally(m.steps())
        self.say("Macro dijalankan di PC ini (bukan di mouse). Fokus jendela bisa "
                 "berpindah — itu memang efeknya.", P.WARN)

    def _selected_button(self) -> int | None:
        label = self._mc("btn").get() or ""
        for i, v in ih.BUTTON_LABEL.items():
            if v == label:
                return i
        return None

    def update_macro_warn(self):
        lbl = self._mc("warn")
        if lbl is None or self._painting:
            return
        idx = self._selected_button()
        if idx is None:
            lbl.configure(text="")
            return
        warn = ih.BUTTON_WARN.get(idx, "")
        kiri_diamankan = (idx == 0 and any(b[0] == 1 and b[1] & 1
                                          for j, b in enumerate(self.draft.buttons)
                                          if j != idx))
        lbl.configure(text=f"{ih.BUTTON_NAMES[idx]}: {warn}" if warn else
                           f"{ih.BUTTON_NAMES[idx]}: tanpa risiko khusus.",
                      text_color=P.DIM if kiri_diamankan or idx not in (0, 1, 2, 5)
                      else P.WARN)

    def macro_apply(self):
        m = self.macro_sync_form()
        if m is None:
            self.say("Pilih macro dulu.", P.WARN)
            return
        if not m.actions:
            self.say("Macro belum punya langkah.", P.WARN)
            return
        idx = self._selected_button()
        if idx is None:
            self.say("Pilih tombol tujuan.", P.WARN)
            return
        if idx == 0:
            # Kiri boleh jadi pemicu macro, ASAL klik kiri sudah dipindah ke
            # tombol lain. Kalau belum, mouse akan kehilangan tombol klik.
            others = [b for j, b in enumerate(self.draft.buttons)
                      if j != idx and b[0] == 1 and b[1] & 1]
            if not others:
                messagebox.showerror(
                    APP,
                    "Tombol Kiri belum bisa dipakai untuk macro.\n\n"
                    "Belum ada tombol lain yang berfungsi sebagai klik kiri, jadi "
                    "kalau Kiri dijadikan pemicu macro, mouse tidak punya tombol klik "
                    "sama sekali dan seluruh mouse jadi tidak bisa dipakai.\n\n"
                    "Pindahkan dulu klik kiri ke tombol lain di halaman Tombol "
                    "(mis. Maju = Kiri — klik kiri), baru pasang macro di sini.")
                self.say("Dibatalkan: pindahkan klik kiri ke tombol lain dulu.", P.BAD)
                return
            if not messagebox.askyesno(
                    APP,
                    "Pasang macro ke tombol “Kiri”?\n\n"
                    "Tombol Kiri akan berhenti menjadi klik kiri. Klik kiri tetap "
                    f"ada di: {', '.join(ih.BUTTON_NAMES[j] for j, b in enumerate(self.draft.buttons) if j != idx and b[0] == 1 and b[1] & 1)}.\n\n"
                    "Lanjutkan?", icon="warning"):
                return
        if idx in (1, 2, 5):
            if not messagebox.askyesno(
                    APP, f"Pasang macro ke tombol “{ih.BUTTON_NAMES[idx]}”?\n\n"
                         f"{ih.BUTTON_WARN.get(idx, '')}\n\nLanjutkan?", icon="warning"):
                return
        same = self.library.by_slot(m.slot)
        if same is not None and same.name != m.name:
            messagebox.showerror(
                APP, f"Slot {m.slot} sudah dipakai macro “{same.name}”.\n\n"
                     "Dua macro tidak bisa menempati slot yang sama di mouse. "
                     "Ganti nomor slot macro ini dulu.")
            return
        self.draft.buttons[idx] = mc.trigger_mapping(m)
        self.draft.pending_macros[m.slot] = m
        self.library.save()
        self._mark_dirty()
        self.say(f"Macro “{m.name}” dipasang di draf → {ih.BUTTON_NAMES[idx]}. "
                 f"Tekan Terapkan ke mouse untuk menulis isi slot dan mapping.", P.WARN)

    def macro_detach(self):
        idx = self._selected_button()
        if idx is None:
            return
        if idx >= len(self.draft.buttons) or self.draft.buttons[idx][0] != 6:
            self.say("Tombol itu tidak sedang memakai macro.")
            return
        back = list(self.base.buttons[idx]) if idx < len(self.base.buttons) else [0, 0, 0]
        self.draft.buttons[idx] = back if back[0] != 6 else [0, 0, 0]
        self._mark_dirty()
        self.say(f"Tombol {idx + 1} ({ih.BUTTON_NAMES[idx]}) dilepas dari macro di draf. "
                 f"Isi slot di mouse tidak dikosongkan — tidak ada risiko.")

    # =========================== halaman: Profil ===========================
    def open_profiles_dir(self):
        try:
            os.startfile(aw.profiles_dir())
        except Exception as exc:  # noqa: BLE001
            self.say(f"Gagal membuka folder: {exc}", P.BAD)

    def refresh_profile_list(self):
        pf = self.pf
        if not pf:
            return
        for ch in pf["host"].winfo_children():
            ch.destroy()
        files = aw.list_profiles()
        if not files:
            W.small(pf["host"],
                    "Belum ada profil. Tekan “Ekspor draf…” untuk membuat yang pertama "
                    "— profil inilah yang dipakai halaman Auto-switch.", 11
                    ).pack(fill="x", pady=6)
        for name in files:
            row = ctk.CTkFrame(pf["host"], fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=name, text_color=P.TXT, font=(P.FONT, 11, "bold"),
                         anchor="w", width=200).pack(side="left")
            ctk.CTkLabel(row, text=self._profile_summary(name), text_color=P.DIM,
                         font=(P.FONT, 11), anchor="w").pack(side="left")
            W.mk_btn(row, "Muat ke draf",
                     lambda n=name: self.load_profile_into_draft(n), "ghost",
                     width=110, height=28, size=11).pack(side="right")
            W.mk_btn(row, "Hapus", lambda n=name: self.delete_profile(n), "warn",
                     width=72, height=28, size=11).pack(side="right", padx=(0, 6))
        pf["lbl"].configure(text=f"Folder: {aw.profiles_dir()}")

    def _profile_summary(self, name: str) -> str:
        import json
        path = os.path.join(aw.profiles_dir(), name)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return "(tidak bisa dibaca)"
        bits = []
        dpi = data.get("dpi") or []
        if dpi:
            bits.append(f"{len(dpi)} tingkat DPI")
        cfg = data.get("config") or {}
        if cfg.get("max_dpi"):
            bits.append(f"{cfg['max_dpi']} aktif")
        if cfg.get("rate_wireless"):
            bits.append(dr.RATE_LABEL.get(int(cfg["rate_wireless"]), "?"))
        try:
            bits.append(time.strftime("%d %b %H:%M",
                                      time.localtime(os.path.getmtime(path))))
        except OSError:
            pass
        return " · ".join(bits)

    def export_profile(self):
        import json
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("Profil IRIS", "*.json")],
                                            initialdir=aw.profiles_dir(),
                                            initialfile="iris-v2-profil.json")
        if not path:
            return
        d = self.draft
        # Macro yang dipakai tombol di draf ikut disimpan. Tanpa ini, profil
        # hanya membawa "tombol 5 = macro slot 2" sementara isi slot 2 tidak
        # ada di mana pun — begitu dipakai di komputer/perangkat lain, tombol
        # itu memicu slot yang isinya macro lain atau kosong.
        macros = []
        for slot in sorted({b[1] for b in d.buttons if b[0] == 6 and b[1]}):
            m = self.library.by_slot(int(slot))
            if m is None and slot in d.pending_macros:
                m = d.pending_macros[slot]
            if m is not None:
                macros.append(m.to_json())
        missing = [s for s in sorted({b[1] for b in d.buttons if b[0] == 6 and b[1]})
                   if self.library.by_slot(int(s)) is None and int(s) not in d.pending_macros]
        data = {"device": "IRIS V2 NearLink", "app": APP, "ver": VER,
                "config": dict(d.config, max_dpi=d.max_dpi, cur_dpi=d.cur_dpi),
                "rgb": list(d.rgb) if d.rgb else None,
                "dpi": [{"dpi": s.dpi, "rgb": list(s.rgb)} for s in d.dpi],
                "buttons": [list(b) for b in d.buttons],
                "macros": macros}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        self.refresh_profile_list()
        self.refresh_rule_ui()
        if missing:
            self.say(f"Profil disimpan: {path} — TAPI slot {missing} dipakai tombol "
                     "tanpa definisi macronya. Tombol itu akan memicu isi lama di "
                     "mouse.", P.WARN)
            return
        self.say(f"Profil disimpan: {path} ({len(macros)} macro ikut).", P.OK)

    def import_profile(self):
        path = filedialog.askopenfilename(filetypes=[("Profil IRIS", "*.json")])
        if not path:
            return
        self.load_profile_into_draft(path)

    def load_profile_into_draft(self, name_or_path: str):
        """Muat file profil ke draf — bukan ke mouse."""
        import json
        path = name_or_path
        if not os.path.isabs(path):
            path = os.path.join(aw.profiles_dir(), name_or_path)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            self.say(f"Gagal membaca profil: {exc}", P.BAD)
            return
        d = self.draft
        cfg = data.get("config") or {}
        for k in dr.PERF_KEYS:
            if k in cfg:
                d.config[k] = int(cfg[k])
        if cfg.get("max_dpi"):
            d.max_dpi = max(1, min(6, int(cfg["max_dpi"])))
        if cfg.get("cur_dpi") is not None:
            d.cur_dpi = max(0, min(d.max_dpi - 1, int(cfg["cur_dpi"])))
        if data.get("rgb"):
            d.rgb = tuple(data["rgb"])
        dpi = data.get("dpi") or []
        if dpi:
            d.dpi = [ih.DpiSlot(int(s["dpi"]), tuple(s.get("rgb", (255, 255, 255))))
                     for s in dpi][:6]
        btns = data.get("buttons") or []
        if btns:
            d.buttons = [[int(x) for x in b][:3] for b in btns][:6]
        # Isi macro ikut masuk ke draf sebagai "pending", jadi Terapkan menulis
        # isi slot sebelum mapping tombolnya — tanpa ini tombol macro menunjuk
        # slot yang isinya belum tentu milik profil ini.
        loaded_macros = 0
        bad_macros = []
        d.pending_macros.clear()
        for i, item in enumerate(data.get("macros") or []):
            if not isinstance(item, dict):
                bad_macros.append(f"#{i + 1}")
                continue
            try:
                m = mc.Macro.from_json(item)
            except (TypeError, ValueError) as exc:
                bad_macros.append(f"#{i + 1} ({exc})")
                continue
            if not 1 <= m.slot <= mc.MAX_SLOTS:
                bad_macros.append(f"{m.name} (slot {m.slot} di luar 1–{mc.MAX_SLOTS})")
                continue
            d.pending_macros[m.slot] = m
            self.library.add(m)
            loaded_macros += 1
        if loaded_macros:
            self.library.save()
        self._mark_dirty()
        msg = f"Profil dimuat ke draf: {os.path.basename(path)}"
        if loaded_macros:
            msg += f" (+{loaded_macros} macro, akan ditulis saat Terapkan)"
        self.say(msg + ".", P.OK if not bad_macros else P.WARN)
        if bad_macros:
            self.say(f"Profil dimuat, tetapi macro ini dilewati: {', '.join(bad_macros)}.",
                     P.WARN)

    def delete_profile(self, name: str):
        path = os.path.join(aw.profiles_dir(), name)
        if not messagebox.askyesno(
                APP, f"Hapus file profil “{name}”?\n\nFile-nya benar-benar dihapus "
                     "dari folder profil. Aturan auto-switch yang menunjuk profil ini "
                     "akan gagal memuat sampai kamu memperbaikinya.", icon="warning"):
            return
        try:
            os.remove(path)
        except OSError as exc:
            self.say(f"Gagal menghapus {name}: {exc}", P.BAD)
            return
        self.refresh_profile_list()
        self.refresh_rule_ui()
        self.say(f"Profil {name} dihapus.")

    # ======================== halaman: Auto-switch ========================
    def _profile_names(self) -> list[str]:
        return aw.list_profiles()

    def refresh_rule_ui(self):
        a = self.auto
        if not a:
            return
        names = self._profile_names()
        a["default"].configure(values=["(tidak ada)"] + names)
        a["default"].set(self.ruleset.default_profile or "(tidak ada)")

        self.rule_rows.clear()
        for ch in a["host"].winfo_children():
            ch.destroy()
        if not self.ruleset.rules:
            W.small(a["host"], "Belum ada aturan. Baris pertama butuh nama exe dan "
                               "profil tujuan.", 11).pack(fill="x", pady=6)
        for rule in self.ruleset.rules:
            self._append_rule_row(a["host"], rule, names)
        if self.ruleset.enabled:
            a["switch"].select()
        else:
            a["switch"].deselect()
        self._update_auto_labels()

    def _append_rule_row(self, host, rule, names):
        row = ctk.CTkFrame(host, fg_color="transparent")
        row.pack(fill="x", pady=(2, 6))

        top = ctk.CTkFrame(row, fg_color="transparent")
        top.pack(fill="x")
        en = W.entry(top, width=W.RULE_COL_W[0], height=30, size=11, center=False)
        en.pack(side="left")
        en.insert(0, rule.exe)
        en.bind("<FocusOut>", lambda e, r=rule, w=en: setattr(r, "exe", w.get().strip()))
        m = W.option_menu(top, names or ["-"], width=W.RULE_COL_W[1], height=30, size=11)
        m.pack(side="left", padx=8)
        if rule.profile in names:
            m.set(rule.profile)
        m.configure(command=lambda v, r=rule: setattr(r, "profile", v))
        W.mk_btn(top, "Hapus", lambda r=rule: self._remove_rule(r), "warn",
                 width=72, height=28, size=11).pack(side="right")

        # CATATAN: field ini ada di dataclass aw.Rule dan di berkas JSON, tapi
        # sempat tidak dirender sama sekali — akibatnya setiap "Simpan aturan"
        # dari v2 MENGHAPUS catatan yang ditulis v1.5, tanpa peringatan.
        # Diletakkan di baris kedua, bukan satu baris dengan exe+profil: satu
        # baris menuntut 596 px dan terpotong di 920x620.
        bot = ctk.CTkFrame(row, fg_color="transparent")
        bot.pack(fill="x", pady=(4, 0))
        W.small(bot, "Catatan", 10, color=P.DISABLED_FG).pack(side="left")
        nt = W.entry(bot, height=28, size=11, center=False)
        nt.pack(side="left", fill="x", expand=True, padx=(8, 0))
        nt.insert(0, rule.note)
        nt.bind("<FocusOut>", lambda e, r=rule, w=nt: setattr(r, "note", w.get().strip()))
        self.rule_rows.append((rule, en, m, nt))

    def collect_rules(self):
        """Baca SEMUA widget baris ke `self.ruleset` sebelum apa pun menyimpan.

        `refresh_rule_ui()` menghancurkan baris, dan `save_rules()` menulis
        berkas. Tanpa langkah ini, teks yang baru diketik dan belum memicu
        <FocusOut> (mis. pengguna menekan tombol Simpan tanpa klik di tempat
        lain) akan hilang — persis mekanisme yang dulu membuat CATATAN kosong.
        Baris tanpa nama exe dibuang, sama seperti v1.5 `collect_rules`.
        """
        kept = []
        for rule, en, m, nt in self.rule_rows:
            rule.exe = en.get().strip()
            rule.note = nt.get().strip()
            prof = (m.get() or "").strip()
            rule.profile = "" if prof in ("-", "(tidak ada)") else prof
            if rule.exe:
                kept.append(rule)
        self.ruleset.rules = kept
        return self.ruleset

    def _remove_rule(self, rule):
        # Baca dulu: baris lain mungkin berisi ketikan yang belum di-FocusOut.
        self.collect_rules()
        if rule in self.ruleset.rules:
            self.ruleset.rules.remove(rule)
        self.refresh_rule_ui()

    def auto_set_default(self, value: str):
        self.ruleset.default_profile = "" if value == "(tidak ada)" else value

    def add_empty_rule(self):
        self.ruleset.rules.append(aw.Rule(exe="", profile=""))
        self.refresh_rule_ui()

    def add_from_foreground(self):
        fg = aw.foreground_window()
        exe = (fg.exe or "").strip().lower()
        if not exe:
            self.say("Tidak bisa membaca aplikasi di depan.", P.WARN)
            return
        if exe in ("python.exe", "pythonw.exe", "iris studio.exe", "irisstudio.exe"):
            self.say(f"“{exe}” adalah aplikasi ini sendiri — tidak dijadikan aturan.",
                     P.WARN)
            return
        names = self._profile_names()
        self.ruleset.rules.append(aw.Rule(exe=exe, profile=names[0] if names else ""))
        self.refresh_rule_ui()
        self.say(f"Aturan ditambahkan untuk {exe}. Pilih profil tujuannya.")

    def save_rules(self):
        self.collect_rules()
        try:
            self.ruleset.save()
        except Exception as exc:  # noqa: BLE001
            self.say(f"Gagal menyimpan aturan: {exc}", P.BAD)
            return
        # Aturan berubah -> paksa evaluasi ulang, supaya jendela yang sedang
        # di depan tidak dianggap "sudah dievaluasi" dengan aturan lama.
        if self.watcher:
            self.watcher.ruleset = self.ruleset
            self.watcher.reset()
        self.refresh_rule_ui()
        self.say(f"Aturan disimpan ke {aw.rules_path()} — berkas, bukan mouse.",
                 P.OK)

    def load_rules(self):
        self.ruleset = aw.RuleSet.load()
        if self.watcher:
            self.watcher.ruleset = self.ruleset
            self.watcher.reset()
        self.refresh_rule_ui()
        self.say("Aturan dimuat ulang dari berkas.")

    def toggle_auto(self):
        self.ruleset.enabled = bool(self.auto["switch"].get())
        self.ruleset.save()
        if self.ruleset.enabled:
            self.start_watcher()
        else:
            # Jangan biarkan thread terus memanggil Win32 tiap detik setelah
            # saklarnya dimatikan: ia masih "hidup" tapi tidak boleh ada yang
            # menerapkan profil diam-diam.
            self.stop_watcher()
        self.refresh_rule_ui()
        if not self.ruleset.enabled:
            self.say("Auto-switch dinonaktifkan — pengawas berhenti memantau.",
                     P.DIM)
        elif self.watcher and self.watcher.is_alive():
            self.say("Auto-switch aktif — pengawas berjalan di aplikasi ini.", P.OK)
        else:
            self.say("Auto-switch diaktifkan di berkas, tetapi pengawas gagal "
                     "dijalankan. Lihat log.", P.WARN)

    # ============================ pengawas ============================
    def start_watcher(self):
        """Nyalakan pengawas jendela aktif (thread sendiri, tak pernah menyentuh Tk).

        aman dipanggil berkali-kali: kalau thread-nya sudah hidup, hanya
        ruleset yang diperbarui.
        """
        if self._closing:
            return
        if self.watcher is not None and self.watcher.is_alive():
            self.watcher.ruleset = self.ruleset
            return
        self.watcher = aw.Watcher(self.ruleset, self._on_auto_switch,
                                  self._on_auto_tick)
        self.watcher.start()

    def stop_watcher(self):
        w, self.watcher = self.watcher, None
        if w is not None:
            try:
                w.stop()
                # Jeda loop-nya 1 detik; beri kesempatan berhenti tanpa memblokir
                # UI lebih lama dari itu.
                w.join(timeout=1.5)
            except Exception:  # noqa: BLE001
                pass

    def _on_auto_tick(self, fg) -> None:
        """Dipanggil dari thread pengawas — hanya mengantre ke UI."""
        _UI_Q.put((self._auto_tick_ui, fg))

    def _auto_tick_ui(self, fg) -> None:
        if self._closing:
            return
        self.fg_now = fg
        self._update_auto_labels()

    def _update_auto_labels(self):
        fg = self.fg_now
        name = (fg.exe if fg else "") or "—"
        target = ""
        if self.ruleset.enabled:
            target = self.ruleset.match(fg) or self.ruleset.default_profile
        try:
            if self.ruleset.enabled:
                if target:
                    self.auto_lbl.configure(text=f"Auto-switch aktif · {target} "
                                                 f"saat {name}", text_color=P.OK)
                else:
                    self.auto_lbl.configure(text=f"Auto-switch aktif · tidak ada "
                                                 f"aturan untuk {name}",
                                            text_color=P.DIM)
            else:
                self.auto_lbl.configure(text="Auto-switch nonaktif",
                                        text_color=P.DISABLED_FG)
        except Exception:  # noqa: BLE001
            pass
        # Baris catatan di halaman Auto-switch: apa yang pengawas lakukan
        # terakhir kali, supaya "kenapa profil tidak berganti?" ada jawabannya.
        note = self.watcher.last_note if self.watcher else ""
        lbl = self.auto.get("status") if self.auto else None
        if lbl is not None:
            if not self.ruleset.enabled:
                text = "tidak berjalan — auto-switch nonaktif."
                col = P.DISABLED_FG
            elif self.watcher is None or not self.watcher.is_alive():
                text = "tidak berjalan padahal aktif — lihat iris.log."
                col = P.WARN
            else:
                text = note or "memantau jendela aktif…"
                col = P.DIM
            try:
                lbl.configure(text=text, text_color=col)
            except Exception:  # noqa: BLE001
                pass

    def _on_auto_switch(self, profile_name: str) -> None:
        """Dipanggil dari thread pengawas saat profil perlu diganti."""
        _UI_Q.put((self._apply_auto_profile, profile_name))

    def _apply_auto_profile(self, profile_name: str):
        """Terapkan profil hasil auto-switch — tiga syaratnya sama dengan v1.5."""
        if self._closing:
            return
        if not (self.mouse and getattr(self.mouse, "connected", False)):
            self.say(f"Auto-switch: mouse tidak terhubung, {profile_name} dilewati.",
                     P.WARN)
            return
        if self._busy:
            self.say(f"Auto-switch: sibuk, {profile_name} dilewati.", P.WARN)
            return
        # Auto-switch yang berjalan di atas suntingan belum diterapkan membuat
        # layar dan mouse berbeda tanpa pengguna tahu. Tahan, dan sebut alasannya.
        if self.draft.is_dirty(self.base):
            self.say(f"Auto-switch ditahan: ada "
                     f"{len(self.draft.lines(self.base))} perubahan belum diterapkan "
                     f"({profile_name} tidak dipasang).", P.WARN)
            return
        path = os.path.join(aw.profiles_dir(), profile_name)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            self.say(f"Auto-switch gagal membaca {profile_name}: {exc}", P.BAD)
            return
        # Validasi isi profil di sini, bukan di tengah penulisan: apply_profile()
        # menulis macro dulu, dan profil rusak yang baru ketahuan di blok ketiga
        # berarti slot 1-2 sudah tertimpa.
        try:
            macros = self.mouse._parse_profile_macros(data)
        except Exception as exc:  # noqa: BLE001
            self.say(f"Auto-switch dibatalkan, profil {profile_name} rusak: {exc}",
                     P.BAD)
            return

        self._busy = True
        self.say(f"Auto-switch: menerapkan {profile_name}…")

        def work():
            self.mouse.apply_profile(data)
            return macros

        def done(ms):
            self._busy = False
            extra = f" (+{len(ms)} macro)" if ms else ""
            self.say(f"Auto-switch: {profile_name} diterapkan{extra}.", P.OK)
            self._set_base_from_mouse(as_session=False)
            self._sync_tray()

        def err(exc):
            self._busy = False
            irislog.log(f"auto-switch GAGAL ({profile_name}): {exc}")
            self.say(f"Auto-switch gagal menerapkan {profile_name}: {exc}", P.BAD)
            # Sebagian mungkin sudah masuk — baca ulang supaya layar tidak
            # berbohong tentang isi mouse.
            self._pull_from_device(as_session=False, quiet=True)

        bg_call(work, done, err)

    def _paint_auto_label(self):
        try:
            self.auto_lbl.configure(
                text="Auto-switch aktif" if self.ruleset.enabled
                else "Auto-switch nonaktif",
                text_color=P.OK if self.ruleset.enabled else P.DISABLED_FG)
        except Exception:  # noqa: BLE001
            pass

    # =============================== tray ===============================
    # Menu tray. ID-nya sengaja angka tetap: tray.py mengembalikan wParam
    # mentah, jadi peta ini satu-satunya yang menerjemahkannya.
    MENU_SHOW, MENU_HIDE, MENU_AUTO, MENU_RELOAD, MENU_EXIT = 100, 101, 102, 103, 109

    def start_tray(self):
        if self.tray is not None or self._closing:
            return
        t = tray.TrayIcon(
            tip=self._tray_tip(),
            on_left_click=lambda: _UI_Q.put((self._tray_call, self.MENU_SHOW)),
            on_menu=lambda i: _UI_Q.put((self._tray_call, i)),
            menu=self._tray_menu,
            icon_path=self.ico_path or None,
        )
        if t.start():
            self.tray = t
            self.tray_lbl.configure(text="Tray aktif — klik X untuk sembunyi",
                                    text_color=P.DIM)
            irislog.log("tray aktif")
        else:
            self.tray_err = t.error
            self.tray_lbl.configure(text="Tray tidak aktif", text_color=P.WARN)
            self.say(f"Tray tidak aktif: {t.error or 'tidak diketahui'}", P.WARN)
            irislog.log(f"tray gagal: {t.error}")

    def _sync_tray(self):
        """Perbarui tooltip dari keadaan terakhir yang dibaca."""
        if self.tray is None:
            return
        try:
            self.tray.set_tip(self._tray_tip())
        except Exception as exc:  # noqa: BLE001
            irislog.log(f"gagal memperbarui tooltip tray: {exc}")

    def _tray_tip(self) -> str:
        """Tooltip: baterai + profil + auto-switch. Satu baris, dibaca cepat."""
        bits = ["IRIS Studio"]
        bat = self._info.get("battery")
        if bat is not None:
            bits.append(f"{int(bat)}%")
        bits.append("auto-switch ON" if self.ruleset.enabled else "auto nonaktif")
        return " · ".join(bits)

    def _tray_call(self, arg):
        """Dipanggil di thread UI dari antrian tray (30 ms sekali)."""
        if callable(arg):
            arg()
            return
        if arg == self.MENU_SHOW:
            self.show_window()
        elif arg == self.MENU_HIDE:
            self.hide_to_tray()
        elif arg == self.MENU_AUTO:
            # Saklar auto-switch hanya menulis berkas aturan di v2 — jangan
            # mengaku "berpindah profil" di sini.
            self.ruleset.enabled = not self.ruleset.enabled
            self.ruleset.save()
            self.refresh_rule_ui()
            self._paint_auto_label()
            self.say("Auto-switch " + ("diaktifkan" if self.ruleset.enabled
                                       else "dinonaktifkan") + " (berkas aturan).",
                     P.OK if self.ruleset.enabled else P.DIM)
        elif arg == self.MENU_RELOAD:
            if not self.mouse:
                self.say("Muat ulang butuh koneksi — tekan “Sambungkan” dulu.", P.WARN)
            else:
                self._pull_from_device()
        elif arg == self.MENU_EXIT:
            self.quit_app()

    def _tray_menu(self) -> list:
        """Dijalankan di thread tray — hanya membaca atribut, tidak menyentuh Tk."""
        return [
            (self.MENU_SHOW, "Buka IRIS Studio"),
            (self.MENU_HIDE, "Sembunyikan"),
            (0, "-"),
            (self.MENU_AUTO, "Auto-switch", bool(self.ruleset.enabled)),
            (self.MENU_RELOAD, "Muat ulang dari mouse"),
            (0, "-"),
            (self.MENU_EXIT, "Keluar"),
        ]

    def show_window(self):
        self._hidden = False
        self.deiconify()
        self.lift()
        try:
            self.focus_force()
        except Exception:  # noqa: BLE001
            pass

    def hide_to_tray(self):
        if self.tray is None:
            return
        self._hidden = True
        self.withdraw()
        if self.ruleset.enabled:
            alive = self.watcher is not None and self.watcher.is_alive()
            self.tray.balloon(
                "IRIS Studio",
                ("Masih terbuka di tray. Auto-switch tetap berjalan." if alive
                 else "Masih terbuka di tray. Auto-switch tidak berjalan — "
                      "nyalakan di halaman Auto-switch."))

    def quit_app(self):
        """Keluar sungguhan — satu-satunya jalan setelah tray aktif."""
        if self.draft.is_dirty(self.base) and not self._confirm_quit_dirty():
            return
        self._closing = True
        self._want_connected = False
        self._cancel_tick()
        self.stop_watcher()
        if getattr(self, "_drain_id", None):
            try:
                self.after_cancel(self._drain_id)
            except Exception:  # noqa: BLE001
                pass
            self._drain_id = None
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
            self.tray = None
        if self.mouse:
            try:
                self.mouse.close(join=False)
            except Exception:  # noqa: BLE001
                pass
        irislog.log("keluar (v2, lewat menu tray)")
        try:
            self.destroy()
        except Exception:  # noqa: BLE001
            pass

    def _confirm_quit_dirty(self) -> bool:
        lines = self.draft.lines(self.base)
        return messagebox.askyesno(
            APP,
            f"Ada {len(lines)} perubahan yang belum diterapkan ke mouse.\n\n"
            + "\n".join("• " + x for x in lines[:8])
            + (f"\n• … dan {len(lines) - 8} lagi" if len(lines) > 8 else "")
            + "\n\nKeluar sekarang? Perubahan itu akan hilang.")

    # ============================= koneksi =============================
    def connect(self, quiet: bool = False, retry: bool = False):
        """Sambungkan ke perangkat.

        `retry=True` dipakai oleh tick: satu percobaan sambung ulang yang gagal
        tidak boleh berbunyi di footer setiap 3 detik.
        """
        if self.mouse is not None:
            if not quiet:
                self.say("Sudah tersambung.")
            return
        self._want_connected = True
        if not quiet:
            self.say("Menyambung…")

        def work():
            m = ih.IrisV2(on_notify=self._hid_notify)
            m.open()
            m.read_info()
            return m

        def done(m):
            # Pengguna bisa menekan Putuskan selagi percobaan sambung berjalan.
            # Tanpa pemeriksaan ini, hasil percobaan yang datang terlambat
            # memasang perangkat kembali dan tick memulai polling lagi.
            if not self._want_connected or self._closing:
                try:
                    m.close(join=False)
                except Exception:  # noqa: BLE001
                    pass
                return
            self.mouse = m
            self.dot.configure(fg_color=P.OK)
            self.conn_lbl.configure(text="Terhubung", text_color=P.TXT)
            self.conn_btn.configure(text="Putuskan", command=self.disconnect)
            self.stage_lbl.configure(text=f"v{VER} · tersambung · siap menerapkan")
            irislog.log("v2 tersambung")
            self._pull_from_device()
            self._schedule_tick(self.TICK_MS)
            self.say("Terhubung. Draf di bawah sekarang mengikuti isi mouse.", P.OK)

        def err(exc):
            irislog.log(f"v2 gagal menyambung: {exc}")
            if not self._want_connected or self._closing:
                return
            self.dot.configure(fg_color=P.BAD)
            self.conn_lbl.configure(text="Tidak terdeteksi", text_color=P.DIM)
            if not retry:
                self.say(f"Gagal menyambung: {exc}", P.WARN)
                self.stage_lbl.configure(text=f"v{VER} · tidak terdeteksi")
            if retry:
                # Masih ingin tersambung: coba lagi nanti, tanpa mengganggu.
                self._schedule_tick(self.RETRY_MS)

        bg_call(work, done, err)

    def disconnect(self):
        # Niat tersambung dimatikan DULU: kalau tidak, tick yang sedang berjalan
        # akan menyambung ulang perangkat yang baru saja diputus pengguna.
        self._want_connected = False
        self._cancel_tick()
        m, self.mouse = self.mouse, None
        if m:
            try:
                m.close(join=False)
            except Exception:  # noqa: BLE001
                pass
        self.dot.configure(fg_color=P.WARN)
        self.conn_lbl.configure(text="Data contoh", text_color=P.DIM)
        self.conn_btn.configure(text="Sambungkan", command=self.connect)
        self.stage_lbl.configure(text=f"v{VER} · data contoh · belum tersambung")
        self._info = dict(DEMO_INFO)
        self._set_base(demo_draft(), as_session=True)
        self.say("Terputus. Kembali menampilkan data contoh.")

    def _pull_from_device(self, as_session: bool = True, quiet: bool = False):
        if not self.mouse:
            return
        mouse = self.mouse

        def work():
            mouse.refresh_all()
            return mouse

        def done(_m):
            info = _m.info
            self._info = {
                "battery": info.battery if info.battery >= 0 else None,
                "charging": info.charging,
                "wireless": info.mode_wireless,
                "fw_mouse": info.fw_mouse,
                "fw_dongle": info.fw_dongle,
                "profile": info.profile,
                "cid": info.cid, "mid": info.mid,
            }
            self._set_base(dr.Draft.from_device(_m), as_session=as_session)
            # quiet dipakai setelah Terapkan gagal: pesan kegagalan di footer
            # harus tetap terbaca, bukan tertimpa "data dibaca".
            self._sync_tray()
            if not quiet:
                self.say("Data dibaca dari mouse.", P.OK)

        def err(exc):
            self.say(f"Gagal membaca mouse: {exc}", P.BAD)

        bg_call(work, done, err)

    # ------------------------------------------------------- jaga koneksi hidup
    # v1.5 punya `tick()` (`irisstudio.py:2435`) yang membaca info tiap 5 dtk
    # dan menyambung ulang tiap 3 dtk. Versi v2 pertama tidak punya sama sekali,
    # jadi kabel/dongle yang lepas membuat layar terus berkata "Terhubung" dan
    # angka baterai tidak pernah diperbarui. Ini salinannya, dengan satu
    # tambahan: `_want_connected` membedakan putus yang disengaja dari putus
    # karena perangkat hilang.
    TICK_MS = 5000
    RETRY_MS = 3000

    def _cancel_tick(self):
        if self._tick_id is not None:
            try:
                self.after_cancel(self._tick_id)
            except Exception:  # noqa: BLE001
                pass
        self._tick_id = None

    def tick(self):
        """Baca ulang info perangkat secara berkala; sambung ulang kalau hilang."""
        if self._closing or not self._want_connected:
            return
        mouse = self.mouse
        if mouse is None:
            # Sedang menunggu percobaan sambung sebelumnya — jangan menumpuk.
            return

        def work():
            return mouse.read_info()

        def done(info):
            self._tick_fail = 0
            self._info.update({
                "battery": info.battery if info.battery >= 0 else None,
                "charging": info.charging,
                "wireless": info.mode_wireless,
                "fw_mouse": info.fw_mouse,
                "fw_dongle": info.fw_dongle,
                "profile": info.profile,
                "cid": info.cid, "mid": info.mid,
            })
            self._sync_tray()
            self._paint_page("home")
            self._schedule_tick(self.TICK_MS)

        def err(exc):
            self._tick_fail += 1
            irislog.log(f"tick gagal ({self._tick_fail}): {exc}")
            self.say(f"Koneksi hilang: {exc}", P.BAD)
            m, self.mouse = self.mouse, None
            if m is not None:
                try:
                    m.close(join=False)
                except Exception:  # noqa: BLE001
                    pass
            self.dot.configure(fg_color=P.BAD)
            self.conn_lbl.configure(text="Terputus", text_color=P.DIM)
            self.conn_btn.configure(text="Menyambung ulang…",
                                    command=self.disconnect)
            self.stage_lbl.configure(text=f"v{VER} · terputus · mencoba lagi")
            # Draf dan base TIDAK direset: pengguna mungkin punya perubahan
            # yang belum diterapkan, dan mengembalikannya ke data contoh akan
            # menghapus kerjanya tanpa bertanya.
            self._schedule_tick(self.RETRY_MS)
            self.connect(quiet=True, retry=True)

        bg_call(work, done, err)

    def _schedule_tick(self, delay: int):
        self._cancel_tick()
        if self._closing or not self._want_connected:
            return
        try:
            self._tick_id = self.after(delay, self.tick)
        except tk.TclError:
            self._tick_id = None

    def _hid_notify(self, kind: str, data: dict):
        """Dipanggil dari thread worker HID — jangan menyentuh widget di sini."""
        _UI_Q.put((lambda p: self._on_hid_notify(*p), (kind, data)))

    def _device_changed_rate(self, data: dict):
        """Polling rate diubah dari luar aplikasi (mis. aplikasi resmi vendor).

        Disalin dari v1.5 `irisstudio.py:2351`. Tanpa ini `base` tetap memegang
        nilai lama, dan Terapkan berikutnya MENULIS BALIK polling lama itu —
        pengguna melihat setelannya kembali sendiri tanpa menyentuh apa pun.

        `draft` hanya ikut kalau belum ada perubahan pengguna: kalau ikut
        ditimpa, suntingan yang belum diterapkan hilang diam-diam.
        """
        # Kotor/tidaknya draf diperiksa SEBELUM `base` diubah. Kalau diperiksa
        # di dalam loop, `base` sudah berbeda dari draf dan semua baris terlihat
        # "kotor" — draf tidak pernah ikut, padahal belum ada suntingan.
        was_dirty = self.draft.is_dirty(self.base)
        changed = False
        for key, field in (("wireless", "rate_wireless"), ("usb", "rate_usb")):
            val = data.get(key)
            if val is None:
                continue
            try:
                val = int(val)
            except (TypeError, ValueError):
                continue
            if self.base.config.get(field) == val:
                continue
            self.base.config[field] = val
            if not was_dirty:
                self.draft.config[field] = val
            changed = True
        if changed:
            irislog.log(f"polling diubah di perangkat: {data}")
            self.paint()

    def _on_hid_notify(self, kind: str, data: dict):
        if self._closing or not self.mouse:
            return
        try:
            if kind == "battery":
                # `iris_hid.py:388` mengirim {"power": ..., "charging": ...}.
                # Sebelumnya di sini dibaca "level" — kunci yang tidak pernah
                # ada, jadi angka baterai beku selama sesi. "level" tetap
                # diterima supaya payload lain tidak diam-diam diabaikan.
                val = data.get("power", data.get("level"))
                if val is not None and int(val) >= 0:
                    self._info["battery"] = int(val)
                    if data.get("charging") is not None:
                        self._info["charging"] = bool(data["charging"])
                    self._sync_tray()
                self._paint_page("home")
            elif kind == "dpi":
                idx = max(0, min(5, int(data.get("index", 0))))
                if self.base.cur_dpi != idx:
                    # Perangkat berubah sendiri: base WAJIB ikut, kalau tidak
                    # Terapkan berikutnya menulis balik tingkat lama. Draf
                    # hanya ikut kalau pengguna belum memindahkannya.
                    pending = self.draft.cur_dpi != self.base.cur_dpi
                    self.base.cur_dpi = idx
                    if not pending:
                        self.draft.cur_dpi = idx
                    self.paint()
            elif kind == "rate":
                self._device_changed_rate(data)
            elif kind == "sleep":
                # `iris_hid.py:394` mengirim {"sleep": bool} — itu KEADAAN
                # (mouse baru masuk mode tidur), bukan menit. `config.sleep`
                # berisi 1..120 menit, jadi payload ini tidak boleh ditulis ke
                # sana: satu notifikasi akan mengubah 30 menit jadi 1.
                irislog.log(f"mouse melaporkan mode tidur: {data}")
            elif kind == "reset":
                self.say("Mouse melaporkan reset pabrik — membaca ulang…", P.WARN)
                self._pull_from_device()
        except Exception as exc:  # noqa: BLE001
            irislog.log(f"gagal memproses notifikasi {kind}: {exc}")

    # ---------------------------------------------------------------- antrian
    def _drain_ui(self):
        if self._closing:
            return
        try:
            while True:
                fn, val = _UI_Q.get_nowait()
                try:
                    if fn:
                        fn(val)
                except Exception as exc:  # noqa: BLE001
                    irislog.log(f"callback UI gagal: {exc}")
        except queue.Empty:
            pass
        try:
            self._drain_id = self.after(30, self._drain_ui)
        except tk.TclError:
            self._drain_id = None

    def on_close(self, force: bool = False):
        """Tombol X menyembunyikan ke tray; keluar lewat menu tray.

        `force=True` menutup sungguhan — dipakai skrip uji, yang tidak punya
        ikon tray dan tidak boleh menggantung setelah selesai.
        """
        if not force and self.tray is not None and not self._closing:
            self.hide_to_tray()
            return
        if self.draft.is_dirty(self.base) and not force:
            if not self._confirm_quit_dirty():
                return
        self._closing = True
        self._want_connected = False
        self._cancel_tick()
        self.stop_watcher()
        if getattr(self, "_drain_id", None):
            try:
                self.after_cancel(self._drain_id)
            except Exception:  # noqa: BLE001
                pass
            self._drain_id = None
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
            self.tray = None
        if self.mouse:
            try:
                self.mouse.close(join=False)
            except Exception:  # noqa: BLE001
                pass
        irislog.log("keluar (v2)")
        try:
            self.destroy()
        except Exception:  # noqa: BLE001
            pass


def main():
    if not single.acquire():
        if single.focus_existing():
            return
        messagebox.showwarning(
            APP, "IRIS Studio sudah berjalan. Tutup yang lama dulu sebelum "
                 "membuka yang baru — dua aplikasi yang menulis ke mouse yang "
                 "sama membuat setelan saling menimpa.")
        return
    try:
        device = "--device" in sys.argv[1:]
        Shell(device=device).mainloop()
    finally:
        single.release()


if __name__ == "__main__":
    main()
