"""Íconos simples dibujados con PIL (a 4× y reducidos, para que queden suaves)."""

from PIL import Image, ImageDraw


def icono(nombre, tam, color="#ffffff"):
    """RGBA de tam×tam: 'pegar' (portapapeles), 'buscar' (lupa) o 'descargar' (flecha a la bandeja)."""
    k = 4
    T = tam * k
    img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    g = max(k, round(T * 0.09))                       # grosor del trazo
    if nombre == "pegar":
        d.rounded_rectangle((T * 0.18, T * 0.16, T * 0.82, T * 0.9), radius=T * 0.1, outline=color, width=g)
        d.rounded_rectangle((T * 0.34, T * 0.06, T * 0.66, T * 0.26), radius=T * 0.06, fill=color)
        for y in (0.46, 0.62, 0.76):
            d.line((T * 0.32, T * y, T * (0.68 if y < 0.7 else 0.56), T * y), fill=color, width=round(g * 0.8))
    elif nombre == "buscar":
        r = T * 0.27
        cx, cy = T * 0.42, T * 0.42
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=g)
        d.line((cx + r * 0.72, cy + r * 0.72, T * 0.86, T * 0.86), fill=color, width=round(g * 1.25))
    elif nombre == "descargar":
        c = T / 2
        d.line((c, T * 0.1, c, T * 0.6), fill=color, width=g)
        d.line((T * 0.28, T * 0.4, c, T * 0.63), fill=color, width=g)
        d.line((T * 0.72, T * 0.4, c, T * 0.63), fill=color, width=g)
        d.line((T * 0.14, T * 0.66, T * 0.14, T * 0.86, T * 0.86, T * 0.86, T * 0.86, T * 0.66),
               fill=color, width=g, joint="curve")
    elif nombre == "actualizar":
        caja = (T * 0.16, T * 0.16, T * 0.84, T * 0.84)
        d.arc(caja, 30, 300, fill=color, width=g)
        # punta de flecha al final del arco (arriba a la derecha)
        d.polygon([(T * 0.58, T * 0.08), (T * 0.9, T * 0.2), (T * 0.66, T * 0.42)], fill=color)
    elif nombre == "check":
        d.ellipse((0, 0, T - 1, T - 1), fill=color)
        d.line((T * 0.28, T * 0.52, T * 0.44, T * 0.68, T * 0.73, T * 0.36), fill="#0b0b0d",
               width=round(T * 0.1), joint="curve")
    elif nombre == "play":
        d.polygon([(T * 0.24, T * 0.14), (T * 0.24, T * 0.86), (T * 0.86, T * 0.5)], fill=color)
    elif nombre == "carpeta":
        d.rounded_rectangle((T * 0.08, T * 0.18, T * 0.48, T * 0.4), radius=T * 0.06, fill=color)
        d.rounded_rectangle((T * 0.08, T * 0.28, T * 0.92, T * 0.84), radius=T * 0.08, outline=color, width=g)
    elif nombre == "historial":
        # Reloj con una flecha que gira hacia atrás
        caja = (T * 0.12, T * 0.12, T * 0.88, T * 0.88)
        d.arc(caja, 200, 520 - 40, fill=color, width=g)
        d.polygon([(T * 0.02, T * 0.36), (T * 0.3, T * 0.36), (T * 0.12, T * 0.12)], fill=color)
        c = T / 2
        d.line((c, T * 0.3, c, c, T * 0.66, T * 0.62), fill=color, width=g, joint="curve")
    elif nombre == "editar":
        # Tijera: dos anillos abajo y las hojas cruzadas
        r = T * 0.13
        for cx in (T * 0.3, T * 0.7):
            d.ellipse((cx - r, T * 0.72 - r, cx + r, T * 0.72 + r), outline=color, width=g)
        d.line((T * 0.36, T * 0.6, T * 0.74, T * 0.06), fill=color, width=g)
        d.line((T * 0.64, T * 0.6, T * 0.26, T * 0.06), fill=color, width=g)
    elif nombre == "objetivo":
        # Mira: círculo con cuatro marcas y un punto al centro
        c = T / 2
        d.ellipse((T * 0.2, T * 0.2, T * 0.8, T * 0.8), outline=color, width=g)
        for a, b in (((c, T * 0.02), (c, T * 0.26)), ((c, T * 0.74), (c, T * 0.98)),
                     ((T * 0.02, c), (T * 0.26, c)), ((T * 0.74, c), (T * 0.98, c))):
            d.line((*a, *b), fill=color, width=g)
        r = T * 0.09
        d.ellipse((c - r, c - r, c + r, c + r), fill=color)
    elif nombre == "nota":
        t, x, y = T * 0.8, T * 0.4, T * 0.74
        d.ellipse((x - t * 0.3, y - t * 0.2, x + t * 0.14, y + t * 0.2), fill=color)
        d.line((x + t * 0.12, y, x + t * 0.12, y - t * 0.72), fill=color, width=g)
        d.polygon([(x + t * 0.08, y - t * 0.74), (x + t * 0.5, y - t * 0.56), (x + t * 0.5, y - t * 0.4),
                   (x + t * 0.08, y - t * 0.56)], fill=color)
    elif nombre == "teclado":
        # Teclado: marco redondeado con dos filas de teclas y la barra espaciadora
        d.rounded_rectangle((T * 0.04, T * 0.2, T * 0.96, T * 0.8), radius=T * 0.12, outline=color, width=g)
        lado = T * 0.1
        for fila, y in enumerate((0.36, 0.5)):
            for i in range(5 - fila):
                x = T * (0.2 + i * 0.15 + fila * 0.075)
                d.rectangle((x - lado / 2, T * y - lado / 2, x + lado / 2, T * y + lado / 2), fill=color)
        d.rounded_rectangle((T * 0.3, T * 0.6, T * 0.7, T * 0.68), radius=T * 0.03, fill=color)
    return img.resize((tam, tam), Image.LANCZOS)


def logo_servicio(fuente, tam):
    """Marca chica de cada servicio para la etiqueta de los resultados."""
    k = 4
    T = tam * k
    img = Image.new("RGBA", (T, T), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = T / 2
    if fuente == "YouTube":
        alto = T * 0.7
        y0 = (T - alto) / 2
        d.rounded_rectangle((0, y0, T - 1, y0 + alto), radius=alto * 0.3, fill="#ff0033")
        a = alto * 0.24
        d.polygon([(c - a * 0.8, c - a), (c - a * 0.8, c + a), (c + a * 1.1, c)], fill="#ffffff")
    elif fuente == "YouTube Music":
        d.ellipse((0, 0, T - 1, T - 1), fill="#ff0033")
        g = T * 0.07
        d.ellipse((T * 0.22, T * 0.22, T * 0.78, T * 0.78), outline="#ffffff", width=round(g))
        a = T * 0.13
        d.polygon([(c - a * 0.7, c - a), (c - a * 0.7, c + a), (c + a * 1.1, c)], fill="#ffffff")
    elif fuente == "SoundCloud":
        naranja = "#ff5500"
        d.ellipse((T * 0.42, T * 0.22, T * 0.9, T * 0.7), fill=naranja)
        d.ellipse((T * 0.7, T * 0.42, T * 1.0 - 1, T * 0.72), fill=naranja)
        d.rectangle((T * 0.6, T * 0.5, T * 0.86, T * 0.72), fill=naranja)
        for n, x in enumerate((0.06, 0.16, 0.26, 0.36)):
            d.rectangle((T * x, T * (0.48 - n * 0.06), T * (x + 0.05), T * 0.72), fill=naranja)
    else:
        d.ellipse((T * 0.15, T * 0.15, T * 0.85, T * 0.85), fill="#9ca3af")
    return img.resize((tam, tam), Image.LANCZOS)


def _rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mezcla(c1, c2, f):
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * f) for x, y in zip(a, b))


def ilustracion_inicio(ancho, alto, acento, fondo="#17171a"):
    """Estado vacío de la búsqueda: un reproductor con su onda, una lupa y los servicios alrededor."""
    from PIL import ImageFilter
    k = 3
    W, H = ancho * k, alto * k
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # Halo suave del color de acento detrás de todo
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(halo).ellipse((W * 0.2, H * 0.08, W * 0.8, H * 0.92), fill=_rgb(acento) + (46,))
    img.alpha_composite(halo.filter(ImageFilter.GaussianBlur(W * 0.07)))
    d = ImageDraw.Draw(img)

    tarjeta = "#232329"
    borde = "#34343c"
    tenue = _mezcla(fondo, acento, 0.35)

    # Tarjeta de atrás, inclinada (una canción)
    atras = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    da = ImageDraw.Draw(atras)
    x0, y0, x1, y1 = W * 0.47, H * 0.14, W * 0.75, H * 0.7
    da.rounded_rectangle((x0, y0, x1, y1), radius=W * 0.03, fill="#1d1d22", outline=borde, width=k)
    cx, cy, r = (x0 + x1) / 2, y0 + (y1 - y0) * 0.38, (x1 - x0) * 0.26
    da.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tenue)
    da.ellipse((cx - r * 0.25, cy - r * 0.25, cx + r * 0.25, cy + r * 0.25), fill="#1d1d22")
    for i, f in enumerate((0.72, 0.5)):
        yy = y0 + (y1 - y0) * (0.74 + i * 0.1)
        da.rounded_rectangle((x0 + W * 0.03, yy, x0 + W * 0.03 + (x1 - x0 - W * 0.06) * f, yy + H * 0.025),
                             radius=H * 0.012, fill=borde)
    atras = atras.rotate(-9, resample=Image.BICUBIC, center=(cx, cy))
    img.alpha_composite(atras)
    d = ImageDraw.Draw(img)

    # Tarjeta principal: un video con play y su onda
    x0, y0, x1, y1 = W * 0.24, H * 0.2, W * 0.6, H * 0.8
    d.rounded_rectangle((x0 + k * 2, y0 + k * 4, x1 + k * 2, y1 + k * 4), radius=W * 0.035, fill=(0, 0, 0, 90))
    d.rounded_rectangle((x0, y0, x1, y1), radius=W * 0.035, fill=tarjeta, outline=borde, width=k)
    p = W * 0.022
    vx0, vy0, vx1, vy1 = x0 + p, y0 + p, x1 - p, y0 + (y1 - y0) * 0.52
    d.rounded_rectangle((vx0, vy0, vx1, vy1), radius=W * 0.02, fill=_mezcla(tarjeta, acento, 0.16))
    cx, cy, r = (vx0 + vx1) / 2, (vy0 + vy1) / 2, (vy1 - vy0) * 0.25
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=acento)
    a = r * 0.42
    d.polygon([(cx - a * 0.7, cy - a), (cx - a * 0.7, cy + a), (cx + a * 1.05, cy)], fill=fondo)
    # Onda
    alturas = [0.3, 0.55, 0.8, 0.45, 1.0, 0.65, 0.35, 0.75, 0.9, 0.5, 0.3, 0.6, 0.8, 0.4, 0.25]
    oy = vy1 + (y1 - vy1) * 0.42
    paso = (vx1 - vx0) / len(alturas)
    for i, h in enumerate(alturas):
        bx = vx0 + paso * (i + 0.5)
        hh = (y1 - vy1) * 0.24 * h
        col = acento if i < 6 else borde
        d.rounded_rectangle((bx - paso * 0.22, oy - hh, bx + paso * 0.22, oy + hh), radius=paso * 0.22, fill=col)
    # Barra de recorte debajo de la onda
    by = y1 - (y1 - vy1) * 0.2
    d.rounded_rectangle((vx0, by - k, vx1, by + k), radius=k, fill=borde)
    d.rounded_rectangle((vx0, by - k, vx0 + (vx1 - vx0) * 0.4, by + k), radius=k, fill=acento)
    d.ellipse((vx0 + (vx1 - vx0) * 0.4 - k * 3, by - k * 3, vx0 + (vx1 - vx0) * 0.4 + k * 3, by + k * 3),
              fill="#ededef")

    # Lupa grande adelante, abajo a la derecha
    cx, cy, r = W * 0.66, H * 0.64, H * 0.15
    g = round(H * 0.035)
    d.line((cx + r * 0.7, cy + r * 0.7, cx + r * 1.65, cy + r * 1.65), fill="#000000", width=round(g * 1.9))
    d.line((cx + r * 0.7, cy + r * 0.7, cx + r * 1.6, cy + r * 1.6), fill="#ededef", width=round(g * 1.5))
    d.ellipse((cx - r - g, cy - r - g, cx + r + g, cy + r + g), fill=(23, 23, 26, 235))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline="#ededef", width=g)
    d.arc((cx - r * 0.62, cy - r * 0.62, cx + r * 0.62, cy + r * 0.62), 200, 260, fill=acento, width=round(g * 0.8))

    # Notas musicales y destellos
    def nota(x, y, t, col):
        d.ellipse((x - t * 0.32, y - t * 0.22, x + t * 0.18, y + t * 0.2), fill=col)
        d.line((x + t * 0.14, y, x + t * 0.14, y - t * 0.9), fill=col, width=max(k, round(t * 0.12)))
        d.polygon([(x + t * 0.1, y - t * 0.92), (x + t * 0.52, y - t * 0.7), (x + t * 0.52, y - t * 0.52),
                   (x + t * 0.1, y - t * 0.72)], fill=col)
    nota(W * 0.18, H * 0.36, H * 0.13, acento)
    nota(W * 0.83, H * 0.28, H * 0.09, tenue)

    def destello(x, y, t, col):
        d.polygon([(x, y - t), (x + t * 0.25, y - t * 0.25), (x + t, y), (x + t * 0.25, y + t * 0.25),
                   (x, y + t), (x - t * 0.25, y + t * 0.25), (x - t, y), (x - t * 0.25, y - t * 0.25)], fill=col)
    destello(W * 0.17, H * 0.88, H * 0.035, tenue)
    destello(W * 0.7, H * 0.1, H * 0.04, acento)
    destello(W * 0.9, H * 0.6, H * 0.03, tenue)

    # Logos de los servicios flotando
    for fuente, x, y, t in (("YouTube", 0.12, 0.08, 0.17), ("SoundCloud", 0.06, 0.6, 0.15),
                            ("YouTube Music", 0.85, 0.4, 0.13)):
        lado = round(H * t)
        logo = logo_servicio(fuente, lado)
        img.alpha_composite(logo, (round(W * x), round(H * y)))
    return img.resize((ancho, alto), Image.LANCZOS)
