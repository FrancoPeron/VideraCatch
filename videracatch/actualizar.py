"""Actualizaciones de la app desde los Releases de GitHub.

La versión más nueva se averigua con la redirección de /releases/latest (no usa la API,
que sin cuenta permite solo 60 consultas por hora). El instalador se baja de
/releases/download/<tag>/VideraCatch-Setup.exe y se ejecuta en modo silencioso
cuando la app ya se cerró; al terminar, vuelve a abrir VideraCatch.
"""

import html
import json
import os
import re
import subprocess
import sys
import urllib.request

from . import __version__
from .config import APP, NO_WINDOW, TEMP_RAIZ

REPO = "FrancoPeron/VideraCatch"
ASSET = "VideraCatch-Setup.exe"
PAGINA = f"https://github.com/{REPO}/releases/latest"
_AGENTE = {"User-Agent": f"{APP}/{__version__}"}


def version_tupla(texto):
    """'v1.10.2' -> (1, 10, 2). Lo que no sea número se ignora."""
    return tuple(int(x) for x in re.findall(r"\d+", texto or "")[:3]) or (0,)


def es_mas_nueva(tag, actual=__version__):
    return version_tupla(tag) > version_tupla(actual)


def ultima_version(timeout=10):
    """Tag del último release publicado (p. ej. 'v1.5.0'), o None si no se pudo saber."""
    req = urllib.request.Request(PAGINA, headers=_AGENTE, method="HEAD")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        final = r.geturl()
    m = re.search(r"/releases/tag/([^/?#]+)", final)
    return urllib.request.unquote(m.group(1)) if m else None


def notas(tag, timeout=8):
    """Texto de las novedades del release, o None. Se lee de la página del release y, si no
    se puede, de la API (que sin cuenta tiene un límite de consultas por hora)."""
    texto = _notas_de_pagina(tag, timeout)
    if texto:
        return texto
    url = f"https://api.github.com/repos/{REPO}/releases/tags/{urllib.request.quote(tag)}"
    req = urllib.request.Request(url, headers={**_AGENTE, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            cuerpo = json.load(r).get("body") or ""
    except Exception:                                   # noqa: BLE001 — sin notas
        return None
    # Solo la parte de novedades y arreglos (la tabla de descargas no sirve acá)
    cuerpo = re.split(r"\n#+\s*Descargas", cuerpo)[0]
    lineas = []
    for l in cuerpo.splitlines():
        l = l.rstrip()
        if re.match(r"^#+\s*VideraCatch\b", l):        # título del release: ya se muestra arriba
            continue
        l = re.sub(r"^#+\s*", "", l)
        l = re.sub(r"^\s*[-*]\s+", "•  ", l)
        l = re.sub(r"\*\*(.+?)\*\*", r"\1", l)
        l = re.sub(r"`(.+?)`", r"\1", l)
        l = re.sub(r"\[(.+?)\]\(.+?\)", r"\1", l)
        lineas.append(l)
    texto = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()
    return texto or None


def _notas_de_pagina(tag, timeout=8):
    """Las mismas notas, leídas del HTML de la página del release (no tiene límite de consultas)."""
    url = f"https://github.com/{REPO}/releases/tag/{urllib.request.quote(tag)}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=_AGENTE), timeout=timeout) as r:
            pagina = r.read().decode("utf-8", "replace")
    except Exception:                                   # noqa: BLE001
        return None
    m = re.search(r'class="markdown-body[^"]*">(.*?)</div>', pagina, re.S)
    if not m:
        return None
    cuerpo = re.split(r"<h\d[^>]*>\s*Descargas", m.group(1))[0]
    cuerpo = re.sub(r"<h2[^>]*>.*?</h2>", "", cuerpo, flags=re.S)          # el título
    cuerpo = re.sub(r"<h\d[^>]*>(.*?)</h\d>", r"\n\1\n", cuerpo, flags=re.S)
    cuerpo = re.sub(r"<li[^>]*>", "•  ", cuerpo)
    cuerpo = re.sub(r"</li>|<br\s*/?>|</p>", "\n", cuerpo)
    cuerpo = html.unescape(re.sub(r"<[^>]+>", "", cuerpo))
    lineas = [l.strip() for l in cuerpo.splitlines()]
    texto = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()
    texto = re.sub(r"\n\n+(?=•)", "\n", texto)           # viñetas seguidas, sin renglón vacío
    return texto or None


def descargar(tag, progreso=lambda f: None, cancelado=None):
    """Baja el instalador de ese release a la carpeta temporal. Devuelve la ruta."""
    url = f"https://github.com/{REPO}/releases/download/{urllib.request.quote(tag)}/{ASSET}"
    os.makedirs(TEMP_RAIZ, exist_ok=True)
    destino = os.path.join(TEMP_RAIZ, f"VideraCatch-Setup-{re.sub(r'[^0-9A-Za-z.]', '', tag)}.exe")
    parcial = destino + ".part"
    req = urllib.request.Request(url, headers=_AGENTE)
    with urllib.request.urlopen(req, timeout=30) as r, open(parcial, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        hecho = 0
        while True:
            if cancelado is not None and cancelado.is_set():
                raise InterruptedError
            bloque = r.read(1 << 18)
            if not bloque:
                break
            f.write(bloque)
            hecho += len(bloque)
            if total:
                progreso(hecho / total)
    if total and os.path.getsize(parcial) != total:
        raise OSError("La descarga quedó incompleta.")
    os.replace(parcial, destino)
    return destino


# ── Instalación ───────────────────────────────────────────────────────────

def _escritorio():
    try:
        import ctypes
        import uuid
        g = ctypes.create_string_buffer(uuid.UUID("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}").bytes_le)
        ruta = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(g, 0, None, ctypes.byref(ruta)) == 0:
            valor = ruta.value
            ctypes.windll.ole32.CoTaskMemFree(ruta)
            if valor:
                return valor
    except (OSError, AttributeError, ValueError):
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def puede_instalar():
    """Solo el programa compilado de Windows se actualiza solo (desde el código no hay .exe;
    en Mac se abre la página del release para bajar el .dmg nuevo)."""
    return bool(getattr(sys, "frozen", False)) and os.name == "nt"


def carpeta_programa():
    return os.path.dirname(sys.executable)


def es_portable(carpeta=None):
    local = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
    instalada = os.path.join(local, "Programs", APP)
    return os.path.normcase(os.path.abspath(carpeta or carpeta_programa())) != os.path.normcase(instalada)


def instalar_y_reabrir(setup):
    """Deja corriendo un script que espera a que la app se cierre, instala encima en silencio
    y la vuelve a abrir. Quien llama tiene que cerrar la app enseguida."""
    carpeta = carpeta_programa()
    args = ["/S", f"/D={carpeta}"]
    if es_portable(carpeta):
        args.append("/PORTABLE")                 # sin accesos directos ni registro
    elif not os.path.exists(os.path.join(_escritorio(), f"{APP}.lnk")):
        args.append("/NODESKTOP")                # si borraste el acceso del escritorio, no vuelve
    exe = os.path.join(carpeta, f"{APP}.exe")
    pid = os.getpid()
    script = os.path.join(TEMP_RAIZ, f"actualizar_{pid}.cmd")
    with open(script, "w", encoding="mbcs", errors="replace") as f:
        f.write(
            "@echo off\r\n"
            ":espera\r\n"
            f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul && '
            "(ping -n 2 127.0.0.1 >nul & goto espera)\r\n"
            f'"{setup}" {" ".join(chr(34) + a + chr(34) if " " in a else a for a in args)}\r\n'
            f'start "" "{exe}"\r\n'
            f'del "{setup}" >nul 2>&1\r\n'
            '(goto) 2>nul & del "%~f0"\r\n')
    subprocess.Popen(["cmd", "/c", script], creationflags=NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
                     close_fds=True)
