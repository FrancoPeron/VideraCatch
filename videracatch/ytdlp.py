"""Armado de comandos de yt-dlp y lectura de su salida."""

import re

from .config import FFMPEG_DIR, JS_ARGS, YTDLP

CALIDADES = {
    "Mejor calidad": "bv*+ba/b",
    "1080p": "bv*[height<=1080]+ba/b[height<=1080]",
    "720p": "bv*[height<=720]+ba/b[height<=720]",
    "480p": "bv*[height<=480]+ba/b[height<=480]",
    "Solo audio": "ba/b",
}
FORMATOS_VIDEO = ["mp4", "mkv", "webm"]
FORMATOS_AUDIO = ["mp3", "m4a", "wav"]

PISTAS_DESACTUALIZADO = ("needs to be reloaded", "Requested format is not available",
                         "Signature extraction failed", "nsig extraction failed", "Unable to extract")
MAX_INTENTOS = 3          # 1 intento normal + 2 reintentos por IPv4
INFO_TTL = 4 * 3600       # los links de YouTube dentro del JSON vencen a las ~6 h

ERROR_RED_RE = re.compile(r"HTTP [Ee]rror (5\d\d|403)|Server returned (5XX|403)", re.I)
PROG_RE = re.compile(r"^PROG\s+([\d.]+)%?\|(.*?)\|(.*)$")
TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")
PROG_TEMPLATE = ("download:PROG %(progress._percent_str)s|%(progress._speed_str)s"
                 "|%(progress._eta_str)s")


def formatos_para(calidad):
    return FORMATOS_AUDIO if calidad == "Solo audio" else FORMATOS_VIDEO


def _base(ipv4):
    cmd = [YTDLP, *JS_ARGS, "--no-playlist"]
    if ipv4:
        cmd.append("--force-ipv4")
    return cmd


def _ffmpeg():
    return ["--ffmpeg-location", FFMPEG_DIR] if FFMPEG_DIR else []


def fuente(url, info_json=None):
    """De dónde lee yt-dlp: el JSON ya extraído (rápido) o el link."""
    return ["--load-info-json", info_json] if info_json else [url]


def cmd_info(url, ipv4=False):
    return _base(ipv4) + ["--no-warnings", "-J", url]


def cmd_preview(origen, destino, ipv4=False):
    return (_base(ipv4)
            + ["--newline", "--no-part", "--no-warnings", "--progress",
               "-f", "bv*+ba/b", "-S", "res:360,ext:mp4:m4a", "--merge-output-format", "mp4",
               "-o", destino, "--print", "after_move:FILE %(filepath)s",
               "--progress-template", PROG_TEMPLATE]
            + _ffmpeg() + origen)


def cmd_descarga(origen, plantilla, calidad, formato, ipv4=False, seccion=None):
    cmd = _base(ipv4) + ["--newline", "--no-mtime", "--no-quiet",
                         "-f", CALIDADES[calidad], "-o", plantilla,
                         "--progress-template", PROG_TEMPLATE,
                         "--print", "after_move:FILE %(filepath)s"] + _ffmpeg()
    if calidad == "Solo audio":
        cmd += ["-x", "--audio-format", formato, "--audio-quality", "0"]
    else:
        # --remux-video garantiza la extensión elegida aunque el formato venga en un solo archivo
        cmd += ["--merge-output-format", formato, "--remux-video", formato]
        if formato == "mp4":
            cmd += ["-S", "res,ext:mp4:m4a"]
        elif formato == "webm":
            cmd += ["-S", "res,ext:webm:webm"]
    if seccion:
        ini, fin = seccion
        # Corte siempre exacto: re-codifica en los bordes para empezar y terminar justo ahí
        cmd += ["--download-sections", f"*{ini:.2f}-{fin:.2f}", "--force-keyframes-at-cuts"]
    return cmd + origen


def leer_info(data):
    """Extrae lo que la interfaz necesita del JSON de yt-dlp."""
    vid = re.sub(r"[^\w-]", "_", str(data.get("id") or ""))[:40] or "video"
    try:
        dur = float(data.get("duration") or 0) or None
    except (TypeError, ValueError):
        dur = None
    thumb = data.get("thumbnail")
    if not thumb and data.get("extractor_key") == "Youtube" and data.get("id"):
        thumb = f"https://i.ytimg.com/vi/{data['id']}/hqdefault.jpg"
    return {
        "titulo": data.get("title") or vid,
        "duracion": dur,
        "canal": data.get("uploader") or data.get("channel") or "",
        "thumb": thumb,
        "id": vid,
    }


def leer_progreso(linea):
    """'PROG  45.3%|1.2MiB/s|00:10' -> (45.3, '1.2MiB/s', '00:10') o None."""
    m = PROG_RE.match(linea.strip())
    if not m:
        return None
    try:
        pct = float(m.group(1))
    except ValueError:
        return None
    return pct, m.group(2).strip(), m.group(3).strip()


def leer_tiempo_ffmpeg(linea):
    t = TIME_RE.search(linea)
    if not t:
        return None
    return int(t.group(1)) * 3600 + int(t.group(2)) * 60 + float(t.group(3))
