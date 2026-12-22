@echo off
cd /d "%~dp0"
rem Launcher tanpa jendela konsol (pyw = py versi windowed).
pyw run.pyw
if errorlevel 1 (
  echo Gagal menjalankan IRIS Studio.
  echo Pastikan Python 3.10+ terpasang dan paket hidapi sudah diinstal:
  echo    py -3.12 -m pip install hidapi
  pause
)
