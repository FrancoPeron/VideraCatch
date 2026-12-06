"""Pestaña Audio: lista de resultados de búsqueda con pre-escucha."""

import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageOps, ImageTk

from . import theme as tema
from .theme import BORDER, CONTROL, CONTROL_BORDER_HOVER, CONTROL_HOVER, FAINT, MUTED, SURFACE, SURFACE_2, TEXT
from . import ytdlp
from .iconos import icono, ilustracion_inicio, logo_servicio
from .utils import fmt_tiempo
from .widgets import Esqueleto, _escala

FONDO_HOVER = "#1b1b1f"

# Etiqueta de cada servicio: (fondo, texto)
ETIQUETAS = {
    "YouTube": ("#2c1316", "#ff6b6b"),
    "YouTube Music": ("#2c1322", "#ff7eb0"),
    "SoundCloud": ("#2d1b0d", "#ff8a3d"),
}


def _corto(texto, n):
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= n else texto[:n - 1] + "…"


def boton_escucha(tam, estado, progreso=0.0, giro=0.0, acento="#ffffff", fondo=CONTROL):
    """Botón redondo de la pre-escucha (RGBA, dibujado a 4× y reducido).
    estado: 'play' (▶), 'cargando' (arco que gira) o 'sonando' (■ con el avance alrededor)."""
    k = 4
    T = tam * k
    img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = T / 2
    g = max(k, round(T * 0.075))                     # grosor del anillo
    d.ellipse((0, 0, T - 1, T - 1), fill=fondo)
    m = g / 2 + k
    caja = (m, m, T - 1 - m, T - 1 - m)
    if estado == "cargando":
        d.arc(caja, giro, giro + 110, fill=acento, width=g)
    elif estado == "sonando":
        d.ellipse(caja, outline=BORDER, width=g)
        if progreso > 0:
            d.arc(caja, -90, -90 + 360 * min(1.0, progreso), fill=acento, width=g)
        lado = T * 0.24
        d.rounded_rectangle((c - lado / 2, c - lado / 2, c + lado / 2, c + lado / 2),
                            radius=lado * 0.22, fill=TEXT)
    else:
        a = T * 0.15
        d.polygon([(c - a * 0.75, c - a), (c - a * 0.75, c + a), (c + a * 1.05, c)], fill=TEXT)
    return img.resize((tam, tam), Image.LANCZOS)


def boton_play_grande(tam, estado, progreso=0.0, giro=0.0, acento="#ffffff"):
    """Play grande de la canción elegida: círculo del color de acento con su ícono oscuro.
    estado: 'play', 'cargando' (arco que gira) o 'sonando' (■ con el avance alrededor)."""
    k = 4
    T = tam * k
    img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = T / 2
    oscuro = tema.TEXTO_SOBRE_ACENTO
    d.ellipse((0, 0, T - 1, T - 1), fill=acento)
    g = max(k, round(T * 0.05))
    m = T * 0.09
    caja = (m, m, T - 1 - m, T - 1 - m)
    if estado == "cargando":
        d.arc(caja, giro, giro + 110, fill=oscuro, width=g)
    elif estado == "sonando":
        d.ellipse(caja, outline=tema.mezclar(acento, oscuro, 0.3), width=g)
        if progreso > 0:
            d.arc(caja, -90, -90 + 360 * min(1.0, progreso), fill=oscuro, width=g)
        lado = T * 0.26
        d.rounded_rectangle((c - lado / 2, c - lado / 2, c + lado / 2, c + lado / 2),
                            radius=lado * 0.2, fill=oscuro)
    else:
        a = T * 0.17
        d.polygon([(c - a * 0.72, c - a), (c - a * 0.72, c + a), (c + a * 1.08, c)], fill=oscuro)
    return img.resize((tam, tam), Image.LANCZOS)


class FilaPista(ctk.CTkFrame):
    """Un resultado: botón de escucha, miniatura, título, artista · fuente y duración."""

    BOTON = 34
    MINI = 46              # canciones: portada cuadrada
    MINI_VIDEO = (82, 46)  # videos: miniatura 16:9

    def __init__(self, master, pista, al_elegir, al_escuchar, al_descargar, f_titulo, f_meta):
        super().__init__(master, fg_color=SURFACE, corner_radius=10, border_width=1, border_color=BORDER)
        self.pista = pista
        self.elegida = False
        self.estado = "play"
        self.progreso = 0.0
        self.giro = 0.0
        self._hover = False
        self._hover_btn = False
        self._ph = None
        self._mini = None
        self.es_video = ytdlp.es_video(pista)
        self._tam_mini = self.MINI_VIDEO if self.es_video else (self.MINI, self.MINI)
        s = _escala(self)
        self.grid_columnconfigure(2, weight=1)

        self.btn = tk.Canvas(self, width=round(self.BOTON * s), height=round(self.BOTON * s), bg=SURFACE,
                             highlightthickness=0, bd=0, cursor="hand2")
        self.btn.grid(row=0, column=0, rowspan=2, padx=(12, 10), pady=10)
        self.btn.bind("<Button-1>", lambda _e: al_escuchar(self))
        self.btn.bind("<Enter>", lambda _e: self._hover_boton(True))
        self.btn.bind("<Leave>", lambda _e: self._hover_boton(False))

        w, h = self._tam_mini
        self.thumb = ctk.CTkLabel(self, text="", width=w, height=h, fg_color=SURFACE_2, corner_radius=6)
        self.thumb.grid(row=0, column=1, rowspan=2, padx=(0, 12), pady=9, sticky="w")
        self.grid_columnconfigure(1, minsize=round((self.MINI_VIDEO[0] + 12) * s))   # títulos alineados
        self.l_titulo = ctk.CTkLabel(self, text=_corto(pista["titulo"], 80), font=f_titulo, text_color=TEXT,
                                     anchor="w", height=20)
        self.l_titulo.grid(row=0, column=2, sticky="sew", pady=(10, 0))
        # Debajo del título: etiqueta del servicio (logo + nombre) y «Video · canal» / «Canción · artista»
        self.meta = ctk.CTkFrame(self, fg_color="transparent")
        self.meta.grid(row=1, column=2, sticky="new", pady=(3, 10))
        fuente = pista["fuente"] or "Link"
        fondo, color = ETIQUETAS.get(fuente, (CONTROL, MUTED))
        logo = logo_servicio(fuente, 28)
        self._logo = ctk.CTkImage(logo, logo, size=(13, 13))
        self.l_servicio = ctk.CTkLabel(self.meta, text=f" {fuente}", image=self._logo, compound="left",
                                       font=f_meta, text_color=color, fg_color=fondo, corner_radius=6,
                                       height=20, padx=7)
        self.l_servicio.grid(row=0, column=0, sticky="w")
        self.l_meta = ctk.CTkLabel(self.meta, text="", font=f_meta, text_color=MUTED, anchor="w", height=20)
        self.l_meta.grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.set_artista(pista["artista"])
        self.l_dur = ctk.CTkLabel(self, text=fmt_tiempo(pista["duracion"]) if pista["duracion"] else "",
                                  font=f_meta, text_color=MUTED, height=18)
        self.l_dur.grid(row=0, column=3, rowspan=2, padx=(10, 14))
        # Descargar: abre la vista de descarga (Video o Audio según el resultado)
        self.b_bajar = ctk.CTkButton(self, text="Descargar", font=f_titulo, height=32, width=118,
                                     corner_radius=8, compound="left",
                                     command=lambda: al_descargar(self))
        self.b_bajar.grid(row=0, column=4, rowspan=2, padx=(0, 12))
        self.pintar_descarga()

        for w in (self, self.thumb, self.l_titulo, self.meta, self.l_servicio, self.l_meta, self.l_dur):
            w.bind("<Button-1>", lambda _e: al_elegir(self), add="+")
            w.bind("<Enter>", lambda _e: self._resaltar(True), add="+")
            w.bind("<Leave>", lambda _e: self._resaltar(False), add="+")
            w.configure(cursor="hand2")
        self.pintar_boton()

    def set_artista(self, artista):
        tipo = "Video" if self.es_video else "Canción"
        self.l_meta.configure(text=_corto("  ·  ".join(x for x in (tipo, artista) if x), 80))

    def pintar_descarga(self):
        txt = tema.TEXTO_SOBRE_ACENTO
        img = icono("descargar", 32, txt)
        self._ico_bajar = ctk.CTkImage(img, img, size=(15, 15))
        self.b_bajar.configure(image=self._ico_bajar, fg_color=tema.SEL, hover_color=tema.SEL_HOVER,
                               text_color=txt)

    def _fondo(self):
        if self.elegida:
            return tema.SEL_SUAVE
        return FONDO_HOVER if self._hover else SURFACE

    def _aplicar_fondo(self):
        fondo = self._fondo()
        self.configure(fg_color=fondo,
                       border_color=tema.SEL if self.elegida else (CONTROL_BORDER_HOVER if self._hover else BORDER))
        self.btn.configure(bg=fondo)

    def _resaltar(self, activo):
        self._hover = activo
        self._aplicar_fondo()

    def _hover_boton(self, activo):
        self._hover_btn = activo
        self.pintar_boton()

    def set_elegida(self, valor):
        self.elegida = valor
        self._aplicar_fondo()

    def set_estado(self, estado, progreso=0.0):
        self.estado, self.progreso = estado, progreso
        self.pintar_boton()

    def pintar_boton(self):
        tam = round(self.BOTON * _escala(self))
        fondo = CONTROL_HOVER if self._hover_btn else CONTROL
        self._ph = ImageTk.PhotoImage(boton_escucha(tam, self.estado, self.progreso, self.giro, tema.SEL, fondo))
        self.btn.delete("all")
        self.btn.create_image(0, 0, image=self._ph, anchor="nw")

    def set_miniatura(self, img):
        self.pista["_img"] = img                          # la vista Audio la usa de portada
        w, h = self._tam_mini
        img = ImageOps.fit(img, (w * 2, h * 2), Image.LANCZOS)
        self._mini = ctk.CTkImage(img, img, size=(w, h))
        self.thumb.configure(image=self._mini)


class GrupoServicio(ctk.CTkFrame):
    """Título de un grupo de resultados: logo, servicio y cuántos hay."""

    def __init__(self, master, fuente, cantidad, f_titulo, f_meta):
        super().__init__(master, fg_color="transparent")
        logo = logo_servicio(fuente, 36)
        self._logo = ctk.CTkImage(logo, logo, size=(18, 18))
        ctk.CTkLabel(self, text="", image=self._logo, width=18).grid(row=0, column=0, padx=(6, 8))
        ctk.CTkLabel(self, text=fuente, font=f_titulo, text_color=TEXT, anchor="w").grid(row=0, column=1)
        self.l_cantidad = ctk.CTkLabel(self, text="", font=f_meta, text_color=MUTED, anchor="w")
        self.l_cantidad.grid(row=0, column=2, padx=(10, 0))
        self.grid_columnconfigure(3, weight=1)
        self.set_cantidad(cantidad)

    def set_cantidad(self, cantidad, color=MUTED):
        """Cuántos hay; None mientras se busca; un texto para avisos («No se pudo buscar»)."""
        if cantidad is None:
            texto = "Buscando…"
        elif isinstance(cantidad, str):
            texto = cantidad
        else:
            texto = f"{cantidad} resultado{'s' if cantidad != 1 else ''}"
        self.l_cantidad.configure(text=texto, text_color=color)


class ListaAudio(ctk.CTkFrame):
    """Panel izquierdo de la pestaña Audio: encabezado, resultados con scroll y estados vacío/cargando."""

    def __init__(self, master, f_titulo, f_meta, f_cabecera):
        super().__init__(master, fg_color=SURFACE, corner_radius=14, border_width=1, border_color=BORDER)
        self._fuentes = (f_titulo, f_meta)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.filas = []
        self._extras = []                     # títulos de grupo y botones «Ver más»
        self.l_cabecera = ctk.CTkLabel(self, text="Resultados", font=f_cabecera, text_color=TEXT, anchor="w")
        self.l_cabecera.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 8))
        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0,
                                             scrollbar_button_color=BORDER, scrollbar_button_hover_color=FAINT)
        self.scroll.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=(0, 10))
        self.scroll.grid_columnconfigure(0, weight=1)
        self.l_vacio = ctk.CTkLabel(self.scroll, text="", font=f_meta, text_color=MUTED, justify="center")
        # Ilustración de bienvenida, solo mientras no se buscó nada
        self.l_ilus = ctk.CTkLabel(self.scroll, text="")
        self.l_ilus_titulo = ctk.CTkLabel(self.scroll, text="¿Qué querés bajar hoy?", font=f_cabecera,
                                          text_color=TEXT)
        self._con_ilus = False
        self.esqueleto = Esqueleto(self.scroll, SURFACE,
                                   [(0.7, 14, 16), (0.4, 10, 8)] * 6)
        self.vacio("Buscá un video, una canción o un artista,\no pegá un link de YouTube, YouTube Music o SoundCloud.",
                   ilustracion=True)

    def _limpiar(self):
        for g in getattr(self, "_grupos", {}).values():
            g["esq"].detener()
        for f in self.filas + self._extras:
            if f.winfo_exists():
                f.destroy()
        self.filas, self._extras, self._grupos = [], [], {}
        self.esqueleto.detener()
        self.esqueleto.grid_remove()
        self.l_vacio.grid_remove()
        self.l_ilus.grid_remove()
        self.l_ilus_titulo.grid_remove()
        self._con_ilus = False
        self.scroll._parent_canvas.yview_moveto(0)

    def vacio(self, texto, color=MUTED, ilustracion=False):
        self._limpiar()
        self.l_cabecera.configure(text="Resultados")
        self.l_vacio.configure(text=texto, text_color=color)
        if ilustracion:
            self._con_ilus = True
            self._pintar_ilustracion()
            self.l_ilus.grid(row=0, column=0, pady=(40, 6))
            self.l_ilus_titulo.grid(row=1, column=0, pady=(0, 4))
            self.l_vacio.grid(row=2, column=0, pady=(0, 40))
        else:
            self.l_vacio.grid(row=0, column=0, pady=60)

    def _pintar_ilustracion(self):
        w, h = 330, 220
        s = _escala(self)
        img = ilustracion_inicio(round(w * s), round(h * s), tema.SEL, SURFACE)
        self._img_ilus = ctk.CTkImage(img, img, size=(w, h))
        self.l_ilus.configure(image=self._img_ilus)

    def cargando(self, texto="Buscando…"):
        self._limpiar()
        self.l_cabecera.configure(text=texto)
        self.esqueleto.grid(row=0, column=0, sticky="ew", padx=12)
        self.esqueleto.iniciar()

    VISIBLES = 5                          # por grupo, antes de «Ver más»

    def mostrar(self, pistas, cabecera, al_elegir, al_escuchar, al_descargar):
        """Los resultados agrupados por servicio (en el orden en que aparece cada uno).
        `filas` queda en el mismo orden que `pistas` (las miniaturas llegan por índice)."""
        self._limpiar()
        self.l_cabecera.configure(text=cabecera)
        grupos = {}
        for i, p in enumerate(pistas):
            grupos.setdefault(p["fuente"] or "Link", []).append(i)
        self.filas = [None] * len(pistas)
        varios = len(grupos) > 1
        fila_grid = 0
        for n_grupo, (fuente, indices) in enumerate(grupos.items()):
            if varios:
                g = GrupoServicio(self.scroll, fuente, len(indices), *self._fuentes)
                g.grid(row=fila_grid, column=0, sticky="ew", padx=(4, 8), pady=(14 if n_grupo else 4, 8))
                self._extras.append(g)
                fila_grid += 1
            ocultas = []
            for k, i in enumerate(indices):
                fila = FilaPista(self.scroll, pistas[i], al_elegir, al_escuchar, al_descargar, *self._fuentes)
                fila.grid(row=fila_grid, column=0, sticky="ew", padx=(4, 8), pady=(0, 6))
                if varios and k >= self.VISIBLES:
                    fila.grid_remove()                    # recuerda su lugar para «Ver más»
                    ocultas.append(fila)
                self.filas[i] = fila
                fila_grid += 1
            if ocultas:
                b = ctk.CTkButton(self.scroll, text=f"Ver {len(ocultas)} más de {fuente}  ▾",
                                  font=self._fuentes[1], height=28, corner_radius=8, fg_color=CONTROL,
                                  hover_color=CONTROL_HOVER, text_color=MUTED)
                b.configure(command=lambda b=b, o=ocultas: self._ver_mas(b, o))
                b.grid(row=fila_grid, column=0, sticky="w", padx=(6, 8), pady=(0, 6))
                self._extras.append(b)
                fila_grid += 1
        return self.filas

    # ── Resultados que van llegando: un grupo por servicio ──

    def preparar_grupos(self, cabecera, fuentes, al_elegir, al_escuchar, al_descargar):
        """Arma los grupos vacíos (con su esqueleto animado) en el orden dado; cada servicio se
        completa con `llenar_grupo` apenas responde, sin esperar a los demás."""
        self._limpiar()
        self.l_cabecera.configure(text=cabecera)
        self._acciones = (al_elegir, al_escuchar, al_descargar)
        for k, fuente in enumerate(fuentes):
            marco = ctk.CTkFrame(self.scroll, fg_color="transparent")
            marco.grid(row=k, column=0, sticky="ew")
            marco.grid_columnconfigure(0, weight=1)
            cab = GrupoServicio(marco, fuente, None, *self._fuentes)
            cab.grid(row=0, column=0, sticky="ew", padx=(4, 8), pady=(14 if k else 4, 8))
            esq = Esqueleto(marco, SURFACE, [(0.62, 14, 10), (0.36, 10, 8)] * 2)
            esq.grid(row=1, column=0, sticky="ew", padx=(14, 18), pady=(0, 10))
            esq.iniciar()
            self._extras.append(marco)
            self._grupos[fuente] = {"marco": marco, "cab": cab, "esq": esq}

    def llenar_grupo(self, fuente, pistas, error=None):
        """Pone los resultados de un servicio en su grupo. Devuelve las filas nuevas."""
        g = self._grupos.get(fuente)
        if g is None:
            return []
        g["esq"].detener()
        g["esq"].grid_remove()
        if not pistas:
            g["cab"].set_cantidad("No se pudo buscar" if error else "Sin resultados", FAINT)
            return []
        g["cab"].set_cantidad(len(pistas))
        nuevas, ocultas = [], []
        for k, p in enumerate(pistas):
            fila = FilaPista(g["marco"], p, *self._acciones, *self._fuentes)
            fila.grid(row=k + 1, column=0, sticky="ew", padx=(4, 8), pady=(0, 6))
            if k >= self.VISIBLES:
                fila.grid_remove()
                ocultas.append(fila)
            nuevas.append(fila)
        if ocultas:
            b = ctk.CTkButton(g["marco"], text=f"Ver {len(ocultas)} más de {fuente}  ▾",
                              font=self._fuentes[1], height=28, corner_radius=8, fg_color=CONTROL,
                              hover_color=CONTROL_HOVER, text_color=MUTED)
            b.configure(command=lambda b=b, o=ocultas: self._ver_mas(b, o))
            b.grid(row=len(pistas) + 1, column=0, sticky="w", padx=(6, 8), pady=(0, 6))
        self.filas.extend(nuevas)
        return nuevas

    def set_cabecera(self, texto):
        self.l_cabecera.configure(text=texto)

    @staticmethod
    def _ver_mas(boton, filas):
        for f in filas:
            f.grid()
        boton.grid_remove()

    def aplicar_acento(self):
        if self._con_ilus:
            self._pintar_ilustracion()
        for f in self.filas:
            f._aplicar_fondo()
            f.pintar_boton()
            f.pintar_descarga()
