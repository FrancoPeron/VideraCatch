"""Cuenta de YouTube: inicio de sesión en una ventana propia del navegador y exportación de cookies.

Se abre Chrome / Edge / Brave con un perfil aparte (no toca el del usuario) y el puerto de
depuración activo. Mientras la ventana está abierta se leen las cookies por DevTools: apenas
aparece la sesión de YouTube se guardan en formato Netscape (lo que lee yt-dlp con --cookies)
y se cierra la ventana. Así no hace falta descifrar la base de cookies del navegador, que
Chrome y Edge ya no dejan leer.
"""

import base64
import configparser
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import tempfile
import time
import urllib.request

from .config import CONFIG_DIR
from .plataforma import ES_MAC, ES_WIN, NO_WINDOW

if ES_WIN:
    import winreg

PERFIL_DIR = os.path.join(CONFIG_DIR, "navegador")
COOKIES_TXT = os.path.join(CONFIG_DIR, "youtube_cookies.txt")
URL_LOGIN = ("https://accounts.google.com/ServiceLogin?service=youtube&hl=es"
             "&continue=https%3A%2F%2Fwww.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue"
             "%26next%3D%252F")
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")

# Navegadores. Los de tipo Chromium se leen por DevTools; los de tipo Firefox (Firefox, Zen,
# LibreWolf, Floorp…) guardan las cookies sin cifrar en cookies.sqlite y se leen de ahí.
_CONOCIDOS = [
    ("Chrome", [r"Google\Chrome\Application\chrome.exe"]),
    ("Edge", [r"Microsoft\Edge\Application\msedge.exe"]),
    ("Brave", [r"BraveSoftware\Brave-Browser\Application\brave.exe"]),
    ("Opera", [r"Programs\Opera\opera.exe", r"Opera\opera.exe"]),
    ("Opera GX", [r"Programs\Opera GX\opera.exe", r"Opera GX\opera.exe"]),
    ("Vivaldi", [r"Vivaldi\Application\vivaldi.exe"]),
    ("Firefox", [r"Mozilla Firefox\firefox.exe"]),
    ("Zen", [r"Zen Browser\zen.exe"]),
    ("LibreWolf", [r"LibreWolf\librewolf.exe"]),
    ("Floorp", [r"Ablaze Floorp\floorp.exe"]),
]
_NO_SIRVEN = ("iexplore.exe",)

# En Mac: (nombre, app dentro de /Applications, ejecutable dentro de Contents/MacOS)
_CONOCIDOS_MAC = [
    ("Chrome", "Google Chrome.app", "Google Chrome"),
    ("Edge", "Microsoft Edge.app", "Microsoft Edge"),
    ("Brave", "Brave Browser.app", "Brave Browser"),
    ("Opera", "Opera.app", "Opera"),
    ("Opera GX", "Opera GX.app", "Opera"),
    ("Vivaldi", "Vivaldi.app", "Vivaldi"),
    ("Arc", "Arc.app", "Arc"),
    ("Firefox", "Firefox.app", "firefox"),
    ("Zen", "Zen.app", "zen"),
    ("Zen", "Zen Browser.app", "zen"),
    ("LibreWolf", "LibreWolf.app", "librewolf"),
    ("Floorp", "Floorp.app", "floorp"),
]


def _exe_de_comando(cmd):
    cmd = (cmd or "").strip()
    if cmd.startswith('"'):
        return cmd[1:].split('"', 1)[0]
    m = re.match(r"(.+?\.exe)", cmd, re.I)
    return m.group(1) if m else cmd


def tipo_de(exe):
    """'firefox' o 'chromium' según los archivos que acompañan al ejecutable."""
    carpeta = os.path.dirname(exe)
    recursos = os.path.join(os.path.dirname(carpeta), "Resources")      # dentro de una .app de Mac
    if any(os.path.isfile(os.path.join(c, f)) for c in (carpeta, recursos)
           for f in ("application.ini", "omni.ja")):
        return "firefox"
    return "chromium"


def _registrados():
    """(nombre, exe) de los navegadores que Windows tiene registrados."""
    salida = []
    if not ES_WIN:
        return salida
    for hive, base in ((winreg.HKEY_CURRENT_USER, r"SOFTWARE\Clients\StartMenuInternet"),
                       (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Clients\StartMenuInternet"),
                       (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Clients\StartMenuInternet")):
        try:
            with winreg.OpenKey(hive, base) as raiz:
                for i in range(winreg.QueryInfoKey(raiz)[0]):
                    clave = winreg.EnumKey(raiz, i)
                    try:
                        with winreg.OpenKey(raiz, clave) as k:
                            nombre = winreg.QueryValue(k, None) or clave
                        with winreg.OpenKey(raiz, clave + r"\shell\open\command") as k:
                            exe = _exe_de_comando(winreg.QueryValue(k, None))
                        salida.append((nombre, exe))
                    except OSError:
                        pass
        except OSError:
            pass
    return salida


def _predeterminado():
    """Ruta del navegador predeterminado de Windows (o None)."""
    if not ES_WIN:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations"
                                                      r"\UrlAssociations\https\UserChoice") as k:
            progid = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r"\shell\open\command") as k:
            return _exe_de_comando(winreg.QueryValue(k, None))
    except OSError:
        return None


def navegadores():
    """Navegadores instalados que sirven para iniciar sesión, el predeterminado primero:
    [{'nombre', 'ruta', 'tipo', 'predeterminado'}]."""
    vistos, lista = set(), []

    def agregar(nombre, exe):
        if not exe or not os.path.isfile(exe) or os.path.basename(exe).lower() in _NO_SIRVEN:
            return
        clave = os.path.normcase(os.path.abspath(exe))
        if clave in vistos:
            return
        vistos.add(clave)
        lista.append({"nombre": nombre, "ruta": exe, "tipo": tipo_de(exe), "predeterminado": False})

    for nombre, exe in _registrados():
        agregar(nombre, exe)
    if ES_MAC:
        for raiz in ("/Applications", os.path.expanduser("~/Applications")):
            for nombre, app, exe in _CONOCIDOS_MAC:
                agregar(nombre, os.path.join(raiz, app, "Contents", "MacOS", exe))
    else:
        raices = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for nombre, rels in _CONOCIDOS:
            for raiz in filter(None, raices):
                for r in rels:
                    agregar(nombre, os.path.join(raiz, r))
    defecto = _predeterminado()
    if defecto:
        d = os.path.normcase(os.path.abspath(defecto))
        for nav in lista:
            if os.path.normcase(os.path.abspath(nav["ruta"])) == d:
                nav["predeterminado"] = True
        lista.sort(key=lambda n: not n["predeterminado"])
    return lista


# ── DevTools (WebSocket mínimo, sin dependencias) ─────────────────────────

class _DevTools:
    def __init__(self, puerto, ruta, timeout=10):
        self.s = socket.create_connection(("127.0.0.1", puerto), timeout=timeout)
        clave = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {ruta} HTTP/1.1\r\nHost: 127.0.0.1:{puerto}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {clave}\r\n"
                        "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            self._recv()
        cabecera, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101" not in cabecera.split(b"\r\n")[0]:
            raise ConnectionError("DevTools rechazó la conexión")
        self.n = 0

    def _recv(self):
        c = self.s.recv(65536)
        if not c:
            raise ConnectionError("el navegador se cerró")
        self.buf += c

    def _leer(self, n):
        while len(self.buf) < n:
            self._recv()
        d, self.buf = self.buf[:n], self.buf[n:]
        return d

    def _enviar(self, texto):
        datos, m = texto.encode(), os.urandom(4)
        n = len(datos)
        cab = bytearray([0x81])
        if n < 126:
            cab.append(0x80 | n)
        elif n < 65536:
            cab += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            cab += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.s.sendall(bytes(cab) + m + bytes(b ^ m[i % 4] for i, b in enumerate(datos)))

    def _mensaje(self):
        partes = []
        while True:
            b1, b2 = self._leer(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._leer(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._leer(8))[0]
            mascara = self._leer(4) if b2 & 0x80 else None
            d = self._leer(n)
            if mascara:
                d = bytes(x ^ mascara[i % 4] for i, x in enumerate(d))
            op = b1 & 0x0F
            if op == 8:
                raise ConnectionError("el navegador se cerró")
            if op in (0, 1, 2):
                partes.append(d)
                if b1 & 0x80:
                    return b"".join(partes).decode("utf-8", "replace")

    def llamar(self, metodo, **params):
        self.n += 1
        self._enviar(json.dumps({"id": self.n, "method": metodo, "params": params}))
        while True:
            r = json.loads(self._mensaje())
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError(r["error"].get("message", "error de DevTools"))
                return r.get("result", {})

    def cerrar(self):
        try:
            self.s.close()
        except OSError:
            pass


def _conectar(proc, espera=20):
    """Se conecta al navegador recién abierto (lee el puerto de DevToolsActivePort)."""
    archivo = os.path.join(PERFIL_DIR, "DevToolsActivePort")
    fin = time.time() + espera
    while time.time() < fin:
        try:
            with open(archivo, encoding="utf-8") as f:
                puerto, ruta = f.read().split()[:2]
            return _DevTools(int(puerto), ruta)
        except (OSError, ValueError, ConnectionError):
            if proc.poll() not in (None, 0):
                break
            time.sleep(0.3)
    raise ConnectionError("No se pudo conectar con el navegador.")


# ── Cookies ───────────────────────────────────────────────────────────────

def _de_youtube(c):
    return c["domain"].lstrip(".").endswith(("youtube.com", "google.com"))


def con_sesion(cookies):
    nombres = {c["name"] for c in cookies if c["domain"].lstrip(".").endswith("youtube.com")}
    return "LOGIN_INFO" in nombres and bool(nombres & {"SAPISID", "__Secure-3PAPISID"})


def escribir_netscape(cookies, ruta=COOKIES_TXT):
    lineas = ["# Netscape HTTP Cookie File", "# Exportado por VideraCatch", ""]
    for c in cookies:
        if not _de_youtube(c):
            continue
        dominio = c["domain"]
        expira = 0 if c.get("session") or c.get("expires", -1) < 0 else int(c["expires"])
        lineas.append("\t".join([dominio, "TRUE" if dominio.startswith(".") else "FALSE", c.get("path", "/"),
                                 "TRUE" if c.get("secure") else "FALSE", str(expira), c["name"], c["value"]]))
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lineas) + "\n")
    os.replace(tmp, ruta)


def leer_netscape(ruta=COOKIES_TXT):
    """{nombre: valor} de las cookies de youtube.com del archivo exportado."""
    salida = {}
    try:
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                partes = linea.rstrip("\n").split("\t")
                if len(partes) == 7 and partes[0].lstrip(".").endswith("youtube.com"):
                    salida[partes[5]] = partes[6]
    except OSError:
        pass
    return salida


def hay_sesion():
    return os.path.isfile(COOKIES_TXT)


def iniciar_sesion(nav, cancelado, limite=900):
    """Abre la ventana de inicio de sesión del navegador elegido y espera.
    Devuelve True si se guardó la sesión. `cancelado` es un threading.Event."""
    if nav["tipo"] == "firefox":
        return _sesion_firefox(nav["ruta"], cancelado, limite)
    return _login_chromium(nav["ruta"], cancelado, limite)


def _login_chromium(exe, cancelado, limite):
    os.makedirs(PERFIL_DIR, exist_ok=True)
    proc = subprocess.Popen([exe, f"--user-data-dir={PERFIL_DIR}", "--remote-debugging-port=0",
                             "--no-first-run", "--no-default-browser-check", "--disable-sync",
                             "--new-window", URL_LOGIN])
    dt = _conectar(proc)
    guardado = False
    try:
        fin = time.time() + limite
        while time.time() < fin and not cancelado.is_set():
            cookies = dt.llamar("Storage.getCookies").get("cookies", [])
            if con_sesion(cookies):
                time.sleep(2.5)                     # deja que YouTube termine de poner sus cookies
                cookies = dt.llamar("Storage.getCookies").get("cookies", cookies)
                escribir_netscape(cookies)
                guardado = True
                break
            time.sleep(1.2)
    except (ConnectionError, OSError):
        pass                                        # el usuario cerró la ventana
    finally:
        try:
            dt.llamar("Browser.close")              # cerrada, YouTube no rota la sesión exportada
        except (ConnectionError, OSError, RuntimeError):
            pass
        dt.cerrar()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
    return guardado


# ── Tipo Firefox (Firefox, Zen, LibreWolf…): perfil propio + cookies.sqlite ──

PERFIL_FF = os.path.join(CONFIG_DIR, "navegador_ff")
_PREFS_FF = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "trailhead.firstrun.didSeeAboutWelcome": True,
    "browser.startup.homepage_override.mstone": '"ignore"',
    "browser.startup.upgradeDialog.enabled": False,
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "browser.sessionstore.resume_from_crash": False,
    "zen.welcome-screen.seen": True,
}


def _cookies_ff(perfil):
    """Cookies de un perfil tipo Firefox (copia la base para no chocar con el navegador abierto)."""
    origen = os.path.join(perfil, "cookies.sqlite")
    if not os.path.isfile(origen):
        return []
    tmp = os.path.join(_COPIA_FF, hashlib.md5(perfil.encode()).hexdigest()[:10])
    os.makedirs(tmp, exist_ok=True)
    destino = os.path.join(tmp, "cookies.sqlite")
    try:
        for sufijo in ("", "-wal"):
            if os.path.isfile(origen + sufijo):
                shutil.copyfile(origen + sufijo, destino + sufijo)
            elif os.path.isfile(destino + sufijo):
                os.remove(destino + sufijo)
        con = sqlite3.connect(destino)
        try:
            consulta = "SELECT host, path, isSecure, expiry, name, value FROM moz_cookies"
            try:        # solo las de fuera de contenedores (Zen/Firefox repiten la sesión en cada uno)
                filas = con.execute(consulta + " WHERE originAttributes = ''").fetchall()
            except sqlite3.OperationalError:
                filas = con.execute(consulta).fetchall()
        finally:
            con.close()
    except (OSError, sqlite3.Error):
        return []
    cookies = []
    for host, path, segura, expira, nombre, valor in filas:
        expira = expira or 0
        if expira > 10 ** 11:                       # versiones nuevas lo guardan en milisegundos
            expira //= 1000
        cookies.append({"domain": host, "path": path or "/", "secure": bool(segura),
                        "expires": expira, "name": nombre, "value": valor})
    return cookies


def _ff_abierto(perfil):
    """Firefox deja parent.lock bloqueado mientras el perfil está en uso."""
    try:
        with open(os.path.join(perfil, "parent.lock"), "a"):
            return False
    except PermissionError:
        return True
    except OSError:
        return False


def _cerrar_ff(exe, perfil):
    if not ES_WIN:
        subprocess.run(["pkill", "-f", perfil], capture_output=True, timeout=20)
        return
    script = (f"Get-CimInstance Win32_Process -Filter \"Name='{os.path.basename(exe)}'\" | "
              f"Where-Object {{ $_.CommandLine -like '*{perfil}*' }} | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=20,
                   creationflags=NO_WINDOW)


def _app_de(exe):
    """En Mac, la .app que contiene al ejecutable (o None)."""
    partes = exe.split("/Contents/MacOS/")
    return partes[0] if ES_MAC and len(partes) == 2 and partes[0].endswith(".app") else None


def _sesion_firefox(exe, cancelado, limite):
    """Usa la sesión que el navegador ya tiene. Si no hay, abre YouTube en el navegador normal
    del usuario y espera a que inicie sesión. Devuelve la ruta del perfil o False."""
    perfil = perfil_con_sesion(exe)
    if perfil and usar_perfil(perfil):
        return perfil
    if not perfiles_ff(exe):                        # no se encontró su carpeta: ventana aparte
        return _login_firefox(exe, cancelado, limite)
    app = _app_de(exe)
    # En Mac, si el navegador ya está abierto, el ejecutable suelto no abre otra ventana: open -a sí
    subprocess.Popen(["open", "-a", app, URL_LOGIN] if app else [exe, URL_LOGIN])
    fin = time.time() + limite
    while time.time() < fin and not cancelado.is_set():
        time.sleep(2)
        perfil = perfil_con_sesion(exe)
        if perfil:
            time.sleep(2)
            if usar_perfil(perfil):
                return perfil
    return False


# Carpeta de datos de cada navegador tipo Firefox (dentro de %APPDATA% o, en Mac, de
# ~/Library/Application Support)
_DATOS_FF = {"firefox": r"Mozilla\Firefox", "zen": "zen", "librewolf": "librewolf",
             "floorp": "Floorp", "waterfox": r"Waterfox"}
_DATOS_FF_MAC = {"firefox": "Firefox", "zen": "zen", "librewolf": "librewolf",
                 "floorp": "Floorp", "waterfox": "Waterfox"}
_COPIA_FF = os.path.join(tempfile.gettempdir(), "VideraCatch", "cookies_ff")


def perfiles_ff(exe):
    """Perfiles del navegador tipo Firefox (según su profiles.ini)."""
    clave = os.path.splitext(os.path.basename(exe).lower())[0]
    if ES_MAC:
        datos = _DATOS_FF_MAC.get(clave)
        base = os.path.expanduser("~/Library/Application Support")
    else:
        datos = _DATOS_FF.get(clave)
        base = os.environ.get("APPDATA", "")
    if not datos:
        return []
    raiz = os.path.join(base, datos)
    ini = configparser.ConfigParser(interpolation=None)
    try:
        ini.read(os.path.join(raiz, "profiles.ini"), encoding="utf-8")
    except (OSError, configparser.Error):
        return []
    perfiles = []
    for sec in ini.sections():
        ruta = ini.get(sec, "Path", fallback=None) or ini.get(sec, "Default", fallback=None)
        if not ruta or not (sec.startswith("Profile") or sec.startswith("Install")):
            continue
        if sec.startswith("Profile") and ini.get(sec, "IsRelative", fallback="1") == "0":
            completo = ruta
        else:
            completo = os.path.join(raiz, ruta.replace("/", os.sep))
        completo = os.path.normpath(completo)
        if os.path.isdir(completo) and completo not in perfiles:
            perfiles.append(completo)
    return perfiles


def perfil_con_sesion(exe):
    """El perfil (el de cookies más recientes) que ya tiene la sesión de YouTube iniciada."""
    candidatos = []
    for perfil in perfiles_ff(exe):
        if con_sesion(_cookies_ff(perfil)):
            try:
                t = os.path.getmtime(os.path.join(perfil, "cookies.sqlite"))
            except OSError:
                t = 0
            candidatos.append((t, perfil))
    return max(candidatos)[1] if candidatos else None


def usar_perfil(perfil):
    """Copia de la sesión del perfil (solo para leer el nombre de la cuenta; yt-dlp lee el perfil
    directo cada vez, así nunca queda vieja)."""
    cookies = _cookies_ff(perfil)
    if con_sesion(cookies):
        escribir_netscape(cookies)
        return True
    return False


def _login_firefox(exe, cancelado, limite):
    os.makedirs(PERFIL_FF, exist_ok=True)
    with open(os.path.join(PERFIL_FF, "user.js"), "w", encoding="utf-8") as f:
        for k, v in _PREFS_FF.items():
            f.write(f'user_pref("{k}", {str(v).lower() if isinstance(v, bool) else v});\n')
    subprocess.Popen([exe, "-profile", PERFIL_FF, "-no-remote", "-new-instance", URL_LOGIN])
    guardado = False
    inicio = time.time()
    fin = inicio + limite
    visto_abierto = False
    try:
        while time.time() < fin and not cancelado.is_set():
            cookies = _cookies_ff(PERFIL_FF)
            if con_sesion(cookies):
                time.sleep(2.5)
                escribir_netscape(_cookies_ff(PERFIL_FF) or cookies)
                guardado = True
                break
            abierto = _ff_abierto(PERFIL_FF)
            visto_abierto = visto_abierto or abierto
            if not abierto and (visto_abierto or time.time() - inicio > 30):
                break                               # el usuario cerró la ventana
            time.sleep(1.5)
    finally:
        _cerrar_ff(exe, PERFIL_FF)
    return guardado


def cerrar_sesion():
    try:
        os.remove(COOKIES_TXT)
    except OSError:
        pass
    shutil.rmtree(PERFIL_DIR, ignore_errors=True)
    shutil.rmtree(PERFIL_FF, ignore_errors=True)


# ── Datos de la cuenta (nombre, foto, Premium) ────────────────────────────

def _pedir(url, cookies):
    origen = "https://www.youtube.com"
    cab = {"User-Agent": _UA, "Accept-Language": "es",
           "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
           "X-Origin": origen, "Origin": origen}
    sapisid = cookies.get("SAPISID") or cookies.get("__Secure-3PAPISID")
    if sapisid:
        ts = str(int(time.time()))
        h = hashlib.sha1(f"{ts} {sapisid} {origen}".encode()).hexdigest()
        cab["Authorization"] = f"SAPISIDHASH {ts}_{h}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=15) as r:
        return r.read().decode("utf-8", "replace")


def _buscar(obj, clave):
    if isinstance(obj, dict):
        if clave in obj:
            yield obj
        for v in obj.values():
            yield from _buscar(v, clave)
    elif isinstance(obj, list):
        for v in obj:
            yield from _buscar(v, clave)


def _texto(x):
    if isinstance(x, dict):
        return x.get("simpleText") or "".join(r.get("text", "") for r in x.get("runs", []))
    return x or ""


def datos_cuenta():
    """{'nombre', 'foto', 'premium'} de la sesión guardada (lo que se pueda averiguar)."""
    cookies = leer_netscape()
    datos = {"nombre": "", "foto": "", "premium": False}
    if not cookies:
        return datos
    try:
        txt = _pedir("https://www.youtube.com/getAccountSwitcherEndpoint", cookies)
        data = json.loads(txt[txt.index("{"):])
        cuentas = list(_buscar(data, "accountName"))
        elegida = next((c for c in cuentas if c.get("isSelected")), cuentas[0] if cuentas else None)
        if elegida:
            datos["nombre"] = _texto(elegida.get("accountName"))
            fotos = (elegida.get("accountPhoto") or {}).get("thumbnails") or []
            if fotos:
                datos["foto"] = fotos[-1].get("url", "")
    except (OSError, ValueError):
        pass
    try:
        html = _pedir("https://www.youtube.com/?hl=es", cookies)
        m = re.search(r'"topbarLogoRenderer".{0,400}?"iconType":"([A-Z_]+)"', html)
        datos["premium"] = bool(m and "PREMIUM" in m.group(1))
    except OSError:
        pass
    return datos
