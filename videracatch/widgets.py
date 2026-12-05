"""Widgets propios: la pantalla del reproductor y la línea de tiempo del editor."""

import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageEnhance, ImageTk

from .theme import FAINT, SEL, SURFACE, SURFACE_2, TEXT
from .utils import fmt_tiempo

MIN_SELECCION = 0.5       # segundos


def _escala(widget):
    try:
        return ctk.ScalingTracker.get_widget_scaling(widget)
    except Exception:
        return 1.0


# ──────────────────────────────────────────────────────────────────────────
# Pantalla: muestra miniaturas y fotogramas
# ──────────────────────────────────────────────────────────────────────────

class Pantalla(tk.Canvas):
    def __init__(self, master, **kw):
        super().__init__(master, bg="#000000", highlightthickness=0, **kw)
        self._src = None          # imagen PIL a mostrar (se ajusta al tamaño)
        self._photo = None
        self._mensaje = ""
        self._tam = None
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
        else:
            self._photo = None
        if self._mensaje:
            self.create_rectangle(0, h // 2 - 22, w, h // 2 + 22, fill="#000000", outline="",
                                  stipple="gray50" if self._src is not None else "")
            self.create_text(w // 2, h // 2, text=self._mensaje, fill=TEXT,
                             font=("Segoe UI", 11))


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
        self.PAD, self.TOP, self.STRIP_H = round(16 * s), round(22 * s), round(54 * s)
        self.MANIJA, self.AGARRE = round(11 * s), round(12 * s)
        super().__init__(master, bg=SURFACE, highlightthickness=0, height=round(104 * s))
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
        self._crear_items()
        self.bind("<Configure>", lambda _e: self._layout(forzar=True))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._mover)
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<Motion>", self._hover)

    def _crear_items(self):
        s = self.s
        c = self.create_rectangle
        self.i_vacio = c(0, 0, 0, 0, fill=SURFACE_2, outline="", tags="vacio")
        self.i_vacio_txt = self.create_text(0, 0, fill=FAINT, font=("Segoe UI", 10), tags="vacio",
                                            text="La línea de tiempo aparece cuando el editor está listo")
        self.i_fondo = c(0, 0, 0, 0, fill="#111114", outline="", tags="ed")
        self.i_sel_fondo = c(0, 0, 0, 0, fill=SURFACE_2, outline="", tags="ed")
        self.i_oscura = self.create_image(0, 0, anchor="nw", tags="ed")
        self.i_brillante = self.create_image(0, 0, anchor="nw", tags="ed")
        self.i_marco = c(0, 0, 0, 0, outline=SEL, width=max(2, round(3 * s)), tags="ed")
        self.i_manijas = [c(0, 0, 0, 0, fill=SEL, outline=SEL, tags="ed") for _ in range(2)]
        self.i_agarres = [self.create_line(0, 0, 0, 0, fill="#3a3000", width=max(1, round(2 * s)),
                                           tags="ed") for _ in range(6)]
        self.i_dur = self.create_text(0, 0, fill=SEL, font=("Segoe UI", 9, "bold"), tags="ed")
        self.i_cab_linea = self.create_line(0, 0, 0, 0, fill="#ffffff", width=max(1, round(2 * s)),
                                            tags="ed")
        self.i_cab_punta = self.create_polygon(0, 0, 0, 0, 0, 0, fill="#ffffff", outline="", tags="ed")
        self.i_regla = [self.create_text(0, 0, fill=FAINT, font=("Segoe UI", 9), tags="ed",
                                         anchor="w" if i == 0 else ("e" if i == 4 else "center"))
                        for i in range(5)]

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
        self._layout(forzar=True)

    def set_tira(self, img):
        self.tira = img
        self._ancho_tira = None
        self._layout(forzar=True)

    def set_rango(self, ini, fin):
        self.ini, self.fin = ini, fin
        self._dibujar_rango()

    def set_cabezal(self, t):
        self.cabezal = t
        self._dibujar_cabezal()

    def limpiar(self):
        self.dur = None
        self.tira = None
        self._base = None
        self._ancho_tira = None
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
            if ancho != self._ancho_tira:
                self._ancho_tira = ancho
                self._base = self.tira.resize((ancho, self.STRIP_H), Image.BILINEAR)
                self._ph_oscura = ImageTk.PhotoImage(ImageEnhance.Brightness(self._base).enhance(0.28))
                self.itemconfigure(self.i_oscura, image=self._ph_oscura)
            self.coords(self.i_oscura, x0, y0)
            self.itemconfigure(self.i_sel_fondo, state="hidden")
        else:
            self._base = None
            self.itemconfigure(self.i_oscura, image="")
            self.itemconfigure(self.i_brillante, image="")

        yt = y1 + round(18 * self.s)
        for i, item in enumerate(self.i_regla):
            t = self.dur * i / 4
            self.coords(item, self._x(t), yt)
            self.itemconfigure(item, text=fmt_tiempo(t))

        if forzar:
            self._recorte = None
        self._dibujar_rango()
        self._dibujar_cabezal()

    def _dibujar_rango(self):
        if not self.dur:
            return
        x0, _ = self._x0x1()
        y0, y1 = self.TOP, self.TOP + self.STRIP_H
        xi, xf = self._x(self.ini), self._x(self.fin)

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
        for k, (x, lado) in enumerate(((xi, -1), (xf, 1))):
            xa, xb = (x - self.MANIJA, x) if lado < 0 else (x, x + self.MANIJA)
            self.coords(self.i_manijas[k], xa, y0 - 3, xb, y1 + 3)
            cx = (xa + xb) / 2
            for j, dy in enumerate((-d, 0, d)):
                self.coords(self.i_agarres[k * 3 + j], cx - 2, ym + dy, cx + 2, ym + dy)
        self.coords(self.i_dur, (xi + xf) / 2, round(9 * self.s))
        self.itemconfigure(self.i_dur, text=f"{self.fin - self.ini:.1f} s")

    def _dibujar_cabezal(self):
        if not self.dur:
            return
        s = self.s
        y0, y1 = self.TOP, self.TOP + self.STRIP_H
        xp = self._x(self.cabezal)
        self.coords(self.i_cab_linea, xp, y0 - 8 * s, xp, y1 + 8 * s)
        self.coords(self.i_cab_punta, xp - 6 * s, y0 - 14 * s, xp + 6 * s, y0 - 14 * s, xp, y0 - 6 * s)

    # Interacción
    def _cerca(self, x):
        if not self.dur:
            return None
        xi, xf = self._x(self.ini), self._x(self.fin)
        di, df = abs(x - xi), abs(x - xf)
        if min(di, df) <= self.AGARRE:
            return "ini" if di < df or (di == df and x < xi) else "fin"
        return None

    def _hover(self, e):
        cursor = "sb_h_double_arrow" if self._cerca(e.x) else ("hand2" if self.dur else "")
        if self.cget("cursor") != cursor:
            self.configure(cursor=cursor)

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
        if self._arrastre:
            self.al_mover_cabezal(self.cabezal, True)
        self._arrastre = None
