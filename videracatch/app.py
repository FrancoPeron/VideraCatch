"""Ventana principal de VideraCatch."""

import itertools
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import hashlib
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk

from . import __version__, actualizar, cuenta
from . import theme as tema
from . import ytdlp
from .config import (APP, CONFIG_DIR, carpeta_musica, FFMPEG, ICONO, NO_WINDOW, TEMP_DIR, WORDMARK_PNG, YTDLP, cargar_config,
                     carpeta_videos, guardar_config, limpiar_temporales_viejos)
from .audio import ListaAudio
from .iconos import icono
from .audio import boton_escucha, boton_play_grande
from .player import PreEscucha, Reproduccion, ReproduccionAudio
from .theme import (BG, BORDER, CONTROL, CONTROL_BORDER, CONTROL_HOVER, ERR, FAINT, MUTED, OK, SURFACE,
                    SURFACE_2, TEXT)
from .utils import (onda, bajar_imagen, env_utf8, escapar_plantilla, fmt_preciso, fmt_tiempo, frame_en,
                    matar_arbol, nombre_seguro, parse_tiempo, ruta_libre)
from .widgets import _escala as _escala_ui
from .widgets import MIN_SELECCION, Esqueleto, LineaDeTiempo, Pantalla, Select, Tooltip

MAX_LOG = 3000            # líneas que se conservan en «Detalles»
N_TIRA = 18               # fotogramas de la línea de tiempo

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def _hilo(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


def _popen(cmd, **kw):
    return subprocess.Popen(cmd, text=True, encoding="utf-8", errors="replace",
                            creationflags=NO_WINDOW, env=env_utf8(), **kw)


class VideraCatch(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.configure(fg_color=BG)
        escala = ctk.ScalingTracker.get_window_scaling(self)
        ancho_pant = int(self.winfo_screenwidth() / escala)
        alto_pant = int(self.winfo_screenheight() / escala)
        # Abre maximizada, pero sin pasar de 1280×720: en pantallas más grandes queda de ese tamaño, centrada
        ancho, alto = min(1280, ancho_pant - 40), min(720, alto_pant - 120)
        self.geometry(f"{ancho}x{alto}+{max(0, (ancho_pant - ancho) // 2)}"
                      f"+{max(0, (alto_pant - alto - 90) // 2)}")
        self.minsize(1000, 620)
        if ancho_pant <= 1280 + 40 or alto_pant <= 720 + 120:
            self.after(0, lambda: self.state("zoomed"))
        if os.path.isfile(ICONO):
            try:
                self.iconbitmap(ICONO)
            except tk.TclError:
                pass

        self.cfg = cargar_config()
        tema.set_acento(self.cfg.get("acento", "Amarillo"))
        # Sesión de YouTube: cookies exportadas al iniciar sesión desde la app
        self._cuenta = (self.cfg.get("cuenta") or {}) if cuenta.hay_sesion() else None
        if self._cuenta is not None and not isinstance(self._cuenta, dict):
            self._cuenta = {}
        ytdlp.set_archivo_cookies(cuenta.COOKIES_TXT if self._cuenta is not None else None)
        ytdlp.set_perfil_navegador((self._cuenta or {}).get("perfil"))
        guardada = self.cfg.get("carpeta")
        self.carpeta = guardada if guardada and os.path.isdir(guardada) else carpeta_videos()
        g_audio = self.cfg.get("carpeta_audio")
        # Cada pestaña recuerda su carpeta y su formato
        self.modo = "video"
        self.vista = "buscar"             # «buscar» (resultados) o «descarga» (Video / Audio)
        self._item = None                 # resultado elegido para descargar
        self._historial = [h for h in self.cfg.get("historial", []) if isinstance(h, dict) and h.get("archivo")]
        self._panel_hist = None
        self._desc_meta = None
        self._busqueda_job = None
        self._ultima_consulta = ""
        self._carpetas = {"video": self.carpeta,
                          "audio": g_audio if g_audio and os.path.isdir(g_audio) else carpeta_musica()}
        self._formatos = {"video": self.cfg.get("formato"), "audio": self.cfg.get("formato_audio")}
        self._nombres = {"video": "", "audio": ""}
        self._calidad_pendiente = None    # calidades de un video que llegó mientras se veía Audio
        self.pista = None                 # tema elegido en la pestaña Audio
        self._escucha = None              # PreEscucha en curso
        self._fila_escucha = None
        self._escucha_job = None
        self._busqueda_n = 0
        self._audios_video = []           # pistas de audio reales del video (codec, kbps)
        self._audios_pista = []           # ídem del tema elegido en Audio
        self._info_pista = None           # JSON del tema elegido (se reusa al descargar)
        self._leyendo_pista = None        # url del tema cuyas calidades se están leyendo
        self.audio_path = None            # audio del tema elegido, local (onda + escucha en el editor)
        self._audio_url = None            # url del tema cuyo audio se está bajando / ya bajó
        self._audio_proc = None
        self._editores = {"video": None, "audio": None}   # estado del editor de cada pestaña
        self._diferidos = []              # avisos del video que llegan mientras se ve Audio
        os.makedirs(TEMP_DIR, exist_ok=True)
        _hilo(limpiar_temporales_viejos)

        # Estado de descarga
        self.descargando = False      # desde que se aprieta «Descargar» hasta que termina
        self.proceso = None
        self.cancelado = False
        self.ultimo_archivo = None
        self.ultimo_error = ""
        self.error_red = False
        self.forzar_ipv4 = False
        self.reintentando = False
        self.intentos = 0
        self._trabajo = None          # parámetros de la descarga en curso
        self._fase_encuadre = False   # True mientras ffmpeg recorta la imagen
        self.enc_rect = None          # recorte elegido (x, y, ancho, alto) en 0..1, o None

        # Estado del video / editor
        self.duracion = None
        self.video_id = None
        self.info = None              # {url, json, ipv4, hora, …} del último video leído
        self._info_job = None
        self._info_url = None
        self._info_proc = None
        self._info_n = 0
        self.preview_url = None       # URL para la que se preparó la vista previa
        self.preview_path = None      # archivo local de baja calidad listo
        self.preview_proc = None
        self.preview_intentos = 0
        self.repro = None
        self._ultimo_n = 0
        self._scrub_t = None
        self._scrub_evt = threading.Event()
        self.cola = queue.Queue()
        self._log_pendiente = []

        self.f_word = ctk.CTkFont("Segoe UI", 22)
        self.f_word_b = ctk.CTkFont("Segoe UI", 22, "bold")
        self.f_label = ctk.CTkFont("Segoe UI", 12)
        self.f_small = ctk.CTkFont("Segoe UI", 11)
        self.f_body = ctk.CTkFont("Segoe UI", 14)
        self.f_video = ctk.CTkFont("Segoe UI", 15, "bold")
        self.f_btn = ctk.CTkFont("Segoe UI", 15, "bold")
        self.f_btn_tab = ctk.CTkFont("Segoe UI", 13, "bold")
        self.f_pista = ctk.CTkFont("Segoe UI", 13, "bold")
        self.f_mono = ctk.CTkFont("Consolas", 11)
        self.f_time = ctk.CTkFont("Consolas", 13)

        self._construir()
        _hilo(self._trabajador_scrub)
        self.after(80, self._procesar_cola)
        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.bind_all("<KeyPress-space>", self._tecla_play)
        for tecla, accion in (("i", self._marcar_inicio), ("o", self._marcar_fin)):
            for k in (tecla, tecla.upper()):
                self.bind_all(f"<KeyPress-{k}>", lambda e, a=accion: self._tecla(e, a))

    # ── Piezas reutilizables ──────────────────────────────────────────────

    def _label(self, parent, texto, **kw):
        return ctk.CTkLabel(parent, text=texto, font=self.f_label, text_color=MUTED, anchor="w", **kw)

    def _entry(self, parent, placeholder="", height=38, **kw):
        """Campo de texto; al tener el foco el borde toma el color de acento."""
        e = ctk.CTkEntry(parent, placeholder_text=placeholder, font=self.f_body, height=height,
                            fg_color=SURFACE, border_color=BORDER, border_width=1,
                            corner_radius=10, text_color=TEXT, placeholder_text_color=FAINT, **kw)
        e.bind("<FocusIn>", lambda _e: e.configure(border_color=tema.SEL), add="+")
        e.bind("<FocusOut>", lambda _e: e.configure(border_color=BORDER), add="+")
        return e

    def _menu(self, parent, valores, valor, comando=None, alto=38, ancho=140, fuente=None):
        """Select con borde (desplegable propio)."""
        return Select(parent, valores, valor, comando, alto=alto, ancho=ancho,
                      fuente=fuente or self.f_body, tam_lista=10 if alto <= 32 else 11)

    def _ghost(self, parent, texto, comando, **kw):
        opciones = dict(font=self.f_label, fg_color=CONTROL, hover_color=CONTROL_HOVER, text_color=TEXT,
                        border_width=1, border_color=CONTROL_BORDER, corner_radius=10)
        opciones.update(kw)
        return ctk.CTkButton(parent, text=texto, command=comando, **opciones)

    def _link(self, parent, texto, comando, color=MUTED):
        return ctk.CTkButton(parent, text=texto, command=comando, font=self.f_label,
                             fg_color="transparent", hover_color=SURFACE,
                             text_color=color, width=0, height=26)

    # ── Construcción de la interfaz ───────────────────────────────────────

    def _construir(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self._construir_header()

        # Vista Buscar: resultados de video y audio a todo el ancho
        self.lista_audio = ListaAudio(self, self.f_pista, self.f_small, self.f_btn_tab)
        self.lista_audio.grid(row=2, column=0, sticky="nsew", padx=28, pady=(18, 24))
        self.grid_rowconfigure(1, weight=0)

        # Vista de descarga (pestañas Video y Audio)
        cuerpo = ctk.CTkFrame(self, fg_color="transparent")
        self.cuerpo = cuerpo
        cuerpo.grid(row=2, column=0, sticky="nsew", padx=28, pady=(18, 24))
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
        self.editor.grid(row=1, column=0, sticky="ew", pady=(14, 0))
        self._actualizar_seleccion()
        if self.m_calidad.get() == ytdlp.SOLO_AUDIO:
            self.m_encuadre.configure(state="disabled")
        self.pantalla.set_encuadre(self._ratio())
        cuerpo.grid_remove()
        self.e_buscar.focus_set()

    def _construir_header(self):
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=28, pady=(20, 0))
        head.grid_columnconfigure(1, weight=1)
        if os.path.isfile(WORDMARK_PNG):
            logo = self._logo_grande(Image.open(WORDMARK_PNG).convert("RGBA"))
            alto = 40
            self._logo = ctk.CTkImage(logo, logo, size=(round(logo.width * alto / logo.height), alto))
            ctk.CTkLabel(head, image=self._logo, text="").grid(row=0, column=0)
        else:
            marca = ctk.CTkFrame(head, fg_color="transparent")
            marca.grid(row=0, column=0)
            ctk.CTkLabel(marca, text="Videra", font=self.f_word, text_color=TEXT).grid(row=0, column=0)
            ctk.CTkLabel(marca, text="Catch", font=self.f_word_b, text_color=TEXT).grid(row=0, column=1)
        # El buscador, único, al lado del logo
        self._construir_barra_url(head).grid(row=0, column=1, sticky="ew", padx=(24, 16))
        self._construir_acentos(head).grid(row=0, column=2, padx=(0, 8))
        ico = icono("historial", 40, MUTED)
        self._ico_hist = ctk.CTkImage(ico, ico, size=(17, 17))
        self.b_hist = self._ghost(head, "", self._alternar_historial, width=40, height=40, image=self._ico_hist)
        self.b_hist.grid(row=0, column=3, padx=(0, 8))
        Tooltip(self.b_hist, "Historial de descargas")
        ico = icono("actualizar", 36, MUTED)
        self._ico_update = ctk.CTkImage(ico, ico, size=(15, 15))
        self.b_update = self._ghost(head, "yt-dlp", self._actualizar_ytdlp, width=0, height=40,
                                    image=self._ico_update, compound="left", text_color=MUTED,
                                    font=self.f_small)
        self.b_update.grid(row=0, column=4)
        Tooltip(self.b_update, "Actualizar yt-dlp\n"
                "yt-dlp es el programa que baja los videos y la música. YouTube y SoundCloud cambian "
                "seguido y lo rompen: si una búsqueda o descarga empieza a fallar, tocá acá para "
                "bajar la última versión.")

        # Debajo, solo en la vista de descarga: volver a los resultados
        self.fila_volver = ctk.CTkFrame(self, fg_color="transparent")
        self.fila_volver.grid(row=1, column=0, sticky="ew", padx=28, pady=(14, 0))
        self.b_volver = self._ghost(self.fila_volver, "←  Resultados", lambda: self._ir_a_pestaña("buscar"),
                                    width=0, height=32, text_color=MUTED)
        self.b_volver.grid(row=0, column=0, sticky="w")
        self.fila_volver.grid_remove()


        self.b_cuenta = self._ghost(head, "Iniciar sesión", self._click_cuenta, height=40, width=0,
                                    compound="left", anchor="center")
        self.b_cuenta.grid(row=0, column=5, sticky="e", padx=(8, 0))
        Tooltip(self.b_cuenta, self._ayuda_cuenta)
        self.b_nueva = ctk.CTkButton(head, text="", command=self._alternar_panel_update, height=40, width=0,
                                     corner_radius=10, font=self.f_btn_tab, compound="left")
        Tooltip(self.b_nueva, "Hay una versión nueva de VideraCatch. Tocá para ver qué trae y actualizar.")
        self._update = None                   # (tag, notas) del release más nuevo
        self._panel_up = None
        self._bajando_update = False
        self.after(3000, lambda: _hilo(self._hilo_buscar_update))
        self._login_cancelar = None
        self._foto_cuenta = None
        self._pintar_cuenta()
        if self._cuenta is not None:
            _hilo(self._hilo_datos_cuenta, False)

    @staticmethod
    def _logo_grande(img, factor=1.5):
        """El logo con el texto «VideraCatch» más grande respecto de la marca VC."""
        alfa = img.getchannel("A")
        W, H = img.size
        con_tinta = [alfa.crop((x, 0, x + 1, H)).getbbox() is not None for x in range(W)]
        # La marca termina en el primer hueco ancho (columnas vacías) desde la izquierda
        x, fin_marca, ini_texto = 0, None, None
        while x < W:
            if not con_tinta[x]:
                y = x
                while y < W and not con_tinta[y]:
                    y += 1
                if y - x > 8 and fin_marca is None and x > 0:
                    fin_marca, ini_texto = x, y
                    break
                x = y
            x += 1
        if fin_marca is None:
            return img
        marca = img.crop((0, 0, fin_marca, H))
        texto = img.crop((ini_texto, 0, W, H))
        caja = texto.getbbox()
        if not caja:
            return img
        texto = texto.crop(caja)
        texto = texto.resize((round(texto.width * factor), round(texto.height * factor)), Image.LANCZOS)
        hueco = ini_texto - fin_marca
        out = Image.new("RGBA", (fin_marca + hueco + texto.width, H), (0, 0, 0, 0))
        out.alpha_composite(marca, (0, 0))
        out.alpha_composite(texto, (fin_marca + hueco, (H - texto.height) // 2))
        return out

    # ── Cuenta de YouTube (Premium) ───────────────────────────────────────

    @staticmethod
    def _icono_youtube(tam):
        k = 4
        T = tam * k
        img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        alto = T * 0.72
        y0 = (T - alto) / 2
        d.rounded_rectangle((0, y0, T - 1, y0 + alto), radius=alto * 0.28, fill="#ff0033")
        c, a = T / 2, alto * 0.22
        d.polygon([(c - a * 0.8, c - a), (c - a * 0.8, c + a), (c + a * 1.1, c)], fill="#ffffff")
        return img.resize((tam, tam), Image.LANCZOS)

    @staticmethod
    def _avatar(img, tam):
        k = 4
        img = ImageOps.fit(img.convert("RGB"), (tam * k, tam * k), Image.LANCZOS)
        mascara = Image.new("L", img.size, 0)
        ImageDraw.Draw(mascara).ellipse((0, 0, tam * k - 1, tam * k - 1), fill=255)
        img.putalpha(mascara)
        return img.resize((tam, tam), Image.LANCZOS)

    def _pintar_cuenta(self):
        tam = 20
        if self._login_cancelar is not None:
            img, texto = self._icono_youtube(tam), "Terminá en el navegador…  ✕"
        elif self._cuenta is not None:
            nombre = self._cuenta.get("nombre") or "YouTube"
            if len(nombre) > 18:
                nombre = nombre[:17] + "…"
            img = self._foto_cuenta or self._icono_youtube(tam)
            texto = nombre + ("  ·  Premium" if self._cuenta.get("premium") else "")
        else:
            img, texto = self._icono_youtube(tam), "Iniciar sesión"
        self._img_cuenta = ctk.CTkImage(img, img, size=(tam, tam))
        self.b_cuenta.configure(image=self._img_cuenta, text=texto)

    def _ayuda_cuenta(self):
        if self._login_cancelar is not None:
            return "Esperando que inicies sesión en el navegador. Tocá de nuevo para cancelar."
        if self._cuenta is None:
            return ("¿Para qué sirve?\n"
                    "Conectando tu cuenta de YouTube, las descargas de YouTube y YouTube Music usan tu sesión:\n\n"
                    "•  Con YouTube Premium el audio sale en la mejor calidad (unos 256 kbps; sin Premium, 128–160).\n"
                    "•  Podés bajar videos con restricción de edad, privados o solo para miembros a los que tengas acceso.\n"
                    "•  YouTube bloquea menos las descargas.\n\n"
                    "Se usa la sesión de tu navegador (Zen, Chrome, Brave…); la app no ve tu contraseña.")
        nombre = self._cuenta.get("nombre") or "tu cuenta"
        if self._cuenta.get("premium"):
            return (f"Conectado como {nombre} con YouTube Premium: el audio de YouTube y YouTube Music "
                    "sale en la mejor calidad (unos 256 kbps).\nTocá para volver a iniciar sesión o cerrarla.")
        return (f"Conectado como {nombre}. Sirve para videos con restricción de edad o solo para miembros; "
                "con YouTube Premium además tendrías el audio en mejor calidad.\n"
                "Tocá para volver a iniciar sesión o cerrarla.")

    def _click_cuenta(self):
        if self._login_cancelar is not None:            # cancelar el inicio en curso
            self._login_cancelar.set()
            return
        menu = self._menu_oscuro()
        if self._cuenta is None:
            menu.add_command(label="Iniciar sesión con…", state="disabled")
            menu.add_separator()
            self._opciones_navegador(menu)
        else:
            estado = "YouTube Premium" if self._cuenta.get("premium") else "Cuenta de YouTube"
            menu.add_command(label=estado, state="disabled")
            menu.add_separator()
            sub = self._menu_oscuro(menu)
            self._opciones_navegador(sub)
            menu.add_cascade(label="Volver a iniciar sesión con", menu=sub)
            menu.add_command(label="Cerrar sesión", command=self._cerrar_sesion)
        b = self.b_cuenta
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height() + 4)

    def _menu_oscuro(self, padre=None):
        return tk.Menu(padre or self, tearoff=0, bg=SURFACE, fg=TEXT, activebackground=CONTROL_HOVER,
                       activeforeground=TEXT, disabledforeground=FAINT, selectcolor=tema.SEL, bd=0,
                       font=("Segoe UI", 10))

    def _opciones_navegador(self, menu):
        """Un ítem por navegador instalado; el predeterminado de Windows va primero."""
        navs = cuenta.navegadores()
        nombres = [n["nombre"] for n in navs]
        ultimo = self.cfg.get("navegador_login")
        if ultimo not in nombres:
            ultimo = nombres[0] if nombres else ""
        self._var_nav = tk.StringVar(value=ultimo)
        for nav in navs:
            etiqueta = nav["nombre"] + ("  (predeterminado)" if nav["predeterminado"] else "")
            menu.add_radiobutton(label=etiqueta, value=nav["nombre"], variable=self._var_nav,
                                 command=lambda n=nav: self._iniciar_sesion(n))
        if not navs:
            menu.add_command(label="No se encontró ningún navegador compatible", state="disabled")

    def _iniciar_sesion(self, nav):
        self.cfg["navegador_login"] = nav["nombre"]
        self._guardar()
        self._login_cancelar = threading.Event()
        self._pintar_cuenta()
        if nav["tipo"] == "firefox":
            self._estado(f"Buscando tu sesión de YouTube en {nav['nombre']}… Si no la tenés, "
                         "iniciá sesión en la pestaña que se abre.")
        else:
            self._estado(f"Iniciá sesión en YouTube en la ventana de {nav['nombre']}. Se cierra sola al terminar.")
        _hilo(self._hilo_login, nav, self._login_cancelar)

    def _hilo_login(self, nav, cancelado):
        try:
            ok, error = cuenta.iniciar_sesion(nav, cancelado), None
        except Exception as e:                          # noqa: BLE001 — se muestra en la UI
            ok, error = False, str(e)
        self.cola.put(("llamar", self._login_listo, (ok, error, cancelado.is_set())))

    def _login_listo(self, ok, error, cancelado):
        self._login_cancelar = None
        if ok:
            perfil = ok if isinstance(ok, str) else None      # sesión del navegador tipo Firefox
            ytdlp.set_archivo_cookies(cuenta.COOKIES_TXT)
            ytdlp.set_perfil_navegador(perfil)
            self._cuenta = {"nombre": "", "foto": "", "premium": False, "perfil": perfil}
            nav = self.cfg.get("navegador_login") or "el navegador"
            self._estado(f"Usando tu sesión de {nav}. Leyendo tu cuenta…" if perfil
                         else "Sesión iniciada. Leyendo tu cuenta…", OK)
            _hilo(self._hilo_datos_cuenta, True)
        elif error:
            self._estado(f"No se pudo iniciar sesión: {error}", ERR)
        elif not cancelado:
            self._estado("Se cerró la ventana sin iniciar sesión.")
        else:
            self._estado("Inicio de sesión cancelado.")
        self._pintar_cuenta()

    def _hilo_datos_cuenta(self, avisar):
        perfil = (self._cuenta or {}).get("perfil")
        if perfil:
            cuenta.usar_perfil(perfil)                  # copia fresca para leer nombre y Premium
        datos = cuenta.datos_cuenta()
        foto = None
        if datos.get("foto"):
            try:
                foto = self._avatar(bajar_imagen(datos["foto"]), 20)
            except Exception:                           # noqa: BLE001 — sin foto se usa el ícono
                foto = None
        self.cola.put(("llamar", self._datos_cuenta_listos, (datos, foto, avisar)))

    def _datos_cuenta_listos(self, datos, foto, avisar):
        if self._cuenta is None:                        # cerró sesión mientras tanto
            return
        if datos.get("nombre"):
            self._cuenta = {**datos, "perfil": self._cuenta.get("perfil")}
        self._foto_cuenta = foto or self._foto_cuenta
        self._pintar_cuenta()
        self._guardar()
        if avisar:
            if datos.get("premium"):
                self._estado("Conectado con YouTube Premium: el audio sale en la mejor calidad.", OK)
            else:
                self._estado("Sesión de YouTube conectada.", OK)

    def _cerrar_sesion(self):
        cuenta.cerrar_sesion()
        ytdlp.set_archivo_cookies(None)
        ytdlp.set_perfil_navegador(None)
        self._cuenta, self._foto_cuenta = None, None
        self._pintar_cuenta()
        self._guardar()
        self._estado("Sesión de YouTube cerrada.")

    @staticmethod
    def _punto(color, tam, aro=False):
        k = 4
        T = tam * k
        img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        if aro:
            d.ellipse((0, 0, T - 1, T - 1), outline=TEXT, width=k * 2)
            m = k * 5
            d.ellipse((m, m, T - 1 - m, T - 1 - m), fill=color)
        else:
            d.ellipse((k, k, T - 1 - k, T - 1 - k), fill=color)
        return img.resize((tam, tam), Image.LANCZOS)

    def _construir_acentos(self, parent):
        """Botón con el color del acento; al tocarlo se elige otro en un desplegable."""
        self.b_acento = self._ghost(parent, "▾", self._menu_acentos, width=56, height=40,
                                    compound="left", text_color=MUTED, font=self.f_small)

        def dibujar():
            img = self._punto(tema.SEL, 36)
            self._ico_acento = ctk.CTkImage(img, img, size=(16, 16))
            self.b_acento.configure(image=self._ico_acento)
        self._dibujar_acentos = dibujar
        dibujar()
        return self.b_acento

    def _menu_acentos(self):
        menu = self._menu_oscuro()
        self._imgs_menu_acento = []
        self._var_acento = tk.StringVar(value=tema.ACENTO)
        for nombre, color in tema.ACENTOS.items():
            img = ImageTk.PhotoImage(self._punto(color, 16))
            self._imgs_menu_acento.append(img)
            menu.add_radiobutton(label=f"  {nombre}", image=img, compound="left", value=nombre,
                                 variable=self._var_acento,
                                 command=lambda n=nombre: self._elegir_acento(n))
        b = self.b_acento
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height() + 4)

    def _elegir_acento(self, nombre):
        tema.set_acento(nombre)
        self._dibujar_acentos()
        self.linea.aplicar_acento()
        self.progreso.set(self.progreso.get())      # recolorea (respeta el «vacío»)
        self._pintar_tarjeta_fin()
        self._pintar_fija()
        self.lista_audio.aplicar_acento()
        self._pintar_buscar()
        self._pintar_play_grande()
        if self._update and not getattr(self, "_bajando_update", False):
            self._pintar_nueva()
        self.sw_audio.configure(progress_color=tema.SEL)
        if not self.descargando:
            self.b_descargar.configure(fg_color=tema.SEL, hover_color=tema.SEL_HOVER)
        foco = self.focus_get()
        if isinstance(getattr(foco, "master", None), ctk.CTkEntry):
            foco.master.configure(border_color=tema.SEL)
        self.pantalla.refrescar()
        self._guardar()

    def _construir_barra_url(self, parent):
        """Un solo buscador: texto o link (YouTube, YouTube Music, SoundCloud…). Busca solo."""
        barra = ctk.CTkFrame(parent, fg_color="transparent")
        barra.grid_columnconfigure(0, weight=1)
        self.e_buscar = self._entry(
            barra, "Buscá un video o una canción, o pegá un link…", height=40)
        self.e_buscar.grid(row=0, column=0, sticky="ew")
        self.e_buscar.bind("<Return>", lambda _e: self._buscar_audio())
        self.e_buscar.bind("<KeyRelease>", self._al_escribir, add="+")
        self.e_buscar.bind("<<Paste>>", lambda _e: self.after(60, lambda: self._programar_busqueda(150)),
                           add="+")
        ico = icono("pegar", 40, TEXT)
        self._ico_pegar = ctk.CTkImage(ico, ico, size=(19, 19))
        self.b_pegar = self._ghost(barra, "", self._pegar, width=40, height=40, image=self._ico_pegar)
        self.b_pegar.grid(row=0, column=1, padx=(8, 0))
        self.b_buscar = ctk.CTkButton(barra, text="Buscar", command=self._buscar_audio, font=self.f_btn_tab,
                                      width=100, height=40, corner_radius=10, compound="left")
        self.b_buscar.grid(row=0, column=2, padx=(8, 0))
        self._pintar_buscar()
        # Link del video que se está editando (interno: lo llena el resultado elegido)
        self.e_url = ctk.CTkEntry(barra)
        return barra

    def _pintar_buscar(self):
        txt = tema.TEXTO_SOBRE_ACENTO
        ico = icono("buscar", 40, txt)
        self._ico_buscar = ctk.CTkImage(ico, ico, size=(17, 17))
        self.b_buscar.configure(image=self._ico_buscar, fg_color=tema.SEL, hover_color=tema.SEL_HOVER,
                                text_color=txt)

    def _construir_visor(self, col):
        col.grid_columnconfigure(0, weight=1)
        col.grid_rowconfigure(0, weight=1)

        # Pantalla (o registro, cuando se abren los detalles)
        # La caja negra toma la proporción del video y se centra en el espacio disponible
        self.zona_video = ctk.CTkFrame(col, fg_color="transparent")
        self.zona_video.grid(row=0, column=0, sticky="nsew")
        self.zona_video.bind("<Configure>", lambda _e: self._ajustar_caja())
        self.aspecto_video = 16 / 9
        self.marco_pantalla = ctk.CTkFrame(self.zona_video, fg_color="#000000", corner_radius=0)
        self.marco_pantalla.grid_propagate(False)
        self.marco_pantalla.grid_columnconfigure(0, weight=1)
        self.marco_pantalla.grid_rowconfigure(0, weight=1)
        self.pantalla = Pantalla(self.marco_pantalla, al_click=self._play_pausa, fondo=BG, radio=0,
                                 al_mover_encuadre=self._al_mover_encuadre)
        self.pantalla.grid(row=0, column=0, sticky="nsew")
        self.pantalla.mensaje("Buscá un video arriba y tocá «Descargar»")

        self.log = ctk.CTkTextbox(col, font=self.f_mono, fg_color=SURFACE,
                                  border_color=BORDER, border_width=1, corner_radius=14,
                                  text_color=MUTED, wrap="none")
        self.log.configure(state="disabled")

        # Canción elegida (en lugar del video): portada grande sobre su propia portada desenfocada,
        # con el play de la pre-escucha bien a la vista
        self.zona_audio = ctk.CTkFrame(col, fg_color="transparent")
        self.zona_audio.grid_columnconfigure(0, weight=1)
        self.zona_audio.grid_rowconfigure(0, weight=1)
        self.escena = tk.Canvas(self.zona_audio, bg=BG, highlightthickness=0, bd=0)
        self.escena.grid(row=0, column=0, sticky="nsew")
        self.escena.bind("<Configure>", lambda _e: self._programar_escena())
        self.escena.tag_bind("play", "<Button-1>", lambda _e: self._play_pausa())
        self.escena.tag_bind("play", "<Enter>", lambda _e: self.escena.configure(cursor="hand2"))
        self.escena.tag_bind("play", "<Leave>", lambda _e: self.escena.configure(cursor=""))
        self._portada_img = None              # (url, imagen) de la portada mostrada
        self._job_escena = None
        self._escena_play = None              # (x, y, tamaño) del play grande

        # Editor: controles + línea de tiempo
        self.editor = ctk.CTkFrame(col, fg_color=SURFACE, corner_radius=14, border_width=1,
                                   border_color=BORDER)
        self.editor.grid_columnconfigure(0, weight=1)

        ctrl = ctk.CTkFrame(self.editor, fg_color="transparent")
        ctrl.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 0))
        ctrl.grid_columnconfigure(1, weight=1)
        self.l_tiempo = ctk.CTkLabel(ctrl, text="0:00.0", font=self.f_time, text_color=TEXT,
                                     width=62, anchor="w")
        self.l_tiempo.grid(row=0, column=0, padx=(2, 8))
        # Pestaña Audio: botón para escuchar la selección (en Video se reproduce desde la pantalla)
        tam = round(30 * ctk.ScalingTracker.get_widget_scaling(ctrl))
        self.b_play_audio = tk.Canvas(ctrl, width=tam, height=tam, bg=SURFACE, highlightthickness=0, bd=0,
                                      cursor="hand2")
        self.b_play_audio.bind("<Button-1>", lambda _e: self._play_pausa())
        self._ph_play_audio = None

        # Zoom de la línea de tiempo: − · nivel (clic = ver todo) · +
        zoom = ctk.CTkFrame(ctrl, fg_color=SURFACE, border_width=1, border_color=CONTROL_BORDER,
                            corner_radius=8, height=30)
        zoom.grid(row=0, column=1, sticky="e", padx=(0, 8))
        kw = dict(width=24, height=24, corner_radius=5, fg_color=CONTROL, hover_color=CONTROL_HOVER,
                  text_color=TEXT, font=self.f_btn_tab)
        ctk.CTkButton(zoom, text="−", command=lambda: self.linea.acercar(1 / 1.6), **kw).grid(
            row=0, column=0, padx=(3, 0), pady=3)
        self.b_zoom = ctk.CTkButton(zoom, text="1×", command=lambda: self.linea.acercar(None), width=36,
                                    height=24, corner_radius=5, fg_color="transparent",
                                    hover_color=CONTROL_HOVER, text_color=MUTED, font=self.f_label)
        self.b_zoom.grid(row=0, column=1, padx=2, pady=3)
        ctk.CTkButton(zoom, text="+", command=lambda: self.linea.acercar(1.6), **kw).grid(
            row=0, column=2, padx=(0, 3), pady=3)

        # Inicio y fin: cada uno es un solo bloque con el botón de marcar y el tiempo editable
        self.e_inicio = self._marca(ctrl, "[  Inicio", self._marcar_inicio, "0:00", boton_primero=True)
        self.e_inicio.bloque.grid(row=0, column=2)
        ctk.CTkLabel(ctrl, text="→", font=self.f_label, text_color=FAINT).grid(row=0, column=3, padx=5)
        self.e_fin = self._marca(ctrl, "Fin  ]", self._marcar_fin, "fin", boton_primero=False)
        self.e_fin.bloque.grid(row=0, column=4)
        for e, cual in ((self.e_inicio, "ini"), (self.e_fin, "fin")):
            e.bind("<Return>", lambda _e, c=cual: self._entradas_a_linea(c))
            e.bind("<FocusOut>", lambda _e, c=cual: self._entradas_a_linea(c))

        # Duración: se puede escribir y fijar; fijada, la selección se desplaza sin cambiar de largo
        self.e_dur = self._marca(ctrl, "Fijar", self._alternar_fija, "duración", boton_primero=False)
        self.e_dur.bloque.grid(row=0, column=5, padx=(8, 0))
        self.e_dur.bind("<Return>", lambda _e: self._duracion_a_linea())
        self.e_dur.bind("<FocusOut>", lambda _e: self._duracion_a_linea())

        # Encuadre: recortar la imagen a otra relación (por ejemplo vertical para el teléfono)
        # Siempre arranca en «Original»: el encuadre se elige para cada video
        self.m_encuadre = self._menu(ctrl, list(ytdlp.ENCUADRES), "Original", self._cambiar_encuadre,
                                     alto=30, ancho=132, fuente=self.f_label)
        self.m_encuadre.marco.grid(row=0, column=6, padx=(8, 0))

        self.linea = LineaDeTiempo(self.editor, self._al_cambiar_rango, self._al_mover_cabezal)
        self.linea.al_zoom = lambda z: self.b_zoom.configure(
            text=f"{z:.0f}×" if z >= 9.5 else f"{z:.1f}×".replace(".0×", "×"),
            text_color=tema.SEL if z > 1.001 else MUTED)
        self.linea.grid(row=1, column=0, sticky="ew", padx=8, pady=(8, 10))
        # «Reintentar» encima de la onda, solo cuando no se pudo cargar
        ico = icono("actualizar", 32, TEXT)
        self._ico_onda = ctk.CTkImage(ico, ico, size=(14, 14))
        self.b_onda = self._ghost(self.linea, "Reintentar cargar la onda", self._recargar_onda, height=28,
                                  width=0, image=self._ico_onda, compound="left", font=self.f_small,
                                  corner_radius=8)

    def _marca(self, parent, texto, comando, placeholder, boton_primero):
        """Bloque con borde: botón «Marcar» + tiempo editable, separados por una línea."""
        bloque = ctk.CTkFrame(parent, fg_color=SURFACE, border_width=1, border_color=CONTROL_BORDER,
                              corner_radius=8, height=30)
        boton = ctk.CTkButton(bloque, text=texto, command=comando, font=self.f_label, width=0,
                              height=24, corner_radius=5, fg_color=CONTROL,
                              hover_color=CONTROL_HOVER, text_color=TEXT)
        linea = tk.Frame(bloque, width=1, bg=CONTROL_BORDER, bd=0, highlightthickness=0)
        entrada = ctk.CTkEntry(bloque, placeholder_text=placeholder, font=self.f_time, width=78,
                               height=24, border_width=0, corner_radius=0, fg_color=SURFACE,
                               text_color=TEXT, placeholder_text_color=FAINT, justify="center")
        orden = (boton, linea, entrada) if boton_primero else (entrada, linea, boton)
        for k, w in enumerate(orden):
            w.grid(row=0, column=k, sticky="ns" if w is linea else "", pady=3 if w is linea else 3,
                   padx=(3, 0) if k == 0 else ((0, 3) if k == 2 else 4))
        entrada.bloque = bloque
        entrada.boton = boton
        return entrada

    def _ajustar_caja(self):
        """Tamaño de la caja negra: el mayor posible con la proporción del video."""
        z = self.zona_video
        esc = ctk.ScalingTracker.get_widget_scaling(z)
        W, H = z.winfo_width() / esc, z.winfo_height() / esc
        if W < 20 or H < 20:
            return
        borde = 0                                  # el video ocupa toda la caja
        a = self.aspecto_video or 16 / 9
        w = min(W, (H - borde) * a + borde)
        h = min(H, (w - borde) / a + borde)
        # CTk no acepta el tamaño en place(): va por configure y la caja no se adapta al contenido
        self.marco_pantalla.configure(width=w, height=h)
        if not self.marco_pantalla.winfo_ismapped():
            self.marco_pantalla.place(relx=0.5, rely=0.5, anchor="center")

    def _separador(self, parent, row, padx=22, pady=10):
        # tk.Frame: los CTkFrame de 1 px no se dibujan
        tk.Frame(parent, height=1, bg=BORDER, bd=0, highlightthickness=0).grid(
            row=row, column=0, sticky="ew", padx=padx, pady=pady)

    def _construir_panel(self, p):
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(1, weight=1)
        X = 22                                      # margen lateral del panel
        pad = dict(padx=X)

        # Arriba: contenido con scroll que solo aparece si no entra
        c = ctk.CTkScrollableFrame(p, fg_color="transparent", corner_radius=0,
                                   scrollbar_button_color=BORDER, scrollbar_button_hover_color=FAINT)
        c.grid(row=1, column=0, sticky="nsew", padx=(1, 4), pady=(8, 2))
        c.grid_columnconfigure(0, weight=1)
        self._scroll_panel = c
        for w in (c, c._parent_canvas):
            w.bind("<Configure>", lambda _e: self.after_idle(self._ajustar_scroll), add="+")

        # Info del video (con esqueleto animado mientras carga) y, en su lugar, la del tema de audio
        ancho_txt = 340 - 2 * X - 12
        self.cab_video = ctk.CTkFrame(c, fg_color="transparent")
        self.cab_video.grid(row=0, column=0, rowspan=2, sticky="ew", **pad)
        self.cab_video.grid_columnconfigure(0, weight=1)
        self.l_titulo = ctk.CTkLabel(self.cab_video, text="Ningún video todavía", font=self.f_video,
                                     text_color=TEXT, anchor="w", justify="left", wraplength=ancho_txt)
        self.l_titulo.grid(row=0, column=0, sticky="ew", pady=(10, 0))
        self.l_meta = ctk.CTkLabel(self.cab_video, text="Elegilo en la búsqueda", font=self.f_label,
                                   text_color=MUTED, anchor="w", justify="left", wraplength=ancho_txt)
        self.l_meta.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        self.esqueleto = Esqueleto(self.cab_video, SURFACE, [(1.0, 14, 4), (0.62, 14, 8), (0.4, 10, 10)])
        self.cab_audio = ctk.CTkFrame(c, fg_color="transparent")
        self.cab_audio.grid_columnconfigure(0, weight=1)
        self.a_titulo = ctk.CTkLabel(self.cab_audio, text="Ningún tema elegido", font=self.f_video,
                                     text_color=TEXT, anchor="w", justify="left", wraplength=ancho_txt)
        self.a_titulo.grid(row=0, column=0, sticky="ew", pady=(10, 0))
        self.a_meta = ctk.CTkLabel(self.cab_audio, text="Buscá y elegí un tema de la lista", font=self.f_label,
                                   text_color=MUTED, anchor="w", justify="left", wraplength=ancho_txt)
        self.a_meta.grid(row=1, column=0, sticky="ew", pady=(2, 0))

        self._separador(c, 2)

        # Calidad / formato
        opts = ctk.CTkFrame(c, fg_color="transparent")
        opts.grid(row=3, column=0, sticky="ew", **pad)
        opts.grid_columnconfigure((0, 1), weight=1, uniform="o")
        self.l_calidad_lbl = self._label(opts, "Calidad")
        self.l_calidad_lbl.grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.l_formato_lbl = self._label(opts, "Formato")
        # La preferencia guardada se respeta si el video la tiene; si no, va la más alta
        self._pref_calidad = self.cfg.get("calidad")
        if self._pref_calidad == ytdlp.SOLO_AUDIO:   # config vieja: el audio ahora se elige en Formato
            self._pref_calidad = None
        calidad = self._pref_calidad if self._pref_calidad in ytdlp.CALIDADES_BASE else "1080p"
        self.m_calidad = self._menu(opts, [c for c in ytdlp.CALIDADES_BASE if c != ytdlp.SOLO_AUDIO],
                                    calidad, self._elegir_calidad)
        self.m_calidad.marco.grid(row=1, column=0, sticky="ew")
        # Formato: en audio cada opción dice la calidad real que va a tener el archivo
        self._ops_formato = self._opciones_formato(calidad)
        etiquetas = [o["label"] for o in self._ops_formato]
        elegida = next((o["label"] for o in self._ops_formato
                        if o["ext"] == self._formatos["video"] and not o.get("audio")), etiquetas[0])
        self.m_formato = self._menu(opts, etiquetas, elegida, lambda _v: self._actualizar_seleccion())
        # Solo audio: pasa al editor de audio (onda y portada) con el mismo video
        self.sw_audio = ctk.CTkSwitch(opts, text="Solo audio", command=self._alternar_solo_audio,
                                      font=self.f_label, text_color=TEXT, switch_width=38, switch_height=20,
                                      fg_color=CONTROL_BORDER, progress_color=tema.SEL,
                                      button_color=TEXT, button_hover_color=TEXT)
        self.sw_audio.grid(row=4, column=0, columnspan=2, sticky="w", pady=(14, 0))
        self._ubicar_opciones()

        # Nombre
        self._label(c, "Nombre del archivo").grid(row=4, column=0, sticky="w", pady=(10, 4), **pad)
        self.e_nombre = self._entry(c, "Se completa con el título")
        self.e_nombre.grid(row=5, column=0, sticky="ew", **pad)

        # Carpeta
        carp = ctk.CTkFrame(c, fg_color="transparent")
        carp.grid(row=6, column=0, sticky="ew", pady=(6, 0), **pad)
        carp.grid_columnconfigure(0, weight=1)
        self.l_carpeta = ctk.CTkLabel(carp, text="", font=self.f_small, text_color=MUTED, anchor="w")
        self.l_carpeta.grid(row=0, column=0, sticky="w")
        self._ghost(carp, "Cambiar", self._elegir_carpeta, width=72, height=26
                    ).grid(row=0, column=1, padx=(8, 0))
        self._mostrar_carpeta()


        # Abajo, siempre visible y separado por una línea: progreso, estado y botón
        self._separador(p, 2, padx=1, pady=0)
        pie = ctk.CTkFrame(p, fg_color="transparent")
        pie.grid(row=3, column=0, sticky="ew", padx=X, pady=(12, 18))
        pie.grid_columnconfigure(0, weight=1)
        # Cómo queda el archivo final; debajo el estado (texto + Detalles), la barra y el botón
        res = ctk.CTkFrame(pie, fg_color="transparent")
        res.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.l_resultado = []                 # [(título, valor)] — los títulos cambian con la pestaña
        for k, titulo in enumerate(("Formato", "Resolución", "Encuadre", "Duración")):
            res.grid_columnconfigure(k, weight=1, uniform="res")
            t = ctk.CTkLabel(res, text=titulo, font=self.f_small, text_color=FAINT, anchor="w",
                             height=16)
            pad = (0, 0 if k == 3 else 10)      # aire entre columnas: los valores no se tocan
            t.grid(row=0, column=k, sticky="w", padx=pad)
            v = ctk.CTkLabel(res, text="—", font=self.f_label, text_color=TEXT, anchor="w", height=20)
            v.grid(row=1, column=k, sticky="w", padx=pad)
            self.l_resultado.append((t, v))
        self._res = res
        self._construir_tarjeta_fin(pie)
        est = ctk.CTkFrame(pie, fg_color="transparent")
        est.grid(row=1, column=0, sticky="ew")
        est.grid_columnconfigure(0, weight=1)
        self.l_estado = ctk.CTkLabel(est, text="Listo", font=self.f_small, text_color=MUTED,
                                     anchor="w", justify="left")
        self.l_estado.grid(row=0, column=0, sticky="w")
        self.b_detalles = self._link(est, "Detalles", self._toggle_log)
        self.b_detalles.grid(row=0, column=2)

        self.progreso = ctk.CTkProgressBar(pie, height=4, corner_radius=2, fg_color=BORDER,
                                           progress_color=tema.SEL)
        # En 0 CustomTkinter igual pinta un puntito de color: se oculta usando el color del fondo
        poner = self.progreso.set

        def set_progreso(valor, *a, **kw):
            poner(valor, *a, **kw)
            vacio = valor <= 0 and self.progreso.cget("mode") == "determinate"
            self.progreso.configure(progress_color=BORDER if vacio else tema.SEL)
        self.progreso.set = set_progreso
        self.progreso.set(0)
        self.progreso.grid(row=2, column=0, sticky="ew", pady=(6, 0))

        self.b_descargar = ctk.CTkButton(
            pie, text="Descargar", command=self._accion_principal, font=self.f_btn, height=44,
            corner_radius=12, fg_color=tema.SEL, hover_color=tema.SEL_HOVER,
            text_color=tema.TEXTO_SOBRE_ACENTO)
        self.b_descargar.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self._actualizar_resultado()

    def _construir_tarjeta_fin(self, pie):
        """Aparece al terminar bien una descarga: archivo, tamaño, carpeta y botones Abrir / Carpeta."""
        t = ctk.CTkFrame(pie, fg_color=tema.mezclar(SURFACE, OK, 0.1), corner_radius=12, border_width=1,
                         border_color=tema.mezclar(SURFACE, OK, 0.45))
        t.grid_columnconfigure(1, weight=1)
        ico = icono("check", 44, OK)
        self._ico_fin = ctk.CTkImage(ico, ico, size=(22, 22))
        ctk.CTkLabel(t, text="", image=self._ico_fin, width=22).grid(row=0, column=0, rowspan=2,
                                                                     padx=(12, 10), pady=(12, 0), sticky="n")
        ctk.CTkLabel(t, text="Descarga completa", font=self.f_btn_tab, text_color=OK, anchor="w",
                     height=18).grid(row=0, column=1, sticky="w", pady=(12, 0), padx=(0, 12))
        self.l_fin_archivo = ctk.CTkLabel(t, text="", font=self.f_label, text_color=TEXT, anchor="w",
                                          justify="left", wraplength=230)
        self.l_fin_archivo.grid(row=1, column=1, sticky="w", padx=(0, 12))
        self.l_fin_meta = ctk.CTkLabel(t, text="", font=self.f_small, text_color=MUTED, anchor="w", height=16)
        self.l_fin_meta.grid(row=2, column=1, sticky="w", padx=(0, 12))
        botones = ctk.CTkFrame(t, fg_color="transparent")
        botones.grid(row=3, column=0, columnspan=2, sticky="ew", padx=12, pady=(10, 12))
        botones.grid_columnconfigure((0, 1), weight=1, uniform="fin")
        self.b_fin_abrir = ctk.CTkButton(botones, text="Abrir", command=self._abrir_archivo, height=34,
                                         corner_radius=9, font=self.f_btn_tab, compound="left")
        self.b_fin_abrir.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ico = icono("carpeta", 36, TEXT)
        self._ico_carpeta = ctk.CTkImage(ico, ico, size=(16, 16))
        self._ghost(botones, "Ver en carpeta", self._abrir_carpeta, height=34, corner_radius=9,
                    image=self._ico_carpeta, compound="left", font=self.f_btn_tab).grid(
            row=0, column=1, sticky="ew", padx=(4, 0))
        self.tarjeta_fin = t
        self._pintar_tarjeta_fin()

    def _pintar_tarjeta_fin(self):
        txt = tema.TEXTO_SOBRE_ACENTO
        ico = icono("play", 32, txt)
        self._ico_abrir = ctk.CTkImage(ico, ico, size=(13, 13))
        self.b_fin_abrir.configure(image=self._ico_abrir, fg_color=tema.SEL, hover_color=tema.SEL_HOVER,
                                   text_color=txt)

    @staticmethod
    def _tamaño(ruta):
        try:
            n = os.path.getsize(ruta)
        except OSError:
            return ""
        for unidad in ("B", "KB", "MB", "GB"):
            if n < 1024 or unidad == "GB":
                return (f"{n:.0f} {unidad}" if unidad in ("B", "KB") else f"{n:.1f} {unidad}").replace(".", ",")
            n /= 1024

    def _mostrar_fin(self, ruta):
        nombre = os.path.basename(ruta) if ruta else "Archivo"
        self.l_fin_archivo.configure(text=nombre if len(nombre) <= 70 else nombre[:69] + "…")
        carpeta = os.path.dirname(ruta) if ruta else self.carpeta
        if len(carpeta) > 28:
            carpeta = "…" + carpeta[-27:]
        self.l_fin_meta.configure(text="  ·  ".join(x for x in (self._tamaño(ruta) if ruta else "", carpeta) if x))
        self._res.grid_remove()
        self.tarjeta_fin.grid(row=0, column=0, sticky="ew", pady=(0, 10))

    def _ocultar_fin(self):
        # winfo_manager y no winfo_ismapped: con la vista de resultados al frente la tarjeta
        # no está «mapeada» pero sigue puesta, y reaparecía al abrir otro tema
        if self.tarjeta_fin.winfo_manager():
            self.tarjeta_fin.grid_remove()
            self._res.grid()

    def _abrir_archivo(self):
        if self.ultimo_archivo and os.path.isfile(self.ultimo_archivo):
            try:
                os.startfile(self.ultimo_archivo)
                return
            except OSError:
                pass
        self._abrir_carpeta()

    def _ajustar_scroll(self):
        """Muestra la barra de scroll del panel solo cuando el contenido no entra."""
        c = self._scroll_panel
        barra = c._scrollbar
        if c._parent_canvas.yview() == (0.0, 1.0):
            if barra.winfo_ismapped():
                barra.grid_remove()
        elif not barra.winfo_ismapped():
            barra.grid()

    # ── Interacciones generales ───────────────────────────────────────────

    def _es_completo(self):
        """True si la selección abarca todo el video (o todavía no hay video)."""
        L = self.linea
        return not self.duracion or (L.ini <= 0.05 and L.fin >= self.duracion - 0.05)

    def _texto_boton(self):
        if self.modo == "audio":
            return "Descargar audio" if self._es_completo() else "Descargar recorte"
        return "Descargar" if self._es_completo() else "Descargar recorte"

    def _actualizar_seleccion(self):
        """El botón dice «Descargar» o «Descargar recorte» según la selección."""
        if not self.descargando:
            self.b_descargar.configure(text=self._texto_boton())
        self._actualizar_resultado()

    def _actualizar_resultado(self):
        """Cómo queda el archivo final: formato, resolución exacta, encuadre y duración
        (en la pestaña Audio: formato, fuente, calidad y duración)."""
        if not hasattr(self, "l_resultado"):
            return
        formato = (self._formato() or "").upper()
        opcion = self._opcion()
        if self.modo == "audio":
            p = self.pista
            if not p:
                calidad_txt = "—"
            elif self._leyendo_pista == p["url"]:
                calidad_txt = "Leyendo…"
            else:
                calidad_txt = opcion.get("calidad") or "—"
            L = self.linea
            largo = (L.fin - L.ini) if self.duracion else (p["duracion"] if p else None)
            datos = [("Formato", formato), ("Fuente", (p["fuente"].replace("YouTube Music", "YT Music") or "—") if p else "—"), ("Calidad", calidad_txt),
                     ("Duración", fmt_preciso(largo) if largo else "—")]
        elif self.m_calidad.get() == ytdlp.SOLO_AUDIO:
            L = self.linea
            datos = [("Formato", formato), ("Fuente", "YouTube" if self.duracion else "—"),
                     ("Calidad", opcion.get("calidad") or "—"),
                     ("Duración", fmt_preciso(max(0, L.fin - L.ini)) if self.duracion else "—")]
        else:
            calidad = self.m_calidad.get()
            w, h = getattr(self, "_dims", {}).get(calidad, (None, None))
            ratio = self._ratio()
            if w and h:
                fw, fh = ytdlp.medidas_finales(w, h, self.enc_rect if ratio else None)
                resolucion = f"{fw} × {fh}"
            else:
                resolucion = calidad
            encuadre = self.m_encuadre.get().split(" · ")[0]
            L = self.linea
            datos = [("Formato", formato), ("Resolución", resolucion), ("Encuadre", encuadre),
                     ("Duración", fmt_preciso(max(0, L.fin - L.ini)) if self.duracion else "—")]
        for (t, v), (titulo, valor) in zip(self.l_resultado, datos):
            t.configure(text=titulo)
            v.configure(text=valor)

    def _ratio(self):
        """Relación del encuadre elegido, o None (original o solo audio)."""
        if self.m_calidad.get() == ytdlp.SOLO_AUDIO:
            return None
        return ytdlp.ENCUADRES.get(self.m_encuadre.get())

    def _cambiar_encuadre(self, _valor=None):
        self.pantalla.set_encuadre(self._ratio())
        self._actualizar_seleccion()

    def _al_mover_encuadre(self, rect):
        self.enc_rect = rect
        self._actualizar_resultado()

    def _elegir_calidad(self, calidad):
        """El usuario eligió una calidad. «Solo audio» pasa al editor de audio (onda y portada);
        una de video vuelve al editor de video. Las de video quedan como preferencia."""
        if calidad != ytdlp.SOLO_AUDIO:
            self._pref_calidad = calidad
        item = self._item if self.vista == "descarga" else None
        if item and calidad == ytdlp.SOLO_AUDIO and self.modo == "video":
            self._cambiar_modo("audio")
            self._sincronizar_item()
            return
        if item and calidad != ytdlp.SOLO_AUDIO and self.modo == "audio":
            self._calidad_video = calidad
            self._cambiar_modo("video")
            self._sincronizar_item()
            return
        self._cambiar_calidad(calidad)

    def _alternar_solo_audio(self):
        destino = "audio" if self.sw_audio.get() else "video"
        if destino == "video" and self._item and not ytdlp.tiene_video(self._item):
            self.sw_audio.select()                    # SoundCloud y similares: no hay video
            return
        if self.descargando:
            self._pintar_switch()
            return
        self._cambiar_modo(destino)
        self._sincronizar_item()

    def _pintar_switch(self):
        if self.modo == "audio":
            self.sw_audio.select()
        else:
            self.sw_audio.deselect()
        sin_video = self.modo == "audio" and self._item is not None and not ytdlp.tiene_video(self._item)
        self.sw_audio.configure(state="disabled" if sin_video else "normal",
                                text="Solo audio" + ("  (no tiene video)" if sin_video else ""),
                                text_color_disabled=MUTED)

    def _mostrar_calidad_audio(self):
        """En audio la calidad no se muestra: se vuelve al video con el switch «Solo audio»."""
        if self.modo != "audio":
            return
        self._ubicar_opciones(ytdlp.SOLO_AUDIO)
        self._pintar_switch()

    def _calidades_del_video(self, calidades):
        valores = calidades or [c for c in ytdlp.CALIDADES_BASE if c != ytdlp.SOLO_AUDIO]
        pref = self._pref_calidad
        elegida = pref if pref in valores and pref != ytdlp.SOLO_AUDIO else valores[0]   # la más alta
        if self.modo == "audio":                  # se aplica al volver a la pestaña Video
            self._calidad_pendiente = (valores, elegida)
            return
        self.m_calidad.configure(values=valores)
        self.m_calidad.set(elegida)
        self._cambiar_calidad(elegida)

    # ── Formato (con la calidad real del audio) ───────────────────────────

    def _opciones_formato(self, calidad):
        """Video: MP4/MKV/WEBM. Audio: cada opción con la calidad real que va a tener el archivo."""
        audio = ytdlp.opciones_audio(self._audios_pista)
        for o in audio:
            o["audio"] = True
        if self.modo == "audio":
            return audio
        return [{"label": f.upper(), "ext": f, "audio": False} for f in ytdlp.FORMATOS_VIDEO]

    def _set_formatos(self, calidad, preferido=None):
        """Recarga las opciones de formato; conserva el elegido (por extensión) si sigue estando."""
        actual = preferido or self._formato()
        self._ops_formato = self._opciones_formato(calidad)
        self.m_formato.configure(values=[o["label"] for o in self._ops_formato])
        # Se elige entre los del tipo del editor visible (audio o video)
        propios = [o for o in self._ops_formato if o.get("audio") == (self.modo == "audio")] or self._ops_formato
        elegida = next((o for o in propios if o["ext"] == actual), propios[0])
        self.m_formato.set(elegida["label"])

    def _opcion(self):
        etiqueta = self.m_formato.get()
        return next((o for o in self._ops_formato if o["label"] == etiqueta), self._ops_formato[0])

    def _formato(self):
        """Extensión del formato elegido (mp4, mp3, opus…)."""
        return self._opcion()["ext"] if getattr(self, "_ops_formato", None) else None

    def _ubicar_opciones(self, calidad=None):
        """Con «Solo audio» el formato ocupa todo el ancho (las opciones dicen la calidad);
        en la pestaña Audio la calidad no se muestra porque siempre es «Solo audio»."""
        solo_audio = (calidad or self.m_calidad.get()) == ytdlp.SOLO_AUDIO
        sin_calidad = self.modo == "audio"
        if sin_calidad:
            self.l_calidad_lbl.grid_remove()
            self.m_calidad.marco.grid_remove()
        else:
            self.l_calidad_lbl.grid()
            self.m_calidad.marco.grid(row=1, column=0, sticky="ew")
        if solo_audio:
            fila = 0 if sin_calidad else 2
            self.l_formato_lbl.grid(row=fila, column=0, columnspan=2, sticky="w", padx=0,
                                    pady=(0 if fila == 0 else 10, 4))
            self.m_formato.marco.grid(row=fila + 1, column=0, columnspan=2, sticky="ew", padx=0)
        else:
            self.l_formato_lbl.grid(row=0, column=1, columnspan=1, sticky="w", padx=(10, 0), pady=(0, 4))
            self.m_formato.marco.grid(row=1, column=1, columnspan=1, sticky="ew", padx=(10, 0))

    def _cambiar_calidad(self, calidad):
        self._set_formatos(calidad)
        self._ubicar_opciones(calidad)
        # El encuadre no aplica a «Solo audio»
        self.m_encuadre.configure(state="disabled" if calidad == ytdlp.SOLO_AUDIO else "normal")
        self._cambiar_encuadre()

    def _pegar(self):
        try:
            texto = self.clipboard_get().strip()
        except tk.TclError:
            return
        if not texto:
            return
        self.e_buscar.delete(0, "end")
        self.e_buscar.insert(0, texto)
        self._ultima_consulta = ""                 # pegar siempre busca, aunque sea lo mismo
        self._buscar_audio()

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

    def _vista_principal(self):
        if self.modo == "audio":
            return self.zona_audio, dict(row=0, column=0, sticky="nsew")
        return self.zona_video, dict(row=0, column=0, sticky="nsew")

    def _toggle_log(self):
        vista, opciones = self._vista_principal()
        if self.log.winfo_ismapped():
            self.log.grid_forget()
            vista.grid(**opciones)
            self.b_detalles.configure(text="Detalles")
        else:
            self._volcar_log()
            vista.grid_forget()
            self.log.grid(row=0, column=0, sticky="nsew")
            self.b_detalles.configure(text="Ver tema" if self.modo == "audio" else "Ver video")

    def _estado(self, texto, color=MUTED):
        if len(texto) > 40:                       # una sola línea: no empuja el botón
            texto = texto[:39] + "…"
        self.l_estado.configure(text=texto, text_color=color)

    def _log(self, linea):
        """Encola la línea; se escribe en bloque una vez por ciclo (mucho más rápido)."""
        self._log_pendiente.append(linea.rstrip("\n"))

    def _volcar_log(self):
        if not self._log_pendiente:
            return
        texto = "\n".join(self._log_pendiente) + "\n"
        self._log_pendiente.clear()
        self.log.configure(state="normal")
        self.log.insert("end", texto)
        lineas = int(self.log.index("end-1c").split(".")[0])
        if lineas > MAX_LOG:
            self.log.delete("1.0", f"{lineas - MAX_LOG}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _limpiar_log(self):
        self._log_pendiente.clear()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    # ── Actualización de la app ───────────────────────────────────────────

    def _hilo_buscar_update(self):
        try:
            tag = actualizar.ultima_version()
        except Exception:                               # noqa: BLE001 — sin internet: ya habrá otra vez
            return
        if tag and actualizar.es_mas_nueva(tag):
            self.cola.put(("llamar", self._hay_update, (tag, actualizar.notas(tag))))

    def _hay_update(self, tag, notas):
        self._update = (tag, notas)
        self._pintar_nueva()
        self.b_nueva.grid(row=0, column=6, sticky="e", padx=(8, 0))

    def _pintar_nueva(self, texto=None):
        txt = tema.TEXTO_SOBRE_ACENTO
        ico = icono("descargar", 36, txt)
        self._ico_nueva = ctk.CTkImage(ico, ico, size=(15, 15))
        version = self._update[0].lstrip("vV") if self._update else ""
        self.b_nueva.configure(text=texto or f"Actualizar a {version}", image=self._ico_nueva,
                               fg_color=tema.SEL, hover_color=tema.SEL_HOVER, text_color=txt)

    def _alternar_panel_update(self):
        if self._panel_up is not None:
            if not self._bajando_update:
                self._cerrar_panel_update()
            return
        if not self._update:
            return
        tag, notas = self._update
        s = _escala_ui(self)
        v = tk.Toplevel(self)
        v.withdraw()
        v.overrideredirect(True)
        v.attributes("-topmost", True)
        v.configure(bg=BORDER)
        self._panel_up = v
        self._bajando_update = False
        c = ctk.CTkFrame(v, fg_color=SURFACE, corner_radius=0)
        c.pack(padx=1, pady=1, fill="both", expand=True)
        c.grid_columnconfigure(0, weight=1, minsize=round(380 * s))
        version = tag.lstrip("vV")
        ctk.CTkLabel(c, text=f"VideraCatch {version} disponible", font=self.f_btn_tab, text_color=TEXT,
                     anchor="w").grid(row=0, column=0, sticky="w", padx=16, pady=(14, 0))
        ctk.CTkLabel(c, text=f"Tenés la {__version__}. Se actualiza sola: no hace falta bajar nada a mano.",
                     font=self.f_small, text_color=MUTED, anchor="w", justify="left", wraplength=360).grid(
            row=1, column=0, sticky="w", padx=16, pady=(2, 10))
        if notas:
            caja = ctk.CTkTextbox(c, height=min(240, 40 + 18 * notas.count("\n")), width=380,
                                  fg_color=SURFACE_2, border_width=0, corner_radius=8, text_color=TEXT,
                                  font=self.f_label, wrap="word")
            caja.insert("1.0", notas)
            caja.configure(state="disabled")
            caja.grid(row=2, column=0, sticky="ew", padx=16)
        else:
            self._link(c, "Ver las novedades en GitHub", lambda: webbrowser.open(actualizar.PAGINA),
                       tema.SEL).grid(row=2, column=0, sticky="w", padx=10)
        self.up_prog = ctk.CTkProgressBar(c, height=4, corner_radius=2, fg_color=BORDER, progress_color=tema.SEL)
        self.up_prog.set(0)
        self.up_estado = ctk.CTkLabel(c, text="", font=self.f_small, text_color=MUTED, anchor="w",
                                      justify="left", wraplength=360)
        self.up_estado.grid(row=4, column=0, sticky="w", padx=16)
        botones = ctk.CTkFrame(c, fg_color="transparent")
        botones.grid(row=5, column=0, sticky="ew", padx=16, pady=(6, 14))
        botones.grid_columnconfigure((0, 1), weight=1, uniform="up")
        texto = "Actualizar ahora" if actualizar.puede_instalar() else "Abrir en GitHub"
        self.up_si = ctk.CTkButton(botones, text=texto, command=self._actualizar_app, height=36, corner_radius=9,
                                   font=self.f_btn_tab, fg_color=tema.SEL, hover_color=tema.SEL_HOVER,
                                   text_color=tema.TEXTO_SOBRE_ACENTO)
        self.up_si.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.up_no = self._ghost(botones, "Más tarde", self._cerrar_panel_update, height=36, corner_radius=9,
                                 font=self.f_btn_tab)
        self.up_no.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        v.update_idletasks()
        b = self.b_nueva
        x = max(self.winfo_rootx() + 8, b.winfo_rootx() + b.winfo_width() - v.winfo_reqwidth())
        v.geometry(f"+{x}+{b.winfo_rooty() + b.winfo_height() + round(6 * s)}")
        v.deiconify()
        v.bind("<Escape>", lambda _e: self._cerrar_panel_update())
        self._up_mover = self.bind("<Configure>", lambda e: self._reubicar_panel_update()
                                   if e.widget is self else None, add="+")
        v.focus_force()

    def _reubicar_panel_update(self):
        v = self._panel_up
        if v is None:
            return
        if self._bajando_update:                        # mientras baja, el panel sigue al botón
            b = self.b_nueva
            s = _escala_ui(self)
            x = max(self.winfo_rootx() + 8, b.winfo_rootx() + b.winfo_width() - v.winfo_width())
            v.geometry(f"+{x}+{b.winfo_rooty() + b.winfo_height() + round(6 * s)}")
        else:
            self._cerrar_panel_update()

    def _cerrar_panel_update(self):
        v, self._panel_up = self._panel_up, None
        if v is not None:
            try:
                self.unbind("<Configure>", self._up_mover)
            except tk.TclError:
                pass
            v.destroy()

    def _actualizar_app(self):
        if not actualizar.puede_instalar():
            webbrowser.open(actualizar.PAGINA)
            self._cerrar_panel_update()
            return
        if self.descargando:
            self.up_estado.configure(text="Esperá a que termine la descarga que está en curso.", text_color=ERR)
            return
        self._bajando_update = True
        self.up_si.configure(state="disabled", text="Descargando…")
        self.up_no.configure(state="disabled")
        self.up_prog.grid(row=3, column=0, sticky="ew", padx=16, pady=(12, 4))
        self.up_estado.configure(text="Bajando la versión nueva…", text_color=MUTED)
        self._pintar_nueva("Descargando…")
        _hilo(self._hilo_bajar_update, self._update[0])

    def _hilo_bajar_update(self, tag):
        try:
            setup = actualizar.descargar(
                tag, progreso=lambda f: self.cola.put(("llamar", self._progreso_update, (f,))))
        except Exception as e:                          # noqa: BLE001
            self.cola.put(("llamar", self._fallo_update, (str(e),)))
            return
        self.cola.put(("llamar", self._instalar_update, (setup,)))

    def _progreso_update(self, f):
        if self._panel_up is not None:
            self.up_prog.set(f)
            self.up_estado.configure(text=f"Bajando la versión nueva…  {f * 100:.0f} %")
        self._pintar_nueva(f"Descargando {f * 100:.0f} %")

    def _fallo_update(self, error):
        self._bajando_update = False
        self._pintar_nueva()
        if self._panel_up is not None:
            self.up_prog.grid_remove()
            self.up_si.configure(state="normal", text="Reintentar")
            self.up_no.configure(state="normal")
            self.up_estado.configure(text="No se pudo bajar la actualización. Revisá la conexión y probá de nuevo.",
                                     text_color=ERR)

    def _instalar_update(self, setup):
        if self.descargando:                            # empezó una descarga mientras bajaba: se instala al cerrar
            self._setup_pendiente = setup
            self.up_estado.configure(text="Lista. Se instala cuando cierres VideraCatch.", text_color=OK)
            self._bajando_update = False
            self.up_no.configure(state="normal", text="Cerrar")
            return
        if self._panel_up is not None:
            self.up_prog.set(1)
            self.up_estado.configure(text="Instalando… VideraCatch se va a cerrar y volver a abrir solo.",
                                     text_color=OK)
            self.update()
        try:
            actualizar.instalar_y_reabrir(setup)
        except OSError as e:
            self._fallo_update(str(e))
            return
        self.after(600, self._cerrar)

    # ── Historial de descargas ────────────────────────────────────────────

    _HIST_MAX = 100
    _HIST_DIR = os.path.join(CONFIG_DIR, "historial")

    def _agregar_historial(self, ruta):
        meta = dict(self._desc_meta or {})
        if not ruta:
            return
        img = meta.pop("_img", None)
        entrada = {**meta, "archivo": os.path.normpath(ruta), "fecha": time.time(), "miniatura": None}
        if img is not None:
            try:
                os.makedirs(self._HIST_DIR, exist_ok=True)
                nombre = hashlib.sha1(entrada["archivo"].encode("utf-8")).hexdigest()[:16] + ".jpg"
                mini = img.convert("RGB")
                mini.thumbnail((192, 192), Image.LANCZOS)
                mini.save(os.path.join(self._HIST_DIR, nombre), quality=85)
                entrada["miniatura"] = nombre
            except OSError:
                pass
        self._historial = [h for h in self._historial if h.get("archivo") != entrada["archivo"]]
        self._historial.insert(0, entrada)
        for viejo in self._historial[self._HIST_MAX:]:
            self._borrar_miniatura(viejo)
        del self._historial[self._HIST_MAX:]
        self._guardar()

    def _borrar_miniatura(self, h):
        if h.get("miniatura"):
            try:
                os.remove(os.path.join(self._HIST_DIR, h["miniatura"]))
            except OSError:
                pass

    def _borrar_historial(self):
        for h in self._historial:
            self._borrar_miniatura(h)
        self._historial = []
        self._guardar()
        self._cerrar_historial()
        self._alternar_historial()

    @staticmethod
    def _cuando(t):
        ahora = time.time()
        d = ahora - t
        if d < 60:
            return "Recién"
        if d < 3600:
            return f"Hace {int(d // 60)} min"
        hoy = time.localtime(ahora)
        lt = time.localtime(t)
        hora = time.strftime("%H:%M", lt)
        if lt.tm_yday == hoy.tm_yday and lt.tm_year == hoy.tm_year:
            return f"Hoy {hora}"
        ayer = time.localtime(ahora - 86400)
        if lt.tm_yday == ayer.tm_yday and lt.tm_year == ayer.tm_year:
            return f"Ayer {hora}"
        return time.strftime("%d/%m/%Y", lt)

    def _mini_historial(self, h):
        """Miniatura de la fila: la guardada, o el ícono del tipo sobre un cuadrito."""
        s = 2
        video = h.get("tipo") == "video"
        ancho, alto = (64, 36) if video else (40, 40)
        img = None
        if h.get("miniatura"):
            try:
                img = Image.open(os.path.join(self._HIST_DIR, h["miniatura"])).convert("RGB")
            except OSError:
                img = None
        if img is not None:
            img = ImageOps.fit(img, (ancho * s, alto * s), Image.LANCZOS)
        else:
            img = Image.new("RGB", (ancho * s, alto * s), CONTROL)
            ico = icono("play" if video else "nota", 18 * s, FAINT)
            img.paste(ico, ((ancho * s - ico.width) // 2, (alto * s - ico.height) // 2), ico)
        mascara = Image.new("L", img.size, 0)
        ImageDraw.Draw(mascara).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=6 * s, fill=255)
        img = img.convert("RGBA")
        img.putalpha(mascara)
        return ctk.CTkImage(img, img, size=(ancho, alto))

    def _alternar_historial(self):
        if self._panel_hist is not None:
            self._cerrar_historial()
            return
        s = _escala_ui(self)
        v = tk.Toplevel(self)
        v.withdraw()
        v.overrideredirect(True)
        v.attributes("-topmost", True)
        v.configure(bg=BORDER)
        self._panel_hist = v
        self._imgs_hist = []
        cont = ctk.CTkFrame(v, fg_color=SURFACE, corner_radius=0)
        cont.pack(padx=1, pady=1, fill="both", expand=True)
        cont.grid_columnconfigure(0, weight=1)

        cab = ctk.CTkFrame(cont, fg_color="transparent")
        cab.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        cab.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(cab, text="Historial de descargas", font=self.f_btn_tab, text_color=TEXT,
                     anchor="w").grid(row=0, column=0, sticky="w")
        if self._historial:
            self._link(cab, "Borrar historial", self._borrar_historial).grid(row=0, column=1, sticky="e")

        ancho = 400
        if not self._historial:
            ctk.CTkLabel(cont, text="Todavía no descargaste nada.\nLo que bajes va a aparecer acá.",
                         font=self.f_label, text_color=MUTED, width=ancho, justify="center").grid(
                row=1, column=0, pady=(14, 26))
        else:
            if len(self._historial) > 6:               # con muchas, scroll; con pocas, a la medida
                lista = ctk.CTkScrollableFrame(cont, fg_color="transparent", width=ancho, height=400,
                                               corner_radius=0, scrollbar_button_color=BORDER,
                                               scrollbar_button_hover_color=FAINT)
            else:
                lista = ctk.CTkFrame(cont, fg_color="transparent", width=ancho + 16, corner_radius=0)
            lista.grid(row=1, column=0, sticky="nsew", padx=(6, 2), pady=(0, 8))
            lista.grid_columnconfigure(0, weight=1, minsize=round(ancho * _escala_ui(self)))
            for i, h in enumerate(self._historial):
                self._fila_historial(lista, h).grid(row=i, column=0, sticky="ew", pady=1)

        v.update_idletasks()
        b = self.b_hist
        x = b.winfo_rootx() + b.winfo_width() - v.winfo_reqwidth()
        x = max(self.winfo_rootx() + 8, x)
        y = b.winfo_rooty() + b.winfo_height() + round(6 * s)
        v.geometry(f"+{x}+{y}")
        v.deiconify()
        v.bind("<Escape>", lambda _e: self._cerrar_historial())
        v.bind("<FocusOut>", lambda _e: self.after(80, self._quizas_cerrar_historial))
        self._hist_mover = self.bind("<Configure>", lambda e: self._cerrar_historial()
                                     if e.widget is self else None, add="+")
        # Un clic en cualquier lugar de la ventana principal lo cierra
        # (después del clic que lo abrió, para que ese mismo clic no lo cierre)
        self._hist_clic = None
        self.after(150, self._vigilar_clics_historial)
        v.focus_force()

    def _vigilar_clics_historial(self):
        if self._panel_hist is not None and self._hist_clic is None:
            self._hist_clic = self.bind("<Button-1>", lambda _e: self._cerrar_historial(), add="+")

    def _quizas_cerrar_historial(self):
        v = self._panel_hist
        if v is None:
            return
        foco = self.focus_get()
        if foco is None or str(foco).startswith(str(v)):
            if foco is None:
                self._cerrar_historial()
            return
        self._cerrar_historial()

    def _cerrar_historial(self):
        v, self._panel_hist = self._panel_hist, None
        if v is not None:
            for sec, fid in (("<Configure>", self._hist_mover), ("<Button-1>", self._hist_clic)):
                if not fid:
                    continue
                try:
                    self.unbind(sec, fid)
                except tk.TclError:
                    pass
            v.destroy()

    def _fila_historial(self, padre, h):
        existe = os.path.isfile(h["archivo"])
        fila = ctk.CTkFrame(padre, fg_color="transparent", corner_radius=8, height=56)
        fila.grid_columnconfigure(1, weight=1)
        img = self._mini_historial(h)
        self._imgs_hist.append(img)
        ctk.CTkLabel(fila, text="", image=img, width=64).grid(row=0, column=0, rowspan=2, padx=(8, 10), pady=8)
        titulo = h.get("titulo") or os.path.basename(h["archivo"])
        titulo = titulo if len(titulo) <= 46 else titulo[:45] + "…"
        ctk.CTkLabel(fila, text=titulo, font=self.f_label, text_color=TEXT if existe else MUTED, anchor="w",
                     height=18).grid(row=0, column=1, sticky="sw", pady=(8, 0))
        if existe:
            partes = [self._cuando(h.get("fecha", 0)), self._tamaño(h["archivo"]), h.get("formato", "")]
            if h.get("recorte"):
                partes.append(f"recorte {fmt_tiempo(h['recorte'])}")
            if h.get("fuente"):
                partes.append(h["fuente"])
            meta, color = "  ·  ".join(x for x in partes if x), MUTED
        else:
            meta, color = "Archivo movido o borrado", FAINT
        ctk.CTkLabel(fila, text=meta, font=self.f_small, text_color=color, anchor="w", height=16).grid(
            row=1, column=1, sticky="nw", pady=(0, 8))
        if existe:
            ico = icono("carpeta", 32, MUTED)
            img_c = ctk.CTkImage(ico, ico, size=(15, 15))
            self._imgs_hist.append(img_c)
            b = ctk.CTkButton(fila, text="", image=img_c, width=30, height=30, corner_radius=7,
                              fg_color="transparent", hover_color=CONTROL_HOVER,
                              command=lambda r=h["archivo"]: self._abrir_historial(r, carpeta=True))
            b.grid(row=0, column=2, rowspan=2, padx=(4, 8))
            Tooltip(b, "Ver en carpeta")

            def entrar(_e, f=fila):
                f.configure(fg_color=CONTROL)

            def salir(e, f=fila):
                x, y = f.winfo_pointerxy()
                if not (f.winfo_rootx() <= x < f.winfo_rootx() + f.winfo_width()
                        and f.winfo_rooty() <= y < f.winfo_rooty() + f.winfo_height()):
                    f.configure(fg_color="transparent")
            for w in [fila] + [c for c in fila.winfo_children() if c is not b]:
                w.bind("<Enter>", entrar, add="+")
                w.bind("<Leave>", salir, add="+")
                w.bind("<Button-1>", lambda _e, r=h["archivo"]: self._abrir_historial(r), add="+")
                try:
                    w.configure(cursor="hand2")
                except (ValueError, tk.TclError):
                    pass
        return fila

    def _abrir_historial(self, ruta, carpeta=False):
        self._cerrar_historial()
        if not os.path.isfile(ruta):
            return
        try:
            if carpeta:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(ruta)])
            else:
                os.startfile(ruta)
        except OSError:
            pass

    def _guardar(self):
        self._carpetas[self.modo] = self.carpeta
        self._formatos[self.modo] = self._formato()
        guardar_config({
            "carpeta": self._carpetas["video"],
            "carpeta_audio": self._carpetas["audio"],
            "formato_audio": self._formatos["audio"],
            # La preferencia, no lo elegido por falta: un video de 720p no baja la próxima calidad
            "calidad": self._pref_calidad,          # None = la más alta de cada video
            "formato": self._formatos["video"],
            "acento": tema.ACENTO,
            "cuenta": self._cuenta,
            "navegador_login": self.cfg.get("navegador_login"),
            "historial": self._historial,
        })

    def _tecla(self, e, accion):
        if self.vista != "descarga" or self.modo != "video" or isinstance(e.widget, (tk.Entry, tk.Text)):
            return
        accion()

    def _tecla_play(self, e):
        if self.vista != "descarga" or isinstance(e.widget, (tk.Entry, tk.Text)):
            return
        self._play_pausa()
        return "break"

    # ── Vistas: búsqueda / descarga ───────────────────────────────────────

    def _mostrar_vista(self, vista):
        if vista == self.vista:
            return
        self.vista = vista
        if vista == "buscar":
            self._parar()
            if self.log.winfo_ismapped():
                self._toggle_log()
            self.cuerpo.grid_remove()
            self.fila_volver.grid_remove()
            self.lista_audio.grid()
        else:
            self._parar_escucha()
            self.lista_audio.grid_remove()
            self.fila_volver.grid()
            self.cuerpo.grid()

    def _bloquear_busqueda(self, bloquear):
        """Mientras descarga no se vuelve a los resultados ni se busca otra cosa."""
        estado = "disabled" if bloquear else "normal"
        for w in (self.b_volver, self.b_buscar, self.b_pegar, self.e_buscar):
            w.configure(state=estado)
        # Bloqueados se ven apagados (gris parejo), no el acento con el texto gris encima
        if bloquear:
            ico = icono("buscar", 40, FAINT)
            self._ico_buscar = ctk.CTkImage(ico, ico, size=(17, 17))
            self.b_buscar.configure(image=self._ico_buscar, fg_color=CONTROL, text_color_disabled=FAINT)
            ico = icono("pegar", 44, FAINT)
            self._ico_pegar_off = ctk.CTkImage(ico, ico, size=(19, 19))
            self.b_pegar.configure(image=self._ico_pegar_off)
            self.e_buscar.configure(text_color=FAINT)
        else:
            self._pintar_buscar()
            self.b_pegar.configure(image=self._ico_pegar)
            self.e_buscar.configure(text_color=TEXT)
        if bloquear and self._busqueda_job:
            self.after_cancel(self._busqueda_job)
            self._busqueda_job = None

    def _ir_a_pestaña(self, pestaña):
        if pestaña == "buscar" and self.descargando:
            self._estado("Esperá a que termine la descarga para volver.")
            return
        if pestaña == "buscar":
            self._mostrar_vista("buscar")
            self.e_buscar.focus_set()
            return
        if self.descargando and pestaña != self.modo:
            self._mostrar_vista("descarga")
            self._estado("Esperá a que termine la descarga.")
            return
        if pestaña == "video" and self._item and not ytdlp.tiene_video(self._item):
            pestaña = "audio"                         # SoundCloud y similares: solo audio
        self._mostrar_vista("descarga")
        if pestaña == self.modo:
            self._mostrar_calidad_audio()             # el tema nuevo puede tener video o no
        self._cambiar_modo(pestaña)
        self._sincronizar_item()

    def _abrir_item(self, fila):
        """Botón «Descargar» de un resultado: lo abre en Video o en Audio según lo que sea."""
        for f in self.lista_audio.filas:
            f.set_elegida(f is fila)
        if not self.descargando:
            self._ocultar_fin()
        self._item = fila.pista
        self._ir_a_pestaña("video" if ytdlp.es_video(self._item) else "audio")

    def _sincronizar_item(self):
        """Carga el resultado elegido en la pestaña visible (si no estaba ya)."""
        p = self._item
        if not p or self.vista != "descarga" or self.descargando:
            return
        if self.modo == "audio":
            if not self.pista or self.pista["url"] != p["url"]:
                self._cargar_pista(p)
        elif ytdlp.tiene_video(p) and self._info_url != p["url"]:
            self.e_url.delete(0, "end")
            self.e_url.insert(0, p["url"])
            self._buscar_info()

    def _pintar_portada(self, img=None):
        p = self.pista
        if not p:
            return
        if img is not None:
            self._portada_img = (p["url"], img)
        elif not (self._portada_img and self._portada_img[0] == p["url"]):
            self._portada_img = (p["url"], p["_img"]) if p.get("_img") is not None else None
        self._programar_escena()

    def _programar_escena(self):
        if self._job_escena:
            self.after_cancel(self._job_escena)
        self._job_escena = self.after(40, self._dibujar_escena)

    def _dibujar_escena(self):
        """Fondo con la portada desenfocada, portada grande con sombra, título, artista y el play."""
        self._job_escena = None
        c = self.escena
        W, H = c.winfo_width(), c.winfo_height()
        if W < 60 or H < 60:
            return
        s = _escala_ui(self)
        p = self.pista
        img = self._portada_img[1].convert("RGB") if (p and self._portada_img
                                                      and self._portada_img[0] == p["url"]) else None
        if img is not None:
            fondo = ImageOps.fit(img, (max(1, W // 10), max(1, H // 10)), Image.BILINEAR)
            fondo = fondo.filter(ImageFilter.GaussianBlur(2.5)).resize((W, H), Image.BICUBIC)
            fondo = Image.blend(fondo, Image.new("RGB", (W, H), BG), 0.6)
        else:
            fondo = Image.new("RGB", (W, H), SURFACE)
        r = round(14 * s)
        mascara = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mascara).rounded_rectangle((0, 0, W - 1, H - 1), radius=r, fill=255)
        base = Image.new("RGB", (W, H), BG)
        base.paste(fondo, (0, 0), mascara)
        ImageDraw.Draw(base).rounded_rectangle((0, 0, W - 1, H - 1), radius=r, outline=BORDER, width=1)

        # Portada: lo más grande que entre dejando lugar al texto
        alto_txt = round(92 * s)
        lado = int(max(90 * s, min(H - alto_txt - 44 * s, W * 0.55, 440 * s)))
        x0 = (W - lado) // 2
        y0 = int(max(18 * s, (H - lado - alto_txt) / 2))
        rp = round(14 * s)
        sombra = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sombra).rounded_rectangle((x0, y0 + 12 * s, x0 + lado, y0 + lado + 12 * s),
                                                 radius=rp, fill=170)
        sombra = sombra.filter(ImageFilter.GaussianBlur(18 * s))
        base = Image.composite(Image.new("RGB", (W, H), "#000000"), base, sombra)
        if img is not None:
            foto = ImageOps.fit(img, (lado, lado), Image.LANCZOS)
        else:
            foto = Image.new("RGB", (lado, lado), SURFACE_2)
            d = ImageDraw.Draw(foto)
            t, cx, cy = lado * 0.3, lado * 0.48, lado * 0.6
            col = FAINT
            d.ellipse((cx - t * 0.32, cy - t * 0.22, cx + t * 0.18, cy + t * 0.2), fill=col)
            d.line((cx + t * 0.14, cy, cx + t * 0.14, cy - t * 0.9), fill=col, width=max(2, round(t * 0.1)))
            d.polygon([(cx + t * 0.1, cy - t * 0.92), (cx + t * 0.52, cy - t * 0.7), (cx + t * 0.52, cy - t * 0.52),
                       (cx + t * 0.1, cy - t * 0.72)], fill=col)
        m = Image.new("L", (lado * 2, lado * 2), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, lado * 2 - 1, lado * 2 - 1), radius=rp * 2, fill=255)
        base.paste(foto, (x0, y0), m.resize((lado, lado), Image.LANCZOS))

        self._ph_escena = ImageTk.PhotoImage(base)
        c.delete("all")
        c.create_image(0, 0, image=self._ph_escena, anchor="nw")
        if p:
            titulo = p["titulo"] if len(p["titulo"]) <= 110 else p["titulo"][:109] + "…"
            meta = "  ·  ".join(x for x in (p["artista"], fmt_tiempo(p["duracion"]) if p["duracion"] else "",
                                            p["fuente"]) if x)
        else:
            titulo, meta = "Ningún tema todavía", "Buscá un tema y tocá «Descargar»"
        ancho_txt = min(W - 48 * s, 680 * s)
        t = c.create_text(W / 2, y0 + lado + 18 * s, text=titulo, fill=TEXT, anchor="n", justify="center",
                          width=ancho_txt, font=("Segoe UI", -round(22 * s), "bold"))
        c.create_text(W / 2, c.bbox(t)[3] + 5 * s, text=meta, fill="#b9b9c2", anchor="n", justify="center",
                      width=ancho_txt, font=("Segoe UI", -round(14 * s)))
        # Play grande, montado sobre la esquina de la portada
        if p:
            tam = int(max(46 * s, min(76 * s, lado * 0.2)))
            margen = round(12 * s)
            self._escena_play = (x0 + lado - margen - tam // 2, y0 + lado - margen - tam // 2, tam)
        else:
            self._escena_play = None
        self._pintar_play_grande()

    def _pintar_play_grande(self):
        c = self.escena
        c.delete("play")
        if not self._escena_play or not self.pista or self.modo != "audio":
            return
        x, y, tam = self._escena_play
        r = self.repro if isinstance(self.repro, ReproduccionAudio) else None
        L = self.linea
        if r and r.inicio is not None:
            estado, prog = "sonando", (r.posicion() - L.ini) / max(0.1, L.fin - L.ini)
        else:
            estado, prog = ("cargando" if r else "play"), 0.0
        self._ph_play_grande = ImageTk.PhotoImage(
            boton_play_grande(tam, estado, prog, getattr(self, "_giro_play", 0), tema.SEL))
        c.create_image(x, y, image=self._ph_play_grande, tags="play")

    def _portada_hd(self, url, pista):
        """Prueba las portadas grandes del servicio; la primera que llegue (y sea grande) se usa."""
        for u in ytdlp.portadas_hd(pista):
            try:
                img = bajar_imagen(u)
            except Exception:                           # noqa: BLE001 — se prueba la siguiente
                continue
            if img.width >= 300 or u == pista.get("thumb"):
                self.cola.put(("llamar", self._portada_lista, (url, img)))
                return

    def _portada_lista(self, url, img):
        if self.pista and self.pista["url"] == url:
            self.pista["_img"] = img
            self.pista["_hd"] = True
            self._pintar_portada(img)

    # ── Búsqueda automática ──

    def _al_escribir(self, e):
        if e.keysym in ("Return", "KP_Enter", "Up", "Down", "Left", "Right", "Home", "End",
                        "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
            return
        texto = self.e_buscar.get().strip()
        self._programar_busqueda(250 if ytdlp.es_link(texto) else 800)

    def _programar_busqueda(self, espera):
        if self._busqueda_job:
            self.after_cancel(self._busqueda_job)
        self._busqueda_job = self.after(espera, self._busqueda_auto)

    def _busqueda_auto(self):
        self._busqueda_job = None
        texto = self.e_buscar.get().strip()
        if len(texto) >= 3 and texto != self._ultima_consulta:
            self._buscar_audio()

    def _poner_nombre(self, modo, nombre):
        """Nombre de archivo sugerido para una pestaña (si no es la visible, queda guardado)."""
        self._nombres[modo] = nombre
        if modo == self.modo:
            self.e_nombre.delete(0, "end")
            self.e_nombre.insert(0, nombre)

    def _cambiar_modo(self, modo):
        if modo == self.modo or self.descargando:
            return
        self._ocultar_fin()                       # la tarjeta era de la descarga del otro modo
        self._parar()
        self._parar_escucha()
        if self.log.winfo_ismapped():
            self._toggle_log()
        # Lo de la pestaña que se deja queda guardado
        self._carpetas[self.modo] = self.carpeta
        if bool(self._opcion().get("audio")) == (self.modo == "audio"):
            self._formatos[self.modo] = self._formato()
        self._nombres[self.modo] = self.e_nombre.get()
        self._editores[self.modo] = self._foto_editor()
        self.modo = modo
        self._pintar_switch()
        self._restaurar_editor(self._editores.get(modo))
        audio = modo == "audio"

        # Izquierda: video + editor o lista de resultados
        if audio:
            self.zona_video.grid_remove()
            self.zona_audio.grid(row=0, column=0, sticky="nsew")
            self._programar_escena()
            self.editor.grid(row=1, column=0, sticky="ew", pady=(14, 0))
            # Editor de audio: sin encuadre, con botón de escuchar
            self.m_encuadre.marco.grid_remove()
            self.l_tiempo.grid(row=0, column=1, sticky="w", padx=(8, 8))
            self.b_play_audio.grid(row=0, column=0)
            self._pintar_play_audio()
            self._mostrar_reintentar(bool(self.pista and self.linea.tira is None and not self._audio_proc
                                          and self._audio_url is None and self._leyendo_pista is None))
        else:
            self.zona_audio.grid_remove()
            self.zona_video.grid(row=0, column=0, sticky="nsew")
            self.editor.grid(row=1, column=0, sticky="ew", pady=(14, 0))
            self.b_play_audio.grid_remove()
            self._mostrar_reintentar(False)
            self.l_tiempo.grid(row=0, column=0, sticky="", padx=(2, 8))
            self.m_encuadre.marco.grid()

        # Panel: título, calidad (en Audio siempre «Solo audio») y formato
        if audio:
            self.cab_video.grid_remove()
            self.cab_audio.grid(row=0, column=0, rowspan=2, sticky="ew", padx=22)
            if self.m_calidad.get() != ytdlp.SOLO_AUDIO:
                self._calidad_video = self.m_calidad.get()
            self.m_calidad.set(ytdlp.SOLO_AUDIO)
            self._cambiar_calidad(ytdlp.SOLO_AUDIO)
            self._mostrar_calidad_audio()
        else:
            self.cab_audio.grid_remove()
            self.cab_video.grid()
            self.m_calidad.configure(state="normal")
            pedida = getattr(self, "_calidad_video", None)
            if self._calidad_pendiente:
                valores, elegida = self._calidad_pendiente
                self._calidad_pendiente = None
                self.m_calidad.configure(values=valores)
                if pedida in valores and pedida != ytdlp.SOLO_AUDIO:
                    elegida = pedida
            else:
                elegida = pedida or self.m_calidad.get()
                if elegida == ytdlp.SOLO_AUDIO:
                    elegida = next((v for v in self.m_calidad._valores if v != ytdlp.SOLO_AUDIO), elegida)
            self.m_calidad.set(elegida)
            self._cambiar_calidad(elegida)
        self._set_formatos(self.m_calidad.get(), self._formatos.get(modo))
        self.carpeta = self._carpetas[modo]
        self._mostrar_carpeta()
        self._poner_nombre(modo, self._nombres[modo])
        self._actualizar_seleccion()
        if not audio and self._diferidos:          # lo que llegó del video mientras tanto
            for msg in self._diferidos:
                self.cola.put(msg)
            self._diferidos = []

    # ── Editor compartido: cada pestaña guarda y recupera el suyo ─────────

    def _foto_editor(self):
        L = self.linea
        return {"duracion": self.duracion, "dur": L.dur, "ini": L.ini, "fin": L.fin, "cab": L.cabezal,
                "fija": L.fija, "tira": L.tira}

    def _restaurar_editor(self, e):
        L = self.linea
        e = e or {"duracion": None, "dur": None}
        self.duracion = e["duracion"]
        L.fija = e.get("fija")
        L.tira = e.get("tira")
        L._ancho_tira = None
        if e["dur"]:
            L.configurar(e["dur"], e["ini"], e["fin"])
            L.set_cabezal(e["cab"])
            self._linea_a_entradas()
            self.l_tiempo.configure(text=fmt_preciso(e["cab"]))
        else:
            L.limpiar()
            for w in (self.e_inicio, self.e_fin, self.e_dur):
                w.delete(0, "end")
            self.l_tiempo.configure(text="0:00.0")
        L.set_mensaje("Elegí un tema de la lista para ver su onda" if self.modo == "audio"
                      else "La línea de tiempo aparece cuando el editor está listo")
        self._pintar_fija()

    def _pintar_play_audio(self):
        r = self.repro if isinstance(self.repro, ReproduccionAudio) else None
        L = self.linea
        if r and r.inicio is not None:
            prog = (r.posicion() - L.ini) / max(0.1, L.fin - L.ini)
            estado = "sonando"
        else:
            prog, estado = 0.0, ("cargando" if r else "play")
        tam = int(self.b_play_audio.cget("width"))
        self._giro_play = (getattr(self, "_giro_play", 0) + 14) % 360
        self._ph_play_audio = ImageTk.PhotoImage(boton_escucha(tam, estado, prog, self._giro_play, tema.SEL))
        self.b_play_audio.delete("all")
        self.b_play_audio.create_image(0, 0, image=self._ph_play_audio, anchor="nw")
        self._pintar_play_grande()

    # ── Pestaña Audio: búsqueda, lista y pre-escucha ──────────────────────

    def _buscar_audio(self):
        consulta = self.e_buscar.get().strip()
        if not consulta or self.descargando:
            return
        if self._busqueda_job:
            self.after_cancel(self._busqueda_job)
            self._busqueda_job = None
        self._ultima_consulta = consulta
        self._mostrar_vista("buscar")
        self._parar_escucha()
        self._busqueda_n += 1
        if ytdlp.es_youtube(consulta) and not ytdlp.es_lista_youtube(consulta):
            texto = "Buscando el tema en YouTube Music y SoundCloud…"
        elif ytdlp.es_tema_soundcloud(consulta):
            texto = "Buscando el tema en YouTube y YouTube Music…"
        elif ytdlp.es_link(consulta):
            texto = "Leyendo el link…"
        else:
            texto = "Buscando en YouTube, YouTube Music y SoundCloud…"
        self.lista_audio.cargando(texto)
        _hilo(self._hilo_buscar, self._busqueda_n, consulta, self.forzar_ipv4)

    _AVISO_COOKIES = ("No se pudo usar tu sesión de YouTube. Volvé a iniciar sesión "
                      "(arriba a la derecha).")

    @staticmethod
    def _cookies_para(cmd, url="", fuente=""):
        """La sesión del navegador solo sirve para YouTube: en SoundCloud se saca (si el navegador
        elegido no está instalado haría fallar todo)."""
        return cmd if ytdlp.para_youtube(url, fuente) else ytdlp.sin_cookies(cmd)

    def _ejecutar(self, cmd, timeout=90):
        """Corre yt-dlp y devuelve (código, salida, error). Si fallan las cookies del navegador,
        reintenta una vez sin ellas."""
        proc = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            salida, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            matar_arbol(proc)
            raise
        if proc.returncode != 0 and ytdlp.es_error_cookies(err) and ytdlp.tiene_cookies(cmd):
            self._log("— No se pudo usar la sesión del navegador; sigo sin ella.")
            return self._ejecutar(ytdlp.sin_cookies(cmd), timeout)
        return proc.returncode, salida, err

    def _correr_busqueda(self, objetivo, fuente, ipv4):
        """Una búsqueda (o link) con yt-dlp -> (pistas, error)."""
        try:
            cmd = self._cookies_para(ytdlp.cmd_buscar(objetivo, fuente, ipv4), objetivo, fuente)
            codigo, salida, err = self._ejecutar(cmd)
            if codigo == 0:
                return ytdlp.leer_resultados(json.loads(salida), fuente), None
            ultima = [l for l in (err or "").splitlines() if l.strip()]
            if ytdlp.es_error_cookies(err):
                return [], self._AVISO_COOKIES
            return [], (ultima[-1] if ultima else "Error desconocido").replace("ERROR: ", "")
        except OSError:
            return [], "No se encontró yt-dlp.exe"
        except subprocess.TimeoutExpired:
            return [], "Tiempo de espera agotado"
        except ValueError:
            return [], "Respuesta inesperada de yt-dlp"

    @staticmethod
    def _video_youtube(url):
        """Título, canal y miniatura de un video de YouTube al instante (oEmbed), o None."""
        try:
            pedido = urllib.request.Request(
                "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(url, safe=""),
                headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(pedido, timeout=10) as r:
                d = json.loads(r.read().decode("utf-8"))
            return {"url": url, "titulo": d.get("title") or url, "artista": d.get("author_name") or "",
                    "duracion": None, "thumb": d.get("thumbnail_url"), "fuente": "YouTube"}
        except (OSError, ValueError):
            return None

    @staticmethod
    def _tema_soundcloud(url):
        """Título, artista y portada de un tema de SoundCloud al instante (oEmbed), o None."""
        try:
            pedido = urllib.request.Request(
                "https://soundcloud.com/oembed?format=json&url=" + urllib.parse.quote(url, safe=""),
                headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(pedido, timeout=10) as r:
                d = json.loads(r.read().decode("utf-8"))
        except (OSError, ValueError):
            return None
        artista = d.get("author_name") or ""
        titulo = d.get("title") or url
        if artista and titulo.endswith(f" by {artista}"):     # «Tema by Artista»
            titulo = titulo[: -len(f" by {artista}")]
        return {"url": url, "titulo": titulo, "artista": artista, "duracion": None,
                "thumb": d.get("thumbnail_url"), "fuente": "SoundCloud"}

    def _hilo_buscar(self, n, consulta, ipv4):
        error, cabecera = None, None
        if ytdlp.es_tema_soundcloud(consulta):
            # Link de un tema de SoundCloud: ese tema + su título en YouTube Music y en YouTube
            tema = self._tema_soundcloud(consulta)
            if tema is None:
                pistas, error = self._correr_busqueda(consulta, "SoundCloud", ipv4)
                tema = pistas[0] if pistas else None
            pistas = [tema] if tema else []
            if tema:
                buscado = ytdlp.limpiar_titulo(tema["titulo"])
                if tema["artista"] and tema["artista"].lower() not in buscado.lower():
                    buscado = f"{tema['artista']} - {buscado}"
                with ThreadPoolExecutor(max_workers=2) as ex:
                    f_ytm = ex.submit(self._correr_busqueda, buscado, "YouTube Music", ipv4)
                    f_yt = ex.submit(self._correr_busqueda, buscado, "YouTube", ipv4)
                    ytm, yt = f_ytm.result()[0][:5], f_yt.result()[0]
                pistas += ytm + yt
                cabecera = (f"El tema + {len(ytm)} en YouTube Music y {len(yt)} en YouTube"
                            if ytm or yt else "El tema (no se encontró en YouTube)")
            self.cola.put(("llamar", self._mostrar_resultados, (n, consulta, pistas, error, cabecera)))
            self._miniaturas(n, pistas)
            return
        if ytdlp.es_youtube(consulta) and not ytdlp.es_lista_youtube(consulta):
            # Link de un video: ese video + su versión oficial en YouTube Music (el audio
            # del disco, sin intros ni cortes del videoclip) + lo que haya en SoundCloud
            video = self._video_youtube(consulta)
            if video is None:
                pistas, error = self._correr_busqueda(consulta, "YouTube", ipv4)
                video = pistas[0] if pistas else None
            pistas = [video] if video else []
            if video:
                buscado = ytdlp.limpiar_titulo(video["titulo"])
                autor = video["artista"].removesuffix(" - Topic").removesuffix("VEVO")
                if autor and autor.lower() not in buscado.lower():
                    buscado = f"{autor} - {buscado}"
                with ThreadPoolExecutor(max_workers=2) as ex:
                    f_ytm = ex.submit(self._correr_busqueda, buscado, "YouTube Music", ipv4)
                    f_sc = ex.submit(self._correr_busqueda, buscado, "SoundCloud", ipv4)
                    ytm, en_sc = f_ytm.result()[0][:5], f_sc.result()[0]
                pistas += ytm + en_sc
                cabecera = (f"El video + {len(ytm)} en YouTube Music y {len(en_sc)} en SoundCloud"
                            if ytm or en_sc else "El video (no se encontró en YouTube Music ni SoundCloud)")
        elif ytdlp.es_link(consulta):
            pistas, error = self._correr_busqueda(consulta, "", ipv4)
        else:
            # Texto: SoundCloud, YouTube Music y YouTube a la vez, intercalados
            # (1.º de cada uno, 2.º de cada uno…)
            with ThreadPoolExecutor(max_workers=3) as ex:
                f_sc = ex.submit(self._correr_busqueda, consulta, "SoundCloud", ipv4)
                f_ytm = ex.submit(self._correr_busqueda, consulta, "YouTube Music", ipv4)
                f_yt = ex.submit(self._correr_busqueda, consulta, "YouTube", ipv4)
                (sc, err_sc), (ytm, _), (yt, err_yt) = f_sc.result(), f_ytm.result(), f_yt.result()
            ytm = ytm[:5]
            pistas = [p for grupo in itertools.zip_longest(sc, ytm, yt) for p in grupo if p]
            error = err_sc if not pistas and err_sc else (err_yt if not pistas else None)
            if pistas:
                cabecera = (f"{len(pistas)} resultados · {len(sc)} de SoundCloud, "
                            f"{len(ytm)} de YouTube Music, {len(yt)} de YouTube")
        if pistas:
            error = None
        self.cola.put(("llamar", self._mostrar_resultados, (n, consulta, pistas, error, cabecera)))
        self._miniaturas(n, pistas)

    def _miniaturas(self, n, pistas):
        with ThreadPoolExecutor(max_workers=6) as ex:
            for i, p in enumerate(pistas):
                if p["thumb"]:
                    ex.submit(self._bajar_mini, n, i, p["thumb"])

    def _bajar_mini(self, n, i, url):
        try:
            img = bajar_imagen(url)
        except Exception:
            return
        self.cola.put(("llamar", self._mini_pista, (n, i, img)))

    def _mostrar_resultados(self, n, consulta, pistas, error, cabecera=None):
        if n != self._busqueda_n:
            return                                # ya hay una búsqueda más nueva
        if error:
            if any(k in error for k in ytdlp.PISTAS_DESACTUALIZADO):
                error = "Actualizá yt-dlp (botón de arriba)."
            self.lista_audio.vacio(f"No se pudo buscar.\n{error[:140]}", ERR)
            return
        if not pistas:
            self.lista_audio.vacio(f"Sin resultados para «{consulta[:60]}».")
            return
        cabecera = cabecera or f"{len(pistas)} resultado{'s' if len(pistas) != 1 else ''}"
        filas = self.lista_audio.mostrar(pistas, cabecera, self._abrir_item, self._escuchar, self._abrir_item)
        url_elegida = self._item["url"] if self._item else None
        for f in filas:
            f.set_elegida(f.pista["url"] == url_elegida)

    def _mini_pista(self, n, i, img):
        if n == self._busqueda_n and i < len(self.lista_audio.filas):
            self.lista_audio.filas[i].set_miniatura(img)

    def _cargar_pista(self, p):
        if self.pista is not p:
            self.pista = p
            self._nuevo_editor_audio(p)
        self._pintar_portada()
        if p.get("thumb") and not p.get("_hd"):
            _hilo(self._portada_hd, p["url"], p)
        titulo = p["titulo"] if len(p["titulo"]) <= 90 else p["titulo"][:89] + "…"
        self.a_titulo.configure(text=titulo)
        meta = [x for x in (p["artista"], fmt_tiempo(p["duracion"]) if p["duracion"] else "", p["fuente"]) if x]
        self.a_meta.configure(text="  ·  ".join(meta), text_color=MUTED)
        self._poner_nombre("audio", nombre_seguro(p["titulo"]))
        self._estado("Listo para descargar" if self.audio_path and self._audio_url == p["url"]
                     else "Cargando la onda de sonido…")
        if not (self._info_pista and self._info_pista["url"] == p["url"]):
            self._audios_pista = []
            self._info_pista = None
            self._set_formatos(ytdlp.SOLO_AUDIO)
            self._leyendo_pista = p["url"]
            self._info_n += 1
            ruta = os.path.join(TEMP_DIR, f"info_{self._info_n}.json")
            _hilo(self._hilo_info_pista, p["url"], ruta, self.forzar_ipv4)
        self._actualizar_seleccion()

    def _hilo_info_pista(self, url, ruta_json, ipv4):
        """Lee las pistas reales del tema (codec y kbps) y guarda el JSON para la descarga."""
        audios, datos = [], None
        try:
            codigo, salida, _ = self._ejecutar(self._cookies_para(ytdlp.cmd_info(url, ipv4), url))
            if codigo == 0:
                datos = json.loads(salida)
                audios = ytdlp.audios_de(datos)
                with open(ruta_json, "w" if isinstance(salida, str) else "wb",
                          **({"encoding": "utf-8"} if isinstance(salida, str) else {})) as f:
                    f.write(salida)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            pass
        try:
            duracion = float((datos or {}).get("duration") or 0) or None
        except (TypeError, ValueError):
            duracion = None
        d = datos or {}
        artista = d.get("artist") or d.get("uploader") or d.get("channel") or ""
        artista = artista.removesuffix(" - Topic")           # canales automáticos de YouTube Music
        self.cola.put(("llamar", self._info_pista_lista,
                       (url, ruta_json if datos else None, audios, ipv4, duracion, artista)))

    def _info_pista_lista(self, url, ruta_json, audios, ipv4, duracion=None, artista=""):
        if self._leyendo_pista == url:
            self._leyendo_pista = None
        if not self.pista or self.pista["url"] != url:
            return                                # ya eligieron otro tema
        self._audios_pista = audios
        p = self.pista
        if (duracion and not p.get("duracion")) or (artista and not p.get("artista")):
            p["duracion"] = p.get("duracion") or duracion
            p["artista"] = p.get("artista") or artista
            meta = [x for x in (p["artista"], fmt_tiempo(p["duracion"]) if p["duracion"] else "", p["fuente"]) if x]
            self.a_meta.configure(text="  ·  ".join(meta))
            self._pintar_portada()
            for f in self.lista_audio.filas:          # la fila también muestra el artista
                if f.pista is p:
                    f.set_artista(p["artista"])
        if ruta_json:
            self._info_pista = {"url": url, "json": ruta_json, "ipv4": ipv4, "hora": time.time()}
        if self.modo == "audio":
            self._set_formatos(ytdlp.SOLO_AUDIO)
            if not self.duracion and p["duracion"]:       # la lista no traía la duración
                self.duracion = p["duracion"]
                self.linea.configurar(p["duracion"])
                self._linea_a_entradas()
        self._cargar_audio(url)
        self._actualizar_seleccion()

    # ── Editor de audio: onda de sonido y escucha del recorte ─────────────

    def _nuevo_editor_audio(self, p):
        """Tema nuevo: el editor arranca de cero con su duración (la onda llega después)."""
        self._parar()
        if self._audio_proc:
            _hilo(matar_arbol, self._audio_proc)
            self._audio_proc = None
        self.audio_path, self._audio_url = None, None
        L = self.linea
        L.fija, L.tira, L._ancho_tira = None, None, None
        self.duracion = p["duracion"]
        if self.duracion:
            L.configurar(self.duracion)
            self._linea_a_entradas()
        else:
            L.limpiar()
            for w in (self.e_inicio, self.e_fin, self.e_dur):
                w.delete(0, "end")
        L.set_mensaje("Cargando la onda de sonido…")
        self._mostrar_reintentar(False)
        self.l_tiempo.configure(text="0:00.0")
        self._pintar_fija()

    def _mostrar_reintentar(self, visible):
        if visible:
            self.b_onda.place(relx=0.5, y=round(39 * _escala_ui(self)), anchor="center")
            self.b_onda.lift()
        else:
            self.b_onda.place_forget()

    def _recargar_onda(self):
        """Vuelve a bajar el audio del tema y a dibujar su onda."""
        if self.modo != "audio" or not self.pista or self.descargando:
            return
        self._mostrar_reintentar(False)
        self._reintento_onda = self.pista["url"]       # este ya es el reintento: si falla, se avisa
        self._parar()
        if self._audio_proc:
            _hilo(matar_arbol, self._audio_proc)
            self._audio_proc = None
        self._audio_url, self.audio_path = None, None
        self.linea.set_tira(None)
        self._estado("Cargando la onda de sonido…")
        url = self.pista["url"]
        if self._info_pista and self._info_pista["url"] == url:
            self._cargar_audio(url)
        elif self._leyendo_pista != url:              # la lectura del tema había fallado: de nuevo
            self._leyendo_pista = url
            self._info_n += 1
            _hilo(self._hilo_info_pista, url, os.path.join(TEMP_DIR, f"info_{self._info_n}.json"),
                  self.forzar_ipv4)

    def _cargar_audio(self, url):
        if self._audio_url == url:
            return
        self._audio_url = url
        self._info_n += 1
        destino = os.path.join(TEMP_DIR, f"aud_{self._info_n}.%(ext)s")
        cmd = self._cookies_para(ytdlp.cmd_audio_editor(self._origen(url), destino, self.forzar_ipv4), url)
        _hilo(self._hilo_audio, url, cmd)

    def _hilo_audio(self, url, cmd):
        archivo, img, ultimo, error_cookies = None, None, -1, False
        try:
            proc = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1)
            self._audio_proc = proc
            for linea in proc.stdout:
                prog = ytdlp.leer_progreso(linea)
                if prog and int(prog[0]) != ultimo:
                    ultimo = int(prog[0])
                    self.cola.put(("llamar", self._audio_prog, (url, prog[0])))
                elif linea.startswith("FILE "):
                    archivo = linea[5:].strip()
                elif ytdlp.es_error_cookies(linea):
                    error_cookies = True
            proc.wait()
            if not archivo and error_cookies and ytdlp.tiene_cookies(cmd):
                return self._hilo_audio(url, ytdlp.sin_cookies(cmd))     # sin la sesión del navegador
            if archivo and os.path.isfile(archivo):
                img = onda(archivo)
            else:
                archivo = None
        except Exception:
            archivo = archivo if archivo and os.path.isfile(archivo) else None
        self.cola.put(("llamar", self._audio_listo, (url, archivo, img)))

    def _audio_prog(self, url, pct):
        if self.modo == "audio" and self.pista and self.pista["url"] == url and not self.descargando:
            self._estado(f"Cargando la onda de sonido · {pct:.0f}%")

    def _audio_listo(self, url, archivo, img):
        if not self.pista or self.pista["url"] != url:
            return                                    # ya eligieron otro tema
        self._audio_proc = None
        if not archivo:
            self._audio_url = None
            if not getattr(self, "_reintento_onda", None) == url:
                self._reintento_onda = url
                self._cargar_audio(url)
                return
            if self.modo == "audio" and not self.descargando:
                self._estado("No se pudo cargar la onda. Igual podés descargar.", ERR)
                self._mostrar_reintentar(True)
            return
        self.audio_path = archivo
        if self.modo == "audio":
            if img is not None and self.duracion:
                self.linea.set_tira(img)
            if not self.descargando:
                self._estado("Listo para descargar")
        elif self._editores.get("audio") is not None:
            self._editores["audio"]["tira"] = img

    def _escuchar(self, fila):
        """Botón de la fila: escucha 30 s del tema (o lo corta si ya suena)."""
        actual = self._fila_escucha
        self._parar_escucha()
        self._parar()
        if actual is fila:
            return
        dur = fila.pista["duracion"] or 0
        desde = 0.0 if dur < 60 else min(30.0, dur * 0.25)   # salta la intro
        fila.giro = 0.0
        fila.set_estado("cargando")

        def sono():
            self.cola.put(("llamar", self._escucha_sono, (escucha,)))

        def fallo():
            self.cola.put(("llamar", self._escucha_error, (escucha,)))

        cmd = self._cookies_para(ytdlp.cmd_escucha(fila.pista["url"], self.forzar_ipv4), fila.pista["url"])
        escucha = PreEscucha(cmd, desde, sono, fallo)
        self._escucha, self._fila_escucha = escucha, fila
        self._animar_escucha()

    def _escucha_sono(self, escucha):
        if escucha is self._escucha and self._fila_escucha:
            self._fila_escucha.set_estado("sonando", 0.0)

    def _escucha_error(self, escucha):
        if escucha is self._escucha:
            self._parar_escucha()
            self._estado("No se pudo pre-escuchar este tema.", ERR)

    def _animar_escucha(self):
        self._escucha_job = None
        e, fila = self._escucha, self._fila_escucha
        if not e or not fila or not fila.winfo_exists():
            return
        if fila.estado == "cargando":
            fila.giro = (fila.giro + 14) % 360
            fila.pintar_boton()
        elif fila.estado == "sonando":
            prog = e.progreso()
            if prog >= 1:
                self._parar_escucha()
                return
            fila.set_estado("sonando", prog)
        self._escucha_job = self.after(40, self._animar_escucha)

    def _parar_escucha(self):
        if self._escucha_job:
            self.after_cancel(self._escucha_job)
            self._escucha_job = None
        if self._escucha:
            self._escucha.parar()
            self._escucha = None
        fila, self._fila_escucha = self._fila_escucha, None
        if fila is not None and fila.winfo_exists():
            fila.set_estado("play")

    # ── Info del video ────────────────────────────────────────────────────

    def _programar_info(self):
        if self._info_job:
            self.after_cancel(self._info_job)
        self._info_job = self.after(500, self._buscar_info)

    def _cargando_info(self, activo):
        """Mientras se busca el video: anillo en la pantalla y esqueleto en lugar del título."""
        self.pantalla.cargando(activo)
        if activo:
            self.l_titulo.grid_remove()
            self.l_meta.grid_remove()
            self.esqueleto.grid(row=0, column=0, rowspan=2, sticky="ew", pady=(12, 0))
            self.esqueleto.iniciar()
        else:
            self.esqueleto.detener()
            self.esqueleto.grid_remove()
            self.l_titulo.grid()
            self.l_meta.grid()

    def _reset_video(self, mensaje, color=MUTED):
        self._cargando_info(False)
        self._parar()
        self.preview_url = None       # primero: así el hilo de la vista previa sabe que sobra
        self._cancelar_preview()
        if self.preview_path:
            viejo = self.preview_path
            self.after(1500, lambda: _hilo(self._borrar, viejo))
        self.duracion = None
        self._dims, self._alturas = {}, {}
        self._audios_video = []
        self.video_id = None
        self.preview_path = None
        self.pantalla.boton_play(False)
        self.pantalla.set_aspecto(None)
        self.linea.limpiar()
        for e in (self.e_inicio, self.e_fin, self.e_dur):       # no arrastrar tiempos del video anterior
            e.delete(0, "end")
        self._actualizar_seleccion()
        self.pantalla.mostrar(None)
        self.pantalla.mensaje(mensaje)
        error = color == ERR
        self.l_titulo.configure(text="No se pudo leer el video" if error else "Ningún video todavía")
        self.l_meta.configure(text=mensaje if error else "", text_color=ERR if error else MUTED)

    @staticmethod
    def _borrar(ruta):
        try:
            os.remove(ruta)
        except OSError:
            pass

    def _matar_info(self):
        if self._info_proc:
            _hilo(matar_arbol, self._info_proc)
            self._info_proc = None

    def _buscar_info(self):
        self._info_job = None
        url = self.e_url.get().strip()
        if url == self._info_url:
            return
        self._matar_info()
        if not url:
            self._info_url = None
            self._reset_video("Buscá un video arriba y tocá «Descargar»")
            return
        if not re.match(r"^https?://", url):
            self._info_url = None
            self._reset_video("Eso no parece un link", ERR)
            return
        self._info_url = url
        self._reset_video("")
        self._cargando_info(True)
        self._info_n += 1
        ruta_json = os.path.join(TEMP_DIR, f"info_{self._info_n}.json")
        ipv4 = self.forzar_ipv4
        _hilo(self._hilo_info, url, ruta_json, ipv4)

    def _hilo_info(self, url, ruta_json, ipv4):
        try:
            proc = _popen(ytdlp.cmd_info(url, ipv4), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError:
            self.cola.put(("info_error", url, "No se encontró yt-dlp.exe"))
            return
        if url != self._info_url:            # el usuario ya cambió de link
            matar_arbol(proc)
            return
        self._info_proc = proc
        try:
            salida, err = proc.communicate(timeout=90)
        except subprocess.TimeoutExpired:
            matar_arbol(proc)
            self.cola.put(("info_error", url, "Tiempo de espera agotado"))
            return
        try:
            datos = json.loads(salida) if proc.returncode == 0 else None
        except ValueError:
            datos = None
        if not isinstance(datos, dict):
            ultima = (err or "").strip().splitlines()[-1:] or [""]
            self.cola.put(("info_error", url, ultima[0]))
            return
        info = ytdlp.leer_info(datos)
        try:
            with open(ruta_json, "w", encoding="utf-8") as f:
                f.write(salida)
            info["json"] = ruta_json
        except OSError:
            info["json"] = None
        info.update(url=url, ipv4=ipv4, hora=time.time())
        self.cola.put(("info", url, info))
        if info["thumb"]:
            try:
                self.cola.put(("thumb", url, bajar_imagen(info["thumb"])))
            except Exception:
                pass

    def _origen(self, url, reintento=False):
        """Reusa el JSON ya extraído (ahorra ~4 s) salvo que haya cambiado la red o venza."""
        i = self.info if self.info and self.info["url"] == url else self._info_pista
        if (not reintento and i and i["url"] == url and i["json"] and i["ipv4"] == self.forzar_ipv4
                and time.time() - i["hora"] < ytdlp.INFO_TTL and os.path.isfile(i["json"])):
            return ytdlp.fuente(url, i["json"])
        return ytdlp.fuente(url)

    def _mostrar_info(self, url, info):
        if url != self._info_url:
            return
        self.info = info
        self.duracion = info["duracion"]
        self.video_id = info["id"]
        self._alturas = info.get("calidades") or {}
        self._dims = info.get("dimensiones") or {}
        self._audios_video = info.get("audios") or []
        self._calidades_del_video(list(self._alturas))
        self.pantalla.set_aspecto(info.get("aspecto"))
        self.aspecto_video = info.get("aspecto") or 16 / 9
        self._ajustar_caja()
        self.pantalla.set_encuadre(self._ratio())
        meta = [c for c in (info["canal"], fmt_tiempo(self.duracion) if self.duracion else "") if c]
        self._cargando_info(False)
        titulo = info["titulo"] if len(info["titulo"]) <= 90 else info["titulo"][:89] + "…"
        self.l_titulo.configure(text=titulo)
        self.l_meta.configure(text="  ·  ".join(meta), text_color=MUTED)
        self.pantalla.mensaje("")
        self._poner_nombre("video", nombre_seguro(info["titulo"]))
        if self.duracion:
            self.linea.fija = None                # cada video arranca sin duración fijada
            self._pintar_fija()
            self.linea.configurar(self.duracion)
            self._linea_a_entradas()
        self._actualizar_resultado()
        self._estado("Listo para descargar")
        self._preparar_editor()

    def _mostrar_thumb(self, url, img):
        if url == self._info_url and self.preview_path is None and self.repro is None:
            self.pantalla.mostrar(img)

    # ── Editor: vista previa local ────────────────────────────────────────

    def _preparar_editor(self):
        url = self._info_url
        if not url or not self.video_id or not self.duracion or self.preview_url == url:
            return
        self._cancelar_preview()
        self.preview_url = url
        self.preview_path = None
        self.preview_intentos = 0
        self._bajar_preview(url)

    def _bajar_preview(self, url):
        if url != self.preview_url:
            return
        destino = os.path.join(TEMP_DIR, f"prev_{self.video_id}.%(ext)s")
        cmd = ytdlp.cmd_preview(self._origen(url, self.preview_intentos > 0), destino, self.forzar_ipv4)
        self.pantalla.mensaje("")
        self.pantalla.cargando(True)
        _hilo(self._hilo_preview, url, cmd)

    def _hilo_preview(self, url, cmd):
        try:
            proc = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1)
        except OSError as e:
            self.cola.put(("prev_fin", url, None, False, str(e)))
            return
        if url != self.preview_url:
            matar_arbol(proc)
            return
        self.preview_proc = proc
        archivo, red, ultimo_pct = None, False, -1
        for linea in proc.stdout:
            prog = ytdlp.leer_progreso(linea)
            if prog:
                if int(prog[0]) != ultimo_pct:          # no inunda la cola
                    ultimo_pct = int(prog[0])
                    self.cola.put(("prev_prog", url, prog[0]))
            elif linea.startswith("FILE "):
                archivo = linea[5:].strip()
            elif ytdlp.ERROR_RED_RE.search(linea):
                red = True
        proc.wait()
        ok = proc.returncode == 0 and archivo and os.path.isfile(archivo)
        self.cola.put(("prev_fin", url, archivo if ok else None, red, None))

    def _cancelar_preview(self):
        if self.preview_proc:
            _hilo(matar_arbol, self.preview_proc)
            self.preview_proc = None

    def _preview_lista(self, url, archivo, red, _error):
        if url != self.preview_url:
            return
        self.preview_proc = None
        if not archivo:
            if red and self.preview_intentos < ytdlp.MAX_INTENTOS - 1:
                self.preview_intentos += 1
                self.forzar_ipv4 = True
                self.pantalla.cargando(True, f"Reintentando ({self.preview_intentos})…")
                self.after(2500, lambda: self._bajar_preview(url))
                return
            self.preview_url = None
            self.pantalla.cargando(False)
            self.pantalla.mensaje("No se pudo cargar la vista previa. Podés escribir los tiempos a mano.")
            return
        self.preview_path = archivo
        self.pantalla.cargando(False)
        self.pantalla.boton_play(True)
        self._pedir_frame(self.linea.cabezal)
        self.l_tiempo.configure(text=fmt_preciso(self.linea.cabezal))
        if self.duracion:
            _hilo(self._hilo_tira, url, archivo, self.duracion)

    def _hilo_tira(self, url, archivo, dur):
        """Tira de fotogramas para la línea de tiempo (en paralelo, sólo fotogramas clave)."""
        tiempos = [min(dur - 0.2, dur * (i + 0.5) / N_TIRA) for i in range(N_TIRA)]

        def uno(t):
            try:
                return frame_en(archivo, t, alto=90, rapido=True)
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=min(6, os.cpu_count() or 2)) as ex:
            fotos = list(ex.map(uno, tiempos))
        validas = [f for f in fotos if f]
        if not validas:
            return
        w, h = validas[0].size
        img = Image.new("RGB", (w * N_TIRA, h), "#111114")
        for i, f in enumerate(fotos):
            if f:
                img.paste(f if f.size == (w, h) else f.resize((w, h)), (i * w, 0))
        self.cola.put(("tira", url, img))

    # ── Editor: fotograma al mover el cabezal ─────────────────────────────

    def _pedir_frame(self, t):
        if self.modo != "video" or not self.preview_path:
            return
        self._scrub_t = t
        self._scrub_evt.set()

    def _trabajador_scrub(self):
        """Un único hilo: siempre atiende el pedido más reciente y descarta los viejos."""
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
        t = ini if cual == "ini" else fin
        self._pedir_frame(t)
        self.l_tiempo.configure(text=fmt_preciso(t))

    def _al_mover_cabezal(self, t, _soltado):
        if self.repro:
            self._parar()
        self.l_tiempo.configure(text=fmt_preciso(t))
        self._pedir_frame(t)

    def _linea_a_entradas(self):
        L = self.linea
        for e, v in ((self.e_inicio, L.ini), (self.e_fin, L.fin), (self.e_dur, L.fin - L.ini)):
            e.delete(0, "end")
            e.insert(0, fmt_preciso(v))
        self._actualizar_seleccion()

    def _rango_fijo(self, ini=None, fin=None):
        """Con la duración fijada: ubica la selección desde `ini` o hasta `fin` sin cambiar el largo."""
        largo = self.linea.fija
        if ini is not None:
            ini = max(0.0, min(ini, self.duracion - largo))
            return ini, ini + largo
        fin = min(self.duracion, max(fin, largo))
        return fin - largo, fin

    def _entradas_a_linea(self, cual="ini"):
        if not self.duracion:
            return
        ini = parse_tiempo(self.e_inicio.get() or "0")
        fin = parse_tiempo(self.e_fin.get()) if self.e_fin.get().strip() else self.duracion
        if ini is None or fin is None:
            self._estado("Tiempo no válido (ej: 1:30 o 1:30.5).", ERR)
            self._linea_a_entradas()
            return
        if self.linea.fija:
            ini, fin = self._rango_fijo(ini=ini) if cual == "ini" else self._rango_fijo(fin=fin)
        else:
            ini = max(0.0, min(ini, self.duracion - MIN_SELECCION))
            fin = min(self.duracion, max(fin, ini + MIN_SELECCION))
        self.linea.set_rango(ini, fin)
        self._linea_a_entradas()

    def _duracion_a_linea(self):
        """Escribieron una duración: la selección arranca donde está y dura eso."""
        if not self.duracion:
            return
        largo = parse_tiempo(self.e_dur.get() or "")
        if largo is None:
            self._estado("Duración no válida (ej: 30 o 0:30.5).", ERR)
            self._linea_a_entradas()
            return
        largo = max(MIN_SELECCION, min(largo, self.duracion))
        ini = min(self.linea.ini, self.duracion - largo)
        self.linea.set_rango(ini, ini + largo)
        if self.linea.fija:
            self.linea.fija = largo
            self.linea.set_rango(ini, ini + largo)
        self._linea_a_entradas()

    def _alternar_fija(self):
        L = self.linea
        if not self.duracion:
            return
        L.fija = None if L.fija else L.fin - L.ini
        L.set_rango(L.ini, L.fin)                 # redibuja la etiqueta «· fija»
        self._pintar_fija()

    def _pintar_fija(self):
        b = self.e_dur.boton
        if self.linea.fija:
            b.configure(text="Fijada", fg_color=tema.SEL, hover_color=tema.SEL_HOVER,
                        text_color=tema.TEXTO_SOBRE_ACENTO)
        else:
            b.configure(text="Fijar", fg_color=CONTROL, hover_color=CONTROL_HOVER, text_color=TEXT)

    def _marcar_inicio(self):
        if not self.duracion:
            return
        if self.linea.fija:
            self.linea.set_rango(*self._rango_fijo(ini=self.linea.cabezal))
        else:
            t = min(self.linea.cabezal, self.linea.fin - MIN_SELECCION)
            self.linea.set_rango(max(0.0, t), self.linea.fin)
        self._linea_a_entradas()

    def _marcar_fin(self):
        if not self.duracion:
            return
        if self.linea.fija:
            self.linea.set_rango(*self._rango_fijo(fin=self.linea.cabezal))
        else:
            t = max(self.linea.cabezal, self.linea.ini + MIN_SELECCION)
            self.linea.set_rango(self.linea.ini, min(self.duracion, t))
        self._linea_a_entradas()

    # ── Editor: reproducción ──────────────────────────────────────────────

    def _play_pausa(self):
        if self.repro:
            self._parar()
            return
        if self.modo == "audio":
            if not self.audio_path:
                self._estado("El audio todavía se está cargando…")
                return
            self._parar_escucha()
            L = self.linea
            t0 = L.cabezal if L.ini <= L.cabezal < L.fin - 0.2 else L.ini
            self.repro = ReproduccionAudio(self.audio_path, t0, L.fin)
            self._tick_audio()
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
        self.pantalla.reproduciendo(True)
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

    def _tick_audio(self):
        r = self.repro
        if not isinstance(r, ReproduccionAudio):
            return
        if r.inicio is not None:
            pos = r.posicion()
            self.linea.set_cabezal(pos)
            self.l_tiempo.configure(text=fmt_preciso(pos))
        self._pintar_play_audio()
        if r.terminado:
            self._parar()
            return
        self.after(30, self._tick_audio)

    def _parar(self):
        if self.repro:
            self.repro.parar()
            self.repro = None
        if hasattr(self, "b_play_audio"):
            self._pintar_play_audio()
        self.pantalla.reproduciendo(False)
        self.pantalla.boton_play(bool(self.preview_path))

    # ── Actualizar yt-dlp ─────────────────────────────────────────────────

    def _actualizar_ytdlp(self):
        if self.descargando:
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

        _hilo(run)

    def _fin_update(self, codigo, salida):
        self.b_update.configure(state="normal", text="yt-dlp")
        for linea in salida.splitlines():
            self._log(linea)
        if codigo == 0:
            ultima = salida.splitlines()[-1] if salida else ""
            self._estado("yt-dlp actualizado." if "Updated" in ultima
                         else "yt-dlp ya está en la última versión.", OK)
            self._info_url = None
            self.info = None
            self._programar_info()
        else:
            self._estado("No se pudo actualizar yt-dlp. Mirá los detalles.", ERR)

    # ── Descarga ──────────────────────────────────────────────────────────

    def _accion_principal(self):
        if self.reintentando:
            self.cancelado = True
            self._terminar(1, None)
        elif self.descargando:
            self.cancelado = True
            self._estado("Cancelando…")
            if self.proceso:
                _hilo(matar_arbol, self.proceso)
        else:
            self._descargar()

    def _descargar(self):
        audio = self.modo == "audio"
        url = (self.pista["url"] if self.pista else "") if audio else self.e_url.get().strip()
        nombre = nombre_seguro(self.e_nombre.get())
        calidad = ytdlp.SOLO_AUDIO if audio else self.m_calidad.get()
        formato = self._formato()
        opcion_audio = self._opcion() if calidad == ytdlp.SOLO_AUDIO else None

        if not url:
            return self._estado("Elegí un tema de la lista." if audio else "Pegá un link de YouTube.", ERR)
        if not nombre:
            return self._estado("Escribí un nombre para el archivo.", ERR)
        try:
            os.makedirs(self.carpeta, exist_ok=True)
        except OSError:
            return self._estado("No se puede usar la carpeta de destino.", ERR)

        # Si la selección abarca todo el video se descarga completo; si no, sólo ese tramo
        seccion = None
        if self.duracion:
            self._entradas_a_linea()
            if not self._es_completo():
                seccion = (self.linea.ini, self.linea.fin)
        elif self.e_inicio.get().strip() or self.e_fin.get().strip():
            # Sin la información del video: tiempos escritos a mano
            inicio = parse_tiempo(self.e_inicio.get() or "0")
            fin = parse_tiempo(self.e_fin.get())
            if inicio is None or fin is None:
                return self._estado("Indicá «Desde» y «Hasta» (ej: 1:30).", ERR)
            if fin <= inicio:
                return self._estado("«Hasta» tiene que ser mayor que «Desde».", ERR)
            seccion = (inicio, fin)

        self._parar()
        self._parar_escucha()
        self._guardar()
        item = self.pista if audio else (self._item if self._item and self._item.get("url") == url else None)
        self._desc_meta = {
            "titulo": (item or {}).get("titulo") or nombre,
            "fuente": (item or {}).get("fuente") or "",
            "tipo": "audio" if audio else "video",
            "formato": formato.upper(),
            "recorte": round(seccion[1] - seccion[0], 1) if seccion else None,
            "url": url,
            "_img": (item or {}).get("_img"),
        }

        # yt-dlp no pisa archivos existentes: elegimos un nombre libre («x (2)»…)
        nombre = ruta_libre(self.carpeta, nombre, formato)
        destino = os.path.join(self.carpeta, nombre)
        ratio = None if audio else self._ratio()
        encuadre = None
        mover_a = None
        if calidad == ytdlp.SOLO_AUDIO:
            # El audio se baja y convierte en la carpeta temporal: si no, yt-dlp toma un archivo
            # con el mismo nombre que ya esté en el destino (p. ej. «tema.m4a»), lo convierte y lo borra
            mover_a = f"{destino}.{formato}"
            destino = os.path.join(TEMP_DIR, f"descarga_{int(time.time() * 1000)}")
        elif ratio and self.enc_rect:
            # yt-dlp baja a la carpeta temporal y ffmpeg deja el recorte en el destino final
            encuadre = (self.enc_rect, f"{destino}.{formato}")
            destino = os.path.join(TEMP_DIR, f"descarga_{int(time.time() * 1000)}")
        self._trabajo = {
            "url": url,
            "plantilla": escapar_plantilla(destino) + ".%(ext)s",
            # El menú dice «2160p» aunque el video real mida 2026 de alto: se pide la altura real
            "calidad": getattr(self, "_alturas", {}).get(calidad, calidad),
            "formato": formato,
            "opcion_audio": opcion_audio,
            "seccion": seccion,
            "encuadre": encuadre,
            "mover_a": mover_a,
        }
        self._fase_encuadre = False
        self.descargando = True
        self._bloquear_busqueda(True)
        self.cancelado = False
        self.intentos = 0
        self._ocultar_fin()
        self._limpiar_log()
        self.b_descargar.configure(text="Cancelar", fg_color=SURFACE_2, hover_color=BORDER,
                                   text_color=TEXT, border_width=1, border_color=BORDER)
        self._estado("Preparando…", TEXT)
        self._lanzar()

    def _reintentar(self):
        if self.reintentando and not self.cancelado:
            self.reintentando = False
            self._lanzar()

    def _lanzar(self):
        t = self._trabajo
        cmd = self._cookies_para(
            ytdlp.cmd_descarga(self._origen(t["url"], self.intentos > 0), t["plantilla"],
                               t["calidad"], t["formato"], self.forzar_ipv4,
                               t["seccion"], t.get("opcion_audio")), t["url"])
        segmento = (t["seccion"][1] - t["seccion"][0]) if t["seccion"] else None
        self.ultimo_archivo = None
        self.ultimo_error = ""
        self.error_red = False
        self._log("> " + subprocess.list2cmdline(cmd))
        self.progreso.configure(mode="indeterminate", progress_color=tema.SEL)
        self.progreso.start()
        _hilo(self._hilo_descarga, cmd, segmento)

    def _hilo_descarga(self, cmd, segmento):
        try:
            proc = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1)
        except OSError:
            self.cola.put(("fin", -1, "No se encontró yt-dlp.exe junto al programa."))
            return
        self.proceso = proc
        if self.cancelado:                   # canceló mientras arrancaba
            matar_arbol(proc)
        for linea in proc.stdout:
            self.cola.put(("linea", linea.rstrip(), segmento))
        self.cola.put(("fin", proc.wait(), None))

    def _lanzar_encuadre(self):
        t = self._trabajo
        rect, final = t["encuadre"]
        entrada = self.ultimo_archivo
        total = (t["seccion"][1] - t["seccion"][0]) if t["seccion"] else (self.duracion or 0)
        cmd = ytdlp.cmd_encuadre(FFMPEG, entrada, final, rect, t["formato"])
        self._log("> " + subprocess.list2cmdline(cmd))
        self._estado("Ajustando el encuadre…", TEXT)
        self.progreso.configure(mode="indeterminate", progress_color=tema.SEL)
        self.progreso.start()
        _hilo(self._hilo_encuadre, cmd, entrada, final, total)

    def _hilo_encuadre(self, cmd, entrada, final, total):
        try:
            proc = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1)
        except OSError:
            self.cola.put(("fin", -1, "No se encontró ffmpeg.exe junto al programa."))
            return
        self.proceso = proc
        if self.cancelado:
            matar_arbol(proc)
        for linea in proc.stdout:
            linea = linea.strip()
            if linea.startswith(("out_time_us=", "out_time_ms=")):
                try:
                    seg = int(linea.split("=", 1)[1]) / 1e6
                except ValueError:
                    continue
                if total:
                    self.cola.put(("enc_prog", max(0.0, min(1.0, seg / total))))
            elif linea and "=" not in linea:          # mensajes de error de ffmpeg
                self.cola.put(("linea", linea, None))
        codigo = proc.wait()
        for ruta in ((entrada,) if codigo == 0 else (entrada, final)):
            try:
                os.remove(ruta)
            except OSError:
                pass
        if codigo == 0:
            self.cola.put(("enc_ok", final))
        self.cola.put(("fin", codigo, None if codigo == 0 or self.cancelado
                       else "No se pudo ajustar el encuadre. Mirá los detalles."))

    def _procesar_linea(self, linea, segmento):
        prog = ytdlp.leer_progreso(linea)
        if prog:
            pct, vel, eta = prog
            self._modo_determinado()
            self.progreso.set(pct / 100)
            partes = [f"{pct:.0f}%"]
            if vel and vel not in ("NA", "Unknown B/s"):
                partes.append(vel)
            if eta and eta not in ("NA", "Unknown"):
                partes.append(f"quedan {eta}")
            self._estado("Descargando · " + " · ".join(partes), TEXT)
            return
        if linea.startswith("ERROR"):
            self.ultimo_error = linea
        if ytdlp.ERROR_RED_RE.search(linea):
            self.error_red = True
        if linea.startswith("FILE "):
            self.ultimo_archivo = linea[5:].strip()
            self._log(linea)
            return
        if segmento:
            seg = ytdlp.leer_tiempo_ffmpeg(linea)
            if seg is not None:
                pct = max(0.0, min(seg / segmento, 1.0))
                self._modo_determinado()
                self.progreso.set(pct)
                self._estado(f"Recortando · {pct * 100:.0f}%", TEXT)
                return
        if "[Merger]" in linea or "[VideoConvertor]" in linea or "[VideoRemuxer]" in linea:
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
                and self.error_red and self.intentos < ytdlp.MAX_INTENTOS - 1):
            self.intentos += 1
            self.forzar_ipv4 = True
            self._log(f"— El servidor rechazó la conexión. Reintento {self.intentos} de "
                      f"{ytdlp.MAX_INTENTOS - 1} por IPv4…")
            self._estado(f"El servidor no respondió. Reintentando "
                         f"({self.intentos}/{ytdlp.MAX_INTENTOS - 1})…", TEXT)
            self.reintentando = True
            self.after(3000 * self.intentos, self._reintentar)
            return
        self.reintentando = False
        enc = self._trabajo.get("encuadre") if self._trabajo else None
        if codigo == 0 and not self.cancelado and enc and not self._fase_encuadre:
            if self.ultimo_archivo and os.path.isfile(self.ultimo_archivo):
                self._fase_encuadre = True
                self._lanzar_encuadre()
                return
            codigo, mensaje = 1, "No se encontró el archivo descargado."
        mover_a = self._trabajo.get("mover_a") if self._trabajo else None
        if codigo == 0 and not self.cancelado and mover_a:
            try:
                final = os.path.join(os.path.dirname(mover_a),
                                     ruta_libre(os.path.dirname(mover_a),
                                                os.path.splitext(os.path.basename(mover_a))[0],
                                                os.path.splitext(self.ultimo_archivo)[1].lstrip(".")) +
                                     os.path.splitext(self.ultimo_archivo)[1])
                shutil.move(self.ultimo_archivo, final)
                self.ultimo_archivo = final
            except (OSError, TypeError):
                codigo, mensaje = 1, "No se pudo mover el archivo a la carpeta de destino."
        self.descargando = False
        self._bloquear_busqueda(False)
        self.progreso.stop()
        self.progreso.configure(mode="determinate")
        self.b_descargar.configure(text=self._texto_boton(),
                                   fg_color=tema.SEL, hover_color=tema.SEL_HOVER,
                                   text_color=tema.TEXTO_SOBRE_ACENTO, border_width=0)
        if self.cancelado:
            self.progreso.set(0)
            self._estado("Descarga cancelada.")
        elif codigo == 0:
            self.progreso.set(1)
            self._estado("")                       # lo dice la tarjeta
            self._mostrar_fin(self.ultimo_archivo)
            self._agregar_historial(self.ultimo_archivo)
            self.bell()
        else:
            self.progreso.set(0)
            if not mensaje and ytdlp.es_error_cookies(self.ultimo_error):
                mensaje = self._AVISO_COOKIES
            if not mensaje and any(k in self.ultimo_error for k in ytdlp.PISTAS_DESACTUALIZADO):
                mensaje = "YouTube cambió algo. Actualizá yt-dlp (botón de arriba)."
            self._estado(mensaje or "Ocurrió un error. Mirá los detalles.", ERR)
            if not self.log.winfo_ismapped():
                self._toggle_log()

    # ── Bucle de mensajes desde los hilos ─────────────────────────────────

    def _procesar_cola(self):
        try:
            for _ in range(300):
                msg = self.cola.get_nowait()
                tipo = msg[0]
                if self.modo == "audio" and tipo in ("info", "thumb", "prev_prog", "prev_fin", "tira",
                                                     "frame", "info_error"):
                    self._diferidos.append(msg)       # se aplican al volver a la pestaña Video
                    continue
                if tipo == "linea":
                    self._procesar_linea(msg[1], msg[2])
                elif tipo == "enc_prog":
                    self._modo_determinado()
                    self.progreso.set(msg[1])
                    self._estado(f"Ajustando el encuadre · {msg[1] * 100:.0f}%", TEXT)
                elif tipo == "enc_ok":
                    self.ultimo_archivo = msg[1]
                elif tipo == "fin":
                    self._terminar(msg[1], msg[2])
                elif tipo == "update":
                    self._fin_update(msg[1], msg[2])
                elif tipo == "llamar":
                    msg[1](*msg[2])
                elif tipo == "info":
                    self._mostrar_info(msg[1], msg[2])
                elif tipo == "thumb":
                    self._mostrar_thumb(msg[1], msg[2])
                elif tipo == "prev_prog" and msg[1] == self.preview_url and not self.preview_path:
                    self.pantalla.cargando(True, f"{msg[2]:.0f}%")
                elif tipo == "prev_fin":
                    self._preview_lista(*msg[1:])
                elif tipo == "tira" and msg[1] == self.preview_url:
                    self.linea.set_tira(msg[2])
                elif tipo == "frame" and msg[1] == self.preview_path and not self.repro:
                    self.pantalla.mostrar(msg[2])
                elif tipo == "info_error" and msg[1] == self._info_url:
                    self._info_url = None
                    detalle = msg[2].replace("ERROR: ", "")
                    if any(k in detalle for k in ytdlp.PISTAS_DESACTUALIZADO):
                        detalle = "Actualizá yt-dlp (botón de arriba)."
                    self._reset_video(detalle[:160] or "Error desconocido", ERR)
        except queue.Empty:
            pass
        if self.log.winfo_ismapped():      # el registro oculto se vuelca al abrirlo
            self._volcar_log()
        elif len(self._log_pendiente) > MAX_LOG:
            del self._log_pendiente[:-MAX_LOG]
        self.after(60, self._procesar_cola)

    def _cerrar(self):
        setup = getattr(self, "_setup_pendiente", None)
        if setup:
            self._setup_pendiente = None
            try:
                actualizar.instalar_y_reabrir(setup)
            except OSError:
                pass
        self._parar()
        self._parar_escucha()
        if self._audio_proc:
            matar_arbol(self._audio_proc)
        self._cancelar_preview()
        self._matar_info()
        if self.proceso:
            matar_arbol(self.proceso)
        self._guardar()
        self.destroy()
        shutil.rmtree(TEMP_DIR, ignore_errors=True)


def main():
    VideraCatch().mainloop()
