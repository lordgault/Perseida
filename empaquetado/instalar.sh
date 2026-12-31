#!/bin/sh
# Copia la aplicación como quedará instalada. Lo usan los tres paquetes.
# Uso: sh empaquetado/instalar.sh PREFIJO DESTINO PROGRAMA...
# Los programas (deno, ffmpeg…) y la carpeta «python» se incluyen junto a yt-dlp.
set -eu
ORIGEN="$(cd "$(dirname "$0")/.." && pwd)"
RAIZ="$2$1"
APP="$RAIZ/lib/perseida/perseida"
DOC="$RAIZ/share/doc/perseida"
ID=io.github.lordgault.Perseida
shift 2

cd "$ORIGEN"
find perseida -type f ! -path '*/__pycache__/*' | while read -r f; do
    install -Dm644 "$f" "$RAIZ/lib/perseida/$f"
done
install -Dm755 data/perseida "$RAIZ/bin/perseida"
install -Dm644 "data/$ID.desktop" "$RAIZ/share/applications/$ID.desktop"
install -Dm644 "data/icons/hicolor/scalable/apps/$ID.svg" "$RAIZ/share/icons/hicolor/scalable/apps/$ID.svg"
install -Dm644 "data/$ID.metainfo.xml" "$RAIZ/share/metainfo/$ID.metainfo.xml"
install -Dm644 empaquetado/deb/copyright "$DOC/copyright"
for programa in "$@"; do
    if [ -d "$programa" ]; then     # la carpeta «python», con curl_cffi
        cp -r "$programa" "$APP/piezas/"
        find "$APP/piezas/$(basename "$programa")" -type d -exec chmod 755 {} + -o -type f -exec chmod 644 {} +
        continue
    fi
    install -m755 "$programa" "$APP/piezas/"
    [ "$(basename "$programa")" != ffmpeg ] || cat "$(dirname "$programa")/copyright-ffmpeg" >> "$DOC/copyright"
done
