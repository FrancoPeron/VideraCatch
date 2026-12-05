"""Genera los recursos del logo de VideraCatch a partir de assets/logo.svg.

El SVG es un logo vectorizado de un solo color: un rectángulo negro que cubre
todo el lienzo con el logo recortado como huecos (regla par-impar). Acá lo
rasterizamos sin dependencias externas y nos quedamos con la parte blanca.

  assets/mark.png        marca "VC" blanca sobre transparente (cuadrado)
  assets/wordmark.png    marca + "VideraCatch", blanco sobre transparente
  assets/icon.png        ícono: marca sobre cuadrado oscuro (1024 px)
  assets/videracatch.ico ícono de Windows en varios tamaños

Uso:  py assets/make_logo.py
"""
import os
import re

from PIL import Image, ImageChops, ImageDraw

AQUI = os.path.dirname(os.path.abspath(__file__))
SVG = os.path.join(AQUI, "logo.svg")
K = 4                    # píxeles por unidad del viewBox (1376 x 768)
FONDO_ICONO = (14, 14, 16, 255)

NUM = re.compile(r"-?\d*\.?\d+(?:e-?\d+)?")
TOKEN = re.compile(r"[MmLlCcZz]|-?\d*\.?\d+(?:e-?\d+)?")


def leer_svg(ruta):
    texto = open(ruta, encoding="utf-8").read()
    vb = [float(v) for v in NUM.findall(re.search(r'viewBox="([^"]+)"', texto).group(1))]
    tr = re.search(r'translate\(([^,]+),([^)]+)\)\s*scale\(([^,]+),([^)]+)\)', texto)
    tx, ty, sx, sy = (float(v) for v in tr.groups())
    paths = re.findall(r'<path d="([^"]+)"', texto, flags=re.S)
    return vb, (tx, ty, sx, sy), paths


def subpaths(d):
    """Convierte un 'd' (M/m, L/l, C/c, Z/z) en una lista de polígonos."""
    toks = TOKEN.findall(d)
    i, cmd = 0, None
    x = y = sx0 = sy0 = 0.0
    actual, salida = [], []

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def cerrar():
        nonlocal actual
        if len(actual) > 2:
            salida.append(actual)
        actual = []

    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                cerrar()
                x, y = sx0, sy0
                continue
        if cmd in "Mm":
            cerrar()
            dx, dy = num(), num()
            x, y = (x + dx, y + dy) if cmd == "m" else (dx, dy)
            sx0, sy0 = x, y
            actual = [(x, y)]
            cmd = "l" if cmd == "m" else "L"          # pares siguientes = líneas
        elif cmd in "Ll":
            dx, dy = num(), num()
            x, y = (x + dx, y + dy) if cmd == "l" else (dx, dy)
            actual.append((x, y))
        elif cmd in "Cc":
            vals = [num() for _ in range(6)]
            if cmd == "c":
                vals = [vals[j] + (x if j % 2 == 0 else y) for j in range(6)]
            x1, y1, x2, y2, x3, y3 = vals
            for s in range(1, 13):
                u = s / 12
                a, b, c, e = (1 - u) ** 3, 3 * (1 - u) ** 2 * u, 3 * (1 - u) * u ** 2, u ** 3
                actual.append((a * x + b * x1 + c * x2 + e * x3, a * y + b * y1 + c * y2 + e * y3))
            x, y = x3, y3
        else:
            i += 1
    cerrar()
    return salida


def rasterizar():
    vb, (tx, ty, sx, sy), paths = leer_svg(SVG)
    w, h = int(vb[2] * K), int(vb[3] * K)

    def a_px(p):
        return ((tx + p[0] * sx) * K, (ty + p[1] * sy) * K)

    negro = Image.new("1", (w, h), 0)
    for d in paths:
        capa = Image.new("1", (w, h), 0)
        for poly in subpaths(d):                       # regla par-impar dentro del path
            m = Image.new("1", (w, h), 0)
            ImageDraw.Draw(m).polygon([a_px(p) for p in poly], fill=1)
            capa = ImageChops.logical_xor(capa, m)
        negro = ImageChops.logical_or(negro, capa)     # los paths se suman
    blanco = ImageChops.invert(negro.convert("L"))
    return blanco                                      # L: 255 = logo


def recortar(alpha, caja, margen=0):
    x0, y0, x1, y1 = caja
    a = alpha.crop((x0 - margen, y0 - margen, x1 + margen, y1 + margen))
    img = Image.new("RGBA", a.size, (255, 255, 255, 0))
    img.putalpha(a)
    return img


def cuadrar(img):
    lado = max(img.size)
    out = Image.new("RGBA", (lado, lado), (255, 255, 255, 0))
    out.alpha_composite(img, ((lado - img.width) // 2, (lado - img.height) // 2))
    return out


if __name__ == "__main__":
    alpha = rasterizar()
    # Bordes y fondo del lienzo pueden quedar con pixeles sueltos: limpiamos un margen
    W, H = alpha.size
    m = 8 * K
    limpio = Image.new("L", alpha.size, 0)
    limpio.paste(alpha.crop((m, m, W - m, H - m)), (m, m))
    alpha = limpio.point(lambda v: 255 if v > 127 else 0)

    caja_total = alpha.getbbox()
    # La marca es todo lo que está a la izquierda del texto (el cuadrado VC)
    corte = int(caja_total[0] + (caja_total[2] - caja_total[0]) * 0.31)
    izq = Image.new("L", alpha.size, 0)
    izq.paste(alpha.crop((0, 0, corte, H)), (0, 0))
    caja_marca = izq.getbbox()

    marca = cuadrar(recortar(alpha, caja_marca))
    marca.resize((512, 512), Image.LANCZOS).save(os.path.join(AQUI, "mark.png"))

    palabra = recortar(alpha, caja_total)
    alto = 200
    palabra.resize((round(palabra.width * alto / palabra.height), alto),
                   Image.LANCZOS).save(os.path.join(AQUI, "wordmark.png"))

    # Ícono: marca blanca centrada en un cuadrado oscuro redondeado
    n = 1024
    icono = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(icono).rounded_rectangle((0, 0, n - 1, n - 1), radius=220, fill=FONDO_ICONO)
    lado = int(n * 0.70)
    icono.alpha_composite(marca.resize((lado, lado), Image.LANCZOS), ((n - lado) // 2, (n - lado) // 2))
    icono.save(os.path.join(AQUI, "icon.png"))
    icono.save(os.path.join(AQUI, "videracatch.ico"),
               sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Logo generado en", AQUI, "| marca:", caja_marca, "| total:", caja_total)
