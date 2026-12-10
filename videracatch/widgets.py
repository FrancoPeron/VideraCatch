"""Widgets propios: la pantalla del reproductor y la línea de tiempo del editor."""

import math
import sys
import time
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageEnhance, ImageTk

from .theme import (BORDER, CONTROL, CONTROL_BORDER, CONTROL_BORDER_HOVER, CONTROL_HOVER, FAINT, MUTED,
                    SURFACE, SURFACE_2, TEXT)
from . import theme as tema
from .plataforma import FUENTE, ES_MAC
from .utils import fmt_tiempo

MIN_SELECCION = 0.5       # segundos


def _escala(widget):
    try:
        return ctk.ScalingTracker.get_widget_scaling(widget)
    except Exception:
        return 1.0


# ──────────────────────────────────────────────────────────────────────────
# Íconos de play / pausa: dibujados a 4× y reducidos, para bordes suaves
# ──────────────────────────────────────────────────────────────────────────

def icono_reproductor(tipo, diametro):
    """Círculo oscuro translúcido con ▶ o ❚❚ blanco de esquinas redondeadas (RGBA)."""
    k = 4
    D = diametro * k
    img = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, D - 1, D - 1), fill=(10, 10, 12, 150))
    borde = max(k, round(D * 0.022))
    d.ellipse((borde // 2, borde // 2, D - 1 - borde // 2, D - 1 - borde // 2),
              outline=(255, 255, 255, 70), width=borde)
    blanco = (255, 255, 255, 245)
    c = D / 2
    if tipo == "play":
        a = D * 0.36                       # alto del triángulo
        x0 = c - a * 0.36                  # corrido a la derecha: centro óptico
        pts = [(x0, c - a / 2), (x0, c + a / 2), (x0 + a * 0.9, c)]
        redondeo = round(D * 0.06)
        d.polygon(pts, fill=blanco)
        d.line(pts + [pts[0]], fill=blanco, width=redondeo, joint="curve")
        for x, y in pts:                   # puntas redondeadas
            d.ellipse((x - redondeo / 2, y - redondeo / 2, x + redondeo / 2, y + redondeo / 2), fill=blanco)
    else:
        alto, ancho, sep = D * 0.34, D * 0.105, D * 0.085
        for x in (c - sep / 2 - ancho, c + sep / 2):
            d.rounded_rectangle((x, c - alto / 2, x + ancho, c + alto / 2), radius=ancho / 2.6, fill=blanco)
    return img.resize((diametro, diametro), Image.LANCZOS)


def esquina_redondeada(radio, color):
    """Máscara para una esquina: pinta con `color` (el fondo de la app) lo que queda fuera
    del redondeado, así el video tiene esquinas redondeadas (RGBA)."""
    k = 4
    R = radio * k
    rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    img = Image.new("RGBA", (R, R), rgb + (255,))
    ImageDraw.Draw(img).ellipse((0, 0, 2 * R, 2 * R), fill=(0, 0, 0, 0))
    return img.resize((radio, radio), Image.LANCZOS)


# ──────────────────────────────────────────────────────────────────────────
# Pantalla: muestra miniaturas y fotogramas
# ──────────────────────────────────────────────────────────────────────────

CURSORES_ENCUADRE = {"nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
                     "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
                     "e": "sb_h_double_arrow", "w": "sb_h_double_arrow", "mover": "fleur"}


class Pantalla(tk.Canvas):
    def __init__(self, master, al_click=None, al_mover_encuadre=None, al_soltar_encuadre=None,
                 fondo="#000000", radio=14, **kw):
        super().__init__(master, bg="#000000", highlightthickness=0, **kw)
        self._al_click = al_click
        self._al_mover_encuadre = al_mover_encuadre
        self._al_soltar_encuadre = al_soltar_encuadre   # (rect) al terminar de acomodarlo a mano
        self._eligiendo = None        # fn(caja) mientras se marca qué seguir
        self._caja_eleg = None        # (x0, y0, x1, y1) de la caja que se está marcando
        self._encuadre = None         # None, relación ancho/alto del recorte, o "libre"
        self._rect = None             # recorte (x, y, ancho, alto) en 0..1 del video
        self._aspecto = None          # relación real del video (para ubicar el recorte)
        self._ph_encuadre = None
        self._press = None
        self._arrastrando = False
        self._play = False            # mostrar el botón ▶ en el centro (pausado)
        self._reproduciendo = False   # mientras reproduce, ❚❚ aparece al pasar el mouse
        self._ver_pausa = False
        self._pausa_job = None
        self._iconos = {}
        self._esquinas = []
        self._fondo = fondo                    # color de alrededor (para las esquinas)
        self.RADIO_VIDEO = round(radio * _escala(master))
        self.bind("<ButtonPress-1>", self._presionar)
        self.bind("<B1-Motion>", self._arrastrar)
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<Motion>", self._mouse)
        self.bind("<Leave>", lambda _e: self._ocultar_pausa())
        self._src = None          # imagen PIL a mostrar (se ajusta al tamaño)
        self._photo = None
        self._mensaje = ""
        self._tam = None
        self._cargando = False
        self._carga_txt = ""
        self._carga_job = None
        self._t0 = 0.0
        self.bind("<Configure>", self._al_redimensionar)

    def _al_redimensionar(self, _e):
        tam = self.tamano()
        if tam != self._tam:
            self._tam = tam
            self._dibujar()

    def mostrar(self, img):
        self._src = img
        self._dibujar()

    def mensaje(self, texto):
        if texto != self._mensaje:
            self._mensaje = texto
            self._dibujar()

    def boton_play(self, visible):
        """Botón ▶ en el centro de la pantalla; hacer clic en la pantalla reproduce o pausa."""
        self._play = visible
        self._dibujar_icono()
        self._cursor()

    def _cursor(self, zona=None):
        if self._eligiendo:
            cursor = "crosshair"
        elif zona in CURSORES_ENCUADRE:
            cursor = CURSORES_ENCUADRE[zona]
        else:
            cursor = "hand2" if self._play or self._reproduciendo else ""
        if self.cget("cursor") != cursor:
            self.configure(cursor=cursor)

    # ── Encuadre (recorte de imagen, p. ej. 9:16 para el teléfono) ──────────
    # El recorte es un rectángulo normalizado (x, y, ancho, alto) en 0..1 del video.
    # Se mueve arrastrándolo y se agranda/achica desde las esquinas (con relación fija)
    # o también desde los lados (modo «libre»).

    def set_aspecto(self, aspecto):
        self._aspecto = aspecto
        if self._encuadre:
            self._rect = self._rect_inicial()
            self._avisar()
        self._dibujar_encuadre()

    def set_encuadre(self, modo):
        """modo: None (sin recorte), relación ancho/alto (float) o "libre"."""
        if modo == self._encuadre and self._rect:
            self._dibujar_encuadre()          # mismo modo (p. ej. cambió la calidad): se conserva
            return
        self._encuadre = modo
        self._rect = self._rect_inicial() if modo else None
        self._dibujar_encuadre()
        self._cursor()
        self._avisar()

    def recorte(self):
        return self._rect

    def set_rect(self, rect):
        """Ubica el recorte sin avisar (lo mueve el seguimiento). No interrumpe un arrastre."""
        if self._encuadre and rect and rect != self._rect and not self._arrastrando:
            self._rect = rect
            self._dibujar_encuadre()

    # ── Elegir qué seguir ───────────────────────────────────────────────────

    @property
    def eligiendo(self):
        return self._eligiendo is not None

    def elegir_objetivo(self, al_elegir):
        """Modo «marcar»: se arrastra una caja sobre lo que hay que seguir (o se hace clic encima).
        al_elegir recibe la caja (x, y, ancho, alto) en 0..1 del video."""
        self._eligiendo = al_elegir
        self._caja_eleg = None
        self._cursor()
        self._dibujar_icono()
        self._dibujar_eleccion()

    def cancelar_eleccion(self):
        if self._eligiendo:
            self._eligiendo = None
            self._caja_eleg = None
            self.delete("eleccion")
            self._cursor()
            self._dibujar_icono()

    def _dibujar_eleccion(self):
        self.delete("eleccion")
        if not self._eligiendo:
            return
        w, _h = self.tamano()
        s = _escala(self)
        alto = round(34 * s)
        if getattr(self, "_ph_aviso", None) is None or self._ph_aviso.width() != w:
            self._ph_aviso = ImageTk.PhotoImage(Image.new("RGBA", (w, alto), (0, 0, 0, 170)))
        self.create_image(0, 0, image=self._ph_aviso, anchor="nw", tags="eleccion")
        self.create_text(w // 2, alto // 2, fill="#ffffff", font=(FUENTE, 10), tags="eleccion",
                         text="Marcá con el mouse lo que querés seguir (o hacé clic encima)   ·   Esc cancela")
        if self._caja_eleg:
            x0, y0, x1, y1 = self._caja_eleg
            caja = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            self.create_rectangle(*caja, outline="#000000", width=4, tags="eleccion")
            self.create_rectangle(*caja, outline="#ffffff", width=2, tags="eleccion")
        self.tag_raise("eleccion")

    def _terminar_eleccion(self, e):
        x0, y0, _x1, _y1 = self._caja_eleg
        vx, vy, vw, vh = self._rect_video()
        if vw < 4 or vh < 4:
            return self.cancelar_eleccion()
        if abs(e.x - x0) + abs(e.y - y0) < 8:          # un clic: una caja chica alrededor
            lado = 0.2 * min(vw, vh)
            x0, y0, x1, y1 = e.x - lado / 2, e.y - lado / 2, e.x + lado / 2, e.y + lado / 2
        else:
            x1, y1 = e.x, e.y

        def nx(v):
            return min(1.0, max(0.0, (v - vx) / vw))

        def ny(v):
            return min(1.0, max(0.0, (v - vy) / vh))

        a, b = nx(min(x0, x1)), nx(max(x0, x1))
        c, d = ny(min(y0, y1)), ny(max(y0, y1))
        al_elegir = self._eligiendo
        self.cancelar_eleccion()
        if b - a >= 0.01 and d - c >= 0.01:
            al_elegir((a, c, b - a, d - c))

    def _avisar(self):
        if self._al_mover_encuadre:
            self._al_mover_encuadre(self._rect)

    def _rect_inicial(self):
        if self._encuadre == "libre":
            return (0.1, 0.1, 0.8, 0.8)
        _, _, vw, vh = self._rect_video()
        a = vw / vh if vh else 1.0            # proporción del video
        r = self._encuadre
        ancho, alto = (r / a, 1.0) if r < a else (1.0, a / r)
        return ((1 - ancho) / 2, (1 - alto) / 2, ancho, alto)

    def _rect_video(self):
        """Dónde se ve el video dentro de la pantalla (x, y, ancho, alto)."""
        w, h = self.tamano()
        a = self._aspecto
        if not a and self._src is not None:
            a = self._src.size[0] / self._src.size[1]
        if not a:
            return 0, 0, w, h
        vw, vh = (w, w / a) if w / h < a else (h * a, h)
        return (w - vw) / 2, (h - vh) / 2, vw, vh

    def _rect_encuadre(self):
        """El recorte en coordenadas de la pantalla (x, y, ancho, alto)."""
        x0, y0, vw, vh = self._rect_video()
        X, Y, W_, H_ = self._rect
        return x0 + X * vw, y0 + Y * vh, W_ * vw, H_ * vh

    def _zona(self, x, y):
        """Qué parte del recorte está bajo el mouse: esquina ('nw'…), lado ('n'…), 'mover' o None."""
        if not self._encuadre or not self._rect or self._eligiendo:
            return None
        cx, cy, cw, ch = self._rect_encuadre()
        t = 10
        if not (cx - t <= x <= cx + cw + t and cy - t <= y <= cy + ch + t):
            return None
        v = "n" if abs(y - cy) <= t else ("s" if abs(y - (cy + ch)) <= t else "")
        h = "w" if abs(x - cx) <= t else ("e" if abs(x - (cx + cw)) <= t else "")
        if v and h:
            return v + h
        if self._encuadre == "libre" and (v or h):
            return v or h
        if cx <= x <= cx + cw and cy <= y <= cy + ch:
            return "mover"
        return None

    def _nuevo_rect(self, r0, zona, dx, dy, min_w, min_h):
        X, Y, W_, H_ = r0
        if zona == "mover":
            return (min(max(X + dx, 0.0), 1 - W_), min(max(Y + dy, 0.0), 1 - H_), W_, H_)
        x1, y1, x2, y2 = X, Y, X + W_, Y + H_
        if self._encuadre == "libre":
            if "w" in zona:
                x1 = min(max(0.0, x1 + dx), x2 - min_w)
            if "e" in zona:
                x2 = max(min(1.0, x2 + dx), x1 + min_w)
            if "n" in zona:
                y1 = min(max(0.0, y1 + dy), y2 - min_h)
            if "s" in zona:
                y2 = max(min(1.0, y2 + dy), y1 + min_h)
            return (x1, y1, x2 - x1, y2 - y1)
        # Relación fija: la esquina opuesta queda quieta y se conserva la proporción
        k = H_ / W_
        ancla_x = x2 if "w" in zona else x1
        ancla_y = y2 if "n" in zona else y1
        ancho = (x2 - x1) + (-dx if "w" in zona else dx)
        alto = (y2 - y1) + (-dy if "n" in zona else dy)
        nuevo = max(ancho, alto / k)
        libre_x = ancla_x if "w" in zona else 1 - ancla_x
        libre_y = ancla_y if "n" in zona else 1 - ancla_y
        nuevo = min(max(nuevo, min_w, min_h / k), libre_x, libre_y / k)
        alto = nuevo * k
        return (ancla_x - nuevo if "w" in zona else ancla_x,
                ancla_y - alto if "n" in zona else ancla_y, nuevo, alto)

    def _dibujar_esquinas(self, x, y, w, h):
        """Redondea las esquinas del video tapándolas con máscaras (sirve también al reproducir)."""
        r = self.RADIO_VIDEO
        if r <= 0:                             # sin redondeado
            return
        if not self._esquinas:
            base = esquina_redondeada(r, self._fondo)
            self._esquinas = [ImageTk.PhotoImage(base.rotate(a)) for a in (0, 270, 90, 180)]
        for img, (ex, ey) in zip(self._esquinas, ((x, y), (x + w - r, y), (x, y + h - r),
                                                  (x + w - r, y + h - r))):
            self.create_image(ex, ey, image=img, anchor="nw", tags="esquinas")

    def _dibujar_encuadre(self):
        self.delete("encuadre")
        if not self._encuadre or not self._rect or (self._src is None and not self._aspecto):
            return
        x0, y0, vw, vh = self._rect_video()
        cx, cy, cw, ch = self._rect_encuadre()
        if cw < 4 or ch < 4:                  # la pantalla todavía no tiene tamaño
            return
        iw, ih = max(1, round(vw)), max(1, round(vh))
        velo = Image.new("RGBA", (iw, ih), (0, 0, 0, 175))
        ImageDraw.Draw(velo).rectangle((round(cx - x0), round(cy - y0),
                                        round(cx - x0 + cw) - 1, round(cy - y0 + ch) - 1),
                                       fill=(0, 0, 0, 0))
        self._ph_encuadre = ImageTk.PhotoImage(velo)
        self.create_image(round(x0), round(y0), image=self._ph_encuadre, anchor="nw", tags="encuadre")
        # El marco se dibuja hacia adentro: si el recorte toca el borde de la pantalla no se corta
        w, h = self.tamano()
        self.create_rectangle(max(cx, 0) + 1, max(cy, 0) + 1,
                              min(cx + cw, w) - 2, min(cy + ch, h) - 2,
                              outline=tema.SEL, width=2, tags="encuadre")
        # Manijas: esquinas siempre; en modo libre también en el medio de cada lado
        m = 5
        puntos = [(cx, cy), (cx + cw, cy), (cx, cy + ch), (cx + cw, cy + ch)]
        if self._encuadre == "libre":
            puntos += [(cx + cw / 2, cy), (cx + cw / 2, cy + ch), (cx, cy + ch / 2), (cx + cw, cy + ch / 2)]
        for px, py in puntos:
            px, py = min(max(px, m), w - m), min(max(py, m), h - m)
            self.create_rectangle(px - m, py - m, px + m, py + m, fill=tema.SEL, outline="",
                                  tags="encuadre")
        for k in (1, 2):                      # guías de tercios, muy suaves
            self.create_line(cx + cw * k / 3, cy, cx + cw * k / 3, cy + ch, fill=tema.SEL_GUIA,
                             tags="encuadre")
            self.create_line(cx, cy + ch * k / 3, cx + cw, cy + ch * k / 3, fill=tema.SEL_GUIA,
                             tags="encuadre")
        self.tag_raise("esquinas")
        self.tag_raise("icono")

    def _presionar(self, e):
        if self._eligiendo:
            self._caja_eleg = (e.x, e.y, e.x, e.y)
            self._press = None
            return
        self._press = (e.x, e.y, self._rect, self._zona(e.x, e.y))
        self._arrastrando = False

    def _arrastrar(self, e):
        if self._eligiendo:
            if self._caja_eleg:
                self._caja_eleg = self._caja_eleg[:2] + (e.x, e.y)
                self._dibujar_eleccion()
            return
        if not self._press:
            return
        px, py, r0, zona = self._press
        if not zona or not r0:
            return
        dx, dy = e.x - px, e.y - py
        if not self._arrastrando and abs(dx) + abs(dy) < 4:
            return                            # todavía es un clic, no un arrastre
        self._arrastrando = True
        _, _, vw, vh = self._rect_video()
        if vw < 4 or vh < 4:
            return
        minimo = 40 * _escala(self)
        self._rect = self._nuevo_rect(r0, zona, dx / vw, dy / vh, min(1.0, minimo / vw),
                                      min(1.0, minimo / vh))
        self._dibujar_encuadre()
        self._avisar()

    def _soltar(self, e):
        if self._eligiendo:
            if self._caja_eleg:
                self._terminar_eleccion(e)
            return
        if self._press and not self._arrastrando:
            self._click(e)
        movido = self._arrastrando and self._press and self._press[3]
        self._press = None
        self._arrastrando = False
        if movido and self._al_soltar_encuadre:
            self._al_soltar_encuadre(self._rect)

    def reproduciendo(self, activo):
        self._reproduciendo = activo
        self._ver_pausa = False
        if activo:
            self._play = False
        self._dibujar_icono()
        self._cursor()

    def _mouse(self, e):
        if not self._press:
            self._cursor(self._zona(e.x, e.y))
        if not self._reproduciendo:
            return
        if not self._ver_pausa:
            self._ver_pausa = True
            self._dibujar_icono()
        if self._pausa_job:
            self.after_cancel(self._pausa_job)
        self._pausa_job = self.after(1400, self._ocultar_pausa)

    def _ocultar_pausa(self):
        self._pausa_job = None
        if self._ver_pausa:
            self._ver_pausa = False
            self._dibujar_icono()

    def _icono(self, tipo):
        w, h = self.tamano()
        diametro = max(48, min(84, round(min(w, h) * 0.17)))
        clave = (tipo, diametro)
        if clave not in self._iconos:
            self._iconos[clave] = ImageTk.PhotoImage(icono_reproductor(tipo, diametro))
        return self._iconos[clave]

    def refrescar(self):
        """Redibuja todo (por ejemplo, al cambiar el color de acento)."""
        self._dibujar()

    def _dibujar_icono(self):
        """El ícono es un elemento aparte, encima del video: no obliga a redibujar el fotograma."""
        self.delete("icono")
        if self._cargando or self._mensaje or self._eligiendo:
            return
        tipo = "pausa" if self._reproduciendo and self._ver_pausa else ("play" if self._play else None)
        if tipo:
            w, h = self.tamano()
            self.create_image(w // 2, h // 2, image=self._icono(tipo), tags="icono")

    def _click(self, _e):
        if self._al_click and not self._cargando and not self._mensaje:
            self._al_click()

    def cargando(self, activo, texto=""):
        """Animación de carga (anillo que gira) sobre la pantalla, con un texto chico opcional."""
        if activo and not self._cargando:
            self._cargando = True
            self._carga_txt = texto
            self._t0 = time.perf_counter()
            self._dibujar()
            self._animar()
        elif not activo and self._cargando:
            self._cargando = False
            if self._carga_job:
                self.after_cancel(self._carga_job)
                self._carga_job = None
            self._dibujar()
        elif activo and texto != self._carga_txt:
            self._carga_txt = texto
            self.itemconfigure("carga_txt", text=texto)

    def _animar(self):
        if not self._cargando:
            return
        t = time.perf_counter() - self._t0
        # El arco gira y a la vez se estira y se encoge, como los indicadores de Material
        extension = 40 + 220 * (0.5 - 0.5 * math.cos(t * 2.6))
        self._pintar_spinner((t * 300) % 360, extension)
        self._carga_job = self.after(16, self._animar)

    def _pintar_spinner(self, inicio, extension):
        s = _escala(self)
        tam = round(68 * s)
        self._ph_spin = ImageTk.PhotoImage(anillo_carga(tam, 21 * s, 3 * s, inicio, extension,
                                                        BORDER, tema.SEL))
        self.itemconfigure("spin", image=self._ph_spin)

    def tamano(self):
        return max(2, self.winfo_width()), max(2, self.winfo_height())

    def mostrar_frame(self, img):
        """Rápido: para reproducción (la imagen ya viene al tamaño justo)."""
        self._src = img
        if self._photo is not None and (self._photo.width(), self._photo.height()) == img.size \
                and not self._mensaje and not self._cargando:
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
        else:
            self._photo = None
        self._dibujar_encuadre()
        if self._mensaje:
            self.create_rectangle(0, h // 2 - 22, w, h // 2 + 22, fill="#000000", outline="",
                                  stipple="gray50" if self._src is not None else "")
            self.create_text(w // 2, h // 2, text=self._mensaje, fill=TEXT,
                             font=(FUENTE, 11))
        self._dibujar_esquinas(0, 0, w, h)       # la pantalla entera tiene esquinas redondeadas
        self._dibujar_icono()
        self._dibujar_eleccion()
        if self._cargando:
            cx, cy, r = w // 2, h // 2, 20
            self.create_image(cx, cy, anchor="center", tags="spin")
            t = time.perf_counter() - self._t0
            self._pintar_spinner((t * 300) % 360, 40 + 220 * (0.5 - 0.5 * math.cos(t * 2.6)))
            self.create_text(cx, cy + r + 26, text=self._carga_txt, fill=MUTED,
                             font=(FUENTE, 10), tags="carga_txt")


# ──────────────────────────────────────────────────────────────────────────
# Select: desplegable propio (el menú nativo de Windows no se abría en algunos equipos)
# ──────────────────────────────────────────────────────────────────────────

def anillo_carga(tam, radio, grosor, inicio, extension, pista, color):
    """Indicador de carga suave (RGBA): disco oscuro, anillo de fondo y arco de puntas redondas.
    `inicio` y `extension` en grados, en sentido horario desde las 3."""
    k = 4
    T, R, G = tam * k, radio * k, grosor * k
    img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = T / 2
    d.ellipse((0, 0, T - 1, T - 1), fill=(0, 0, 0, 215))
    caja = (c - R, c - R, c + R, c + R)
    d.ellipse(caja, outline=pista, width=round(G))
    d.arc(caja, inicio, inicio + extension, fill=color, width=round(G))
    for ang in (inicio, inicio + extension):              # puntas redondeadas
        a = math.radians(ang)
        px, py = c + (R - G / 2) * math.cos(a), c + (R - G / 2) * math.sin(a)
        d.ellipse((px - G / 2, py - G / 2, px + G / 2, py + G / 2), fill=color)
    return img.resize((tam, tam), Image.LANCZOS)


def caja_redondeada(ancho, alto, radio, relleno, borde, flecha=None):
    """Rectángulo redondeado con borde de 1 px, dibujado a 4× y reducido (sin cortes en las esquinas).
    `flecha` = (centro_x, centro_y, tamaño, color, hacia_arriba): chevron de trazo redondeado."""
    k = 4
    img = Image.new("RGBA", (ancho * k, alto * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, ancho * k - 1, alto * k - 1), radius=radio * k,
                        fill=relleno, outline=borde, width=k)
    if flecha:
        cx, cy, t, color, arriba = flecha
        cx, cy, t = cx * k, cy * k, t * k
        sentido = -1 if arriba else 1
        puntos = [(cx - t, cy - sentido * t / 2), (cx, cy + sentido * t / 2), (cx + t, cy - sentido * t / 2)]
        grosor = max(k, round(t * 0.32))
        d.line(puntos, fill=color, width=grosor, joint="curve")
        for px, py in (puntos[0], puntos[2]):          # puntas redondeadas
            d.ellipse((px - grosor / 2, py - grosor / 2, px + grosor / 2, py + grosor / 2), fill=color)
    return img.resize((ancho, alto), Image.LANCZOS)


class Select(ctk.CTkFrame):
    """Caja con borde que muestra el valor elegido; al hacer clic abre una lista flotante.
    Compatible con lo que usa la app: get(), set(), configure(values=…, state=…).
    La caja se dibuja como imagen: el borde de 1 px de CustomTkinter se corta en las esquinas."""

    def __init__(self, master, valores, valor, comando=None, alto=38, ancho=140, fuente=None,
                 tam_lista=11):
        super().__init__(master, fg_color="transparent", border_width=0, corner_radius=0,
                         height=alto, width=ancho)
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._valores = list(valores)
        self._valor = valor
        self._comando = comando
        self._habilitado = True
        self._hover = False
        self._lista = None
        self._cerrado_en = 0.0
        self._tam_lista = tam_lista
        self._radio = 10 if alto > 32 else 8
        self._fuente = fuente
        self._foto = None
        fondo = self._apply_appearance_mode(self._bg_color)
        self._lienzo = tk.Canvas(self, bg=fondo, highlightthickness=0, bd=0, cursor="hand2")
        self._lienzo.grid(row=0, column=0, sticky="nsew")
        self._lienzo.bind("<Configure>", lambda _e: self._pintar())
        self._lienzo.bind("<Button-1>", self._alternar)
        self._lienzo.bind("<Enter>", lambda _e: self._resaltar(True))
        self._lienzo.bind("<Leave>", lambda _e: self._resaltar(False))
        self.marco = self          # compatibilidad: m.marco.grid(…)

    def _fuente_tk(self, tam=None):
        s = _escala(self)
        if self._fuente is not None:
            familia, base = self._fuente.cget("family"), abs(int(self._fuente.cget("size")))
        else:
            familia, base = FUENTE, 13
        return (familia, -round((tam or base) * s))

    def _pintar(self):
        c = self._lienzo
        w, h = c.winfo_width(), c.winfo_height()
        if w < 8 or h < 8:
            return
        s = _escala(self)
        abierto = self._lista is not None
        activo = self._habilitado and (self._hover or abierto)
        borde = tema.SEL if abierto else (CONTROL_BORDER_HOVER if activo else CONTROL_BORDER)
        if not self._habilitado:
            color_flecha = FAINT
        elif abierto:
            color_flecha = tema.SEL
        else:
            color_flecha = TEXT if activo else MUTED
        flecha = (w - 16 * s, h / 2, 4.2 * s, color_flecha, abierto)   # mira arriba con la lista abierta
        self._foto = ImageTk.PhotoImage(caja_redondeada(
            w, h, round(self._radio * s), CONTROL_HOVER if activo else CONTROL, borde, flecha))
        c.delete("all")
        c.create_image(0, 0, image=self._foto, anchor="nw")
        c.create_text(round(12 * s), h / 2, text=self._valor, anchor="w", font=self._fuente_tk(),
                      fill=TEXT if self._habilitado else FAINT)

    # API
    def get(self):
        return self._valor

    def set(self, valor):
        self._valor = valor
        self._pintar()

    def configure(self, require_redraw=False, **kw):
        if "values" in kw:
            self._valores = list(kw.pop("values"))
        if "state" in kw:
            self._habilitado = kw.pop("state") != "disabled"
            self._lienzo.configure(cursor="hand2" if self._habilitado else "")
            self._pintar()
        if kw or require_redraw:
            super().configure(require_redraw=require_redraw, **kw)

    def _resaltar(self, activo):
        self._hover = activo
        self._pintar()

    # Lista flotante
    def _alternar(self, _e=None):
        if self._lista is not None:
            self._cerrar()
        elif self._habilitado and time.perf_counter() - self._cerrado_en > 0.25:
            self._abrir()
        return "break"

    def _abrir(self):
        top = tk.Toplevel(self)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg=BORDER)
        caja = tk.Frame(top, bg=SURFACE, bd=0, highlightthickness=0)
        caja.pack(fill="both", expand=True, padx=1, pady=1)
        fuente = (FUENTE, self._tam_lista)
        for v in self._valores:
            elegido = v == self._valor
            fila = tk.Label(caja, text=("✓  " if elegido else "     ") + v, font=fuente, anchor="w",
                            bg=tema.SEL_SUAVE if elegido else SURFACE,
                            fg=tema.SEL if elegido else TEXT, padx=10, pady=6,
                            cursor="hand2")
            fila.pack(fill="x")
            fondo = fila.cget("bg")
            fila.bind("<Enter>", lambda _e, f=fila: f.configure(bg=BORDER))
            fila.bind("<Leave>", lambda _e, f=fila, c=fondo: f.configure(bg=c))
            fila.bind("<ButtonRelease-1>", lambda _e, val=v: self._elegir(val))
        top.update_idletasks()
        ancho = max(self.winfo_width(), top.winfo_reqwidth())
        alto = top.winfo_reqheight()
        x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + 4
        if y + alto > self.winfo_screenheight() - 48:      # no entra abajo: se abre arriba
            y = self.winfo_rooty() - alto - 4
        top.geometry(f"{ancho}x{alto}+{x}+{y}")
        top.bind("<Escape>", lambda _e: self._cerrar())
        top.bind("<FocusOut>", lambda _e: self.after(10, self._cerrar_si_sin_foco))
        top.focus_force()
        self._lista = top
        self._pintar()

    def _cerrar_si_sin_foco(self):
        """Se cierra al hacer clic afuera (la lista pierde el foco)."""
        if self._lista is None:
            return
        try:
            foco = self.focus_get()
        except (KeyError, tk.TclError):
            foco = None
        if foco is None or not str(foco).startswith(str(self._lista)):
            self._cerrar()

    def _cerrar(self):
        if self._lista is not None:
            self._lista.destroy()
            self._lista = None
            self._cerrado_en = time.perf_counter()
            self._pintar()

    def _elegir(self, valor):
        self._cerrar()
        if valor != self._valor:
            self.set(valor)
            if self._comando:
                self._comando(valor)


# ──────────────────────────────────────────────────────────────────────────
# Esqueleto: barras grises que «respiran» mientras se carga un texto
# ──────────────────────────────────────────────────────────────────────────

def _mezclar(c1, c2, f):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(a, b))


class Esqueleto(tk.Canvas):
    """Simula líneas de texto mientras carga. `lineas`: (fracción del ancho, grosor, espacio arriba)."""

    COLOR_A, COLOR_B = "#232328", "#33333a"

    def __init__(self, master, bg, lineas):
        s = _escala(master)
        self._lineas = [(f, round(g * s), round(e * s)) for f, g, e in lineas]
        alto = sum(g + e for _, g, e in self._lineas)
        super().__init__(master, bg=bg, highlightthickness=0, height=alto)
        self._job = None
        self._t0 = 0.0
        self.bind("<Configure>", lambda _e: self._dibujar())

    def _dibujar(self):
        self.delete("all")
        w = self.winfo_width()
        y = 0
        for frac, grosor, espacio in self._lineas:
            y += espacio
            r = grosor / 2
            self.create_line(r, y + r, max(r + 1, w * frac - r), y + r, width=grosor,
                             capstyle="round", fill=self.COLOR_A, tags="barra")
            y += grosor

    def iniciar(self):
        if self._job is None:
            self._t0 = time.perf_counter()
            self._animar()

    def detener(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _animar(self):
        f = 0.5 - 0.5 * math.cos((time.perf_counter() - self._t0) * 3.5)
        self.itemconfigure("barra", fill=_mezclar(self.COLOR_A, self.COLOR_B, f))
        self._job = self.after(33, self._animar)


# ──────────────────────────────────────────────────────────────────────────
# Línea de tiempo con tira de fotogramas y manijas de recorte
#
# Los elementos del canvas se crean una sola vez y después sólo se mueven:
# mover el cabezal (60 veces por segundo al reproducir) cuesta dos coords().
# ──────────────────────────────────────────────────────────────────────────

class LineaDeTiempo(tk.Canvas):
    def __init__(self, master, al_cambiar, al_mover_cabezal):
        s = _escala(master)
        self.s = s
        self.PAD, self.TOP, self.STRIP_H = round(16 * s), round(20 * s), round(38 * s)
        self.MANIJA, self.AGARRE = round(11 * s), round(12 * s)
        super().__init__(master, bg=SURFACE, highlightthickness=0, height=round(96 * s))
        self.al_cambiar = al_cambiar                # (ini, fin, cual) mientras se arrastra
        self.al_mover_cabezal = al_mover_cabezal    # (t, soltado)
        self.dur = None
        self.ini = 0.0
        self.fin = 0.0
        self.cabezal = 0.0
        self.tira = None                  # PIL con los fotogramas
        self._base = None                 # tira escalada al ancho actual
        self._ancho_tira = None
        self._recorte = None              # (a, b) del tramo brillante ya dibujado
        self._ph_oscura = self._ph_brillante = None
        self._arrastre = None
        self.fija = None                  # duración fijada (s): la selección solo se desplaza
        self._mov = None                  # (t al presionar, ini al presionar, se movió)
        self.v0 = self.v1 = 0.0           # tramo visible (zoom): de v0 a v1 segundos
        self.al_zoom = None               # fn(zoom) para mostrar el nivel afuera
        self._clave_base = None
        self._seg = ([], [])              # (tramos seguidos [(t0, t1)], puntos a mano [t])
        self._crear_items()
        self.bind("<Configure>", lambda _e: self._layout(forzar=True))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._mover)
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<Motion>", self._hover)
        # Zoom: rueda = acercar/alejar donde está el mouse; Shift + rueda = desplazarse
        self.bind("<MouseWheel>", self._rueda)
        self.bind("<Shift-MouseWheel>", lambda e: self._desplazar_rueda(e))

    def _crear_items(self):
        s = self.s
        c = self.create_rectangle
        self.i_vacio = c(0, 0, 0, 0, fill=SURFACE_2, outline="", tags="vacio")
        self.i_vacio_txt = self.create_text(0, 0, fill=FAINT, font=(FUENTE, 10), tags="vacio",
                                            text="La línea de tiempo aparece cuando el editor está listo")
        self.i_fondo = c(0, 0, 0, 0, fill="#111114", outline="", tags="ed")
        self.i_sel_fondo = c(0, 0, 0, 0, fill=SURFACE_2, outline="", tags="ed")
        self.i_oscura = self.create_image(0, 0, anchor="nw", tags="ed")
        self.i_brillante = self.create_image(0, 0, anchor="nw", tags="ed")
        self.i_marco = c(0, 0, 0, 0, width=max(2, round(3 * s)), tags="ed")
        self.i_manijas = [c(0, 0, 0, 0, tags="ed") for _ in range(2)]
        self.i_agarres = [self.create_line(0, 0, 0, 0, width=max(1, round(2 * s)),
                                           tags="ed") for _ in range(6)]
        self.i_dur = self.create_text(0, 0, font=(FUENTE, 9, "bold"), tags="ed")
        self.aplicar_acento()
        self.i_cab_linea = self.create_line(0, 0, 0, 0, fill="#ffffff", width=max(1, round(2 * s)),
                                            tags="ed")
        self.i_cab_punta = self.create_polygon(0, 0, 0, 0, 0, 0, fill="#ffffff", outline="", tags="ed")
        self.i_regla = [self.create_text(0, 0, fill=FAINT, font=(FUENTE, 9), tags="ed",
                                         anchor="w" if i == 0 else ("e" if i == 4 else "center"))
                        for i in range(5)]
        # Barra de desplazamiento del zoom (solo con zoom)
        self.i_barra = c(0, 0, 0, 0, fill=SURFACE_2, outline="", tags=("ed", "zoombar"))
        self.i_barra_vista = c(0, 0, 0, 0, fill=FAINT, outline="", tags=("ed", "zoombar", "vista"))
        self.tag_bind("vista", "<ButtonPress-1>", self._barra_press)

    # Coordenadas
    def _x0x1(self):
        return self.PAD, max(self.PAD + 10, self.winfo_width() - self.PAD)

    def _x(self, t):
        x0, x1 = self._x0x1()
        if not self.dur:
            return x0
        return x0 + (t - self.v0) / max(1e-6, self.v1 - self.v0) * (x1 - x0)

    def _t(self, x):
        x0, x1 = self._x0x1()
        if not self.dur:
            return 0.0
        return max(0.0, min(self.dur, self.v0 + (x - x0) / (x1 - x0) * (self.v1 - self.v0)))

    # Zoom
    @property
    def zoom(self):
        return self.dur / max(1e-6, self.v1 - self.v0) if self.dur else 1.0

    def set_vista(self, v0, v1):
        """Muestra el tramo [v0, v1] (se ajusta a la duración y a un mínimo de 2 s)."""
        if not self.dur:
            return
        largo = max(min(2.0, self.dur), min(self.dur, v1 - v0))
        v0 = max(0.0, min(v0, self.dur - largo))
        self.v0, self.v1 = v0, v0 + largo
        self._layout(forzar=True)

    def acercar(self, factor, centro=None):
        """factor > 1 acerca, < 1 aleja, None vuelve a ver todo. centro: segundo que queda fijo."""
        if not self.dur:
            return
        if factor is None:
            self.set_vista(0.0, self.dur)
            return
        if centro is None:
            centro = self.cabezal if self.v0 <= self.cabezal <= self.v1 else (self.v0 + self.v1) / 2
        f = (centro - self.v0) / max(1e-6, self.v1 - self.v0)
        largo = (self.v1 - self.v0) / factor
        self.set_vista(centro - f * largo, centro - f * largo + largo)

    def _rueda_frenada(self, e):
        """El trackpad del Mac manda decenas de eventos chicos por gesto: se toma uno cada 50 ms."""
        if not e.delta:
            return True
        if ES_MAC:
            ahora = time.perf_counter()
            if ahora - getattr(self, "_ult_rueda", 0.0) < 0.05:
                return True
            self._ult_rueda = ahora
        return False

    def _rueda(self, e):
        if self.dur and not self._rueda_frenada(e):
            self.acercar(1.25 if e.delta > 0 else 1 / 1.25, self._t(e.x))

    def _desplazar_rueda(self, e):
        if self.dur and self.zoom > 1.001 and not self._rueda_frenada(e):
            paso = (self.v1 - self.v0) * 0.15 * (-1 if e.delta > 0 else 1)
            self.set_vista(self.v0 + paso, self.v1 + paso)

    def _barra_press(self, e):
        self._arrastre = "barra"
        self._mov = (e.x, self.v0, True)
        return "break"

    def seguir(self, t):
        """Si t queda fuera del tramo visible (al reproducir), la vista lo acompaña."""
        if self.dur and self.zoom > 1.001 and not (self.v0 <= t <= self.v1):
            largo = self.v1 - self.v0
            self.set_vista(t - largo * 0.1, t + largo * 0.9)

    # API
    def configurar(self, dur, ini=None, fin=None):
        self.dur = dur
        self.ini = 0.0 if ini is None else ini
        self.fin = dur if fin is None else fin
        self.cabezal = self.ini
        self.v0, self.v1 = 0.0, dur
        self._layout(forzar=True)

    def set_tira(self, img):
        self.tira = img
        self._ancho_tira = None
        self._clave_base = None
        self._layout(forzar=True)

    def set_rango(self, ini, fin):
        self.ini, self.fin = ini, fin
        self._dibujar_rango()

    def set_cabezal(self, t):
        self.cabezal = t
        if self.dur and self.zoom > 1.001 and not (self.v0 <= t <= self.v1):
            self.seguir(t)
            return
        self._dibujar_cabezal()

    def set_seguimiento(self, tramos, manuales):
        """Marca debajo de la tira lo que sigue el encuadre: barritas en los tramos seguidos solos
        y rombos en los puntos puestos a mano."""
        self._seg = (list(tramos), list(manuales))
        self._dibujar_seg()

    def set_mensaje(self, texto):
        """Texto del estado vacío (antes de que haya duración)."""
        self.itemconfigure(self.i_vacio_txt, text=texto)

    def limpiar(self):
        self.dur = None
        self.tira = None
        self._base = None
        self._ancho_tira = None
        self._clave_base = None
        self.v0 = self.v1 = 0.0
        self._seg = ([], [])
        self._layout(forzar=True)

    # Dibujo
    def _layout(self, forzar=False):
        """Recalcula todo lo que depende del ancho, la duración o la tira."""
        w = self.winfo_width()
        x0, x1 = self._x0x1()
        y0, y1 = self.TOP, self.TOP + self.STRIP_H
        if not self.dur:
            self.itemconfigure("ed", state="hidden")
            self.itemconfigure("vacio", state="normal")
            self.coords(self.i_vacio, x0, y0, x1, y1)
            self.coords(self.i_vacio_txt, w // 2, (y0 + y1) // 2)
            return
        self.itemconfigure("vacio", state="hidden")
        self.itemconfigure("ed", state="normal")
        self.coords(self.i_fondo, x0, y0, x1, y1)

        if self.tira is not None:
            ancho = int(x1 - x0)
            clave = (ancho, round(self.v0, 3), round(self.v1, 3))
            if clave != self._clave_base:
                self._clave_base = clave
                self._ancho_tira = ancho
                W, H = self.tira.size
                a = self.v0 / self.dur * W
                b = max(a + 1, self.v1 / self.dur * W)
                tramo = self.tira if (a <= 0 and b >= W) else self.tira.crop((int(a), 0, int(b + 0.999), H))
                self._base = tramo.resize((max(1, ancho), self.STRIP_H), Image.BILINEAR)
                self._ph_oscura = ImageTk.PhotoImage(ImageEnhance.Brightness(self._base).enhance(0.28))
                self.itemconfigure(self.i_oscura, image=self._ph_oscura)
            self.coords(self.i_oscura, x0, y0)
            self.itemconfigure(self.i_sel_fondo, state="hidden")
        else:
            self._base = None
            self.itemconfigure(self.i_oscura, image="")
            self.itemconfigure(self.i_brillante, image="")
            self.itemconfigure(self.i_sel_fondo, state="normal")

        yt = y1 + round(19 * self.s)
        for i, item in enumerate(self.i_regla):
            t = self.v0 + (self.v1 - self.v0) * i / 4
            self.coords(item, self._x(t), yt)
            self.itemconfigure(item, text=fmt_tiempo(t))

        self._dibujar_zoom()
        if forzar:
            self._recorte = None
        self._dibujar_rango()
        self._dibujar_seg()
        self._dibujar_cabezal()

    def _dibujar_zoom(self):
        x0, x1 = self._x0x1()
        s = self.s
        z = self.zoom
        if self.al_zoom:
            self.al_zoom(z)
        # Barra: dónde está el tramo visible dentro del total
        yb = self.TOP + self.STRIP_H + round(30 * s)
        if z > 1.001:
            self.itemconfigure("zoombar", state="normal")
            self.coords(self.i_barra, x0, yb, x1, yb + 4 * s)
            a = x0 + self.v0 / self.dur * (x1 - x0)
            b = x0 + self.v1 / self.dur * (x1 - x0)
            self.coords(self.i_barra_vista, a, yb - 1 * s, max(a + 6 * s, b), yb + 5 * s)
        else:
            self.itemconfigure("zoombar", state="hidden")

    def aplicar_acento(self):
        """Recolorea la selección con el acento actual."""
        self.itemconfigure(self.i_marco, outline=tema.SEL)
        self.itemconfigure(self.i_dur, fill=tema.SEL)
        for m in self.i_manijas:
            self.itemconfigure(m, fill=tema.SEL, outline=tema.SEL)
        for g in self.i_agarres:
            self.itemconfigure(g, fill=tema.SEL_AGARRE)
        if hasattr(self, "_seg"):
            self._dibujar_seg()

    def _dibujar_rango(self):
        if not self.dur:
            return
        x0, x1 = self._x0x1()
        y0, y1 = self.TOP, self.TOP + self.STRIP_H
        xi_real, xf_real = self._x(self.ini), self._x(self.fin)
        xi, xf = max(x0, min(x1, xi_real)), max(x0, min(x1, xf_real))   # lo que se ve de la selección

        if self._base is not None:
            recorte = (int(xi - x0), int(xf - x0))
            if recorte != self._recorte:
                self._recorte = recorte
                a, b = recorte
                if b - a >= 1:
                    self._ph_brillante = ImageTk.PhotoImage(self._base.crop((a, 0, b, self.STRIP_H)))
                    self.itemconfigure(self.i_brillante, image=self._ph_brillante)
                    self.coords(self.i_brillante, x0 + a, y0)
                else:
                    self.itemconfigure(self.i_brillante, image="")
        else:
            self.coords(self.i_sel_fondo, xi, y0, xf, y1)

        self.coords(self.i_marco, xi, y0 - 2, xf, y1 + 2)
        ym = (y0 + y1) / 2
        d = 6 * self.s
        for k, (x, real, lado) in enumerate(((xi, xi_real, -1), (xf, xf_real, 1))):
            visible = x0 - 1 <= real <= x1 + 1           # con zoom, una punta puede quedar afuera
            estado = "normal" if visible else "hidden"
            self.itemconfigure(self.i_manijas[k], state=estado)
            for j in range(3):
                self.itemconfigure(self.i_agarres[k * 3 + j], state=estado)
            xa, xb = (x - self.MANIJA, x) if lado < 0 else (x, x + self.MANIJA)
            self.coords(self.i_manijas[k], xa, y0 - 3, xb, y1 + 3)
            cx = (xa + xb) / 2
            for j, dy in enumerate((-d, 0, d)):
                self.coords(self.i_agarres[k * 3 + j], cx - 2, ym + dy, cx + 2, ym + dy)
        self.itemconfigure(self.i_marco, state="normal" if xf - xi >= 1 else "hidden")
        self.coords(self.i_dur, (xi + xf) / 2, round(9 * self.s))
        texto = f"{self.fin - self.ini:.1f} s"
        self.itemconfigure(self.i_dur, text=texto + "  ·  fija" if self.fija else texto)

    def _dibujar_seg(self):
        self.delete("seg")
        tramos, manuales = self._seg
        if not self.dur or not (tramos or manuales):
            return
        s = self.s
        x0, x1 = self._x0x1()
        y = self.TOP + self.STRIP_H + round(7 * s)
        g = max(2, round(3 * s))
        for a, b in tramos:
            xa, xb = max(x0, self._x(a)), min(x1, self._x(b))
            if xb - xa >= 1:
                self.create_rectangle(xa, y, xb, y + g, fill=tema.SEL, outline="", tags="seg")
        r = max(3, round(4.5 * s))
        ym = y + g / 2
        for t in manuales:
            x = self._x(t)
            if x0 - r <= x <= x1 + r:
                self.create_polygon(x, ym - r, x + r, ym, x, ym + r, x - r, ym, fill="#ffffff",
                                    outline=tema.SEL, width=max(1, round(1.5 * s)), tags="seg")
        self.tag_raise(self.i_cab_linea)
        self.tag_raise(self.i_cab_punta)

    def _dibujar_cabezal(self):
        if not self.dur:
            return
        s = self.s
        y0, y1 = self.TOP, self.TOP + self.STRIP_H
        xp = self._x(self.cabezal)
        x0, x1 = self._x0x1()
        estado = "normal" if x0 - 1 <= xp <= x1 + 1 else "hidden"
        self.itemconfigure(self.i_cab_linea, state=estado)
        self.itemconfigure(self.i_cab_punta, state=estado)
        self.coords(self.i_cab_linea, xp, y0 - 8 * s, xp, y1 + 8 * s)
        self.coords(self.i_cab_punta, xp - 6 * s, y0 - 14 * s, xp + 6 * s, y0 - 14 * s, xp, y0 - 6 * s)

    # Interacción
    def _cerca(self, x):
        if not self.dur:
            return None
        xi, xf = self._x(self.ini), self._x(self.fin)
        x0, x1 = self._x0x1()
        di = abs(x - xi) if x0 - 1 <= xi <= x1 + 1 else 1e9
        df = abs(x - xf) if x0 - 1 <= xf <= x1 + 1 else 1e9
        if min(di, df) <= self.AGARRE:
            return "ini" if di < df or (di == df and x < xi) else "fin"
        return None

    def _en_seleccion(self, x):
        return self.dur and (self._cerca(x) or self._x(self.ini) <= x <= self._x(self.fin))

    def _hover(self, e):
        if self.fija and self._en_seleccion(e.x):
            cursor = "fleur"                  # duración fija: se arrastra la selección entera
        else:
            cursor = "sb_h_double_arrow" if self._cerca(e.x) else ("hand2" if self.dur else "")
        if self.cget("cursor") != cursor:
            self.configure(cursor=cursor)

    def _press(self, e):
        if not self.dur or self._arrastre == "barra":
            return
        if self.fija and self._en_seleccion(e.x):
            self._arrastre = "mover"
            self._mov = (e.x, self.ini, False)
            return
        self._arrastre = self._cerca(e.x) or "cabezal"
        self._mover(e)

    def _mover(self, e):
        if not self.dur or not self._arrastre:
            return
        t = round(self._t(e.x), 1)
        if self._arrastre == "barra":
            x_press, v00, _ = self._mov
            x0, x1 = self._x0x1()
            dv = (e.x - x_press) / (x1 - x0) * self.dur
            largo = self.v1 - self.v0
            self.set_vista(v00 + dv, v00 + dv + largo)
            return
        if self._arrastre == "mover":
            x_press, ini0, _ = self._mov
            x0, x1 = self._x0x1()
            dt = (e.x - x_press) / (x1 - x0) * (self.v1 - self.v0)   # en píxeles: no se frena en el borde
            largo = self.fin - self.ini
            ini = max(0.0, min(round(ini0 + dt, 1), self.dur - largo))
            if ini == self.ini:
                return
            self._mov = (x_press, ini0, True)
            self.ini, self.fin = ini, ini + largo
            self.cabezal = self.ini
            self._dibujar_rango()
            self.al_cambiar(self.ini, self.fin, "ini")
        elif self._arrastre == "ini":
            self.ini = max(0.0, min(t, self.fin - MIN_SELECCION))
            self.cabezal = self.ini
            self._dibujar_rango()
            self.al_cambiar(self.ini, self.fin, "ini")
        elif self._arrastre == "fin":
            self.fin = min(self.dur, max(t, self.ini + MIN_SELECCION))
            self.cabezal = self.fin
            self._dibujar_rango()
            self.al_cambiar(self.ini, self.fin, "fin")
        else:
            if t == self.cabezal:
                return
            self.cabezal = t
            self.al_mover_cabezal(t, False)
        self._dibujar_cabezal()

    def _soltar(self, _e):
        if self._arrastre == "barra":
            self._arrastre = None
            return
        if self._arrastre == "mover" and self._mov and not self._mov[2]:
            self.cabezal = round(self._t(self._mov[0]), 1)   # clic sin arrastrar: lleva el cabezal ahí
            self.al_mover_cabezal(self.cabezal, False)
            self._dibujar_cabezal()
        if self._arrastre:
            self.al_mover_cabezal(self.cabezal, True)
        self._arrastre = None


# ──────────────────────────────────────────────────────────────────────────
# Tooltip: cartelito que aparece al dejar el mouse quieto sobre un control
# ──────────────────────────────────────────────────────────────────────────

class Tooltip:
    """texto puede ser un str o una función que lo devuelve (se lee al mostrarlo)."""

    def __init__(self, widget, texto, espera=450, ancho=300):
        self.widget, self.texto, self.espera, self.ancho = widget, texto, espera, ancho
        self._job = None
        self._ventana = None
        widget.bind("<Enter>", self._programar, add="+")
        widget.bind("<Leave>", self._ocultar, add="+")
        widget.bind("<ButtonPress>", self._ocultar, add="+")

    def _programar(self, _e=None):
        self._cancelar()
        self._job = self.widget.after(self.espera, self._mostrar)

    def _cancelar(self):
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None

    def _mostrar(self):
        self._job = None
        texto = self.texto() if callable(self.texto) else self.texto
        if not texto or self._ventana:
            return
        s = _escala(self.widget)
        v = tk.Toplevel(self.widget)
        v.wm_overrideredirect(True)
        v.attributes("-topmost", True)
        v.configure(bg=CONTROL_BORDER)
        tk.Label(v, text=texto, justify="left", bg=SURFACE_2, fg=TEXT, font=(FUENTE, 10),
                 wraplength=round(self.ancho * s), padx=round(12 * s), pady=round(9 * s)).pack(padx=1, pady=1)
        v.update_idletasks()
        w = self.widget
        x = w.winfo_rootx() + w.winfo_width() - v.winfo_reqwidth()      # alineado a la derecha del botón
        x = max(0, x)
        y = w.winfo_rooty() + w.winfo_height() + round(6 * s)
        v.geometry(f"+{x}+{y}")
        self._ventana = v

    def _ocultar(self, _e=None):
        self._cancelar()
        if self._ventana:
            self._ventana.destroy()
            self._ventana = None


# Momento del último movimiento de rueda en una ScrollSuave: mientras se desplaza, lo que se
# resalta al pasar el mouse espera (si no, cada fila que pasa bajo el puntero se repinta entera)
ultimo_scroll = 0.0


def desplazando():
    return time.perf_counter() - ultimo_scroll < 0.15


def _repintar(widget):
    """Windows: marca para repintar el widget y todo lo que tiene adentro. Al desplazar una lista, Windows
    corre la imagen pero a veces no avisa que hay que redibujar la parte movida, y queda una franja
    con las filas viejas."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        RDW_INVALIDATE, RDW_ALLCHILDREN = 0x0001, 0x0080
        ctypes.windll.user32.RedrawWindow(widget.winfo_id(), None, None, RDW_INVALIDATE | RDW_ALLCHILDREN)
    except (ImportError, AttributeError, OSError, tk.TclError):
        pass

class ScrollSuave(ctk.CTkScrollableFrame):
    """CTkScrollableFrame que no deja las filas «arrastradas» al usar la rueda en Windows.

    Cada fila es una ventana aparte dentro del lienzo: al desplazarlo, Windows corre la imagen
    copiando lo que ya había en pantalla y cada fila se redibuja después. Con saltos grandes o
    pasos que se pisan quedan restos de las filas viejas. Acá la rueda fija un destino y la vista
    llega en pasos chicos, uno por cuadro, esperando que cada paso quede dibujado. La barra de
    scroll (que CustomTkinter redibuja entera en cada movimiento) se actualiza pocas veces."""

    _CUADRO_MS = 16
    _PASO_MAX = 48                     # píxeles por cuadro, como mucho

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pendiente = 0.0          # píxeles que faltan desplazar (+ abajo, - arriba)
        self._prog = None
        self._barra_args = None
        self._barra_prog = None
        if sys.platform.startswith("win"):
            self._parent_canvas.configure(yscrollcommand=self._barra_set)

    def _barra_set(self, *args):
        self._barra_args = args
        if self._barra_prog is None:
            self._barra_prog = self.after(100, self._barra_aplicar)

    def _barra_aplicar(self):
        self._barra_prog = None
        if self._barra_args and self.winfo_exists():
            self._scrollbar.set(*self._barra_args)

    def _mouse_wheel_all(self, event):
        if not sys.platform.startswith("win") or self._shift_pressed:
            return super()._mouse_wheel_all(event)
        if not self._check_if_valid_scroll(event.widget) or self._parent_canvas.yview() == (0.0, 1.0):
            return
        global ultimo_scroll
        ultimo_scroll = time.perf_counter()
        self._pendiente += -event.delta / 6               # 20 px por clic de la rueda, como antes
        if self._prog is None:
            self._prog = self.after(0, self._paso)

    def _paso(self):
        self._prog = None
        if not self.winfo_exists() or abs(self._pendiente) < 1:
            self._pendiente = 0.0
            return
        paso = max(-self._PASO_MAX, min(self._PASO_MAX, self._pendiente))
        self._pendiente -= paso
        lienzo = self._parent_canvas
        antes = lienzo.yview()
        lienzo.yview("scroll", int(paso), "units")
        if lienzo.yview() == antes:                        # llegó al borde
            self._pendiente = 0.0
            return
        _repintar(lienzo)
        try:
            # update() (no update_idletasks): procesa los avisos de «redibujá esto» de Windows y
            # dibuja; así la franja que quedó al descubierto está pintada antes del próximo paso
            self.update()
        except tk.TclError:
            return
        self._prog = self.after(1, self._paso)
