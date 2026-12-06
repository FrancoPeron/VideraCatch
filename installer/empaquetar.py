"""Arma VideraCatch-Setup.exe: el instalador base + el programa en un .tar.xz «sólido» + una cola.

Uso: py installer/empaquetar.py <instalador_base.exe> <carpeta VideraCatch_portable> <Setup.exe>

«Sólido» quiere decir que todo se comprime de corrido (no archivo por archivo como un zip): así
ffmpeg.exe y ffprobe.exe, que son casi iguales, ocupan como uno solo. Con el filtro x86 (ayuda a
comprimir programas) y un diccionario grande que alcanza para «ver» de un .exe al otro, el
paquete pesa unos 120 MB en vez de 160. Comprimir tarda unos minutos (solo al compilar);
descomprimir, unos segundos.

Formato (lo lee installer/instalador.py):
    [instalador_base.exe][paquete .tar.xz][MAGIA][largo del paquete: u64][bytes a instalar: u64]
"""
import lzma
import os
import shutil
import struct
import sys
import tarfile

MAGIA = b"VCPAQ-XZ"
FILTROS = [{"id": lzma.FILTER_X86},
           {"id": lzma.FILTER_LZMA2, "preset": 6, "dict_size": 192 * 2**20}]


def _orden(ruta):
    """ffmpeg y ffprobe pegados (se parecen); el resto agrupado por tipo."""
    nombre = os.path.basename(ruta).lower()
    return (0 if nombre in ("ffmpeg.exe", "ffprobe.exe") else 1, os.path.splitext(nombre)[1], ruta)


def main(base, origen, salida):
    origen = os.path.abspath(origen)
    archivos = sorted((os.path.join(r, n) for r, _d, ns in os.walk(origen) for n in ns), key=_orden)
    total = sum(os.path.getsize(a) for a in archivos)
    with open(salida, "wb") as out:
        with open(base, "rb") as b:
            shutil.copyfileobj(b, out)
        inicio = out.tell()
        with lzma.open(out, "wb", format=lzma.FORMAT_XZ, filters=FILTROS) as xz, \
                tarfile.open(fileobj=xz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for a in archivos:
                tar.add(a, os.path.relpath(a, os.path.dirname(origen)), recursive=False)
        largo = out.tell() - inicio
        out.write(MAGIA + struct.pack("<QQ", largo, total))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
