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


# Tipos de fragmento de SponsorBlock. Los dos últimos no se pueden quitar del vídeo.
SB_CORTABLES = ("sponsor", "selfpromo", "interaction", "intro", "outro", "preview", "hook", "filler", "music_offtopic")
SB_SOLO_MARCAR = ("poi_highlight", "chapter")

# Los que se ofrecen en «Red». yt-dlp admite más.
PAISES = {
    "AR": _("Argentina"), "AU": _("Australia"), "AT": _("Austria"), "BE": _("Bélgica"), "BR": _("Brasil"),
    "CA": _("Canadá"), "CL": _("Chile"), "CN": _("China"), "CO": _("Colombia"), "KR": _("Corea del Sur"),
    "CR": _("Costa Rica"), "CU": _("Cuba"), "DK": _("Dinamarca"), "EC": _("Ecuador"), "ES": _("España"),
    "US": _("Estados Unidos"), "PH": _("Filipinas"), "FI": _("Finlandia"), "FR": _("Francia"), "DE": _("Alemania"),
    "GR": _("Grecia"), "GT": _("Guatemala"), "HN": _("Honduras"), "HK": _("Hong Kong"), "IN": _("India"),
    "ID": _("Indonesia"), "IE": _("Irlanda"), "IS": _("Islandia"), "IL": _("Israel"), "IT": _("Italia"),
    "JP": _("Japón"), "MA": _("Marruecos"), "MX": _("México"), "NO": _("Noruega"), "NZ": _("Nueva Zelanda"),
    "NL": _("Países Bajos"), "PA": _("Panamá"), "PY": _("Paraguay"), "PE": _("Perú"), "PL": _("Polonia"),
    "PT": _("Portugal"), "GB": _("Reino Unido"), "CZ": _("República Checa"), "DO": _("República Dominicana"),
    "RO": _("Rumanía"), "RU": _("Rusia"), "SV": _("El Salvador"), "ZA": _("Sudáfrica"), "SE": _("Suecia"),
    "CH": _("Suiza"), "TW": _("Taiwán"), "TR": _("Turquía"), "UA": _("Ucrania"), "UY": _("Uruguay"),
    "VE": _("Venezuela"),
}

# Valor inicial de cada ajuste. Los textos con pocas opciones llevan las válidas en OPCIONES.
INICIALES = {
    "tipo": "video",
    "resolucion": "1080",       # "" es la mejor disponible
    "contenedor": "mp4",
    "recodificar": False,       # si el vídeo no cabe en ese tipo de archivo, convertirlo
    "audio": "mp3",
    "calidad_audio": "",        # vacía, la que use yt-dlp
    "subtitulos": False,
    "idiomas_subtitulos": _("es,en"),
    "subtitulos_automaticos": False,
    "subtitulos_dentro": "si",
    "subtitulos_formato": "",   # vacío, el que dé la web
    "lista": "no",
    "elementos_lista": "",
    "no_repetir": True,
    "carpeta": "",              # la de los vídeos; vacía, la carpeta Vídeos del usuario
    "carpeta_audio": "",        # la de los audios; vacía, la carpeta Música
    "nombre": "id",
    "miniatura": True,
    "miniatura_aparte": False,
    "miniatura_formato": "jpg",
    "datos": True,
    "capitulos": True,
    "cortes": "entero",         # qué parte se baja del enlace actual
    "cortes_capitulos": "",     # posiciones, como «1:3,5»
    "cortes_tramos": "",        # «1:20-3:45, 10:00-»
    "partir_capitulos": False,
    "quitar_capitulos": "",     # textos separados por comas
    "corte_exacto": False,
    "sponsorblock": False,
    **{"sb_" + c: "no" for c in SB_CORTABLES + SB_SOLO_MARCAR},
    "sb_sponsor": "quitar",
    "sb_servidor": "",          # vacío, el oficial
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
    "filtro_desde": "",
    "filtro_hasta": "",
    "filtro_dura_min": "",
    "filtro_dura_max": "",
    "filtro_pesa_min": "",
    "filtro_pesa_max": "",
    "filtro_titulo": "",
    "filtro_sin_titulo": "",
    "filtro_edad": "",
    "filtro_sin_dato": "bajar",     # qué se hace si la web no da la fecha, la duración o el tamaño
    "parar_en_repetido": False,
    "maximo_videos": "",
    "directos": "si",
    "directo_principio": False,
    "directo_esperar": False,
    "pais": "",                 # vacío, lo decide yt-dlp
    "geo_proxy": "",
    "yt_idioma": "",
    "yt_cliente": "",
    "x_via": "",
    "web_otras": "",
    "ytdlp": "",                # versión de yt-dlp elegida; vacía, la incluida
    "ytdlp_descartada": "",     # versión de la que el usuario se volvió atrás: no se avisa de ella
    "buscar_versiones": True,
}

# Valen solo mientras la aplicación está abierta: no se guardan.
PASAJEROS = ("elementos_lista", "cortes", "cortes_capitulos", "cortes_tramos", "cuenta_clave", "cuenta_codigo", "clave_video")

# Lo que se quita de un ajuste antes de escribirlo en el disco: {clave: función}. Lo llena opciones.py.
FILTROS = {}

OPCIONES = {
    "tipo": ("video", "audio"),
    "resolucion": ("", "2160", "1440", "1080", "720", "480"),
    "contenedor": ("mp4", "mkv", "webm", "mov"),
    "audio": ("mp3", "aac", "m4a", "opus", "flac", "wav", "best"),
    "calidad_audio": ("", "0", "320K", "256K", "192K", "128K"),
    "subtitulos_dentro": ("si", "no"),
    "subtitulos_formato": ("", "srt", "vtt", "ass", "lrc"),
    "miniatura_formato": ("jpg", "png", "webp"),
    "cortes": ("entero", "capitulos", "tramos"),
    **{"sb_" + c: ("no", "marcar", "quitar") for c in SB_CORTABLES},
    **{"sb_" + c: ("no", "marcar") for c in SB_SOLO_MARCAR},
    "lista": ("no", "si"),
    "cookies": ("no", "navegador", "archivo"),
    "cookies_navegador": ("firefox", "chrome", "chromium", "brave", "edge", "opera", "vivaldi"),
    "ip": ("", "4", "6"),
    "nombre": ("titulo", "canal", "fecha", "id"),
    "filtro_sin_dato": ("bajar", "descartar"),
    "directos": ("si", "no"),
    "pais": ("", "never", *PAISES),
    "yt_cliente": ("", "web", "web_safari", "web_embedded", "mweb", "ios", "android", "android_vr", "visionos", "tv"),
    "x_via": ("", "graphql", "legacy", "syndication"),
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
