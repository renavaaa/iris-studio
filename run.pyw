"""Jalankan IRIS Studio tanpa jendela konsol.

Klik dua kali file .bat di folder ini, atau buat shortcut ke pythonw.exe
dengan argumen irisstudio.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import irisstudio  # noqa: E402

if __name__ == "__main__":
    irisstudio.main()
