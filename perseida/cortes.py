# SPDX-License-Identifier: GPL-3.0-or-later
"""Lo que hace ffmpeg con archivos ya descargados: sacar tramos y dejar entero un directo que se ha parado."""

import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from . import archivos, motor

SUBTITULOS = (".srt", ".vtt", ".ass", ".lrc")
VIDEO = (".mp4", ".mkv", ".webm", ".mov", ".ts", ".flv")
AUDIO = (".mp3", ".aac", ".m4a", ".opus", ".flac", ".wav", ".ogg", ".mka")
# Con qué se vuelve a codificar en un corte exacto.
CODECS = {".webm": ["-c:v:0", "libvpx-vp9", "-crf", "31", "-b:v:0", "0", "-row-mt", "1", "-c:a", "libopus"]}
CODEC = ["-c:v:0", "libx264", "-crf", "20", "-c:a", "aac", "-b:a", "192k"]


def _marca(segundos):
    s = int(segundos)
    return f"{s // 3600:02}.{s // 60 % 60:02}.{s % 60:02}"


def nombre(base, inicio, fin):
    """«Título [código] 00.01.20-00.03.45»: dos tramos del mismo vídeo no se llaman igual."""
    return f"{base} {_marca(inicio)}-{_marca(fin)}"


def _local(ruta):
    """Para que ffmpeg no tome por dirección un nombre con dos puntos."""
    return "file:" + str(ruta)


def _provisional(ruta):
    return ruta.with_name(ruta.stem + ".temp" + ruta.suffix)


def duracion(ruta):
    """En segundos, o None."""
    r = subprocess.run([motor.ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", _local(ruta)],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def ordenes(ruta, tramos, exacto, carpeta):
    """[(argumentos de ffmpeg o None para copiar, origen, final, segundos)…]: el vídeo y lo que lo acompaña.

    carpeta: la de trabajo. Si una opción escrita a mano ha mandado el vídeo a otro sitio, allí no se toca nada.
    """
    ruta = Path(ruta)
    total = duracion(ruta)
    suya = ruta.resolve().is_relative_to(Path(carpeta).resolve())
    donde_va = ruta.parent if suya else Path(carpeta)
    juntos = [] if not suya else [a for a in sorted(ruta.parent.iterdir()) if a != ruta and a.name.startswith(ruta.stem + ".")
              and a.is_file() and not a.is_symlink() and not archivos.A_MEDIAS.search(a.name)]
    salida = []
    for inicio, fin in tramos:
        if total is not None and inicio >= total:
            continue
        fin = min(x for x in (fin, total) if x is not None) if fin is not None or total is not None else None
        base = nombre(ruta.stem, inicio, fin if fin is not None else inicio)
        donde = ["-ss", f"{inicio:.3f}", *(["-to", f"{fin:.3f}"] if fin is not None else [])]
        dura = fin - inicio if fin is not None else None
        if ruta.suffix == ".flac":          # copiado, seguiría diciendo que dura lo que el entero
            como = ["-c", "copy", "-c:a", "flac"]
        elif ruta.suffix in (".opus", ".ogg"):      # ahí ffmpeg no sabe poner la carátula
            como = ["-vn", "-c", "copy"]
        elif exacto and ruta.suffix not in AUDIO:
            como = ["-c", "copy", *CODECS.get(ruta.suffix, CODEC)]
        else:
            como = ["-c", "copy"]
        salida.append(([*donde, "-i", _local(ruta), "-map", "0", *como, "-map_chapters", "-1"],
                       ruta, donde_va / (base + ruta.suffix), dura))
        for a in juntos:
            final = donde_va / (base + a.name[len(ruta.stem):])
            corta = a.suffix in SUBTITULOS
            salida.append(([*donde, "-i", _local(a)] if corta else None, a, final, None))
    return salida


def _tipo(argumentos, opcion):
    return argumentos[argumentos.index(opcion) + 1] if opcion in argumentos[:-1] else ""


def rescate(carpeta, argumentos):
    """Como ordenes(), para lo que dejó a medias un directo parado. argumentos: los de la descarga."""
    partes = [a for a in carpeta.rglob("*") if a.is_file() and not a.is_symlink() and a.stat().st_size]
    # yt-dlp suele cerrarlo bien. Si después ha fallado al convertirlo, el vídeo está entero y ya no acaba en «.part».
    partes = [a for a in partes if a.suffix == ".part"] or [
        a for a in partes if a.suffix in VIDEO + AUDIO and not a.stem.endswith(".temp")]
    if not partes:
        return []
    mayor = max(partes, key=lambda a: a.stat().st_size)
    # Imagen y sonido por separado: «x.f137.mp4.part» y «x.f140.m4a.part».
    base = re.sub(r"\.f[^.]+$", "", Path(mayor.stem).stem if mayor.suffix == ".part" else mayor.stem)
    partes = sorted((a for a in partes if a.parent == mayor.parent and a.name.startswith(base + ".")),
                    key=lambda a: -a.stat().st_size)
    if mayor.suffix != ".part" and not re.search(r"\.f[^.]+$", mayor.stem):
        partes = [mayor]        # lo demás es la conversión que ha fallado
    entradas = [x for a in partes for x in ("-i", _local(a))]
    if "-x" in argumentos:
        tipo = _tipo(argumentos, "--audio-format")
        como, ext = (["-vn", "-c:a", "copy"], ".mka") if tipo in ("best", "") else (
            ["-vn", *(["-c:a", "alac"] if tipo == "alac" else [])], "." + {"alac": "m4a", "vorbis": "ogg"}.get(tipo, tipo))
        entradas = entradas[-2:]
    else:
        ext = "." + (_tipo(argumentos, "--merge-output-format").partition("/")[0] or "mkv")
        # A WebM habría que convertirlo, y puede durar horas.
        ext = ext if ext in (".mp4", ".mov") else ".mkv"
        como = [x for i in range(len(partes)) for x in ("-map", f"{i}:v?", "-map", f"{i}:a?")] + ["-c", "copy"]
    return [([*entradas, *como], mayor, mayor.with_name(base + ext), None)]


class Taller:
    """Hace los trabajos de preparar() uno tras otro, en un hilo. Avisa como motor.Proceso.

    al_avance(fraccion), al_acabar(codigo, errores, archivos): los de vídeo o audio que han salido.
    """

    def __init__(self, preparar, despachar, al_avance, al_acabar):
        self.cancelado = False
        self._preparar, self._despachar = preparar, despachar
        self._al_avance, self._al_acabar = al_avance, al_acabar
        self._p = None
        self._llave = threading.Lock()
        threading.Thread(target=self._trabajar, daemon=True).start()

    def _trabajar(self):
        hechos, codigo, errores = [], 0, ""
        try:
            trabajos = self._preparar()
            for argumentos, origen, final, segundos in trabajos:
                if self.cancelado:
                    break
                tmp = _provisional(final)
                if argumentos is None:
                    shutil.copyfile(origen, tmp)
                else:
                    codigo, errores = self._ffmpeg([*argumentos, _local(tmp)], segundos)
                    if codigo and final.suffix in SUBTITULOS and not self.cancelado:    # ninguno en ese tramo
                        tmp.unlink(missing_ok=True)
                        codigo, errores = 0, ""
                        continue
                    if codigo or self.cancelado:
                        tmp.unlink(missing_ok=True)
                        break
                os.replace(tmp, final)
                if origen == trabajos[0][1]:
                    hechos.append(str(final))
        except OSError as e:
            codigo, errores = 1, str(e)
        self._despachar(self._al_acabar, codigo, errores, hechos)

    def _ffmpeg(self, argumentos, segundos):
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as fallos:
            with self._llave:
                if self.cancelado:
                    return 1, ""
                self._p = subprocess.Popen(
                    [motor.ffmpeg() or "ffmpeg", "-nostdin", "-v", "error", "-y", "-progress", "pipe:1", *argumentos],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=fallos, text=True, start_new_session=True)
            with self._p.stdout as salida:
                for linea in salida:
                    clave, _igual, valor = linea.strip().partition("=")
                    if clave == "out_time_us" and segundos and valor.isdigit():
                        self._despachar(self._al_avance, min(1, int(valor) / 1e6 / segundos))
            codigo = self._p.wait()
            fallos.seek(0)
            return codigo, fallos.read()[-4000:].strip()

    def cancelar(self):
        with self._llave:
            self.cancelado = True
            if self._p and self._p.poll() is None:
                self._p.send_signal(signal.SIGKILL)

    matar = cancelar
