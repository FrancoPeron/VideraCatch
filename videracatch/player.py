"""Reproducción de la vista previa: video con ffmpeg (fotogramas crudos) + audio WAV con winsound
(en Mac, afplay y sounddevice hacen lo mismo)."""

import itertools
import os
import subprocess
import threading
import time

from .config import FFMPEG, NO_WINDOW, TEMP_DIR

try:
    import winsound
except ImportError:          # fuera de Windows: afplay (Mac) imita lo poco que se usa de winsound
    import shutil

    class _WinsoundMac:
        """PlaySound(archivo, flags) suena en segundo plano; PlaySound(None, 0) lo corta.
        Igual que winsound, hay un solo sonido a la vez."""
        SND_FILENAME, SND_ASYNC, SND_NODEFAULT = 0x20000, 0x1, 0x2
        _proc = None

        def PlaySound(self, archivo, _flags):
            if self._proc is not None and self._proc.poll() is None:
                self._proc.kill()
            self._proc = None
            if archivo:
                self._proc = subprocess.Popen(["afplay", archivo], stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL)

    winsound = _WinsoundMac() if shutil.which("afplay") else None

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


# ── Reproducción desde internet (vista previa sin bajar nada) ─────────────

class _SalidaWaveOut:
    """Audio PCM 16 bits estéreo a 44,1 kHz por waveOut de Windows, a medida que llega
    (winsound solo reproduce archivos enteros). posicion() es el reloj de lo que ya sonó."""

    TASA = 44100
    BLOQUE = 44100 * 4 // 10          # 0,1 s por búfer
    BUFERES = 8

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self._ct = ctypes
        self.winmm = ctypes.WinDLL("winmm")

        class WAVEFORMATEX(ctypes.Structure):
            _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD),
                        ("nSamplesPerSec", wintypes.DWORD), ("nAvgBytesPerSec", wintypes.DWORD),
                        ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD),
                        ("cbSize", wintypes.WORD)]

        class WAVEHDR(ctypes.Structure):
            _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.DWORD),
                        ("dwBytesRecorded", wintypes.DWORD), ("dwUser", ctypes.c_size_t),
                        ("dwFlags", wintypes.DWORD), ("dwLoops", wintypes.DWORD),
                        ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]

        class MMTIME(ctypes.Structure):
            _fields_ = [("wType", wintypes.UINT), ("u", wintypes.DWORD * 2)]

        self.WAVEHDR, self.MMTIME = WAVEHDR, MMTIME
        fmt = WAVEFORMATEX(1, 2, self.TASA, self.TASA * 4, 4, 16, 0)
        self.h = ctypes.c_void_p()
        if self.winmm.waveOutOpen(ctypes.byref(self.h), ctypes.c_uint(0xFFFFFFFF), ctypes.byref(fmt),
                                  None, None, 0) != 0:
            raise OSError("No se pudo abrir la salida de audio")
        self._libres = []
        self._usados = []                 # [(hdr, datos)] en reproducción
        self.escrito = 0

    def escribir(self, datos):
        """Encola un bloque; espera si ya hay BUFERES sonando."""
        ct = self._ct
        while len(self._usados) >= self.BUFERES:
            self._reciclar()
            if len(self._usados) >= self.BUFERES:
                time.sleep(0.01)
        buf = ct.create_string_buffer(datos, len(datos))
        hdr = self.WAVEHDR()
        hdr.lpData = ct.cast(buf, ct.c_void_p)
        hdr.dwBufferLength = len(datos)
        self.winmm.waveOutPrepareHeader(self.h, ct.byref(hdr), ct.sizeof(hdr))
        self.winmm.waveOutWrite(self.h, ct.byref(hdr), ct.sizeof(hdr))
        self._usados.append((hdr, buf))
        self.escrito += len(datos)

    def _reciclar(self):
        ct = self._ct
        while self._usados and self._usados[0][0].dwFlags & 1:          # WHDR_DONE
            hdr, _buf = self._usados.pop(0)
            self.winmm.waveOutUnprepareHeader(self.h, ct.byref(hdr), ct.sizeof(hdr))

    def pendiente(self):
        self._reciclar()
        return bool(self._usados)

    def posicion(self):
        t = self.MMTIME()
        t.wType = 4                                                       # TIME_BYTES
        self.winmm.waveOutGetPosition(self.h, self._ct.byref(t), self._ct.sizeof(t))
        return t.u[0] / (self.TASA * 4)

    def cerrar(self):
        ct = self._ct
        self.winmm.waveOutReset(self.h)
        for hdr, _buf in self._usados:
            self.winmm.waveOutUnprepareHeader(self.h, ct.byref(hdr), ct.sizeof(hdr))
        self._usados = []
        self.winmm.waveOutClose(self.h)


class _SalidaSD:
    """La misma salida que _SalidaWaveOut, con sounddevice (PortAudio) para Mac y Linux:
    el callback toma lo encolado y lleva la cuenta de lo que ya pasó a los parlantes."""

    TASA = _SalidaWaveOut.TASA
    BLOQUE = _SalidaWaveOut.BLOQUE
    BUFERES = _SalidaWaveOut.BUFERES

    def __init__(self):
        try:
            import sounddevice as sd
            self._buf = bytearray()
            self._lock = threading.Lock()
            self.consumido = 0
            self.escrito = 0
            self._st = sd.RawOutputStream(samplerate=self.TASA, channels=2, dtype="int16",
                                          callback=self._cb)
            self._st.start()
        except Exception as e:                       # sin PortAudio o sin dispositivo
            raise OSError(f"No se pudo abrir la salida de audio: {e}") from e

    def _cb(self, salida, _cuadros, _tiempo, _estado):
        n = len(salida)
        with self._lock:
            k = min(n, len(self._buf))
            salida[:k] = self._buf[:k]
            del self._buf[:k]
            self.consumido += k
        if k < n:
            salida[k:] = b"\0" * (n - k)

    def escribir(self, datos):
        while len(self._buf) >= self.BLOQUE * self.BUFERES:
            time.sleep(0.01)
        with self._lock:
            self._buf += datos
        self.escrito += len(datos)

    def pendiente(self):
        return bool(self._buf)

    def posicion(self):
        return max(0.0, self.consumido / (self.TASA * 4) - self._st.latency)

    def cerrar(self):
        try:
            self._st.stop()
            self._st.close()
        except Exception as e:
            raise OSError(str(e)) from e


_SalidaAudio = _SalidaWaveOut if os.name == "nt" else _SalidaSD


class ReproduccionStream:
    """Como Reproduccion, pero leyendo de links directos (sin bajar el video antes): ffmpeg
    decodifica el video desde `video` y el audio desde `audio` (puede ser el mismo link). El audio
    suena a medida que llega y los cuadros siguen su reloj (si un cuadro llega tarde, se saltea)."""

    def __init__(self, video, audio, agente, t0, t1, ancho, alto):
        self.t0, self.t1 = t0, t1
        self.size = (ancho, alto)
        self.frame = None
        self.n = 0
        self.terminado = False
        self.cargando = True              # hasta que arranca (lee de internet)
        self._parado = False
        self._reloj = None                # fn() -> segundos desde t0
        self._lock = threading.Lock()
        dur = max(0.1, t1 - t0)
        red = ["-reconnect", "1", "-reconnect_streamed", "1"] + (["-user_agent", agente] if agente else [])
        vf = (f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease,"
              f"pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2:color=black")
        self.video = subprocess.Popen(
            [FFMPEG, "-v", "error", *red, "-ss", f"{t0:.3f}", "-i", video, "-t", f"{dur:.3f}",
             "-vf", vf, "-r", str(FPS_PREVIEW), "-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.audio = None
        if audio:
            self.audio = subprocess.Popen(
                [FFMPEG, "-v", "error", *red, "-ss", f"{t0:.3f}", "-i", audio, "-t", f"{dur:.3f}",
                 "-vn", "-ac", "2", "-ar", "44100", "-f", "s16le", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self._sonando = threading.Event()
        threading.Thread(target=self._correr_audio, daemon=True).start()
        threading.Thread(target=self._correr_video, daemon=True).start()

    def _correr_audio(self):
        salida = None
        try:
            if self.audio is None:
                return
            salida = _SalidaAudio()
            primero = True
            while not self._parado:
                datos = self.audio.stdout.read(_SalidaAudio.BLOQUE)
                if not datos:
                    break
                datos = datos[:len(datos) // 4 * 4]
                if datos:
                    salida.escribir(datos)
                if primero:
                    primero = False
                    self._reloj = salida.posicion
                    self._sonando.set()
            while not self._parado and salida.pendiente():
                time.sleep(0.02)
        except (OSError, AttributeError, ValueError):
            pass
        finally:
            self._sonando.set()               # sin audio: el video sigue con el reloj normal
            if salida is not None:
                try:
                    salida.cerrar()
                except OSError:
                    pass

    def _correr_video(self):
        tam = self.size[0] * self.size[1] * 3
        buf = self.video.stdout.read(tam)
        if self._parado or not buf or len(buf) < tam:
            self.terminado = True
            return
        self._sonando.wait(timeout=8)
        self.cargando = False
        if self._reloj is None:
            inicio = time.perf_counter()
            self._reloj = lambda: time.perf_counter() - inicio
        i = 0
        while not self._parado:
            ahora = self._reloj()
            if i / FPS_PREVIEW <= ahora + 0.02:
                if (i + 1) / FPS_PREVIEW > ahora or i == 0:          # a tiempo: se muestra
                    with self._lock:
                        self.frame = buf
                        self.n = i + 1
                i += 1
                buf = self.video.stdout.read(tam)
                if not buf or len(buf) < tam:
                    break
            else:
                time.sleep(min(0.02, i / FPS_PREVIEW - ahora))
        self.terminado = True

    def ultimo(self):
        with self._lock:
            return self.frame, self.n

    def posicion(self):
        return self.t0 + max(0, self.n - 1) / FPS_PREVIEW

    def parar(self):
        self._parado = True
        for p in (self.video, self.audio):
            if p is not None and p.poll() is None:
                try:
                    p.kill()
                except OSError:
                    pass


class StreamAudio:
    """Escucha un tema desde un link directo, sin bajarlo (vista previa de la pestaña Audio).
    Mismas propiedades que ReproduccionAudio: inicio (None hasta que suena), posicion(), terminado."""

    def __init__(self, url, t0, t1, agente=None):
        self.t0, self.t1 = t0, t1
        self.inicio = None
        self.fallo = False
        self._fin = False
        self._parado = False
        self._salida = None
        red = ["-reconnect", "1", "-reconnect_streamed", "1"] + (["-user_agent", agente] if agente else [])
        self._proc = subprocess.Popen(
            [FFMPEG, "-v", "error", *red, "-ss", f"{max(0.0, t0):.3f}", "-i", url,
             "-t", f"{max(0.1, t1 - t0):.3f}", "-vn", "-ac", "2", "-ar", "44100", "-f", "s16le", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        threading.Thread(target=self._correr, daemon=True).start()

    def _correr(self):
        try:
            salida = _SalidaAudio()
        except OSError:
            self.fallo = True
            return
        self._salida = salida
        try:
            while not self._parado:
                datos = self._proc.stdout.read(_SalidaAudio.BLOQUE)
                if not datos:
                    break
                datos = datos[:len(datos) // 4 * 4]
                if datos:
                    salida.escribir(datos)
                    if self.inicio is None:
                        self.inicio = time.perf_counter()
            while not self._parado and salida.pendiente():
                time.sleep(0.02)
        except (OSError, ValueError, AttributeError):
            pass
        finally:
            if self.inicio is None and not self._parado:
                self.fallo = True
            self._fin = True
            try:
                salida.cerrar()
            except OSError:
                pass

    def posicion(self):
        s = self._salida
        if self.inicio is None or s is None or self._fin:
            return self.t0 if self.inicio is None else self.t1
        try:
            return min(self.t1, self.t0 + s.posicion())
        except OSError:
            return self.t0

    @property
    def terminado(self):
        return self.fallo or self._fin

    def parar(self):
        self._parado = True
        s = self._salida
        if s is not None and not self._fin:
            try:
                s.winmm.waveOutReset(s.h)          # que se calle ya, sin esperar los búferes
            except OSError:
                pass
        if self._proc.poll() is None:
            try:
                self._proc.kill()
            except OSError:
                pass
