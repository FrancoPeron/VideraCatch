"""
Instalador de VideraCatch.

El paquete a instalar (VideraCatch_portable.zip) va pegado al final de este .exe:
zipfile lo lee igual aunque tenga el programa adelante. Instala para el usuario
actual (sin permisos de administrador) en %LOCALAPPDATA%\\Programs\\VideraCatch,
crea accesos directos y se registra en «Aplicaciones instaladas» para desinstalar.

Modo silencioso (para pruebas, despliegues y la actualización automática):
    VideraCatch-Setup.exe /S [/D=carpeta] [/NODESKTOP] [/PORTABLE]
/PORTABLE copia los archivos sin accesos directos ni registro (actualiza una carpeta portable).
"""

import os
import queue
import subprocess
import sys
import threading
import zipfile

APP = "VideraCatch"
EXE = "VideraCatch.exe"
CLAVE_DESINSTALAR = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP}"
NO_WINDOW = subprocess.CREATE_NO_WINDOW

if getattr(sys, "frozen", False):
    RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    PAQUETE = sys.executable
else:
    RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    RES_DIR = RAIZ
    PAQUETE = os.path.join(RAIZ, "VideraCatch_portable.zip")

try:
    from videracatch import __version__ as VERSION
except ImportError:
    VERSION = "1.0"


def carpeta_conocida(guid, defecto):
    try:
        import ctypes
        import uuid
        g = ctypes.create_string_buffer(uuid.UUID(guid).bytes_le)
        ruta = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(g, 0, None, ctypes.byref(ruta)) == 0:
            valor = ruta.value
            ctypes.windll.ole32.CoTaskMemFree(ruta)
            if valor:
                return valor
    except (OSError, AttributeError, ValueError):
        pass
    return defecto


LOCAL = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
DESTINO_DEFAULT = os.path.join(LOCAL, "Programs", APP)
ESCRITORIO = carpeta_conocida("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
                              os.path.join(os.path.expanduser("~"), "Desktop"))
MENU_INICIO = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")


# ──────────────────────────────────────────────────────────────────────────
# Instalación
# ──────────────────────────────────────────────────────────────────────────

class ErrorInstalacion(Exception):
    pass


def _miembros(z):
    """Archivos del zip sin la carpeta raíz común (VideraCatch_portable/…)."""
    archivos = [i for i in z.infolist() if not i.is_dir()]
    partes = [i.filename.replace("\\", "/").split("/") for i in archivos]
    prefijo = partes[0][0] if partes and all(len(p) > 1 and p[0] == partes[0][0] for p in partes) else None
    for info, p in zip(archivos, partes):
        rel = "/".join(p[1:] if prefijo else p)
        if rel and ".." not in rel.split("/"):
            yield info, rel


def _acceso_directo(lnk, destino, carpeta):
    q = lambda s: "'" + s.replace("'", "''") + "'"          # noqa: E731
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({q(lnk)});"
          f"$s.TargetPath={q(destino)};$s.WorkingDirectory={q(carpeta)};"
          f"$s.IconLocation={q(destino + ',0')};$s.Description='Descargá y recortá videos';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                   capture_output=True, creationflags=NO_WINDOW, timeout=30)


def _script_desinstalar(carpeta, accesos):
    lineas = [
        "@echo off",
        "chcp 65001 >nul",
        'if /i not "%~1"=="/S" (',
        f"  choice /C SN /M \"Desinstalar {APP}\"",
        "  if errorlevel 2 exit /b",
        ")",
        f"taskkill /IM {EXE} /F >nul 2>&1",
        *[f'del "{a}" >nul 2>&1' for a in accesos],
        f'reg delete "HKCU\\{CLAVE_DESINSTALAR}" /f >nul 2>&1',
        'cd /d "%TEMP%"',
        f'(goto) 2>nul & rd /s /q "{carpeta}"',
    ]
    ruta = os.path.join(carpeta, "desinstalar.cmd")
    with open(ruta, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lineas) + "\n")
    return ruta


def _registrar(carpeta, desinstalar, tam_kb):
    import winreg
    exe = os.path.join(carpeta, EXE)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE_DESINSTALAR) as k:
        for nombre, valor in (("DisplayName", APP), ("DisplayVersion", VERSION),
                              ("Publisher", APP), ("DisplayIcon", exe),
                              ("InstallLocation", carpeta),
                              ("UninstallString", f'cmd.exe /c ""{desinstalar}""'),
                              ("QuietUninstallString", f'cmd.exe /c ""{desinstalar}" /S"')):
            winreg.SetValueEx(k, nombre, 0, winreg.REG_SZ, valor)
        for nombre, valor in (("EstimatedSize", tam_kb), ("NoModify", 1), ("NoRepair", 1)):
            winreg.SetValueEx(k, nombre, 0, winreg.REG_DWORD, valor)


def instalar(carpeta, escritorio=True, progreso=lambda f: None, portable=False):
    carpeta = os.path.abspath(carpeta)
    try:
        z = zipfile.ZipFile(PAQUETE)
    except (OSError, zipfile.BadZipFile):
        raise ErrorInstalacion("El instalador está dañado: no se encontró el paquete del programa.")
    with z:
        miembros = list(_miembros(z))
        if not any(rel == EXE for _, rel in miembros):
            raise ErrorInstalacion("El instalador está dañado: falta VideraCatch.exe.")
        try:
            os.makedirs(carpeta, exist_ok=True)
        except OSError as e:
            raise ErrorInstalacion(f"No se pudo crear la carpeta:\n{e}")

        exe = os.path.join(carpeta, EXE)
        if os.path.exists(exe):                    # actualización: ¿está abierto?
            try:
                os.rename(exe, exe)
            except OSError:
                raise ErrorInstalacion("VideraCatch está abierto. Cerralo y probá de nuevo.")

        total = sum(i.file_size for i, _ in miembros) or 1
        hecho = 0
        for info, rel in miembros:
            destino = os.path.join(carpeta, *rel.split("/"))
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            try:
                with z.open(info) as src, open(destino, "wb") as dst:
                    while True:
                        bloque = src.read(1 << 20)
                        if not bloque:
                            break
                        dst.write(bloque)
                        hecho += len(bloque)
                        progreso(0.95 * hecho / total)
            except OSError as e:
                raise ErrorInstalacion(f"No se pudo copiar {rel}:\n{e}")

    if portable:
        progreso(1.0)
        return exe
    accesos = [os.path.join(MENU_INICIO, f"{APP}.lnk")]
    if escritorio:
        accesos.append(os.path.join(ESCRITORIO, f"{APP}.lnk"))
    for lnk in accesos:
        try:
            _acceso_directo(lnk, exe, carpeta)
        except (OSError, subprocess.TimeoutExpired):
            pass
    progreso(0.98)
    desinstalar = _script_desinstalar(carpeta, accesos)
    try:
        _registrar(carpeta, desinstalar, total // 1024)
    except OSError:
        pass
    progreso(1.0)
    return exe


# ──────────────────────────────────────────────────────────────────────────
# Interfaz
# ──────────────────────────────────────────────────────────────────────────

def interfaz():
    import tkinter as tk
    from tkinter import filedialog

    import customtkinter as ctk
    from PIL import Image

    BG, SURFACE, BORDER = "#0e0e10", "#17171a", "#2a2a30"
    TEXT, MUTED, ACCENT, ACCENT_HOVER = "#ededef", "#8b8b93", "#f2f2f4", "#d0d0d6"
    SEL, OK, ERR = "#f5c518", "#4ade80", "#f87171"

    ctk.set_appearance_mode("dark")
    w = ctk.CTk()
    w.title(f"Instalar {APP}")
    w.configure(fg_color=BG)
    w.resizable(False, False)
    w.geometry("540x404")
    ico = os.path.join(RES_DIR, "assets", "videracatch.ico")
    if os.path.isfile(ico):
        try:
            w.iconbitmap(ico)
        except tk.TclError:
            pass
    f = lambda tam, peso="normal": ctk.CTkFont("Segoe UI", tam, peso)   # noqa: E731

    w.grid_columnconfigure(0, weight=1)
    logo = os.path.join(RES_DIR, "assets", "wordmark.png")
    if os.path.isfile(logo):
        img = Image.open(logo)
        w._logo = ctk.CTkImage(img, img, size=(round(img.width * 40 / img.height), 40))
        ctk.CTkLabel(w, image=w._logo, text="").grid(row=0, column=0, sticky="w", padx=32, pady=(28, 0))
    else:
        ctk.CTkLabel(w, text=APP, font=f(24, "bold"), text_color=TEXT).grid(
            row=0, column=0, sticky="w", padx=32, pady=(28, 0))
    ctk.CTkLabel(w, text=f"Versión {VERSION}  ·  Descargá videos de YouTube y recortalos",
                 font=f(12), text_color=MUTED).grid(row=1, column=0, sticky="w", padx=32, pady=(6, 0))

    cuerpo = ctk.CTkFrame(w, fg_color=SURFACE, corner_radius=14, border_width=1, border_color=BORDER)
    cuerpo.grid(row=2, column=0, sticky="ew", padx=32, pady=(20, 0))
    cuerpo.grid_columnconfigure(0, weight=1)
    ctk.CTkLabel(cuerpo, text="Carpeta de instalación", font=f(12), text_color=MUTED).grid(
        row=0, column=0, sticky="w", padx=16, pady=(14, 4))
    fila = ctk.CTkFrame(cuerpo, fg_color="transparent")
    fila.grid(row=1, column=0, sticky="ew", padx=16)
    fila.grid_columnconfigure(0, weight=1)
    e_dir = ctk.CTkEntry(fila, font=f(13), height=34, fg_color=BG, border_color=BORDER, text_color=TEXT)
    e_dir.insert(0, DESTINO_DEFAULT)
    e_dir.grid(row=0, column=0, sticky="ew")

    def elegir():
        d = filedialog.askdirectory(initialdir=os.path.dirname(e_dir.get()) or LOCAL)
        if d:
            d = os.path.normpath(d)
            if os.path.basename(d).lower() != APP.lower():
                d = os.path.join(d, APP)
            e_dir.delete(0, "end")
            e_dir.insert(0, d)

    b_cambiar = ctk.CTkButton(fila, text="Cambiar", width=80, height=34, font=f(12),
                              fg_color="transparent", hover_color=BG, border_width=1,
                              border_color=BORDER, text_color=MUTED, command=elegir)
    b_cambiar.grid(row=0, column=1, padx=(8, 0))
    chk_escritorio = ctk.CTkCheckBox(cuerpo, text="Crear acceso directo en el escritorio", font=f(12),
                                     text_color=TEXT, fg_color=SEL, hover_color=SEL, border_color=BORDER,
                                     checkmark_color="#000000", checkbox_width=18, checkbox_height=18)
    chk_escritorio.select()
    chk_escritorio.grid(row=2, column=0, sticky="w", padx=16, pady=(12, 16))

    barra = ctk.CTkProgressBar(w, height=4, fg_color=BORDER, progress_color=TEXT)
    barra.set(0)
    barra.grid(row=3, column=0, sticky="ew", padx=32, pady=(22, 0))
    l_estado = ctk.CTkLabel(w, text="Se instala solo para tu usuario. No hace falta ser administrador.",
                            font=f(11), text_color=MUTED, anchor="w")
    l_estado.grid(row=4, column=0, sticky="ew", padx=32, pady=(4, 0))

    botones = ctk.CTkFrame(w, fg_color="transparent")
    botones.grid(row=5, column=0, sticky="e", padx=32, pady=(14, 0))
    b_cancelar = ctk.CTkButton(botones, text="Cancelar", width=100, height=40, font=f(13),
                               fg_color="transparent", hover_color=SURFACE, border_width=1,
                               border_color=BORDER, text_color=MUTED, command=w.destroy)
    b_cancelar.grid(row=0, column=0, padx=(0, 8))
    b_instalar = ctk.CTkButton(botones, text="Instalar", width=140, height=40, font=f(14, "bold"),
                               fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=BG)
    b_instalar.grid(row=0, column=1)

    cola = queue.Queue()
    estado = {"exe": None}

    def abrir_y_salir():
        if estado["exe"]:
            subprocess.Popen([estado["exe"]], cwd=os.path.dirname(estado["exe"]))
        w.destroy()

    def revisar():
        try:
            while True:
                tipo, valor = cola.get_nowait()
                if tipo == "prog":
                    barra.set(valor)
                    l_estado.configure(text=f"Instalando…  {valor * 100:.0f}%", text_color=TEXT)
                elif tipo == "ok":
                    estado["exe"] = valor
                    barra.set(1)
                    l_estado.configure(text="✓  VideraCatch quedó instalado. Lo encontrás en el menú Inicio.",
                                       text_color=OK)
                    b_cancelar.configure(text="Cerrar", state="normal")
                    b_instalar.configure(text="Abrir VideraCatch", state="normal", command=abrir_y_salir)
                    return
                elif tipo == "error":
                    barra.set(0)
                    l_estado.configure(text=valor.splitlines()[0], text_color=ERR)
                    for b in (b_instalar, b_cancelar, b_cambiar, chk_escritorio):
                        b.configure(state="normal")
                    e_dir.configure(state="normal")
                    from tkinter import messagebox
                    messagebox.showerror(f"Instalar {APP}", valor, parent=w)
                    return
        except queue.Empty:
            pass
        w.after(50, revisar)

    def empezar():
        carpeta = e_dir.get().strip()
        if not carpeta:
            return
        for b in (b_instalar, b_cancelar, b_cambiar, chk_escritorio):
            b.configure(state="disabled")
        e_dir.configure(state="disabled")
        escritorio = bool(chk_escritorio.get())
        ultimo = [-1]

        def prog(v):
            if int(v * 100) != ultimo[0]:
                ultimo[0] = int(v * 100)
                cola.put(("prog", v))

        def run():
            try:
                cola.put(("ok", instalar(carpeta, escritorio, prog)))
            except ErrorInstalacion as e:
                cola.put(("error", str(e)))
            except Exception as e:                     # no dejar la ventana trabada
                cola.put(("error", f"Error inesperado: {e}"))

        threading.Thread(target=run, daemon=True).start()
        revisar()

    b_instalar.configure(command=empezar)
    w.update_idletasks()
    x = (w.winfo_screenwidth() - w.winfo_width()) // 2
    y = (w.winfo_screenheight() - w.winfo_height()) // 3
    w.geometry(f"+{x}+{y}")
    w.mainloop()


def main():
    args = sys.argv[1:]
    if any(a.upper() == "/S" for a in args):
        carpeta = next((a[3:] for a in args if a.upper().startswith("/D=")), DESTINO_DEFAULT)
        try:
            instalar(carpeta, escritorio=not any(a.upper() == "/NODESKTOP" for a in args),
                     portable=any(a.upper() == "/PORTABLE" for a in args))
        except ErrorInstalacion as e:
            sys.stderr.write(str(e) + "\n")
            sys.exit(1)
        return
    interfaz()


if __name__ == "__main__":
    main()
