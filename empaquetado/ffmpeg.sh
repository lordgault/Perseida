#!/bin/sh
# Baja ffmpeg y ffprobe, comprueba su suma y los deja en CARPETA. Si ya están, no los vuelve a bajar.
# Uso: sh empaquetado/ffmpeg.sh CARPETA
set -eu
VERSION=N-130525-gb9328a5bc5-20261221
SUMA=c01b060fd44d38ae19de9402b7312191c38f7b5a40a6845f2957d47c6aba705f
NOMBRE=ffmpeg-master-latest-linux64-gpl
TAR="$1/ffmpeg-$VERSION.tar.xz"
mkdir -p "$1"
[ -f "$TAR" ] || {
    curl -fL -o "$TAR.parcial" "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/$NOMBRE.tar.xz"
    # Esa dirección da siempre la última: cuando cambie, hay que poner al día VERSION, SUMA y copyright-ffmpeg.
    echo "$SUMA  $TAR.parcial" | sha256sum -c - || { echo "Ha salido otro ffmpeg: actualiza $0" >&2; exit 1; }
    mv "$TAR.parcial" "$TAR"
}
echo "$SUMA  $TAR" | sha256sum -c -
tar -xJf "$TAR" -C "$1" --strip-components=2 "$NOMBRE/bin/ffmpeg" "$NOMBRE/bin/ffprobe"
