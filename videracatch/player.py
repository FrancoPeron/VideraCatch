"""Reproducción de la vista previa: video con ffmpeg (fotogramas crudos) + audio WAV con winsound."""

import itertools
import os
import subprocess
import threading
import time

from .config import FFMPEG, NO_WINDOW, TEMP_DIR

try:
    import winsound
except ImportError:          # fuera de Windows: reproducción sin sonido
    winsound = None

FPS_PREVIEW = 25
MAX_AUDIO_PREVIEW = 10 * 60  # segundos de audio que se preparan por reproducción
_contador = itertools.count()
_audio_lock = threading.Lock()   # winsound es global: una sola reproducción suena a la vez


class Reproduccion:
    """Video: ffmpeg entrega fotogramas crudos y Python marca el ritmo.
    Audio: se extrae el tramo exacto a WAV y lo reproduce Windows; así arrancan juntos."""

    def __init__(self, ruta, t0, t1, ancho, alto):
        self.t0 = t0
        self.size = (ancho, alto)
        self.frame = None
        self.n = 0
        self.terminado = False
        self._parado = False
        self._lock = threading.Lock()
        dur = max(0.1, t1 - t0)
        vf = (f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease,"
              f"pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2:color=black")
        self.video = subprocess.Popen(
            [FFMPEG, "-v", "error", "-ss", f"{t0:.3f}", "-i", ruta, "-t", f"{dur:.3f}",
             "-vf", vf, "-r", str(FPS_PREVIEW), "-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.wav = os.path.join(TEMP_DIR, f"audio_{next(_contador) % 4}.wav")
        self._args_audio = [FFMPEG, "-v", "error", "-y", "-ss", f"{t0:.3f}", "-i", ruta,
                            "-t", f"{min(dur, MAX_AUDIO_PREVIEW):.3f}", "-vn", "-ac", "2",
                            "-ar", "44100", "-c:a", "pcm_s16le", self.wav]
        self._audio_proc = None
        threading.Thread(target=self._correr, daemon=True).start()

    def _preparar_audio(self):
        if not winsound or self._parado:
            return False
        try:
            self._audio_proc = subprocess.Popen(self._args_audio, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            codigo = self._audio_proc.wait(timeout=60)
            return codigo == 0 and os.path.isfile(self.wav)
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _correr(self):
        tam = self.size[0] * self.size[1] * 3
        audio_ok = self._preparar_audio()
        buf = self.video.stdout.read(tam)          # primer fotograma (ya decodificado)
        if self._parado or not buf or len(buf) < tam:
            self.terminado = True
            return
        if audio_ok:
            with _audio_lock:                      # evita que suene después de parar()
                if not self._parado:
                    winsound.PlaySound(self.wav, winsound.SND_FILENAME | winsound.SND_ASYNC
                                       | winsound.SND_NODEFAULT)
        inicio = time.perf_counter()
        i = 0
        while not self._parado:
            with self._lock:
                self.frame = buf
                self.n = i + 1
            i += 1
            espera = inicio + i / FPS_PREVIEW - time.perf_counter()
            if espera > 0:
                time.sleep(espera)
            buf = self.video.stdout.read(tam)
            if not buf or len(buf) < tam:
                break
        self.terminado = True

    def ultimo(self):
        with self._lock:
            return self.frame, self.n

    def posicion(self):
        return self.t0 + max(0, self.n - 1) / FPS_PREVIEW

    def parar(self):
        with _audio_lock:
            self._parado = True
            if winsound:
                try:
                    winsound.PlaySound(None, 0)
                except RuntimeError:
                    pass
        for p in (self.video, self._audio_proc):
            if p is not None and p.poll() is None:
                try:
                    p.kill()
                except OSError:
                    pass


class PreEscucha:
    """Escucha previa de un tema: yt-dlp baja el audio por la salida estándar, ffmpeg toma un
    tramo y lo deja en WAV, y Windows lo reproduce. Los avisos llegan desde otro hilo."""

    DURACION = 30

    def __init__(self, cmd_ytdlp, desde, al_sonar, al_error):
        self.desde = max(0.0, desde)
        self.inicio = None                 # perf_counter() cuando empezó a sonar
        self.sonando = False
        self._parado = False
        self._procs = []
        self._cmd = cmd_ytdlp
        self._al_sonar, self._al_error = al_sonar, al_error
        self.wav = os.path.join(TEMP_DIR, f"escucha_{next(_contador) % 4}.wav")
        threading.Thread(target=self._correr, daemon=True).start()

    def _correr(self):
        try:
            dl = subprocess.Popen(self._cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  creationflags=NO_WINDOW)
            ff = subprocess.Popen([FFMPEG, "-v", "error", "-y", "-i", "-", "-ss", f"{self.desde:.2f}",
                                   "-t", str(self.DURACION), "-vn", "-ac", "2", "-ar", "44100",
                                   "-c:a", "pcm_s16le", self.wav],
                                  stdin=dl.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  creationflags=NO_WINDOW)
            dl.stdout.close()                  # ffmpeg es el único lector: al terminar, corta yt-dlp
            self._procs = [dl, ff]
            if self._parado:
                self._matar()
                return
            ok = ff.wait(timeout=180) == 0
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        self._matar()
        if self._parado:
            return
        if not ok or not winsound or not os.path.isfile(self.wav) or os.path.getsize(self.wav) < 1000:
            self._al_error()
            return
        with _audio_lock:
            if self._parado:
                return
            winsound.PlaySound(self.wav, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            self.inicio = time.perf_counter()
            self.sonando = True
        self._al_sonar()

    def progreso(self):
        """0 a 1 mientras suena; 1 o más cuando terminó."""
        if not self.inicio:
            return 0.0
        return (time.perf_counter() - self.inicio) / self.DURACION

    def _matar(self):
        for p in self._procs:
            if p.poll() is None:
                try:
                    p.kill()
                except OSError:
                    pass

    def parar(self):
        self._parado = True
        self._matar()
        with _audio_lock:
            if self.sonando and winsound:
                try:
                    winsound.PlaySound(None, 0)
                except RuntimeError:
                    pass
            self.sonando = False


class ReproduccionAudio:
    """Reproduce un tramo de un archivo de audio local (editor de la pestaña Audio).
    Extrae el tramo a WAV (rápido, es local) y lo reproduce Windows; la posición se mide con el reloj."""

    def __init__(self, ruta, t0, t1):
        self.t0, self.t1 = t0, t1
        self.inicio = None
        self.fallo = False
        self._parado = False
        self._proc = None
        self.wav = os.path.join(TEMP_DIR, f"audio_{next(_contador) % 4}.wav")
        self._args = [FFMPEG, "-v", "error", "-y", "-ss", f"{t0:.3f}", "-i", ruta,
                      "-t", f"{min(max(0.1, t1 - t0), MAX_AUDIO_PREVIEW):.3f}", "-vn", "-ac", "2",
                      "-ar", "44100", "-c:a", "pcm_s16le", self.wav]
        threading.Thread(target=self._correr, daemon=True).start()

    def _correr(self):
        try:
            self._proc = subprocess.Popen(self._args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          creationflags=NO_WINDOW)
            ok = self._proc.wait(timeout=60) == 0 and os.path.isfile(self.wav)
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        if self._parado:
            return
        if not ok or not winsound:
            self.fallo = True
            return
        with _audio_lock:
            if self._parado:
                return
            winsound.PlaySound(self.wav, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            self.inicio = time.perf_counter()

    def posicion(self):
        if self.inicio is None:
            return self.t0
        return min(self.t1, self.t0 + time.perf_counter() - self.inicio)

    @property
    def terminado(self):
        return self.fallo or (self.inicio is not None and self.posicion() >= self.t1)

    def parar(self):
        with _audio_lock:
            self._parado = True
            if winsound and self.inicio is not None:
                try:
                    winsound.PlaySound(None, 0)
                except RuntimeError:
                    pass
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.kill()
            except OSError:
                pass
