"""Funciones puras y ayudas para procesos."""

import io
import json
import os
import re
import subprocess
import urllib.request

from .config import FFMPEG, NO_WINDOW
from .plataforma import EXE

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


def frame_en(ruta, t, alto=None, rapido=False, agente=None):
    """Extrae un fotograma de un archivo local (o de un link directo) en el segundo t.
    rapido=True decodifica sólo fotogramas clave (ideal para miniaturas).
    agente: User-Agent para leer de un link."""
    from PIL import Image
    cmd = [FFMPEG, "-v", "error"]
    if rapido:
        cmd += ["-skip_frame", "nokey"]
    if agente:
        cmd += ["-user_agent", agente]
    cmd += ["-ss", f"{max(0.0, t):.3f}", "-i", ruta, "-frames:v", "1"]
    if alto:
        cmd += ["-vf", f"scale=-2:{alto}"]
    cmd += ["-f", "image2pipe", "-c:v", "bmp", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=20, creationflags=NO_WINDOW)
    if not r.stdout:
        return frame_en(ruta, t, alto, agente=agente) if rapido else None
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def onda(ruta, ancho=None, alto=90, fondo="#111114", color="#c9c9d3"):
    """Imagen de la onda de sonido de un archivo (picos por columna), para la línea de tiempo.
    Sin ancho: unas 25 columnas por segundo (entre 1600 y 24000), así el zoom sigue nítido."""
    from array import array

    from PIL import Image, ImageDraw
    proc = subprocess.run([FFMPEG, "-v", "error", "-i", ruta, "-vn", "-ac", "1", "-ar", "4000",
                           "-f", "s16le", "-"], capture_output=True, creationflags=NO_WINDOW, timeout=180)
    muestras = array("h")
    muestras.frombytes(proc.stdout[: len(proc.stdout) // 2 * 2])
    if not muestras:
        return None
    if not ancho:
        ancho = int(min(24000, max(1600, len(muestras) / 4000 * 25)))
    paso = max(1, len(muestras) // ancho)
    picos = []
    for i in range(ancho):
        trozo = muestras[i * paso:(i + 1) * paso]
        picos.append(max(max(trozo), -min(trozo)) if trozo else 0)
    tope = max(picos) or 1
    img = Image.new("RGB", (ancho, alto), fondo)
    d = ImageDraw.Draw(img)
    mitad = alto / 2
    for x, pico in enumerate(picos):
        h = max(0.6, (pico / tope) ** 0.85 * (mitad - 4))   # un poco de realce en lo suave
        d.line([(x, mitad - h), (x, mitad + h)], fill=color)
    return img


def _segundos(valor):
    """'87.4' o '00:01:27.400000000' (la etiqueta DURATION de mkv/webm) -> 87.4; None si no se sabe."""
    try:
        if valor is None:
            return None
        if ":" in str(valor):
            h, m, seg = str(valor).split(":")
            return int(h) * 3600 + int(m) * 60 + float(seg)
        return float(valor)
    except (TypeError, ValueError):
        return None


def duraciones_pistas(ruta, ffmpeg=FFMPEG):
    """{'video': s, 'audio': s} con lo que dura cada pista del archivo (falta la que no hay o no
    se pudo medir). Las portadas incrustadas no cuentan como video."""
    ffprobe = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + EXE)
    if not os.path.isfile(ffprobe):
        ffprobe = "ffprobe"
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                            "stream=codec_type,duration:stream_tags=DURATION:stream_disposition=attached_pic",
                            "-of", "json", ruta], capture_output=True, text=True, timeout=30,
                           creationflags=NO_WINDOW)
        pistas = json.loads(r.stdout or "{}").get("streams") or []
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    durs = {}
    for p in pistas:
        tipo = p.get("codec_type")
        if tipo not in ("video", "audio") or (p.get("disposition") or {}).get("attached_pic"):
            continue
        d = _segundos(p.get("duration")) or _segundos((p.get("tags") or {}).get("DURATION"))
        if d and tipo not in durs:
            durs[tipo] = d
    return durs


def audio_cortado(durs):
    """True si el archivo tiene audio pero termina bastante antes que el video: pasa cuando se corta
    la conexión del audio mientras se baja un recorte (ffmpeg lo toma como el final y no da error)."""
    v, a = durs.get("video"), durs.get("audio")
    return bool(v and a) and a < v - max(1.0, 0.02 * v)
