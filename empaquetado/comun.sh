# Lo que comparten los guiones que construyen los paquetes. Se lee con «.», no se ejecuta.
# Compilan en ~/perseida-build (o en la carpeta que diga COMPILACION).
ORIGEN="$(cd "$(dirname "$0")/../.." && pwd)"
COMPILACION="${COMPILACION:-$HOME/perseida-build}"
SALIDA="${1:-$ORIGEN/../paquetes}"
ID=io.github.lordgault.Perseida
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ORIGEN/perseida/__init__.py")"
ETAPA="$(sed -n 's/^ETAPA = "\([^"]*\)".*/\1/p' "$ORIGEN/perseida/__init__.py" | tr -d ' ')"
NOMBRE_VERSION="$VERSION${ETAPA:+-$ETAPA}"      # en los nombres de archivo
umask 022
mkdir -p "$COMPILACION" "$SALIDA"
SALIDA="$(cd "$SALIDA" && pwd)"
TRABAJO="$(mktemp -d "$COMPILACION/trabajo.XXXXXX")"
trap 'rm -rf "$TRABAJO"' EXIT
RAIZ="$TRABAJO/raiz"
mkdir "$RAIZ"
