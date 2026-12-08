#!/usr/bin/env bash
# Compila VideraCatch para Mac y arma el .dmg (corre en GitHub Actions: .github/workflows/mac.yml).
#   ./build_mac.sh            usa la arquitectura de la máquina (arm64 = Apple Silicon, x86_64 = Intel)
# Requiere Python 3 con las dependencias de requirements.txt instaladas.
set -euo pipefail
cd "$(dirname "$0")"

ARCH="$(uname -m)"
case "$ARCH" in
  arm64)  FF_ARCH=arm64; DENO_ARCH=aarch64; NOMBRE=apple-silicon ;;
  x86_64) FF_ARCH=amd64; DENO_ARCH=x86_64;  NOMBRE=intel ;;
  *) echo "Arquitectura no soportada: $ARCH"; exit 1 ;;
esac
PY="${PYTHON:-python3}"
VERSION="$("$PY" -c 'import videracatch; print(videracatch.__version__)')"

echo "== VideraCatch $VERSION para Mac ($ARCH)"
rm -rf build dist
"$PY" -m PyInstaller VideraCatch-mac.spec --noconfirm

APP="dist/VideraCatch.app"
DESTINO="$APP/Contents/MacOS"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "== Herramientas"
curl -fsSL -o "$DESTINO/yt-dlp" https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_macos
for t in ffmpeg ffprobe; do
  curl -fsSL -o "$TMP/$t.zip" "https://ffmpeg.martin-riedl.de/redirect/latest/macos/$FF_ARCH/release/$t.zip"
  unzip -q -o "$TMP/$t.zip" -d "$TMP/$t"
  cp "$(find "$TMP/$t" -type f -name "$t" | head -1)" "$DESTINO/$t"
done
curl -fsSL -o "$TMP/deno.zip" "https://github.com/denoland/deno/releases/latest/download/deno-$DENO_ARCH-apple-darwin.zip"
unzip -q -o "$TMP/deno.zip" -d "$TMP/deno"
cp "$TMP/deno/deno" "$DESTINO/deno"
chmod 755 "$DESTINO/yt-dlp" "$DESTINO/ffmpeg" "$DESTINO/ffprobe" "$DESTINO/deno"

echo "== Comprobación de las herramientas"
"$DESTINO/ffmpeg" -hide_banner -version | head -1
"$DESTINO/ffprobe" -hide_banner -version | head -1
"$DESTINO/deno" --version | head -1
"$DESTINO/yt-dlp" --version

# Se agregaron binarios a la .app: hay que volver a firmarla (firma local, sin cuenta de Apple)
echo "== Firma ad-hoc"
xattr -cr "$APP"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

echo "== .dmg"
DMG="dist/VideraCatch-mac-$NOMBRE.dmg"          # nombre fijo: el link de /releases/latest sirve siempre
mkdir -p "$TMP/dmg"
cp -R "$APP" "$TMP/dmg/"
ln -s /Applications "$TMP/dmg/Aplicaciones"
hdiutil create -volname "VideraCatch" -srcfolder "$TMP/dmg" -ov -format UDZO "$DMG" >/dev/null
du -h "$DMG"
echo "Listo: $DMG"
