#!/bin/sh
# Construye los tres paquetes en ~/perseida-build/paquetes/vX.Y y los copia a CARPETA, si se indica.
# No instala nada. En CARPETA no cambia un paquete que ya esté y sea distinto.
# Uso: APPIMAGETOOL=/ruta/a/appimagetool sh empaquetado/todos.sh [CARPETA]
set -eu
AQUI="$(cd "$(dirname "$0")" && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$AQUI/../perseida/__init__.py")"
SALIDA="${COMPILACION:-$HOME/perseida-build}/paquetes/v$VERSION"
COPIA="${1:-}"
[ -z "$COPIA" ] || [ -d "$COPIA" ] || { echo "No existe la carpeta $COPIA" >&2; exit 1; }

for tipo in deb appimage flatpak; do
    echo "== $tipo"
    sh "$AQUI/$tipo/construir.sh" "$SALIDA"
done
if [ -n "$COPIA" ]; then
    for f in "$SALIDA"/perseida*; do
        destino="$COPIA/$(basename "$f")"
        if [ -e "$destino" ] && ! cmp -s "$f" "$destino"; then
            echo "Ya hay otro $destino: no lo cambio" >&2
            exit 1
        fi
        cp "$f" "$destino"
        cmp "$f" "$destino"
        echo "Copiado: $destino"
    done
fi
echo "Terminado:"
(cd "$SALIDA" && sha256sum perseida*)
