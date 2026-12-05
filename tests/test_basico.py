import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from videracatch import ytdlp  # noqa: E402
from videracatch.utils import (escapar_plantilla, fmt_preciso, fmt_tiempo, nombre_seguro,  # noqa: E402
                               parse_tiempo, ruta_libre)


class Tiempos(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_tiempo("90"), 90)
        self.assertEqual(parse_tiempo("1:30"), 90)
        self.assertEqual(parse_tiempo("1:02:03"), 3723)
        self.assertEqual(parse_tiempo("1:30,5"), 90.5)
        for malo in ("", "a", "1:60", "1:2:3:4", "-5", "nan"):
            self.assertIsNone(parse_tiempo(malo), malo)

    def test_fmt(self):
        self.assertEqual(fmt_tiempo(65), "1:05")
        self.assertEqual(fmt_tiempo(3725), "1:02:05")
        self.assertEqual(fmt_preciso(65.34), "1:05.3")
        self.assertEqual(fmt_preciso(59.96), "1:00.0")      # antes daba «0:60.0»
        self.assertEqual(fmt_preciso(3600), "1:00:00.0")
        self.assertEqual(fmt_preciso(-3), "0:00.0")

    def test_ida_y_vuelta(self):
        for t in (0, 12.3, 61.5, 3599.9, 7322.4):
            self.assertAlmostEqual(parse_tiempo(fmt_preciso(t)), t, places=5)


class Nombres(unittest.TestCase):
    def test_nombre_seguro(self):
        self.assertEqual(nombre_seguro('a<b>:c"d/e\\f|g?h*'), "abcdefgh")
        self.assertEqual(nombre_seguro("  hola...  "), "hola")
        self.assertEqual(nombre_seguro("CON"), "_CON")
        self.assertEqual(nombre_seguro("nul.txt"), "_nul.txt")
        self.assertEqual(len(nombre_seguro("x" * 400)), 150)

    def test_escapar(self):
        self.assertEqual(escapar_plantilla("50% off"), "50%% off")

    def test_ruta_libre(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ruta_libre(d, "clip", "mp4"), "clip")
            open(os.path.join(d, "clip.mp4"), "w").close()
            self.assertEqual(ruta_libre(d, "clip", "mp4"), "clip (2)")
            open(os.path.join(d, "clip (2).mp4"), "w").close()
            self.assertEqual(ruta_libre(d, "clip", "mp4"), "clip (3)")
            self.assertEqual(ruta_libre(d, "clip", "mkv"), "clip")


class Comandos(unittest.TestCase):
    def test_descarga_recorte(self):
        cmd = ytdlp.cmd_descarga(ytdlp.fuente("U"), "out.%(ext)s", "720p", "mp4",
                                 ipv4=True, seccion=(1.5, 10), preciso=True)
        self.assertEqual(cmd[-1], "U")
        self.assertIn("--force-ipv4", cmd)
        self.assertIn("*1.50-10.00", cmd)
        self.assertIn("--force-keyframes-at-cuts", cmd)
        self.assertEqual(cmd[cmd.index("--remux-video") + 1], "mp4")

    def test_descarga_audio(self):
        cmd = ytdlp.cmd_descarga(ytdlp.fuente("U", "info.json"), "o", "Solo audio", "mp3")
        self.assertEqual(cmd[-2:], ["--load-info-json", "info.json"])
        self.assertIn("-x", cmd)
        self.assertNotIn("--remux-video", cmd)
        self.assertNotIn("--download-sections", cmd)

    def test_progreso(self):
        self.assertEqual(ytdlp.leer_progreso("PROG  45.3%|1.2MiB/s|00:10"), (45.3, "1.2MiB/s", "00:10"))
        self.assertIsNone(ytdlp.leer_progreso("[youtube] algo"))
        self.assertAlmostEqual(ytdlp.leer_tiempo_ffmpeg("frame=1 time=00:01:02.50 bitrate"), 62.5)

    def test_leer_info(self):
        i = ytdlp.leer_info({"id": "abc/123", "title": "T", "duration": 61,
                             "uploader": "C", "extractor_key": "Youtube"})
        self.assertEqual(i["id"], "abc_123")
        self.assertEqual(i["duracion"], 61.0)
        self.assertEqual(i["thumb"], "https://i.ytimg.com/vi/abc/123/hqdefault.jpg")
        self.assertIsNone(ytdlp.leer_info({"duration": None})["duracion"])


if __name__ == "__main__":
    unittest.main()
