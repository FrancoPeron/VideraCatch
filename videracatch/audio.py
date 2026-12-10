"""Pestaña Audio: lista de resultados de búsqueda con pre-escucha."""

import math
import time
import tkinter as tk
import tkinter.font as tkfont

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



# ──────────────────────────────────────────────────────────────────────────
# Lista de resultados
#
# Todo se dibuja en un solo tk.Canvas (no un widget por fila): Tk arma el lienzo entero en
# memoria antes de mostrarlo, así que al hacer scroll no quedan restos de las filas, y desplazar
# cuesta un redibujo en lugar de mover cientos de ventanas.
# ──────────────────────────────────────────────────────────────────────────

ALTO_FILA = 64
SEP_FILA = 6
MARGEN_IZQ, MARGEN_DER = 4, 8


def _fuente_lienzo(f, s):
    """La misma letra que un CTkFont, en píxeles reales para el canvas (con la escala de pantalla)."""
    return tkfont.Font(family=f.cget("family"), size=-round(abs(f.cget("size")) * s),
                       weight=f.cget("weight"))


def _ajustar(texto, fuente, ancho):
    """El texto, cortado con «…» si no entra en `ancho` píxeles."""
    if ancho <= 0:
        return ""
    if fuente.measure(texto) <= ancho:
        return texto
    lo, hi = 0, len(texto)
    while lo < hi:
        m = (lo + hi + 1) // 2
        if fuente.measure(texto[:m].rstrip() + "…") <= ancho:
            lo = m
        else:
            hi = m - 1
    return texto[:lo].rstrip() + "…"


class FilaPista:
    """Un resultado: botón de escucha, miniatura, título, servicio · artista, duración y Descargar.
    No es un widget: la dibuja ListaAudio en su lienzo. Mantiene lo que usa la app
    (pista, estado, giro, set_estado, set_elegida, set_miniatura, set_artista, winfo_exists)."""

    BOTON = 34
    MINI = 46              # canciones: portada cuadrada
    MINI_VIDEO = (82, 46)  # videos: miniatura 16:9

    def __init__(self, lista, pista):
        self.lista = lista
        self.pista = pista
        self.elegida = False
        self.estado = "play"
        self.progreso = 0.0
        self.giro = 0.0
        self.hover = False
        self.hover_btn = False
        self.hover_bajar = False
        self.visible = True
        self.es_video = ytdlp.es_video(pista)
        self._tam_mini = self.MINI_VIDEO if self.es_video else (self.MINI, self.MINI)
        self._vivo = True
        self.items = {}            # partes dibujadas en el lienzo
        self.y = None              # arriba de la fila (coordenadas del lienzo)
        self._ph = None
        self._mini = None

    def winfo_exists(self):
        return self._vivo

    def _fondo(self):
        if self.elegida:
            return tema.SEL_SUAVE
        return FONDO_HOVER if self.hover else SURFACE

    def _borde(self):
        return tema.SEL if self.elegida else (CONTROL_BORDER_HOVER if self.hover else BORDER)

    def _aplicar_fondo(self):
        self.lista._pintar_fondo(self)

    def set_elegida(self, valor):
        if self.elegida != valor:
            self.elegida = valor
            self._aplicar_fondo()

    def set_estado(self, estado, progreso=0.0):
        self.estado, self.progreso = estado, progreso
        self.pintar_boton()

    def pintar_boton(self):
        self.lista._pintar_boton(self)

    def pintar_descarga(self):
        self.lista._pintar_bajar(self)

    def set_miniatura(self, img):
        self.pista["_img"] = img                          # la vista Audio la usa de portada
        self.lista._pintar_mini(self, img)

    def set_artista(self, artista):
        self.pista["artista"] = artista
        self.lista._pintar_meta(self)

    def texto_meta(self):
        tipo = "Video" if self.es_video else "Canción"
        return "  ·  ".join(x for x in (tipo, self.pista.get("artista")) if x)


class _Grupo:
    """Un servicio dentro de la lista: encabezado (si hay varios), esqueleto mientras busca,
    sus filas y el «Ver más»."""

    def __init__(self, fuente, encabezado=True):
        self.fuente = fuente
        self.encabezado = encabezado
        self.cantidad = None            # None = buscando; número; o un texto («Sin resultados»)
        self.color_cantidad = MUTED
        self.cargando = True
        self.filas = []
        self.expandido = False
        self.y_vermas = None            # dónde quedó dibujado «Ver más» (para el clic)

    def ocultas(self, limite):
        return [] if self.expandido or not self.encabezado else self.filas[limite:]


class ListaAudio(ctk.CTkFrame):
    """Panel de resultados: encabezado, resultados con scroll y estados vacío/cargando."""

    VISIBLES = 5                          # por grupo, antes de «Ver más»

    def __init__(self, master, f_titulo, f_meta, f_cabecera):
        super().__init__(master, fg_color=SURFACE, corner_radius=14, border_width=1, border_color=BORDER)
        self._fuentes_ctk = (f_titulo, f_meta, f_cabecera)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.filas = []
        self._grupos = []
        self._vacio = None                 # (texto, color, ilustración) cuando no hay resultados
        self._cargando = False             # esqueleto de toda la lista
        self._imgs = {}                    # imágenes ya dibujadas (fondos redondeados, logos…)
        self._job_esq = None
        self._job_barra = None
        self._job_layout = None
        self._job_hover = None
        self._barra_args = None
        self._hover = None                 # fila o grupo con el mouse encima
        self._ancho = 0
        self.l_cabecera = ctk.CTkLabel(self, text="Resultados", font=f_cabecera, text_color=TEXT, anchor="w")
        self.l_cabecera.grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(14, 8))
        self.lienzo = tk.Canvas(self, bg=SURFACE, highlightthickness=0, bd=0, yscrollincrement=1)
        self.lienzo.grid(row=1, column=0, sticky="nsew", padx=(8, 0), pady=(0, 10))
        self.barra = ctk.CTkScrollbar(self, command=self.lienzo.yview, button_color=BORDER,
                                      button_hover_color=FAINT)
        self.barra.grid(row=1, column=1, sticky="ns", padx=(2, 4), pady=(0, 10))
        self.lienzo.configure(yscrollcommand=self._barra_set)
        self._s = _escala(self)
        self._crear_fuentes()
        self.lienzo.bind("<Configure>", self._al_redimensionar)
        self.lienzo.bind("<MouseWheel>", self._rueda)
        self.lienzo.bind("<Motion>", lambda e: self._mover_mouse(e.x, e.y))
        self.lienzo.bind("<Leave>", lambda _e: self._set_hover(None))
        self.lienzo.bind("<Button-1>", self._clic)
        self.vacio("Buscá un video, una canción o un artista,\no pegá un link de YouTube, YouTube Music o SoundCloud.",
                   ilustracion=True)

    # ── Medidas y recursos ──

    def _crear_fuentes(self):
        f_titulo, f_meta, f_cabecera = self._fuentes_ctk
        self._f_titulo = _fuente_lienzo(f_titulo, self._s)
        self._f_meta = _fuente_lienzo(f_meta, self._s)
        self._f_cabecera = _fuente_lienzo(f_cabecera, self._s)

    def _px(self, v):
        return round(v * self._s)

    def _redondeado(self, w, h, r, relleno, borde=None, fondo=SURFACE):
        """PhotoImage de un rectángulo redondeado con bordes suaves (se guarda para reusarla)."""
        clave = ("rr", w, h, r, relleno, borde, fondo)
        if clave not in self._imgs:
            k = 3
            img = Image.new("RGB", (w * k, h * k), fondo)
            d = ImageDraw.Draw(img)
            if borde:
                d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k, fill=borde)
                g = k * max(1, round(self._s))
                d.rounded_rectangle((g, g, w * k - 1 - g, h * k - 1 - g), radius=max(0, r * k - g), fill=relleno)
            else:
                d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k, fill=relleno)
            self._imgs[clave] = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
        return self._imgs[clave]

    def _imagen(self, clave, crear):
        if clave not in self._imgs:
            self._imgs[clave] = ImageTk.PhotoImage(crear())
        return self._imgs[clave]

    def _logo(self, fuente, tam):
        px = self._px(tam)
        return self._imagen(("logo", fuente, px), lambda: logo_servicio(fuente, px * 2).resize((px, px), Image.LANCZOS))

    # ── Estados de la lista ──

    def _limpiar(self):
        for f in self.filas:
            f._vivo = False
        self.filas, self._grupos = [], []
        self._vacio = None
        self._cargando = False
        self._hover = None
        self.lienzo.yview_moveto(0)

    def vacio(self, texto, color=MUTED, ilustracion=False):
        self._limpiar()
        self.l_cabecera.configure(text="Resultados")
        self._vacio = (texto, color, ilustracion)
        self._dibujar()

    def cargando(self, texto="Buscando…"):
        self._limpiar()
        self.l_cabecera.configure(text=texto)
        self._cargando = True
        self._dibujar()

    def mostrar(self, pistas, cabecera, al_elegir, al_escuchar, al_descargar):
        """Los resultados agrupados por servicio (en el orden en que aparece cada uno).
        `filas` queda en el mismo orden que `pistas` (las miniaturas llegan por índice)."""
        self._limpiar()
        self.l_cabecera.configure(text=cabecera)
        self._acciones = (al_elegir, al_escuchar, al_descargar)
        por_fuente = {}
        for p in pistas:
            por_fuente.setdefault(p["fuente"] or "Link", []).append(p)
        varios = len(por_fuente) > 1
        filas_de = {}
        for fuente, lista in por_fuente.items():
            g = _Grupo(fuente, encabezado=varios)
            g.cargando = False
            g.cantidad = len(lista)
            g.filas = [FilaPista(self, p) for p in lista]
            for f in g.filas:
                filas_de[id(f.pista)] = f
            self._grupos.append(g)
        self.filas = [filas_de[id(p)] for p in pistas]
        self._dibujar()
        return self.filas

    def preparar_grupos(self, cabecera, fuentes, al_elegir, al_escuchar, al_descargar):
        """Arma los grupos vacíos (con su esqueleto animado) en el orden dado; cada servicio se
        completa con `llenar_grupo` apenas responde, sin esperar a los demás."""
        self._limpiar()
        self.l_cabecera.configure(text=cabecera)
        self._acciones = (al_elegir, al_escuchar, al_descargar)
        self._grupos = [_Grupo(f) for f in fuentes]
        self._dibujar()

    def llenar_grupo(self, fuente, pistas, error=None):
        """Pone los resultados de un servicio en su grupo. Devuelve las filas nuevas."""
        g = next((g for g in self._grupos if g.fuente == fuente), None)
        if g is None:
            return []
        g.cargando = False
        if not pistas:
            g.cantidad = "No se pudo buscar" if error else "Sin resultados"
            g.color_cantidad = FAINT
            self._dibujar()
            return []
        g.cantidad = len(pistas)
        g.filas = [FilaPista(self, p) for p in pistas]
        self.filas.extend(g.filas)
        self._dibujar()
        return list(g.filas)

    def set_cabecera(self, texto):
        self.l_cabecera.configure(text=texto)

    def aplicar_acento(self):
        self._imgs.clear()
        self._dibujar()

    # ── Dibujo ──

    def _al_redimensionar(self, e):
        s = _escala(self)
        if s != self._s:
            self._s = s
            self._imgs.clear()
            self._crear_fuentes()
        if e.width != self._ancho:
            self._ancho = e.width
            if self._job_layout is None:
                self._job_layout = self.after(30, self._dibujar)

    def _dibujar(self):
        """Vuelve a dibujar todo el contenido (al cambiar los resultados, el tamaño o el color)."""
        if self._job_layout is not None:
            self.after_cancel(self._job_layout)
            self._job_layout = None
        c = self.lienzo
        c.delete("all")
        for f in self.filas:
            f.items = {}
            f.y = None
        W = max(c.winfo_width(), 200)
        self._ancho = W
        x0, x1 = self._px(MARGEN_IZQ), W - self._px(MARGEN_DER)
        y = 0
        if self._vacio is not None:
            y = self._dibujar_vacio(W)
        elif self._cargando:
            y = self._dibujar_esqueleto(self._px(12), x1 - self._px(4), 0,
                                        [(0.7, 14, 16), (0.4, 10, 8)] * 6)
        else:
            for n, g in enumerate(self._grupos):
                y = self._dibujar_grupo(g, n, x0, x1, y)
        alto = max(y + self._px(6), 1)
        c.configure(scrollregion=(0, 0, W, alto))
        if any(g.cargando for g in self._grupos) or self._cargando:
            self._animar_esqueleto()
        if self._hover is not None:
            self._pintar_hover(self._hover, True)

    def _dibujar_vacio(self, W):
        c = self.lienzo
        texto, color, ilus = self._vacio
        if not ilus:
            c.create_text(W / 2, self._px(60), text=texto, font=self._f_meta, fill=color, justify="center",
                          anchor="n")
            return self._px(140)
        w, h = self._px(330), self._px(220)
        img = self._imagen(("ilus", w, h, tema.SEL), lambda: ilustracion_inicio(w, h, tema.SEL, SURFACE))
        y = self._px(40)
        c.create_image(W / 2, y, image=img, anchor="n")
        y += h + self._px(6)
        c.create_text(W / 2, y, text="¿Qué querés bajar hoy?", font=self._f_cabecera, fill=TEXT, anchor="n")
        y += self._f_cabecera.metrics("linespace") + self._px(4)
        c.create_text(W / 2, y, text=texto, font=self._f_meta, fill=color, justify="center", anchor="n")
        return y + self._px(80)

    def _dibujar_esqueleto(self, x0, x1, y, lineas):
        """Líneas grises que laten mientras carga. `lineas`: (fracción del ancho, grosor, espacio arriba)."""
        for frac, grosor, espacio in lineas:
            g, e = self._px(grosor), self._px(espacio)
            y += e
            r = g / 2
            self.lienzo.create_line(x0 + r, y + r, max(x0 + r + 1, x0 + (x1 - x0) * frac - r), y + r,
                                    width=g, capstyle="round", fill=Esqueleto.COLOR_A, tags="esq")
            y += g
        return y

    def _animar_esqueleto(self):
        if self._job_esq is not None:
            return
        t0 = time.perf_counter()

        def paso():
            if not self.lienzo.find_withtag("esq"):
                self._job_esq = None
                return
            f = 0.5 - 0.5 * math.cos((time.perf_counter() - t0) * 3.5)
            self.lienzo.itemconfigure("esq", fill=tema.mezclar(Esqueleto.COLOR_A, Esqueleto.COLOR_B, f))
            self._job_esq = self.after(33, paso)

        self._job_esq = self.after(33, paso)

    def _dibujar_grupo(self, g, n, x0, x1, y):
        c = self.lienzo
        if g.encabezado:
            y += self._px(14 if n else 4)
            h = self._px(28)
            cy = y + h / 2
            x = x0 + self._px(6)
            c.create_image(x, cy, image=self._logo(g.fuente, 18), anchor="w")
            x += self._px(18 + 8)
            c.create_text(x, cy, text=g.fuente, font=self._f_titulo, fill=TEXT, anchor="w")
            x += self._f_titulo.measure(g.fuente) + self._px(10)
            if g.cantidad is None:
                txt = "Buscando…"
            elif isinstance(g.cantidad, str):
                txt = g.cantidad
            else:
                txt = f"{g.cantidad} resultado{'s' if g.cantidad != 1 else ''}"
            c.create_text(x, cy, text=txt, font=self._f_meta, fill=g.color_cantidad, anchor="w")
            y += h + self._px(8)
        if g.cargando:
            y = self._dibujar_esqueleto(x0 + self._px(10), x1 - self._px(10), y,
                                        [(0.62, 14, 10), (0.36, 10, 8)] * 2) + self._px(10)
            return y
        ocultas = g.ocultas(self.VISIBLES)
        for f in g.filas:
            f.visible = f not in ocultas
            if f.visible:
                self._dibujar_fila(f, x0, x1, y)
                y += self._px(ALTO_FILA + SEP_FILA)
        g.y_vermas = None
        if ocultas:
            txt = f"Ver {len(ocultas)} más de {g.fuente}  ▾"
            h = self._px(28)
            w = self._f_meta.measure(txt) + self._px(24)
            g.caja_vermas = (x0 + self._px(2), y, x0 + self._px(2) + w, y + h)
            g.item_vermas = c.create_image(g.caja_vermas[0], y, anchor="nw",
                                           image=self._redondeado(w, h, self._px(8), CONTROL))
            c.create_text(g.caja_vermas[0] + w / 2, y + h / 2, text=txt, font=self._f_meta, fill=MUTED)
            g.y_vermas = y
            y += h + self._px(6)
        return y

    def _dibujar_fila(self, f, x0, x1, y):
        c = self.lienzo
        px = self._px
        H = px(ALTO_FILA)
        f.y, f.x0, f.x1 = y, x0, x1
        it = f.items
        it["fondo"] = c.create_image(x0, y, anchor="nw", image=self._redondeado(x1 - x0, H, px(10), f._fondo(),
                                                                                f._borde()))
        # Botón de escucha
        b = px(FilaPista.BOTON)
        bx, by = x0 + px(12), y + (H - b) / 2
        f.caja_play = (bx, by, bx + b, by + b)
        it["play"] = c.create_image(bx, by, anchor="nw")
        self._pintar_boton(f)
        # Miniatura (o su lugar, gris, hasta que llega)
        mw, mh = (px(v) for v in f._tam_mini)
        mx, my = bx + b + px(10), y + (H - mh) / 2
        f.pos_mini = (mx, my)
        it["mini"] = c.create_image(mx, my, anchor="nw", image=self._redondeado(mw, mh, px(6), SURFACE_2,
                                                                                fondo=f._fondo()))
        if f.pista.get("_img") is not None:
            self._pintar_mini(f, f.pista["_img"])
        # Descargar (a la derecha)
        bw, bh = px(118), px(32)
        dx1 = x1 - px(12)
        dx0, dy0 = dx1 - bw, y + (H - bh) / 2
        f.caja_bajar = (dx0, dy0, dx1, dy0 + bh)
        it["bajar"] = c.create_image(dx0, dy0, anchor="nw")
        ico = px(15)
        txt_w = self._f_titulo.measure("Descargar")
        ix = dx0 + (bw - (ico + px(6) + txt_w)) / 2
        it["bajar_ico"] = c.create_image(ix, dy0 + bh / 2, anchor="w")
        it["bajar_txt"] = c.create_text(ix + ico + px(6), dy0 + bh / 2, text="Descargar", font=self._f_titulo,
                                        anchor="w")
        self._pintar_bajar(f)
        # Duración
        dur = fmt_tiempo(f.pista["duracion"]) if f.pista.get("duracion") else ""
        xd = dx0 - px(14)
        if dur:
            c.create_text(xd, y + H / 2, text=dur, font=self._f_meta, fill=MUTED, anchor="e")
            xd -= self._f_meta.measure(dur) + px(10)
        # Título y, debajo, la etiqueta del servicio y «Video · canal»
        tx = x0 + px(12 + FilaPista.BOTON + 10 + FilaPista.MINI_VIDEO[0] + 12)
        f.texto_x1 = xd
        it["titulo"] = c.create_text(tx, y + px(21), anchor="w", font=self._f_titulo, fill=TEXT,
                                     text=_ajustar(" ".join(str(f.pista["titulo"]).split()), self._f_titulo, xd - tx))
        fuente = f.pista["fuente"] or "Link"
        fondo, color = ETIQUETAS.get(fuente, (CONTROL, MUTED))
        etiqueta = f" {fuente}"
        pw = px(7 + 13) + self._f_meta.measure(etiqueta) + px(7)
        ph = px(20)
        py = y + px(43) - ph / 2
        c.create_image(tx, py, anchor="nw", image=self._redondeado(pw, ph, px(6), fondo, fondo=f._fondo()),
                       tags=f"etq{id(f)}")
        c.create_image(tx + px(7), py + ph / 2, anchor="w", image=self._logo(fuente, 13))
        c.create_text(tx + px(7 + 13), py + ph / 2, anchor="w", text=etiqueta, font=self._f_meta, fill=color)
        f.meta_x = tx + pw + px(8)
        it["meta"] = c.create_text(f.meta_x, py + ph / 2, anchor="w", font=self._f_meta, fill=MUTED)
        self._pintar_meta(f)

    def _pintar_fondo(self, f):
        if not f.items:
            return
        px = self._px
        img = self._redondeado(f.x1 - f.x0, px(ALTO_FILA), px(10), f._fondo(), f._borde())
        self.lienzo.itemconfigure(f.items["fondo"], image=img)
        # Las esquinas de la miniatura y la etiqueta se pintan sobre el fondo de la fila
        mw, mh = (px(v) for v in f._tam_mini)
        if f.pista.get("_img") is None:
            self.lienzo.itemconfigure(f.items["mini"], image=self._redondeado(mw, mh, px(6), SURFACE_2,
                                                                               fondo=f._fondo()))
        fuente = f.pista["fuente"] or "Link"
        fondo, _color = ETIQUETAS.get(fuente, (CONTROL, MUTED))
        pw = px(7 + 13) + self._f_meta.measure(f" {fuente}") + px(7)
        self.lienzo.itemconfigure(f"etq{id(f)}", image=self._redondeado(pw, px(20), px(6), fondo, fondo=f._fondo()))
        self._pintar_boton(f)                             # sus esquinas también toman el fondo
        self._pintar_bajar(f)

    def _pintar_boton(self, f):
        if "play" not in f.items:
            return
        tam = self._px(FilaPista.BOTON)
        fondo = CONTROL_HOVER if f.hover_btn else CONTROL
        img = boton_escucha(tam, f.estado, f.progreso, f.giro, tema.SEL, fondo)
        base = Image.new("RGB", img.size, f._fondo())
        base.paste(img, (0, 0), img)
        f._ph = ImageTk.PhotoImage(base)
        self.lienzo.itemconfigure(f.items["play"], image=f._ph)

    def _pintar_bajar(self, f):
        if "bajar" not in f.items:
            return
        px = self._px
        x0, y0, x1, y1 = f.caja_bajar
        relleno = tema.SEL_HOVER if f.hover_bajar else tema.SEL
        img = self._redondeado(round(x1 - x0), round(y1 - y0), px(8), relleno, fondo=f._fondo())
        self.lienzo.itemconfigure(f.items["bajar"], image=img)
        tam = px(15)
        ico = self._imagen(("bajar", tam, relleno, tema.TEXTO_SOBRE_ACENTO), lambda: _sobre(
            icono("descargar", tam * 2, tema.TEXTO_SOBRE_ACENTO).resize((tam, tam), Image.LANCZOS), relleno))
        self.lienzo.itemconfigure(f.items["bajar_ico"], image=ico)
        self.lienzo.itemconfigure(f.items["bajar_txt"], fill=tema.TEXTO_SOBRE_ACENTO)

    def _pintar_mini(self, f, img):
        if "mini" not in f.items:
            return
        w, h = (self._px(v) for v in f._tam_mini)
        f._mini = ImageTk.PhotoImage(ImageOps.fit(img.convert("RGB"), (w, h), Image.LANCZOS))
        self.lienzo.itemconfigure(f.items["mini"], image=f._mini)

    def _pintar_meta(self, f):
        if "meta" not in f.items:
            return
        self.lienzo.itemconfigure(f.items["meta"], text=_ajustar(f.texto_meta(), self._f_meta,
                                                                  f.texto_x1 - f.meta_x))

    # ── Mouse ──

    def _que_hay(self, x, y):
        """(cosa, zona) bajo el punto (coordenadas del lienzo): una fila con 'play'/'bajar'/'fila',
        o un grupo con 'vermas'."""
        for g in self._grupos:
            if g.y_vermas is not None:
                x0, y0, x1, y1 = g.caja_vermas
                if x0 <= x <= x1 and y0 <= y <= y1:
                    return g, "vermas"
            for f in g.filas:
                if f.y is None or not (f.y <= y <= f.y + self._px(ALTO_FILA)) or not (f.x0 <= x <= f.x1):
                    continue
                for zona, caja in (("play", f.caja_play), ("bajar", f.caja_bajar)):
                    if caja[0] <= x <= caja[2] and caja[1] <= y <= caja[3]:
                        return f, zona
                return f, "fila"
        return None, None

    def _mover_mouse(self, x, y):
        cosa, zona = self._que_hay(self.lienzo.canvasx(x), self.lienzo.canvasy(y))
        self._set_hover((cosa, zona) if cosa is not None else None)

    def _set_hover(self, nuevo):
        if nuevo == self._hover:
            return
        if self._hover is not None:
            self._pintar_hover(self._hover, False)
        self._hover = nuevo
        if nuevo is not None:
            self._pintar_hover(nuevo, True)
        self.lienzo.configure(cursor="hand2" if nuevo is not None else "")

    def _pintar_hover(self, hover, activo):
        cosa, zona = hover
        if isinstance(cosa, _Grupo):
            if cosa.y_vermas is not None:
                x0, y0, x1, y1 = cosa.caja_vermas
                self.lienzo.itemconfigure(cosa.item_vermas, image=self._redondeado(
                    round(x1 - x0), round(y1 - y0), self._px(8), CONTROL_HOVER if activo else CONTROL))
            return
        f = cosa
        if not f._vivo or not f.items:
            return
        cambio_fondo = f.hover != activo
        f.hover = activo
        f.hover_btn = activo and zona == "play"
        f.hover_bajar = activo and zona == "bajar"
        if cambio_fondo:
            self._pintar_fondo(f)
        else:
            self._pintar_boton(f)
            self._pintar_bajar(f)

    def _clic(self, e):
        cosa, zona = self._que_hay(self.lienzo.canvasx(e.x), self.lienzo.canvasy(e.y))
        if cosa is None:
            return
        if zona == "vermas":
            cosa.expandido = True
            self._hover = None
            self._dibujar()
            return
        al_elegir, al_escuchar, al_descargar = self._acciones
        if zona == "play":
            al_escuchar(cosa)
        elif zona == "bajar":
            al_descargar(cosa)
        else:
            al_elegir(cosa)

    # ── Scroll ──

    def _rueda(self, e):
        if self.lienzo.yview() == (0.0, 1.0):
            return
        self.lienzo.yview_scroll(-int(e.delta / 6), "units")       # 20 px por clic, como antes
        # La fila bajo el mouse cambió aunque el mouse no se movió: se actualiza al quedar quieto
        if self._job_hover is not None:
            self.after_cancel(self._job_hover)
        self._job_hover = self.after(60, self._hover_tras_scroll)

    def _hover_tras_scroll(self):
        self._job_hover = None
        x = self.lienzo.winfo_pointerx() - self.lienzo.winfo_rootx()
        y = self.lienzo.winfo_pointery() - self.lienzo.winfo_rooty()
        if 0 <= x < self.lienzo.winfo_width() and 0 <= y < self.lienzo.winfo_height():
            self._mover_mouse(x, y)
        else:
            self._set_hover(None)

    def _barra_set(self, *args):
        """La barra de CustomTkinter se redibuja entera en cada cambio: se actualiza pocas veces."""
        self._barra_args = args
        if self._job_barra is None:
            self._job_barra = self.after(30, self._barra_aplicar)

    def _barra_aplicar(self):
        self._job_barra = None
        if self._barra_args:
            self.barra.set(*self._barra_args)


def _sobre(img, color):
    """Imagen RGBA apoyada sobre un color liso (para el canvas, que no mezcla transparencias con
    lo que tiene debajo de forma pareja en todas las PCs)."""
    base = Image.new("RGB", img.size, color)
    base.paste(img, (0, 0), img)
    return base
