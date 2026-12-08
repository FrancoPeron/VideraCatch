<p align="center">
  <img src="docs/banner.png" alt="VideraCatch" width="640">
</p>

<p align="center">
  <b>Buscá y descargá videos y música de YouTube, YouTube Music y SoundCloud, y recortá solo la parte que necesitás.</b><br>
  Programa de escritorio para Windows y Mac<br>
  <a href="https://francoperon.github.io/VideraCatch/">Página web</a> · <a href="../../releases/latest">Descargar</a>
</p>

---

<p align="center">
  <img src="docs/captura-descarga.png" alt="VideraCatch: pantalla principal" width="860">
</p>

## Características

- **Un solo buscador**: escribí un video, una canción o un artista, o pegá un link. Busca a la vez en **YouTube**, **YouTube Music** y **SoundCloud**, y también acepta links de **Bandcamp**.
- **Resultados agrupados por servicio** que aparecen a medida que llegan: los videos y las canciones se distinguen a simple vista y cada uno tiene su botón **Descargar**.
- **Búsquedas recientes**: al tocar el buscador aparecen las últimas que hiciste.
- **Vista previa al instante**: el video o la canción se reproduce directo desde internet, sin bajarlo, en la calidad para ver que elijas (HD por defecto).
- **Video o solo audio** en la misma pantalla: un interruptor **Solo audio** pasa de un modo al otro.
- **Editor de recorte visual** en una vista propia (botón **Editar**): línea de tiempo con miniaturas (o con la onda de sonido en audio) y manijas para marcar inicio y fin.
- **Zoom en la línea de tiempo** para conciertos y audios largos.
- **Encuadre con seguimiento**: recortá a 9:16, 1:1 o 4:5 y el encuadre sigue solo a la persona o el objeto que marques, para pasar un video horizontal a vertical sin perderlo de vista. Con personas, un detector lo mantiene encima aunque salte, gire o se achique, y solo se detiene en cambios de plano reales.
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
  <img src="docs/img/editor.jpg" alt="VideraCatch: editor de recorte con encuadre vertical 9:16" width="860">
</p>

## Descargar

Entrá a **[Releases](../../releases/latest)** y elegí según tu sistema. En Windows hay dos opciones:

### Opción 1: instalador (recomendado)

1. Bajá `VideraCatch-Setup.exe` (unos 140 MB) y abrilo.
2. Tocá **Instalar**. Se instala solo para tu usuario, sin pedir permisos de administrador, en `%LOCALAPPDATA%\Programs\VideraCatch`.
3. Abrilo desde el menú Inicio o desde el acceso directo del escritorio.

Para desinstalarlo: **Configuración → Aplicaciones → Aplicaciones instaladas → VideraCatch → Desinstalar**. Tus preferencias quedan guardadas en `%APPDATA%\VideraCatch` por si lo volvés a instalar. Para actualizar a una versión nueva, abrí el instalador nuevo y se instala encima.

### Opción 2: portable (sin instalar)

1. Bajá `VideraCatch_portable.zip` (unos 200 MB).
2. Descomprimilo donde quieras (por ejemplo en `Documentos` o en un pendrive).
3. Abrí `VideraCatch.exe`.

> **Requisitos:** Windows 10 u 11 de 64 bits. No hace falta instalar Python ni nada más.

> **"Windows protegió su PC"**: el programa no está firmado digitalmente, así que la primera vez Windows SmartScreen puede mostrar ese aviso. Tocá **Más información → Ejecutar de todas formas**.

Dejá todos los archivos de la carpeta juntos:

| Archivo | Para qué sirve |
|---|---|
| `VideraCatch.exe` y `_internal\` | El programa |
| `yt-dlp.exe` | Obtiene la información y descarga los videos |
| `ffmpeg.exe` / `ffprobe.exe` | Une audio y video, recorta y convierte formatos |
| `deno.exe` | Motor de JavaScript que yt-dlp necesita para YouTube |

> No pongas la carpeta dentro de `Archivos de programa`: el botón **Actualizar yt-dlp** necesita poder escribir en ella.

### Mac

1. Bajá el `.dmg` según el chip de tu Mac (menú Apple → **Acerca de esta Mac**):
   - **Chip Apple (M1 a M4):** `VideraCatch-mac-apple-silicon.dmg`
   - **Intel:** `VideraCatch-mac-intel.dmg`
2. Abrilo y arrastrá **VideraCatch** a **Aplicaciones**.
3. La primera vez, como no está firmado por Apple, macOS puede decir que no se puede abrir: andá a **Ajustes del Sistema → Privacidad y seguridad → Abrir igualmente** (o clic derecho sobre la app → **Abrir**).

> **Requisitos:** macOS 11 o más nuevo. Las preferencias quedan en `~/Library/Application Support/VideraCatch` y los videos se guardan en **Películas**. En Mac la app avisa cuando hay versión nueva y abre la página para bajar el `.dmg`.

## Cómo se usa

### Buscar y descargar

1. Escribí en la barra de arriba lo que buscás (un video, una canción, un artista) o pegá un link con el botón de **pegar** o con `Ctrl+V`. La búsqueda arranca sola; también podés tocar **Buscar**.
2. Aparece la lista de resultados. Los videos se ven con su miniatura apaisada y las canciones con su portada cuadrada; la etiqueta de color dice de qué servicio es cada uno.
3. Tocá **Descargar** en el que quieras. Se abre la vista de descarga con el editor listo.
4. Elegí **Calidad** y **Formato** (o activá **Solo audio**), revisá el nombre del archivo y la carpeta (**Guardar en…**).
5. Tocá **Descargar**. La barra muestra el porcentaje, la velocidad y el tiempo restante.
6. Al terminar aparece la tarjeta **Descarga completa** con el nombre y el tamaño del archivo: **Abrir** lo reproduce y **Ver en carpeta** lo muestra en el Explorador.

**← Resultados** (a la izquierda del buscador) vuelve a la lista sin perder la búsqueda. Mientras descarga, el botón pasa a **Cancelar** y no se puede volver ni buscar otra cosa hasta que termine.

### Actualizaciones

Al abrirse, VideraCatch se fija si hay una versión nueva en Releases. Si la hay, aparece arriba a la derecha el botón **Actualizar a x.y.z**: muestra las novedades y, con **Actualizar ahora**, baja la versión nueva, se cierra, la instala y se vuelve a abrir sola. Tus preferencias, tu sesión y tu historial se conservan. Funciona igual en la versión instalada y en la portable.

### Historial de descargas

El botón con el reloj (al lado del de los colores) despliega tus últimas 100 descargas, con miniatura, fecha, tamaño, formato y si fue un recorte. Tocá una para abrirla o el ícono de carpeta para verla en el Explorador. Si moviste o borraste el archivo, la fila aparece en gris. **Borrar historial** vacía la lista sin tocar tus archivos.

### Vista previa

Al abrir un video se muestra enseguida **en HD (720p), directo desde internet**; el menú al lado de **Editar** cambia la calidad para ver (360p a 1080p) y es también la de la copia del editor. Lo elegido se recuerda. Esto no cambia la calidad del archivo que se descarga; una canción se escucha igual, sin bajarla. **▶** reproduce y la barra adelanta a cualquier momento. Si solo querés bajarlo, tocá **Descargar** directamente: no hace falta cargar el editor.

Al tocar el buscador aparecen tus **búsquedas recientes** (se filtran mientras escribís; ↑ ↓ y Enter, o un clic, para repetir una; la ✕ quita una). Se guardan las que buscaste con Enter o Buscar y aquellas de las que abriste un resultado.

La búsqueda muestra los resultados **agrupados por servicio** (YouTube, YouTube Music, SoundCloud) y cada grupo aparece apenas ese servicio responde, sin esperar a los demás.

### Recortar un fragmento

1. Abrí un resultado como siempre.
2. Tocá **Editar** (debajo del reproductor). En video te pregunta en qué calidad querés editar (HD por defecto; más baja carga más rápido, y no cambia la calidad del archivo final). Se abre el editor en una vista aparte: primero una barra muestra cómo baja lo que necesita (en video una copia en esa calidad; en audio la pista, para dibujar la onda) y después aparece el editor. Mientras no muevas las manijas, la selección abarca todo y se descarga completo. **← Salir del editor** (a la izquierda del buscador) vuelve a la vista previa y descarta el recorte y el encuadre. También podés descargar desde el editor.
3. Usá la barra del editor, ordenada en secciones (**Recorte**, **Encuadre** y **Calidad de vista**), y la línea de tiempo:
   - **Arrastrá las manijas** para marcar dónde empieza y dónde termina el recorte. Arriba de la selección ves cuántos segundos dura.
   - **Hacé clic (o arrastrá) en cualquier punto** para mover el cabezal blanco.
   - **▶** reproduce la selección con sonido.
   - **Inicio / Fin** ponen la manija donde está el cabezal, o escribí los tiempos (`1:30`, `1:30.5` o `1:02:03`) y apretá `Enter`.
4. El botón pasa a **Descargar recorte**. Para volver al video entero, tocá **Usar video completo**.
5. Tocá **Descargar recorte**. Se descarga **solo ese fragmento**, y el corte cae justo donde marcaste (se recodifican solo los bordes).

#### Zoom

Para audios o videos largos, usá **−** y **+** (arriba a la derecha de la línea de tiempo) o la **rueda del mouse** sobre la línea de tiempo: acerca en el punto donde está el puntero. Con `Shift` + rueda o arrastrando la barrita de abajo te movés por el tramo. Tocá el nivel (por ejemplo `4×`) para volver a ver todo. Mientras reproduce, la vista sigue al cabezal.

#### Encuadre (vertical, cuadrado…)

El menú de la sección **Encuadre** recorta la imagen: **9:16 · Celular**, **1:1 · Cuadrado**, **4:5 · Vertical**, **16:9 · Ancho** o **Libre**. Arrastrá el recuadro para ubicarlo y agrandalo o achicalo desde las esquinas.

#### Seguimiento: que el encuadre siga algo

Con un encuadre elegido aparecen los botones de seguimiento justo arriba de la línea de tiempo, entre el tiempo del cabezal y el zoom:

1. Poné el cabezal en un momento donde se vea bien lo que querés seguir (una persona, un auto, una pelota…).
2. Tocá **Seguir algo** y marcá eso en el video arrastrando un recuadro (o haciendo clic encima). `Esc` cancela.
3. VideraCatch lo sigue hacia adelante y hacia atrás dentro de la selección (unas 4 veces más rápido que el video). El encuadre queda centrado sobre eso y se mueve suave, sin temblar.
4. Debajo de la línea de tiempo, una barrita marca el tramo seguido. Si algo lo tapa un momento o se mueve muy rápido, lo reencuentra solo; si es una persona, el detector de personas la vuelve a encontrar varias veces por segundo, así el encuadre no se «despega» aunque salte, gire o se achique. El seguimiento **se detiene en los cambios de plano** (un flash, un cambio de luz, un paneo rápido o alguien que pasa por delante no cuentan) o si **lo pierde de vista** por más tiempo, y te dice dónde (por ejemplo «Paró en 0:44.2 y 0:50.9 · cambio de plano»). El botón **Marcar en…** lleva el cabezal justo a la toma nueva para que marques ahí y sigas; lo que ya estaba seguido se mantiene.
5. Para corregir, mové el encuadre a mano en ese momento: queda un **punto** (rombo en la línea) y **vuelve a seguir desde ahí** hacia adelante (y hacia atrás hasta donde el seguimiento ya estaba bien), así una sola corrección arregla todo lo que venía desviado. **+ Punto** guarda la posición actual (con varios puntos y sin seguimiento, el encuadre viaja de uno a otro, como un paneo), **− Punto** quita el más cercano al cabezal y **Borrar** vuelve al encuadre quieto.
6. Al reproducir ves el encuadre moviéndose. Al descargar, el recorte se hace cuadro por cuadro sobre el video en la calidad elegida.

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

**El editor dice "No se pudo bajar la copia para editar"**
Tocá **Reintentar** o elegí una calidad más baja al entrar al editor. También podés descargar el video entero desde la vista previa. Si pasa con todos los videos, actualizá yt-dlp.

**La reproducción del editor no tiene sonido**
El sonido de la vista previa usa el reproductor de Windows; revisá el volumen y el dispositivo de salida. El archivo descargado no se ve afectado.

**La onda de sonido no aparece**
Tocá **Reintentar cargar la onda** sobre la línea de tiempo. Si sigue sin aparecer, podés descargar igual.

**¿Dónde quedan las preferencias?**
En `%APPDATA%\VideraCatch\config.json`. En la misma carpeta quedan las miniaturas del historial y, si la conectaste, las cookies de la sesión de YouTube. La copia del editor se guarda en la carpeta temporal de Windows y se borra al cerrar el programa.

## Compilar desde el código

Requisitos: Windows 10/11, [Python 3.10 o superior](https://www.python.org/downloads/) con el lanzador `py`.

```powershell
git clone https://github.com/FrancoPeron/VideraCatch.git
cd VideraCatch
.\build.ps1 -DescargarHerramientas -Instalador
```

El script:

1. instala las dependencias de `requirements.txt` (CustomTkinter, Pillow, OpenCV, PyInstaller);
2. con `-DescargarHerramientas`, baja `yt-dlp.exe`, `ffmpeg.exe`/`ffprobe.exe` y `deno.exe` desde sus sitios oficiales;
3. compila el programa con PyInstaller (`VideraCatch.exe` + carpeta `_internal`, que arranca más rápido que un solo .exe);
4. arma la carpeta `VideraCatch_portable\` lista para usar;
5. con `-Zip`, crea `VideraCatch_portable.zip` para publicar;
6. con `-Instalador`, crea además `VideraCatch-Setup.exe`, el instalador con el programa adentro. El programa va comprimido «de corrido» (`.tar.xz`, ver `installer/empaquetar.py`): como `ffmpeg.exe` y `ffprobe.exe` son casi iguales ocupan como uno, y el instalador pesa unos 140 MB en vez de 220. Comprimirlo tarda unos minutos.

Para correrlo sin compilar (con las herramientas en la carpeta del proyecto o en el `PATH`):

```powershell
py -m pip install -r requirements.txt
py main.py
```

### Versión para Mac

La compila GitHub Actions en sus Mac (`.github/workflows/mac.yml`): pestaña **Actions → Versión para Mac → Run workflow**, y al publicar un Release se suben solos `VideraCatch-mac-apple-silicon.dmg` y `VideraCatch-mac-intel.dmg`. En un Mac propio: `bash build_mac.sh` (usa `VideraCatch-mac.spec` y baja `yt-dlp`, `ffmpeg`/`ffprobe` y `deno` para esa arquitectura). La app no está firmada por Apple: la primera vez hay que abrirla con clic derecho → **Abrir** (o en **Ajustes → Privacidad y seguridad → Abrir igualmente**). Lo propio de cada sistema (carpetas, abrir archivos, fuentes, sonido) está en `videracatch/plataforma.py`.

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
- **Vista previa**: se reproduce directo de los links de YouTube o SoundCloud (FFmpeg decodifica y el sonido sale por el reproductor de Windows), sin bajar el archivo.
- **Editor**: al tocar **Editar** se baja una copia en la calidad elegida (720p por defecto) a la carpeta temporal. [FFmpeg](https://ffmpeg.org/) extrae las miniaturas de la línea de tiempo y el cuadro del cabezal. La reproducción decodifica fotogramas con FFmpeg (el ritmo lo marca el programa) y el audio del tramo se reproduce con el sonido de Windows, para que arranquen juntos.
- **Seguimiento**: [OpenCV](https://opencv.org/) con VitTrack, una red neuronal chica (700 KB, de [OpenCV Zoo](https://github.com/opencv/opencv_zoo)) que sigue lo marcado sobre la copia de 360p, leída con FFmpeg. Si lo marcado es una persona (o su cara), un detector de personas (NanoDet-Plus, 3,8 MB, también de OpenCV Zoo) la reencuentra por el color de su ropa cuando algo la tapa o el tracker se confunde. Con personas, el detector además endereza al tracker cada 0,2 s. Se corta en los cambios de plano, que detecta comparando las formas de una miniatura en gris (no los colores ni la luz) y confirmando con los cuadros siguientes que la imagen anterior no vuelve y la toma nueva se mantiene; y cuando la pierde por más de unos segundos. El recorrido se suaviza y, al descargar, FFmpeg recorta cuadro por cuadro con `sendcmd` + `crop`.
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
  seguimiento.py      Encuadre que sigue algo: tracker, detector de personas, recorrido y recorte móvil
  ytdlp.py            Armado de comandos de yt-dlp y lectura de su salida
  utils.py            Tiempos, nombres de archivo, ffmpeg
  config.py           Rutas, herramientas y preferencias
  theme.py            Colores
tests/                Pruebas unitarias
installer/            Instalador (instalador.py, empaquetar.py e Instalador.spec)
VideraCatch.spec      Configuración de PyInstaller
build.ps1             Compila y arma la carpeta portable
requirements.txt      Dependencias de Python
assets/               Logo (SVG original, PNG, ICO), script que los genera y modelos de seguimiento (ONNX)
docs/                 Página web (index.html, para GitHub Pages), capturas, banner y LEEME.txt
```

## Créditos

VideraCatch se apoya en estos proyectos, que se distribuyen junto al programa con sus propias licencias:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp): Unlicense
- [FFmpeg](https://ffmpeg.org/), compilación de [gyan.dev](https://www.gyan.dev/ffmpeg/builds/): GPL v3
- [Deno](https://github.com/denoland/deno): MIT
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter): MIT
- [Pillow](https://github.com/python-pillow/Pillow): MIT-CMU
- [OpenCV](https://opencv.org/) y NumPy: Apache 2.0 y BSD
- Modelos VitTrack y NanoDet-Plus de [OpenCV Zoo](https://github.com/opencv/opencv_zoo): Apache 2.0

Las capturas usan [Big Buck Bunny](https://peach.blender.org/) (© Blender Foundation, CC BY 3.0).

## Aviso

VideraCatch es una herramienta para uso personal. Descargá solo contenido sobre el que tengas derechos o permiso, y respetá los términos de servicio de YouTube y los derechos de autor de cada creador.
