# -*- mode: python ; coding: utf-8 -*-
# Compilar con:  py -m PyInstaller VideraCatch.spec --noconfirm
# El .exe resultante necesita al lado: yt-dlp.exe, ffmpeg.exe, ffprobe.exe y deno.exe
from PyInstaller.utils.hooks import collect_data_files

a = Analysis(
    ['videracatch.py'],
    pathex=[],
    binaries=[],
    datas=collect_data_files('customtkinter') + [
        ('assets/wordmark.png', 'assets'),
        ('assets/videracatch.ico', 'assets'),
    ],
    hiddenimports=['PIL._tkinter_finder'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy'],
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
    name='VideraCatch',
    icon='assets/videracatch.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
