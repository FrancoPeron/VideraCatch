# -*- mode: python ; coding: utf-8 -*-
# Versión para Mac. Compilar con:  ./build_mac.sh   (lo usa .github/workflows/mac.yml)
# Sale dist/VideraCatch.app; build_mac.sh le agrega yt-dlp, ffmpeg, ffprobe y deno en
# Contents/MacOS (al lado del ejecutable, donde los busca config.py) y arma el .dmg.
from PyInstaller.utils.hooks import collect_data_files

from videracatch import __version__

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
    hiddenimports=['PIL._tkinter_finder', 'sounddevice'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Igual que en Windows: el ffmpeg interno de OpenCV y lo que no se usa de Pillow y Tcl
a.binaries = [b for b in a.binaries if 'opencv_videoio_ffmpeg' not in b[0]]
a.binaries = [b for b in a.binaries if not any(x in b[0] for x in ('_avif', '_imagingcms'))]
a.datas = [d for d in a.datas if 'tzdata' not in d[0].split('/')]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='VideraCatch',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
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
    name='VideraCatch',
)

app = BUNDLE(
    coll,
    name='VideraCatch.app',
    icon='assets/icon.png',                          # PyInstaller lo pasa a .icns
    bundle_identifier='io.github.francoperon.videracatch',
    version=__version__,
    info_plist={
        'CFBundleName': 'VideraCatch',
        'CFBundleDisplayName': 'VideraCatch',
        'CFBundleShortVersionString': __version__,
        'CFBundleVersion': __version__,
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '11.0',
        'NSRequiresAquaSystemAppearance': False,
    },
)
