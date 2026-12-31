#!/bin/sh
# Construye la AppImage (x86_64). No instala nada.
# Uso: APPIMAGETOOL=/ruta/a/appimagetool sh empaquetado/appimage/construir.sh [CARPETA_DE_SALIDA]
# appimagetool: https://github.com/AppImage/appimagetool/releases
set -eu
. "$(dirname "$0")/../comun.sh"

sh "$ORIGEN/empaquetado/deno.sh" "$COMPILACION"
sh "$ORIGEN/empaquetado/curl_cffi.sh" "$COMPILACION"
sh "$ORIGEN/empaquetado/ffmpeg.sh" "$COMPILACION"
sh "$ORIGEN/empaquetado/instalar.sh" /usr "$RAIZ" "$COMPILACION/deno" "$COMPILACION/python" "$COMPILACION/ffmpeg" "$COMPILACION/ffprobe"
install -m755 "$ORIGEN/empaquetado/appimage/AppRun" "$RAIZ/AppRun"
cp "$RAIZ/usr/share/applications/$ID.desktop" "$RAIZ/usr/share/icons/hicolor/scalable/apps/$ID.svg" "$RAIZ/"
# -n: no valida la ficha AppStream.
ARCH=x86_64 "${APPIMAGETOOL:-appimagetool}" -n ${RUNTIME:+--runtime-file "$RUNTIME"} \
    "$RAIZ" "$SALIDA/perseida-$NOMBRE_VERSION-x86_64.AppImage"
