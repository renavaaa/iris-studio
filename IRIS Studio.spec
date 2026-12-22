# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = []
datas += collect_data_files('customtkinter')


a = Analysis(
    ['C:/Users/Administrator/mouse-iris/irisstudio_ctk.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=['hid', 'autoswitch', 'draft', 'history', 'preset', 'tray', 'make_icon', 'macro', 'macrolib', 'macrotester', 'single', 'irislog', 'ctk_pages', 'ctk_widgets', 'palette_ctk'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='IRIS Studio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:/Users/Administrator/mouse-iris/iris.ico'],
)
