"""Rutas, herramientas externas y preferencias del usuario."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

APP = "VideraCatch"

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)          # donde están yt-dlp, ffmpeg…
    RES_DIR = getattr(sys, "_MEIPASS", BASE_DIR)        # recursos empaquetados
else:
    BASE_DIR = RES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

WORDMARK_PNG = os.path.join(RES_DIR, "assets", "wordmark.png")
ICONO = os.path.join(RES_DIR, "assets", "videracatch.ico")

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _bin(nombre):
    local = os.path.join(BASE_DIR, nombre + ".exe")
    return local if os.path.isfile(local) else (shutil.which(nombre) or nombre)


YTDLP = _bin("yt-dlp")
FFMPEG = _bin("ffmpeg")
FFMPEG_DIR = os.path.dirname(FFMPEG) if os.path.isfile(FFMPEG) else None


def _js_runtime_args():
    """yt-dlp necesita un motor JS para YouTube. Usa el deno.exe incluido; si no, Node."""
    deno_local = os.path.join(BASE_DIR, "deno.exe")
    if os.path.isfile(deno_local):
        return ["--js-runtimes", f"deno:{deno_local}"]
    if shutil.which("deno"):
        return []
    node = shutil.which("node")
    return ["--js-runtimes", f"node:{node}"] if node else []


JS_ARGS = _js_runtime_args()

APPDATA = os.environ.get("APPDATA", os.path.expanduser("~"))
CONFIG_DIR = os.path.join(APPDATA, APP)
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
TEMP_RAIZ = os.path.join(tempfile.gettempdir(), APP)
TEMP_DIR = os.path.join(TEMP_RAIZ, str(os.getpid()))


def _carpeta_conocida(guid_txt, defecto):
    """Ruta real de una carpeta de Windows (aunque el usuario la haya movido)."""
    if os.name == "nt":
        try:
            import ctypes
            import uuid
            guid = ctypes.create_string_buffer(uuid.UUID(guid_txt).bytes_le)
            ruta = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(ruta)) == 0:
                valor = ruta.value
                ctypes.windll.ole32.CoTaskMemFree(ruta)
                if valor:
                    return valor
        except (OSError, AttributeError, ValueError):
            pass
    return defecto


def carpeta_videos():
    """Carpeta «Videos» del usuario: destino por defecto de las descargas."""
    return _carpeta_conocida("{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
                             os.path.join(os.path.expanduser("~"), "Videos"))


def carpeta_musica():
    """Carpeta «Música» del usuario: destino por defecto de los audios."""
    return _carpeta_conocida("{4BD8D571-6D19-48D3-BE97-422220080E43}",
                             os.path.join(os.path.expanduser("~"), "Music"))


def cargar_config():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_config(data):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = CONFIG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG_FILE)            # escritura atómica
    except OSError:
        pass


def limpiar_temporales_viejos(edad=12 * 3600):
    """Borra carpetas temporales de sesiones anteriores que se cerraron mal."""
    ahora = time.time()
    try:
        entradas = list(os.scandir(TEMP_RAIZ))
    except OSError:
        return
    for e in entradas:
        try:
            if e.is_dir() and e.path != TEMP_DIR and ahora - e.stat().st_mtime > edad:
                shutil.rmtree(e.path, ignore_errors=True)
        except OSError:
            pass
