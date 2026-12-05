"""Funciones puras y ayudas para procesos."""

import io
import os
import re
import subprocess
import urllib.request

from .config import FFMPEG, NO_WINDOW

RESERVADOS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
              *(f"LPT{i}" for i in range(1, 10))}


def parse_tiempo(texto):
    """'90', '1:30', '01:02:03', '1:30.5' -> segundos (float). None si es inválido."""
    texto = texto.strip().replace(",", ".")
    if not texto:
        return None
    partes = texto.split(":")
    if len(partes) > 3:
        return None
    try:
        valores = [float(p) for p in partes]
    except ValueError:
        return None
    if any(v != v or v < 0 for v in valores) or any(v >= 60 for v in valores[1:]):
        return None
    total = 0.0
    for v in valores:
        total = total * 60 + v
    return total


def fmt_tiempo(segundos):
    segundos = int(round(segundos))
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_preciso(segundos):
    """1:05.3 — con décimas, para el editor."""
    decimas = int(round(max(0.0, segundos) * 10))      # redondea antes de dividir: nunca «0:60.0»
    m, d = divmod(decimas, 600)
    h, m = divmod(m, 60)
    s = f"{d // 10:02d}.{d % 10}"
    return f"{h}:{m:02d}:{s}" if h else f"{m}:{s}"


def nombre_seguro(nombre):
    """Nombre de archivo válido en Windows (sin caracteres prohibidos ni nombres reservados)."""
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nombre).strip().rstrip(". ")
    nombre = nombre[:150].rstrip(". ")
    if nombre.split(".")[0].upper() in RESERVADOS:
        nombre = "_" + nombre
    return nombre


def escapar_plantilla(texto):
    """yt-dlp interpreta «%» en -o como plantilla: hay que duplicarlo."""
    return texto.replace("%", "%%")


def ruta_libre(carpeta, nombre, ext):
    """Devuelve un nombre (sin extensión) que no pise un archivo existente: «x», «x (2)»…"""
    candidato, n = nombre, 2
    while os.path.exists(os.path.join(carpeta, f"{candidato}.{ext}")):
        candidato = f"{nombre} ({n})"
        n += 1
    return candidato


def matar_arbol(proceso):
    """Termina un proceso y sus hijos (yt-dlp lanza ffmpeg)."""
    if proceso and proceso.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proceso.pid), "/T", "/F"],
                           capture_output=True, creationflags=NO_WINDOW)
        else:
            proceso.terminate()


def env_utf8():
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def bajar_imagen(url):
    from PIL import Image
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGB")


def frame_en(ruta, t, alto=None, rapido=False):
    """Extrae un fotograma de un archivo local en el segundo t.
    rapido=True decodifica sólo fotogramas clave (ideal para miniaturas)."""
    from PIL import Image
    cmd = [FFMPEG, "-v", "error"]
    if rapido:
        cmd += ["-skip_frame", "nokey"]
    cmd += ["-ss", f"{max(0.0, t):.3f}", "-i", ruta, "-frames:v", "1"]
    if alto:
        cmd += ["-vf", f"scale=-2:{alto}"]
    cmd += ["-f", "image2pipe", "-c:v", "bmp", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=20, creationflags=NO_WINDOW)
    if not r.stdout:
        return frame_en(ruta, t, alto) if rapido else None
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")
