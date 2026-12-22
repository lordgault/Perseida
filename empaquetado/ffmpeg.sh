#!/bin/sh
# Baja ffmpeg y ffprobe, comprueba la suma que publica el proyecto y los deja en CARPETA,
# con copyright-ffmpeg. Si ya están, no los vuelve a bajar: para renovarlos, borra ffmpeg.tar.xz.
# Uso: sh empaquetado/ffmpeg.sh CARPETA
set -eu
BASE=https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest
NOMBRE=ffmpeg-master-latest-linux64-gpl
TAR="$1/ffmpeg.tar.xz"
mkdir -p "$1"
[ -f "$TAR" ] || {
    curl -fL -o "$TAR.parcial" "$BASE/$NOMBRE.tar.xz"
    SUMA="$(curl -fsSL "$BASE/checksums.sha256" | sed -n "s/^\([0-9a-f]\{64\}\)  $NOMBRE\.tar\.xz\$/\1/p")"
    [ -n "$SUMA" ] || { echo "No encuentro la suma de ffmpeg" >&2; exit 1; }
    echo "$SUMA  $TAR.parcial" | sha256sum -c -
    mv "$TAR.parcial" "$TAR"
}
tar -xJf "$TAR" -C "$1" --strip-components=2 "$NOMBRE/bin/ffmpeg" "$NOMBRE/bin/ffprobe"
# La versión, como N-130525-gb9328a5bc5-20261221, lleva dentro el código fuente del que sale.
VERSION="$("$1/ffmpeg" -version | sed -n '1s/^ffmpeg version \([^ ]*\).*/\1/p')"
FUENTE="$(echo "$VERSION" | sed -n 's/^N-[0-9]*-g\([0-9a-f]*\)-.*/\1/p')"
[ -n "$FUENTE" ] || { echo "No entiendo la versión de ffmpeg: $VERSION" >&2; exit 1; }
sed "s/@VERSION@/$VERSION/; s/@FUENTE@/$FUENTE/" "$(dirname "$0")/deb/copyright-ffmpeg" > "$1/copyright-ffmpeg"
echo "ffmpeg $VERSION"
