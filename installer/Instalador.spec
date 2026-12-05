# -*- mode: python ; coding: utf-8 -*-
# Compila el instalador (sin el paquete). build.ps1 -Instalador le pega
# VideraCatch_portable.zip al final para formar VideraCatch-Setup-<versión>.exe
import os
from PyInstaller.utils.hooks import collect_data_files

raiz = os.path.abspath(os.path.join(SPECPATH, '..'))

a = Analysis(
    [os.path.join(SPECPATH, 'instalador.py')],
    pathex=[raiz],
    datas=collect_data_files('customtkinter') + [
        (os.path.join(raiz, 'assets', 'wordmark.png'), 'assets'),
        (os.path.join(raiz, 'assets', 'videracatch.ico'), 'assets'),
    ],
    hiddenimports=['PIL._tkinter_finder', 'videracatch'],
    excludes=['numpy'],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='instalador_base',
    icon=os.path.join(raiz, 'assets', 'videracatch.ico'),
    upx=False,
    console=False,
)
