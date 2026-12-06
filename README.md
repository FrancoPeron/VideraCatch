<p align="center">
  <img src="docs/banner.png" alt="VideraCatch" width="640">
</p>

<p align="center">
  <b>Buscá y descargá videos y música de YouTube, YouTube Music y SoundCloud, y recortá solo la parte que necesitás.</b><br>
  Programa de escritorio para Windows · con instalador o portable
</p>

---

<p align="center">
  <img src="docs/captura-descarga.png" alt="VideraCatch: pantalla principal" width="860">
</p>

## Características

- **Un solo buscador**: escribí un video, una canción o un artista, o pegá un link. Busca a la vez en **YouTube**, **YouTube Music** y **SoundCloud**, y también acepta links de **Bandcamp**.
- **Resultados claros**: los videos y las canciones se distinguen a simple vista, con la etiqueta del servicio de cada uno, y cada uno tiene su botón **Descargar**.
- **Video o solo audio** en la misma pantalla: un interruptor **Solo audio** pasa de un modo al otro.
- **Editor de recorte visual**: vista previa del video, línea de tiempo con miniaturas (o con la onda de sonido en audio) y manijas para marcar inicio y fin.
- **Zoom en la línea de tiempo** para conciertos y audios largos.
- **Pre-escucha** de la canción y reproducción de la selección con sonido antes de descargar.
- **Corte exacto** siempre: el recorte empieza y termina justo donde marcaste.
- **Calidad original**: el MP3 se guarda con la tasa de la pista original (hasta 256 kbps con YouTube Premium).
- **Cuenta de YouTube**: usa la sesión de tu navegador para YouTube Premium y videos con restricciones. La app no ve tu contraseña.
- **Etiquetas y portada** en los audios.
- **Historial de descargas**: lo último que bajaste, a un clic, con su miniatura.
- **Portadas en alta resolución** para las canciones.
- **Colores de acento** a elección.
- **Se actualiza sola**: avisa cuando hay una versión nueva y la instala con un clic.
- **Actualizar yt-dlp** con un botón cuando YouTube cambia algo.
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

### Buscar y descargar

1. Escribí en la barra de arriba lo que buscás (un video, una canción, un artista) o pegá un link con el botón de **pegar** o con `Ctrl+V`. La búsqueda arranca sola; también podés tocar **Buscar**.
2. Aparece la lista de resultados. Los videos se ven con su miniatura apaisada y las canciones con su portada cuadrada; la etiqueta de color dice de qué servicio es cada uno.
3. Tocá **Descargar** en el que quieras. Se abre la vista de descarga con el editor listo.
4. Elegí **Calidad** y **Formato** (o activá **Solo audio**), revisá el nombre del archivo y la carpeta (**Guardar en…**).
5. Tocá **Descargar**. La barra muestra el porcentaje, la velocidad y el tiempo restante.
6. Al terminar aparece la tarjeta **Descarga completa** con el nombre y el tamaño del archivo: **Abrir** lo reproduce y **Ver en carpeta** lo muestra en el Explorador.

**← Resultados** vuelve a la lista sin perder la búsqueda. Mientras descarga, el botón pasa a **Cancelar** y no se puede volver ni buscar otra cosa hasta que termine.

### Actualizaciones

Al abrirse, VideraCatch se fija si hay una versión nueva en Releases. Si la hay, aparece arriba a la derecha el botón **Actualizar a x.y.z**: muestra las novedades y, con **Actualizar ahora**, baja la versión nueva, se cierra, la instala y se vuelve a abrir sola. Tus preferencias, tu sesión y tu historial se conservan. Funciona igual en la versión instalada y en la portable.

### Historial de descargas

El botón con el reloj (al lado del de los colores) despliega tus últimas 100 descargas, con miniatura, fecha, tamaño, formato y si fue un recorte. Tocá una para abrirla o el ícono de carpeta para verla en el Explorador. Si moviste o borraste el archivo, la fila aparece en gris. **Borrar historial** vacía la lista sin tocar tus archivos.

### Recortar un fragmento

1. Abrí un resultado como siempre.
2. El editor de abajo se prepara solo: en video baja una copia liviana (360p) para editar; en audio dibuja la onda de sonido. Mientras no muevas las manijas, la selección abarca todo y se descarga completo.
3. Usá la línea de tiempo:
   - **Arrastrá las manijas** para marcar dónde empieza y dónde termina el recorte. Arriba de la selección ves cuántos segundos dura.
   - **Hacé clic (o arrastrá) en cualquier punto** para mover el cabezal blanco.
   - **▶** reproduce la selección con sonido.
   - **Inicio / Fin** ponen la manija donde está el cabezal, o escribí los tiempos (`1:30`, `1:30.5` o `1:02:03`) y apretá `Enter`.
4. El botón pasa a **Descargar recorte**. Para volver al video entero, tocá **Usar video completo**.
5. Tocá **Descargar recorte**. Se descarga **solo ese fragmento**, y el corte cae justo donde marcaste (se recodifican solo los bordes).

#### Zoom

Para audios o videos largos, usá **−** y **+** (a la izquierda de Inicio) o la **rueda del mouse** sobre la línea de tiempo: acerca en el punto donde está el puntero. Con `Shift` + rueda o arrastrando la barrita de abajo te movés por el tramo. Tocá el nivel (por ejemplo `4×`) para volver a ver todo. Mientras reproduce, la vista sigue al cabezal.

#### Atajos del editor

| Tecla | Acción |
|---|---|
| `Espacio` | Reproducir / pausar la selección |
| `I` | Marcar inicio en el cabezal |
| `O` | Marcar fin en el cabezal |

Los atajos no se activan mientras escribís en un campo de texto.

### Solo audio y música

Activá **Solo audio** y elegí el formato (`mp3`, `m4a`, `wav` u «original»). Las canciones de YouTube Music y SoundCloud se abren directamente en audio: la vista muestra la portada en grande con un botón de **play** para escucharla, y la línea de tiempo muestra la onda de sonido.

- **MP3 en la calidad original**: el MP3 se convierte con la misma tasa que tiene la pista (por ejemplo 256 kbps con Premium, 128–160 sin Premium), sin inflarla a 320.
- **Original**: guarda la pista tal como la entrega el sitio, sin volver a comprimirla. **WAV no es lossless**: es la misma pista descomprimida y ocupa unas 10 veces más.
- **Etiquetas y portada**: los audios se guardan con título, artista y álbum, y con la tapa en cuadrado (en WAV solo las etiquetas).
- Si la onda no carga, aparece **Reintentar cargar la onda** encima de la línea de tiempo. Podés descargar igual.
- **Lossless de verdad** (FLAC): solo comprando el disco, por ejemplo en Bandcamp. VideraCatch no baja de servicios con DRM (Spotify, Deezer, Tidal, Apple Music).

<p align="center">
  <img src="docs/captura-audio.png" alt="VideraCatch: una canción con su onda de sonido" width="860">
</p>

### Cuenta de YouTube

El botón **Iniciar sesión** (arriba a la derecha) conecta tu cuenta de YouTube usando la sesión de tu navegador. Sirve para:

- **YouTube Premium**: el audio de YouTube y YouTube Music sale en la mejor calidad (unos 256 kbps).
- Videos con **restricción de edad**, privados o **solo para miembros** a los que tu cuenta tenga acceso.
- Que YouTube **bloquee menos** las descargas.

En el menú del botón elegís el navegador (aparecen los que tenés instalados y el predeterminado va primero). Si ese navegador ya tiene la sesión de YouTube iniciada, se usa directamente; si no, se abre la página de inicio de sesión. La app nunca ve tu contraseña. Desde el mismo menú podés cerrar la sesión.

### Calidades y formatos

| Calidad | Qué baja |
|---|---|
| 2160p / 1440p / 1080p / 720p… | Esa resolución. La lista muestra solo las que tiene el video y arranca en la más alta |
| Solo audio | Solo la pista de audio, convertida al formato elegido |

Con **mp4** el programa prefiere códecs compatibles con cualquier reproductor de Windows. **mkv** acepta cualquier combinación de códecs y **webm** es el formato nativo de YouTube.

### Detalles

El link **Detalles** reemplaza la pantalla por el registro técnico de la descarga. Sirve para ver qué pasó si algo falla. Se abre solo cuando hay un error.

## Solución de problemas

**"No se pudo leer el video" o "YouTube cambió algo"**
YouTube cambia seguido y yt-dlp se actualiza para acompañarlo. Tocá el botón **yt-dlp** (arriba a la derecha) para actualizarlo y probá de nuevo.

**"El servidor no respondió. Reintentando…"**
Algunos servidores de YouTube (sobre todo cachés de tu proveedor de internet por IPv6) responden con error 503 o 403. El programa reintenta solo hasta dos veces por IPv4. Si aun así falla, esperá unos minutos y tocá **Descargar** de nuevo.

**El editor dice "No se pudo cargar la vista previa"**
Podés recortar igual escribiendo los tiempos de **Inicio** y **Fin**. Si pasa con todos los videos, actualizá yt-dlp.

**La reproducción del editor no tiene sonido**
El sonido de la vista previa usa el reproductor de Windows; revisá el volumen y el dispositivo de salida. El archivo descargado no se ve afectado.

**La onda de sonido no aparece**
Tocá **Reintentar cargar la onda** sobre la línea de tiempo. Si sigue sin aparecer, podés descargar igual.

**¿Dónde quedan las preferencias?**
En `%APPDATA%\VideraCatch\config.json`. En la misma carpeta quedan las miniaturas del historial y, si la conectaste, las cookies de la sesión de YouTube. La copia de vista previa del editor se guarda en la carpeta temporal de Windows y se borra al cerrar el programa.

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
  app.py              Ventana principal: búsqueda, editor y descargas
  actualizar.py       Busca versiones nuevas en Releases y se actualiza
  audio.py            Lista de resultados y pre-escucha
  cuenta.py           Sesión de YouTube (navegadores, cookies, datos de la cuenta)
  iconos.py           Íconos, logos de servicios e ilustraciones (PIL)
  widgets.py          Pantalla del reproductor, línea de tiempo y tooltips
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
