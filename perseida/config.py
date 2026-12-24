# SPDX-License-Identifier: GPL-3.0-or-later
"""Ajustes del programa, en ~/.config/perseida/ajustes.json."""

import json
import os
import tempfile
from pathlib import Path

from .i18n import _

NOMBRE = "perseida"


def carpeta_config():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / NOMBRE


def carpeta_datos():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / NOMBRE


def carpeta_cache():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / NOMBRE


# Valor inicial de cada ajuste. Los textos con pocas opciones llevan las válidas en OPCIONES.
INICIALES = {
    "tipo": "video",
    "resolucion": "1080",       # "" es la mejor disponible
    "contenedor": "mp4",
    "audio": "mp3",
    "subtitulos": False,
    "idiomas_subtitulos": _("es,en"),
    "subtitulos_automaticos": False,
    "subtitulos_dentro": "si",
    "lista": "no",
    "elementos_lista": "",
    "no_repetir": True,
    "carpeta": "",              # la de los vídeos; vacía, la carpeta Vídeos del usuario
    "carpeta_audio": "",        # la de los audios; vacía, la carpeta Música
    "nombre": "id",
    "miniatura": True,
    "datos": True,
    "capitulos": True,
    "adicionales": "",
    "adicionales_web": "",      # de qué web son las credenciales escritas en «adicionales»
    "cookies": "no",
    "cookies_navegador": "firefox",
    "cookies_perfil": "",       # nombre o carpeta; vacío, el último usado
    "cookies_archivo": "",
    "cuenta_web": "",
    "cuenta_usuario": "",
    "cuenta_clave": "",
    "cuenta_codigo": "",
    "clave_video": "",
    "proxy": "",
    "limite": "",               # vacíos, lo que haga yt-dlp por su cuenta
    "fragmentos": "",
    "reintentos": "",
    "reintentos_fragmento": "",
    "espera_reintentos": "",
    "pausa": "",
    "pausa_maxima": "",
    "pausa_peticiones": "",
    "tiempo_maximo": "",
    "ip": "",
    "direccion_origen": "",
    "ytdlp": "",                # versión de yt-dlp elegida; vacía, la incluida
    "ytdlp_descartada": "",     # versión de la que el usuario se volvió atrás: no se avisa de ella
    "buscar_versiones": True,
}

# Valen solo mientras la aplicación está abierta: no se guardan.
PASAJEROS = ("elementos_lista", "cuenta_clave", "cuenta_codigo", "clave_video")

# Lo que se quita de un ajuste antes de escribirlo en el disco: {clave: función}. Lo llena opciones.py.
FILTROS = {}

OPCIONES = {
    "tipo": ("video", "audio"),
    "resolucion": ("", "2160", "1440", "1080", "720", "480"),
    "contenedor": ("mp4", "mkv"),
    "audio": ("mp3", "aac", "best"),
    "subtitulos_dentro": ("si", "no"),
    "lista": ("no", "si"),
    "cookies": ("no", "navegador", "archivo"),
    "cookies_navegador": ("firefox", "chrome", "chromium", "brave", "edge", "opera", "vivaldi"),
    "ip": ("", "4", "6"),
    "nombre": ("titulo", "canal", "fecha", "id"),
}


def leer_json(ruta):
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def carpeta_privada(ruta):
    """Crea la carpeta, si falta, y la deja solo para el usuario."""
    ruta.mkdir(mode=0o700, parents=True, exist_ok=True)
    ruta.chmod(0o700)
    return ruta


def guardar_json(ruta, datos):
    carpeta_privada(ruta.parent)
    descriptor, tmp = tempfile.mkstemp(prefix="." + ruta.name, dir=ruta.parent)
    try:
        # Un carácter que no cabe en UTF-8 queda como «\\udXXX», que JSON también entiende.
        with os.fdopen(descriptor, "w", encoding="utf-8", errors="backslashreplace") as f:
            f.write(json.dumps(datos, indent=2, ensure_ascii=False))
        os.replace(tmp, ruta)
    except BaseException:
        os.unlink(tmp)
        raise


def proteger():
    """Deja las carpetas de la aplicación y sus archivos solo para el usuario."""
    for carpeta in (carpeta_config(), carpeta_datos(), carpeta_cache()):
        try:
            carpeta_privada(carpeta)
            for archivo in carpeta.iterdir():
                if archivo.is_file() and not archivo.is_symlink():
                    archivo.chmod(0o600)
        except OSError:
            continue        # otro sistema de archivos o sin permiso: se usa como esté


class Ajustes:
    """Los ajustes en memoria. Avisa a quien esté suscrito cuando cambia uno."""

    def __init__(self, ruta=None):
        self.ruta = ruta or carpeta_config() / "ajustes.json"
        self._valores = dict(INICIALES)
        self._avisar = []
        guardados = leer_json(self.ruta)
        # Antes de la prueba 3 el nombre inicial era «titulo» y se guardaba aunque no se eligiera.
        if guardados and "carpeta_audio" not in guardados and guardados.get("nombre") == "titulo":
            del guardados["nombre"]
        for clave, valor in guardados.items():
            if clave not in PASAJEROS and self._valido(clave, valor):
                self._valores[clave] = valor

    @staticmethod
    def _valido(clave, valor):
        return (clave in INICIALES and type(valor) is type(INICIALES[clave])
                and (clave not in OPCIONES or valor in OPCIONES[clave]))

    def __getitem__(self, clave):
        return self._valores[clave]

    def __setitem__(self, clave, valor):
        if not self._valido(clave, valor):
            raise ValueError(f"{clave}: {valor!r}")
        if self._valores[clave] == valor:
            return
        self._valores[clave] = valor
        for funcion in list(self._avisar):
            funcion(clave)

    def al_cambiar(self, funcion):
        self._avisar.append(funcion)

    def guardar(self):
        guardar_json(self.ruta, {k: FILTROS.get(k, lambda v: v)(v) for k, v in self._valores.items()
                                 if k not in PASAJEROS})
