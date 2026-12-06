# -*- mode: python ; coding: utf-8 -*-
# Compilar con:  py -m PyInstaller VideraCatch.spec --noconfirm
# Sale en carpeta (dist/VideraCatch: el .exe + _internal): OpenCV pesa mucho y en un solo .exe
# se descomprimiría en cada arranque. Necesita al lado: yt-dlp.exe, ffmpeg.exe, ffprobe.exe y deno.exe
from PyInstaller.utils.hooks import collect_data_files

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=collect_data_files('customtkinter') + [
        ('assets/wordmark.png', 'assets'),
        ('assets/videracatch.ico', 'assets'),
        ('assets/vittrack.onnx', 'assets'),          # red de seguimiento (OpenCV Zoo, Apache 2.0)
        ('assets/nanodet.onnx', 'assets'),           # detector de personas (OpenCV Zoo, Apache 2.0)
    ],
    hiddenimports=['PIL._tkinter_finder'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# OpenCV trae su propio ffmpeg para leer video (40 MB): no se usa, los cuadros los lee nuestro ffmpeg
a.binaries = [b for b in a.binaries if 'opencv_videoio_ffmpeg' not in b[0]]
# Lo que no se usa: imágenes AVIF y perfiles de color de Pillow, zonas horarias de Tcl
a.binaries = [b for b in a.binaries if not any(x in b[0] for x in ('_avif', '_imagingcms'))]
a.datas = [d for d in a.datas if 'tzdata' not in d[0].replace('\\', '/').split('/')]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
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

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='VideraCatch',
)
