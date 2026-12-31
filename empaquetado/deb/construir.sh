#!/bin/sh
# Construye el .deb para Ubuntu 26.04 (amd64) con dpkg-deb. No instala nada.
# Uso: sh empaquetado/deb/construir.sh [CARPETA_DE_SALIDA]
set -eu
. "$(dirname "$0")/../comun.sh"

sh "$ORIGEN/empaquetado/deno.sh" "$COMPILACION"
sh "$ORIGEN/empaquetado/curl_cffi.sh" "$COMPILACION"
sh "$ORIGEN/empaquetado/instalar.sh" /usr "$RAIZ" "$COMPILACION/deno" "$COMPILACION/python"
gzip -9nc "$ORIGEN/empaquetado/deb/changelog" > "$RAIZ/usr/share/doc/perseida/changelog.gz"
mkdir "$RAIZ/DEBIAN"
cat > "$RAIZ/DEBIAN/control" <<CTRL
Package: perseida
Version: $VERSION${ETAPA:+~$ETAPA}
Section: video
Priority: optional
Architecture: amd64
Installed-Size: $(du -sk "$RAIZ/usr" | cut -f1)
Depends: python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.5), ffmpeg, libc6 (>= 2.27), libgcc-s1
Recommends: python3-secretstorage
Maintainer: Patrick <lordgault@users.noreply.github.com>
Homepage: https://github.com/lordgault/Perseida
Description: Interfaz gráfica para yt-dlp
 Analiza enlaces y descarga vídeo, audio y listas, con subtítulos, carátula
 y capítulos. Incluye yt-dlp, deno y curl_cffi; ffmpeg es el de Ubuntu.
CTRL
dpkg-deb --root-owner-group -Zxz --build "$RAIZ" "$SALIDA/perseida_${NOMBRE_VERSION}_amd64.deb"
