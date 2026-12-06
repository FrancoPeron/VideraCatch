"""Paleta de colores."""

BG = "#0e0e10"
SURFACE = "#17171a"
SURFACE_2 = "#1f1f23"
BORDER = "#2a2a30"
# Botones y selects: un escalón más claros que el fondo para que se lean como clicables
CONTROL = "#26262c"
CONTROL_HOVER = "#313139"
CONTROL_BORDER = "#3a3a43"
CONTROL_BORDER_HOVER = "#55555f"
TEXT = "#ededef"
MUTED = "#8b8b93"
FAINT = "#5a5a62"
ACCENT = "#f2f2f4"         # botón principal blanco, como el logo
ACCENT_HOVER = "#d0d0d6"

# Color de acento (selección del editor, encuadre, progreso). Lo elige el usuario.
ACENTOS = {
    "Amarillo": "#f5c518",
    "Naranja": "#fb923c",
    "Rojo": "#ef4444",
    "Rosa": "#f472b6",
    "Violeta": "#a78bfa",
    "Azul": "#60a5fa",
    "Verde": "#34d399",
}
ACENTO = "Amarillo"
SEL = ACENTOS[ACENTO]
SEL_GUIA = "#5a5a40"       # guías de tercios del encuadre (acento muy apagado)
SEL_AGARRE = "#3a3000"     # rayitas de las manijas de la línea de tiempo
SEL_HOVER = "#d0a810"
SEL_SUAVE = "#2f2b1c"
TEXTO_SOBRE_ACENTO = "#0e0e10"


def mezclar(c1, c2, f):
    """Color entre c1 y c2 (f = 0 → c1, f = 1 → c2)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(a, b))


def set_acento(nombre):
    """Cambia el acento. Los widgets leen tema.SEL al dibujar; los ya creados se recolorean."""
    global ACENTO, SEL, SEL_GUIA, SEL_AGARRE
    if nombre not in ACENTOS:
        nombre = "Amarillo"
    global SEL_HOVER, SEL_SUAVE
    ACENTO, SEL = nombre, ACENTOS[nombre]
    SEL_HOVER = mezclar(SEL, "#000000", 0.15)     # botón principal al pasar el mouse
    SEL_SUAVE = mezclar(SEL, "#17171a", 0.82)     # fondo tenue (fila elegida de una lista)
    SEL_GUIA = mezclar(SEL, "#000000", 0.63)
    SEL_AGARRE = mezclar(SEL, "#000000", 0.77)
OK = "#4ade80"
ERR = "#f87171"
