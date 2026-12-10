"""Recorte con seguimiento: el encuadre se mueve solo para seguir algo del video.

- `seguir()` analiza la copia liviana del editor (360p) con un tracker de OpenCV: VitTrack
  (red neuronal chica, rápida y precisa) o, si no está el modelo, CSRT/MIL. Se detiene en los
  cambios de plano y cuando pierde el objeto, y avisa dónde. Si lo marcado es una persona, un
  detector (NanoDet) la reencuentra por su ropa cuando algo la tapa o el tracker se confunde.
- `Recorrido` guarda la posición del encuadre en el tiempo: muestras automáticas (densas, ya
  suavizadas) y puntos puestos a mano, que corrigen el recorrido alrededor de ese momento.
- `escribir_comandos()` + `filtro_recorte_movil()` arman el filtro de ffmpeg que recorta cuadro
  a cuadro siguiendo el recorrido, a la calidad final.
"""

import bisect
import math
import os
import subprocess

from .config import NO_WINDOW, RES_DIR
from .plataforma import EXE

ANCHO_ANALISIS = 480          # px de ancho con que se analiza (sobra para seguir algo)
FPS_ANALISIS = 30             # como máximo; los videos de 24/25 fps se analizan a su ritmo
SUAVIDAD = 0.30               # segundos (sigma del suavizado del recorrido automático)
VENTANA_MANUAL = 0.5          # un punto a mano reemplaza el recorrido automático ± este tiempo
UMBRAL_CORTE = 0.35           # parecido de formas (0..1) por debajo del cual puede ser un cambio de plano
VUELVE_ANTES = 0.45           # si la imagen de antes vuelve a parecerse esto, no era un corte
TOMA_ESTABLE = 0.50           # la toma nueva tiene que mantenerse (si no, es un paneo rápido o algo que pasa)
MODELO_VIT = os.path.join(RES_DIR, "assets", "vittrack.onnx")
MODELO_DET = os.path.join(RES_DIR, "assets", "nanodet.onnx")
CONFIANZA_PERSONA = 0.35      # puntaje mínimo del detector para contar a alguien como persona
PARECIDO_PERSONA = 0.55       # parecido de ropa (histograma) para reconocer a la misma persona
CADA_DETECCION = 0.5          # s entre detecciones mientras se sigue bien (para tener la ropa al día)
DUDA_MAXIMA_PERSONA = 3.0     # con detector se espera más antes de darla por perdida
CADA_CORRECCION = 0.2         # s entre miradas del detector para enderezar al seguidor (personas)


# ── Trackers ──────────────────────────────────────────────────────────────

def _cv2():
    import cv2                 # import diferido: OpenCV pesa y solo hace falta al seguir
    return cv2


def disponible():
    try:
        _cv2()
        return True
    except ImportError:
        return False


def _nuevo_tracker():
    """(tracker, nombre). El mejor disponible: VitTrack > CSRT > MIL."""
    cv2 = _cv2()
    if os.path.isfile(MODELO_VIT) and hasattr(cv2, "TrackerVit"):
        p = cv2.TrackerVit_Params()
        p.net = MODELO_VIT
        return cv2.TrackerVit_create(p), "vit"
    if hasattr(cv2, "TrackerCSRT_create"):
        return cv2.TrackerCSRT_create(), "csrt"
    return cv2.TrackerMIL_create(), "mil"


# ── Lectura de cuadros con ffmpeg ─────────────────────────────────────────

def fps_de(ffmpeg, ruta):
    """fps del video (para analizar a su mismo ritmo, sin cuadros repetidos)."""
    ffprobe = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + EXE)
    if not os.path.isfile(ffprobe):
        ffprobe = "ffprobe"
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=avg_frame_rate", "-of", "default=nw=1:nk=1", ruta],
                           capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
        n, d = r.stdout.strip().split("/")
        fps = float(n) / float(d)
        return fps if 1 <= fps <= 240 else 30.0
    except (OSError, ValueError, ZeroDivisionError, subprocess.SubprocessError):
        return 30.0


def medidas(ffmpeg, ruta):
    """(ancho, alto, segundo en que empieza el video) del archivo."""
    ffprobe = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + EXE)
    if not os.path.isfile(ffprobe):
        ffprobe = "ffprobe"
    r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,start_time", "-of", "default=nw=1", ruta],
                       capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
    datos = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
    try:
        inicio = float(datos.get("start_time", 0))
    except ValueError:
        inicio = 0.0
    return int(datos["width"]), int(datos["height"]), inicio


def _leer(ffmpeg, ruta, t0, t1, fps, ancho, alto):
    """Genera (t, cuadro BGR) de t0 a t1, a `fps` cuadros por segundo y ancho×alto px."""
    import numpy as np
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t0):.3f}", "-i", ruta,
           "-t", f"{max(0.0, t1 - t0):.3f}", "-an", "-sn",
           "-vf", f"fps={fps:.6f},scale={ancho}:{alto}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                            bufsize=ancho * alto * 3 * 4)
    tam = ancho * alto * 3
    i = 0
    try:
        while True:
            datos = proc.stdout.read(tam)
            if len(datos) < tam:
                break
            yield t0 + i / fps, np.frombuffer(datos, np.uint8).reshape(alto, ancho, 3)
            i += 1
    finally:
        proc.kill()
        proc.stdout.close()
        proc.wait()


# ── Detector de personas ──────────────────────────────────────────────────

class _Detector:
    """NanoDet-Plus (OpenCV Zoo, Apache 2.0): encuentra personas en un cuadro. Sirve para
    reencontrar a quien se sigue cuando el tracker lo pierde (se tapa, gira, sale y vuelve),
    con más criterio que buscar la última imagen: mira solo personas y compara su ropa."""

    TAM = 416
    MEDIA = (103.53, 116.28, 123.675)
    DESVIO = (57.375, 57.12, 58.395)

    def __init__(self):
        import numpy as np
        cv2 = _cv2()
        try:                                                # sin avisos de OpenCV en la consola
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except AttributeError:
            pass
        self.np, self.cv2 = np, cv2
        self.net = cv2.dnn.readNet(MODELO_DET)
        self.salidas = self.net.getUnconnectedOutLayersNames()
        self.media = np.array(self.MEDIA, np.float32)
        self.desvio = np.array(self.DESVIO, np.float32)
        self.proyeccion = np.arange(8, dtype=np.float32)
        self._centros = {}

    def _centros_de(self, n):
        if n not in self._centros:
            lado = int(round(math.sqrt(n)))
            paso = self.TAM // lado
            xs, ys = self.np.meshgrid(self.np.arange(lado), self.np.arange(lado))
            c = self.np.column_stack((xs.ravel(), ys.ravel())).astype(self.np.float32) * paso + 0.5 * (paso - 1)
            self._centros[n] = (c, paso)
        return self._centros[n]

    def personas(self, cuadro):
        """[(x, y, ancho, alto, confianza)] en píxeles del cuadro."""
        np, cv2 = self.np, self.cv2
        alto, ancho = cuadro.shape[:2]
        f = self.TAM / max(ancho, alto)
        nw, nh = max(1, int(ancho * f)), max(1, int(alto * f))
        izq, arriba = (self.TAM - nw) // 2, (self.TAM - nh) // 2
        img = cv2.resize(cv2.cvtColor(cuadro, cv2.COLOR_BGR2RGB), (nw, nh), interpolation=cv2.INTER_AREA)
        img = cv2.copyMakeBorder(img, arriba, self.TAM - nh - arriba, izq, self.TAM - nw - izq,
                                 cv2.BORDER_CONSTANT, value=0)
        self.net.setInput(cv2.dnn.blobFromImage((img.astype(np.float32) - self.media) / self.desvio))
        outs = [o.reshape(o.shape[-2], o.shape[-1]) for o in self.net.forward(self.salidas)]
        clases = {o.shape[0]: o for o in outs if o.shape[1] == 80}
        cajas = {o.shape[0]: o for o in outs if o.shape[1] == 32}
        lista, puntajes = [], []
        for n, cls in clases.items():
            if n not in cajas:
                continue
            p = cls[:, 0]                                   # clase 0 de COCO: persona
            sel = p >= CONFIANZA_PERSONA
            if not sel.any():
                continue
            centros, paso = self._centros_de(n)
            d = cajas[n][sel].reshape(-1, 8)
            d = np.exp(d - d.max(axis=1, keepdims=True))
            d = (d / d.sum(axis=1, keepdims=True)) @ self.proyeccion
            d = d.reshape(-1, 4) * paso
            c = centros[sel]
            x1 = (c[:, 0] - d[:, 0] - izq) / f
            y1 = (c[:, 1] - d[:, 1] - arriba) / f
            x2 = (c[:, 0] + d[:, 2] - izq) / f
            y2 = (c[:, 1] + d[:, 3] - arriba) / f
            for a, b, c2, d2, s in zip(x1, y1, x2, y2, p[sel]):
                a, b = max(0.0, float(a)), max(0.0, float(b))
                c2, d2 = min(float(ancho), float(c2)), min(float(alto), float(d2))
                if c2 - a >= 4 and d2 - b >= 4:
                    lista.append([a, b, c2 - a, d2 - b])
                    puntajes.append(float(s))
        if not lista:
            return []
        idx = cv2.dnn.NMSBoxes(lista, puntajes, CONFIANZA_PERSONA, 0.5)
        return [(*lista[i], puntajes[i]) for i in np.array(idx).ravel()]


def _nuevo_detector():
    """El detector, o None si no está el modelo (el seguimiento anda igual, con menos ayuda)."""
    if not os.path.isfile(MODELO_DET):
        return None
    try:
        return _Detector()
    except Exception:                                       # modelo dañado / OpenCV sin dnn
        return None


def _iou(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return inter / max(1e-9, a[2] * a[3] + b[2] * b[3] - inter)


def _cubre(a, b):
    """Qué parte de `a` queda dentro de `b`."""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0) / max(1e-9, a[2] * a[3])


def _firma(cuadro, caja):
    """Histograma de color (tono/saturación) de una caja: la «ropa» de la persona."""
    cv2 = _cv2()
    img = _recorte(cuadro, caja)
    if img.size == 0:
        return None
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [18, 8], [0, 180, 0, 256])
    cv2.normalize(h, h)
    return h


def _parecido(f1, f2):
    if f1 is None or f2 is None:
        return 0.0
    return float(_cv2().compareHist(f1, f2, _cv2().HISTCMP_CORREL))


class _Persona:
    """La persona en la que está lo que marcó el usuario (puede ser la persona entera o solo
    la cara): se guarda dónde cae lo marcado dentro de la persona, para poder reponerlo."""

    def __init__(self, cuadro, marcado, personas):
        self.rel = self.caja = self.firma = None
        mejor = None
        for p in personas:
            caja = p[:4]
            a_m, a_p = marcado[2] * marcado[3], caja[2] * caja[3]
            if _cubre(marcado, caja) < 0.7 or a_m > 1.6 * a_p:
                continue
            v = _iou(marcado, caja) + 0.2 * _cubre(marcado, caja)
            if mejor is None or v > mejor[0]:
                mejor = (v, caja)
        if mejor:
            x, y, w, h = mejor[1]
            mx, my, mw, mh = marcado
            self.rel = ((mx - x) / w, (my - y) / h, mw / w, mh / h)
            self.caja = mejor[1]
            self.firma = _firma(cuadro, self.caja)

    def __bool__(self):
        return self.rel is not None

    def marcado_en(self, caja):
        """Lo marcado, puesto en otra caja de persona."""
        x, y, w, h = caja
        rx, ry, rw, rh = self.rel
        return (x + rx * w, y + ry * h, max(4.0, rw * w), max(4.0, rh * h))

    def persona_de(self, marcado):
        """La caja de persona que corresponde a lo marcado (la inversa)."""
        mx, my, mw, mh = marcado
        rx, ry, rw, rh = self.rel
        w, h = mw / rw, mh / rh
        return (mx - rx * w, my - ry * h, w, h)

    def actualizar(self, cuadro, personas, marcado):
        """Con lo seguido bien, refresca la caja y la ropa (cambia la luz, gira…)."""
        esperada = self.persona_de(marcado)
        mejor = max(personas, key=lambda p: _iou(esperada, p[:4]), default=None)
        if mejor and _iou(esperada, mejor[:4]) >= 0.5:
            self.caja = mejor[:4]
            nueva = _firma(cuadro, self.caja)
            if nueva is not None and self.firma is not None:
                self.firma = self.firma * 0.8 + nueva * 0.2
                _cv2().normalize(self.firma, self.firma)

    def buscar(self, cuadro, personas, ancho, radio=None, minimo=PARECIDO_PERSONA, escalas=(0.35, 2.8)):
        """La persona más parecida cerca de donde estaba (o en cualquier lado, con radio=inf).
        Devuelve lo marcado en ella o None. Si la encuentra, queda como la última caja vista."""
        x, y, w, h = self.caja
        cx, cy = x + w / 2, y + h / 2
        if radio is None:
            radio = max(3.0 * w, 0.3 * ancho)
        mejor = None
        for p in personas:
            caja = p[:4]
            escala = (caja[2] * caja[3]) / max(1.0, w * h)
            d = math.hypot(caja[0] + caja[2] / 2 - cx, caja[1] + caja[3] / 2 - cy)
            if not escalas[0] <= escala <= escalas[1] or d > radio:
                continue
            v = _parecido(self.firma, _firma(cuadro, caja))
            if v < minimo:
                continue
            if math.isfinite(radio):
                v -= 0.25 * d / radio                        # entre dos parecidas, la más cercana
            if mejor is None or v > mejor[0]:
                mejor = (v, caja)
        if not mejor:
            return None
        self.caja = mejor[1]
        return self.marcado_en(mejor[1])

    def corregir(self, cuadro, personas, marcado, ancho):
        """Mientras se la sigue: dónde está de verdad según el detector (cerca de la última vez
        que se la vio). None si no la ve. Así el seguidor no se queda «pegado» al fondo cuando la
        persona se achica, gira o se mueve rápido."""
        x, y, w, h = self.caja
        radio = max(1.5 * max(w, h), 0.12 * ancho)
        return self.buscar(cuadro, personas, ancho, radio=radio, minimo=PARECIDO_PERSONA,
                           escalas=(0.2, 5.0))


def _formas(cuadro):
    """Miniatura en gris normalizada (sin brillo ni contraste): solo las formas de la imagen.
    None si la imagen es lisa (negro, blanco, un fundido)."""
    import numpy as np
    cv2 = _cv2()
    g = cv2.cvtColor(cv2.resize(cuadro, (48, 27), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g.astype(np.float32), (3, 3), 0)
    desvio = float(g.std())
    if desvio < 3.0:
        return None
    return (g - g.mean()) / desvio


def _parecido_formas(a, b):
    """Correlación de las formas de dos imágenes: ~1 iguales, ~0 nada que ver."""
    if a is None or b is None:
        return 1.0 if a is None and b is None else 0.0
    return float((a * b).mean())


class _Cortes:
    """Cambios de plano. Mira las formas (no los colores ni la luz): un flash, una luz que cambia,
    un filtro de color o alguien que pasa por delante no son cortes. Un candidato se confirma recién
    con los 2 cuadros siguientes: no vuelve a aparecer nada de lo que se veía en el último segundo y
    la toma nueva se mantiene (así tampoco cuenta un paneo rápido o un cuadro borroso)."""

    MEMORIA = 30                       # cuadros recientes con los que se compara (~1 s)

    def __init__(self):
        self.recientes = []            # formas de los últimos cuadros
        self.candidato = None          # (t, marca, [formas desde el corte])

    def _vuelve(self, f):
        """¿Se parece a algo de lo que se veía antes del candidato?"""
        return any(_parecido_formas(r, f) >= VUELVE_ANTES for r in self.recientes)

    def ver(self, t, cuadro, marca=None):
        """Pasa el cuadro siguiente. Devuelve (t, marca) del corte cuando se confirma, o None.
        `marca` es lo que el que llama quiera recordar del momento del corte."""
        f = _formas(cuadro)
        confirmado = None
        if self.candidato is not None:
            t0, marca0, nuevos = self.candidato
            nuevos.append(f)
            if self._vuelve(f):
                self.recientes.extend(nuevos)               # era algo pasajero
                self.candidato = None
            elif len(nuevos) >= 3:
                self.candidato = None
                if all(_parecido_formas(x, y) >= TOMA_ESTABLE for x, y in zip(nuevos, nuevos[1:])):
                    confirmado = (t0, marca0)
                    self.recientes = []
                self.recientes.extend(nuevos)
        elif self.recientes and _parecido_formas(self.recientes[-1], f) < UMBRAL_CORTE and not self._vuelve(f):
            self.candidato = (t, marca, [f])
        else:
            self.recientes.append(f)
        del self.recientes[:-self.MEMORIA]
        return confirmado


# ── Seguimiento ───────────────────────────────────────────────────────────

def _caja_px(caja, ancho, alto):
    x, y, w, h = caja
    return (int(round(x * ancho)), int(round(y * alto)),
            max(4, int(round(w * ancho))), max(4, int(round(h * alto))))


# Cuándo dudar y cuándo darlo por perdido (VitTrack da ~0.4-0.9 cuando lo tiene; baja a
# 0.2-0.3 un instante con desenfoque, giros o algo que pasa por delante, y se recupera solo)
PUNTAJE_DUDA = 0.30           # por debajo, ese cuadro no cuenta (se rellena después)
PUNTAJE_VUELTA = 0.40         # para volver a confiar hacen falta unos cuadros por encima de esto
DUDA_PARA_BUSCAR = 0.35       # s dudando antes de intentar reencontrarlo
DUDA_MAXIMA = 1.5             # s seguidos dudando: se da por perdido
PARECIDO_MINIMO = 0.68        # correlación (en color) para reencontrarlo con la última imagen buena
TEXTURA_MINIMA = 12           # desvío de brillo: una imagen lisa se «parece» a cualquier cosa


def _recorte(img, caja):
    x, y, w, h = (int(round(v)) for v in caja)
    return img[max(0, y):y + h, max(0, x):x + w]


def _reencontrar(cuadro, plantilla, ultima, ancho, alto):
    """Busca la última imagen buena del objeto cerca de donde estaba (no en toda la imagen:
    así no salta a otra persona o a un reflejo). Devuelve la caja o None."""
    cv2 = _cv2()
    if plantilla.size == 0 or float(plantilla.std()) < TEXTURA_MINIMA:
        return None
    x, y, w, h = ultima
    cx, cy = x + w / 2, y + h / 2
    mejor = None
    for f in (1.0, 0.85, 1.18):
        pw, ph = max(8, int(w * f)), max(8, int(h * f))
        if pw >= ancho or ph >= alto:
            continue
        p = cv2.resize(plantilla, (pw, ph), interpolation=cv2.INTER_AREA)
        x0, y0 = int(max(0, cx - pw * 1.6)), int(max(0, cy - ph * 1.6))
        x1, y1 = int(min(ancho, cx + pw * 1.6)), int(min(alto, cy + ph * 1.6))
        zona = cuadro[y0:y1, x0:x1]
        if zona.shape[0] < ph or zona.shape[1] < pw:
            continue
        r = cv2.matchTemplate(zona, p, cv2.TM_CCOEFF_NORMED)
        _, valor, _, (mx, my) = cv2.minMaxLoc(r)
        if mejor is None or valor > mejor[0]:
            mejor = (valor, (x0 + mx, y0 + my, pw, ph))
    if mejor and mejor[0] >= PARECIDO_MINIMO:
        return mejor[1]
    return None


class _Luz:
    """Empareja el brillo y el contraste de cada cuadro con los del primero: si la cámara se
    oscurece, se prende una luz o cambia la exposición, el tracker sigue viendo lo mismo."""

    def __init__(self):
        self.ref = None

    def __call__(self, cuadro):
        import numpy as np
        m, d = cv2_media_desvio(cuadro)
        if self.ref is None:
            self.ref = (m, max(d, 1.0))
            return cuadro
        m0, d0 = self.ref
        if abs(m - m0) < 4 and abs(d - d0) / d0 < 0.08:
            return cuadro                                    # casi igual: no se toca
        k = d0 / max(d, 1.0)
        k = min(2.5, max(0.4, k))
        return np.clip((cuadro.astype(np.float32) - m) * k + m0, 0, 255).astype(np.uint8)


def cv2_media_desvio(cuadro):
    cv2 = _cv2()
    m, d = cv2.meanStdDev(cv2.cvtColor(cuadro, cv2.COLOR_BGR2GRAY))
    return float(m[0][0]), float(d[0][0])


def _seguir_tramo(cuadros, caja, ancho, alto, fps, cancelado, al_cuadro, detector=None):
    """Sigue `caja` (0..1, del primer cuadro) por los cuadros dados (en orden de seguimiento).
    Los cuadros dudosos no se usan (el recorrido pasa suave por encima); si la duda se alarga,
    intenta reencontrarlo cerca de donde estaba, y recién después de DUDA_MAXIMA lo da por perdido.
    Si lo marcado es una persona (o parte de una) y hay detector:
    - el detector la mira seguido y endereza al seguidor si se le despegó;
    - se la reencuentra entre las personas del cuadro por su ropa, y se la espera más tiempo.
    En un cambio de plano se detiene: la ropa no alcanza para reconocer a la misma persona en otra
    toma (otra luz, otro ángulo), y seguir a otra sería peor que parar.
    Devuelve (muestras [(t, cx, cy, ancho, alto)], motivo, t_motivo).
    motivo: 'fin', 'corte', 'perdido' o 'cancelado'."""
    tracker, nombre = None, ""
    cortes = _Cortes()
    muestras = []
    dudando = 0                                   # cuadros seguidos sin confiar
    seguros = 0                                   # cuadros seguidos buenos (para volver a confiar)
    areas = []                                    # áreas recientes buenas (para notar saltos)
    ultima = None                                 # última caja buena (px)
    plantilla, t_plantilla = None, None
    t_reencuentro = None                          # último intento que reinició el tracker
    persona = None                                # la persona marcada (si el detector la ve)
    luz = _Luz()
    t_deteccion = None
    buscar_desde = max(2, int(DUDA_PARA_BUSCAR * fps))
    maximo = max(4, int(DUDA_MAXIMA * fps))

    def reiniciar(cuadro, t, nueva):
        nonlocal tracker, nombre, ultima, areas, plantilla, t_plantilla, dudando, seguros
        nueva = tuple(int(round(v)) for v in nueva)
        tracker, nombre = _nuevo_tracker()
        tracker.init(cuadro, nueva)
        ultima = nueva
        areas = [nueva[2] * nueva[3]]
        plantilla, t_plantilla = _recorte(cuadro, nueva).copy(), t
        dudando = seguros = 0

    def muestra(t, b):
        bx, by, bw, bh = b
        muestras.append((t, (bx + bw / 2) / ancho, (by + bh / 2) / alto, bw / ancho, bh / alto))
        al_cuadro(t)

    for t, cuadro in cuadros:
        if cancelado is not None and cancelado.is_set():
            return muestras, "cancelado", t
        corte = cortes.ver(t, cuadro, len(muestras))
        if corte is not None and tracker is not None:
            return muestras[:corte[1]], "corte", corte[0]
        cuadro = luz(cuadro)
        if tracker is None:
            reiniciar(cuadro, t, _caja_px(caja, ancho, alto))
            if detector is not None:
                persona = _Persona(cuadro, ultima, detector.personas(cuadro)) or None
                t_deteccion = t
                if persona:
                    maximo = max(maximo, int(DUDA_MAXIMA_PERSONA * fps))
            muestras.append((t, caja[0] + caja[2] / 2, caja[1] + caja[3] / 2, caja[2], caja[3]))
            al_cuadro(t)
            continue
        ok, (bx, by, bw, bh) = tracker.update(cuadro)
        puntaje = tracker.getTrackingScore() if nombre == "vit" else (1.0 if ok else 0.0)
        # Persona: el detector la mira seguido y, si el seguidor se le despegó, lo endereza
        if persona and abs(t - t_deteccion) >= CADA_CORRECCION:
            t_deteccion = t
            personas = detector.personas(cuadro)
            vista = persona.corregir(cuadro, personas, ultima, ancho)
            if vista is not None:
                if _iou(vista, (bx, by, bw, bh)) < 0.5 or dudando:
                    reiniciar(cuadro, t, vista)
                else:
                    persona.actualizar(cuadro, personas, (bx, by, bw, bh))
                    ultima = (bx, by, bw, bh)
                    areas = (areas + [bw * bh])[-int(fps):]
                    dudando = seguros = 0
                muestra(t, ultima)
                continue
        # Saltos raros de tamaño respecto del último segundo (cuando se «pega» al fondo, crece)
        ref = sorted(areas)[len(areas) // 2]
        escala = (bw * bh) / max(1, ref)
        cx, cy = (bx + bw / 2) / ancho, (by + bh / 2) / alto
        raro = not ok or escala > 2.2 or escala < 0.45 or not (0 <= cx <= 1 and 0 <= cy <= 1)
        if raro or puntaje < PUNTAJE_DUDA:
            bueno = False
        elif dudando:                             # venía dudando: hace falta confirmarlo
            seguros = seguros + 1 if puntaje >= PUNTAJE_VUELTA else 0
            bueno = seguros >= 3
        else:
            bueno = True
        if bueno:
            dudando = seguros = 0
            ultima = (bx, by, bw, bh)
            areas = (areas + [bw * bh])[-int(fps):]
            if puntaje >= 0.5 and abs(t - t_plantilla) >= 0.5:      # imagen buena reciente
                plantilla, t_plantilla = _recorte(cuadro, ultima).copy(), t
            muestra(t, ultima)
            continue
        dudando += 1
        # Reencontrarlo: el tracker arranca de nuevo ahí, pero recién cuenta cuando vuelve a
        # seguirlo con confianza unos cuadros (si no, la duda sigue corriendo y se da por perdido)
        if (dudando >= buscar_desde and dudando % 3 == 0 and plantilla is not None
                and (t_reencuentro is None or abs(t - t_reencuentro) >= 0.5)):
            caja_nueva = None
            if persona:
                caja_nueva = persona.buscar(cuadro, detector.personas(cuadro), ancho)
            if caja_nueva is None:
                caja_nueva = _reencontrar(cuadro, plantilla, ultima, ancho, alto)
            if caja_nueva:
                d = dudando
                reiniciar(cuadro, t, caja_nueva)
                dudando = d
                t_reencuentro = t
        if dudando >= maximo:
            return muestras, "perdido", muestras[-1][0] if muestras else t
    return muestras, "fin", None


def seguir(ffmpeg, ruta, t_ancla, caja, t_ini, t_fin, cancelado=None, progreso=lambda f: None):
    """Sigue lo que está en `caja` (x, y, ancho, alto en 0..1) en el segundo `t_ancla`, hacia
    adelante hasta `t_fin` y hacia atrás hasta `t_ini`.
    Devuelve {'muestras': [(t, cx, cy)] ordenadas, 'tamanos': [(t, ancho, alto)] de lo seguido,
    'adelante': (motivo, t), 'atras': (motivo, t)}."""
    vw, vh, _ = medidas(ffmpeg, ruta)
    ancho = min(ANCHO_ANALISIS, vw) // 2 * 2
    alto = max(2, round(vh * ancho / vw / 2) * 2)
    fps = min(FPS_ANALISIS, fps_de(ffmpeg, ruta))
    detector = _nuevo_detector()
    total = max(1e-6, (t_fin - t_ancla) + (t_ancla - t_ini))
    hecho = {"adelante": 0.0, "atras": 0.0}

    def avance(lado, t):
        hecho[lado] = abs(t - t_ancla)
        progreso(min(1.0, (hecho["adelante"] + hecho["atras"]) / total))

    # Hacia adelante: un solo ffmpeg de corrido
    adelante, motivo_a, t_a = [], "fin", None
    if t_fin - t_ancla > 1 / fps:
        cuadros = _leer(ffmpeg, ruta, t_ancla, t_fin, fps, ancho, alto)
        try:
            adelante, motivo_a, t_a = _seguir_tramo(cuadros, caja, ancho, alto, fps, cancelado,
                                                    lambda t: avance("adelante", t), detector)
        finally:
            cuadros.close()                   # si se detuvo antes, ffmpeg se corta ya
    # Hacia atrás: de a bloques de 6 s, cada uno leído entero y recorrido al revés
    atras, motivo_b, t_b = [], "fin", None
    if motivo_a != "cancelado" and t_ancla - t_ini > 1 / fps:
        def bloques():
            fin = t_ancla + 0.5 / fps
            while fin > t_ini:
                ini = max(t_ini, fin - 6.0)
                bloque = list(_leer(ffmpeg, ruta, ini, fin, fps, ancho, alto))
                yield from reversed(bloque)
                fin = ini
        cuadros = bloques()
        try:
            atras, motivo_b, t_b = _seguir_tramo(cuadros, caja, ancho, alto, fps, cancelado,
                                                 lambda t: avance("atras", t), detector)
        finally:
            cuadros.close()
    todas = sorted({round(m[0], 4): m for m in atras + adelante}.values())
    return {"muestras": [m[:3] for m in todas], "tamanos": [(m[0], m[3], m[4]) for m in todas],
            "fps": fps, "adelante": (motivo_a, t_a), "atras": (motivo_b, t_b)}


def suavizar(muestras, fps, sigma=SUAVIDAD):
    """Suaviza el recorrido (gaussiana, sin desfasarlo): la cámara no tiembla ni da saltitos."""
    if len(muestras) < 3:
        return list(muestras)
    s = max(1.0, sigma * fps)
    radio = int(3 * s)
    pesos = [math.exp(-(k * k) / (2 * s * s)) for k in range(-radio, radio + 1)]
    n = len(muestras)
    salida = []
    for i, (t, _x, _y) in enumerate(muestras):
        sx = sy = sp = 0.0
        for k, p in zip(range(-radio, radio + 1), pesos):
            j = min(n - 1, max(0, i + k))          # bordes: se repite el extremo
            sx += muestras[j][1] * p
            sy += muestras[j][2] * p
            sp += p
        salida.append((t, sx / sp, sy / sp))
    return salida


# ── Recorrido del encuadre ────────────────────────────────────────────────

class Recorrido:
    """Centro del encuadre (cx, cy en 0..1) a lo largo del tiempo.
    Los puntos automáticos vienen del seguimiento; los manuales los pone el usuario al
    acomodar el encuadre y mandan sobre los automáticos cercanos."""

    def __init__(self):
        self.puntos = []                          # [(t, cx, cy, manual)] ordenados por t
        # Ancla: None sigue en los dos ejes; "h" solo de lado a lado (la altura queda donde la
        # dejó el usuario); "v" solo de arriba a abajo. Es una preferencia: no se borra al limpiar.
        self.ancla = None

    def __bool__(self):
        return bool(self.puntos)

    def tiempos(self):
        return [p[0] for p in self.puntos]

    def limpiar(self):
        self.puntos = []

    def poner_automatico(self, muestras, t_ini, t_fin):
        """Reemplaza lo que había entre t_ini y t_fin por las muestras del seguimiento."""
        quedan = [p for p in self.puntos if not (t_ini - 1e-6 <= p[0] <= t_fin + 1e-6)]
        nuevos = [(t, x, y, False) for t, x, y in muestras]
        self.puntos = sorted(quedan + nuevos, key=lambda p: p[0])

    def poner_manual(self, t, cx, cy):
        """Punto a mano: corrige el recorrido alrededor de t (los automáticos de al lado se van,
        y el encuadre pasa suave del recorrido al punto y de vuelta)."""
        v = VENTANA_MANUAL if any(not p[3] for p in self.puntos) else 0.02
        self.puntos = [p for p in self.puntos
                       if not (abs(p[0] - t) < (0.02 if p[3] else v))]
        bisect.insort(self.puntos, (t, cx, cy, True), key=lambda p: p[0])

    def quitar_cerca(self, t, tolerancia):
        """Saca el punto a mano más cercano a t (si está dentro de la tolerancia)."""
        manuales = [p for p in self.puntos if p[3] and abs(p[0] - t) <= tolerancia]
        if not manuales:
            return False
        self.puntos.remove(min(manuales, key=lambda p: abs(p[0] - t)))
        return True

    def tramos_automaticos(self, hueco=2.0):
        """[(t0, t1)] de los tramos seguidos automáticamente (para dibujarlos en la línea)."""
        tramos = []
        for t, _x, _y, manual in self.puntos:
            if manual:
                continue
            if tramos and t - tramos[-1][1] <= hueco:
                tramos[-1][1] = t
            else:
                tramos.append([t, t])
        return [tuple(x) for x in tramos]

    def manuales(self):
        return [p[0] for p in self.puntos if p[3]]

    def centro(self, t):
        """(cx, cy) en el segundo t, o None si no hay recorrido."""
        pts = self.puntos
        if not pts:
            return None
        if t <= pts[0][0]:
            return pts[0][1], pts[0][2]
        if t >= pts[-1][0]:
            return pts[-1][1], pts[-1][2]
        i = bisect.bisect_right(pts, t, key=lambda p: p[0])
        a, b = pts[i - 1], pts[i]
        f = (t - a[0]) / max(1e-9, b[0] - a[0])
        if b[0] - a[0] > 0.2:                      # entre puntos separados: arranca y frena suave
            f = (1 - math.cos(math.pi * f)) / 2
        return a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f


def rect_en(recorrido, t, rect):
    """El encuadre `rect` (x, y, ancho, alto en 0..1) movido al centro del recorrido en t,
    sin salirse de la imagen. Con el recorrido anclado se mueve en un solo eje: en el otro
    queda donde está `rect`."""
    if not recorrido or not rect:
        return rect
    c = recorrido.centro(t)
    if c is None:
        return rect
    x, y, w, h = rect
    ancla = getattr(recorrido, "ancla", None)
    if ancla != "v":
        x = min(max(c[0] - w / 2, 0.0), 1.0 - w)
    if ancla != "h":
        y = min(max(c[1] - h / 2, 0.0), 1.0 - h)
    return (x, y, w, h)


# ── Exportación ───────────────────────────────────────────────────────────

def _ruta_filtro(ruta):
    """Ruta para usar dentro de un filtro de ffmpeg (barras y dos puntos escapados)."""
    return ruta.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def escribir_comandos(ruta, recorrido, rect, t0, dur, fps, iw, ih, desfase=0.0):
    """Archivo de sendcmd con la posición del recorte en cada cuadro. El cuadro 0 del archivo
    es el segundo t0 del video original; `desfase` es donde empieza la pista de video del archivo.
    Devuelve (w, h, x0, y0) en píxeles para el filtro crop."""
    _x, _y, w, h = rect
    cw = max(2, int(iw * w / 2) * 2)
    ch = max(2, int(ih * h / 2) * 2)
    lineas = []
    n = max(1, int(math.ceil(dur * fps)) + 1)
    x0 = y0 = None
    for i in range(n):
        tl = i / fps
        r = rect_en(recorrido, t0 + tl, rect)
        x = min(max(0, int(round(r[0] * iw))), iw - cw)
        y = min(max(0, int(round(r[1] * ih))), ih - ch)
        if x0 is None:
            x0, y0 = x, y
        lineas.append(f"{tl + desfase:.4f} crop x {x}, crop y {y};")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    return cw, ch, x0, y0


def filtro_recorte_movil(comandos, cw, ch, x0, y0):
    return f"sendcmd=f='{_ruta_filtro(comandos)}',crop=w={cw}:h={ch}:x={x0}:y={y0}:exact=1"
