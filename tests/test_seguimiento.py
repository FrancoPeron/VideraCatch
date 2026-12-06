import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from videracatch import seguimiento as sg  # noqa: E402
from videracatch.config import FFMPEG  # noqa: E402


class TestRecorrido(unittest.TestCase):
    def test_vacio(self):
        r = sg.Recorrido()
        self.assertFalse(r)
        self.assertIsNone(r.centro(1.0))
        rect = (0.2, 0.0, 0.3, 1.0)
        self.assertEqual(sg.rect_en(r, 1.0, rect), rect)

    def test_automatico_y_manual(self):
        r = sg.Recorrido()
        muestras = [(i / 10, 0.2 + i / 100, 0.5) for i in range(31)]     # 0 a 3 s, de 0.2 a 0.5
        r.poner_automatico(muestras, 0.0, 3.0)
        self.assertEqual(r.tramos_automaticos(), [(0.0, 3.0)])
        self.assertAlmostEqual(r.centro(1.0)[0], 0.3, places=6)
        self.assertAlmostEqual(r.centro(10.0)[0], 0.5)                # después del final: el último
        r.poner_manual(1.5, 0.9, 0.5)                                # corrige alrededor de 1.5 s
        self.assertEqual(r.manuales(), [1.5])
        self.assertAlmostEqual(r.centro(1.5)[0], 0.9)
        self.assertFalse(any(abs(t - 1.5) < sg.VENTANA_MANUAL and not m for t, _x, _y, m in r.puntos))
        self.assertTrue(r.quitar_cerca(1.6, 0.3))
        self.assertEqual(r.manuales(), [])
        self.assertFalse(r.quitar_cerca(1.6, 0.3))

    def test_entre_puntos_suave(self):
        r = sg.Recorrido()
        r.poner_manual(0.0, 0.2, 0.5)
        r.poner_manual(2.0, 0.8, 0.5)
        self.assertAlmostEqual(r.centro(1.0)[0], 0.5)
        self.assertLess(r.centro(0.2)[0], 0.2 + 0.6 * 0.1)          # arranca despacio

    def test_rect_no_se_sale(self):
        r = sg.Recorrido()
        r.poner_manual(0.0, 0.99, 0.5)
        x, y, w, h = sg.rect_en(r, 0.0, (0.0, 0.0, 0.3, 1.0))
        self.assertAlmostEqual(x + w, 1.0)
        self.assertEqual((y, h), (0.0, 1.0))

    def test_suavizar(self):
        muestras = [(i / 30, 0.5 + (0.05 if i % 2 else -0.05), 0.5) for i in range(90)]
        lisas = sg.suavizar(muestras, 30)
        self.assertEqual(len(lisas), 90)
        self.assertLess(max(abs(x - 0.5) for _t, x, _y in lisas[10:-10]), 0.01)

    def test_comandos(self):
        r = sg.Recorrido()
        r.poner_manual(10.0, 0.25, 0.5)
        r.poner_manual(11.0, 0.75, 0.5)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "c.txt")
            cw, ch, x0, y0 = sg.escribir_comandos(ruta, r, (0.0, 0.0, 0.3164, 1.0), 10.0, 1.0, 10, 640, 360)
            with open(ruta, encoding="utf-8") as f:
                lineas = f.read().splitlines()
        self.assertEqual((cw, ch), (202, 360))
        self.assertEqual(len(lineas), 11)
        self.assertTrue(lineas[0].startswith("0.0000 crop x "))
        xs = [int(l.split("crop x ")[1].split(",")[0]) for l in lineas]
        self.assertEqual(xs[0], x0)
        self.assertEqual(xs, sorted(xs))                            # va de izquierda a derecha
        self.assertLessEqual(max(xs), 640 - cw)
        filtro = sg.filtro_recorte_movil(r"C:\Temp\c.txt", cw, ch, x0, y0)
        self.assertIn(r"C\:/Temp/c.txt", filtro)
        self.assertIn("exact=1", filtro)


@unittest.skipUnless(os.path.isfile(FFMPEG) and sg.disponible(), "hace falta ffmpeg y OpenCV")
class TestSeguirDeVerdad(unittest.TestCase):
    """Un cuadrado que cruza la imagen: el seguimiento tiene que acompañarlo y el recorte final
    tiene que moverse con él."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.video = os.path.join(cls.dir.name, "cuadrado.mp4")
        # Fondo con textura (para que no sea todo liso) y un cuadrado naranja que va de x=40 a x=520
        subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc2=s=640x360:r=25:d=4,hue=s=0.25", "-f", "lavfi", "-i",
                        "color=c=orange:s=60x60:r=25:d=4",
                        "-filter_complex", "[0][1]overlay=x='40+t*120':y=150",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", cls.video],
                       check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_sigue_el_cuadrado(self):
        caja = (100 / 640, 150 / 360, 60 / 640, 60 / 360)          # en t=0.5 el cuadrado está en x=100
        res = sg.seguir(FFMPEG, self.video, 0.5, caja, 0.0, 3.5)
        m = res["muestras"]
        self.assertGreater(len(m), 60)
        self.assertLess(m[0][0], 0.1)
        self.assertGreater(m[-1][0], 3.3)
        for t, cx, cy in m[::10]:
            esperado = (40 + t * 120 + 30) / 640
            self.assertAlmostEqual(cx, esperado, delta=0.03, msg=f"t={t:.2f}")
            self.assertAlmostEqual(cy, 180 / 360, delta=0.04)

    def test_no_se_corta_si_lo_tapan_un_momento(self):
        """El cuadrado desaparece 0,4 s (algo pasa por delante): el seguimiento sigue después."""
        video = os.path.join(self.dir.name, "tapado.mp4")
        subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc2=s=640x360:r=25:d=4,hue=s=0.25", "-f", "lavfi", "-i",
                        "color=c=orange:s=60x60:r=25:d=4", "-filter_complex",
                        "[0][1]overlay=x='40+t*120':y=150:enable='not(between(t,1.6,2.0))'",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", video], check=True, capture_output=True)
        caja = (100 / 640, 150 / 360, 60 / 640, 60 / 360)
        res = sg.seguir(FFMPEG, video, 0.5, caja, 0.0, 3.8)
        self.assertEqual(res["adelante"][0], "fin")
        t, cx, _ = res["muestras"][-1]
        self.assertGreater(t, 3.5)
        self.assertAlmostEqual(cx, (40 + t * 120 + 30) / 640, delta=0.04)

    def test_recorte_final_se_mueve(self):
        r = sg.Recorrido()
        r.poner_automatico([(t / 25, (40 + t / 25 * 120 + 30) / 640, 0.5) for t in range(101)], 0, 4)
        rect = (0.0, 0.0, 0.3164, 1.0)
        comandos = os.path.join(self.dir.name, "c.txt")
        iw, ih, desfase = sg.medidas(FFMPEG, self.video)
        cw, ch, x0, y0 = sg.escribir_comandos(comandos, r, rect, 0.0, 4.0, sg.fps_de(FFMPEG, self.video),
                                              iw, ih, desfase)
        salida = os.path.join(self.dir.name, "movil.mp4")
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", self.video, "-vf",
                        sg.filtro_recorte_movil(comandos, cw, ch, x0, y0), "-c:v", "libx264", salida],
                       check=True, capture_output=True)
        self.assertEqual(sg.medidas(FFMPEG, salida)[:2], (202, 360))
        # En el recorte, el cuadrado naranja queda siempre cerca del centro
        import numpy as np
        for t in (0.5, 2.0, 3.5):
            crudo = subprocess.run([FFMPEG, "-v", "error", "-ss", str(t), "-i", salida, "-frames:v", "1",
                                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
            img = np.frombuffer(crudo, np.uint8).reshape(360, 202, 3).astype(int)
            naranja = (img[:, :, 0] > 200) & (img[:, :, 1] > 100) & (img[:, :, 1] < 200) & (img[:, :, 2] < 80)
            xs = np.nonzero(naranja)[1]
            self.assertGreater(len(xs), 500, f"t={t}")
            self.assertAlmostEqual(xs.mean(), 101, delta=12, msg=f"t={t}")


if __name__ == "__main__":
    unittest.main()


class TestCortes(unittest.TestCase):
    """Cambios de plano: solo cuentan los de verdad (no un flash, la luz, algo que pasa o un paneo)."""

    @staticmethod
    def _escena(semilla, ancho=480, alto=270):
        import numpy as np
        import cv2
        rng = np.random.default_rng(semilla)
        img = rng.integers(0, 255, (alto // 8, ancho // 8, 3), dtype=np.uint8)
        return cv2.resize(img, (ancho, alto), interpolation=cv2.INTER_CUBIC)

    def _cortes(self, cuadros):
        c = sg._Cortes()
        return [r[0] for k, f in enumerate(cuadros) if (r := c.ver(k, f, k)) is not None]

    def test_corte_de_verdad(self):
        a, b = self._escena(1), self._escena(2)
        self.assertEqual(self._cortes([a] * 10 + [b] * 10), [10])

    def test_flash_y_luz_no_son_cortes(self):
        import numpy as np
        a = self._escena(1)
        flash = np.clip(a.astype(int) + 140, 0, 255).astype(np.uint8)
        oscuro = (a * 0.55 + 10).astype(np.uint8)
        self.assertEqual(self._cortes([a] * 8 + [flash] * 2 + [a] * 5 + [oscuro] * 10), [])

    def test_algo_que_pasa_por_delante(self):
        a = self._escena(1)
        cuadros = []
        for k in range(12):
            f = a.copy()
            x = 60 * k - 120
            f[:, max(0, x):max(0, x + 140)] = 0                    # una franja negra que cruza
            cuadros.append(f)
        self.assertEqual(self._cortes([a] * 5 + cuadros + [a] * 5), [])

    def test_paneo_rapido(self):
        import numpy as np
        ancho = self._escena(3, ancho=2400)
        cuadros = [ancho[:, x:x + 480] for x in range(0, 1900, 70)]   # 70 px por cuadro
        self.assertEqual(self._cortes(cuadros), [])

    def test_imagen_lisa(self):
        import numpy as np
        a = self._escena(1)
        negro = np.zeros_like(a)
        # Un fundido a negro y una toma nueva: es un cambio de plano (al llegar al negro)
        self.assertEqual(len(self._cortes([a] * 6 + [negro] * 6 + [self._escena(4)] * 6)), 2)


class TestPersona(unittest.TestCase):
    """Reencontrar a la persona marcada entre las que ve el detector."""

    def _cuadro(self, personas):
        import numpy as np
        img = np.full((270, 480, 3), 90, np.uint8)
        img[::7] = 60                                               # algo de textura de fondo
        for (x, y, w, h), color in personas:
            img[y:y + h // 2, x:x + w] = color                      # remera
            img[y + h // 2:y + h, x:x + w] = (120, 60, 20)          # pantalón (igual en todos)
        return img

    def test_marcar_la_cara_y_reponerla(self):
        cuadro = self._cuadro([((100, 40, 60, 180), (0, 0, 220))])
        p = sg._Persona(cuadro, (115, 40, 30, 40), [(100, 40, 60, 180, 0.8)])     # solo la cabeza
        self.assertTrue(p)
        x, y, w, h = p.marcado_en((300, 60, 120, 180))                            # más ancha
        self.assertAlmostEqual(x, 330)
        self.assertAlmostEqual(w, 60)
        self.assertAlmostEqual(y, 60)
        self.assertEqual(tuple(round(v) for v in p.persona_de((330, 60, 60, 40))), (300, 60, 120, 180))

    def test_no_es_persona(self):
        cuadro = self._cuadro([((100, 40, 60, 180), (0, 0, 220))])
        self.assertFalse(sg._Persona(cuadro, (300, 100, 50, 50), [(100, 40, 60, 180, 0.8)]))

    def test_reencuentra_por_la_ropa(self):
        roja, verde = (0, 0, 220), (0, 200, 0)
        antes = self._cuadro([((100, 40, 60, 180), roja), ((200, 40, 60, 180), verde)])
        p = sg._Persona(antes, (100, 40, 60, 180), [(100, 40, 60, 180, 0.8), (200, 40, 60, 180, 0.8)])
        # Se cruzaron: la verde quedó más cerca de donde estaba la roja
        despues = self._cuadro([((130, 50, 60, 180), verde), ((260, 50, 60, 180), roja)])
        caja = p.buscar(despues, [(130, 50, 60, 180, 0.8), (260, 50, 60, 180, 0.8)], 480)
        self.assertIsNotNone(caja)
        self.assertAlmostEqual(caja[0], 260)
        # Si no hay nadie parecido, no inventa
        otro = self._cuadro([((130, 50, 60, 180), verde)])
        self.assertIsNone(p.buscar(otro, [(130, 50, 60, 180, 0.8)], 480))

    def test_corrige_al_seguidor(self):
        roja, verde = (0, 0, 220), (0, 200, 0)
        antes = self._cuadro([((100, 40, 60, 180), roja)])
        p = sg._Persona(antes, (100, 40, 60, 180), [(100, 40, 60, 180, 0.8)])
        # El seguidor se «pegó» al fondo (caja enorme), la persona siguió de largo
        despues = self._cuadro([((125, 45, 50, 150), roja), ((330, 40, 60, 180), verde)])
        caja = p.corregir(despues, [(125, 45, 50, 150, 0.7), (330, 40, 60, 180, 0.8)],
                          (60, 0, 300, 260), 480)
        self.assertIsNotNone(caja)
        self.assertAlmostEqual(caja[0], 125)
        # Lejos o con otra ropa, no la «corrige» a cualquiera
        lejos = self._cuadro([((330, 40, 60, 180), verde)])
        self.assertIsNone(p.corregir(lejos, [(330, 40, 60, 180, 0.8)], (60, 0, 300, 260), 480))

    def test_detector_carga(self):
        import numpy as np
        d = sg._nuevo_detector()
        if d is None:
            self.skipTest("sin modelo del detector")
        self.assertEqual(d.personas(np.zeros((270, 480, 3), np.uint8)), [])


class TestCorreccion(unittest.TestCase):
    """Qué parte del re-seguimiento desde una corrección reemplaza a lo que había."""

    def setUp(self):
        from videracatch.app import VideraCatch
        self.f = VideraCatch._hasta_coincidir
        # Seguido de 0 a 3 s en x = 0.2 + 0.1 t
        self.antes = [(i / 25, 0.2 + 0.1 * i / 25, 0.5, False) for i in range(76)]

    def test_en_un_hueco_no_pisa_lo_seguido(self):
        nuevas = [(i / 25, 0.9, 0.5) for i in range(151)]                   # 0 a 6 s, otra cosa
        quedan = self.f(nuevas, (4.0, 0.9, 0.5, self.antes), 25)
        self.assertGreater(min(m[0] for m in quedan), 3.0)
        self.assertAlmostEqual(max(m[0] for m in quedan), 6.0)

    def test_adentro_hasta_que_coincide(self):
        # El nuevo coincide con el viejo hasta 1.5 s y después se aparta (lo viejo se había desviado)
        nuevas = [(i / 25, 0.2 + 0.1 * i / 25 + (0.2 if i / 25 > 1.5 else 0), 0.5) for i in range(76)]
        quedan = self.f(nuevas, (2.5, 0.65, 0.5, self.antes), 25)
        self.assertGreater(min(m[0] for m in quedan), 1.0)
        self.assertLess(min(m[0] for m in quedan), 1.6)

    def test_adentro_sin_coincidir_tope_de_2_s(self):
        nuevas = [(i / 25, 0.9, 0.5) for i in range(76)]
        quedan = self.f(nuevas, (2.8, 0.9, 0.5, self.antes), 25)
        self.assertAlmostEqual(min(m[0] for m in quedan), 0.8, delta=0.05)
