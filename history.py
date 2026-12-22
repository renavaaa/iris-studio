"""Riwayat suntingan draf (Fase 2): undo / redo tanpa menyentuh mouse.

Riwayat menyimpan **salinan draf sebelum perubahan**, bukan perintah. Undo jadi
tidak perlu tahu perubahan mana yang dibatalkan, dan satu jalur kode yang sama
bekerja untuk DPI, tombol, performa, lampu, maupun pemasangan macro.

Dua aturan penting:

1. **Penggabungan (coalesce).** Menggeser slider memicu puluhan perubahan per
   detik. Kalau setiap perubahan dicatat, satu Ctrl+Z hanya membatalkan 50 DPI.
   Karena itu perubahan pada bagian yang sama dalam `COALESCE_WINDOW` detik
   tidak menambah entri baru — entri pertama (keadaan sebelum geseran dimulai)
   yang dipertahankan. Undo mengembalikan seluruh geseran sekaligus.
2. **Riwayat dibuang saat acuan berubah.** Setelah Terapkan, Batal, Muat ulang,
   atau Kembalikan ke saat dibuka, `base` berubah dan salinan lama tidak lagi
   berarti apa-apa. Undo yang menyeberangi titik itu akan menampilkan keadaan
   yang tidak pernah ada — jadi `reset()` wajib dipanggil.
"""
from __future__ import annotations

import time

import draft as dr

COALESCE_WINDOW = 1.2      # detik
MAX_ENTRIES = 80


class History:
    def __init__(self) -> None:
        self._undo: list[tuple[dr.Draft, tuple[str, ...], float]] = []
        self._redo: list[tuple[dr.Draft, tuple[str, ...], float]] = []
        # salinan draf pada titik terakhir yang sudah dicatat
        self._snap: dr.Draft | None = None

    # ------------------------------------------------------------- pencatatan
    def rebase(self, draft: dr.Draft) -> None:
        """Tetapkan titik awal riwayat (setelah muat / terapkan / batal)."""
        self._undo.clear()
        self._redo.clear()
        self._snap = draft.copy()

    def record(self, draft: dr.Draft) -> bool:
        """Catat keadaan sebelum perubahan terakhir. True kalau ada entri baru."""
        if self._snap is None:
            self._snap = draft.copy()
            return False
        secs = tuple(draft.sections(self._snap))
        if not secs:
            # draf kembali sama dengan titik terakhir (mis. nilai dikembalikan
            # persis oleh pengguna) — tidak ada yang perlu dibatalkan
            self._snap = draft.copy()
            return False
        now = time.time()
        if self._undo:
            _pre, last_secs, last_t = self._undo[-1]
            if last_secs == secs and now - last_t < COALESCE_WINDOW:
                # lanjutan geseran yang sama: pertahankan entri pertama
                self._undo[-1] = (_pre, secs, now)
                self._redo.clear()
                self._snap = draft.copy()
                return False
        self._undo.append((self._snap.copy(), secs, now))
        if len(self._undo) > MAX_ENTRIES:
            self._undo.pop(0)
        self._redo.clear()
        self._snap = draft.copy()
        return True

    # ------------------------------------------------------------------ undo
    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_label(self) -> str:
        if not self._undo:
            return ""
        return _label(self._undo[-1][1])

    def redo_label(self) -> str:
        if not self._redo:
            return ""
        return _label(self._redo[-1][1])

    def undo(self, draft: dr.Draft) -> tuple[bool, str]:
        """Kembalikan draf ke keadaan sebelum perubahan terakhir."""
        if not self._undo:
            return False, ""
        pre, secs, _t = self._undo.pop()
        self._redo.append((draft.copy(), secs, time.time()))
        draft.adopt(pre)
        self._snap = draft.copy()
        return True, _label(secs)

    def redo(self, draft: dr.Draft) -> tuple[bool, str]:
        if not self._redo:
            return False, ""
        post, secs, _t = self._redo.pop()
        self._undo.append((draft.copy(), secs, time.time()))
        draft.adopt(post)
        self._snap = draft.copy()
        return True, _label(secs)

    # --------------------------------------------------------------- bantuan
    def depth(self) -> int:
        return len(self._undo)


def _label(secs: tuple[str, ...]) -> str:
    return " · ".join(dr.SECTION_LABEL.get(s, s) for s in secs) or "perubahan"
