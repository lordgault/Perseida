#!/bin/sh
# Construye el .flatpak (x86_64). No instala nada ni necesita el SDK: no hay nada que compilar.
# Uso: sh empaquetado/flatpak/construir.sh [CARPETA_DE_SALIDA]
set -eu
. "$(dirname "$0")/../comun.sh"
OBRA="$TRABAJO/flatpak"

sh "$ORIGEN/empaquetado/deno.sh" "$COMPILACION"
sh "$ORIGEN/empaquetado/curl_cffi.sh" "$COMPILACION"
sh "$ORIGEN/empaquetado/ffmpeg.sh" "$COMPILACION"
# Lo mismo que hace «flatpak build-init», que exige tener instalado el SDK aunque no se use.
mkdir -p "$OBRA/files" "$OBRA/var/tmp"
cat > "$OBRA/metadata" <<FICHA
[Application]
name=$ID
runtime=org.gnome.Platform/x86_64/51
sdk=org.gnome.Sdk/x86_64/51
FICHA
sh "$ORIGEN/empaquetado/instalar.sh" "" "$OBRA/files" "$COMPILACION/deno" "$COMPILACION/python" "$COMPILACION/ffmpeg" "$COMPILACION/ffprobe"
# Permisos: internet, ventana, y guardar en la carpeta que elija el usuario, también en otros discos.
flatpak build-finish "$OBRA" --command=perseida \
    --share=network --share=ipc --socket=wayland --socket=fallback-x11 --device=dri \
    --filesystem=xdg-videos --filesystem=xdg-music \
    --filesystem=home --filesystem=/media --filesystem=/run/media --filesystem=/mnt
flatpak build-export "$TRABAJO/repo" "$OBRA" stable
flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
    "$TRABAJO/repo" "$SALIDA/perseida-$NOMBRE_VERSION-x86_64.flatpak" "$ID" stable
