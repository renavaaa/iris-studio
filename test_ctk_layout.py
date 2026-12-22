"""Uji tata letak IRIS Studio v2: halaman tidak boleh lebih lebar dari host.

Kenapa lebar, bukan tinggi: halaman yang lebih TINGGI dari jendela hanya
menggulir (dan scrollbar-nya memang ada). Halaman yang lebih LEBAR terpotong
tanpa error dan tanpa scrollbar — pengguna kehilangan kolom kanan dan tidak
tahu itu ada.

Jalankan: py -3.12 test_ctk_layout.py
"""
from __future__ import annotations

import sys

import irisstudio_ctk as v2


def pump(app, n: int = 12):
    for _ in range(n):
        app.update()


def main() -> int:
    failures: list[str] = []
    for size in ("1000x680", "920x620"):
        app = v2.Shell()
        app.geometry(size)
        pump(app, 40)

        for key, label in v2.PAGES:
            app.show(key)
            pump(app, 8)
            page = app.pages[key]
            host_w = app.host.winfo_width()
            need_w = page.winfo_reqwidth()
            status = "ok" if need_w <= host_w else "TERLALU LEBAR"
            print(f"{size}  {label:<12} minta {need_w:4d} px  host {host_w:4d} px  {status}")
            if need_w > host_w:
                failures.append(f"{size} {label}: {need_w} > {host_w}")

            # Halaman lebih tinggi dari host HANYA aman kalau bisa digulir.
            # CTkScrollableFrame mengisi `scrollregion` lewat binding <Configure>
            # miliknya; bind tambahan tanpa add="+" menghapusnya, dan halaman
            # tinggi jadi terpotong tanpa scrollbar dan tanpa error.
            cv = app.host._parent_canvas
            region = str(cv.cget("scrollregion")).split()
            page_h = page.winfo_height()
            canvas_h = cv.winfo_height()
            if page_h > canvas_h + 2:
                if len(region) != 4 or int(float(region[3])) < page_h - 2:
                    failures.append(
                        f"{size} {label}: tinggi {page_h} > host {canvas_h} tapi "
                        f"scrollregion={cv.cget('scrollregion')!r} — tidak bisa digulir")

        # bilah draf: tidak ada tombol yang lebih sempit dari teksnya
        # Sidebar: footer (Sambungkan + status koneksi) harus benar-benar
        # terlihat. Tanpa jalur tulis ini dulu tidak ketahuan karena tombolnya
        # tidak dipakai; sekarang tombol itu satu-satunya cara menulis.
        for name, w in (("tombol Sambungkan", app.conn_btn),
                        ("status koneksi", app.conn_lbl),
                        ("catatan tray", app.tray_lbl)):
            if not w.winfo_ismapped() or w.winfo_height() <= 1:
                failures.append(f"{size} sidebar: {name} tidak terlihat "
                                f"(mapped={w.winfo_ismapped()}, "
                                f"h={w.winfo_height()})")

        for b, text in ((app.btn_undo, "↶ Urungkan"), (app.btn_redo, "↷ Ulangi"),
                        (app.btn_apply, "Terapkan ke mouse"),
                        (app.btn_revert, "Batal"),
                        (app.btn_session, "Kembalikan ke saat dibuka")):
            if b.winfo_width() < b.winfo_reqwidth() - 1:
                failures.append(f"{size} tombol “{text}” terpotong "
                                f"({b.winfo_width()} < {b.winfo_reqwidth()})")
        # force=True: jangan sembunyi ke tray dan menggantung setelah uji.
        app.on_close(force=True)

    if failures:
        print("\nGAGAL:")
        for f in failures:
            print("  -", f)
        return 1
    print("\nsemua halaman muat di lebar host, tombol tidak terpotong")
    return 0


if __name__ == "__main__":
    sys.exit(main())
