"""
VideraCatch — descargá videos de YouTube y, si querés, recortalos con un editor visual.

Necesita al lado del programa: yt-dlp.exe, ffmpeg.exe y deno.exe
(si no están, los busca en el PATH).
"""

import io
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageEnhance, ImageTk

APP = "VideraCatch"

# ──────────────────────────────────────────────────────────────────────────
# Rutas y configuración
# ──────────────────────────────────────────────────────────────────────────

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)          # donde están yt-dlp, ffmpeg…
    RES_DIR = getattr(sys, "_MEIPASS", BASE_DIR)        # recursos empaquetados
else:
    BASE_DIR = RES_DIR = os.path.dirname(os.path.abspath(__file__))

WORDMARK_PNG = os.path.join(RES_DIR, "assets", "wordmark.png")
ICONO = os.path.join(RES_DIR, "assets", "videracatch.ico")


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
TEMP_DIR = os.path.join(tempfile.gettempdir(), APP, str(os.getpid()))

CARPETA_PREFERIDA = r"D:\Descargas"
if os.path.isdir(CARPETA_PREFERIDA) or os.path.isdir(os.path.dirname(CARPETA_PREFERIDA)):
    DESCARGAS_DEFAULT = CARPETA_PREFERIDA
else:
    DESCARGAS_DEFAULT = os.path.join(os.path.expanduser("~"), "Downloads")

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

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
ERROR_RED_RE = re.compile(r"HTTP [Ee]rror (5\d\d|403)|Server returned (5XX|403)", re.I)
PROG_RE = re.compile(r"^PROG\s+([\d.]+)%?\|(.*?)\|(.*)$")
TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")

FPS_PREVIEW = 25
MIN_SELECCION = 0.5       # segundos


def cargar_config():
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def guardar_config(data):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


# ──────────────────────────────────────────────────────────────────────────
# Utilidades
# ──────────────────────────────────────────────────────────────────────────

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
    if any(v < 0 for v in valores) or any(v >= 60 for v in valores[1:]):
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
    segundos = max(0.0, segundos)
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    s = f"{s:04.1f}"
    return f"{int(h)}:{int(m):02d}:{s}" if h >= 1 else f"{int(m)}:{s}"


def nombre_seguro(nombre):
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nombre).strip().rstrip(".")
    return nombre[:150]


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
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGB")


def frame_en(ruta, t, alto=None):
    """Extrae un fotograma de un archivo local en el segundo t."""
    cmd = [FFMPEG, "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", ruta, "-frames:v", "1"]
    if alto:
        cmd += ["-vf", f"scale=-2:{alto}"]
    cmd += ["-f", "image2pipe", "-c:v", "bmp", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=20, creationflags=NO_WINDOW)
    if not r.stdout:
        return None
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


# ──────────────────────────────────────────────────────────────────────────
# Tema
# ──────────────────────────────────────────────────────────────────────────

BG = "#0e0e10"
SURFACE = "#17171a"
SURFACE_2 = "#1f1f23"
BORDER = "#2a2a30"
TEXT = "#ededef"
MUTED = "#8b8b93"
FAINT = "#5a5a62"
ACCENT = "#f2f2f4"         # botón principal blanco, como el logo
ACCENT_HOVER = "#d0d0d6"
SEL = "#f5c518"            # amarillo de selección, estilo editor
OK = "#4ade80"
ERR = "#f87171"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ──────────────────────────────────────────────────────────────────────────
# Reproductor (canvas que muestra imágenes y fotogramas)
# ──────────────────────────────────────────────────────────────────────────

class Pantalla(tk.Canvas):
    def __init__(self, master, **kw):
        super().__init__(master, bg="#000000", highlightthickness=0, **kw)
        self._src = None          # imagen PIL a mostrar (se ajusta al tamaño)
        self._photo = None
        self._mensaje = ""
        self.bind("<Configure>", lambda _e: self._dibujar())

    def mostrar(self, img):
        self._src = img
        self._dibujar()

    def mensaje(self, texto):
        self._mensaje = texto
        self._dibujar()

    def tamano(self):
        return max(2, self.winfo_width()), max(2, self.winfo_height())

    def mostrar_frame(self, img):
        """Rápido: para reproducción (la imagen ya viene al tamaño justo)."""
        self._src = img
        if self._photo is not None and (self._photo.width(), self._photo.height()) == img.size \
                and not self._mensaje:
            self._photo.paste(img)
        else:
            self._dibujar()

    def _dibujar(self):
        self.delete("all")
        w, h = self.tamano()
        if self._src is not None:
            iw, ih = self._src.size
            esc = min(w / iw, h / ih)
            nw, nh = max(1, int(iw * esc)), max(1, int(ih * esc))
            img = self._src if (nw, nh) == self._src.size else self._src.resize((nw, nh), Image.BILINEAR)
            self._photo = ImageTk.PhotoImage(img)
            self.create_image(w // 2, h // 2, image=self._photo)
        if self._mensaje:
            self.create_rectangle(0, h // 2 - 22, w, h // 2 + 22, fill="#000000", outline="",
                                  stipple="gray50" if self._src is not None else "")
            self.create_text(w // 2, h // 2, text=self._mensaje, fill=TEXT,
                             font=("Segoe UI", 11))


# ──────────────────────────────────────────────────────────────────────────
# Línea de tiempo con tiras de fotogramas y manijas de recorte
# ──────────────────────────────────────────────────────────────────────────

class LineaDeTiempo(tk.Canvas):
    PAD = 16
    TOP = 22
    STRIP_H = 54
    ALTO = 104

    def __init__(self, master, al_cambiar, al_mover_cabezal):
        super().__init__(master, bg=SURFACE, highlightthickness=0, height=self.ALTO)
        self.al_cambiar = al_cambiar                # (ini, fin, cual) mientras se arrastra
        self.al_mover_cabezal = al_mover_cabezal    # (t, soltado)
        self.dur = None
        self.ini = 0.0
        self.fin = 0.0
        self.cabezal = 0.0
        self.tira = None              # PIL con los fotogramas
        self._cache = (None, None, None)  # (ancho, base, oscura)
        self._imgs = []
        self._arrastre = None
        self.bind("<Configure>", lambda _e: self.dibujar())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._mover)
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<Motion>", self._hover)

    # Coordenadas
    def _x0x1(self):
        return self.PAD, max(self.PAD + 10, self.winfo_width() - self.PAD)

    def _x(self, t):
        x0, x1 = self._x0x1()
        return x0 + (t / self.dur) * (x1 - x0) if self.dur else x0

    def _t(self, x):
        x0, x1 = self._x0x1()
        return max(0.0, min(self.dur, (x - x0) / (x1 - x0) * self.dur)) if self.dur else 0.0

    # API
    def configurar(self, dur, ini=None, fin=None):
        self.dur = dur
        self.ini = 0.0 if ini is None else ini
        self.fin = dur if fin is None else fin
        self.cabezal = self.ini
        self.dibujar()

    def set_tira(self, img):
        self.tira = img
        self._cache = (None, None, None)
        self.dibujar()

    def set_rango(self, ini, fin):
        self.ini, self.fin = ini, fin
        self.dibujar()

    def set_cabezal(self, t):
        self.cabezal = t
        self.dibujar()

    def limpiar(self):
        self.dur = None
        self.tira = None
        self._cache = (None, None, None)
        self.dibujar()

    # Dibujo
    def dibujar(self):
        self.delete("all")
        self._imgs = []
        w = self.winfo_width()
        x0, x1 = self._x0x1()
        y0, y1 = self.TOP, self.TOP + self.STRIP_H
        if not self.dur:
            self.create_rectangle(x0, y0, x1, y1, fill=SURFACE_2, outline="")
            self.create_text(w // 2, (y0 + y1) // 2, fill=FAINT, font=("Segoe UI", 10),
                             text="La línea de tiempo aparece cuando el editor está listo")
            return

        xi, xf, xp = self._x(self.ini), self._x(self.fin), self._x(self.cabezal)

        # Tira de fotogramas: oscura afuera de la selección, brillante adentro
        if self.tira is not None:
            ancho = int(x1 - x0)
            if self._cache[0] != ancho:
                base = self.tira.resize((ancho, self.STRIP_H), Image.BILINEAR)
                oscura = ImageEnhance.Brightness(base).enhance(0.28)
                self._cache = (ancho, base, oscura)
            _, base, oscura = self._cache
            ph = ImageTk.PhotoImage(oscura)
            self._imgs.append(ph)
            self.create_image(x0, y0, image=ph, anchor="nw")
            a, b = int(xi - x0), int(xf - x0)
            if b - a >= 1:
                ph2 = ImageTk.PhotoImage(base.crop((a, 0, b, self.STRIP_H)))
                self._imgs.append(ph2)
                self.create_image(x0 + a, y0, image=ph2, anchor="nw")
        else:
            self.create_rectangle(x0, y0, x1, y1, fill="#111114", outline="")
            self.create_rectangle(xi, y0, xf, y1, fill=SURFACE_2, outline="")

        # Marco de selección + manijas
        self.create_rectangle(xi, y0 - 2, xf, y1 + 2, outline=SEL, width=3)
        for x, lado in ((xi, -1), (xf, 1)):
            xa, xb = (x - 11, x) if lado < 0 else (x, x + 11)
            self.create_rectangle(xa, y0 - 3, xb, y1 + 3, fill=SEL, outline=SEL)
            cx = (xa + xb) / 2
            for dy in (-6, 0, 6):
                self.create_line(cx - 2, (y0 + y1) / 2 + dy, cx + 2, (y0 + y1) / 2 + dy,
                                 fill="#3a3000", width=2)

        # Duración de la selección, arriba
        self.create_text((xi + xf) / 2, 9, text=f"{self.fin - self.ini:.1f} s",
                         fill=SEL, font=("Segoe UI", 9, "bold"))

        # Cabezal de reproducción
        self.create_line(xp, y0 - 8, xp, y1 + 8, fill="#ffffff", width=2)
        self.create_polygon(xp - 6, y0 - 14, xp + 6, y0 - 14, xp, y0 - 6, fill="#ffffff", outline="")

        # Regla de tiempos
        yt = y1 + 18
        for i in range(5):
            t = self.dur * i / 4
            x = self._x(t)
            ancla = "w" if i == 0 else ("e" if i == 4 else "center")
            self.create_text(x, yt, text=fmt_tiempo(t), fill=FAINT, font=("Segoe UI", 9), anchor=ancla)

    # Interacción
    def _cerca(self, x):
        if not self.dur:
            return None
        di, df = abs(x - self._x(self.ini)), abs(x - self._x(self.fin))
        if min(di, df) <= 12:
            return "ini" if di < df or (di == df and x < self._x(self.ini)) else "fin"
        return None

    def _hover(self, e):
        self.configure(cursor="sb_h_double_arrow" if self._cerca(e.x) else "hand2" if self.dur else "")

    def _press(self, e):
        if not self.dur:
            return
        self._arrastre = self._cerca(e.x) or "cabezal"
        self._mover(e)

    def _mover(self, e):
        if not self.dur or not self._arrastre:
            return
        t = round(self._t(e.x), 1)
        if self._arrastre == "ini":
            self.ini = max(0.0, min(t, self.fin - MIN_SELECCION))
            self.cabezal = self.ini
            self.al_cambiar(self.ini, self.fin, "ini")
        elif self._arrastre == "fin":
            self.fin = min(self.dur, max(t, self.ini + MIN_SELECCION))
            self.cabezal = self.fin
            self.al_cambiar(self.ini, self.fin, "fin")
        else:
            self.cabezal = t
            self.al_mover_cabezal(t, False)
        self.dibujar()

    def _soltar(self, _e):
        if self._arrastre:
            self.al_mover_cabezal(self.cabezal, True)
        self._arrastre = None


# ──────────────────────────────────────────────────────────────────────────
# Reproducción: video con ffmpeg (fotogramas crudos) + audio WAV con winsound
# ──────────────────────────────────────────────────────────────────────────

try:
    import winsound
except ImportError:          # fuera de Windows: reproducción sin sonido
    winsound = None

MAX_AUDIO_PREVIEW = 20 * 60  # segundos de audio que se preparan por reproducción


class Reproduccion:
    """Video: ffmpeg entrega fotogramas crudos y Python marca el ritmo.
    Audio: se extrae el tramo exacto a WAV y lo reproduce Windows; así arrancan juntos."""

    _contador = 0

    def __init__(self, ruta, t0, t1, ancho, alto):
        self.t0 = t0
        self.size = (ancho, alto)
        self.frame = None
        self.n = 0
        self.terminado = False
        self._parado = False
        self._lock = threading.Lock()
        dur = max(0.1, t1 - t0)
        vf = (f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease,"
              f"pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2:color=black")
        self.video = subprocess.Popen(
            [FFMPEG, "-v", "error", "-ss", f"{t0:.3f}", "-i", ruta, "-t", f"{dur:.3f}",
             "-vf", vf, "-r", str(FPS_PREVIEW), "-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        Reproduccion._contador += 1
        self.wav = os.path.join(TEMP_DIR, f"audio_{Reproduccion._contador % 4}.wav")
        self._args_audio = [FFMPEG, "-v", "error", "-y", "-ss", f"{t0:.3f}", "-i", ruta,
                            "-t", f"{min(dur, MAX_AUDIO_PREVIEW):.3f}", "-vn", "-ac", "2",
                            "-ar", "44100", "-c:a", "pcm_s16le", self.wav]
        threading.Thread(target=self._correr, daemon=True).start()

    def _correr(self):
        tam = self.size[0] * self.size[1] * 3
        audio_ok = False
        if winsound:
            try:
                r = subprocess.run(self._args_audio, capture_output=True, timeout=60,
                                   creationflags=NO_WINDOW)
                audio_ok = r.returncode == 0 and os.path.isfile(self.wav)
            except (OSError, subprocess.TimeoutExpired):
                audio_ok = False
        buf = self.video.stdout.read(tam)          # primer fotograma (ya decodificado)
        if self._parado or not buf or len(buf) < tam:
            self.terminado = True
            return
        if audio_ok:
            winsound.PlaySound(self.wav, winsound.SND_FILENAME | winsound.SND_ASYNC
                               | winsound.SND_NODEFAULT)
        inicio = time.perf_counter()
        i = 0
        while not self._parado:
            with self._lock:
                self.frame = buf
                self.n = i + 1
            i += 1
            espera = inicio + i / FPS_PREVIEW - time.perf_counter()
            if espera > 0:
                time.sleep(espera)
            buf = self.video.stdout.read(tam)
            if not buf or len(buf) < tam:
                break
        self.terminado = True

    def ultimo(self):
        with self._lock:
            return self.frame, self.n

    def posicion(self):
        return self.t0 + max(0, self.n - 1) / FPS_PREVIEW

    def parar(self):
        self._parado = True
        if winsound:
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
        if self.video.poll() is None:
            try:
                self.video.kill()
            except OSError:
                pass


# ──────────────────────────────────────────────────────────────────────────
# Aplicación
# ──────────────────────────────────────────────────────────────────────────

class VideraCatch(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.configure(fg_color=BG)
        escala = ctk.ScalingTracker.get_window_scaling(self)
        ancho_pant = int(self.winfo_screenwidth() / escala)
        alto_pant = int(self.winfo_screenheight() / escala)
        ancho, alto = min(1140, ancho_pant - 40), min(700, alto_pant - 120)
        self.geometry(f"{ancho}x{alto}+{max(0, (ancho_pant - ancho) // 2)}+{max(0, (alto_pant - alto - 90) // 2)}")
        self.minsize(1000, 620)
        if os.path.isfile(ICONO):
            try:
                self.iconbitmap(ICONO)
            except Exception:
                pass

        self.cfg = cargar_config()
        guardada = self.cfg.get("carpeta")
        self.carpeta = guardada if guardada and os.path.isdir(guardada) else DESCARGAS_DEFAULT
        os.makedirs(self.carpeta, exist_ok=True)
        os.makedirs(TEMP_DIR, exist_ok=True)

        # Estado de descarga
        self.proceso = None
        self.cancelado = False
        self.ultimo_archivo = None
        self.ultimo_error = ""
        self.error_red = False
        self.forzar_ipv4 = False
        self.reintentando = False
        self.intentos = 0
        self._cmd = []
        self._segmento = None

        # Estado del video / editor
        self.duracion = None
        self.video_id = None
        self._info_job = None
        self._info_url = None
        self.preview_url = None       # URL para la que se preparó la vista previa
        self.preview_path = None      # archivo local de baja calidad listo
        self.preview_proc = None
        self.preview_intentos = 0
        self.repro = None
        self._scrub_t = None
        self._scrub_evt = threading.Event()
        self.cola = queue.Queue()

        self.f_word = ctk.CTkFont("Segoe UI", 22)
        self.f_word_b = ctk.CTkFont("Segoe UI", 22, "bold")
        self.f_label = ctk.CTkFont("Segoe UI", 12)
        self.f_small = ctk.CTkFont("Segoe UI", 11)
        self.f_body = ctk.CTkFont("Segoe UI", 14)
        self.f_video = ctk.CTkFont("Segoe UI", 15, "bold")
        self.f_btn = ctk.CTkFont("Segoe UI", 15, "bold")
        self.f_mono = ctk.CTkFont("Consolas", 11)
        self.f_time = ctk.CTkFont("Consolas", 13)

        self._construir()
        threading.Thread(target=self._trabajador_scrub, daemon=True).start()
        self.after(80, self._procesar_cola)
        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.bind_all("<KeyPress-space>", self._tecla_play)
        self.bind_all("<KeyPress-i>", lambda e: self._tecla(e, self._marcar_inicio))
        self.bind_all("<KeyPress-o>", lambda e: self._tecla(e, self._marcar_fin))

    # ── Piezas reutilizables ──────────────────────────────────────────────

    def _label(self, parent, texto, **kw):
        return ctk.CTkLabel(parent, text=texto, font=self.f_label, text_color=MUTED, anchor="w", **kw)

    def _entry(self, parent, placeholder="", height=38, **kw):
        return ctk.CTkEntry(parent, placeholder_text=placeholder, font=self.f_body, height=height,
                            fg_color=SURFACE, border_color=BORDER, border_width=1,
                            corner_radius=10, text_color=TEXT, placeholder_text_color=FAINT, **kw)

    def _menu(self, parent, valores, valor, comando=None):
        m = ctk.CTkOptionMenu(parent, values=valores, font=self.f_body, height=38,
                              fg_color=SURFACE, button_color=SURFACE,
                              button_hover_color=BORDER, text_color=TEXT,
                              dropdown_fg_color=SURFACE, dropdown_hover_color=BORDER,
                              dropdown_text_color=TEXT, dropdown_font=self.f_body,
                              corner_radius=10, dynamic_resizing=False, command=comando)
        m.set(valor)
        return m

    def _ghost(self, parent, texto, comando, **kw):
        return ctk.CTkButton(parent, text=texto, command=comando, font=self.f_label,
                             fg_color="transparent", hover_color=SURFACE,
                             text_color=MUTED, border_width=1, border_color=BORDER,
                             corner_radius=10, **kw)

    def _link(self, parent, texto, comando, color=MUTED):
        return ctk.CTkButton(parent, text=texto, command=comando, font=self.f_label,
                             fg_color="transparent", hover_color=SURFACE,
                             text_color=color, width=0, height=26)

    def _switch(self, parent, texto, comando=None):
        return ctk.CTkSwitch(parent, text=texto, command=comando, font=self.f_body,
                             text_color=TEXT, progress_color=SEL, button_color=TEXT,
                             button_hover_color=ACCENT_HOVER, fg_color=BORDER)

    # ── Construcción de la interfaz ───────────────────────────────────────

    def _construir(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self._construir_header()
        self._construir_barra_url()

        cuerpo = ctk.CTkFrame(self, fg_color="transparent")
        cuerpo.grid(row=2, column=0, sticky="nsew", padx=28, pady=(16, 22))
        cuerpo.grid_columnconfigure(0, weight=1)
        cuerpo.grid_columnconfigure(1, weight=0, minsize=340)
        cuerpo.grid_rowconfigure(0, weight=1)

        izq = ctk.CTkFrame(cuerpo, fg_color="transparent")
        izq.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
        der = ctk.CTkFrame(cuerpo, fg_color=SURFACE, corner_radius=16, border_width=1,
                           border_color=BORDER, width=340)
        der.grid(row=0, column=1, sticky="nsew")
        der.grid_propagate(False)

        self._construir_visor(izq)
        self._construir_panel(der)
        self._cambiar_recorte()

    def _construir_header(self):
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=28, pady=(18, 0))
        head.grid_columnconfigure(3, weight=1)
        if os.path.isfile(WORDMARK_PNG):
            logo = Image.open(WORDMARK_PNG)
            alto = 42
            self._logo = ctk.CTkImage(logo, logo, size=(round(logo.width * alto / logo.height), alto))
            ctk.CTkLabel(head, image=self._logo, text="").grid(row=0, column=0)
        else:
            ctk.CTkLabel(head, text="Videra", font=self.f_word, text_color=TEXT).grid(row=0, column=1)
            ctk.CTkLabel(head, text="Catch", font=self.f_word_b, text_color=TEXT).grid(row=0, column=2)
        self.b_update = self._ghost(head, "Actualizar yt-dlp", self._actualizar_ytdlp,
                                    width=130, height=32)
        self.b_update.grid(row=0, column=4, sticky="e")

    def _construir_barra_url(self):
        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=1, column=0, sticky="ew", padx=28, pady=(16, 0))
        barra.grid_columnconfigure(0, weight=1)
        self.e_url = self._entry(barra, "Pegá el link de YouTube…", height=44)
        self.e_url.grid(row=0, column=0, sticky="ew")
        self.e_url.bind("<KeyRelease>", lambda _e: self._programar_info())
        self.e_url.bind("<<Paste>>", lambda _e: self.after(50, self._programar_info))
        self._ghost(barra, "Pegar", self._pegar, width=84, height=44).grid(row=0, column=1, padx=(8, 0))

    def _construir_visor(self, col):
        col.grid_columnconfigure(0, weight=1)
        col.grid_rowconfigure(0, weight=1)

        # Pantalla (o registro, cuando se abren los detalles)
        self.marco_pantalla = ctk.CTkFrame(col, fg_color="#000000", corner_radius=14)
        self.marco_pantalla.grid(row=0, column=0, sticky="nsew")
        self.marco_pantalla.grid_columnconfigure(0, weight=1)
        self.marco_pantalla.grid_rowconfigure(0, weight=1)
        self.pantalla = Pantalla(self.marco_pantalla)
        self.pantalla.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        self.pantalla.mensaje("Pegá un link para empezar")

        self.log = ctk.CTkTextbox(col, font=self.f_mono, fg_color=SURFACE,
                                  border_color=BORDER, border_width=1, corner_radius=14,
                                  text_color=MUTED, wrap="none")
        self.log.configure(state="disabled")

        # Editor: controles + línea de tiempo
        self.editor = ctk.CTkFrame(col, fg_color=SURFACE, corner_radius=14, border_width=1,
                                   border_color=BORDER)
        self.editor.grid_columnconfigure(0, weight=1)

        ctrl = ctk.CTkFrame(self.editor, fg_color="transparent")
        ctrl.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 0))
        ctrl.grid_columnconfigure(4, weight=1)
        self.b_play = ctk.CTkButton(ctrl, text="▶", width=40, height=32, font=self.f_btn,
                                    corner_radius=8, fg_color=SURFACE_2, hover_color=BORDER,
                                    text_color=TEXT, command=self._play_pausa)
        self.b_play.grid(row=0, column=0)
        self.l_tiempo = ctk.CTkLabel(ctrl, text="0:00.0", font=self.f_time, text_color=TEXT,
                                     width=86, anchor="w")
        self.l_tiempo.grid(row=0, column=1, padx=(10, 6))
        self._ghost(ctrl, "[  Marcar inicio", self._marcar_inicio, width=0, height=30
                    ).grid(row=0, column=2, padx=(0, 6))
        self._ghost(ctrl, "Marcar fin  ]", self._marcar_fin, width=0, height=30).grid(row=0, column=3)

        self._label(ctrl, "Desde").grid(row=0, column=5, padx=(8, 6))
        self.e_inicio = self._entry(ctrl, "0:00", height=30, width=84)
        self.e_inicio.grid(row=0, column=6)
        self._label(ctrl, "Hasta").grid(row=0, column=7, padx=(10, 6))
        self.e_fin = self._entry(ctrl, "fin", height=30, width=84)
        self.e_fin.grid(row=0, column=8)
        for e in (self.e_inicio, self.e_fin):
            e.bind("<Return>", lambda _e: self._entradas_a_linea())
            e.bind("<FocusOut>", lambda _e: self._entradas_a_linea())

        self.linea = LineaDeTiempo(self.editor, self._al_cambiar_rango, self._al_mover_cabezal)
        self.linea.grid(row=1, column=0, sticky="ew", padx=6, pady=(6, 8))

    def _construir_panel(self, p):
        p.grid_columnconfigure(0, weight=1)
        pad = dict(padx=20)

        # Info del video
        self.l_titulo = ctk.CTkLabel(p, text="Ningún video todavía", font=self.f_video,
                                     text_color=TEXT, anchor="w", justify="left", wraplength=296)
        self.l_titulo.grid(row=0, column=0, sticky="ew", pady=(18, 0), **pad)
        self.l_meta = ctk.CTkLabel(p, text="Pegá un link arriba", font=self.f_label,
                                   text_color=MUTED, anchor="w", justify="left", wraplength=296)
        self.l_meta.grid(row=1, column=0, sticky="ew", pady=(2, 0), **pad)

        ctk.CTkFrame(p, height=1, fg_color=BORDER).grid(row=2, column=0, sticky="ew", pady=14, **pad)

        # Calidad / formato
        opts = ctk.CTkFrame(p, fg_color="transparent")
        opts.grid(row=3, column=0, sticky="ew", **pad)
        opts.grid_columnconfigure((0, 1), weight=1, uniform="o")
        self._label(opts, "Calidad").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self._label(opts, "Formato").grid(row=0, column=1, sticky="w", padx=(10, 0), pady=(0, 4))
        calidad = self.cfg.get("calidad", "Mejor calidad")
        if calidad not in CALIDADES:
            calidad = "Mejor calidad"
        self.m_calidad = self._menu(opts, list(CALIDADES), calidad, self._cambiar_calidad)
        self.m_calidad.grid(row=1, column=0, sticky="ew")
        formatos = FORMATOS_AUDIO if calidad == "Solo audio" else FORMATOS_VIDEO
        formato = self.cfg.get("formato")
        self.m_formato = self._menu(opts, formatos, formato if formato in formatos else formatos[0])
        self.m_formato.grid(row=1, column=1, sticky="ew", padx=(10, 0))

        # Nombre
        self._label(p, "Nombre del archivo").grid(row=4, column=0, sticky="w", pady=(12, 4), **pad)
        self.e_nombre = self._entry(p, "Se completa con el título")
        self.e_nombre.grid(row=5, column=0, sticky="ew", **pad)

        # Carpeta
        carp = ctk.CTkFrame(p, fg_color="transparent")
        carp.grid(row=6, column=0, sticky="ew", pady=(8, 0), **pad)
        carp.grid_columnconfigure(0, weight=1)
        self.l_carpeta = ctk.CTkLabel(carp, text="", font=self.f_small, text_color=MUTED, anchor="w")
        self.l_carpeta.grid(row=0, column=0, sticky="w")
        self._ghost(carp, "Cambiar", self._elegir_carpeta, width=72, height=26
                    ).grid(row=0, column=1, padx=(8, 0))
        self._mostrar_carpeta()

        ctk.CTkFrame(p, height=1, fg_color=BORDER).grid(row=7, column=0, sticky="ew", pady=14, **pad)

        # Recorte (opcional)
        self.sw_recortar = self._switch(p, "Recortar video", self._cambiar_recorte)
        self.sw_recortar.grid(row=8, column=0, sticky="w", **pad)
        if self.cfg.get("recortar", False):
            self.sw_recortar.select()
        self.sw_preciso = ctk.CTkCheckBox(p, text="Corte exacto (más lento)", font=self.f_small,
                                          text_color=MUTED, fg_color=SEL, hover_color=SEL,
                                          border_color=BORDER, checkmark_color="#000000",
                                          checkbox_width=18, checkbox_height=18, corner_radius=5)
        if self.cfg.get("preciso", True):
            self.sw_preciso.select()

        p.grid_rowconfigure(10, weight=1)

        # Estado + botón
        self.progreso = ctk.CTkProgressBar(p, height=4, corner_radius=2, fg_color=BORDER,
                                           progress_color=TEXT)
        self.progreso.set(0)
        self.progreso.grid(row=11, column=0, sticky="ew", **pad)
        est = ctk.CTkFrame(p, fg_color="transparent")
        est.grid(row=12, column=0, sticky="ew", pady=(6, 0), **pad)
        est.grid_columnconfigure(0, weight=1)
        self.l_estado = ctk.CTkLabel(est, text="Listo", font=self.f_small, text_color=MUTED,
                                     anchor="w", justify="left", wraplength=200)
        self.l_estado.grid(row=0, column=0, sticky="w")
        self.b_abrir = self._link(est, "Abrir", self._abrir_carpeta, TEXT)
        self.b_detalles = self._link(est, "Detalles", self._toggle_log)
        self.b_detalles.grid(row=0, column=2)

        self.b_descargar = ctk.CTkButton(
            p, text="Descargar", command=self._accion_principal, font=self.f_btn, height=48,
            corner_radius=12, fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#0e0e10")
        self.b_descargar.grid(row=13, column=0, sticky="ew", pady=(10, 20), **pad)

    # ── Interacciones generales ───────────────────────────────────────────

    def _cambiar_recorte(self):
        if self.sw_recortar.get():
            self.editor.grid(row=1, column=0, sticky="ew", pady=(12, 0))
            self.sw_preciso.grid(row=9, column=0, sticky="w", padx=(66, 20), pady=(6, 0))
            self.b_descargar.configure(text="Descargar recorte")
            self._preparar_editor()
        else:
            self._parar()
            self.editor.grid_forget()
            self.sw_preciso.grid_forget()
            self.b_descargar.configure(text="Descargar")

    def _cambiar_calidad(self, calidad):
        formatos = FORMATOS_AUDIO if calidad == "Solo audio" else FORMATOS_VIDEO
        self.m_formato.configure(values=formatos)
        if self.m_formato.get() not in formatos:
            self.m_formato.set(formatos[0])

    def _pegar(self):
        try:
            texto = self.clipboard_get().strip()
        except Exception:
            return
        self.e_url.delete(0, "end")
        self.e_url.insert(0, texto)
        self._programar_info()

    def _elegir_carpeta(self):
        carpeta = filedialog.askdirectory(initialdir=self.carpeta if os.path.isdir(self.carpeta) else None)
        if carpeta:
            self.carpeta = os.path.normpath(carpeta)
            self._mostrar_carpeta()
            self._guardar()

    def _mostrar_carpeta(self):
        ruta = self.carpeta
        if len(ruta) > 34:
            ruta = "…" + ruta[-33:]
        self.l_carpeta.configure(text=f"Guardar en  {ruta}")

    def _abrir_carpeta(self):
        if self.ultimo_archivo and os.path.isfile(self.ultimo_archivo):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(self.ultimo_archivo)])
        elif os.path.isdir(self.carpeta):
            os.startfile(self.carpeta)

    def _toggle_log(self):
        if self.log.winfo_ismapped():
            self.log.grid_forget()
            self.marco_pantalla.grid(row=0, column=0, sticky="nsew")
            self.b_detalles.configure(text="Detalles")
        else:
            self.marco_pantalla.grid_forget()
            self.log.grid(row=0, column=0, sticky="nsew")
            self.b_detalles.configure(text="Ver video")

    def _estado(self, texto, color=MUTED):
        self.l_estado.configure(text=texto, text_color=color)

    def _log(self, linea):
        self.log.configure(state="normal")
        self.log.insert("end", linea if linea.endswith("\n") else linea + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _guardar(self):
        guardar_config({
            "carpeta": self.carpeta,
            "calidad": self.m_calidad.get(),
            "formato": self.m_formato.get(),
            "recortar": bool(self.sw_recortar.get()),
            "preciso": bool(self.sw_preciso.get()),
        })

    def _tecla(self, e, accion):
        if isinstance(e.widget, (tk.Entry, tk.Text)) or not self.sw_recortar.get():
            return
        accion()

    def _tecla_play(self, e):
        if isinstance(e.widget, (tk.Entry, tk.Text)) or not self.sw_recortar.get():
            return
        self._play_pausa()
        return "break"

    # ── Info del video ────────────────────────────────────────────────────

    def _programar_info(self):
        if self._info_job:
            self.after_cancel(self._info_job)
        self._info_job = self.after(500, self._buscar_info)

    def _reset_video(self, mensaje, color=MUTED):
        self._parar()
        self._cancelar_preview()
        self.duracion = None
        self.video_id = None
        self.preview_url = None
        self.preview_path = None
        self.linea.limpiar()
        self.pantalla.mostrar(None)
        self.pantalla.mensaje(mensaje)
        self.l_titulo.configure(text="Ningún video todavía" if color != ERR else "No se pudo leer el video")
        self.l_meta.configure(text="" if color != ERR else mensaje, text_color=MUTED if color != ERR else ERR)

    def _buscar_info(self):
        self._info_job = None
        url = self.e_url.get().strip()
        if url == self._info_url:
            return
        if not url:
            self._info_url = None
            self._reset_video("Pegá un link para empezar")
            return
        if not re.match(r"^https?://", url):
            self._info_url = None
            self._reset_video("Eso no parece un link", ERR)
            return
        self._info_url = url
        self._reset_video("Buscando video…")
        self.l_titulo.configure(text="Buscando video…")

        def run():
            try:
                cmd = [YTDLP, *JS_ARGS, "--no-playlist", "--no-warnings", "--skip-download",
                       "--print", "%(title)s", "--print", "%(duration)s",
                       "--print", "%(uploader)s", "--print", "%(thumbnail)s", "--print", "%(id)s", url]
                if self.forzar_ipv4:
                    cmd.insert(1, "--force-ipv4")
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=60, creationflags=NO_WINDOW, env=env_utf8())
                lineas = r.stdout.splitlines()
                if r.returncode != 0 or len(lineas) < 5:
                    error = (r.stderr or "").strip().splitlines()[-1:] or [""]
                    self.cola.put(("info_error", url, error[0]))
                    return
                self.cola.put(("info", url, *lineas[:5]))
                try:
                    self.cola.put(("thumb", url, bajar_imagen(lineas[3])))
                except Exception:
                    pass
            except FileNotFoundError:
                self.cola.put(("info_error", url, "No se encontró yt-dlp.exe"))
            except subprocess.TimeoutExpired:
                self.cola.put(("info_error", url, "Tiempo de espera agotado"))

        threading.Thread(target=run, daemon=True).start()

    def _mostrar_info(self, url, titulo, duracion, canal, _thumb, vid):
        if url != self.e_url.get().strip():
            return
        try:
            self.duracion = float(duracion)
        except ValueError:
            self.duracion = None
        self.video_id = re.sub(r"[^\w-]", "_", vid)[:40] or "video"
        meta = [c for c in (canal if canal != "NA" else "",
                            fmt_tiempo(self.duracion) if self.duracion else "") if c]
        self.l_titulo.configure(text=titulo)
        self.l_meta.configure(text="  ·  ".join(meta), text_color=MUTED)
        self.pantalla.mensaje("")
        self.e_nombre.delete(0, "end")
        self.e_nombre.insert(0, nombre_seguro(titulo))
        if self.duracion:
            self.linea.configurar(self.duracion)
            self._linea_a_entradas()
        self._estado("Listo para descargar")
        if self.sw_recortar.get():
            self._preparar_editor()

    def _mostrar_thumb(self, url, img):
        if url == self.e_url.get().strip() and self.preview_path is None and self.repro is None:
            self.pantalla.mostrar(img)

    # ── Editor: vista previa local ────────────────────────────────────────

    def _preparar_editor(self):
        url = self._info_url
        if not url or not self.video_id or self.preview_url == url:
            return
        self._cancelar_preview()
        self.preview_url = url
        self.preview_path = None
        self.preview_intentos = 0
        self._bajar_preview()

    def _bajar_preview(self):
        url = self.preview_url
        destino = os.path.join(TEMP_DIR, f"{self.video_id}.%(ext)s")
        cmd = [YTDLP, *JS_ARGS, "--no-playlist", "--newline", "--no-part", "--no-warnings",
               "-f", "bv*+ba/b", "-S", "res:360,ext:mp4:m4a", "--merge-output-format", "mp4",
               "-o", destino, "--print", "after_move:FILE %(filepath)s",
               "--progress-template", "download:PROG %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s"]
        if FFMPEG_DIR:
            cmd += ["--ffmpeg-location", FFMPEG_DIR]
        if self.forzar_ipv4:
            cmd.insert(1, "--force-ipv4")
        cmd.append(url)
        self.pantalla.mensaje("Preparando el editor…")

        def run():
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="replace", bufsize=1,
                                        creationflags=NO_WINDOW, env=env_utf8())
            except OSError as e:
                self.cola.put(("prev_fin", url, None, False, str(e)))
                return
            self.preview_proc = proc
            archivo, red = None, False
            for linea in proc.stdout:
                linea = linea.strip()
                m = PROG_RE.match(linea)
                if m:
                    self.cola.put(("prev_prog", url, float(m.group(1))))
                elif linea.startswith("FILE "):
                    archivo = linea[5:].strip()
                elif ERROR_RED_RE.search(linea):
                    red = True
            proc.wait()
            ok = proc.returncode == 0 and archivo and os.path.isfile(archivo)
            self.cola.put(("prev_fin", url, archivo if ok else None, red, None))

        threading.Thread(target=run, daemon=True).start()

    def _cancelar_preview(self):
        if self.preview_proc:
            threading.Thread(target=matar_arbol, args=(self.preview_proc,), daemon=True).start()
            self.preview_proc = None

    def _preview_lista(self, url, archivo, red, error):
        if url != self.preview_url:
            return
        self.preview_proc = None
        if not archivo:
            if red and self.preview_intentos < MAX_INTENTOS - 1:
                self.preview_intentos += 1
                self.forzar_ipv4 = True
                self.pantalla.mensaje(f"El servidor no respondió. Reintentando ({self.preview_intentos})…")
                self.after(2500, self._bajar_preview)
                return
            self.preview_url = None
            self.pantalla.mensaje("No se pudo cargar la vista previa. Podés escribir los tiempos a mano.")
            return
        self.preview_path = archivo
        self.pantalla.mensaje("")
        self._pedir_frame(self.linea.cabezal)
        self.l_tiempo.configure(text=fmt_preciso(self.linea.cabezal))

        # Tira de fotogramas para la línea de tiempo
        dur = self.duracion

        def tira():
            n = 18
            fotos = []
            for i in range(n):
                t = min(dur - 0.2, dur * (i + 0.5) / n)
                try:
                    f = frame_en(archivo, t, alto=90)
                except Exception:
                    f = None
                fotos.append(f)
            validas = [f for f in fotos if f]
            if not validas:
                return
            w, h = validas[0].size
            img = Image.new("RGB", (w * n, h), "#111114")
            for i, f in enumerate(fotos):
                if f:
                    img.paste(f.resize((w, h)), (i * w, 0))
            self.cola.put(("tira", url, img))

        if dur:
            threading.Thread(target=tira, daemon=True).start()

    # ── Editor: fotograma al mover el cabezal ─────────────────────────────

    def _pedir_frame(self, t):
        if not self.preview_path:
            return
        self._scrub_t = t
        self._scrub_evt.set()

    def _trabajador_scrub(self):
        while True:
            self._scrub_evt.wait()
            self._scrub_evt.clear()
            t, ruta = self._scrub_t, self.preview_path
            if t is None or not ruta:
                continue
            try:
                img = frame_en(ruta, t)
            except Exception:
                img = None
            if img is not None and self._scrub_t == t:
                self.cola.put(("frame", ruta, img))

    # ── Editor: sincronizar entradas y línea ──────────────────────────────

    def _al_cambiar_rango(self, ini, fin, cual):
        self._parar()
        self._linea_a_entradas()
        self._pedir_frame(ini if cual == "ini" else fin)
        self.l_tiempo.configure(text=fmt_preciso(ini if cual == "ini" else fin))

    def _al_mover_cabezal(self, t, _soltado):
        if self.repro:
            self._parar()
        self.l_tiempo.configure(text=fmt_preciso(t))
        self._pedir_frame(t)

    def _linea_a_entradas(self):
        for e, v in ((self.e_inicio, self.linea.ini), (self.e_fin, self.linea.fin)):
            e.delete(0, "end")
            e.insert(0, fmt_preciso(v))

    def _entradas_a_linea(self):
        if not self.duracion:
            return
        ini = parse_tiempo(self.e_inicio.get() or "0")
        fin = parse_tiempo(self.e_fin.get()) if self.e_fin.get().strip() else self.duracion
        if ini is None or fin is None:
            self._estado("Tiempo no válido (ej: 1:30 o 1:30.5).", ERR)
            self._linea_a_entradas()
            return
        ini = max(0.0, min(ini, self.duracion - MIN_SELECCION))
        fin = min(self.duracion, max(fin, ini + MIN_SELECCION))
        self.linea.set_rango(ini, fin)
        self._linea_a_entradas()

    def _marcar_inicio(self):
        if not self.duracion:
            return
        t = min(self.linea.cabezal, self.linea.fin - MIN_SELECCION)
        self.linea.set_rango(max(0.0, t), self.linea.fin)
        self._linea_a_entradas()

    def _marcar_fin(self):
        if not self.duracion:
            return
        t = max(self.linea.cabezal, self.linea.ini + MIN_SELECCION)
        self.linea.set_rango(self.linea.ini, min(self.duracion, t))
        self._linea_a_entradas()

    # ── Editor: reproducción ──────────────────────────────────────────────

    def _play_pausa(self):
        if self.repro:
            self._parar()
            return
        if not self.preview_path:
            self._estado("El editor todavía se está preparando…")
            return
        ini, fin, cab = self.linea.ini, self.linea.fin, self.linea.cabezal
        t0 = cab if ini <= cab < fin - 0.2 else ini
        w, h = self.pantalla.tamano()
        w, h = max(2, w - w % 2), max(2, h - h % 2)
        self.repro = Reproduccion(self.preview_path, t0, fin, w, h)
        self._ultimo_n = 0
        self.b_play.configure(text="❚❚")
        self._tick()

    def _tick(self):
        r = self.repro
        if not r:
            return
        frame, n = r.ultimo()
        if frame is not None and n != self._ultimo_n:
            self._ultimo_n = n
            self.pantalla.mostrar_frame(Image.frombuffer("RGB", r.size, frame, "raw", "RGB", 0, 1))
            pos = min(r.posicion(), self.linea.fin)
            self.linea.set_cabezal(pos)
            self.l_tiempo.configure(text=fmt_preciso(pos))
        if r.terminado:
            self._parar()
            return
        self.after(15, self._tick)

    def _parar(self):
        if self.repro:
            self.repro.parar()
            self.repro = None
        self.b_play.configure(text="▶")

    # ── Actualizar yt-dlp ─────────────────────────────────────────────────

    def _actualizar_ytdlp(self):
        if self.proceso:
            return
        self.b_update.configure(state="disabled", text="Actualizando…")
        self._estado("Actualizando yt-dlp…", TEXT)

        def run():
            try:
                r = subprocess.run([YTDLP, "-U"], capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=180,
                                   creationflags=NO_WINDOW, env=env_utf8())
                self.cola.put(("update", r.returncode, (r.stdout + r.stderr).strip()))
            except (OSError, subprocess.TimeoutExpired) as e:
                self.cola.put(("update", -1, str(e)))

        threading.Thread(target=run, daemon=True).start()

    def _fin_update(self, codigo, salida):
        self.b_update.configure(state="normal", text="Actualizar yt-dlp")
        for linea in salida.splitlines():
            self._log(linea)
        if codigo == 0:
            ultima = salida.splitlines()[-1] if salida else ""
            self._estado("yt-dlp actualizado." if "Updated" in ultima
                         else "yt-dlp ya está en la última versión.", OK)
            self._info_url = None
            self._programar_info()
        else:
            self._estado("No se pudo actualizar yt-dlp. Mirá los detalles.", ERR)

    # ── Descarga ──────────────────────────────────────────────────────────

    def _accion_principal(self):
        if self.reintentando:
            self.cancelado = True
            self._terminar(1, None)
        elif self.proceso:
            self.cancelado = True
            self._estado("Cancelando…")
            threading.Thread(target=matar_arbol, args=(self.proceso,), daemon=True).start()
        else:
            self._descargar()

    def _descargar(self):
        url = self.e_url.get().strip()
        nombre = nombre_seguro(self.e_nombre.get())
        recortar = bool(self.sw_recortar.get())
        calidad = self.m_calidad.get()
        formato = self.m_formato.get()

        if not url:
            return self._estado("Pegá un link de YouTube.", ERR)
        if not nombre:
            return self._estado("Escribí un nombre para el archivo.", ERR)
        if not os.path.isdir(self.carpeta):
            return self._estado("La carpeta de destino no existe.", ERR)

        inicio = fin = None
        if recortar:
            if self.duracion:
                self._entradas_a_linea()
                inicio, fin = self.linea.ini, self.linea.fin
            else:
                inicio = parse_tiempo(self.e_inicio.get() or "0")
                fin = parse_tiempo(self.e_fin.get())
            if inicio is None or fin is None:
                return self._estado("Indicá «Desde» y «Hasta» (ej: 1:30).", ERR)
            if fin <= inicio:
                return self._estado("«Hasta» tiene que ser mayor que «Desde».", ERR)
            if self.duracion and inicio <= 0.05 and fin >= self.duracion - 0.05:
                recortar = False          # seleccionó todo: descarga normal, más rápida

        self._parar()
        self._guardar()

        plantilla = os.path.join(self.carpeta, nombre + ".%(ext)s")
        cmd = [YTDLP, *JS_ARGS, "--no-playlist", "--newline", "--no-mtime", "--no-quiet",
               "-f", CALIDADES[calidad], "-o", plantilla,
               "--progress-template",
               "download:PROG %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
               "--print", "after_move:FILE %(filepath)s"]
        if FFMPEG_DIR:
            cmd += ["--ffmpeg-location", FFMPEG_DIR]
        if calidad == "Solo audio":
            cmd += ["-x", "--audio-format", formato, "--audio-quality", "0"]
        else:
            cmd += ["--merge-output-format", formato]
            if formato == "mp4":
                cmd += ["-S", "res,ext:mp4:m4a"]
            elif formato == "webm":
                cmd += ["-S", "res,ext:webm:webm"]
        if recortar:
            cmd += ["--download-sections", f"*{inicio:.2f}-{fin:.2f}"]
            if self.sw_preciso.get():
                cmd += ["--force-keyframes-at-cuts"]
        cmd.append(url)

        self._cmd = cmd
        self._segmento = (fin - inicio) if recortar else None
        self.cancelado = False
        self.intentos = 0
        self.b_abrir.grid_forget()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.b_descargar.configure(text="Cancelar", fg_color=SURFACE_2, hover_color=BORDER,
                                   text_color=TEXT, border_width=1, border_color=BORDER)
        self._estado("Preparando…", TEXT)
        self._lanzar()

    def _reintentar(self):
        if self.reintentando and not self.cancelado:
            self.reintentando = False
            self._lanzar()

    def _lanzar(self):
        """Ejecuta el comando guardado (por IPv4 si ya hizo falta antes)."""
        cmd = list(self._cmd)
        if self.forzar_ipv4:
            cmd.insert(1, "--force-ipv4")
        segmento = self._segmento
        self.ultimo_archivo = None
        self.ultimo_error = ""
        self.error_red = False
        self._log("> " + subprocess.list2cmdline(cmd))
        self.progreso.configure(mode="indeterminate")
        self.progreso.start()

        def run():
            try:
                self.proceso = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", bufsize=1,
                    creationflags=NO_WINDOW, env=env_utf8())
            except FileNotFoundError:
                self.cola.put(("fin", -1, "No se encontró yt-dlp.exe junto al programa."))
                return
            for linea in self.proceso.stdout:
                self.cola.put(("linea", linea.rstrip(), segmento))
            codigo = self.proceso.wait()
            self.cola.put(("fin", codigo, None))

        threading.Thread(target=run, daemon=True).start()

    def _procesar_linea(self, linea, segmento):
        m = PROG_RE.match(linea.strip())
        if m:
            pct = float(m.group(1))
            self._modo_determinado()
            self.progreso.set(pct / 100)
            partes = [f"{pct:.0f}%"]
            vel, eta = m.group(2).strip(), m.group(3).strip()
            if vel and vel not in ("NA", "Unknown B/s"):
                partes.append(vel)
            if eta and eta not in ("NA", "Unknown"):
                partes.append(f"quedan {eta}")
            self._estado("Descargando · " + " · ".join(partes), TEXT)
            return
        if linea.startswith("ERROR"):
            self.ultimo_error = linea
        if ERROR_RED_RE.search(linea):
            self.error_red = True
        if linea.startswith("FILE "):
            self.ultimo_archivo = linea[5:].strip()
            self._log(linea)
            return
        t = TIME_RE.search(linea)
        if t and segmento:
            seg = int(t.group(1)) * 3600 + int(t.group(2)) * 60 + float(t.group(3))
            pct = max(0.0, min(seg / segmento, 1.0))
            self._modo_determinado()
            self.progreso.set(pct)
            self._estado(f"Recortando · {pct * 100:.0f}%", TEXT)
            return
        if "[Merger]" in linea or "[VideoConvertor]" in linea:
            self._estado("Uniendo audio y video…", TEXT)
        elif "[ExtractAudio]" in linea:
            self._estado("Convirtiendo audio…", TEXT)
        elif "[youtube]" in linea and "Downloading" in linea:
            self._estado("Obteniendo información…", TEXT)
        self._log(linea)

    def _modo_determinado(self):
        if self.progreso.cget("mode") != "determinate":
            self.progreso.stop()
            self.progreso.configure(mode="determinate")

    def _terminar(self, codigo, mensaje):
        self.proceso = None
        if (codigo != 0 and not self.cancelado and not mensaje
                and self.error_red and self.intentos < MAX_INTENTOS - 1):
            self.intentos += 1
            self.forzar_ipv4 = True
            self._log(f"— El servidor rechazó la conexión. Reintento {self.intentos} de "
                      f"{MAX_INTENTOS - 1} por IPv4…")
            self._estado(f"El servidor no respondió. Reintentando ({self.intentos}/{MAX_INTENTOS - 1})…", TEXT)
            self.reintentando = True
            self.after(3000 * self.intentos, self._reintentar)
            return
        self.reintentando = False
        self.progreso.stop()
        self.progreso.configure(mode="determinate")
        self.b_descargar.configure(text="Descargar recorte" if self.sw_recortar.get() else "Descargar",
                                   fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                   text_color="#0e0e10", border_width=0)
        if self.cancelado:
            self.progreso.set(0)
            self._estado("Descarga cancelada.")
        elif codigo == 0:
            self.progreso.set(1)
            nombre = os.path.basename(self.ultimo_archivo) if self.ultimo_archivo else "Archivo"
            self._estado(f"✓  {nombre}", OK)
            self.b_abrir.grid(row=0, column=1, padx=(4, 0))
            self.bell()
        else:
            self.progreso.set(0)
            if not mensaje and any(k in self.ultimo_error for k in PISTAS_DESACTUALIZADO):
                mensaje = "YouTube cambió algo. Probá con «Actualizar yt-dlp»."
            self._estado(mensaje or "Ocurrió un error. Mirá los detalles.", ERR)
            if not self.log.winfo_ismapped():
                self._toggle_log()

    # ── Bucle de mensajes desde los hilos ─────────────────────────────────

    def _procesar_cola(self):
        try:
            for _ in range(200):
                msg = self.cola.get_nowait()
                tipo = msg[0]
                if tipo == "linea":
                    self._procesar_linea(msg[1], msg[2])
                elif tipo == "fin":
                    self._terminar(msg[1], msg[2])
                elif tipo == "update":
                    self._fin_update(msg[1], msg[2])
                elif tipo == "info":
                    self._mostrar_info(*msg[1:])
                elif tipo == "thumb":
                    self._mostrar_thumb(msg[1], msg[2])
                elif tipo == "prev_prog" and msg[1] == self.preview_url and not self.preview_path:
                    self.pantalla.mensaje(f"Preparando el editor…  {msg[2]:.0f}%")
                elif tipo == "prev_fin":
                    self._preview_lista(*msg[1:])
                elif tipo == "tira" and msg[1] == self.preview_url:
                    self.linea.set_tira(msg[2])
                elif tipo == "frame" and msg[1] == self.preview_path and not self.repro:
                    self.pantalla.mostrar(msg[2])
                elif tipo == "info_error" and msg[1] == self.e_url.get().strip():
                    self._info_url = None
                    detalle = msg[2].replace("ERROR: ", "")
                    if any(k in detalle for k in PISTAS_DESACTUALIZADO):
                        detalle = "Probá con «Actualizar yt-dlp»."
                    self._reset_video(detalle[:160] or "Error desconocido", ERR)
        except queue.Empty:
            pass
        self.after(60, self._procesar_cola)

    def _cerrar(self):
        self._parar()
        self._cancelar_preview()
        if self.proceso:
            matar_arbol(self.proceso)
        self._guardar()
        self.destroy()
        shutil.rmtree(TEMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    VideraCatch().mainloop()
