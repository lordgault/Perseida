# SPDX-License-Identifier: GPL-3.0-or-later
"""La carpeta de trabajo de cada descarga y el paso de lo terminado a la de destino, sin sustituir nada.

Cada descarga trabaja en una carpeta propia, dentro de la de destino para no copiar entre discos.
"""

import json
import os
import re
import secrets
import shutil
from pathlib import Path

NOMBRE = re.compile(r"\.perseida-[0-9a-f]{16}")
# Dentro, una carpeta por vídeo: en una lista, dos con el mismo título no se mezclan.
SUBCARPETA = ".v-%(extractor_key).30B-%(id).60B/"
CAPITULO = re.compile(r" - \d{3,} ")       # ver opciones.CAPITULO
A_MEDIAS = re.compile(r"\.(part|ytdl|temp|tmp)$|\.part-Frag\d+(\.part)?$|\.temp\.[^.]+$|\.concat$")


# Lo que YouTube y SoundCloud añaden al nombre del artista: «Mariah Carey - Videos», «Mariah Carey (Tracks)».
_ANADIDOS = (re.compile(r"^(?:Uploads from |Album - )"),
             re.compile(r"(?: - (?:Topic|Home|Videos|Shorts|Live|Releases|Playlists|Podcasts)| \((?:All|Tracks|Albums|Sets|Reposts|Likes|Spotlight)\))$"))


def nombre_carpeta(texto):
    """Un nombre de carpeta a partir de lo que ha escrito alguien, o «» si no queda nada. Nunca sale de su sitio."""
    texto = re.sub(r"[\x00-\x1f\x7f]+", " ", texto).replace("/", "-")
    texto = re.sub(r'[<>:"|?*\\]+', "_", texto)      # valen en Linux, pero no en un disco de Windows
    if os.path.expandvars(texto) != texto:          # yt-dlp cambiaría «$HOME» por su valor
        texto = texto.replace("$", "")
    texto = texto.encode("utf-8", "ignore")[:150].decode("utf-8", "ignore")
    return texto.strip(" .~")


def carpeta_de_lista(titulo):
    """El nombre de carpeta para una lista con ese título: «Mariah Carey - Videos» da «Mariah Carey»."""
    titulo, antes = titulo[:300], None
    while titulo != antes:
        antes = titulo
        for forma in _ANADIDOS:
            titulo = forma.sub("", titulo.strip())
    return nombre_carpeta(titulo)


def nueva():
    return ".perseida-" + secrets.token_hex(8)


def valida(carpeta, destino):
    """Si es una carpeta de trabajo de ese destino."""
    return bool(carpeta.parent == destino and NOMBRE.fullmatch(carpeta.name) and not carpeta.is_symlink())


def crear(carpeta, destino):
    destino.mkdir(parents=True, exist_ok=True)
    if not valida(carpeta, destino):
        raise OSError(f"No es una carpeta de trabajo: {carpeta}")
    carpeta.mkdir(mode=0o700, exist_ok=True)


def borrar(carpeta, destino):
    if valida(carpeta, destino) and carpeta.is_dir():
        shutil.rmtree(carpeta, ignore_errors=True)


def _dentro(archivo, carpeta):
    """Si es un archivo que está en esa carpeta."""
    try:
        return (not archivo.is_symlink() and archivo.is_file()
                and archivo.parent.resolve().is_relative_to(carpeta.resolve()))
    except OSError:
        return False


# Las que no identifican al usuario ante una web.
CABECERAS_LIBRES = ("user-agent", "referer", "origin", "accept", "accept-language", "accept-encoding", "accept-charset",
                    "sec-fetch-mode", "dnt")


def _sin_claves(dato):
    if isinstance(dato, list):
        return [_sin_claves(x) for x in dato]
    if not isinstance(dato, dict):
        return dato
    salida = {k: _sin_claves(v) for k, v in dato.items() if k != "cookies"}
    if isinstance(dato.get("http_headers"), dict):
        salida["http_headers"] = {k: v for k, v in dato["http_headers"].items() if k.lower() in CABECERAS_LIBRES}
    return salida


def _limpiar_datos(archivo):
    """Deja en el .info.json solo los datos del vídeo. Si no se puede leer, se borra."""
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        archivo.write_text(json.dumps(_sin_claves(datos), ensure_ascii=False), encoding="utf-8", errors="surrogatepass")
    except (OSError, ValueError, RecursionError):
        archivo.unlink(missing_ok=True)


def _reservar(ruta):
    """Crea el archivo vacío solo si no hay nada con ese nombre."""
    try:
        os.close(os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
    except FileExistsError:
        return False
    return True


def _mover(archivos, base, destino):
    """Lleva el grupo a destino con el mismo nombre base, o con « (2)», « (3)»… si alguno ya existe."""
    destino.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        extra = f" ({n})" if n > 1 else ""
        rutas = [destino / (base + extra + a.name[len(base):]) for a in archivos]
        hechas = []
        for ruta in rutas:
            if not _reservar(ruta):
                break
            hechas.append(ruta)
        else:
            for archivo, ruta in zip(archivos, rutas):
                os.replace(archivo, ruta)
            return rutas
        for ruta in hechas:
            ruta.unlink()
        n += 1


def entregar(texto, carpeta, destino, dentro=""):
    """Pasa a destino ese archivo y los que lo acompañan (subtítulos…). Devuelve su ruta final, o None.
    dentro: la carpeta de la lista, si no estaba ya en destino. Sale de carpeta_de_lista().

    Si no está en la carpeta de trabajo, no se toca: lo ha mandado a otro sitio una opción escrita a mano.
    """
    archivo = Path(os.path.normpath(texto))
    if not valida(carpeta, destino):
        return None
    if not _dentro(archivo, carpeta):
        return None
    base = archivo.stem
    grupo = [archivo] + sorted(a for a in archivo.parent.iterdir() if a != archivo and a.name.startswith(base)
                               and (a.name[len(base)] == "." or CAPITULO.match(a.name[len(base):]))
                               and _dentro(a, carpeta) and not A_MEDIAS.search(a.name))
    for a in grupo:
        if a.name.endswith(".info.json"):
            _limpiar_datos(a)
    grupo = [a for a in grupo if a.exists()]
    if not grupo:
        return None
    partes = [p for p in archivo.parent.resolve().relative_to(carpeta.resolve()).parts if not p.startswith(".v-")]
    final = _mover(grupo, base, destino.joinpath(dentro, *partes))[0]
    try:
        archivo.parent.rmdir()
    except OSError:
        pass        # queda algo a medias
    return str(final)


def recoger(carpeta, destino, dentro=""):
    """Lo acabado que siga en la carpeta de trabajo, por si la aplicación se cerró antes de moverlo."""
    if not valida(carpeta, destino) or not carpeta.is_dir():
        return []
    finales = []
    for archivo in sorted(carpeta.rglob("*"), key=lambda a: (-a.stat().st_size if a.is_file() else 0)):
        if archivo.exists() and not A_MEDIAS.search(archivo.name):
            final = entregar(str(archivo), carpeta, destino, dentro)
            if final:
                finales.append(final)
    return finales
