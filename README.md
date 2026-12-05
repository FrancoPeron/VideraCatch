<p align="center">
  <img src="docs/banner.png" alt="VideraCatch" width="640">
</p>

<p align="center">
  <b>Descargá videos de YouTube y recortá solo la parte que necesitás, con un editor visual.</b><br>
  Programa de escritorio para Windows · portable · sin instalación
</p>

---

<p align="center">
  <img src="docs/captura-descarga.png" alt="VideraCatch: pantalla principal" width="860">
</p>

## Características

- **Descarga en un clic**: pegás el link, elegís calidad y formato y listo.
- **Editor de recorte visual**: vista previa del video, línea de tiempo con miniaturas y manijas que se arrastran para marcar inicio y fin, como en un editor de video.
- **Reproducción de la selección con sonido** antes de descargar.
- **Corte exacto** siempre: el recorte empieza y termina justo donde marcaste.
- **Calidades**: mejor disponible, 1080p, 720p, 480p o **solo audio** (mp3, m4a, wav).
- **Formatos de video**: mp4, mkv, webm.
- **Vista previa del video** apenas pegás el link: miniatura, título, canal y duración.
- **Reintentos automáticos** si un servidor de YouTube rechaza la conexión.
- **Actualizar yt-dlp** con un botón cuando YouTube cambia algo.
- **Portable**: todo vive en una carpeta; no instala nada ni toca el registro.
- Recuerda la carpeta de destino, la calidad y el formato entre usos.

<p align="center">
  <img src="docs/captura-editor.png" alt="VideraCatch: editor de recorte" width="860">
</p>

## Descargar

Entrá a **[Releases](../../releases/latest)** y elegí una de las dos opciones:

### Opción 1: instalador (recomendado)

1. Bajá `VideraCatch-Setup.exe` y abrilo.
2. Tocá **Instalar**. Se instala solo para tu usuario, sin pedir permisos de administrador, en `%LOCALAPPDATA%\Programs\VideraCatch`.
3. Abrilo desde el menú Inicio o desde el acceso directo del escritorio.

Para desinstalarlo: **Configuración → Aplicaciones → Aplicaciones instaladas → VideraCatch → Desinstalar**. Tus preferencias quedan guardadas en `%APPDATA%\VideraCatch` por si lo volvés a instalar. Para actualizar a una versión nueva, abrí el instalador nuevo y se instala encima.

### Opción 2: portable (sin instalar)

1. Bajá `VideraCatch_portable.zip`.
2. Descomprimilo donde quieras (por ejemplo en `Documentos` o en un pendrive).
3. Abrí `VideraCatch.exe`.

> **Requisitos:** Windows 10 u 11 de 64 bits. No hace falta instalar Python ni nada más.

> **"Windows protegió su PC"**: el programa no está firmado digitalmente, así que la primera vez Windows SmartScreen puede mostrar ese aviso. Tocá **Más información → Ejecutar de todas formas**.

Dejá todos los archivos de la carpeta juntos:

| Archivo | Para qué sirve |
|---|---|
| `VideraCatch.exe` | El programa |
| `yt-dlp.exe` | Obtiene la información y descarga los videos |
| `ffmpeg.exe` / `ffprobe.exe` | Une audio y video, recorta y convierte formatos |
| `deno.exe` | Motor de JavaScript que yt-dlp necesita para YouTube |

> No pongas la carpeta dentro de `Archivos de programa`: el botón **Actualizar yt-dlp** necesita poder escribir en ella.

## Cómo se usa

### Descargar un video completo

1. Copiá el link del video y tocá **Pegar** (o pegalo con `Ctrl+V` en la barra de arriba).
2. Esperá un par de segundos: aparecen la miniatura, el título, el canal y la duración. El nombre del archivo se completa solo con el título; podés cambiarlo.
3. Elegí **Calidad** y **Formato**.
4. Revisá la carpeta de destino (**Guardar en…**) o tocá **Cambiar**.
5. Tocá **Descargar**. La barra muestra el porcentaje, la velocidad y el tiempo restante.
6. Al terminar, **Abrir** te muestra el archivo en el Explorador.

Mientras descarga, el botón pasa a **Cancelar**.

### Recortar un fragmento

1. Pegá el link como siempre.
2. El editor de abajo se prepara solo: el programa baja una copia liviana (360p) para editar; en un video de pocos minutos tarda unos segundos. Mientras no muevas las manijas, la selección abarca todo el video y se descarga completo.
3. Usá la línea de tiempo:
   - **Arrastrá las manijas amarillas** para marcar dónde empieza y dónde termina el recorte. Mientras arrastrás, la pantalla muestra ese cuadro exacto. Arriba de la selección ves cuántos segundos dura.
   - **Hacé clic (o arrastrá) en cualquier punto** para mover el cabezal blanco y ver ese momento del video.
   - **▶** reproduce la selección con sonido.
   - **Marcar inicio / Marcar fin** ponen la manija donde está el cabezal.
   - Si preferís, escribí los tiempos en **Desde** y **Hasta** (`1:30`, `1:30.5` o `1:02:03`) y apretá `Enter`.
4. En el panel, **Se descarga** muestra el tramo elegido y su duración. El botón pasa a **Descargar recorte**. Para volver al video entero, tocá **Usar video completo**.
5. Tocá **Descargar recorte**. Se descarga **solo ese fragmento**, en la calidad elegida (no el video entero), y el corte cae justo donde marcaste (se recodifican solo los bordes).

#### Atajos del editor

| Tecla | Acción |
|---|---|
| `Espacio` | Reproducir / pausar la selección |
| `I` | Marcar inicio en el cabezal |
| `O` | Marcar fin en el cabezal |

Los atajos no se activan mientras escribís en un campo de texto.

### Solo audio

Elegí **Calidad → Solo audio** y el formato (`mp3`, `m4a` o `wav`). También funciona con el recorte: sirve para sacar un fragmento de una canción o de un podcast.

### Calidades y formatos

| Calidad | Qué baja |
|---|---|
| Mejor calidad | La mejor resolución disponible (puede ser 1440p o 4K) |
| 1080p / 720p / 480p | La mejor resolución que no supere ese límite |
| Solo audio | Solo la pista de audio, convertida al formato elegido |

Con **mp4** el programa prefiere códecs compatibles con cualquier reproductor de Windows. **mkv** acepta cualquier combinación de códecs y **webm** es el formato nativo de YouTube.

### Detalles

El link **Detalles** reemplaza la pantalla por el registro técnico de la descarga. Sirve para ver qué pasó si algo falla. Se abre solo cuando hay un error.

## Solución de problemas

**"No se pudo leer el video" o "YouTube cambió algo"**
YouTube cambia seguido y yt-dlp se actualiza para acompañarlo. Tocá **Actualizar yt-dlp** (arriba a la derecha) y probá de nuevo.

**"El servidor no respondió. Reintentando…"**
Algunos servidores de YouTube (sobre todo cachés de tu proveedor de internet por IPv6) responden con error 503 o 403. El programa reintenta solo hasta dos veces por IPv4. Si aun así falla, esperá unos minutos y tocá **Descargar** de nuevo.

**El editor dice "No se pudo cargar la vista previa"**
Podés recortar igual escribiendo los tiempos en **Desde** y **Hasta**. Si pasa con todos los videos, actualizá yt-dlp.

**La reproducción del editor no tiene sonido**
El sonido de la vista previa usa el reproductor de Windows; revisá el volumen y el dispositivo de salida. El archivo descargado no se ve afectado.

**¿Dónde quedan las preferencias?**
En `%APPDATA%\VideraCatch\config.json`. La copia de vista previa del editor se guarda en la carpeta temporal de Windows y se borra al cerrar el programa.

## Compilar desde el código

Requisitos: Windows 10/11, [Python 3.10 o superior](https://www.python.org/downloads/) con el lanzador `py`.

```powershell
git clone https://github.com/FrancoPeron/VideraCatch.git
cd VideraCatch
.\build.ps1 -DescargarHerramientas -Instalador
```

El script:

1. instala las dependencias de `requirements.txt` (CustomTkinter, Pillow, PyInstaller);
2. con `-DescargarHerramientas`, baja `yt-dlp.exe`, `ffmpeg.exe`/`ffprobe.exe` y `deno.exe` desde sus sitios oficiales;
3. compila `VideraCatch.exe` con PyInstaller;
4. arma la carpeta `VideraCatch_portable\` lista para usar;
5. con `-Zip`, crea `VideraCatch_portable.zip` para publicar;
6. con `-Instalador`, crea además `VideraCatch-Setup.exe`, el instalador con el programa adentro.

Para correrlo sin compilar (con las herramientas en la carpeta del proyecto o en el `PATH`):

```powershell
py -m pip install -r requirements.txt
py main.py
```

Pruebas unitarias:

```powershell
py -m unittest discover tests
```

Para regenerar el logo a partir de `assets/logo.svg`:

```powershell
py assets/make_logo.py
```

## Cómo funciona

- **Interfaz**: Python + [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter).
- **Información y descargas**: [yt-dlp](https://github.com/yt-dlp/yt-dlp). La información del video se lee una sola vez (`-J`) y se reutiliza para la vista previa y la descarga (`--load-info-json`), que así arrancan varios segundos antes. El recorte usa `--download-sections`, así que solo se baja el fragmento pedido; siempre se agrega `--force-keyframes-at-cuts` para que el corte sea exacto.
- **Editor**: al leer un video se baja una copia en 360p a la carpeta temporal. [FFmpeg](https://ffmpeg.org/) extrae las miniaturas de la línea de tiempo y el cuadro del cabezal. La reproducción decodifica fotogramas con FFmpeg (el ritmo lo marca el programa) y el audio del tramo se reproduce con el sonido de Windows, para que arranquen juntos.
- **YouTube**: yt-dlp necesita un motor de JavaScript para resolver los desafíos de YouTube; se usa [Deno](https://deno.com/) incluido en la carpeta (o Node.js, si está instalado).

### Estructura

```
main.py               Punto de entrada
videracatch/
  app.py              Ventana principal: info, editor y descargas
  widgets.py          Pantalla del reproductor y línea de tiempo
  player.py           Reproducción de la vista previa (video + audio)
  ytdlp.py            Armado de comandos de yt-dlp y lectura de su salida
  utils.py            Tiempos, nombres de archivo, ffmpeg
  config.py           Rutas, herramientas y preferencias
  theme.py            Colores
tests/                Pruebas unitarias
installer/            Instalador (instalador.py + Instalador.spec)
VideraCatch.spec      Configuración de PyInstaller
build.ps1             Compila y arma la carpeta portable
requirements.txt      Dependencias de Python
assets/               Logo (SVG original, PNG, ICO) y script que los genera
docs/                 Capturas, banner y LEEME.txt de la carpeta portable
```

## Créditos

VideraCatch se apoya en estos proyectos, que se distribuyen junto al programa con sus propias licencias:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp): Unlicense
- [FFmpeg](https://ffmpeg.org/), compilación de [gyan.dev](https://www.gyan.dev/ffmpeg/builds/): GPL v3
- [Deno](https://github.com/denoland/deno): MIT
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter): MIT
- [Pillow](https://github.com/python-pillow/Pillow): MIT-CMU

Las capturas usan [Big Buck Bunny](https://peach.blender.org/) (© Blender Foundation, CC BY 3.0).

## Aviso

VideraCatch es una herramienta para uso personal. Descargá solo contenido sobre el que tengas derechos o permiso, y respetá los términos de servicio de YouTube y los derechos de autor de cada creador.
