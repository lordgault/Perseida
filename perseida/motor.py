# SPDX-License-Identifier: GPL-3.0-or-later
"""Ejecuta el yt-dlp incluido en la aplicación. No usa el del usuario ni su configuración."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from . import config
from .i18n import _

PIEZAS = Path(__file__).resolve().parent / "piezas"
INCLUIDO = PIEZAS / "yt-dlp"
_en_uso = INCLUIDO

# Marcas con las que se reconocen las líneas pedidas a yt-dlp entre las demás.
PROGRESO, PROCESO, VIDEO, ARCHIVO = "UDP ", "UDF ", "UDV ", "UDR "


def usar(ruta):
    """Cambia el yt-dlp que usarán los procesos que se abran desde ahora."""
    global _en_uso
    _en_uso = Path(ruta)


def motor_js():
    """(nombre, ruta) del programa de JavaScript que necesita YouTube, o None."""
    incluido = PIEZAS / "deno"
    if incluido.is_file():
        return "deno", str(incluido)
    for nombre in ("deno", "node"):
        ruta = shutil.which(nombre)
        if ruta:
            return nombre, ruta
    return None


def ffmpeg():
    incluido = PIEZAS / "ffmpeg"
    return str(incluido) if incluido.is_file() else shutil.which("ffmpeg")


def incluida(ruta):
    """Si ese programa viene con la aplicación, y no del sistema."""
    return PIEZAS in Path(ruta).parents


def opciones_base():
    """Opciones de todas las ejecuciones: aislamiento, caché propia y JavaScript."""
    base = ["--ignore-config", "--no-plugin-dirs", "--cache-dir", str(config.carpeta_cache())]
    js = motor_js()
    if js:
        base += ["--js-runtimes", ":".join(js)]
    if (PIEZAS / "ffmpeg").is_file():
        base += ["--ffmpeg-location", str(PIEZAS)]
    return base


def orden(argumentos):
    return [sys.executable or "/usr/bin/python3", "-B", str(_en_uso), *opciones_base(), *argumentos]


def entorno():
    env = dict(os.environ)
    # mutagen permite poner la carátula en más tipos de archivo.
    env["PYTHONPATH"] = os.pathsep.join(str(p) for p in sorted(PIEZAS.glob("*.whl")))
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def version(ruta=None):
    """La versión que dice tener ese yt-dlp (el que está en uso, si no se indica); vacía si no se abre."""
    try:
        r = subprocess.run([sys.executable or "/usr/bin/python3", "-B", str(ruta or _en_uso), "--ignore-config", "--version"],
                           env=entorno(), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


class Proceso:
    """yt-dlp en marcha. Lee su salida en hilos y avisa con las funciones recibidas.

    despachar(funcion, *args) lleva cada aviso al hilo de la ventana.
    al_acabar(codigo, errores) se llama una sola vez, tras la última línea.
    """

    def __init__(self, argumentos, despachar, al_linea, al_acabar):
        self._despachar = despachar
        self._al_linea = al_linea
        self._al_acabar = al_acabar
        self.cancelado = False
        self._errores = deque(maxlen=60)
        self._p = subprocess.Popen(orden(argumentos), env=entorno(), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   encoding="utf-8", errors="replace", start_new_session=True)
        threading.Thread(target=self._leer, daemon=True).start()

    def _leer(self):
        errores = threading.Thread(target=self._leer_errores, daemon=True)
        errores.start()
        for linea in self._p.stdout:
            self._despachar(self._al_linea, linea.rstrip("\n"))
        codigo = self._p.wait()
        errores.join()
        self._despachar(self._al_acabar, codigo, "".join(self._errores).strip())

    def _leer_errores(self):
        for linea in self._p.stderr:
            # Con --print, yt-dlp manda también por aquí parte del seguimiento.
            if linea.startswith((PROGRESO, PROCESO, VIDEO, ARCHIVO)):
                self._despachar(self._al_linea, linea.rstrip("\n"))
            else:
                self._errores.append(linea)

    def _senal(self, senal):
        if self._p.poll() is None:
            try:
                os.killpg(self._p.pid, senal)   # también a ffmpeg, si está en marcha
            except ProcessLookupError:
                pass

    def cancelar(self):
        """Pide a yt-dlp que pare y, si a los 5 segundos sigue, lo cierra."""
        self.cancelado = True
        self._senal(signal.SIGINT)
        reloj = threading.Timer(5, self._senal, [signal.SIGKILL])
        reloj.daemon = True
        reloj.start()

    def matar(self):
        self.cancelado = True
        self._senal(signal.SIGKILL)


# ----- analizar -----
def analizar(argumentos, enlace, despachar, al_acabar):
    """al_acabar(info, errores): info es el diccionario de yt-dlp, o None si ha fallado."""
    lineas = []

    def fin(codigo, errores):
        info = None
        for linea in reversed(lineas):
            if linea.startswith("{"):
                try:
                    info = json.loads(linea)
                except ValueError:
                    pass
                break
        al_acabar(info, errores)

    return Proceso([*argumentos, "-J", "--flat-playlist", "--", enlace], despachar, lineas.append, fin)


def miniatura(info):
    """Dirección de una miniatura JPG o PNG de tamaño medio, o la que haya."""
    todas = [t for t in info.get("thumbnails") or [] if str(t.get("url", "")).startswith(("http://", "https://"))]
    buenas = [t for t in todas if re.search(r"\.(jpe?g|png)(\?|$)", t["url"], re.I)]
    if buenas:
        return min(buenas, key=lambda t: abs((t.get("width") or 0) - 480))["url"]
    unica = info.get("thumbnail") or (todas[-1]["url"] if todas else "")
    return unica if str(unica).startswith(("http://", "https://")) else ""


def formatos(info):
    """Formatos de vídeo o audio, del mejor al peor: dicts con id, tipo, imagen, codec y bytes."""
    lista = []
    for f in reversed(info.get("formats") or []):
        v, a = f.get("vcodec"), f.get("acodec")
        if not f.get("format_id") or f.get("ext") == "mhtml" or (v == "none" and a == "none"):
            continue
        tipo = "audio" if v == "none" else "video" if a == "none" else "ambos"
        lista.append({
            "id": f["format_id"], "tipo": tipo, "imagen": f"{f['height']}p" if f.get("height") else "",
            "codec": ", ".join(c.split(".")[0] for c in (v, a) if c and c != "none"),
            "bytes": f.get("filesize") or f.get("filesize_approx") or 0, "ext": f.get("ext") or ""})
    return lista


# ----- descargar -----
SEGUIMIENTO = [
    "--newline", "--progress", "--progress-delta", "0.3",
    "--progress-template", "download:" + PROGRESO +
    '{"p":%(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta})j,"i":%(info.{vcodec})j}',
    "--progress-template", "postprocess:" + PROCESO + "%(progress.{status,postprocessor})j",
    "--print", "before_dl:" + VIDEO + "%(.{title,playlist_autonumber,n_entries})j",
    "--print", "after_move:" + ARCHIVO + "%(filepath)j",
]


def interpretar(linea):
    """(marca, datos) si es una línea de seguimiento; (None, None) si no."""
    for marca in (PROGRESO, PROCESO, VIDEO, ARCHIVO):
        if linea.startswith(marca):
            try:
                return marca, json.loads(linea[len(marca):])
            except ValueError:
                break
    return None, None


# Errores frecuentes, en el orden en que se buscan. El texto original se ve en «Ver detalle».
ERRORES = [
    (r"is not a valid URL|Unsupported URL", _("yt-dlp no reconoce este enlace")),
    (r"DRM", _("El vídeo tiene protección anticopia (DRM) y no se puede descargar")),
    (r"Sign in to confirm you.re not a bot", _("La web pide iniciar sesión para comprobar que no eres un robot")),
    (r"confirm your age|age.restricted", _("El vídeo tiene límite de edad y pide iniciar sesión")),
    (r"[Pp]rivate video|video is private", _("El vídeo es privado")),
    (r"not available in your country|geo.?restrict|not available from your location", _("El vídeo no está disponible en tu país")),
    (r"[Vv]ideo unavailable|no longer available|has been removed", _("El vídeo ya no está disponible")),
    (r"login required|requires authentication|[Ll]og in|--cookies", _("Hay que iniciar sesión en la web para ver este vídeo")),
    (r"No space left", _("No queda espacio en el disco")),
    (r"Permission denied|Read-only file system", _("No se puede escribir en la carpeta de destino")),
    (r"ffmpeg not found|ffmpeg is not installed|ffprobe and ffmpeg not found", _("Falta ffmpeg, que une y convierte los archivos")),
    (r"Requested format is not available", _("El formato elegido no existe para este vídeo")),
    (r"HTTP Error 404", _("El enlace no existe (error 404)")),
    (r"HTTP Error 403", _("La web ha rechazado la descarga (error 403)")),
    (r"HTTP Error 429", _("La web pide esperar por demasiadas peticiones (error 429)")),
    (r"timed out|Name or service not known|name resolution|Network is unreachable|Connection refused|No route to host",
     _("No se ha podido conectar con la web")),
    (r"error: no such option|^yt-dlp: error|Usage: ", _("Hay una opción que yt-dlp no entiende en «Opciones adicionales»")),
]


def explicar(errores):
    """Explicación en español del primer error que se reconozca."""
    lineas = [li for li in errores.splitlines() if "ERROR" in li or "error:" in li]
    texto = "\n".join(lineas) or errores
    for patron, explicacion in ERRORES:
        if re.search(patron, texto, re.M):
            return explicacion
    return _("yt-dlp ha dado un error")
