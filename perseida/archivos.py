# SPDX-License-Identifier: GPL-3.0-or-later
"""La carpeta de trabajo de cada descarga y el paso de lo terminado a la de destino, sin sustituir nada.

Cada descarga trabaja en una carpeta propia, dentro de la de destino para no copiar entre discos.
"""

import os
import re
import secrets
import shutil
from pathlib import Path

NOMBRE = re.compile(r"\.perseida-[0-9a-f]{16}")
# Dentro, una carpeta por vídeo: en una lista, dos con el mismo título no se mezclan.
SUBCARPETA = ".v-%(extractor_key).30B-%(id).60B/"
CAPITULO = re.compile(r" - \d{3,} ")       # ver opciones.CAPITULO
A_MEDIAS = re.compile(r"\.(part|ytdl|temp|tmp)$|\.part-Frag\d+(\.part)?$|\.temp\.[^.]+$")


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


def entregar(texto, carpeta, destino):
    """Pasa a destino ese archivo y los que lo acompañan (subtítulos…). Devuelve su ruta final, o None.

    Si no está en la carpeta de trabajo, no se toca: lo ha mandado a otro sitio una opción escrita a mano.
    """
    archivo = Path(texto)
    if not valida(carpeta, destino):
        return None
    if not _dentro(archivo, carpeta):
        return None
    base = archivo.stem
    grupo = [archivo] + sorted(a for a in archivo.parent.iterdir() if a != archivo and a.name.startswith(base)
                               and (a.name[len(base)] == "." or CAPITULO.match(a.name[len(base):]))
                               and _dentro(a, carpeta) and not A_MEDIAS.search(a.name))
    partes = [p for p in archivo.parent.relative_to(carpeta).parts if not p.startswith(".v-")]
    final = _mover(grupo, base, destino.joinpath(*partes))[0]
    try:
        archivo.parent.rmdir()
    except OSError:
        pass        # queda algo a medias
    return str(final)


def recoger(carpeta, destino):
    """Lo acabado que siga en la carpeta de trabajo, por si la aplicación se cerró antes de moverlo."""
    if not valida(carpeta, destino) or not carpeta.is_dir():
        return []
    finales = []
    for archivo in sorted(carpeta.rglob("*"), key=lambda a: (-a.stat().st_size if a.is_file() else 0)):
        if archivo.exists() and not A_MEDIAS.search(archivo.name):
            final = entregar(str(archivo), carpeta, destino)
            if final:
                finales.append(final)
    return finales
