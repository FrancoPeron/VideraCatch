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
                                 ipv4=True, seccion=(1.5, 10))
        self.assertEqual(cmd[-1], "U")
        self.assertIn("--force-ipv4", cmd)
        self.assertIn("*1.50-10.00", cmd)
        self.assertNotIn("--force-keyframes-at-cuts", cmd)       # el tramo se baja sin re-comprimir
        self.assertEqual(cmd[cmd.index("--remux-video") + 1], "mp4")
        # El tramo es un archivo intermedio: siempre mp4 (guarda dónde empieza el corte)
        cmd = ytdlp.cmd_descarga(["U"], "o", "720p", "webm", seccion=(1.5, 10))
        self.assertEqual(cmd[cmd.index("--remux-video") + 1], "mp4")
        self.assertIn("res,ext:webm:webm", cmd)                   # pero con video y audio para webm

    def test_corte(self):
        cmd = ytdlp.cmd_corte("ffmpeg", "a.mp4", "b.mkv", "mkv", desde=95.5, dur=30)
        self.assertLess(cmd.index("-ss"), cmd.index("-i"))
        self.assertEqual(cmd[cmd.index("-ss") + 1], "95.500")
        self.assertEqual(cmd[cmd.index("-t") + 1], "30.000")
        self.assertNotIn("-vf", cmd)
        self.assertNotIn("-ss", ytdlp.cmd_corte("ffmpeg", "a.mp4", "b.mp4", "mp4", dur=30))

    def test_descarga_audio(self):
        cmd = ytdlp.cmd_descarga(ytdlp.fuente("U", "info.json"), "o", "Solo audio", "mp3")
        self.assertEqual(cmd[-2:], ["--load-info-json", "info.json"])
        self.assertIn("-x", cmd)
        self.assertNotIn("--remux-video", cmd)
        self.assertNotIn("--download-sections", cmd)

    def test_encuadre(self):
        f = ytdlp.filtro_encuadre((0.25, 0, 0.5, 1))
        self.assertEqual(f, "crop=w=trunc(iw*0.500000/2)*2:h=trunc(ih*1.000000/2)*2"
                            ":x=trunc(iw*0.250000):y=trunc(ih*0.000000)")
        self.assertIn("iw*0.400000", ytdlp.filtro_encuadre((0.6, 0, 0.9, 1)))   # no se pasa del borde
        cmd = ytdlp.cmd_corte("ffmpeg", "a.webm", "b.mp4", "mp4", rect=(0, 0, 1, 1))
        self.assertIn("libx264", cmd)
        self.assertEqual(cmd[-1], "b.mp4")
        self.assertIn("libvpx-vp9", ytdlp.cmd_corte("ffmpeg", "a", "b.webm", "webm", rect=(0, 0, 1, 1)))
        self.assertAlmostEqual(ytdlp.leer_info({"width": 1920, "height": 1080})["aspecto"], 16 / 9)

    def test_calidades(self):
        data = {"formats": [{"width": 3840, "height": 2026, "vcodec": "vp9"},
                            {"width": 1280, "height": 676, "vcodec": "avc1"},
                            {"width": 1080, "height": 1920, "vcodec": "avc1"},    # vertical
                            {"height": 720, "vcodec": "avc1"},
                            {"height": None, "vcodec": "none"}, {"height": 90, "vcodec": "avc1"}]}
        self.assertEqual(ytdlp.leer_info(data)["calidades"],
                         {"2160p": "2026p", "1080p": "1920p", "720p": "720p"})
        self.assertEqual(ytdlp.dimensiones_de(data)["2160p"], (3840, 2026))
        self.assertEqual(ytdlp.medidas_finales(1920, 1080, (0.3, 0, 0.31640625, 1)), (606, 1080))
        self.assertEqual(ytdlp.medidas_finales(1920, 1080, None), (1920, 1080))
        self.assertEqual(ytdlp.selector_calidad("720p"), "bv*[height<=720]+ba/b[height<=720]")
        self.assertEqual(ytdlp.selector_calidad("Solo audio"), "ba/b")
        self.assertEqual(ytdlp.selector_calidad("Mejor calidad"), "bv*+ba/b")   # config vieja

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


class AudioMusica(unittest.TestCase):
    def tearDown(self):
        ytdlp.set_cookies(None)

    def test_metadatos_y_portada(self):
        mp3 = ytdlp.cmd_descarga(["u"], "p", ytdlp.SOLO_AUDIO, "mp3")
        self.assertIn("--embed-metadata", mp3)
        self.assertIn("--embed-thumbnail", mp3)
        wav = ytdlp.cmd_descarga(["u"], "p", ytdlp.SOLO_AUDIO, "wav")
        self.assertIn("--embed-metadata", wav)
        self.assertNotIn("--embed-thumbnail", wav)          # WAV no admite portada
        video = ytdlp.cmd_descarga(["u"], "p", "1080p", "mp4")
        self.assertNotIn("--embed-thumbnail", video)

    def test_cookies(self):
        self.assertNotIn("--cookies-from-browser", ytdlp.cmd_info("u"))
        ytdlp.set_cookies("Firefox")
        cmd = ytdlp.cmd_info("u")
        self.assertEqual(cmd[cmd.index("--cookies-from-browser") + 1], "firefox")
        ytdlp.set_cookies("Ninguna")
        self.assertNotIn("--cookies-from-browser", ytdlp.cmd_info("u"))
        self.assertTrue(ytdlp.es_error_cookies("ERROR: Could not copy Chrome cookie database"))
        self.assertFalse(ytdlp.es_error_cookies("ERROR: Video unavailable"))

    def test_mp3_igual_al_original(self):
        for abr, esperado in ((259, 256), (129, 128), (160, 160), (48, 96)):
            ops = ytdlp.opciones_audio([{"codec": "opus", "abr": abr}])
            mp3 = next(o for o in ops if o["ext"] == "mp3")
            self.assertEqual(mp3["kbps"], esperado, abr)
            self.assertEqual(mp3["label"], f"MP3 · {esperado} kbps")


class Resultados(unittest.TestCase):
    def test_video_o_audio(self):
        yt = {"url": "https://www.youtube.com/watch?v=x", "fuente": "YouTube"}
        ytm = {"url": "https://music.youtube.com/watch?v=x", "fuente": "YouTube Music"}
        sc = {"url": "https://soundcloud.com/a/b", "fuente": "SoundCloud"}
        self.assertTrue(ytdlp.es_video(yt))
        self.assertFalse(ytdlp.es_video(ytm))
        self.assertTrue(ytdlp.tiene_video(ytm))
        self.assertFalse(ytdlp.es_video(sc))
        self.assertFalse(ytdlp.tiene_video(sc))



class Actualizar(unittest.TestCase):
    def test_versiones(self):
        from videracatch import actualizar as a
        self.assertEqual(a.version_tupla("v1.10.2"), (1, 10, 2))
        self.assertTrue(a.es_mas_nueva("v1.10.0", "1.9.9"))
        self.assertTrue(a.es_mas_nueva("v1.4.1", "1.4.0"))
        self.assertFalse(a.es_mas_nueva("v1.4.0", "1.4.0"))
        self.assertFalse(a.es_mas_nueva("v1.3.0", "1.4.0"))
        self.assertFalse(a.es_mas_nueva("", "1.4.0"))

    @unittest.skipUnless(os.name == "nt", "rutas de instalación de Windows")
    def test_portable(self):
        from videracatch import actualizar as a
        local = os.environ.get("LOCALAPPDATA", "")
        self.assertFalse(a.es_portable(os.path.join(local, "Programs", "VideraCatch")))
        self.assertTrue(a.es_portable(r"D:\Programas\VideraCatch"))


class AudioCortado(unittest.TestCase):
    """Un recorte cuyo audio se cortó a mitad de la descarga tiene que detectarse."""

    def test_regla(self):
        from videracatch.utils import audio_cortado, _segundos
        self.assertTrue(audio_cortado({"video": 87.4, "audio": 27.0}))      # el caso real
        self.assertFalse(audio_cortado({"video": 87.4, "audio": 87.4}))
        self.assertFalse(audio_cortado({"video": 87.4, "audio": 86.9}))     # diferencias normales
        self.assertFalse(audio_cortado({"video": 87.4}))                    # video sin sonido
        self.assertFalse(audio_cortado({"audio": 30.0}))                    # solo audio
        self.assertFalse(audio_cortado({}))
        self.assertAlmostEqual(_segundos("00:01:27.400000000"), 87.4)       # etiqueta de mkv/webm
        self.assertAlmostEqual(_segundos("87.4"), 87.4)
        self.assertIsNone(_segundos("N/A"))

    def test_archivo(self):
        import subprocess
        from videracatch.config import FFMPEG
        from videracatch.utils import audio_cortado, duraciones_pistas
        if not os.path.isfile(FFMPEG):
            self.skipTest("hace falta ffmpeg")
        with tempfile.TemporaryDirectory() as d:
            for ext in ("mp4", "mkv"):
                ruta = os.path.join(d, "corte." + ext)
                subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=10",
                                "-f", "lavfi", "-i", "sine=d=3", "-c:v", "libx264", "-c:a", "aac", ruta],
                               check=True)
                durs = duraciones_pistas(ruta)
                self.assertAlmostEqual(durs["video"], 10, delta=0.2)
                self.assertAlmostEqual(durs["audio"], 3, delta=0.2)
                self.assertTrue(audio_cortado(durs), ext)

    def test_reconexion_en_recortes(self):
        cmd = ytdlp.cmd_descarga(["URL"], "x.%(ext)s", "720", "mp4", seccion=(10, 97))
        self.assertIn("--downloader-args", cmd)
        self.assertIn("-reconnect 1", cmd[cmd.index("--downloader-args") + 1])
        self.assertNotIn("--downloader-args", ytdlp.cmd_descarga(["URL"], "x.%(ext)s", "720", "mp4"))



class AnclaSeguimiento(unittest.TestCase):
    def test_ejes(self):
        from videracatch import seguimiento
        r = seguimiento.Recorrido()
        r.poner_automatico([(0.0, 0.7, 0.3), (1.0, 0.7, 0.3)], 0.0, 1.0)
        rect = (0.1, 0.5, 0.2, 0.4)                       # encuadre más chico que el video
        libre = seguimiento.rect_en(r, 0.5, rect)
        self.assertAlmostEqual(libre[0], 0.6)
        self.assertAlmostEqual(libre[1], 0.1)
        r.ancla = "h"                                     # solo de lado a lado: la altura no cambia
        x, y, _w, _h = seguimiento.rect_en(r, 0.5, rect)
        self.assertAlmostEqual(x, 0.6)
        self.assertAlmostEqual(y, 0.5)
        r.ancla = "v"                                     # solo de arriba a abajo
        x, y, _w, _h = seguimiento.rect_en(r, 0.5, rect)
        self.assertAlmostEqual(x, 0.1)
        self.assertAlmostEqual(y, 0.1)
        r.limpiar()
        self.assertEqual(r.ancla, "v")                    # el ancla es una preferencia


if __name__ == "__main__":
    unittest.main()
