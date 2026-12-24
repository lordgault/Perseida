# SPDX-License-Identifier: GPL-3.0-or-later
"""Versiones de yt-dlp: cuáles hay, bajarlas comprobando su firma y elegir la que se usa.

La lista de versiones estables sale de PyPI y los archivos, de GitHub. Las bajadas se guardan en
~/.local/share/perseida/versiones/; la incluida en la aplicación no se toca nunca.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

from . import config, motor
from .i18n import _

INCLUIDA = "2026.12.12"
MOSTRADAS = 5
CADA = 12 * 3600        # segundos entre dos consultas automáticas

LISTA = "https://pypi.org/simple/yt-dlp/"
DESCARGA = "https://github.com/yt-dlp/yt-dlp/releases/download/{version}/{archivo}"

# Clave RSA con la que yt-dlp firma sus sumas (https://github.com/yt-dlp/yt-dlp/blob/master/public.key),
# huella AC0C BBE6 848D 6A87 3464 AF4E 57CF 6593 3B5A 7581.
_E = 65537
_N = int(
    "f4ac5f738c63c0b74b6196de42d5e6f371c0155fb35bd6ff9ea908e4f961197531135428375803399e002b947766fdf66acd"
    "480efa9018ac1eb418a7a0edf7d40dff92d1714a11975e44b61e01aaaa2a14a26d56a50e3bce04ecedbb75bad3b1cb113400"
    "a80ef04cfb88b765aa9a92fad0d21ccabdbb2f1aa681d37798dbd9da22cef9b3f49ca47f0be3e013d1f8cadcb00dad76cccc"
    "7a3e66429d538e3aee97644166754c71750f5f143a9df4b701298d8b0ce712628d6c698d185a26561edcd5a19bb590ece39d"
    "2e458eaff204724b2260c7ee93711e6eecfcf9dababa66405b4316bba4b7eda58439e9294986aff23fdc81ea1ff5fef673e8"
    "4b8ba2a90e47a5b941f012bee167e96a2120ef92e7bee38f7d920f298c976bfd00ed0a2333080eac3f3ca334fe54290a9242"
    "7e8a35d9ee01cd8e670169474a2bb7c320439823adcbc9ce905a41904e28057df4945d61c308ef5a5cd84fdde8ea15680632"
    "d094b2b6e4709916b9663bab9011cbfd391db48cdcae0353d7aab67c66895d5643c9d7b88f49809411be1e4f4e49f2e4bb71"
    "ab3726aaf58ef538c705baecd7804f10ef5f717c4a2ff08505bcd70d2bef02002b76aaa53289dc43fca271395f2faab327c1"
    "0a162a96d7840c4dd027e92bae653a1d5c24e2227c284fb5a38ee14f28a76f7c7d463f86e7a9dcd39f32f10920c812d7f27c"
    "fb085fef4623b26493fcd98d", 16)


_proxy = ""


def usar_proxy(proxy):
    """El de los ajustes; vacío, el del sistema. Solo valen los HTTP (ver proxy_valido)."""
    global _proxy
    _proxy = proxy


def proxy_valido(proxy):
    """Si estas consultas pueden pasar por él. Con un SOCKS no pueden."""
    return not proxy or "://" not in proxy or proxy.lower().startswith("http://")


class Fallo(Exception):
    """El texto se enseña al usuario."""


def clave(version):
    return tuple(int(n) for n in version.split("."))


# ----- lista de versiones -----
def _leer(direccion, maximo, cabeceras=None):
    peticion = urllib.request.Request(direccion, headers={"User-Agent": "Perseida", **(cabeceras or {})})
    manejadores = []
    if _proxy and proxy_valido(_proxy):
        completo = _proxy if "://" in _proxy else "http://" + _proxy
        manejadores.append(urllib.request.ProxyHandler({"http": completo, "https": completo}))
    try:
        with urllib.request.build_opener(*manejadores).open(peticion, timeout=30) as r:
            datos = r.read(maximo + 1)
    except urllib.error.HTTPError as e:
        raise Fallo(_("El servidor de yt-dlp ha respondido con el error {n}.").format(n=e.code)) from e
    except OSError as e:
        raise Fallo(_("No se ha podido conectar. Comprueba internet y prueba otra vez.")) from e
    if len(datos) > maximo:
        raise Fallo(_("La respuesta es demasiado grande y se ha descartado."))
    return datos


def estables(datos):
    """De la respuesta de PyPI, las versiones estables con el nombre de GitHub, de nueva a vieja.

    PyPI quita los ceros (2026.12.6) y GitHub los pone (2026.12.06).
    """
    utiles = {f["filename"].removeprefix("yt_dlp-").removesuffix(".tar.gz")
              for f in datos["files"] if f["filename"].endswith(".tar.gz") and not f.get("yanked")}
    salida = []
    for v in datos["versions"]:
        m = re.fullmatch(r"(\d{4})\.(\d{1,2})\.(\d{1,2})(\.\d{1,3})?", v)
        if m and v in utiles:
            salida.append(f"{m[1]}.{int(m[2]):02}.{int(m[3]):02}{m[4] or ''}")
    return sorted(salida, key=clave, reverse=True)


def _ruta_lista():
    return config.carpeta_datos() / "versiones.json"


def lista_guardada():
    """(versiones, toca_consultar) de la última consulta."""
    d = config.leer_json(_ruta_lista())
    versiones = [v for v in d.get("versiones") or [] if isinstance(v, str) and re.fullmatch(r"[\d.]+\d", v)]
    hace = time.time() - d["fecha"] if isinstance(d.get("fecha"), (int, float)) else CADA
    return versiones, not 0 <= hace < CADA


def consultar():
    """Pregunta a PyPI y devuelve las versiones más recientes."""
    try:
        versiones = estables(json.loads(_leer(LISTA, 20_000_000, {"Accept": "application/vnd.pypi.simple.v1+json"})))
    except (ValueError, KeyError, TypeError) as e:
        raise Fallo(_("No se entiende la lista de versiones recibida.")) from e
    if not versiones:
        raise Fallo(_("La lista de versiones ha llegado vacía."))
    versiones = versiones[:MOSTRADAS]
    try:
        config.guardar_json(_ruta_lista(), {"fecha": time.time(), "versiones": versiones})
    except OSError:
        pass        # se volverá a consultar al abrir
    return versiones


# ----- firma -----
def firma_valida(datos, firma):
    """Comprueba una firma OpenPGP v4 RSA con SHA-512 hecha con la clave de yt-dlp."""
    try:
        if firma[0] != 0x89:                        # paquete de firma con longitud de 2 bytes
            return False
        largo = int.from_bytes(firma[1:3], "big")
        p = firma[3:3 + largo]
        if len(p) != largo or len(firma) != 3 + largo or p[:4] != bytes([4, 0, 1, 10]):  # v4, binaria, RSA, SHA-512
            return False
        fin = 6 + int.from_bytes(p[4:6], "big")     # hasta aquí llega la parte firmada de la cabecera
        cabecera = p[:fin]
        resto = p[fin + 2 + int.from_bytes(p[fin:fin + 2], "big"):]
        bits = int.from_bytes(resto[2:4], "big")
        numero = resto[4:]
        if len(numero) != (bits + 7) // 8:
            return False
        s = int.from_bytes(numero, "big")
    except IndexError:
        return False
    if not 0 < s < _N:
        return False
    resumen = hashlib.sha512(datos + cabecera + b"\x04\xff" + len(cabecera).to_bytes(4, "big")).digest()
    # Relleno PKCS #1 v1.5: se compara el bloque entero.
    info = bytes.fromhex("3051300d060960864801650304020305000440") + resumen
    tamano = (_N.bit_length() + 7) // 8
    esperado = b"\x00\x01" + b"\xff" * (tamano - len(info) - 3) + b"\x00" + info
    return pow(s, _E, _N).to_bytes(tamano, "big") == esperado


def suma_de(sumas, archivo):
    for linea in sumas.decode("ascii", "replace").splitlines():
        partes = linea.split()
        if len(partes) == 2 and partes[1].lstrip("*") == archivo:
            return partes[0].lower()
    return None


# ----- versiones guardadas -----
def carpeta():
    return config.carpeta_datos() / "versiones"


def ruta(version):
    """El yt-dlp de esa versión; "" es la incluida."""
    return carpeta() / version / "yt-dlp" if version and version != INCLUIDA else motor.INCLUIDO


def guardada(version):
    return ruta(version).is_file()


def bajar(version):
    """Baja esa versión, comprueba firma y suma, y que se abre. No cambia la que está en uso."""
    if guardada(version):
        return
    sumas = _leer(DESCARGA.format(version=version, archivo="SHA2-256SUMS"), 100_000)
    firma = _leer(DESCARGA.format(version=version, archivo="SHA2-256SUMS.sig"), 10_000)
    if not firma_valida(sumas, firma):
        raise Fallo(_("La firma de yt-dlp {version} no es correcta. No se ha instalado.").format(version=version))
    datos = _leer(DESCARGA.format(version=version, archivo="yt-dlp"), 50_000_000)
    if hashlib.sha256(datos).hexdigest() != suma_de(sumas, "yt-dlp"):
        raise Fallo(_("El archivo de yt-dlp {version} ha llegado mal. No se ha instalado.").format(version=version))
    temporal = None
    try:
        carpeta().mkdir(parents=True, exist_ok=True)
        temporal = tempfile.mkdtemp(prefix=".bajando-", dir=carpeta())
        archivo = os.path.join(temporal, "yt-dlp")
        with open(archivo, "wb") as f:
            f.write(datos)
        # La firma vale para cualquier versión: así no se cuela una vieja con el nombre de otra.
        if motor.version(archivo) != version:
            raise Fallo(_("yt-dlp {version} no funciona en este equipo. No se ha instalado.").format(version=version))
        os.replace(temporal, carpeta() / version)
    except (OSError, subprocess.SubprocessError) as e:
        raise Fallo(_("No se ha podido guardar yt-dlp: {error}").format(error=e)) from e
    finally:
        if temporal:
            shutil.rmtree(temporal, ignore_errors=True)


def limpiar(conservar):
    """Borra las versiones bajadas que ya no salen en la lista. Solo toca la carpeta de la aplicación."""
    if not carpeta().is_dir():
        return
    for c in carpeta().iterdir():
        if c.is_dir() and not c.is_symlink() and re.fullmatch(r"[\d.]+\d", c.name) and c.name not in conservar:
            shutil.rmtree(c, ignore_errors=True)
