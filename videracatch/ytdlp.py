"""Armado de comandos de yt-dlp y lectura de su salida."""

import itertools
import os
import re
import shutil
import urllib.parse

from .config import FFMPEG_DIR, JS_ARGS, TEMP_DIR, YTDLP

SOLO_AUDIO = "Solo audio"
# Lista mientras no hay video cargado; al leerlo se reemplaza por las que tiene de verdad
CALIDADES_BASE = ["2160p", "1440p", "1080p", "720p", "480p", "360p", SOLO_AUDIO]


def selector_calidad(calidad):
    """«1080p» -> el mejor video de hasta 1080 de alto + el mejor audio."""
    if calidad == SOLO_AUDIO:
        return "ba/b"
    m = re.match(r"(\d+)p", calidad or "")
    if not m:
        return "bv*+ba/b"
    h = m.group(1)
    return f"bv*[height<={h}]+ba/b[height<={h}]"


# Escalones estándar: (lado largo, lado corto) de cada calidad
_ESCALONES = [(7680, 4320), (5120, 2880), (3840, 2160), (2560, 1440), (1920, 1080),
              (1280, 720), (854, 480), (640, 360), (426, 240), (256, 144)]


def _escalon(w, h):
    """Nombre estándar de una resolución, como lo muestra YouTube: 3840×2026 -> '2160p'."""
    largo, corto = (max(w, h), min(w, h)) if w else (None, h)
    for lado_l, lado_c in _ESCALONES:
        if corto >= lado_c * 0.9 or (largo and largo >= lado_l * 0.9):
            return f"{lado_c}p"
    return None


def dimensiones_de(data):
    """Medidas reales de cada calidad, de mayor a menor: {'2160p': (3840, 2026), …}.
    El ancho es None si yt-dlp no lo informa."""
    dims = {}
    for f in data.get("formats") or []:
        h, w = f.get("height"), f.get("width")
        if not isinstance(h, (int, float)) or h < 100 or f.get("vcodec") in (None, "none"):
            continue
        w = int(w) if isinstance(w, (int, float)) and w > 0 else None
        nombre = _escalon(w, h)
        if nombre and (nombre not in dims or h > dims[nombre][1]):
            dims[nombre] = (w, int(h))
    orden = sorted(dims, key=lambda n: int(n[:-1]), reverse=True)
    return {n: dims[n] for n in orden}


def calidades_de(data):
    """Calidades del video, de mayor a menor: {'2160p': '2026p', '1440p': '1350p', …}.
    La clave es el nombre que se muestra; el valor, la altura real que se pide a yt-dlp."""
    return {n: f"{h}p" for n, (_w, h) in dimensiones_de(data).items()}


def medidas_finales(w, h, rect):
    """Medidas del video después del encuadre (mismo cálculo que el filtro de ffmpeg).
    `rect` = (x, y, ancho, alto) en 0..1, o None."""
    if not rect or not w or not h:
        return w, h
    return int(w * rect[2] / 2) * 2, int(h * rect[3] / 2) * 2


FORMATOS_VIDEO = ["mp4", "mkv", "webm"]

# Encuadre: relación ancho/alto del recorte de imagen (None = sin recortar)
ENCUADRES = {
    "Original": None,
    "9:16 · Celular": 9 / 16,
    "1:1 · Cuadrado": 1.0,
    "4:5 · Vertical": 4 / 5,
    "16:9 · Ancho": 16 / 9,
    "Libre": "libre",
}
FORMATOS_AUDIO = ["mp3", "m4a", "wav"]

PISTAS_DESACTUALIZADO = ("needs to be reloaded", "Requested format is not available",
                         "Signature extraction failed", "nsig extraction failed", "Unable to extract")
RECONECTAR = "-reconnect 1 -reconnect_streamed 1 -reconnect_on_network_error 1 -reconnect_delay_max 10"
MAX_INTENTOS = 3          # 1 intento normal + 2 reintentos por IPv4
INFO_TTL = 4 * 3600       # los links de YouTube dentro del JSON vencen a las ~6 h

ERROR_RED_RE = re.compile(r"HTTP [Ee]rror (5\d\d|403)|Server returned (5XX|403)", re.I)
PROG_RE = re.compile(r"^PROG\s+([\d.]+)%?\|(.*?)\|(.*)$")
TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")
PROG_TEMPLATE = ("download:PROG %(progress._percent_str)s|%(progress._speed_str)s"
                 "|%(progress._eta_str)s")


# ── Audio: calidades reales ───────────────────────────────────────────────

_EXT_CODEC = {"aac": "m4a", "opus": "opus", "mp3": "mp3", "vorbis": "ogg", "flac": "flac"}
_SEL_CODEC = {"aac": "mp4a", "opus": "opus", "mp3": "mp3", "vorbis": "vorbis", "flac": "flac"}
_MP3_KBPS = (96, 112, 128, 160, 192, 224, 256, 320)


def _codec(acodec):
    a = (acodec or "").lower()
    if a.startswith("mp4a") or a == "aac":
        return "aac"
    for c in ("opus", "mp3", "vorbis", "flac"):
        if a.startswith(c):
            return c
    return None


def audios_de(data):
    """Pistas de audio que ofrece el tema/video, de mejor a peor: [{'codec': 'aac', 'abr': 160}, …]."""
    mejores = {}
    for f in data.get("formats") or []:
        if f.get("vcodec") not in (None, "none"):
            continue                              # solo pistas de audio sueltas
        codec = _codec(f.get("acodec") or f.get("ext"))
        abr = f.get("abr") or f.get("tbr")
        if not codec or not isinstance(abr, (int, float)) or abr <= 0:
            continue
        mejores[codec] = max(mejores.get(codec, 0), round(abr))
    return sorted(({"codec": c, "abr": a} for c, a in mejores.items()), key=lambda x: -x["abr"])


def _op(label, ext, selector="ba/b", kbps=None, calidad=""):
    return {"label": label, "ext": ext, "selector": selector, "kbps": kbps, "calidad": calidad}


def opciones_audio(audios):
    """Formatos de salida con la calidad real que va a tener el archivo.
    «original» = se guarda la pista tal cual viene (sin volver a comprimir)."""
    if not audios:
        return [_op("MP3", "mp3"), _op("M4A", "m4a"), _op("WAV", "wav")]
    mejor = audios[0]
    por_codec = {a["codec"]: a["abr"] for a in audios}
    ext_mejor = _EXT_CODEC[mejor["codec"]]
    ops = [_op(f"{ext_mejor.upper()} · {mejor['abr']} kbps · original", ext_mejor,
               f"ba[acodec^={_SEL_CODEC[mejor['codec']]}]/ba/b", None, f"{mejor['abr']} kbps")]
    if ext_mejor != "mp3":
        if "mp3" in por_codec:
            k = por_codec["mp3"]
            ops.append(_op(f"MP3 · {k} kbps · original", "mp3", "ba[acodec^=mp3]/ba/b", None, f"{k} kbps"))
        else:                                     # misma calidad que el original (259 -> 256, no 320)
            k = min(_MP3_KBPS, key=lambda x: abs(x - mejor["abr"]))
            ops.append(_op(f"MP3 · {k} kbps", "mp3", "ba/b", k, f"{k} kbps"))
    if ext_mejor != "m4a":
        if "aac" in por_codec:
            k = por_codec["aac"]
            ops.append(_op(f"M4A · {k} kbps · original", "m4a", "ba[acodec^=mp4a]/ba/b", None, f"{k} kbps"))
        else:
            k = max(96, round(mejor["abr"] / 32) * 32)
            ops.append(_op(f"M4A · {k} kbps", "m4a", "ba/b", k, f"{k} kbps"))
    ops.append(_op("WAV · sin compresión", "wav", "ba/b", None, "1411 kbps (PCM)"))
    return ops


# Navegadores de los que se pueden leer las cookies (YouTube Premium -> audio AAC 256 kbps)
COOKIES = None          # navegador elegido ("firefox", "chrome"…) o None


def set_cookies(navegador):
    global COOKIES
    nav = (navegador or "").strip().lower()
    COOKIES = nav if nav and nav != "ninguna" else None


ARCHIVO_COOKIES = None  # cookies exportadas al iniciar sesión (tienen prioridad sobre el navegador)
_copias = itertools.count(1)


PERFIL_NAVEGADOR = None  # perfil tipo Firefox con la sesión (se lee directo, siempre al día)


def set_perfil_navegador(perfil):
    global PERFIL_NAVEGADOR
    PERFIL_NAVEGADOR = perfil if perfil and os.path.isdir(perfil) else None


def set_archivo_cookies(ruta):
    global ARCHIVO_COOKIES
    ARCHIVO_COOKIES = ruta if ruta and os.path.isfile(ruta) else None


def _cookies_args():
    """yt-dlp reescribe el archivo de cookies al terminar: cada proceso usa su propia copia
    para que dos descargas a la vez no lo pisen."""
    if PERFIL_NAVEGADOR:
        return ["--cookies-from-browser", f"firefox:{PERFIL_NAVEGADOR}::none"]   # sin contenedores
    if ARCHIVO_COOKIES and os.path.isfile(ARCHIVO_COOKIES):
        os.makedirs(TEMP_DIR, exist_ok=True)
        copia = os.path.join(TEMP_DIR, f"cookies_{next(_copias)}.txt")
        try:
            shutil.copyfile(ARCHIVO_COOKIES, copia)
            return ["--cookies", copia]
        except OSError:
            pass
    if COOKIES:
        return ["--cookies-from-browser", COOKIES]
    return []


def tiene_cookies(cmd):
    return "--cookies-from-browser" in cmd or "--cookies" in cmd


def es_error_cookies(texto):
    t = (texto or "").lower()
    return "cookie" in t and any(k in t for k in ("could not", "failed", "decrypt", "copy", "permission"))


def sin_cookies(cmd):
    """El mismo comando sin cookies (para SoundCloud, o si la sesión falla)."""
    for opcion in ("--cookies-from-browser", "--cookies"):
        if opcion in cmd:
            i = cmd.index(opcion)
            cmd = cmd[:i] + cmd[i + 2:]
    return cmd


def para_youtube(url="", fuente=""):
    """True si el pedido es de YouTube / YouTube Music (lo único que usa la sesión del navegador)."""
    return fuente in ("YouTube", "YouTube Music") or es_youtube(url or "")


def _base(ipv4):
    cmd = [YTDLP, *JS_ARGS, "--no-playlist"]
    cmd += _cookies_args()
    if ipv4:
        cmd.append("--force-ipv4")
    return cmd


# Portada cuadrada (recorta el centro: saca las barras de las miniaturas de YouTube)
_PORTADA_CUADRADA = ("ThumbnailsConvertor+ffmpeg_o:-c:v mjpeg -vf "
                     "crop=\"'if(gt(ih,iw),iw,ih)':'if(gt(iw,ih),ih,iw)'\"")
_SIN_PORTADA = ("wav",)          # formatos donde no se puede incrustar imagen


def _ffmpeg():
    return ["--ffmpeg-location", FFMPEG_DIR] if FFMPEG_DIR else []


def fuente(url, info_json=None):
    """De dónde lee yt-dlp: el JSON ya extraído (rápido) o el link."""
    return ["--load-info-json", info_json] if info_json else [url]


def cmd_info(url, ipv4=False):
    return _base(ipv4) + ["--no-warnings", "-J", url]


def cmd_preview(origen, destino, ipv4=False, alto=720):
    """Copia para el editor, en la calidad de visualización elegida (`alto`: lado corto en px)."""
    return (_base(ipv4)
            + ["--newline", "--no-part", "--no-warnings", "--progress",
               # El audio de la vista previa es solo para escuchar mientras se edita: el más liviano
               # H.264 (no AV1): se decodifica mucho más rápido al mover el cabezal, reproducir y seguir
               "-f", "bv[ext=mp4]+ba[abr<80][protocol^=http]/bv[ext=mp4]+ba[abr<140][protocol^=http]/bv*+ba/b",
               "-S", f"res:{int(alto)},vcodec:avc,ext:mp4:m4a", "--merge-output-format", "mp4",
               "-o", destino, "--print", "after_move:FILE %(filepath)s",
               "--progress-template", PROG_TEMPLATE]
            + _ffmpeg() + origen)


def cmd_descarga(origen, plantilla, calidad, formato, ipv4=False, seccion=None, opcion_audio=None):
    """`opcion_audio`: una entrada de opciones_audio() (elige la pista y la tasa de compresión)."""
    selector = opcion_audio["selector"] if calidad == SOLO_AUDIO and opcion_audio else selector_calidad(calidad)
    cmd = _base(ipv4) + ["--newline", "--no-mtime", "--no-quiet",
                         "-f", selector, "-o", plantilla,
                         "--progress-template", PROG_TEMPLATE,
                         "--print", "after_move:FILE %(filepath)s"] + _ffmpeg()
    if calidad == SOLO_AUDIO:
        kbps = opcion_audio.get("kbps") if opcion_audio else None
        # Con «original» yt-dlp solo cambia el contenedor; si no, comprime a la tasa elegida
        nombre = {"ogg": "vorbis"}.get(formato, formato)     # yt-dlp llama «vorbis» al .ogg
        cmd += ["-x", "--audio-format", nombre, "--audio-quality", f"{kbps}K" if kbps else "0",
                "--embed-metadata"]                  # título, artista, álbum, año…
        if formato not in _SIN_PORTADA:
            cmd += ["--embed-thumbnail", "--convert-thumbnails", "jpg", "--ppa", _PORTADA_CUADRADA]
    else:
        # Un tramo se guarda siempre en mp4 (es un archivo intermedio, ver abajo). Si no,
        # --remux-video garantiza la extensión elegida aunque el formato venga en un solo archivo
        contenedor = "mp4" if seccion else formato
        cmd += ["--merge-output-format", contenedor, "--remux-video", contenedor]
        if formato == "mp4":
            cmd += ["-S", "res,ext:mp4:m4a"]
        elif formato == "webm":
            cmd += ["-S", "res,ext:webm:webm"]
    if seccion:
        ini, fin = seccion
        # Se baja el tramo tal cual, sin comprimir de nuevo (rápido y sin perder calidad). El video
        # no se puede cortar en cualquier cuadro sin re-comprimir: el archivo arranca en el cuadro
        # completo anterior y el mp4 marca `ini` como su segundo 0 (lo anterior queda oculto).
        # El corte exacto lo hace después cmd_corte, sobre el archivo ya bajado.
        # (El audio no necesita nada de eso: cada pedacito se puede cortar donde sea.)
        cmd += ["--download-sections", f"*{ini:.2f}-{fin:.2f}"]
        # El tramo lo baja ffmpeg leyendo imagen y audio por conexiones aparte: si una se corta,
        # lo toma como el final y el archivo queda mudo desde ahí. Que se reconecte en vez de cortar.
        cmd += ["--downloader-args", "ffmpeg_i:" + RECONECTAR]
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
        "aspecto": _aspecto(data),
        "calidades": calidades_de(data),          # dict: nombre visible -> altura real
        "dimensiones": dimensiones_de(data),      # dict: nombre visible -> (ancho, alto)
        "audios": audios_de(data),
        "stream_audio": stream_audio(data),
        "vistas": vistas_de(data),                # calidades para ver (vista previa y editor)
        "streams": {v: stream_cuadros(data, int(v[:-1])) for v in VISTAS},
    }


VISTAS = ["1080p", "720p", "480p", "360p"]      # calidades para ver (de mayor a menor, como el menú)
VISTA_DEFECTO = "720p"                          # HD
VISTA_ALTO = 720


def _lado_corto(f):
    h, w = f.get("height") or 0, f.get("width") or 0
    return min(h, w) if h and w else h


def vistas_de(data):
    """Calidades para ver que tiene el video: hasta su resolución real (y como mínimo 360p)."""
    lados = [_lado_corto(f) for f in data.get("formats") or [] if f.get("vcodec") not in (None, "none")]
    tope = max(lados, default=0)
    return [v for v in VISTAS if int(v[:-1]) <= tope * 1.05] or VISTAS[-1:]


def vista_para(disponibles, pedida):
    """La calidad pedida si está; si no, la más alta que no la pase (o la más baja que haya)."""
    if pedida in disponibles:
        return pedida
    alto = lambda v: int(v[:-1])                    # noqa: E731
    debajo = [v for v in disponibles if alto(v) <= alto(pedida)]
    return max(debajo, key=alto) if debajo else min(disponibles, key=alto)


def stream_cuadros(data, alto_max=VISTA_ALTO):
    """(url, user-agent) de un formato con video de hasta `alto_max` que ffmpeg puede leer
    salteando (http, no m3u8): la vista previa se reproduce de acá sin bajar nada, y en el editor
    se ven los cuadros mientras baja la copia de edición. None si no hay."""
    candidatos = []
    for f in data.get("formats") or []:
        if (f.get("vcodec") in (None, "none") or not f.get("url") or not f.get("height")
                or f.get("protocol") not in ("https", "http")):
            continue
        h = _lado_corto(f)                                          # «720p» también en videos verticales
        avc = str(f.get("vcodec") or "").startswith("avc")         # H.264: se decodifica rápido
        candidatos.append((h <= alto_max, h if h <= alto_max else -h, avc, f))
    if not candidatos:
        return None
    f = max(candidatos, key=lambda c: c[:3])[3]
    return f["url"], (f.get("http_headers") or {}).get("User-Agent")


def stream_audio(data, hls=False):
    """Link directo al audio para la vista previa: calidad normal (~128 kbps), no la máxima.
    Con hls=True también sirve una lista m3u8 (SoundCloud a veces solo tiene esas)."""
    protocolos = ("https", "http") + (("m3u8_native", "m3u8") if hls else ())
    candidatos = []
    for f in data.get("formats") or []:
        if (f.get("acodec") in (None, "none") or f.get("vcodec") not in (None, "none") or not f.get("url")
                or f.get("protocol") not in protocolos):
            continue
        abr = f.get("abr") or 0
        candidatos.append((f.get("protocol") in ("https", "http"), abr <= 170, abr if abr <= 170 else -abr,
                           f.get("ext") == "m4a", f))
    if candidatos:
        return max(candidatos, key=lambda c: c[:4])[4]["url"]
    # Sin audio aparte: un formato que traiga los dos (p. ej. los «progresivos»)
    juntos = [f for f in data.get("formats") or [] if f.get("acodec") not in (None, "none")
              and f.get("vcodec") not in (None, "none") and f.get("url")
              and f.get("protocol") in ("https", "http")]
    return min(juntos, key=lambda f: f.get("height") or 0)["url"] if juntos else None


def _aspecto(data):
    try:
        w, h = float(data.get("width") or 0), float(data.get("height") or 0)
        return w / h if w > 0 and h > 0 else None
    except (TypeError, ValueError):
        return None


def filtro_encuadre(rect):
    """Filtro de ffmpeg que recorta el rectángulo `rect` = (x, y, ancho, alto) en 0..1.
    Medidas pares (x264); x + ancho nunca se pasa del borde porque todo se redondea hacia abajo."""
    x, y, w, h = (min(1.0, max(0.0, v)) for v in rect)
    w, h = min(w, 1 - x), min(h, 1 - y)
    return (f"crop=w=trunc(iw*{w:.6f}/2)*2:h=trunc(ih*{h:.6f}/2)*2"
            f":x=trunc(iw*{x:.6f}):y=trunc(ih*{y:.6f})")


def cmd_corte(ffmpeg, entrada, salida, formato, desde=0.0, dur=None, rect=None, filtro=None):
    """Una sola pasada de ffmpeg sobre el archivo ya bajado: corta el tramo exacto (`desde`,
    `dur` segundos) y, si hay encuadre (`rect`, o `filtro` para el que se mueve siguiendo algo),
    recorta la imagen. Re-codifica el video una sola vez y con buena calidad; el audio se copia
    (salvo al cortar en mkv o webm, ver abajo)."""
    if formato == "webm":
        video = ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-row-mt", "1",
                 "-deadline", "good", "-cpu-used", "4"]
    else:
        video = ["-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p"]
    extra = ["-movflags", "+faststart"] if formato == "mp4" else []
    vf = filtro or (filtro_encuadre(rect) if rect else None)
    cmd = [ffmpeg, "-v", "error", "-y", "-nostats", "-progress", "pipe:1"]
    if desde > 0:
        cmd += ["-ss", f"{desde:.3f}"]          # antes de -i: salta rápido y corta en el cuadro justo
    cmd += ["-i", entrada]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-map", "0:v:0", "-map", "0:a?"]
    if vf:
        cmd += ["-vf", vf]
    if dur and formato != "mp4":
        # El tramo bajado trae ~1 s de audio previo marcado como oculto: el mp4 lo respeta al
        # copiar, mkv y webm no (quedaría ese segundo de más al principio). Ahí se re-comprime.
        audio = ["-c:a", "libopus", "-b:a", "160k"] if formato == "webm" else ["-c:a", "aac", "-b:a", "192k"]
    else:
        audio = ["-c:a", "copy"]
    return cmd + video + audio + extra + [salida]


# ── Búsqueda de audio ─────────────────────────────────────────────────────

FUENTES_AUDIO = {"SoundCloud": "scsearch", "YouTube": "ytsearch"}
MAX_RESULTADOS = 10                 # por fuente (se busca en las dos a la vez)

_RUIDO_TITULO = re.compile(
    r"[\(\[][^\)\]]*(official|oficial|video|v[ií]deo|audio|lyric|letra|visuali[sz]er|hd|4k|mv|"
    r"clip|remaster)[^\)\]]*[\)\]]", re.I)


def es_link(texto):
    return bool(re.match(r"https?://", texto.strip(), re.I))


def es_youtube(url):
    return bool(re.match(r"https?://([\w-]+\.)?(youtube\.com|youtu\.be)/", url.strip(), re.I))


def es_tema_soundcloud(url):
    """Link de un tema de SoundCloud (no un perfil ni un set)."""
    m = re.match(r"https?://(?:www\.|m\.)?soundcloud\.com/([^/?#]+)/([^/?#]+)", url.strip(), re.I)
    return bool(m) and m.group(2).lower() not in ("sets", "tracks", "albums", "likes", "reposts",
                                                   "popular-tracks", "followers", "following")


def es_lista_youtube(url):
    """Link de una lista de YouTube (no un video suelto que además trae «list=»)."""
    return es_youtube(url) and ("/playlist" in url or ("list=" in url and "v=" not in url))


def limpiar_titulo(titulo):
    """«Artista - Tema (Official Video) [HD]» -> «Artista - Tema» (para buscarlo en otro sitio)."""
    t = _RUIDO_TITULO.sub("", titulo)
    return re.sub(r"\s{2,}", " ", t).strip(" -|·") or titulo


def cmd_buscar(consulta, fuente, ipv4=False):
    """Lista rápida (sin entrar a cada tema): una búsqueda o un link (tema, lista o set)."""
    consulta = consulta.strip()
    tope = "50"
    if es_link(consulta):
        objetivo = consulta
    elif fuente == "YouTube Music":           # sección «Canciones» de YouTube Music
        objetivo = "https://music.youtube.com/search?q=" + urllib.parse.quote_plus(consulta) + "#songs"
        tope = str(MAX_RESULTADOS)
    else:
        objetivo = f"{FUENTES_AUDIO.get(fuente, 'scsearch')}{MAX_RESULTADOS}:{consulta}"
    return _base(ipv4) + ["--no-warnings", "--flat-playlist", "-J", "--playlist-end", tope, objetivo]


def _mas_grande(e):
    """La miniatura de mayor tamaño que informa yt-dlp (para la portada grande)."""
    thumbs = [t for t in (e.get("thumbnails") or []) if t.get("url")]
    medidas = [t for t in thumbs if t.get("width")]
    if medidas:
        return max(medidas, key=lambda t: t["width"] * (t.get("height") or t["width"]))["url"]
    return None


def agrandar_portada(url):
    """La misma imagen pedida en alta resolución, según el servicio (o None si no se sabe)."""
    if not url:
        return None
    if "sndcdn.com" in url:                       # SoundCloud: -large (100 px) -> -t500x500
        grande = re.sub(r"-(?:large|small|tiny|mini|badge|crop|t\d+x\d+)(\.\w+)(\?.*)?$", r"-t500x500\1", url)
        return grande if grande != url else None
    if "googleusercontent.com" in url or "ggpht.com" in url:   # YouTube Music: =w120-h120… -> =w544-h544
        grande = re.sub(r"=w\d+-h\d+", "=w544-h544", url)
        grande = re.sub(r"=s\d+(?=[-?]|$)", "=s544", grande)
        return grande if grande != url else None
    m = re.match(r"(https?://i\d?\.ytimg\.com/vi(?:_webp)?/[^/]+/)[^/?]+", url)
    if m:                                         # YouTube: la de máxima resolución
        return m.group(1).replace("/vi_webp/", "/vi/") + "maxresdefault.jpg"
    return None


def portadas_hd(pista):
    """URLs para probar, de la mejor a la peor, para la portada grande de un tema."""
    urls = []
    for u in (pista.get("thumb_hd"), pista.get("thumb")):
        for c in (agrandar_portada(u), u):
            if c and c not in urls:
                urls.append(c)
    yt = re.match(r"(https?://i\d?\.ytimg\.com/vi/[^/]+/)", urls[0]) if urls else None
    if yt and yt.group(1) + "hqdefault.jpg" not in urls:      # si no hay maxres, la hq (480 px)
        urls.insert(1, yt.group(1) + "hqdefault.jpg")
    return urls


def _miniatura(e):
    """La miniatura más chica que siga viéndose bien (≥ 60 px), o la que haya."""
    thumbs = [t for t in (e.get("thumbnails") or []) if t.get("url")]
    medidas = [t for t in thumbs if (t.get("width") or 0) >= 60]
    if medidas:
        return min(medidas, key=lambda t: t["width"])["url"]
    return e.get("thumbnail") or (thumbs[-1]["url"] if thumbs else None)


_SOLO_AUDIO_FUENTES = ("soundcloud", "bandcamp", "audiomack", "mixcloud")


def tiene_video(pista):
    """False para servicios que son solo audio (SoundCloud, Bandcamp…)."""
    f = (pista.get("fuente") or "").lower()
    u = (pista.get("url") or "").lower()
    return not any(k in f or k in u for k in _SOLO_AUDIO_FUENTES)


def es_video(pista):
    """Resultado que se abre en la vista Video (un video de YouTube u otro sitio de video);
    YouTube Music y los servicios de audio van a la vista Audio."""
    return tiene_video(pista) and pista.get("fuente") != "YouTube Music" and "music.youtube" not in (
        pista.get("url") or "")


def leer_resultados(data, fuente=""):
    """JSON de yt-dlp (búsqueda, lista o un solo tema) -> [{url, titulo, artista, duracion, thumb, fuente}]."""
    entradas = data.get("entries") if data.get("_type") == "playlist" else [data]
    pistas = []
    for e in entradas or []:
        if not isinstance(e, dict):
            continue
        url = e.get("webpage_url") or e.get("url")
        if not url:
            continue
        try:
            dur = float(e.get("duration") or 0) or None
        except (TypeError, ValueError):
            dur = None
        clave = (e.get("ie_key") or e.get("extractor_key") or "").lower()
        if "music.youtube" in url:
            origen = "YouTube Music"
        elif "soundcloud" in clave or "soundcloud" in url:
            origen = "SoundCloud"
        elif "youtu" in clave or "youtu" in url:
            origen = "YouTube"
        else:
            origen = fuente or (e.get("ie_key") or "")
        thumb = _miniatura(e)
        if not thumb and origen.startswith("YouTube") and e.get("id"):
            thumb = f"https://i.ytimg.com/vi/{e['id']}/hqdefault.jpg"
        pistas.append({
            "url": url,
            "titulo": e.get("title") or e.get("track") or url,
            "artista": e.get("artist") or e.get("uploader") or e.get("channel") or "",
            "duracion": dur,
            "thumb": thumb,
            "thumb_hd": _mas_grande(e),
            "fuente": origen,
        })
    return pistas


def cmd_audio_editor(origen, destino, ipv4=False):
    """Baja la pista de audio tal cual (para dibujar la onda y escucharla en el editor)."""
    return (_base(ipv4)
            + ["--newline", "--no-part", "--no-warnings", "--progress", "-f", "ba[protocol^=http]/ba/b",
               "-o", destino, "--print", "after_move:FILE %(filepath)s",
               "--progress-template", PROG_TEMPLATE]
            + _ffmpeg() + origen)


def cmd_escucha(url, ipv4=False):
    """yt-dlp manda el audio a la salida estándar (para la pre-escucha)."""
    return (_base(ipv4) + ["--no-warnings", "-q", "--no-part", "-f", "ba[protocol^=http]/ba/b", "-o", "-"]
            + _ffmpeg() + [url])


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
