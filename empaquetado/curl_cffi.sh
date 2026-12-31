#!/bin/sh
# Baja curl_cffi, con lo que necesita, comprueba sus sumas y lo deja en CARPETA/python.
# Con él, yt-dlp puede hacerse pasar por un navegador. yt-dlp 2026.12.12 no admite la 0.18.
# Uso: sh empaquetado/curl_cffi.sh CARPETA
set -eu
PIEZAS="$1/python-piezas"
RUEDA=manylinux2014_x86_64.manylinux_2_17_x86_64.whl
mkdir -p "$PIEZAS"
rm -rf "$1/python"

# De cffi solo hace falta su parte compilada, una por versión de Python: la AppImage y el .deb usan el del sistema.
while read -r suma ruta; do
    archivo="$PIEZAS/$(basename "$ruta")"
    [ -f "$archivo" ] || {
        curl -fL -o "$archivo.parcial" "https://files.pythonhosted.org/packages/$ruta"
        mv "$archivo.parcial" "$archivo"
    }
    echo "$suma  $archivo" | sha256sum -c -
    python3 - "$archivo" "$1/python" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    z.extractall(sys.argv[2], [n for n in z.namelist() if not n.startswith("cffi/")])
PY
done <<LISTA
1772943383feef3e9d3234c0f7955a7a03de8ccf4b9d765a61d03fa3918bd232 cc/08/e381c2b9883fa1416ef440a44b39f38363b7d2888311f95591394b2c61b5/curl_cffi-0.17.1-cp310-abi3-$RUEDA
7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f 6d/39/5eec3296860b94ac20bb8ed807725b88f6adfab3f343df592afd975f5f86/certifi-2026.11.20-py3-none-any.whl
34e261f78cb6ceaaa36f42f2613f4380d94d9c759a9c73c769ee6e0247364632 f7/a4/4399daaf8f7dfee9d7c3327fdb0426ee041cc63edc358b93911ceb2bfc7a/cffi-2.1.1-cp311-cp311-$RUEDA
c1453022f490d2459a11819d83ad1d586e9ff65a12ac3e705ffebd46d3685dcf b1/db/dceb9dd5b231e1da801793f8acc9f3c52a7e1afe40bb1aae37e02b0faad5/cffi-2.1.1-cp312-cp312-$RUEDA
a931079504ecc49efed7744c476a5c343a92fabf66dec2db95edb1b2fdc770e2 95/95/86342356ff5953b3fb06f7ef7c5bee212d45e770abc7218d451b9148313c/cffi-2.1.1-cp313-cp313-$RUEDA
b0431303acaea1089ad4b3e9ce4e6518193def1118d4073ca848635ee4ea2e96 e9/02/4e7d553a7ac4b4238b38b3c1b80d486e9d4436f8d2acbf87a0997fe3f402/cffi-2.1.1-cp314-cp314-$RUEDA
aeae0e330c9f6acd681f647d46cefd30c29f93e3392882e792e82080c9691399 44/16/29e6d01b388bef055ecd6ca8244b3f4d336bd09e92d5d892187b9601084e/cffi-2.1.1-cp315-cp315-$RUEDA
LISTA
