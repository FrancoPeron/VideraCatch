"""Lo que cambia entre Windows y Mac: nombres de programas, carpetas, abrir archivos, fuentes.

El resto del programa no pregunta en qué sistema corre: usa esto.
"""

import os
import subprocess
import sys

ES_WIN = os.name == "nt"
ES_MAC = sys.platform == "darwin"

EXE = ".exe" if ES_WIN else ""                 # extensión de los programas (yt-dlp.exe / yt-dlp)
NO_WINDOW = subprocess.CREATE_NO_WINDOW if ES_WIN else 0

# Fuentes: Segoe UI en Windows; en Mac, Helvetica Neue (está en todas las versiones)
FUENTE = "Segoe UI" if ES_WIN else ("Helvetica Neue" if ES_MAC else "DejaVu Sans")
FUENTE_MONO = "Consolas" if ES_WIN else ("Menlo" if ES_MAC else "DejaVu Sans Mono")

# Rueda del mouse: en Windows cada «clic» trae delta ±120; en Mac llega de a 1 (más fino)
DELTA_RUEDA = 120 if ES_WIN else 1

# Clic derecho: Button-3 en Windows; en Mac (Tk de Aqua) es Button-2
CLIC_DERECHO = "<Button-3>" if not ES_MAC else "<Button-2>"


def carpeta_datos(app):
    """Donde se guardan las preferencias, el historial y la sesión."""
    if ES_WIN:
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), app)
    if ES_MAC:
        return os.path.join(os.path.expanduser("~/Library/Application Support"), app)
    return os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), app)


def carpeta_usuario(cual):
    """Videos o Música del usuario (en Mac: Películas y Música)."""
    casa = os.path.expanduser("~")
    if ES_MAC:
        return os.path.join(casa, "Movies" if cual == "videos" else "Music")
    return os.path.join(casa, "Videos" if cual == "videos" else "Music")


def abrir(ruta):
    """Abre un archivo o carpeta con el programa predeterminado."""
    if ES_WIN:
        os.startfile(ruta)
    elif ES_MAC:
        subprocess.Popen(["open", ruta])
    else:
        subprocess.Popen(["xdg-open", ruta])


def mostrar_en_carpeta(ruta):
    """Abre la carpeta con el archivo seleccionado (Explorador / Finder)."""
    if ES_WIN:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(ruta)])
    elif ES_MAC:
        subprocess.Popen(["open", "-R", ruta])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(ruta)])


def nombre_programa(nombre):
    """«yt-dlp» -> «yt-dlp.exe» en Windows (para los mensajes)."""
    return nombre + EXE
