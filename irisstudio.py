"""IRIS Studio - pengaturan mouse Press Play IRIS V2 NearLink.

GUI tkinter tanpa dependensi berat: cukup `hidapi`.
Jalankan: pythonw irisstudio.py
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

import autoswitch as aw
import draft as dr
import history as hist
import iris_hid as ih
import irislog
import macro as mc
import macrolib as mlib
from macrotester import run_steps_locally
import make_icon
import preset as ps
import single
import theme as th
import tray

APP = "IRIS Studio"
VER = "1.5"

# ---------- palet ----------
# Palet tinggal di palette.py supaya theme.py bisa memakainya juga.
from palette import (ACC, ACC2, BAD, BG, DIM, DISABLED_FG, FONT, LINE,  # noqa: E402
                     OK, PANEL, PANEL2, TXT, WARN, f)



# ---------- util thread ----------
# Callback UI diantrikan lalu dijalankan di thread utama lewat after();
# memanggil widget.after() langsung dari worker thread tidak aman di Tkinter.
_UI_Q: "queue.Queue" = queue.Queue()


def bg_call(widget, fn, on_done=None, on_err=None):
    def run():
        try:
            res = fn()
        except Exception as exc:  # noqa: BLE001
            _UI_Q.put((on_err or _default_err, exc))
            return
        if on_done:
            _UI_Q.put((on_done, res))
    threading.Thread(target=run, daemon=True).start()


def _default_err(exc):
    pass


def _short(text: str, limit: int = 88) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


class Slider(tk.Frame):
    """Slider horizontal bergaya gelap dengan nilai di kanan."""

    def __init__(self, master, label, frm, to, value, step=1, suffix="",
                 on_change=None, width=260, show_value=True):
        super().__init__(master, bg=PANEL)
        self.frm, self.to, self.step = frm, to, step
        self.suffix = suffix
        self.on_change = on_change
        self._minw = width
        row = tk.Frame(self, bg=PANEL)
        row.pack(fill="x")
        if label:
            tk.Label(row, text=label, bg=PANEL, fg=DIM, font=f(9)).pack(side="left")
        # Halaman DPI sudah punya kotak angka sendiri di kanan; menampilkan
        # nilai yang sama dua kali membuat baris terbaca berantakan.
        self.val = tk.Label(row, text=f"{value}{suffix}" if show_value else "",
                            bg=PANEL, fg=TXT, font=f(10, True))
        self.val.pack(side="right")
        if not show_value:
            self.val.pack_forget()
        self.cv = tk.Canvas(self, height=22, bg=PANEL, highlightthickness=0, width=width)
        self.cv.pack(fill="x", pady=(6, 10))
        self.cv.bind("<Configure>", lambda e: self._draw())
        self.cv.bind("<Button-1>", self._click)
        self.cv.bind("<B1-Motion>", self._click)
        self._v = value
        self._draw()

    # ---- geometri ----
    def _ratio(self):
        return 0 if self.to == self.frm else (self._v - self.frm) / (self.to - self.frm)

    def _draw(self):
        c = self.cv
        c.delete("all")
        w = c.winfo_width() or self._minw
        y = 11
        h = 4
        c.create_rectangle(6, y - h // 2, w - 6, y + h // 2, fill=LINE, outline="")
        x = 6 + (w - 12) * self._ratio()
        c.create_rectangle(6, y - h // 2, x, y + h // 2, fill=ACC, outline="")
        c.create_oval(x - 7, y - 7, x + 7, y + 7, fill=TXT, outline=ACC, width=2)

    def _click(self, ev):
        w = self.cv.winfo_width() or self._minw
        r = min(1.0, max(0.0, (ev.x - 6) / (w - 12)))
        v = self.frm + r * (self.to - self.frm)
        v = round(v / self.step) * self.step
        v = max(self.frm, min(self.to, v))
        if v != self._v:
            self.set(v, notify=True)

    def set_dim(self, dim):
        self.val.config(fg=DIM if dim else TXT)

    def get(self):
        return self._v

    def set(self, v, notify=False):
        self._v = v
        self.val.config(text=f"{v}{self.suffix}")
        self._draw()
        if notify and self.on_change:
            self.on_change(v)


class Card(tk.Frame):
    def __init__(self, master, title=None, pad=16):
        super().__init__(master, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
        self.inner = tk.Frame(self, bg=PANEL)
        self.inner.pack(fill="both", expand=True, padx=pad, pady=pad)
        if title:
            tk.Label(self.inner, text=title.upper(), bg=PANEL, fg=DIM,
                     font=f(8, True)).pack(anchor="w", pady=(0, 10))


def btn(master, text, cmd, kind="ghost", width=None):
    colors = {
        "primary": (ACC, "#0b1220", ACC),
        "ghost": (PANEL2, TXT, LINE),
        "quiet": (PANEL, DIM, PANEL),
        "danger": ("#2b1518", BAD, "#5d2a2a"),
    }
    bgc, fgc, brd = colors[kind]
    b = tk.Button(master, text=text, command=cmd, bg=bgc, fg=fgc, activebackground=brd,
                  activeforeground=fgc, relief="flat", bd=0, font=f(9, True),
                  padx=14, pady=7, cursor="hand2", highlightthickness=1,
                  highlightbackground=brd, highlightcolor=brd)
    # tkinter tidak punya disabledbackground: kalau hanya state="disabled" yang
    # dipakai, tombol primary tetap biru terang dengan teks abu-abu gelap dan
    # terbaca sebagai tombol rusak/tidak ada. Simpan warna aktifnya, lalu
    # set_btn_enabled() yang menukar warna saat tombol dimatikan.
    b._on = (bgc, fgc, brd)
    b._off = (PANEL2, DISABLED_FG, LINE) if kind != "quiet" else (PANEL, DISABLED_FG, PANEL)
    b.config(disabledforeground=DISABLED_FG)
    if width:
        b.config(width=width)
    return b


def set_btn_enabled(b, enabled: bool):
    """Nyalakan/matikan tombol sekaligus mengganti warnanya."""
    bgc, fgc, brd = b._on if enabled else b._off
    b.config(state="normal" if enabled else "disabled",
             bg=bgc, fg=fgc, activebackground=brd, activeforeground=fgc,
             highlightbackground=brd, highlightcolor=brd,
             cursor="hand2" if enabled else "arrow")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP} — IRIS V2 NearLink")
        self.geometry("1000x680")
        self.minsize(920, 620)
        self.configure(bg=BG)
        try:
            self.iconbitmap(default="")
        except Exception:
            pass

        self._log_path = irislog.setup()
        irislog.log(f"mulai {APP} v{VER} (python {sys.version.split()[0]})")

        self.mouse: ih.IrisV2 | None = None
        self.pages: dict[str, tk.Frame] = {}
        self.nav_btns: dict[str, tk.Label] = {}
        self.dpi_sliders: list[Slider] = []
        self.dpi_colors: list[str] = []
        self._busy = False
        self._status_after = None
        self.ruleset = aw.RuleSet.load()
        self.library = mlib.Library.load()
        self.macro_sel: str = ""
        self.watcher: aw.Watcher | None = None
        self.fg_now: aw.Foreground = aw.Foreground()
        self.tray: tray.TrayIcon | None = None
        self.ico_path = make_icon.ensure_icon(aw.app_dir())
        self._hidden = False
        self.tray_err = ""
        self._closing = False
        self._wrapped: list[tk.Label] = []        # Fase 3: label yang bungkusnya ikut lebar

        # Fase 1: tiga keadaan terpisah, bukan menulis langsung ke mouse.
        self.base: dr.Draft = dr.Draft()          # yang ada di mouse
        self.session: dr.Draft = dr.Draft()       # saat aplikasi dibuka
        self.draft: dr.Draft = dr.Draft()         # yang sedang disunting
        self._painting = False                    # cegah feedback widget -> draft
        self.history = hist.History()             # Fase 2: undo / redo draf
        self.preset_key = ""                      # preset terakhir yang dipakai

        self._build()
        self._drain_ui()
        # Fase 3: ttk memakai tema "clam" + warna gelap. Tanpa ini setiap
        # Combobox tampil putih di tengah kartu gelap, karena tema bawaan
        # Windows tidak menghormati warna yang kita set.
        th.apply_ttk(self)
        start = os.environ.get("IRIS_START_PAGE")
        if start and start in self.pages:
            self.show(start)
        if self.ico_path:
            try:
                self.iconbitmap(self.ico_path)
            except Exception:  # noqa: BLE001
                pass
        self.after(200, self.connect)
        if self.ruleset.enabled:
            self.after(600, self.start_watcher)
        self.after(900, self.start_tray)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ================= layout =================
    def _build(self):
        # sidebar
        side = tk.Frame(self, bg=PANEL, width=210)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        head = tk.Frame(side, bg=PANEL)
        head.pack(fill="x", padx=18, pady=(20, 18))
        tk.Label(head, text="IRIS", bg=PANEL, fg=TXT, font=(FONT, 16, "bold")).pack(anchor="w")
        tk.Label(head, text="STUDIO  v" + VER, bg=PANEL, fg=ACC, font=f(8, True)).pack(anchor="w")

        for key, label in [("home", "Ringkasan"), ("dpi", "DPI"), ("keys", "Tombol"),
                           ("perf", "Performa"), ("rgb", "Lampu"), ("macro", "Macro"),
                           ("profile", "Profil"), ("auto", "Auto-switch")]:
            row = tk.Frame(side, bg=PANEL)
            row.pack(fill="x", padx=10, pady=2)
            box = tk.Frame(row, bg=PANEL)
            box.pack(fill="x")
            bar = tk.Frame(box, bg=PANEL, width=3)
            bar.pack(side="left", fill="y")
            lbl = tk.Label(box, text=label, bg=PANEL, fg=DIM, font=f(10), anchor="w",
                           padx=14, pady=9, cursor="hand2")
            lbl.pack(side="left", fill="x", expand=True)
            lbl.bind("<Button-1>", lambda e, k=key: self.show(k))
            lbl.bind("<Enter>", lambda e, w=lbl: w.cget("fg") != ACC and w.config(fg=TXT))
            lbl.bind("<Leave>", lambda e, k=key, w=lbl: w.cget("fg") != ACC and self._restyle_nav())
            self.nav_btns[key] = lbl
            self.nav_btns[key + "_bar"] = bar

        # status bawah sidebar (satu container supaya urutan & padding rapi)
        foot = tk.Frame(side, bg=PANEL)
        foot.pack(side="bottom", fill="x", padx=18, pady=(0, 16))

        self.conn_row = tk.Frame(foot, bg=PANEL)
        self.conn_row.pack(fill="x", pady=(6, 0))
        self.dot = tk.Canvas(self.conn_row, width=10, height=10, bg=PANEL, highlightthickness=0)
        self.dot.pack(side="left")
        self.dot_id = self.dot.create_oval(1, 1, 9, 9, fill=BAD, outline="")
        self.conn_lbl = tk.Label(self.conn_row, text="Terputus", bg=PANEL, fg=DIM, font=f(9))
        self.conn_lbl.pack(side="left", padx=8)

        self.auto_lbl = tk.Label(foot, text="", bg=PANEL, fg=DIM, font=f(8),
                                 anchor="w", justify="left", wraplength=175)
        self.auto_lbl.pack(fill="x", pady=(6, 0))

        self.tray_lbl = tk.Label(foot, text="", bg=PANEL, fg=DIM, font=f(8),
                                 anchor="w", justify="left", wraplength=175)
        self.tray_lbl.pack(fill="x", pady=(6, 0))

        # area konten. Bilah draf dan status dipack LEBIH DULU dengan side=bottom
        # supaya ruangnya selalu tersedia; kalau konten dipack lebih dulu dengan
        # expand=True, halaman yang tinggi (Ringkasan + preset) mendorong bilah
        # draf keluar dari jendela dan tombol Terapkan jadi tidak terlihat.
        self.main = tk.Frame(self, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        self.status = tk.Label(self.main, text="", bg=BG, fg=DIM, font=f(9), anchor="w")
        self.status.pack(side="bottom", fill="x", padx=26, pady=(0, 8))

        self._build_dirty_bar()

        # Halaman bisa lebih tinggi dari jendela (Ringkasan: baterai + preset +
        # kendali cepat). Tanpa gulir, bagian bawah halaman terpotong dan
        # pengguna tidak bisa mencapainya. Canvas + scrollbar buatan sendiri,
        # karena ttk tidak menyediakan frame yang bisa digulir.
        self.content = tk.Frame(self.main, bg=BG)
        self.content.pack(fill="both", expand=True, padx=(24, 8), pady=(20, 4))
        self.cv = tk.Canvas(self.content, bg=BG, highlightthickness=0, bd=0)
        self.sb = tk.Scrollbar(self.content, orient="vertical", command=self.cv.yview,
                               width=10, bg=PANEL, troughcolor=BG, bd=0,
                               activebackground=LINE, highlightthickness=0)
        self.cv.configure(yscrollcommand=self._on_scrollbar)
        self.sb.pack(side="right", fill="y", padx=(6, 0))
        self.cv.pack(side="left", fill="both", expand=True)
        self.host = tk.Frame(self.cv, bg=BG)
        self._host_id = self.cv.create_window((0, 0), window=self.host, anchor="nw")
        self.host.bind("<Configure>", self._on_host_configure)
        self.cv.bind("<Configure>", self._on_canvas_configure)
        self.bind_all("<MouseWheel>", self._on_wheel, add="+")

        self._build_home()
        self._build_dpi()
        self._build_keys()
        self._build_perf()
        self._build_rgb()
        self._build_macro()
        self._build_profile()
        self._build_auto()

        # Fase 2: pintasan papan ketik. Ctrl+Z / Ctrl+Y hanya menyentuh draf.
        self.bind_all("<Control-z>", lambda e: self.undo())
        self.bind_all("<Control-Z>", lambda e: self.undo())
        self.bind_all("<Control-y>", lambda e: self.redo())
        self.bind_all("<Control-Shift-Z>", lambda e: self.redo())

        self.show("home")

        # Fase 3: semua label penjelasan memakai wraplength angka mati, dan angka
        # itu ikut menaikkan lebar minimum halaman (Ringkasan minta 831 px,
        # Macro 1602 px, jendela hanya ~758). Daftarkan semuanya supaya
        # bungkusnya mengikuti lebar konten yang sebenarnya.
        self._register_wraps()

    def _register_wraps(self):
        """Temukan label yang sudah punya wraplength, lalu buat dinamis."""

        def walk(w):
            for ch in w.winfo_children():
                try:
                    wl = int(ch.cget("wraplength") or 0) if "wraplength" in ch.keys() else 0
                except (tk.TclError, ValueError):
                    wl = 0
                # Hanya label paragraf. Label kecil (tagline preset, sidebar)
                # memakai wraplength sebagai lebar kolom — kalau ikut dibuat
                # dinamis, empat tile preset malah melebar.
                if wl >= 300:
                    self.wrap(ch)
                walk(ch)

        walk(self.host)

    def _drain_ui(self):
        """Jalankan callback yang datang dari worker thread, di thread UI."""
        if getattr(self, "_closing", False):
            return
        try:
            while True:
                fn, val = _UI_Q.get_nowait()
                try:
                    fn(val)
                except Exception:  # noqa: BLE001
                    pass
        except queue.Empty:
            pass
        try:
            self._drain_id = self.after(30, self._drain_ui)
        except tk.TclError:
            self._drain_id = None

    def _restyle_nav(self):
        for k, w in self.nav_btns.items():
            if k.endswith("_bar"):
                continue
            w.config(fg=ACC if getattr(self, "_page", "") == k else DIM,
                     bg=PANEL2 if getattr(self, "_page", "") == k else PANEL)
        for k, w in self.nav_btns.items():
            if k.endswith("_bar"):
                w.config(bg=ACC if getattr(self, "_page", "") == k else PANEL)

    def show(self, key):
        if key not in self.pages:
            return
        self._page = key
        for k, page in self.pages.items():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.reset_scroll()
        self._restyle_nav()
        # Label paragraf hanya menerima lebar baru saat canvas dikonfigurasi.
        # Tanpa reflow di sini, halaman yang baru dibuka masih memakai
        # wraplength dari halaman sebelumnya dan ikut menaikkan lebar minimal.
        self._reflow_wrapped()

    # ---- gulir konten ----
    def _on_host_configure(self, _ev=None):
        self.cv.configure(scrollregion=self.cv.bbox("all"))

    def _on_canvas_configure(self, ev):
        self.cv.itemconfig(self._host_id, width=ev.width)
        self._reflow_wrapped()

    def _on_scrollbar(self, first, last):
        """Sembunyikan scrollbar kalau isi halaman muat di jendela."""
        self.sb.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.sb.pack_forget()
        else:
            self.sb.pack(side="right", fill="y", padx=(6, 0))

    def _on_wheel(self, ev):
        # Hanya menggulir kalau halaman memang lebih tinggi dari jendela, dan
        # jangan curi roda mouse dari listbox/combobox yang sedang dipakai.
        if not self.sb.winfo_ismapped():
            return
        w = self.winfo_containing(ev.x_root, ev.y_root)
        while w is not None and w is not self:
            if isinstance(w, (tk.Listbox, tk.Text)):
                return
            w = getattr(w, "master", None)
        self.cv.yview_scroll(-1 if ev.delta > 0 else 1, "units")

    def reset_scroll(self):
        self.cv.yview_moveto(0.0)

    def page(self, key, title, sub):
        p = tk.Frame(self.host, bg=BG)
        tk.Label(p, text=title, bg=BG, fg=TXT, font=f(19, True)).pack(anchor="w")
        tk.Label(p, text=sub, bg=BG, fg=DIM, font=f(9)).pack(anchor="w", pady=(2, 16))
        self.pages[key] = p
        return p

    def say(self, msg, color=DIM):
        self.status.config(text=msg, fg=color)
        if self._status_after:
            self.after_cancel(self._status_after)
        self._status_after = self.after(6000, lambda: self.status.config(text="", fg=DIM))

    # ---- label pembungkus teks yang mengikuti lebar jendela ----
    def wrap(self, label, pad=72, minimum=240):
        """Bungkus teks label sesuai lebar konten, bukan angka mati.

        Semua label penjelasan dulu memakai wraplength tetap (760, 800, 820).
        Angka mati itu ikut menentukan lebar MINIMUM halaman: halaman Ringkasan
        meminta 831 px dan halaman Macro 1602 px padahal jendela hanya 758,
        sehingga isinya terdorong keluar dan hanya sebagian yang terlihat.

        `pad` harus lebih besar dari total padding kartu + scrollbar, karena
        label adalah bagian dari lebar yang diminta halaman: kalau pas-pasan,
        halaman tetap beberapa piksel lebih lebar dari canvas.
        """
        def _apply(ev=None):
            w = ev.width if ev is not None and ev.width > 1 else self.cv.winfo_width()
            label.config(wraplength=max(minimum, int(w) - pad))
        label._wrap_apply = _apply
        self._wrapped.append(label)
        _apply()
        return label

    def _reflow_wrapped(self, _ev=None):
        for lbl in list(self._wrapped):
            try:
                lbl._wrap_apply()
            except tk.TclError:
                self._wrapped.remove(lbl)

    # ================= draf & terapkan (Fase 1) =================
    def _build_dirty_bar(self):
        """Bilah tetap di bawah konten: perubahan yang belum masuk ke mouse.

        Latar PANEL + garis atas supaya jelas ini bilah tetap aplikasi, bukan
        bagian dari kartu halaman yang sedang digulir di atasnya.
        """
        outer = tk.Frame(self.main, bg=PANEL, highlightbackground=LINE,
                         highlightthickness=1)
        outer.pack(side="bottom", fill="x", padx=18, pady=(6, 0))
        self.dirty_bar = outer
        bar = tk.Frame(outer, bg=PANEL)
        bar.pack(fill="x", padx=14, pady=(10, 8))

        # Baris 1: undo/redo (kiri) + tiga tombol draf (kanan). Tombol undo
        # TIDAK berbagi baris dengan judul perubahan — judul yang panjang
        # menghabiskan ruang pack dan tombol undo terjepit sampai tak terbaca.
        row1 = tk.Frame(bar, bg=PANEL)
        row1.pack(fill="x")

        self.btn_apply = btn(row1, "Terapkan ke mouse", self.apply_draft, "primary")
        self.btn_revert = btn(row1, "Batal", self.discard_draft, "ghost")
        self.btn_session = btn(row1, "Kembalikan ke saat dibuka", self.revert_to_session, "quiet")
        # urutan kanan→kiri: Terapkan paling kanan (paling terlihat), lalu Batal,
        # lalu "kembalikan" yang paling jarang dipakai. Tombol "kembalikan"
        # memakai gaya "quiet" supaya tidak bersaing dengan Terapkan.
        self.btn_session.pack(side="right", padx=(6, 0))
        self.btn_revert.pack(side="right", padx=6)
        self.btn_apply.pack(side="right", padx=(6, 0))

        # Fase 2: undo / redo, dengan nama bagian yang akan dibatalkan
        self.btn_undo = btn(row1, "↶ Urungkan", self.undo, "ghost")
        self.btn_redo = btn(row1, "↷ Ulangi", self.redo, "ghost")
        self.btn_undo.pack(side="left")
        self.btn_redo.pack(side="left", padx=6)
        self.lbl_hist = tk.Label(row1, text="", bg=PANEL, fg=DIM, font=f(8), anchor="w",
                                 justify="left")
        self.lbl_hist.pack(side="left", padx=(10, 6))

        # Baris 2: judul jumlah perubahan (boleh panjang, satu baris penuh)
        self.dirty_title = tk.Label(bar, text="", bg=PANEL, fg=DIM, font=f(9, True),
                                    anchor="w", justify="left", wraplength=860)
        self.dirty_title.pack(fill="x", pady=(8, 0))

        # Baris 3: rincian perubahan
        self.dirty_list = tk.Label(bar, text="", bg=PANEL, fg=DIM, font=f(8),
                                   anchor="w", justify="left", wraplength=860)
        self.dirty_list.pack(fill="x", pady=(2, 0))

        # wraplength tetap 860 membuat teks melebar keluar jendela saat jendela
        # diperkecil. Ikuti lebar bilah yang sebenarnya.
        def _reflow(ev):
            self.dirty_title.config(wraplength=max(240, ev.width - 8))
            self.dirty_list.config(wraplength=max(240, ev.width - 8))
        bar.bind("<Configure>", _reflow)

    def _set_base_from_mouse(self, as_session: bool = False):
        """Ambil keadaan mouse sebagai acuan, lalu segarkan seluruh widget."""
        if not self.mouse:
            return
        self.base = dr.Draft.from_device(self.mouse)
        if as_session:
            self.session = self.base.copy()
        self.draft = self.base.copy()
        # acuan draf berubah: riwayat lama tidak lagi berarti
        self.history.rebase(self.draft)
        self.preset_key = ps.detect(self.draft).key if ps.detect(self.draft) else ""
        self.paint()

    def _mark_dirty(self):
        """Dipanggil setiap kali widget mengubah draf."""
        self.history.record(self.draft)
        self.refresh_dirty()
        self.paint_summary()
        self.paint_summary_controls()
        self.draw_preview()
        self.refresh_macro_trigger_note()
        self.refresh_preset_marks()

    def refresh_dirty(self):
        if not hasattr(self, "dirty_title"):
            return
        self._refresh_undo_buttons()
        secs = self.draft.sections(self.base)
        if not secs:
            self.dirty_title.config(text="Belum ada perubahan. Ubah sesuatu dulu, lalu tombol "
                                         "Terapkan ke mouse menyala.",
                                    fg=DIM)
            self.dirty_list.config(text="")
            for b in (self.btn_apply, self.btn_revert, self.btn_session):
                set_btn_enabled(b, False)
            return
        names = " · ".join(dr.SECTION_LABEL.get(s, s) for s in secs)
        self.dirty_title.config(text=f"{len(self.draft.lines(self.base))} perubahan belum disimpan: {names}",
                                fg=WARN)
        lines = self.draft.lines(self.base)
        shown = lines[:4]
        more = len(lines) - len(shown)
        text = "\n".join("• " + _short(x) for x in shown)
        if more > 0:
            text += f"\n• … dan {more} perubahan lain"
        self.dirty_list.config(text=text)
        for b in (self.btn_apply, self.btn_revert):
            set_btn_enabled(b, True)
        set_btn_enabled(self.btn_session,
                        self.session.is_dirty(self.base) or self.draft.is_dirty(self.base))

    def discard_draft(self):
        """Batalkan semua suntingan, kembali ke isi mouse."""
        if not self.draft.is_dirty(self.base):
            return
        self.draft = self.base.copy()
        self.history.rebase(self.draft)
        self.paint()
        self.say("Perubahan dibatalkan — layar kembali sama dengan isi mouse.", DIM)

    # ---- Fase 2: undo / redo ----
    def _refresh_undo_buttons(self):
        if not hasattr(self, "btn_undo"):
            return
        h = self.history
        set_btn_enabled(self.btn_undo, h.can_undo())
        set_btn_enabled(self.btn_redo, h.can_redo())
        bits = []
        if h.can_undo():
            bits.append(f"akan dibatalkan: {h.undo_label()}")
        if h.can_redo():
            bits.append(f"bisa diulang: {h.redo_label()}")
        self.lbl_hist.config(text="  ·  ".join(bits))

    def undo(self):
        """Batalkan perubahan terakhir di draf. Mouse tidak disentuh."""
        ok, label = self.history.undo(self.draft)
        if not ok:
            self.say("Tidak ada yang bisa diurungkan.", DIM)
            return
        self.paint()
        self.say(f"Diurungkan: {label}. Mouse belum berubah — tekan Terapkan untuk mengirim.",
                 DIM)

    def redo(self):
        ok, label = self.history.redo(self.draft)
        if not ok:
            self.say("Tidak ada yang bisa diulang.", DIM)
            return
        self.paint()
        self.say(f"Diulang: {label}. Mouse belum berubah — tekan Terapkan untuk mengirim.",
                 DIM)

    def revert_to_session(self):
        """Kembalikan draf ke keadaan saat aplikasi dibuka (belum diterapkan)."""
        if not self.session.is_dirty(self.base) and not self.draft.is_dirty(self.base):
            return
        if not messagebox.askyesno(
                APP,
                "Kembalikan layar ke keadaan saat aplikasi dibuka?\n\n"
                "Mouse belum diubah; yang dikembalikan hanya draf di layar. "
                "Setelah itu tekan Terapkan ke mouse kalau ingin mouse ikut kembali."):
            return
        self.draft = self.session.copy()
        self.history.rebase(self.draft)
        self.paint()
        note = ("Draf kembali ke keadaan saat dibuka."
                if not self.draft.is_dirty(self.base)
                else "Draf kembali ke keadaan saat dibuka; masih ada "
                     f"{len(self.draft.lines(self.base))} perubahan yang belum diterapkan.")
        self.say(note, DIM)

    def apply_draft(self):
        """Tulis draf ke mouse: satu-satunya jalur tulis dari UI."""
        if not self.require():
            return
        if self._busy:
            self.say("Masih memproses perintah sebelumnya…", WARN)
            return
        need = self.draft.sections(self.base)
        if not need:
            self.say("Tidak ada perubahan untuk diterapkan.", DIM)
            return
        lines = self.draft.lines(self.base)
        if not messagebox.askyesno(
                APP,
                "Terapkan perubahan ini ke mouse?\n\n" + "\n".join("• " + x for x in lines[:10])
                + (f"\n• … dan {len(lines) - 10} lagi" if len(lines) > 10 else "")
                + "\n\nSedang di tengah permainan? Setelan baru langsung berlaku."):
            return
        snap = self.draft.copy()
        changes = snap.config_changes(self.base)

        # Validasi SEMUA mapping tombol sebelum satu byte pun ditulis. Urutan
        # tulis menaruh macro di depan, jadi mapping yang rusak akan membuat
        # isi slot terlanjur ditulis lalu proses gagal di tengah — draf ditarik
        # ulang dan macro pengguna kelihatan hilang.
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
            self.say("Dibatalkan: ada mapping tombol yang tidak valid.", BAD)
            return

        # Pengaman terakhir: jalur tulis tidak boleh mengirim mapping tanpa klik
        # kiri sama sekali. Kiri sendiri boleh dipindah/dipakai macro, asal masih
        # ada tombol yang berfungsi sebagai klik kiri.
        if snap.buttons_changed(self.base):
            if not any(b[0] == 1 and b[1] & 1 for b in snap.buttons):
                messagebox.showerror(
                    APP,
                    "Dibatalkan: tidak ada satu tombol pun yang berfungsi sebagai klik kiri.\n\n"
                    "Kalau mapping itu dikirim, mouse tidak punya tombol klik dan "
                    "tidak bisa dipakai untuk memperbaikinya.\n\n"
                    "Pasang dulu “Kiri — klik kiri” di salah satu tombol (mis. Maju), "
                    "baru tombol Kiri boleh dipakai untuk macro.")
                self.say("Dibatalkan: harus ada minimal satu tombol klik kiri.", BAD)
                return

        def work():
            wrote = []
            # 0) Baca ulang keadaan yang bisa berubah DI LUAR aplikasi sebelum
            #    menulis. Tombol DPI di badan mouse memindahkan tingkat aktif
            #    tanpa selalu melapor (firmware 1.0.13 hanya melaporkan baterai
            #    secara rutin), dan `base` yang basi akan menulis balik tingkat
            #    lama — pointer kembali ke DPI sebelumnya tanpa disentuh.
            #    Hanya cur_dpi/max_dpi yang ditarik: field lain sengaja tidak,
            #    supaya penulisan tidak menimpa setelan dengan nilai yang
            #    kebetulan terbaca saat perangkat sedang sibuk.
            fresh = None
            cur_before = self.base.cur_dpi
            # Apakah PENGGUNA memindahkan tingkat aktif (bukan mouse)? Itu satu-
            # satunya alasan sah untuk menulis cur_dpi.
            user_moved_cur = snap.cur_dpi != cur_before
            try:
                fresh = self.mouse.read_config()
            except Exception as exc:  # noqa: BLE001
                irislog.log(f"baca ulang sebelum terapkan gagal: {exc}")
            if fresh is not None:
                if fresh.max_dpi != self.base.max_dpi:
                    irislog.log(f"max_dpi di mouse {fresh.max_dpi} != base "
                                f"{self.base.max_dpi}; base disesuaikan")
                    self.base.max_dpi = fresh.max_dpi
                if fresh.cur_dpi != self.base.cur_dpi:
                    irislog.log(f"cur_dpi di mouse {fresh.cur_dpi} != base "
                                f"{self.base.cur_dpi}; memakai nilai mouse")
                    self.base.cur_dpi = fresh.cur_dpi
            # Tanpa perubahan dari pengguna, cur_dpi TIDAK pernah ditulis:
            # kalau mouse sudah pindah sendiri, menulis nilai lama berarti
            # mengembalikan pointer ke DPI yang tidak dipilih siapa pun.
            if user_moved_cur:
                changes["cur_dpi"] = snap.cur_dpi
            else:
                changes.pop("cur_dpi", None)

            # 1) isi macro dulu: mapping tombol menunjuk slot, jadi slot harus
            #    sudah berisi sebelum tombolnya dipetakan.
            for slot, m in sorted(snap.pending_macros.items()):
                mc.write_macro(self.mouse, m)
                wrote.append(f"macro slot {slot}")
            # 2) jumlah tingkat DPI masuk ke konfigurasi, jadi set sebelum DPI
            if snap.max_dpi != self.base.max_dpi:
                changes["max_dpi"] = snap.max_dpi
            # 3) cur_dpi sudah diputuskan di langkah 0 — sengaja tidak dihitung
            #    ulang di sini, karena base sudah disegarkan dari mouse dan
            #    membandingkan lagi akan menulis balik nilai lama.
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
            irislog.log("terapkan: " + (", ".join(wrote) or "tidak ada") +
                        f" ({len(lines)} perubahan)")
            self._set_base_from_mouse()
            self.say("Diterapkan ke mouse: " + (", ".join(wrote) or "tidak ada"), OK)

        def err(exc):
            self._busy = False
            irislog.log(f"terapkan GAGAL: {exc}")
            self.say(f"Gagal menerapkan: {exc}", BAD)
            # sebagian mungkin sudah masuk; tarik ulang supaya draf jujur
            self.reload(silent=True)

        self._busy = True
        self.say("Menerapkan ke mouse…")
        bg_call(self, work, done, err)

    def paint_summary(self):
        """Panel 'belum disimpan' di halaman Ringkasan."""
        if not hasattr(self, "sum_draft"):
            return
        lines = self.draft.lines(self.base)
        if not lines:
            self.sum_draft.config(
                text="Layar sama dengan isi mouse. Ubah apa pun lewat halaman di kiri "
                     "atau panel cepat di atas — perubahan baru dikirim saat kamu menekan "
                     "Terapkan ke mouse.", fg=DIM)
            return
        self.sum_draft.config(text="\n".join("• " + x for x in lines), fg=WARN)

    # ================= Fase 2: preset =================
    def _build_preset_block(self, p):
        card = Card(p, "Preset cepat")
        card.pack(fill="x")
        tk.Label(card.inner,
                 text="Satu klik mengisi DPI, performa, dan lampu sekaligus. Tombol tidak "
                      "pernah diubah preset, jadi klik kiri tetap aman. Semua masuk draf dulu.",
                 bg=PANEL, fg=DIM, font=f(8), wraplength=760,
                 justify="left").pack(anchor="w", pady=(0, 10))

        row = tk.Frame(card.inner, bg=PANEL)
        row.pack(fill="x")
        self.preset_btns: dict[str, tk.Button] = {}
        self.preset_marks: dict[str, tk.Label] = {}
        for pre in ps.PRESETS:
            col = tk.Frame(row, bg=PANEL)
            col.pack(side="left", fill="x", expand=True, padx=(0, 8))
            b = btn(col, pre.name, lambda k=pre.key: self.apply_preset(k), "ghost")
            b.pack(fill="x")
            # wraplength 160 dulu menetapkan lebar minimum tiap tile, sehingga
            # empat tile + jarak = 672 px dan Ringkasan jadi lebih lebar dari
            # jendela minimum. 130 px cukup untuk 2-3 kata per baris.
            tk.Label(col, text=pre.tagline, bg=PANEL, fg=DIM, font=f(8),
                     wraplength=130, justify="left").pack(anchor="w", pady=(4, 0))
            mark = tk.Label(col, text="", bg=PANEL, fg=DIM, font=f(8, True))
            mark.pack(anchor="w")
            self.preset_btns[pre.key] = b
            self.preset_marks[pre.key] = mark

        self.preset_note = tk.Label(card.inner, text="", bg=PANEL, fg=DIM, font=f(8),
                                    wraplength=800, justify="left")
        self.preset_note.pack(fill="x", pady=(10, 0))

    def preview_preset(self, key: str):
        """Tampilkan isi preset tanpa menerapkannya."""
        pre = ps.BY_KEY.get(key)
        if not pre:
            return
        self.preset_note.config(
            text=f"Preset {pre.name}: " + " · ".join(pre.detail_lines())
                 + "  (tombol tidak diubah)", fg=DIM)

    def apply_preset(self, key: str):
        """Isi draf dari preset. Tidak menyentuh mouse, tidak menyentuh tombol."""
        pre = ps.BY_KEY.get(key)
        if not pre:
            return
        detail = "\n".join("• " + x for x in pre.detail_lines())
        ramp = " → ".join(str(x) for x in pre.dpi)
        if not messagebox.askyesno(
                APP,
                f"Pakai preset {pre.name}?\n\n{detail}\n\nDPI: {ramp}\n\n"
                "Yang berubah hanya draf di layar: DPI, performa, dan lampu. "
                "Pemetaan tombol dan isi macro tidak disentuh.\n\n"
                "Mouse baru berubah setelah kamu menekan Terapkan ke mouse."):
            return
        changed = ps.apply_to_draft(self.draft, pre)
        self.preset_key = key
        self.history.record(self.draft)
        self.paint()
        head = (f"Preset {pre.name} dimuat ke draf "
                f"({len(changed)} perubahan). Mouse belum berubah — tekan Terapkan ke mouse.")
        self.say(head, WARN)
        self.preset_note.config(text=head, fg=WARN)

    def refresh_preset_marks(self):
        """Tandai preset yang sama persis dengan draf sekarang, dan yang cocok sekali klik."""
        if not hasattr(self, "preset_marks"):
            return
        found = ps.detect(self.draft)
        for key, mark in self.preset_marks.items():
            if found and found.key == key:
                mark.config(text="● sedang dipakai", fg=OK)
            else:
                mark.config(text="", fg=DIM)

    # ================= halaman: ringkasan =================
    def _build_home(self):
        p = self.page("home", "Ringkasan", "Status perangkat, dan kendali cepat untuk setelan yang sering diubah.")
        grid = tk.Frame(p, bg=BG)
        grid.pack(fill="x")

        self.card_batt = Card(grid)
        self.card_batt.pack(side="left", fill="both", expand=True, padx=(0, 10))
        tk.Label(self.card_batt.inner, text="BATERAI", bg=PANEL, fg=DIM, font=f(8, True)).pack(anchor="w")
        self.batt_lbl = tk.Label(self.card_batt.inner, text="—", bg=PANEL, fg=TXT, font=f(30, True))
        self.batt_lbl.pack(anchor="w", pady=(2, 6))
        self.batt_bar = tk.Canvas(self.card_batt.inner, height=6, bg=PANEL, highlightthickness=0)
        self.batt_bar.pack(fill="x")
        self.batt_note = tk.Label(self.card_batt.inner, text="", bg=PANEL, fg=DIM, font=f(9))
        self.batt_note.pack(anchor="w", pady=(8, 0))

        self.card_info = Card(grid)
        self.card_info.pack(side="left", fill="both", expand=True)
        tk.Label(self.card_info.inner, text="PERANGKAT", bg=PANEL, fg=DIM, font=f(8, True)).pack(anchor="w")
        self.info_rows = {}
        for k in ("Koneksi", "Firmware mouse", "Firmware dongle", "Profil", "Model ID"):
            r = tk.Frame(self.card_info.inner, bg=PANEL)
            r.pack(fill="x", pady=3)
            tk.Label(r, text=k, bg=PANEL, fg=DIM, font=f(9)).pack(side="left")
            v = tk.Label(r, text="—", bg=PANEL, fg=TXT, font=f(9, True))
            v.pack(side="right")
            self.info_rows[k] = v

        tk.Frame(p, bg=BG, height=12).pack()
        self._build_preset_block(p)

        tk.Frame(p, bg=BG, height=12).pack()
        quick = Card(p, "Kendali cepat")
        quick.pack(fill="x")
        q = quick.inner
        row1 = tk.Frame(q, bg=PANEL)
        row1.pack(fill="x", pady=2)
        tk.Label(row1, text="Tingkat DPI aktif", bg=PANEL, fg=DIM, font=f(9), width=18,
                 anchor="w").pack(side="left")
        self.q_level = ttk.Combobox(row1, state="readonly", width=22)
        self.q_level.pack(side="left")
        self.q_level.bind("<<ComboboxSelected>>", lambda e: self.home_pick_level())

        tk.Label(row1, text="Polling", bg=PANEL, fg=DIM, font=f(9)).pack(side="left", padx=(20, 6))
        self.q_rate = ttk.Combobox(row1, state="readonly", width=10,
                                   values=[r for r in dr.RATE_LABEL.values()])
        self.q_rate.pack(side="left")
        self.q_rate.bind("<<ComboboxSelected>>", lambda e: self.home_pick_rate())

        row2 = tk.Frame(q, bg=PANEL)
        row2.pack(fill="x", pady=(8, 2))
        tk.Label(row2, text="LOD", bg=PANEL, fg=DIM, font=f(9), width=18,
                 anchor="w").pack(side="left")
        self.q_lod = ttk.Combobox(row2, state="readonly", width=10, values=["1 mm", "2 mm"])
        self.q_lod.pack(side="left")
        self.q_lod.bind("<<ComboboxSelected>>", lambda e: self.home_pick_lod())

        tk.Label(row2, text="Lampu", bg=PANEL, fg=DIM, font=f(9)).pack(side="left", padx=(20, 6))
        self.q_effect = ttk.Combobox(row2, state="readonly", width=14,
                                     values=list(ih.RGB_EFFECTS.values()))
        self.q_effect.pack(side="left")
        self.q_effect.bind("<<ComboboxSelected>>", lambda e: self.home_pick_effect())

        self.q_note = tk.Label(q, text="", bg=PANEL, fg=DIM, font=f(8), anchor="w",
                               justify="left", wraplength=660)
        self.q_note.pack(fill="x", pady=(8, 0))

        tk.Frame(p, bg=BG, height=12).pack()
        card = Card(p)
        card.pack(fill="both", expand=True)
        tk.Label(card.inner, text="BELUM DISIMPAN KE MOUSE", bg=PANEL, fg=DIM,
                 font=f(8, True)).pack(anchor="w", pady=(0, 8))
        self.sum_draft = tk.Label(card.inner, text="", bg=PANEL, fg=DIM, font=f(9),
                                  justify="left", anchor="w", wraplength=820)
        self.sum_draft.pack(fill="x")

        row = tk.Frame(p, bg=BG)
        row.pack(fill="x", pady=(12, 0))
        btn(row, "Muat ulang dari mouse", self.reload, "ghost").pack(side="left")
        btn(row, "Reset pabrik…", self.factory_reset, "danger").pack(side="left", padx=8)

    def home_pick_level(self):
        idx = self.q_level.current()
        if idx < 0:
            return
        if idx >= self.draft.max_dpi:
            self.say(f"Tingkat {idx + 1} di luar jumlah tingkat aktif "
                     f"({self.draft.max_dpi}).", WARN)
            self.paint_summary_controls()
            return
        self.draft.cur_dpi = idx
        self._mark_dirty()

    def home_pick_rate(self):
        v = dr.RATE_VALUE.get(self.q_rate.get())
        if v:
            self.draft.config["rate_wireless"] = v
            self._mark_dirty()

    def home_pick_lod(self):
        self.draft.config["lod"] = 1 if self.q_lod.get().startswith("1") else 2
        self._mark_dirty()

    def home_pick_effect(self):
        label = self.q_effect.get()
        eff = 0 if label == "Mati" else ih.RGB_EFFECTS_INV.get(label, 1)
        cur = self.draft.rgb or (1, 128, 3)
        self.draft.rgb = (eff, cur[1], cur[2])
        self._mark_dirty()

    def paint_summary_controls(self):
        if not hasattr(self, "q_level"):
            return
        d = self.draft
        n = max(1, min(6, d.max_dpi))
        self.q_level.config(values=[f"{i + 1}. {d.dpi[i].dpi} DPI"
                                    for i in range(min(n, len(d.dpi)))])
        cur = min(d.cur_dpi, max(0, len(d.dpi) - 1))
        self.q_level.current(cur)
        self.q_rate.set(dr.RATE_LABEL.get(d.config.get("rate_wireless"), "—"))
        self.q_lod.set("1 mm" if d.config.get("lod") == 1 else "2 mm")
        if d.rgb:
            self.q_effect.set(ih.RGB_EFFECTS.get(d.rgb[0], "Konstan"))
            self.q_note.config(text="Nilai lampu dari aplikasi ini. Mouse tidak bisa "
                                    "membaca balik state lampunya.")
        else:
            self.q_effect.set("Konstan")
            self.q_note.config(text="Status lampu tidak bisa dibaca dari mouse — "
                                    "pilihan di sini baru menjadi kenyataan setelah Terapkan.")

    # ================= halaman: DPI =================
    def _build_dpi(self):
        p = self.page("dpi", "DPI", "6 tingkat DPI, masing-masing dengan warna indikator sendiri. "
                                    "Perubahan baru masuk ke mouse lewat Terapkan.")
        card = Card(p)
        card.pack(fill="x")
        top = tk.Frame(card.inner, bg=PANEL)
        top.pack(fill="x", pady=(0, 10))
        tk.Label(top, text="Jumlah tingkat aktif", bg=PANEL, fg=DIM, font=f(9)).pack(side="left")
        self.cb_dpi_count = ttk.Combobox(top, values=[str(i) for i in range(1, 7)],
                                        state="readonly", width=4)
        self.cb_dpi_count.pack(side="right")
        self.cb_dpi_count.bind("<<ComboboxSelected>>", lambda e: self.on_dpi_count())

        self.dpi_host = tk.Frame(card.inner, bg=PANEL)
        self.dpi_host.pack(fill="x")

        for i in range(6):
            r = tk.Frame(self.dpi_host, bg=PANEL)
            r.pack(fill="x", pady=2)
            sw = tk.Canvas(r, width=18, height=18, bg=PANEL, highlightthickness=0, cursor="hand2")
            sw.pack(side="left", padx=(0, 10))
            sw.create_oval(2, 2, 16, 16, fill="#ffffff", outline=LINE, width=2, tags="c")
            sw.bind("<Button-1>", lambda e, idx=i: self.pick_color(idx))
            lbl = tk.Label(r, text=f"Tingkat {i+1}", bg=PANEL, fg=DIM, font=f(9), width=9, anchor="w")
            lbl.pack(side="left")
            # show_value=False: kotak angka di kanan sudah menampilkan nilai yang
            # sama, jadi tidak perlu label kedua di atas slider.
            s = Slider(r, "", ih.DPI_MIN, ih.DPI_MAX, 800, step=50,
                       on_change=lambda v, idx=i: self.on_dpi(idx, v), show_value=False)
            s.pack(side="left", fill="x", expand=True, padx=(0, 10))
            ent = tk.Entry(r, width=7, bg=PANEL2, fg=TXT, insertbackground=TXT, relief="flat",
                           font=f(9, True), justify="right", highlightthickness=1,
                           highlightbackground=LINE)
            ent.pack(side="left", ipady=4)
            ent.bind("<Return>", lambda e, idx=i, w=ent: self.dpi_entry(idx, w))
            ent.bind("<FocusOut>", lambda e, idx=i, w=ent: self.dpi_entry(idx, w))
            self.dpi_sliders.append(s)
            self.dpi_colors.append("#ffffff")
            s._entry = ent
            s._sw = sw

        tk.Label(p, text="Urutan tingkat dipakai tombol DPI di mouse. Warna tiap tingkat "
                         "menjadi warna LED saat tingkat itu aktif.",
                 bg=BG, fg=DIM, font=f(8), wraplength=760, justify="left").pack(anchor="w", pady=(8, 0))

    def on_dpi_count(self):
        try:
            n = int(self.cb_dpi_count.get())
        except (TypeError, ValueError):
            return
        self.draft.max_dpi = max(1, min(6, n))
        if self.draft.cur_dpi >= self.draft.max_dpi:
            self.draft.cur_dpi = self.draft.max_dpi - 1
        for i, s in enumerate(self.dpi_sliders):
            s.set_dim(i >= self.draft.max_dpi)
        self._mark_dirty()

    def pick_color(self, idx):
        if idx >= self.draft.max_dpi:
            self.say(f"Tingkat {idx + 1} tidak aktif (jumlah tingkat: {self.draft.max_dpi}).", WARN)
            return
        rgb, hexv = colorchooser.askcolor(color=self.dpi_colors[idx], title=f"Warna tingkat {idx+1}")
        if not hexv:
            return
        self.dpi_colors[idx] = hexv
        c = self.dpi_sliders[idx]._sw
        c.itemconfig("c", fill=hexv)
        if idx < len(self.draft.dpi):
            hx = hexv.lstrip("#")
            self.draft.dpi[idx].rgb = tuple(int(hx[j:j + 2], 16) for j in (0, 2, 4))
        self._mark_dirty()

    def on_dpi(self, idx, v):
        s = self.dpi_sliders[idx]
        s._entry.delete(0, "end")
        s._entry.insert(0, str(v))
        if idx < len(self.draft.dpi):
            self.draft.dpi[idx].dpi = int(v)
        self._mark_dirty()

    def dpi_entry(self, idx, w):
        try:
            v = int(float(w.get()))
        except Exception:
            w.delete(0, "end")
            w.insert(0, str(self.dpi_sliders[idx].get()))
            return
        v = max(ih.DPI_MIN, min(ih.DPI_MAX, int(round(v / ih.DPI_STEP)) * ih.DPI_STEP))
        self.dpi_sliders[idx].set(v)
        w.delete(0, "end")
        w.insert(0, str(v))
        if idx < len(self.draft.dpi):
            self.draft.dpi[idx].dpi = v
        self._mark_dirty()

    # ================= halaman: tombol =================
    def _build_keys(self):
        p = self.page("keys", "Tombol",
                      "Pemetaan ulang 6 tombol. Satu-satunya tempat mapping tombol "
                      "diubah — halaman Macro memakai hasilnya.")
        card = Card(p)
        card.pack(fill="x")
        self.key_host = tk.Frame(card.inner, bg=PANEL)
        self.key_host.pack(fill="x")
        self.key_widgets = []
        hdr = tk.Frame(self.key_host, bg=PANEL)
        hdr.pack(fill="x", pady=(0, 4))
        tk.Label(hdr, text="TOMBOL", bg=PANEL, fg=DIM, font=f(8, True), width=17, anchor="w").pack(side="left")
        tk.Label(hdr, text="FUNGSI BARU", bg=PANEL, fg=DIM, font=f(8, True), width=16, anchor="w").pack(side="left")
        tk.Label(hdr, text="FUNGSI DI MOUSE (SEKARANG → DRAF)", bg=PANEL, fg=DIM, font=f(8, True),
                 anchor="w").pack(side="left")

        for i, name in enumerate(ih.BUTTON_NAMES):
            num, bname, func, _warn = ih.BUTTON_INFO[i]
            r = tk.Frame(self.key_host, bg=PANEL)
            r.pack(fill="x", pady=3)
            box = tk.Frame(r, bg=PANEL)
            box.pack(side="left")
            tk.Label(box, text=f"{num+1}. {bname}", bg=PANEL, width=16,
                     fg=BAD if num == 0 else TXT, font=f(10), anchor="w").pack(anchor="w")
            tk.Label(box, text=func, bg=PANEL, fg=DIM, font=f(8), width=34,
                     anchor="w").pack(anchor="w")
            vals = ["(tanpa perubahan)"] + [ih.MOUSE_FN_LABEL[c] for c, _, _ in ih.MOUSE_FN_INFO] \
                   + ["Macro (pilih di halaman Macro)", "Nonaktif"]
            t = ttk.Combobox(r, values=vals, state="readonly", width=26)
            t.pack(side="left", padx=(0, 10))
            t.bind("<<ComboboxSelected>>", lambda e, idx=i: self.on_key_pick(idx))
            cur = tk.Label(r, text="—", bg=PANEL, fg=DIM, font=f(9), anchor="w")
            cur.pack(side="left", fill="x", expand=True)
            self.key_widgets.append((t, cur))

        note = tk.Label(p, text="“Nonaktif” mematikan tombol itu. Aturan yang dijaga: minimal satu "
                                 "tombol harus tetap berfungsi sebagai klik kiri — kalau semua klik "
                                 "kiri dihilangkan, Terapkan ditolak. Pindahkan dulu klik kiri ke "
                                 "tombol lain (mis. Maju), baru tombol Kiri boleh dipakai macro.",
                        bg=BG, fg=DIM, font=f(8), wraplength=760, justify="left")
        note.pack(anchor="w", pady=(8, 0))

        row = tk.Frame(p, bg=BG)
        row.pack(fill="x", pady=(12, 0))
        btn(row, "Muat ulang dari mouse", self.reload, "ghost").pack(side="left")
        btn(row, "⟲ Pulihkan tombol standar", self.restore_default_buttons, "danger").pack(side="left", padx=8)
        btn(row, "Batalkan perubahan", self.discard_draft, "ghost").pack(side="left")

    def on_key_pick(self, idx):
        combo = self.key_widgets[idx][0]
        label = combo.get()
        if label.startswith("Macro"):
            self.say("Macro dipasang dari halaman Macro (pilih macro, lalu Pasang ke tombol). "
                     "Halaman ini tidak menulis mapping macro sendiri.", DIM)
            self.refresh_key_rows()   # kembalikan combo ke nilai sebenarnya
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
                self.say(f"Pilihan “{label}” tidak dikenali — tidak ada yang diubah.", WARN)
                self.refresh_key_rows()
                return
            self.draft.buttons[idx] = [1, code, 0]
        self.refresh_key_rows()
        self._mark_dirty()

    def restore_default_buttons(self):
        """Kembalikan 6 tombol ke fungsi standar — pemulihan darurat."""
        if not self.require():
            return
        if not messagebox.askyesno(
                APP,
                "Kembalikan semua tombol ke fungsi standar di draf?\n\n"
                "1. Kiri = klik kiri\n2. Tengah = klik tengah\n3. Kanan = klik kanan\n"
                "4. Mundur = Back\n5. Maju = Forward\n6. Tombol DPI = ganti DPI\n\n"
                "Macro yang menempel di tombol akan dilepas. Perubahan baru benar-benar "
                "masuk ke mouse setelah kamu menekan Terapkan ke mouse.",
                icon="warning"):
            return
        self.draft.buttons = [[1, 1, 0], [1, 4, 0], [1, 2, 0], [1, 8, 0], [1, 16, 0], [2, 1, 0]]
        self.draft.pending_macros.clear()
        self.refresh_key_rows()
        self.refresh_macro_trigger_note()
        self._mark_dirty()
        self.say("Tombol dikembalikan ke standar di draf — tekan Terapkan ke mouse.", WARN)

    def refresh_key_rows(self):
        """Isi kolom 'fungsi sekarang' dan pilihan combobox dari draf."""
        d = self.draft
        for i, (combo, cur) in enumerate(self.key_widgets):
            now_b = list(self.base.buttons[i]) if i < len(self.base.buttons) else [0, 0, 0]
            new_b = list(d.buttons[i]) if i < len(d.buttons) else now_b
            changed = now_b != new_b
            now_txt = dr.describe_button(now_b)
            new_txt = dr.describe_button(new_b)
            if changed:
                cur.config(text=f"{now_txt}  →  {new_txt}", fg=WARN)
            else:
                cur.config(text=now_txt, fg=TXT)
            # pilih nilai combobox yang cocok, atau "(tanpa perubahan)"
            if not changed:
                combo.set("(tanpa perubahan)")
            elif new_b[0] == 0:
                combo.set("Nonaktif")
            elif new_b[0] == 1:
                # label harus sama persis dengan isi dropdown, kalau tidak
                # combobox akan tampak kosong setelah Terapkan/Batal.
                combo.set(ih.MOUSE_FN_LABEL.get(new_b[1], "(tanpa perubahan)"))
            else:
                combo.set("Macro (pilih di halaman Macro)")
            # semua tombol bisa diubah, termasuk Kiri; aturan "harus ada klik
            # kiri" dijaga saat Terapkan, bukan dengan mengunci dropdown
            combo.config(state="readonly")

    # ================= halaman: performa =================
    def _build_perf(self):
        p = self.page("perf", "Performa",
                      "Polling rate, tinggi angkat sensor, dan perilaku daya. "
                      "Semua masuk draf dulu — Terapkan untuk mengirim ke mouse.")
        card = Card(p, "Sensor & polling")
        card.pack(fill="x")
        r1 = tk.Frame(card.inner, bg=PANEL)
        r1.pack(fill="x", pady=4)
        tk.Label(r1, text="Polling rate (wireless)", bg=PANEL, fg=DIM, font=f(9), width=22, anchor="w").pack(side="left")
        self.cb_rate_w = ttk.Combobox(r1, values=[r for r in dr.RATE_LABEL.values()],
                                      state="readonly", width=12)
        self.cb_rate_w.pack(side="left")
        self.cb_rate_w.bind("<<ComboboxSelected>>", lambda e: self.perf_changed("rate_wireless"))

        r2 = tk.Frame(card.inner, bg=PANEL)
        r2.pack(fill="x", pady=4)
        tk.Label(r2, text="Polling rate (kabel)", bg=PANEL, fg=DIM, font=f(9), width=22, anchor="w").pack(side="left")
        self.cb_rate_u = ttk.Combobox(r2, values=[r for r in dr.RATE_LABEL.values()],
                                      state="readonly", width=12)
        self.cb_rate_u.pack(side="left")
        self.cb_rate_u.bind("<<ComboboxSelected>>", lambda e: self.perf_changed("rate_usb"))

        r3 = tk.Frame(card.inner, bg=PANEL)
        r3.pack(fill="x", pady=4)
        tk.Label(r3, text="LOD (lift-off distance)", bg=PANEL, fg=DIM, font=f(9), width=22, anchor="w").pack(side="left")
        self.cb_lod = ttk.Combobox(r3, values=["1 mm", "2 mm"], state="readonly", width=12)
        self.cb_lod.pack(side="left")
        self.cb_lod.bind("<<ComboboxSelected>>", lambda e: self.perf_changed("lod"))

        self.sl_debounce = Slider(card.inner, "Debounce (ms)", 0, 20, 1,
                                  on_change=lambda v: self.perf_changed("debounce", v))
        self.sl_debounce.pack(fill="x", pady=(12, 0))
        self.sl_sleep = Slider(card.inner, "Waktu tidur (menit)", 1, 120, 90,
                               on_change=lambda v: self.perf_changed("sleep", v))
        self.sl_sleep.pack(fill="x")

        card2 = Card(p, "Opsi lanjutan")
        card2.pack(fill="x", pady=(14, 0))
        self.v_motion = tk.BooleanVar()
        self.v_linear = tk.BooleanVar()
        self.v_power = tk.BooleanVar()
        for var, label, key, invert in [
                (self.v_motion, "Motion sync", "motion_sync", False),
                (self.v_linear, "Linear correction", "linear_correction", False),
                (self.v_power, "Sensor power saving", "power_saving", True)]:
            cb = tk.Checkbutton(card2.inner, text=label, variable=var, bg=PANEL, fg=TXT,
                                selectcolor=PANEL2, activebackground=PANEL, activeforeground=TXT,
                                font=f(10), anchor="w", bd=0, highlightthickness=0,
                                command=lambda k=key, s=var, iv=invert: self.perf_changed(k, s, iv))
            cb.pack(fill="x", pady=3)

        row = tk.Frame(p, bg=BG)
        row.pack(fill="x", pady=(16, 0))
        btn(row, "Muat ulang dari mouse", self.reload, "ghost").pack(side="left")
        btn(row, "Batalkan perubahan", self.discard_draft, "ghost").pack(side="left", padx=8)

    def perf_changed(self, key: str, var=None, invert: bool = False):
        """Widget performa -> draf. Tidak ada yang dikirim ke mouse di sini."""
        if self._painting:
            return
        if key in ("rate_wireless", "rate_usb"):
            v = dr.RATE_VALUE.get(self.cb_rate_w.get() if key == "rate_wireless" else self.cb_rate_u.get())
            if v is None:
                return
            self.draft.config[key] = v
        elif key == "lod":
            self.draft.config["lod"] = 1 if self.cb_lod.get().startswith("1") else 2
        elif key in ("debounce", "sleep"):
            self.draft.config[key] = int(var if var is not None else 0)
        else:
            on = bool(var.get()) if var is not None else False
            self.draft.config[key] = (0 if on else 1) if invert else (1 if on else 0)
        self._mark_dirty()

    def load_perf(self):
        c = self.draft.config
        self.cb_rate_w.set(dr.RATE_LABEL.get(c.get("rate_wireless"), "—"))
        self.cb_rate_u.set(dr.RATE_LABEL.get(c.get("rate_usb"), "—"))
        self.cb_lod.set("1 mm" if c.get("lod") == 1 else "2 mm")
        self.sl_debounce.set(int(c.get("debounce") or 0))
        self.sl_sleep.set(max(1, int(c.get("sleep") or 1)))
        self.v_motion.set(bool(c.get("motion_sync")))
        self.v_linear.set(bool(c.get("linear_correction")))
        # UI menampilkan "Sensor power saving" sebagai pilihan positif.
        self.v_power.set(not bool(c.get("power_saving")))

    def save_perf(self):
        """Tidak ada tulis langsung: semua masuk draf lalu Terapkan."""
        self._mark_dirty()


    # ================= halaman: lampu =================
    def _build_rgb(self):
        p = self.page("rgb", "Lampu", "Efek, kecerahan, dan kecepatan LED.")
        card = Card(p)
        card.pack(fill="x")
        r = tk.Frame(card.inner, bg=PANEL)
        r.pack(fill="x", pady=(0, 10))
        tk.Label(r, text="Efek", bg=PANEL, fg=DIM, font=f(9), width=22, anchor="w").pack(side="left")
        self.cb_effect = ttk.Combobox(r, values=["Konstan", "Napas", "Aliran cahaya", "Mati"],
                                      state="readonly", width=16)
        self.cb_effect.pack(side="left")
        self.cb_effect.bind("<<ComboboxSelected>>", lambda e: self.rgb_changed())

        r2 = tk.Frame(card.inner, bg=PANEL)
        r2.pack(fill="x", pady=4)
        tk.Label(r2, text="Kecepatan", bg=PANEL, fg=DIM, font=f(9), width=22, anchor="w").pack(side="left")
        self.cb_speed = ttk.Combobox(r2, values=list(ih.RGB_SPEEDS.keys()), state="readonly", width=16)
        self.cb_speed.pack(side="left")
        self.cb_speed.bind("<<ComboboxSelected>>", lambda e: self.rgb_changed())

        r3 = tk.Frame(card.inner, bg=PANEL)
        r3.pack(fill="x", pady=4)
        tk.Label(r3, text="Kecerahan", bg=PANEL, fg=DIM, font=f(9), width=22, anchor="w").pack(side="left")
        self.cb_bright = ttk.Combobox(r3, values=list(ih.RGB_BRIGHT.keys()), state="readonly", width=16)
        self.cb_bright.pack(side="left")
        self.cb_bright.bind("<<ComboboxSelected>>", lambda e: self.rgb_changed())

        self.rgb_note = tk.Label(card.inner, text="", bg=PANEL, fg=DIM, font=f(8),
                                 wraplength=620, justify="left")
        self.rgb_note.pack(anchor="w", pady=(12, 0))
        tk.Label(card.inner, text="Warna tiap tingkat DPI diatur di halaman DPI.",
                 bg=PANEL, fg=DIM, font=f(8), wraplength=620, justify="left").pack(anchor="w", pady=(4, 0))

        prev = Card(p, "Pratinjau tingkat DPI")
        prev.pack(fill="both", expand=True, pady=(14, 0))
        self.prev_cv = tk.Canvas(prev.inner, bg=PANEL, highlightthickness=0, height=150)
        self.prev_cv.pack(fill="both", expand=True)
        self.prev_cv.bind("<Configure>", lambda e: self.draw_preview())

        row = tk.Frame(p, bg=BG)
        row.pack(fill="x", pady=(16, 0))
        btn(row, "Muat ulang dari mouse", self.reload, "ghost").pack(side="left")
        btn(row, "Batalkan perubahan", self.discard_draft, "ghost").pack(side="left", padx=8)

    def rgb_changed(self):
        if self._painting:
            return
        eff = 0 if self.cb_effect.get() == "Mati" else ih.RGB_EFFECTS_INV.get(self.cb_effect.get(), 1)
        br = ih.RGB_BRIGHT.get(self.cb_bright.get(), 128)
        sp = ih.RGB_SPEEDS.get(self.cb_speed.get(), 3)
        self.draft.rgb = (eff, br, sp)
        self.draw_preview()
        self._mark_dirty()

    def draw_preview(self):
        """Pratinjau memakai draf, jadi terlihat sebelum dikirim ke mouse."""
        c = getattr(self, "prev_cv", None)
        if c is None:
            return
        c.delete("all")
        w = c.winfo_width() or 600
        d = self.draft
        n = len(d.dpi) or 6
        state = d.rgb
        eff = state[0] if state else 1
        slot = min(120, max(56, (w - 20) / n))
        x0 = (w - slot * n) / 2
        for i, s in enumerate(d.dpi):
            x = x0 + i * slot
            active = i == d.cur_dpi
            hx = "#%02x%02x%02x" % tuple(s.rgb)
            if eff == 0:
                hx = "#222833"
            dim = i >= d.max_dpi
            c.create_oval(x + 8, 22, x + slot - 16, 22 + slot - 34,
                          fill=hx, outline=ACC if active else LINE, width=2 if active else 1)
            c.create_text(x + slot / 2, 22 + slot - 22, text=str(s.dpi),
                          fill=TXT if active else DIM, font=f(9, active))
            if active:
                c.create_text(x + slot / 2, 22 + slot - 8, text="AKTIF", fill=ACC, font=f(7, True))
            elif dim:
                c.create_text(x + slot / 2, 22 + slot - 8, text="tidak aktif", fill=DIM, font=f(7))

    def load_rgb(self):
        state = self.draft.rgb
        self._painting = True
        try:
            if state is None:
                # Perangkat tidak bisa ditanya state lampunya; jangan menebak.
                self.cb_effect.set("Konstan")
                self.cb_speed.set("Sedang")
                self.cb_bright.set("Sedang")
                self.rgb_note.config(
                    text="Mouse tidak menyimpan status lampu yang bisa dibaca ulang. "
                         "Nilai di atas adalah pilihan default — Terapkan untuk mengubahnya.")
            else:
                eff, br, sp = state
                self.cb_effect.set(ih.RGB_EFFECTS.get(eff, "Konstan"))
                self.cb_speed.set({1: "Lambat", 3: "Sedang", 5: "Cepat"}.get(sp, "Sedang"))
                self.cb_bright.set({16: "Redup", 128: "Sedang", 255: "Terang"}.get(br, "Sedang"))
                self.rgb_note.config(text="Nilai di bawah adalah pengaturan terakhir yang dikirim aplikasi ini.")
        finally:
            self._painting = False
        self.draw_preview()

    # ================= halaman: macro =================
    def _build_macro(self):
        p = self.page("macro", "Macro",
                      "Rangkaian tombol yang dijalankan mouse sendiri, tanpa aplikasi ini.")

        # Dua kolom ditaruh di dalam satu frame `body`, dan catatan penutup
        # dipack lebih dulu dengan side="bottom". Sebelumnya left/right dipack
        # side="left" langsung di halaman, lalu catatan dipack sesudahnya:
        # karena tidak ada ruang sisa, Tk menjumlahkan lebar catatan (755 px)
        # dengan kedua kolom sehingga halaman meminta 1543 px dan seluruh isi
        # terdorong keluar jendela.
        body = tk.Frame(p, bg=BG)
        body.pack(fill="both", expand=True)

        # Catatan penutup dipack ke halaman lebih dulu dengan side="bottom"
        # supaya mendapat strip sendiri selebar halaman. Kalau dipack setelah
        # dua kolom, Tk menaruhnya di sisa ruang yang lebarnya nol lalu
        # menjumlahkan lebarnya ke lebar halaman (755 px), sehingga halaman
        # meminta 1543 px dan seluruh isi terdorong keluar jendela.
        self.macro_foot = tk.Label(
            p, text="Isi macro disimpan di mouse dan dijalankan mouse sendiri — tetap bekerja "
                    "walau aplikasi ditutup. Mouse tidak bisa membaca balik isi macro, jadi "
                    "daftar di sini sumber kebenarannya. “Pasang” hanya mengubah draf; isi "
                    "slot baru ditulis saat kamu menekan Terapkan ke mouse.",
            bg=BG, fg=DIM, font=f(8), wraplength=740, justify="left", anchor="w")
        self.macro_foot.pack(side="bottom", fill="x", pady=(8, 0))

        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=False, padx=(0, 14))

        lcard = Card(left, "Daftar macro")
        lcard.configure(width=230)
        lcard.pack(fill="both", expand=True)
        lcard.pack_propagate(False)

        self.macro_list = tk.Listbox(lcard.inner, bg=PANEL2, fg=TXT, selectbackground=ACC,
                                     selectforeground="#0b1220", font=f(10), relief="flat",
                                     highlightthickness=0, activestyle="none", exportselection=False)
        self.macro_list.pack(fill="both", expand=True)
        self.macro_list.bind("<<ListboxSelect>>", lambda e: self.on_macro_select())

        lrow = tk.Frame(lcard.inner, bg=PANEL)
        lrow.pack(fill="x", pady=(10, 0))
        btn(lrow, "+ Baru", self.macro_new, "primary").pack(side="left")
        btn(lrow, "Hapus", self.macro_delete, "danger").pack(side="left", padx=6)

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        ecard = Card(right)
        ecard.pack(fill="x")

        r0 = tk.Frame(ecard.inner, bg=PANEL)
        r0.pack(fill="x")
        tk.Label(r0, text="Nama", bg=PANEL, fg=DIM, font=f(9), width=10, anchor="w").pack(side="left")
        self.mc_name = tk.Entry(r0, bg=PANEL2, fg=TXT, insertbackground=TXT, relief="flat",
                                font=f(10), highlightthickness=1, highlightbackground=LINE)
        self.mc_name.pack(side="left", fill="x", expand=True, ipady=4)

        r1 = tk.Frame(ecard.inner, bg=PANEL)
        r1.pack(fill="x", pady=(8, 0))
        tk.Label(r1, text="Slot", bg=PANEL, fg=DIM, font=f(9), width=10, anchor="w").pack(side="left")
        self.mc_slot = ttk.Combobox(r1, values=[str(i) for i in range(1, mc.MAX_SLOTS)],
                                   state="readonly", width=5)
        self.mc_slot.pack(side="left")

        # Pengulangan di baris sendiri: label pilihannya panjang dan menjelaskan
        # akibatnya, jadi kalau dimasukkan ke baris Slot kolom kanan jadi lebih
        # lebar dari jendela minimum (terbukti 756 px > 662 px di uji layout).
        r1b = tk.Frame(ecard.inner, bg=PANEL)
        r1b.pack(fill="x", pady=(8, 0))
        tk.Label(r1b, text="Pengulangan", bg=PANEL, fg=DIM, font=f(9),
                 width=10, anchor="w").pack(side="left")
        # "tahan" (nilai 252) sengaja TIDAK ditawarkan: di perangkat ini macro
        # dengan 252 tidak bereaksi sama sekali saat tombolnya ditekan — bug
        # yang sama juga ada di aplikasi resmi (mode tahan di sana cuma jalan
        # sekali). Label memakai kata kerja supaya tidak menebak artinya.
        self.mc_loop = ttk.Combobox(
            r1b, values=[label for label, _, _ in mc.LOOP_CHOICES],
            state="readonly", width=14)
        self.mc_loop.pack(side="left")
        self.mc_loop.bind("<<ComboboxSelected>>", lambda e: self.update_macro_loop_hint())
        # wraplength 290 sengaja di bawah ambang 300 yang dipakai _register_wraps:
        # label ini pendek dan tidak boleh ikut menentukan lebar minimum halaman.
        self.mc_loop_hint = tk.Label(ecard.inner, text="", bg=PANEL, fg=DIM, font=f(8),
                                     anchor="w", justify="left", wraplength=290)
        self.mc_loop_hint.pack(fill="x", pady=(4, 0))
        self.update_macro_loop_hint()

        r2 = tk.Frame(ecard.inner, bg=PANEL)
        r2.pack(fill="x", pady=(8, 0))
        tk.Label(r2, text="Ketik teks", bg=PANEL, fg=DIM, font=f(9), width=10, anchor="w").pack(side="left")
        self.mc_text = tk.Entry(r2, bg=PANEL2, fg=TXT, insertbackground=TXT, relief="flat",
                                font=f(10), highlightthickness=1, highlightbackground=LINE)
        self.mc_text.pack(side="left", fill="x", expand=True, ipady=4)
        btn(r2, "Isi langkah", self.macro_from_text, "ghost").pack(side="left", padx=(8, 0))

        r3 = tk.Frame(ecard.inner, bg=PANEL)
        r3.pack(fill="x", pady=(8, 0))
        tk.Label(r3, text="Tambah langkah", bg=PANEL, fg=DIM, font=f(9), width=14, anchor="w").pack(side="left")
        self.mc_key = ttk.Combobox(r3, values=sorted(mc.KEY_USAGE) + list(mc.MOUSE_IN_MACRO),
                                   width=14)
        self.mc_key.set("A")
        self.mc_key.pack(side="left")
        tk.Label(r3, text="jeda", bg=PANEL, fg=DIM, font=f(9)).pack(side="left", padx=(10, 4))
        self.mc_delay = tk.Entry(r3, bg=PANEL2, fg=TXT, insertbackground=TXT, relief="flat",
                                 font=f(9), width=6, justify="right", highlightthickness=1,
                                 highlightbackground=LINE)
        self.mc_delay.insert(0, "20")
        self.mc_delay.pack(side="left", ipady=3)
        tk.Label(r3, text="ms", bg=PANEL, fg=DIM, font=f(9)).pack(side="left", padx=(3, 0))

        # Tiga tombol aksi di baris sendiri. Dulu semuanya satu baris dengan
        # combo + jeda, sehingga baris itu butuh 569 px dan memaksa kolom kanan
        # (dan halaman) lebih lebar dari jendela.
        r3b = tk.Frame(ecard.inner, bg=PANEL)
        r3b.pack(fill="x", pady=(6, 0))
        btn(r3b, "↓ tekan", lambda: self.macro_add_step("down"), "ghost").pack(side="left")
        btn(r3b, "↑ lepas", lambda: self.macro_add_step("up"), "ghost").pack(side="left", padx=6)
        btn(r3b, "⏱ jeda", lambda: self.macro_add_step("delay"), "ghost").pack(side="left")

        scard = Card(right, "Langkah")
        scard.pack(fill="both", expand=False, pady=(10, 0))
        self.mc_host = tk.Frame(scard.inner, bg=PANEL)
        self.mc_host.pack(fill="both", expand=True)
        self.mc_steps = tk.Listbox(self.mc_host, bg=PANEL2, fg=TXT, selectbackground=PANEL,
                                   font=f(9), relief="flat", highlightthickness=0, height=5,
                                   activestyle="none", exportselection=False)
        self.mc_steps.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(self.mc_host, command=self.mc_steps.yview, width=10)
        sb.pack(side="left", fill="y")
        self.mc_steps.config(yscrollcommand=sb.set)

        srow = tk.Frame(scard.inner, bg=PANEL)
        srow.pack(fill="x", pady=(8, 0))
        btn(srow, "Hapus langkah", self.macro_del_step, "ghost").pack(side="left")
        btn(srow, "Kosongkan", self.macro_clear_steps, "ghost").pack(side="left", padx=6)
        self.mc_info = tk.Label(srow, text="", bg=PANEL, fg=DIM, font=f(9))
        self.mc_info.pack(side="right")

        tcard = Card(right, "Pasang ke tombol")
        tcard.pack(fill="x", pady=(12, 0))
        trow = tk.Frame(tcard.inner, bg=PANEL)
        trow.pack(fill="x")
        tk.Label(trow, text="Tombol", bg=PANEL, fg=DIM, font=f(9), width=10, anchor="w").pack(side="left")
        # width=52 dulu memaksa combobox 430 px; label panjangnya sudah
        # menjelaskan tombol mana, jadi 44 karakter cukup dan kolom kanan
        # tetap muat di jendela minimum.
        self.mc_btn = ttk.Combobox(trow, state="readonly", width=44,
                                   values=[ih.BUTTON_LABEL[i] for i in range(6)])
        self.mc_btn.current(4)     # default: Maju (paling aman)
        self.mc_btn.pack(side="left", fill="x", expand=True)
        self.mc_btn.bind("<<ComboboxSelected>>", lambda e: self.update_macro_warn())

        self.mc_warn = tk.Label(tcard.inner, text="", bg=PANEL, fg=DIM, font=f(8),
                                anchor="w", justify="left", wraplength=460)
        self.mc_warn.pack(fill="x", pady=(8, 0))

        brow = tk.Frame(tcard.inner, bg=PANEL)
        brow.pack(fill="x", pady=(10, 0))
        btn(brow, "Pasang ke tombol (masuk draf)", self.macro_apply, "primary").pack(side="left")
        # Tombol sekunder pindah ke baris kedua: satu baris berisi ketiganya
        # butuh 429 px dan membuat halaman Macro lebih lebar dari jendela
        # minimum 920x620.
        brow2 = tk.Frame(tcard.inner, bg=PANEL)
        brow2.pack(fill="x", pady=(6, 0))
        btn(brow2, "Uji di sini", self.macro_test_local, "ghost").pack(side="left")
        btn(brow2, "Lepas dari tombol", self.macro_detach, "ghost").pack(side="left", padx=6)
        self.update_macro_warn()

        self.mc_trigger_note = tk.Label(right, text="", bg=BG, fg=DIM, font=f(8),
                                        anchor="w", justify="left", wraplength=460)
        self.mc_trigger_note.pack(fill="x", pady=(6, 0))

        self.refresh_macro_list()
        self.refresh_macro_trigger_note()

    def refresh_macro_trigger_note(self):
        """Tampilkan tombol mana saja yang memakai macro, diambil dari mapping."""
        if not hasattr(self, "mc_trigger_note"):
            return
        trig = self.draft.triggers()
        if not trig:
            self.mc_trigger_note.config(text="Belum ada tombol yang dipetakan ke macro.", fg=DIM)
            return
        parts = []
        for idx, slot in sorted(trig.items()):
            m = self.library.by_slot(slot)
            name = m.name if m else "(tidak ada di daftar)"
            parts.append(f"{idx + 1}. {ih.BUTTON_NAMES[idx]} → slot {slot} “{name}”")
        pending = sorted(self.draft.pending_macros)
        extra = (f" · isi slot yang akan ditulis saat Terapkan: {pending}") if pending else ""
        self.mc_trigger_note.config(text="Tombol bermacro: " + "; ".join(parts) + extra, fg=DIM)


    # ---- daftar & seleksi ----
    def refresh_macro_list(self):
        self.macro_list.delete(0, "end")
        for m in self.library.macros:
            self.macro_list.insert("end", f"{m.name}  ·  slot {m.slot}")
        if self.library.macros:
            idx = 0
            if self.macro_sel:
                for i, m in enumerate(self.library.macros):
                    if m.name == self.macro_sel:
                        idx = i
            self.macro_list.selection_set(idx)
            self.macro_sel = self.library.macros[idx].name
            self.load_macro_form()
        else:
            self.macro_sel = ""
            self.clear_macro_form()

    def on_macro_select(self):
        sel = self.macro_list.curselection()
        if not sel:
            return
        self.macro_sel = self.library.macros[sel[0]].name
        self.load_macro_form()

    def current_macro(self) -> mc.Macro | None:
        return self.library.by_name(self.macro_sel) if self.macro_sel else None

    def load_macro_form(self):
        m = self.current_macro()
        if m is None:
            self.clear_macro_form()
            return
        self.mc_name.delete(0, "end")
        self.mc_name.insert(0, m.name)
        self.mc_slot.set(str(m.slot))
        self.mc_loop.set(mc.loop_label(m.loop))
        self.render_steps(m)

    def clear_macro_form(self):
        self.mc_name.delete(0, "end")
        self.mc_slot.set("1")
        self.mc_loop.set(mc.loop_label("ulang"))
        self.mc_steps.delete(0, "end")
        self.mc_info.config(text="")

    def render_steps(self, m: mc.Macro):
        self.mc_steps.delete(0, "end")
        for i, a in enumerate(m.actions, 1):
            self.mc_steps.insert("end", f"{i:3d}.  {a.describe()}")
        if m.actions and m.actions[-1].state == "delay":
            self.mc_steps.insert("end", "      (jeda ini menempel ke langkah sebelumnya "
                                        "kalau ada, kalau di akhir diabaikan)")
        self.mc_info.config(text=m.summary())

    # ---- edit ----
    def macro_new(self):
        slot = self.library.free_slot()
        m = mc.Macro(f"Macro {len(self.library.macros) + 1}", slot=slot, loop="ulang")
        self.library.add(m)
        self.library.save()
        self.macro_sel = m.name
        self.refresh_macro_list()
        self.say(f"Macro baru dibuat di slot {slot}.", OK)

    def macro_delete(self):
        m = self.current_macro()
        if m is None:
            return
        if not messagebox.askyesno(APP, f"Hapus macro “{m.name}” dari daftar?\n\n"
                                         "Slot di mouse tidak dikosongkan, tapi tombol yang "
                                         "memakainya akan dilepas saat kamu menekan Pasang lagi."):
            return
        self.library.remove(m.name)
        self.library.save()
        self.macro_sel = ""
        self.refresh_macro_list()
        self.say("Macro dihapus dari daftar.", DIM)

    def sync_form_to_macro(self) -> mc.Macro | None:
        m = self.current_macro()
        if m is None:
            return None
        name = self.mc_name.get().strip() or m.name
        if name != m.name:
            if self.library.by_name(name) is not None:
                self.say(f"Nama “{name}” sudah dipakai.", WARN)
                return None
            m.name = name
            self.macro_sel = name
        try:
            m.slot = max(0, min(mc.MAX_SLOTS - 1, int(self.mc_slot.get() or 1)))
        except ValueError:
            m.slot = 1
        loop = mc.loop_from_label(self.mc_loop.get())
        m.loop = loop
        return m

    def macro_from_text(self):
        m = self.sync_form_to_macro()
        if m is None:
            self.say("Pilih atau buat macro dulu.", WARN)
            return
        text = self.mc_text.get()
        if not text:
            self.say("Isi teks yang ingin diketik.", WARN)
            return
        acts = mlib.parse_text(text)
        if not acts:
            self.say("Tidak ada karakter yang bisa dipetakan ke tombol.", WARN)
            return
        m.actions.extend(acts)
        self.library.save()
        self.refresh_macro_list()
        self.render_steps(m)
        self.say(f"{len(acts)} langkah ditambahkan dari teks.", OK)

    def macro_add_step(self, state: str):
        m = self.sync_form_to_macro()
        if m is None:
            self.say("Pilih atau buat macro dulu.", WARN)
            return
        try:
            delay = max(0, min(65535, int(self.mc_delay.get() or 0)))
        except ValueError:
            delay = 0
        if state == "delay":
            m.actions.append(mc.Action("", "delay", delay))
        else:
            m.actions.append(mc.Action(self.mc_key.get(), state, delay))
        self.library.save()
        self.render_steps(m)
        self.mc_steps.see("end")

    def macro_del_step(self):
        m = self.current_macro()
        sel = self.mc_steps.curselection()
        if m is None or not sel:
            return
        del m.actions[sel[0]]
        self.library.save()
        self.render_steps(m)

    def macro_clear_steps(self):
        m = self.current_macro()
        if m is None:
            return
        m.actions.clear()
        self.library.save()
        self.render_steps(m)

    def macro_test_local(self):
        """Jalankan macro di PC ini sebagai pratinjau (pakai SendInput)."""
        m = self.current_macro()
        if m is None:
            self.say("Pilih macro dulu.", WARN)
            return
        steps = m.steps()
        if not steps:
            self.say("Macro belum punya langkah.", WARN)
            return
        try:
            run_steps_locally(steps)
        except Exception as exc:  # noqa: BLE001
            self.say(f"Uji lokal gagal: {exc}", BAD)
            return
        self.say("Macro dijalankan di jendela ini.", OK)

    def update_macro_loop_hint(self):
        """Tampilkan akibat pilihan pengulangan dalam kalimat biasa."""
        if not hasattr(self, "mc_loop_hint"):
            return
        m = self.current_macro()
        if m is not None:
            # form sedang menampilkan macro; pakai nilai di combobox, bukan di model
            name = mc.loop_from_label(self.mc_loop.get())
        else:
            name = "ulang"
        text = mc.loop_hint(name)
        warn = name == "toggle"
        self.mc_loop_hint.config(text=("⚠ " if warn else "") + text,
                                 fg=WARN if warn else DIM)

    def update_macro_warn(self):
        idx = self.mc_btn.current()
        warn = ih.BUTTON_WARN.get(idx, "")
        aman = (idx == 0 and any(b[0] == 1 and b[1] & 1
                                 for j, b in enumerate(self.draft.buttons) if j != 0))
        if idx == 0 and not aman:
            self.mc_warn.config(text="⚠ " + warn, fg=BAD)
            self.mc_btn.config(foreground=BAD)
        elif idx == 0:
            self.mc_warn.config(text=warn, fg=WARN)
            self.mc_btn.config(foreground=TXT)
        else:
            self.mc_warn.config(text=warn, fg=DIM)
            self.mc_btn.config(foreground=TXT)

    def macro_apply(self):
        m = self.sync_form_to_macro()
        if m is None:
            self.say("Pilih macro dulu.", WARN)
            return
        if not m.actions:
            self.say("Macro belum punya langkah.", WARN)
            return
        idx = self.mc_btn.current()
        if idx < 0:
            self.say("Pilih tombol tujuan.", WARN)
            return
        # Kiri boleh jadi pemicu macro, ASAL klik kiri sudah dipindah ke tombol
        # lain. Kalau belum, mouse akan kehilangan tombol klik.
        if idx == 0:
            lain = [ih.BUTTON_NAMES[j] for j, b in enumerate(self.draft.buttons)
                    if j != 0 and b[0] == 1 and b[1] & 1]
            if not lain:
                messagebox.showerror(
                    APP,
                    "Tombol Kiri belum bisa dipakai untuk macro.\n\n"
                    "Belum ada tombol lain yang berfungsi sebagai klik kiri, jadi kalau "
                    "Kiri dijadikan pemicu macro, mouse tidak punya tombol klik sama "
                    "sekali dan seluruh mouse jadi tidak bisa dipakai.\n\n"
                    "Pindahkan dulu klik kiri ke tombol lain di halaman Tombol "
                    "(mis. Maju = Kiri — klik kiri), baru pasang macro di sini.")
                self.say("Dibatalkan: pindahkan klik kiri ke tombol lain dulu.", BAD)
                return
            if not messagebox.askyesno(
                    APP,
                    "Pasang macro ke tombol “Kiri”?\n\n"
                    "Tombol Kiri akan berhenti menjadi klik kiri. Klik kiri tetap ada "
                    f"di: {', '.join(lain)}.\n\nLanjutkan?", icon="warning"):
                return
        if idx in (1, 2, 5):
            if not messagebox.askyesno(
                    APP,
                    f"Pasang macro ke tombol “{ih.BUTTON_NAMES[idx]}”?\n\n"
                    f"{ih.BUTTON_WARN[idx]}\n\nLanjutkan?", icon="warning"):
                return
        same_slot = self.library.by_slot(m.slot)
        if same_slot is not None and same_slot.name != m.name:
            messagebox.showerror(
                APP,
                f"Slot {m.slot} sudah dipakai macro “{same_slot.name}”.\n\n"
                "Dua macro tidak bisa menempati slot yang sama di mouse. "
                "Ganti nomor slot macro ini dulu.")
            self.say(f"Slot {m.slot} bentrok dengan “{same_slot.name}”.", WARN)
            return
        # Semua perubahan masuk draf: mapping tombol DAN isi slot yang harus ditulis.
        self.draft.buttons[idx] = mc.trigger_mapping(m)
        self.draft.pending_macros[m.slot] = m
        self.library.save()
        self.refresh_key_rows()
        self.refresh_macro_trigger_note()
        self._mark_dirty()
        self.say(f"Macro “{m.name}” dipasang di draf → {ih.BUTTON_NAMES[idx]}. "
                 f"Tekan Terapkan ke mouse untuk menulis isi slot dan mapping.", WARN)

    def macro_detach(self):
        """Lepas pemicu macro dari tombol yang dipilih (tetap di draf)."""
        idx = self.mc_btn.current()
        if idx < 0:
            return
        if idx >= len(self.draft.buttons) or self.draft.buttons[idx][0] != 6:
            self.say("Tombol itu tidak sedang memakai macro.", DIM)
            return
        back = list(self.base.buttons[idx]) if idx < len(self.base.buttons) else [0, 0, 0]
        self.draft.buttons[idx] = back if back[0] != 6 else [0, 0, 0]
        self.refresh_key_rows()
        self.refresh_macro_trigger_note()
        self._mark_dirty()
        self.say(f"Tombol {idx + 1} ({ih.BUTTON_NAMES[idx]}) dilepas dari macro di draf. "
                 f"Isi slot di mouse tidak dikosongkan — tidak ada risiko.", DIM)

    # ================= halaman: profil =================
    def _build_profile(self):
        p = self.page("profile", "Profil",
                      "Simpan konfigurasi ke file JSON, atau pulihkan dari file.")
        card = Card(p)
        card.pack(fill="x")
        tk.Label(card.inner, text="Profil menyimpan DPI, tombol, performa, dan lampu dalam satu file. "
                                  "Yang diekspor adalah draf — apa yang kamu lihat di layar.",
                 bg=PANEL, fg=DIM, font=f(9), wraplength=520, justify="left").pack(anchor="w")
        row = tk.Frame(card.inner, bg=PANEL)
        row.pack(fill="x", pady=(12, 0))
        btn(row, "Ekspor draf…", self.export_profile, "ghost").pack(side="left")
        btn(row, "Buka folder profil", lambda: os.startfile(aw.profiles_dir()), "ghost").pack(side="left", padx=8)
        btn(row, "Impor ke draf…", self.import_profile, "ghost").pack(side="left")

        # Dulu halaman ini hanya berisi satu kartu, menyisakan ~60% layar kosong
        # dan pengguna tetap harus membuka Explorer untuk tahu profil apa saja
        # yang ada. Daftar ini menampilkan isi folder profil yang sebenarnya.
        lib = Card(p, "Profil di folder")
        lib.pack(fill="both", expand=True, pady=(14, 0))

        head = tk.Frame(lib.inner, bg=PANEL)
        head.pack(fill="x", pady=(0, 6))
        # Lebar kolom diturunkan (dulu 30/46 karakter ≈ 676 px) supaya daftar
        # tetap muat di jendela minimum 920x620.
        for text, w in (("NAMA FILE", 22), ("ISI", 28)):
            tk.Label(head, text=text, bg=PANEL, fg=DIM, font=f(8, True), width=w,
                     anchor="w").pack(side="left")
        tk.Label(head, text="", bg=PANEL, width=20).pack(side="left")

        self.pf_host = tk.Frame(lib.inner, bg=PANEL)
        self.pf_host.pack(fill="x")

        self.pf_lbl = tk.Label(lib.inner, text="", bg=PANEL, fg=DIM, font=f(8),
                               justify="left", anchor="w")
        self.pf_lbl.pack(fill="x", pady=(10, 0))
        self.refresh_profile_list()

    def refresh_profile_list(self):
        """Tampilkan file .json di folder profil, dengan ringkasan isinya."""
        if not hasattr(self, "pf_host"):
            return
        for ch in self.pf_host.winfo_children():
            ch.destroy()
        files = aw.list_profiles()
        if not files:
            tk.Label(self.pf_host, text="Belum ada profil. Tekan “Ekspor draf…” untuk membuat "
                                        "yang pertama — profil inilah yang dipakai halaman "
                                        "Auto-switch.",
                     bg=PANEL, fg=DIM, font=f(9), justify="left", anchor="w",
                     wraplength=620).pack(fill="x", pady=6)
            self.pf_lbl.config(text=f"Folder: {aw.profiles_dir()}")
            return

        for name in files:
            r = tk.Frame(self.pf_host, bg=PANEL)
            r.pack(fill="x", pady=2)
            label = tk.Frame(r, bg=PANEL)
            label.pack(side="left")
            tk.Label(label, text=name, bg=PANEL, fg=TXT, font=f(9, True),
                     width=22, anchor="w").pack(side="left")
            tk.Label(r, text=self._profile_summary(name), bg=PANEL, fg=DIM, font=f(8),
                     width=28, anchor="w").pack(side="left")
            b = btn(r, "Muat ke draf", lambda n=name: self.load_profile_into_draft(n), "ghost")
            b.pack(side="right")
            b.config(padx=8, pady=3)
            d = btn(r, "Hapus", lambda n=name: self.delete_profile(n), "danger")
            d.pack(side="right", padx=(0, 6))
            d.config(padx=8, pady=3)
        self.pf_lbl.config(text=f"Folder: {aw.profiles_dir()}")

    def _profile_summary(self, name: str) -> str:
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
            bits.append(f"{dr.RATE_LABEL.get(int(cfg['rate_wireless']), '?')}")
        try:
            ts = time.strftime("%d %b %H:%M", time.localtime(os.path.getmtime(path)))
        except OSError:
            ts = ""
        if ts:
            bits.append(ts)
        return " · ".join(bits)

    def load_profile_into_draft(self, name: str):
        """Baca profil dari daftar ke draf (bukan ke mouse)."""
        path = os.path.join(aw.profiles_dir(), name)
        self._load_profile_file(path)

    def delete_profile(self, name: str):
        path = os.path.join(aw.profiles_dir(), name)
        if not messagebox.askyesno(APP, f"Hapus file profil “{name}”?\n\n"
                                         "File-nya benar-benar dihapus dari folder profil. "
                                         "Aturan auto-switch yang menunjuk profil ini akan "
                                         "gagal memuat sampai kamu memperbaikinya.",
                                    icon="warning"):
            return
        try:
            os.remove(path)
        except OSError as exc:
            self.say(f"Gagal menghapus {name}: {exc}", BAD)
            return
        self.refresh_profile_list()
        self.refresh_rule_ui()
        self.say(f"Profil {name} dihapus.", DIM)

    def export_profile(self):
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                           filetypes=[("Profil IRIS", "*.json")],
                                           initialdir=aw.profiles_dir(),
                                           initialfile="iris-v2-profil.json")
        if not path:
            return
        d = self.draft
        data = {
            "device": "IRIS V2 NearLink",
            "app": APP,
            "ver": VER,
            "config": dict(d.config, max_dpi=d.max_dpi, cur_dpi=d.cur_dpi),
            "rgb": list(d.rgb) if d.rgb else None,
            "dpi": [{"dpi": s.dpi, "rgb": list(s.rgb)} for s in d.dpi],
            "buttons": [list(b) for b in d.buttons],
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        self.say(f"Profil disimpan: {path}", OK)
        self.refresh_profile_list()
        self.refresh_rule_ui()

    def import_profile(self):
        """Impor mengisi draf, bukan menulis ke mouse. Pengguna tetap memutuskan."""
        path = filedialog.askopenfilename(filetypes=[("Profil IRIS", "*.json")])
        if not path:
            return
        self._load_profile_file(path)

    def _load_profile_file(self, path: str):
        """Muat satu file profil ke draf. Satu jalur untuk Impor… dan daftar."""
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            self.say(f"Gagal membaca profil: {exc}", BAD)
            return
        cfg = {k: v for k, v in (data.get("config") or {}).items() if k in dr.PERF_KEYS}
        d = self.draft
        if cfg:
            d.config.update({k: int(v) for k, v in cfg.items()})
        if data.get("dpi"):
            d.dpi = [ih.DpiSlot(int(x["dpi"]), tuple(x.get("rgb", (255, 255, 255))))
                     for x in data["dpi"]][:6]
        maxd = data.get("config", {}).get("max_dpi")
        d.max_dpi = max(1, min(6, int(maxd))) if maxd else max(1, len(d.dpi))
        cur = data.get("config", {}).get("cur_dpi")
        d.cur_dpi = max(0, min(d.max_dpi - 1, int(cur or 0)))
        if data.get("buttons"):
            d.buttons = [list(b) for b in data["buttons"]][:6]
        if data.get("rgb"):
            d.rgb = tuple(data["rgb"])
        self.history.record(self.draft)   # impor bisa diurungkan dengan Ctrl+Z
        self.paint()
        self.say(f"Profil dimuat ke draf: {os.path.basename(path)}. "
                 f"Tekan Terapkan ke mouse untuk memakainya.", WARN)

    # ================= halaman: auto-switch =================
    def _build_auto(self):
        p = self.page("auto", "Auto-switch",
                      "Ganti profil otomatis berdasarkan aplikasi yang sedang aktif.")

        card = Card(p, "Status")
        card.pack(fill="x")
        top = tk.Frame(card.inner, bg=PANEL)
        top.pack(fill="x")
        self.v_auto = tk.BooleanVar(value=self.ruleset.enabled)
        cb = tk.Checkbutton(top, text="Aktifkan auto-switch", variable=self.v_auto,
                            command=self.toggle_auto, bg=PANEL, fg=TXT, selectcolor=PANEL2,
                            activebackground=PANEL, activeforeground=TXT, font=f(10),
                            anchor="w", bd=0, highlightthickness=0)
        cb.pack(side="left")
        self.auto_state = tk.Label(top, text="", bg=PANEL, fg=DIM, font=f(9))
        self.auto_state.pack(side="right")

        self.auto_now = tk.Label(card.inner, text="Aplikasi aktif: —", bg=PANEL, fg=TXT,
                                 font=f(10), anchor="w")
        self.auto_now.pack(fill="x", pady=(10, 0))
        self.auto_note = tk.Label(card.inner, text="", bg=PANEL, fg=DIM, font=f(8),
                                  anchor="w", justify="left", wraplength=640)
        self.auto_note.pack(fill="x", pady=(2, 0))

        dflt = tk.Frame(card.inner, bg=PANEL)
        dflt.pack(fill="x", pady=(12, 0))
        tk.Label(dflt, text="Profil default (dipakai kalau tidak ada aturan cocok)",
                 bg=PANEL, fg=DIM, font=f(9)).pack(side="left")
        self.cb_default = ttk.Combobox(dflt, state="readonly", width=22)
        self.cb_default.pack(side="right")
        self.cb_default.bind("<<ComboboxSelected>>", lambda e: self.save_rules())

        rules = Card(p, "Aturan")
        rules.pack(fill="both", expand=True, pady=(14, 0))

        hdr = tk.Frame(rules.inner, bg=PANEL)
        hdr.pack(fill="x", pady=(0, 4))
        for text, w in (("NAMA EXE", 24), ("PROFIL", 22), ("CATATAN", 20)):
            tk.Label(hdr, text=text, bg=PANEL, fg=DIM, font=f(8, True), width=w,
                     anchor="w").pack(side="left")

        self.rule_host = tk.Frame(rules.inner, bg=PANEL)
        self.rule_host.pack(fill="x")
        self.rule_rows: list[tuple] = []

        row = tk.Frame(rules.inner, bg=PANEL)
        row.pack(fill="x", pady=(10, 0))
        btn(row, "+ Tambah dari aplikasi aktif", self.add_from_foreground, "primary").pack(side="left")
        btn(row, "+ Baris kosong", self.add_empty_rule, "ghost").pack(side="left", padx=8)
        btn(row, "Simpan aturan", self.save_rules, "ghost").pack(side="left")

        tk.Label(p, text="Profil disimpan sebagai file .json di folder “profil” sebelah aplikasi ini. "
                         "Halaman Profil → Ekspor bisa dipakai untuk membuatnya.",
                 bg=BG, fg=DIM, font=f(8), wraplength=760, justify="left").pack(anchor="w", pady=(10, 0))

        self.refresh_rule_ui()

    def add_empty_rule(self):
        self._append_rule_row(aw.Rule())
        self.say("Baris aturan ditambahkan. Isi nama exe lalu Simpan aturan.", DIM)

    def add_from_foreground(self):
        fg = aw.foreground_window()
        if not fg.exe:
            self.say("Tidak bisa membaca aplikasi yang sedang aktif.", WARN)
            return
        if fg.exe in ("iris studio.exe", "python.exe", "pythonw.exe", "py.exe"):
            self.say("Fokuskan jendela game/aplikasi lain dulu, lalu klik lagi.", WARN)
            return
        profs = aw.list_profiles()
        prof = profs[0] if profs else ""
        if not prof:
            self.say("Belum ada profil di folder “profil”. Ekspor dulu dari halaman Profil.", WARN)
            return
        self._append_rule_row(aw.Rule(exe=fg.exe, profile=prof, note=""))
        self.save_rules()

    def _append_rule_row(self, rule: aw.Rule):
        r = tk.Frame(self.rule_host, bg=PANEL)
        r.pack(fill="x", pady=3)
        exe = tk.Entry(r, bg=PANEL2, fg=TXT, insertbackground=TXT, relief="flat", font=f(9),
                       width=24, highlightthickness=1, highlightbackground=LINE)
        exe.insert(0, rule.exe)
        exe.pack(side="left", ipady=4)
        prof = ttk.Combobox(r, values=aw.list_profiles(), width=20)
        prof.set(rule.profile)
        prof.pack(side="left", padx=8)
        note = tk.Entry(r, bg=PANEL2, fg=TXT, insertbackground=TXT, relief="flat", font=f(9),
                        width=20, highlightthickness=1, highlightbackground=LINE)
        note.insert(0, rule.note)
        note.pack(side="left", ipady=4)
        rm = tk.Label(r, text="✕", bg=PANEL, fg=DIM, font=f(11, True), cursor="hand2", padx=8)
        rm.pack(side="left")
        row = (r, exe, prof, note)
        rm.bind("<Button-1>", lambda e, t=row: self._remove_rule_row(t))
        rm.bind("<Enter>", lambda e, w=rm: w.config(fg=BAD))
        rm.bind("<Leave>", lambda e, w=rm: w.config(fg=DIM))
        self.rule_rows.append(row)

    def _remove_rule_row(self, row):
        if row in self.rule_rows:
            self.rule_rows.remove(row)
        row[0].destroy()
        self.save_rules()

    def refresh_rule_ui(self):
        for row in list(self.rule_rows):
            row[0].destroy()
        self.rule_rows.clear()
        for rule in self.ruleset.rules:
            self._append_rule_row(rule)
        profs = ["(jangan apa-apa)"] + aw.list_profiles()
        self.cb_default.config(values=profs)
        self.cb_default.set(self.ruleset.default_profile or "(jangan apa-apa)")
        self.auto_state.config(text="aktif" if self.ruleset.enabled else "nonaktif",
                               fg=OK if self.ruleset.enabled else DIM)
        self._update_auto_labels()

    def collect_rules(self) -> aw.RuleSet:
        rules = []
        for _f, exe, prof, note in self.rule_rows:
            e = exe.get().strip()
            if not e:
                continue
            rules.append(aw.Rule(exe=e, profile=prof.get().strip(), note=note.get().strip()))
        dflt = self.cb_default.get()
        if dflt.startswith("("):
            dflt = ""
        return aw.RuleSet(enabled=bool(self.v_auto.get()), default_profile=dflt, rules=rules)

    def save_rules(self):
        self.ruleset = self.collect_rules()
        try:
            self.ruleset.save()
        except OSError as exc:
            self.say(f"Gagal menyimpan aturan: {exc}", BAD)
            return
        if self.watcher:
            self.watcher.ruleset = self.ruleset
            self.watcher.reset()
        self.auto_state.config(text="aktif" if self.ruleset.enabled else "nonaktif",
                               fg=OK if self.ruleset.enabled else DIM)
        self.say(f"Aturan disimpan ({len(self.ruleset.rules)} aturan).", OK)

    def toggle_auto(self):
        self.ruleset.enabled = bool(self.v_auto.get())
        self.save_rules()
        if self.ruleset.enabled:
            self.start_watcher()
        self._update_auto_labels()

    def start_watcher(self):
        if self.watcher and self.watcher.is_alive():
            self.watcher.ruleset = self.ruleset
            return
        self.watcher = aw.Watcher(self.ruleset, self._on_auto_switch, self._on_auto_tick)
        self.watcher.start()

    def _on_auto_tick(self, fg: aw.Foreground):
        # dipanggil dari thread watcher → antrikan ke UI
        _UI_Q.put((self._auto_tick_ui, fg))

    def _auto_tick_ui(self, fg: aw.Foreground):
        self.fg_now = fg
        self._update_auto_labels()

    def _update_auto_labels(self):
        fg = self.fg_now
        name = fg.exe or "—"
        self.auto_now.config(text=f"Aplikasi aktif: {name}")
        if not self.ruleset.enabled:
            self.auto_lbl.config(text="Auto-switch nonaktif", fg=DIM)
            return
        target = self.ruleset.match(fg) or self.ruleset.default_profile
        if target:
            self.auto_lbl.config(text=f"Auto-switch → {target}\n({name})", fg=ACC)
        else:
            self.auto_lbl.config(text=f"Auto-switch: tidak ada aturan\n({name})", fg=DIM)
        note = self.watcher.last_note if self.watcher else ""
        self.auto_note.config(text=note)

    def _on_auto_switch(self, profile_name: str):
        """Dipanggil dari thread watcher saat profil perlu diganti."""
        _UI_Q.put((self._apply_auto_profile, profile_name))

    def _apply_auto_profile(self, profile_name: str):
        if not (self.mouse and self.mouse.connected):
            self.say(f"Auto-switch: mouse tidak terhubung, {profile_name} dilewati.", WARN)
            return
        path = os.path.join(aw.profiles_dir(), profile_name)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            self.say(f"Auto-switch gagal membaca {profile_name}: {exc}", BAD)
            return
        if self._busy:
            self.say(f"Auto-switch: sibuk, {profile_name} dilewati.", WARN)
            return
        # Jangan timpa suntingan yang belum diterapkan: auto-switch akan membuat
        # draf dan mouse berbeda tanpa pengguna tahu.
        if self.draft.is_dirty(self.base):
            self.say(f"Auto-switch ditahan: ada {len(self.draft.lines(self.base))} perubahan "
                     f"belum diterapkan. Terapkan atau Batalkan dulu ({profile_name}).", WARN)
            return
        self.say(f"Auto-switch: menerapkan {profile_name}…")
        self.guard(lambda: self.mouse.apply_profile(data),
                   f"Profil {profile_name} diterapkan otomatis.",
                   refresh_from_device=True)


    # ================= koneksi & sinkron =================
    def connect(self):
        self.say("Menghubungkan…")

        def work():
            # Callback on_notify WAJIB dipasang di sini. iris_hid sudah lama
            # mengurai laporan async CMD 0x12 (DPI/baterai/polling/reset),
            # tetapi tanpa callback semuanya dibuang: menekan tombol DPI di
            # badan mouse mengubah perangkat tanpa aplikasi tahu, dan Terapkan
            # berikutnya menulis balik tingkat lama.
            m = ih.IrisV2(on_notify=self._hid_notify)
            m.open()
            return m

        def done(m):
            self.mouse = m
            self.dot.itemconfig(self.dot_id, fill=OK)
            self.conn_lbl.config(text="Terhubung", fg=TXT)
            self.say("Terhubung ke IRIS V2.", OK)
            self._set_base_from_mouse(as_session=True)
            self.after(3000, self.tick)

        def err(exc):
            self.dot.itemconfig(self.dot_id, fill=BAD)
            self.conn_lbl.config(text="Tidak terdeteksi", fg=DIM)
            self.say(str(exc), WARN)
            self.after(3000, self.connect)

        bg_call(self, work, done, err)

    # ---- notifikasi async dari mouse (CMD 0x12) ----
    # Dipanggil dari thread worker HID. TIDAK boleh menyentuh widget langsung:
    # semuanya diantrikan ke thread UI lewat _UI_Q.
    def _hid_notify(self, kind: str, data: dict):
        _UI_Q.put((lambda payload: self._on_hid_notify(payload[0], payload[1]),
                   (kind, data)))

    def _on_hid_notify(self, kind: str, data: dict):
        if self._closing or not self.mouse:
            return
        try:
            if kind == "dpi":
                self._device_changed_active_dpi(int(data.get("index", 0)))
            elif kind == "battery":
                self._device_battery(data)
            elif kind == "rate":
                self._device_changed_rate(data)
            elif kind == "reset":
                irislog.log("mouse melaporkan reset pabrik")
                self.say("Mouse melaporkan reset pabrik — memuat ulang dari mouse…", WARN)
                self.reload(silent=True)
            elif kind == "raw":
                irislog.log(f"laporan tidak dikenal: {data.get('report', '')}")
        except Exception as exc:  # noqa: BLE001
            irislog.log(f"gagal memproses notifikasi {kind}: {exc}")

    def _device_changed_active_dpi(self, index: int):
        """Tombol DPI di badan mouse memindahkan tingkat aktif.

        Perangkat sudah berubah, jadi `base` harus ikut — kalau tidak, Terapkan
        berikutnya menulis balik tingkat lama dan mengembalikan pointer ke DPI
        sebelumnya tanpa disentuh pengguna.
        """
        index = max(0, min(5, index))
        old_base = self.base.cur_dpi
        if old_base == index:
            return
        # Apakah pengguna sendiri sudah mengubah tingkat aktif di draf? Kalau ya,
        # permintaannya dipertahankan dan hanya `base` yang mengikuti perangkat.
        pending = self.draft.cur_dpi != old_base
        self.base.cur_dpi = index
        irislog.log(f"tingkat DPI aktif diubah di mouse: {old_base + 1} → {index + 1}"
                    + (" (draf punya perubahan tingkat aktif yang belum diterapkan)"
                       if pending else ""))
        if pending:
            self.say("Mouse memindahkan tingkat DPI aktif. Perubahan tingkat aktif "
                     "yang belum kamu terapkan tetap dipertahankan.", WARN)
        else:
            self.draft.cur_dpi = index
        self._painting = True
        try:
            self.paint_summary_controls()
        finally:
            self._painting = False
        self.refresh_dirty()

    def _device_changed_rate(self, data: dict):
        """Laporan perubahan polling rate (mis. dipindah lewat aplikasi resmi)."""
        changed = False
        for key in ("rate_wireless", "rate_usb"):
            if key in data and self.base.config.get(key) != data[key]:
                self.base.config[key] = data[key]
                if not self.draft.is_dirty(self.base):
                    self.draft.config[key] = data[key]
                changed = True
        if changed:
            irislog.log(f"polling diubah di perangkat: {data}")
            self.load_perf()
            self.paint_summary_controls()
            self.refresh_dirty()

    def _device_battery(self, data: dict):
        """Baterai dari laporan async: segarkan angka di Ringkasan saja."""
        if not self.mouse:
            return
        self.paint_info(self.mouse.info)

    def require(self):
        if not self.mouse or not self.mouse.connected:
            self.say("Mouse belum terhubung.", WARN)
            return False
        return True

    def guard(self, fn, ok_msg, refresh_from_device: bool = False):
        if self._busy:
            self.say("Masih memproses perintah sebelumnya…", WARN)
            return
        self._busy = True

        def done(_):
            self._busy = False
            self.say(ok_msg, OK)
            if refresh_from_device:
                # perubahan datang dari perangkat (reset pabrik / auto-switch),
                # jadi draf harus mengikuti kenyataan baru
                self.base = dr.Draft.from_device(self.mouse)
                self.draft = self.base.copy()
                self.history.rebase(self.draft)
                self.paint()
            else:
                self.paint()

        def err(exc):
            self._busy = False
            self.say(f"Gagal: {exc}", BAD)
            if refresh_from_device:
                self.reload(silent=True)

        bg_call(self, fn, done, err)

    def reload(self, silent: bool = False):
        """Baca ulang mouse ke base+draf. Suntingan yang belum diterapkan hilang."""
        if not self.require():
            return
        if not silent and self.draft.is_dirty(self.base):
            if not messagebox.askyesno(
                    APP,
                    f"Ada {len(self.draft.lines(self.base))} perubahan yang belum diterapkan.\n\n"
                    "Muat ulang akan membuang perubahan itu dan menampilkan isi mouse. Lanjutkan?"):
                return

        def work():
            self.mouse.refresh_all()
            return True

        def done(_):
            self._busy = False
            self._set_base_from_mouse()
            self.say("Data dimuat ulang dari mouse.", OK)

        def err(exc):
            self._busy = False
            self.say(f"Gagal memuat ulang: {exc}", BAD)

        if self._busy:
            self.say("Masih memproses perintah sebelumnya…", WARN)
            return
        self._busy = True
        bg_call(self, work, done, err)

    def tick(self):
        if getattr(self, "_closing", False):
            return
        if not self.mouse or not self.mouse.connected:
            return

        def work():
            return self.mouse.read_info()

        def done(info):
            self.paint_info(info)
            self.after(5000, self.tick)

        def err(exc):
            self.dot.itemconfig(self.dot_id, fill=BAD)
            self.conn_lbl.config(text="Terputus", fg=DIM)
            self.say(f"Koneksi hilang: {exc}", BAD)
            self.mouse = None
            self.after(2000, self.connect)

        bg_call(self, work, done, err)

    def paint(self):
        """Gambar ulang semua halaman dari DRAF (bukan langsung dari mouse)."""
        if not self.mouse:
            return
        self.paint_info(self.mouse.info)
        d = self.draft
        self._painting = True
        try:
            for i, s in enumerate(self.dpi_sliders):
                if i < len(d.dpi):
                    s.set(d.dpi[i].dpi)
                    s._entry.delete(0, "end")
                    s._entry.insert(0, str(d.dpi[i].dpi))
                    hx = "#%02x%02x%02x" % tuple(d.dpi[i].rgb)
                    self.dpi_colors[i] = hx
                    s._sw.itemconfig("c", fill=hx, outline=None)
                s.set_dim(i >= d.max_dpi)
            self.cb_dpi_count.set(str(max(1, min(6, d.max_dpi))))
            self.load_perf()
            self.load_rgb()
        finally:
            self._painting = False
        self.refresh_key_rows()
        self.draw_preview()
        self.paint_summary_controls()
        self.refresh_macro_trigger_note()
        self.refresh_preset_marks()
        self.refresh_dirty()
        self.paint_summary()

    def paint_info(self, info):
        batt = info.battery if info.battery >= 0 else 0
        self.batt_lbl.config(text=f"{batt}%",
                             fg=OK if batt > 50 else (WARN if batt > 20 else BAD))
        self.batt_note.config(text="Sedang diisi (kabel)" if info.charging
                              else ("Wireless · NearLink" if info.mode_wireless else "Kabel"))
        w = self.batt_bar.winfo_width() or 200
        self.batt_bar.delete("all")
        self.batt_bar.create_rectangle(0, 0, w, 6, fill=LINE, outline="")
        self.batt_bar.create_rectangle(0, 0, w * batt / 100, 6,
                                       fill=OK if batt > 50 else (WARN if batt > 20 else BAD), outline="")
        self.info_rows["Koneksi"].config(text="Wireless" if info.mode_wireless else "Kabel")
        self.info_rows["Firmware mouse"].config(text=info.fw_mouse)
        self.info_rows["Firmware dongle"].config(text=info.fw_dongle)
        self.info_rows["Profil"].config(text=f"Onboard #{info.profile + 1}")
        self.info_rows["Model ID"].config(text=f"CID {info.cid} / MID {info.mid}")

    def factory_reset(self):
        if not self.require():
            return
        if not messagebox.askyesno(
                "Reset pabrik",
                "Semua pengaturan mouse akan dikembalikan ke default pabrik. "
                "Ini menghapus DPI, tombol, performa, lampu, dan isi macro di slot.\n\n"
                "Lanjutkan?", icon="warning"):
            return
        self.guard(self.mouse.factory_reset,
                   "Mouse direset ke pengaturan pabrik.",
                   refresh_from_device=True)

    # ================= tray =================
    MENU_SHOW, MENU_HIDE, MENU_AUTO, MENU_RELOAD, MENU_EXIT = 100, 101, 102, 103, 109

    def start_tray(self):
        if self.tray is not None:
            return
        t = tray.TrayIcon(
            tip="IRIS Studio",
            on_left_click=lambda: _UI_Q.put((self._tray_call, self.show_window)),
            on_menu=lambda i: _UI_Q.put((self._tray_call, i)),
            menu=self._tray_menu,
            icon_path=self.ico_path or None,
        )
        if t.start():
            self.tray = t
            self.tray_lbl.config(text="Tray aktif — klik X untuk sembunyi", fg=DIM)
        else:
            self.tray_err = t.error
            self.tray_lbl.config(text="Tray tidak aktif", fg=WARN)
            self.say(f"Tray tidak aktif: {t.error or 'tidak diketahui'}", WARN)

    def _tray_call(self, arg):
        """Dipanggil di thread UI dari antrian tray."""
        if callable(arg):
            arg()
            return
        if arg == self.MENU_SHOW:
            self.show_window()
        elif arg == self.MENU_HIDE:
            self.hide_to_tray()
        elif arg == self.MENU_AUTO:
            self.v_auto.set(not self.ruleset.enabled)
            self.toggle_auto()
        elif arg == self.MENU_RELOAD:
            self.reload()
        elif arg == self.MENU_EXIT:
            self.quit_app()

    def _tray_menu(self) -> list:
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
            self.tray.balloon("IRIS Studio", "Auto-switch tetap berjalan di latar belakang.")

    def quit_app(self):
        self._closing = True
        if getattr(self, "_drain_id", None):
            try:
                self.after_cancel(self._drain_id)
            except Exception:  # noqa: BLE001
                pass
            self._drain_id = None
        if self.tray:
            self.tray.stop()
            self.tray = None
        if self.watcher:
            self.watcher.stop()
        if self.mouse:
            try:
                self.mouse.close(join=False)
            except Exception:
                pass
        self.destroy()

    def on_close(self):
        """Tombol X menyembunyikan ke tray; keluar lewat menu tray."""
        if self.tray is not None:
            self.hide_to_tray()
            return
        self.quit_app()


def main():
    try:
        import hid  # noqa: F401
    except Exception:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP, "Paket 'hidapi' belum terpasang.\n\nJalankan:\n  pip install hidapi")
        return
    # Satu instance saja. Dua salinan = dua tray dan dua penulis ke handle HID
    # yang sama, dan pengaturan bisa terlihat "kembali sendiri".
    if not single.acquire():
        irislog.setup()
        irislog.log("instance kedua ditolak; memunculkan jendela yang sudah jalan")
        if not single.focus_existing():
            r = tk.Tk()
            r.withdraw()
            messagebox.showinfo(APP, "IRIS Studio sudah berjalan.\n\n"
                                     "Jendelanya mungkin tersembunyi di tray — "
                                     "klik ikon IRIS di systray untuk membukanya.")
            r.destroy()
        return
    try:
        App().mainloop()
    finally:
        irislog.log("keluar")
        single.release()


if __name__ == "__main__":
    main()
