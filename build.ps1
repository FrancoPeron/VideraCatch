<#
.SYNOPSIS
  Compila VideraCatch.exe y arma la carpeta portable lista para usar.

.DESCRIPTION
  1. Instala las dependencias de Python (requirements.txt).
  2. Opcional (-DescargarHerramientas): baja yt-dlp, ffmpeg/ffprobe y deno
     desde sus sitios oficiales a la carpeta del proyecto.
  3. Compila VideraCatch.exe con PyInstaller.
  4. Arma VideraCatch_portable\ con el .exe y las herramientas.
  5. Opcional (-Zip): crea VideraCatch_portable.zip para publicar.
  6. Opcional (-Instalador): crea VideraCatch-Setup.exe (instalador con el
     zip adentro; implica -Zip).

.EXAMPLE
  .\build.ps1 -DescargarHerramientas -Zip
#>
param(
    [switch]$DescargarHerramientas,
    [switch]$Zip,
    [switch]$Instalador
)
if ($Instalador) { $Zip = $true }

# "Continue": pip y PyInstaller escriben avisos en stderr y eso no debe cortar el script.
# Los errores reales se detectan con $LASTEXITCODE y con -ErrorAction Stop en cada cmdlet.
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
$PSDefaultParameterValues["*:ErrorAction"] = "Stop"
$raiz = $PSScriptRoot
Set-Location $raiz

$herramientas = @("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe")
# Python a usar: «py» en la PC; en GitHub Actions se pasa $env:PYTHON = "python"
$py = if ($env:PYTHON) { $env:PYTHON } else { "py" }

function Paso($texto) { Write-Host "`n==> $texto" -ForegroundColor Cyan }

Paso "Instalando dependencias de Python"
& $py -m pip install --quiet --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "No se pudieron instalar las dependencias." }

if ($DescargarHerramientas) {
    $tmp = Join-Path $env:TEMP "videracatch_build_$PID"
    New-Item -ItemType Directory -Force $tmp | Out-Null
    try {
        Paso "Descargando yt-dlp"
        Invoke-WebRequest "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" -OutFile "$raiz\yt-dlp.exe"

        Paso "Descargando ffmpeg y ffprobe (gyan.dev, build essentials)"
        Invoke-WebRequest "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile "$tmp\ffmpeg.zip"
        Expand-Archive "$tmp\ffmpeg.zip" -DestinationPath "$tmp\ffmpeg" -Force
        $bin = Get-ChildItem "$tmp\ffmpeg" -Recurse -Filter ffmpeg.exe | Select-Object -First 1
        Copy-Item $bin.FullName "$raiz\ffmpeg.exe" -Force
        Copy-Item (Join-Path $bin.DirectoryName "ffprobe.exe") "$raiz\ffprobe.exe" -Force

        Paso "Descargando deno"
        Invoke-WebRequest "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip" -OutFile "$tmp\deno.zip"
        Expand-Archive "$tmp\deno.zip" -DestinationPath "$tmp\deno" -Force
        Copy-Item "$tmp\deno\deno.exe" "$raiz\deno.exe" -Force
    }
    finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Paso "Compilando VideraCatch.exe"
& $py -m PyInstaller VideraCatch.spec --noconfirm --log-level WARN
if ($LASTEXITCODE -ne 0) { throw "Falló PyInstaller." }

Paso "Armando VideraCatch_portable"
$destino = Join-Path $raiz "VideraCatch_portable"
New-Item -ItemType Directory -Force $destino | Out-Null
# El programa sale en carpeta: VideraCatch.exe + _internal (se reemplaza entera)
if (Test-Path "$destino\_internal") { Remove-Item "$destino\_internal" -Recurse -Force }
Copy-Item "$raiz\dist\VideraCatch\*" $destino -Recurse -Force
$faltan = @()
foreach ($h in $herramientas) {
    if (Test-Path "$raiz\$h") { Copy-Item "$raiz\$h" $destino -Force } else { $faltan += $h }
}
Copy-Item "$raiz\docs\LEEME.txt" $destino -Force

if ($faltan.Count -gt 0) {
    Write-Warning ("Faltan herramientas: " + ($faltan -join ", ") + ". Corré .\build.ps1 -DescargarHerramientas")
}

if ($Zip) {
    Paso "Creando VideraCatch_portable.zip"
    $archivoZip = Join-Path $raiz "VideraCatch_portable.zip"
    if (Test-Path $archivoZip) { Remove-Item $archivoZip -Force }
    Compress-Archive -Path $destino -DestinationPath $archivoZip -CompressionLevel Optimal
    Write-Host "Zip: $archivoZip ($([math]::Round((Get-Item $archivoZip).Length / 1MB)) MB)"
}

if ($Instalador) {
    Paso "Compilando el instalador"
    & $py -m PyInstaller installer\Instalador.spec --noconfirm --log-level WARN `
        --distpath build\instalador_dist --workpath build\instalador_work
    if ($LASTEXITCODE -ne 0) { throw "Falló la compilación del instalador." }
    # El programa va pegado al final del instalador, comprimido «sólido» (.tar.xz): pesa unos
    # 100 MB menos que el zip común. El zip portable queda normal, para abrirlo con Windows.
    Paso "Comprimiendo el paquete del instalador (tarda unos minutos)"
    $setup = Join-Path $raiz "VideraCatch-Setup.exe"
    & $py "$raiz\installer\empaquetar.py" "$raiz\build\instalador_dist\instalador_base.exe" $destino $setup
    if ($LASTEXITCODE -ne 0) { throw "Falló la compresión del paquete." }
    Write-Host "Instalador: $setup ($([math]::Round((Get-Item $setup).Length / 1MB)) MB)"
}

Write-Host "`nListo: $destino" -ForegroundColor Green
