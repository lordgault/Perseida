# SPDX-License-Identifier: GPL-3.0-or-later
"""Ejecuta el yt-dlp incluido en la aplicación. No usa el del usuario ni su configuración."""

import importlib.util
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from collections import deque
from pathlib import Path

from . import config
from .i18n import _

PIEZAS = Path(__file__).resolve().parent / "piezas"
INCLUIDO = PIEZAS / "yt-dlp"
_en_uso = INCLUIDO

# Clases de líneas que se piden a yt-dlp. Cada proceso les pone delante su propia marca (ver seguimiento()).
PROGRESO, PROCESO, VIDEO, ARCHIVO = "P", "F", "V", "R"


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


def ffprobe():
    incluido = PIEZAS / "ffprobe"
    return str(incluido) if incluido.is_file() else shutil.which("ffprobe") or "ffprobe"


# Deja a ffmpeg trabajar solo con archivos del equipo.
SIN_RED = """#!/bin/sh
for a in "$@"; do
  case "$a" in
    [Hh][Tt][Tt][Pp]://*|[Hh][Tt][Tt][Pp][Ss]://*|[Ff][Tt][Pp]://*|[Ff][Tt][Pp][Ss]://*|[Rr][Tt][Mm][Pp]*://*|[Rr][Tt][Ss][Pp]*://*|[Mm][Mm][Ss]*://*)
      echo "ERROR: ffmpeg-sin-red" >&2; exit 1;;
  esac
done
exec "$PERSEIDA_FFMPEG" "$@"
"""


def _poner_ffmpeg_sin_red(carpeta):
    guion = Path(carpeta) / "ffmpeg"
    guion.write_text(SIN_RED, encoding="utf-8")
    guion.chmod(0o700)
    probe = ffprobe()
    if os.path.isabs(probe):
        (Path(carpeta) / "ffprobe").symlink_to(probe)
    # «native»: las listas de trozos las baja yt-dlp siempre que sabe.
    return ["--ffmpeg-location", str(carpeta), "--downloader", "m3u8:native"]


def piezas_python():
    """La carpeta con curl_cffi, para hacerse pasar por un navegador. Solo la llevan los paquetes."""
    carpeta = PIEZAS / "python"
    return carpeta if (carpeta / "curl_cffi").is_dir() else None


def curl_cffi():
    """Dónde está la pieza para hacerse pasar por un navegador, o None."""
    if piezas_python():
        return str(piezas_python() / "curl_cffi")
    del_sistema = importlib.util.find_spec("curl_cffi")
    return del_sistema.origin if del_sistema else None


def finge_navegadores():
    return curl_cffi() is not None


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
    if piezas_python():     # curl_cffi trae certifi: que yt-dlp siga con los certificados del sistema
        base += ["--compat-options", "no-certifi"]
    return base


def orden():
    """Las opciones y el enlace no van aquí, sino por la entrada estándar (ver entrada())."""
    return [sys.executable or "/usr/bin/python3", "-B", str(_en_uso), "--ignore-config", "--config-locations", "-"]


def entrada(argumentos):
    """Las opciones como las lee yt-dlp de un archivo de configuración."""
    return "\n".join(shlex.quote(a) for a in [*opciones_base(), *argumentos]) + "\n"


def entorno():
    env = dict(os.environ)
    # mutagen permite poner la carátula en más tipos de archivo.
    env["PYTHONPATH"] = os.pathsep.join(str(p) for p in [*sorted(PIEZAS.glob("*.whl")), piezas_python()] if p)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8:surrogateescape"
    env["PERSEIDA_FFMPEG"] = ffmpeg() or "ffmpeg"
    if env.get("FLATPAK_ID"):       # aquí busca yt-dlp los navegadores, que están fuera del Flatpak
        env["XDG_CONFIG_HOME"] = env.get("HOST_XDG_CONFIG_HOME") or str(Path.home() / ".config")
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
    marca: la de seguimiento(), si se ha pedido. carpeta: una temporal que se borra al terminar.
    """

    def __init__(self, argumentos, enlace, despachar, al_linea, al_acabar, marca=None, carpeta=None):
        self._marca, self._carpeta = marca, carpeta
        self._despachar = despachar
        self._al_linea = al_linea
        self._al_acabar = al_acabar
        self.cancelado = self.parado = False
        self._errores = deque(maxlen=200)
        self._detallado = "--verbose" in argumentos
        self._salida = deque(maxlen=20000 if self._detallado else 500)     # lo que no es de seguimiento
        # Un enlace que empiece por «-» solo puede ir detrás de «--», y eso exige ponerlo en la orden.
        suelto = ["--", enlace] if enlace.startswith("-") else []
        texto = entrada([*argumentos, *([enlace] if enlace and not suelto else [])])
        self._p = subprocess.Popen([*orden(), *suelto], env=entorno(), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   encoding="utf-8", errors="replace", start_new_session=True)
        threading.Thread(target=self._leer, daemon=True).start()
        try:
            self._p.stdin.buffer.write(texto.encode("utf-8", "surrogateescape"))
            self._p.stdin.close()
        except BrokenPipeError:
            pass        # no ha llegado a abrirse: lo dirán sus errores

    def _leer(self):
        errores = threading.Thread(target=self._leer_errores, daemon=True)
        errores.start()
        for linea in self._p.stdout:
            if not self._marca or linea.startswith(self._marca):
                self._despachar(self._al_linea, linea.rstrip("\n"))
            if not (self._marca and linea.startswith(self._marca)) and not linea.startswith("{"):
                self._salida.append(linea[:4000])
        codigo = self._p.wait()
        errores.join()
        if self._carpeta:
            shutil.rmtree(self._carpeta, ignore_errors=True)
        self._despachar(self._al_acabar, codigo, "".join(self._errores).strip())

    def _leer_errores(self):
        for linea in self._p.stderr:
            # Con --print, yt-dlp manda también por aquí parte del seguimiento.
            if self._marca and linea.startswith(self._marca):
                self._despachar(self._al_linea, linea.rstrip("\n"))
                continue
            if self._detallado:
                self._salida.append(linea[:4000])
            if not linea.startswith("[debug]"):
                self._errores.append(linea)

    @property
    def salida(self):
        """Lo que ha escrito yt-dlp aparte del seguimiento. Con --verbose, también los avisos y errores."""
        lineas, quedan = deque(), 2_000_000
        for linea in reversed(self._salida):
            quedan -= len(linea)
            if quedan < 0:
                break
            lineas.appendleft(linea)
        return "".join(lineas).strip()

    @property
    def informe(self):
        return self.salida if self._detallado else ""

    def _senal(self, senal):
        if self._p.poll() is None:
            try:
                os.killpg(self._p.pid, senal)   # también a ffmpeg, si está en marcha
            except ProcessLookupError:
                pass

    def parar(self):
        """Para un directo: yt-dlp le pide a ffmpeg que cierre bien el archivo. Si a los 20 segundos sigue, lo cierra."""
        if self.parado:
            return
        self.parado = True
        if self._p.poll() is None:
            self._p.send_signal(signal.SIGINT)      # solo a yt-dlp
        self._matar_en(20)

    def _matar_en(self, segundos):
        reloj = threading.Timer(segundos, self._senal, [signal.SIGKILL])
        reloj.daemon = True
        reloj.start()

    def cancelar(self):
        """Pide a yt-dlp que pare y, si a los 5 segundos sigue, lo cierra."""
        self.cancelado = True
        self._senal(signal.SIGINT)
        self._matar_en(5)

    def matar(self):
        self.cancelado = True
        self._senal(signal.SIGKILL)


# ----- analizar -----
def texto_limpio(texto):
    """El texto, solo con caracteres que admiten la ventana y el disco."""
    return str(texto).encode("utf-8", "replace").decode("utf-8").replace("\0", "")


def _numero(n):
    return n if type(n) in (int, float) and 0 <= n < 1e15 else None


def _textos(d, *claves):
    return {k: texto_limpio(d[k]) for k in claves if isinstance(d.get(k), (str, int, float))}


def _lista(d, clave):
    v = d.get(clave)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def resumir(info):
    """Lo que usa la ventana de la respuesta de yt-dlp."""
    if not isinstance(info, dict):
        return None
    r = _textos(info, "_type", "title", "uploader", "channel", "upload_date", "thumbnail", "live_status")
    r["duration"] = _numero(info.get("duration"))
    if isinstance(info.get("entries"), list):
        r["entries"] = [{**_textos(v, "title", "url"), "duration": _numero(v.get("duration"))}
                        for v in _lista(info, "entries")]
    r["thumbnails"] = [{**_textos(t, "url"), "width": _numero(t.get("width"))} for t in _lista(info, "thumbnails")]
    r["chapters"] = [{**_textos(c, "title"), "start_time": c["start_time"], "end_time": _numero(c.get("end_time"))}
                     for c in _lista(info, "chapters") if _numero(c.get("start_time")) is not None]
    for clave in ("subtitles", "automatic_captions"):       # {código: nombre}
        idiomas = info.get(clave)
        r[clave] = {texto_limpio(c): next((texto_limpio(f["name"]) for f in _lista(idiomas, c) if isinstance(f.get("name"), str)), "")
                    for c in idiomas if c != "live_chat"} if isinstance(idiomas, dict) else {}
    r["formats"] = [{**_textos(f, "format_id", "vcodec", "acodec", "ext"),
                     **{k: _numero(f.get(k)) for k in ("height", "filesize", "filesize_approx")}}
                    for f in _lista(info, "formats")]
    return r


def _temporal(argumentos, sin_red=False):
    """yt-dlp escribe en el archivo de cookies: se le da una copia. sin_red: que ffmpeg no se conecte a ningún sitio.
    Devuelve (argumentos, carpeta que borrar)."""
    con_cookies = "--cookies" in argumentos[:-1]
    if not con_cookies and not sin_red:
        return argumentos, None
    carpeta = tempfile.mkdtemp(prefix="cookies-", dir=config.carpeta_privada(config.carpeta_cache()))
    try:
        if sin_red:
            argumentos = [*argumentos, *_poner_ffmpeg_sin_red(carpeta)]
        if not con_cookies:
            return argumentos, carpeta
        i = argumentos.index("--cookies") + 1
        shutil.copyfile(argumentos[i], Path(carpeta) / "cookies.txt")
    except OSError:
        shutil.rmtree(carpeta, ignore_errors=True)
        raise
    return [*argumentos[:i], str(Path(carpeta) / "cookies.txt"), *argumentos[i + 1:]], carpeta


def analizar(argumentos, enlace, despachar, al_acabar):
    """al_acabar(info, errores): info es lo que da resumir(), o None si ha fallado."""
    lineas = []

    def fin(_codigo, errores):
        info = None
        for linea in reversed(lineas):
            if linea.startswith("{"):
                try:
                    info = resumir(json.loads(linea))
                except (ValueError, RecursionError):
                    pass
                break
        al_acabar(info, errores)

    argumentos, carpeta = _temporal(argumentos)
    return Proceso([*argumentos, "-J", "--flat-playlist"], enlace, despachar, lineas.append, fin, carpeta=carpeta)


def miniatura(info):
    """Dirección de una miniatura JPG o PNG de tamaño medio, o la que haya."""
    todas = [t for t in info.get("thumbnails") or [] if str(t.get("url", "")).startswith(("http://", "https://"))]
    buenas = [t for t in todas if re.search(r"\.(jpe?g|png)(\?|$)", t["url"], re.I)]
    if buenas:
        return min(buenas, key=lambda t: abs((t.get("width") or 0) - 480))["url"]
    unica = info.get("thumbnail") or (todas[-1]["url"] if todas else "")
    return unica if str(unica).startswith(("http://", "https://")) else ""


MAXIMO_MINIATURA = 8_000_000


def bajar_miniatura(argumentos, direccion, despachar, al_acabar):
    """La baja yt-dlp. al_acabar(datos): la imagen, o None.

    argumentos: los de opciones.de_miniatura().
    """
    carpeta = Path(tempfile.mkdtemp(prefix="miniatura-", dir=config.carpeta_privada(config.carpeta_cache())))
    ficha = carpeta / "ficha.json"
    ficha.write_text(json.dumps({"id": "m", "title": "m", "extractor": "generic", "extractor_key": "Generic",
                                 "webpage_url": direccion, "formats": [],
                                 "thumbnails": [{"id": "0", "url": direccion}]}), encoding="utf-8")

    def fin(_codigo, _errores):
        datos = None
        try:
            imagen = next((a for a in carpeta.iterdir() if a.name.startswith("imagen.")), None)
            if imagen and imagen.stat().st_size <= MAXIMO_MINIATURA:
                datos = imagen.read_bytes()
        except OSError:
            pass
        shutil.rmtree(carpeta, ignore_errors=True)
        al_acabar(datos)

    convertir = ["--convert-thumbnails", "png"] if ffmpeg() else []
    proceso = Proceso([*argumentos, "--load-info-json", str(ficha), "--skip-download", "--ignore-no-formats-error",
                       "--write-thumbnail", *convertir, "-P", str(carpeta), "-o", "imagen.%(ext)s"],
                      "", despachar, lambda _linea: None, fin)
    reloj = threading.Timer(25, proceso.matar)
    reloj.daemon = True
    reloj.start()
    return proceso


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
def seguimiento(marca):
    """Opciones con las que yt-dlp cuenta lo que hace.

    marca: el texto con el que empiezan sus líneas, distinto en cada proceso.
    """
    return [
        "--newline", "--progress", "--progress-delta", "0.3",
        "--progress-template", "download:" + marca + PROGRESO +
        '{"p":%(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta})j,"i":%(info.{vcodec})j}',
        "--progress-template", "postprocess:" + marca + PROCESO + "%(progress.{status,postprocessor})j",
        "--print", "before_dl:" + marca + VIDEO + "%(.{title,playlist_autonumber,playlist_title,n_entries,is_live})j",
        "--print", "after_move:" + marca + ARCHIVO + "%(filepath)j",
    ]


def interpretar(linea, marca):
    """(clase, datos) si es una línea de seguimiento de ese proceso; (None, None) si no."""
    clase, texto = linea[len(marca):len(marca) + 1], linea[len(marca) + 1:]
    if linea.startswith(marca) and clase in (PROGRESO, PROCESO, VIDEO, ARCHIVO):
        try:
            datos = json.loads(texto)
        except (ValueError, RecursionError):
            return None, None
        if isinstance(datos, str if clase == ARCHIVO else dict):
            return clase, datos
    return None, None


def descargar(argumentos, enlace, despachar, al_dato, al_acabar, sin_red=False):
    """al_dato(clase, datos): ver seguimiento(). sin_red: que ffmpeg no se conecte a ningún sitio."""
    marca = secrets.token_hex(12)

    def linea(li):
        clase, datos = interpretar(li, marca)
        if clase:
            al_dato(clase, datos)

    argumentos, carpeta = _temporal(argumentos, sin_red)
    return Proceso([*seguimiento(marca), *argumentos], enlace, despachar, linea, al_acabar, marca, carpeta)


def vaciar_cache():
    """Borra lo que yt-dlp guarda entre descargas. No llamar con yt-dlp en marcha. Lanza OSError si no puede."""
    r = subprocess.run(orden(), input=entrada(["--rm-cache-dir"]), env=entorno(), capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise OSError(r.stderr.strip()[-300:])


def proveedores():
    """[(código, nombre)] de los proveedores de televisión que conoce yt-dlp."""
    r = subprocess.run(orden(), input=entrada(["--ap-list-mso"]), env=entorno(), capture_output=True, text=True, timeout=30)
    filas = [re.split(r"\s{1,}", li.strip(), maxsplit=1) for li in r.stdout.splitlines()]
    return sorted(((f[0], f[1]) for f in filas if len(f) == 2 and f[0] not in ("mso", "Supported")), key=lambda f: f[1].lower())


# Errores frecuentes, en el orden en que se buscan. El texto original se ve en «Ver detalle».
ERRORES = [
    (r"ffmpeg-sin-red", _("Este vídeo solo se puede bajar con ffmpeg, y con claves o con este proxy no se permite")),
    (r"live event will begin|[Pp]remieres in|not started|is upcoming",
     _("El directo todavía no ha empezado. Puedes esperarlo desde la página «Directos»")),
    (r"is not a valid URL|Unsupported URL", _("yt-dlp no reconoce este enlace")),
    (r"DRM", _("El vídeo tiene protección anticopia (DRM) y no se puede descargar")),
    (r"Sign in to confirm you.re not a bot", _("La web pide iniciar sesión para comprobar que no eres un robot")),
    (r"confirm your age|age.restricted", _("El vídeo tiene límite de edad y pide iniciar sesión")),
    (r"[Pp]rivate video|video is private", _("El vídeo es privado")),
    (r"not available in your country|geo.?restrict|not available from your location", _("El vídeo no está disponible en tu país")),
    (r"[Vv]ideo unavailable|no longer available|has been removed", _("El vídeo ya no está disponible")),
    (r"login required|requires authentication|[Ll]og in|--cookies", _("Hay que iniciar sesión en la web para ver este vídeo")),
    (r"could not find \S+ cookies database|cookies database|failed to load cookies|Netscape format cookies",
     _("No se han podido leer las cookies. Revisa la página «Cuentas»")),
    (r"Proxy Authentication Required|Unable to connect to proxy|ProxyError|SOCKS|proxy", _("El proxy no responde o pide usuario y contraseña")),
    (r"No space left", _("No queda espacio en el disco")),
    (r"Permission denied|Read-only file system", _("No se puede escribir en la carpeta de destino")),
    (r"Postprocessing: .*(Conversion failed|Error opening output|Could not write header|Invalid argument|supported for WebM|only supported in)",
     _("El vídeo no cabe en ese tipo de archivo. Elige MKV o activa «Convertir si no cabe» en «Formato»")),
    (r"ffmpeg not found|ffmpeg is not installed|ffprobe and ffmpeg not found", _("Falta ffmpeg, que une y convierte los archivos")),
    (r"Requested format is not available", _("El formato elegido no existe para este vídeo")),
    (r"HTTP Error 404", _("El enlace no existe (error 404)")),
    (r"HTTP Error 403", _("La web ha rechazado la descarga (error 403)")),
    (r"HTTP Error 429", _("La web pide esperar por demasiadas peticiones (error 429)")),
    (r"timed out|Name or service not known|name resolution|Network is unreachable|Connection refused|No route to host",
     _("No se ha podido conectar con la web")),
    (r"mpersonat\w+ target .* not available", _("Falta la pieza para hacerse pasar por un navegador, o no conoce ese")),
    (r"cannot be concatenated|Aborting concatenation|Concatenation is not supported",
     _("No se han podido unir los vídeos: tienen formatos distintos o falta alguno")),
    (r"error: no such option|^yt-dlp: error|Usage: ", _("Hay una opción que yt-dlp no entiende en «Opciones adicionales»")),
]


def solo_falla_sponsorblock(errores):
    """Si lo único que ha ido mal es la consulta a SponsorBlock: el vídeo se ha bajado entero."""
    fallos = [li for li in errores.splitlines() if li.startswith("ERROR")]
    return bool(fallos) and all("Unable to communicate with SponsorBlock API" in li for li in fallos)


def explicar(errores):
    """Explicación en español del primer error que se reconozca."""
    lineas = [li for li in errores.splitlines() if "ERROR" in li or "error:" in li]
    texto = "\n".join(lineas) or errores
    for patron, explicacion in ERRORES:
        if re.search(patron, texto, re.M):
            return explicacion
    return _("yt-dlp ha dado un error")
