#!/bin/sh
# Baja deno, comprueba su suma y lo deja en CARPETA/deno. Si ya está, no lo vuelve a bajar.
# Uso: sh empaquetado/deno.sh CARPETA
set -eu
VERSION=2.9.10
SUMA=8ce63c0f2940d01c56d01c24669876398f2308ace98791f0648e882e09cb2b63
ZIP="$1/deno-$VERSION.zip"
mkdir -p "$1"
[ -f "$ZIP" ] || {
    curl -fL -o "$ZIP.parcial" \
        "https://github.com/denoland/deno/releases/download/v$VERSION/deno-x86_64-unknown-linux-gnu.zip"
    mv "$ZIP.parcial" "$ZIP"
}
echo "$SUMA  $ZIP" | sha256sum -c -
python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extract("deno", sys.argv[2])' "$ZIP" "$1"
chmod 755 "$1/deno"
