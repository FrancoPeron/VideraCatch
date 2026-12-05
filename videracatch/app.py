"""Ventana principal de VideraCatch."""

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image

from . import ytdlp
from .config import (APP, ICONO, NO_WINDOW, TEMP_DIR, WORDMARK_PNG, YTDLP, cargar_config,
                     carpeta_descargas, guardar_config, limpiar_temporales_viejos)
from .player import Reproduccion
from .theme import (ACCENT, ACCENT_HOVER, BG, BORDER, ERR, FAINT, MUTED, OK, SURFACE,
                    SURFACE_2, TEXT)
from .utils import (bajar_imagen, env_utf8, escapar_plantilla, fmt_preciso, fmt_tiempo, frame_en,
                    matar_arbol, nombre_seguro, parse_tiempo, ruta_libre)
from .widgets import MIN_SELECCION, LineaDeTiempo, Pantalla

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
        ancho, alto = min(1140, ancho_pant - 40), min(700, alto_pant - 120)
        self.geometry(f"{ancho}x{alto}+{max(0, (ancho_pant - ancho) // 2)}"
                      f"+{max(0, (alto_pant - alto - 90) // 2)}")
        self.minsize(1000, 620)
        if os.path.isfile(ICONO):
            try:
                self.iconbitmap(ICONO)
            except tk.TclError:
                pass

        self.cfg = cargar_config()
        guardada = self.cfg.get("carpeta")
        self.carpeta = guardada if guardada and os.path.isdir(guardada) else carpeta_descargas()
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
        self.editor.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self._actualizar_seleccion()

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
        if calidad not in ytdlp.CALIDADES:
            calidad = "Mejor calidad"
        self.m_calidad = self._menu(opts, list(ytdlp.CALIDADES), calidad, self._cambiar_calidad)
        self.m_calidad.grid(row=1, column=0, sticky="ew")
        formatos = ytdlp.formatos_para(calidad)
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

        # Qué se va a descargar: el video completo o el tramo marcado en la línea de tiempo
        sel = ctk.CTkFrame(p, fg_color="transparent")
        sel.grid(row=8, column=0, sticky="ew", **pad)
        sel.grid_columnconfigure(0, weight=1)
        self._label(sel, "Se descarga").grid(row=0, column=0, sticky="w")
        self.b_todo = self._link(sel, "Usar video completo", self._seleccionar_todo)
        self.l_seleccion = ctk.CTkLabel(sel, text="—", font=self.f_body, text_color=TEXT,
                                        anchor="w", justify="left")
        self.l_seleccion.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))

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

    def _es_completo(self):
        """True si la selección abarca todo el video (o todavía no hay video)."""
        L = self.linea
        return not self.duracion or (L.ini <= 0.05 and L.fin >= self.duracion - 0.05)

    def _texto_boton(self):
        return "Descargar" if self._es_completo() else "Descargar recorte"

    def _actualizar_seleccion(self):
        """Refleja la selección de la línea de tiempo en el panel y en el botón."""
        if not self.duracion:
            self.l_seleccion.configure(text="—")
            self.b_todo.grid_forget()
        elif self._es_completo():
            self.l_seleccion.configure(text=f"Video completo  ·  {fmt_tiempo(self.duracion)}")
            self.b_todo.grid_forget()
        else:
            L = self.linea
            self.l_seleccion.configure(
                text=f"Recorte  {fmt_preciso(L.ini)} → {fmt_preciso(L.fin)}  ·  {L.fin - L.ini:.1f} s")
            self.b_todo.grid(row=0, column=1, sticky="e")
        if not self.descargando:
            self.b_descargar.configure(text=self._texto_boton())

    def _seleccionar_todo(self):
        if self.duracion:
            self.linea.set_rango(0.0, self.duracion)
            self._linea_a_entradas()

    def _cambiar_calidad(self, calidad):
        formatos = ytdlp.formatos_para(calidad)
        self.m_formato.configure(values=formatos)
        if self.m_formato.get() not in formatos:
            self.m_formato.set(formatos[0])

    def _pegar(self):
        try:
            texto = self.clipboard_get().strip()
        except tk.TclError:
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
            self._volcar_log()
            self.marco_pantalla.grid_forget()
            self.log.grid(row=0, column=0, sticky="nsew")
            self.b_detalles.configure(text="Ver video")

    def _estado(self, texto, color=MUTED):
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

    def _guardar(self):
        guardar_config({
            "carpeta": self.carpeta,
            "calidad": self.m_calidad.get(),
            "formato": self.m_formato.get(),
        })

    def _tecla(self, e, accion):
        if isinstance(e.widget, (tk.Entry, tk.Text)):
            return
        accion()

    def _tecla_play(self, e):
        if isinstance(e.widget, (tk.Entry, tk.Text)):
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
        self.preview_url = None       # primero: así el hilo de la vista previa sabe que sobra
        self._cancelar_preview()
        if self.preview_path:
            viejo = self.preview_path
            self.after(1500, lambda: _hilo(self._borrar, viejo))
        self.duracion = None
        self.video_id = None
        self.preview_path = None
        self.linea.limpiar()
        for e in (self.e_inicio, self.e_fin):       # no arrastrar tiempos del video anterior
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
            self._reset_video("Pegá un link para empezar")
            return
        if not re.match(r"^https?://", url):
            self._info_url = None
            self._reset_video("Eso no parece un link", ERR)
            return
        self._info_url = url
        self._reset_video("Buscando video…")
        self.l_titulo.configure(text="Buscando video…")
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
        i = self.info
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
        meta = [c for c in (info["canal"], fmt_tiempo(self.duracion) if self.duracion else "") if c]
        self.l_titulo.configure(text=info["titulo"])
        self.l_meta.configure(text="  ·  ".join(meta), text_color=MUTED)
        self.pantalla.mensaje("")
        self.e_nombre.delete(0, "end")
        self.e_nombre.insert(0, nombre_seguro(info["titulo"]))
        if self.duracion:
            self.linea.configurar(self.duracion)
            self._linea_a_entradas()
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
        self.pantalla.mensaje("Preparando el editor…")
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
                self.pantalla.mensaje(f"El servidor no respondió. Reintentando ({self.preview_intentos})…")
                self.after(2500, lambda: self._bajar_preview(url))
                return
            self.preview_url = None
            self.pantalla.mensaje("No se pudo cargar la vista previa. Podés escribir los tiempos a mano.")
            return
        self.preview_path = archivo
        self.pantalla.mensaje("")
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
        if not self.preview_path:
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
        for e, v in ((self.e_inicio, self.linea.ini), (self.e_fin, self.linea.fin)):
            e.delete(0, "end")
            e.insert(0, fmt_preciso(v))
        self._actualizar_seleccion()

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
        self.b_update.configure(state="normal", text="Actualizar yt-dlp")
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
        url = self.e_url.get().strip()
        nombre = nombre_seguro(self.e_nombre.get())
        calidad = self.m_calidad.get()
        formato = self.m_formato.get()

        if not url:
            return self._estado("Pegá un link de YouTube.", ERR)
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
        self._guardar()

        # yt-dlp no pisa archivos existentes: elegimos un nombre libre («x (2)»…)
        nombre = ruta_libre(self.carpeta, nombre, formato)
        self._trabajo = {
            "url": url,
            "plantilla": escapar_plantilla(os.path.join(self.carpeta, nombre)) + ".%(ext)s",
            "calidad": calidad,
            "formato": formato,
            "seccion": seccion,
        }
        self.descargando = True
        self.cancelado = False
        self.intentos = 0
        self.b_abrir.grid_forget()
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
        cmd = ytdlp.cmd_descarga(self._origen(t["url"], self.intentos > 0), t["plantilla"],
                                 t["calidad"], t["formato"], self.forzar_ipv4,
                                 t["seccion"])
        segmento = (t["seccion"][1] - t["seccion"][0]) if t["seccion"] else None
        self.ultimo_archivo = None
        self.ultimo_error = ""
        self.error_red = False
        self._log("> " + subprocess.list2cmdline(cmd))
        self.progreso.configure(mode="indeterminate")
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
        self.descargando = False
        self.progreso.stop()
        self.progreso.configure(mode="determinate")
        self.b_descargar.configure(text=self._texto_boton(),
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
            if not mensaje and any(k in self.ultimo_error for k in ytdlp.PISTAS_DESACTUALIZADO):
                mensaje = "YouTube cambió algo. Probá con «Actualizar yt-dlp»."
            self._estado(mensaje or "Ocurrió un error. Mirá los detalles.", ERR)
            if not self.log.winfo_ismapped():
                self._toggle_log()

    # ── Bucle de mensajes desde los hilos ─────────────────────────────────

    def _procesar_cola(self):
        try:
            for _ in range(300):
                msg = self.cola.get_nowait()
                tipo = msg[0]
                if tipo == "linea":
                    self._procesar_linea(msg[1], msg[2])
                elif tipo == "fin":
                    self._terminar(msg[1], msg[2])
                elif tipo == "update":
                    self._fin_update(msg[1], msg[2])
                elif tipo == "info":
                    self._mostrar_info(msg[1], msg[2])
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
                elif tipo == "info_error" and msg[1] == self._info_url:
                    self._info_url = None
                    detalle = msg[2].replace("ERROR: ", "")
                    if any(k in detalle for k in ytdlp.PISTAS_DESACTUALIZADO):
                        detalle = "Probá con «Actualizar yt-dlp»."
                    self._reset_video(detalle[:160] or "Error desconocido", ERR)
        except queue.Empty:
            pass
        if self.log.winfo_ismapped():      # el registro oculto se vuelca al abrirlo
            self._volcar_log()
        elif len(self._log_pendiente) > MAX_LOG:
            del self._log_pendiente[:-MAX_LOG]
        self.after(60, self._procesar_cola)

    def _cerrar(self):
        self._parar()
        self._cancelar_preview()
        self._matar_info()
        if self.proceso:
            matar_arbol(self.proceso)
        self._guardar()
        self.destroy()
        shutil.rmtree(TEMP_DIR, ignore_errors=True)


def main():
    VideraCatch().mainloop()
