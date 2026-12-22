# SPDX-License-Identifier: GPL-3.0-or-later
"""Convierte los ajustes en opciones de yt-dlp.

Opciones comprobadas en la documentación de yt-dlp 2026.12.12.
"""

import shlex

from .i18n import _

# «.180B» recorta a 180 bytes: Linux no admite nombres de más de 255 y yt-dlp añade los suyos.
PLANTILLAS = {
    "titulo": "%(title).180B.%(ext)s",
    "canal": "%(uploader).50B - %(title).120B.%(ext)s",
    "fecha": "%(upload_date)s - %(title).160B.%(ext)s",
    "id": "%(title).150B [%(id).30B].%(ext)s",
}


def separar_adicionales(texto):
    """Lista de opciones escritas a mano. Lanza ValueError si hay comillas sin cerrar."""
    return shlex.split(texto)


def grupos(aj, carpeta, registro, formato=None):
    """Opciones agrupadas por líneas, para poder mostrarlas.

    carpeta: destino de las descargas. registro: archivo donde yt-dlp apunta lo ya descargado.
    formato: el elegido en la tabla para este enlace (ver motor.formatos), o None.
    """
    g = []
    video = aj["tipo"] == "video"
    if formato:
        codigo = formato["id"]
        g.append(["-f", f"{codigo}+ba/{codigo}" if formato["tipo"] == "video" else codigo])
    if video:
        if aj["resolucion"] and not formato:
            g.append(["-S", "res:" + aj["resolucion"]])
        g.append(["--merge-output-format", aj["contenedor"], "--remux-video", aj["contenedor"]])
    else:
        g.append(["-x", "--audio-format", aj["audio"]])

    idiomas = ",".join(p.strip() for p in aj["idiomas_subtitulos"].split(",") if p.strip())
    if video and aj["subtitulos"] and idiomas:
        g.append(["--write-subs", "--sub-langs", idiomas])
        if aj["subtitulos_automaticos"]:
            g.append(["--write-auto-subs"])
        if aj["subtitulos_dentro"] == "si":
            g.append(["--embed-subs"])

    g.append(["--yes-playlist" if aj["lista"] == "si" else "--no-playlist"])
    elementos = aj["elementos_lista"].replace(" ", "")
    if elementos:
        g.append(["-I", elementos])
    if aj["no_repetir"]:
        g.append(["--download-archive", str(registro)])

    g.append(["-P", str(carpeta)])
    g.append(["-o", PLANTILLAS[aj["nombre"]]])
    for clave, opcion in (("miniatura", "--embed-thumbnail"), ("datos", "--embed-metadata"),
                          ("capitulos", "--embed-chapters")):
        if aj[clave]:
            g.append([opcion])

    adicionales = separar_adicionales(aj["adicionales"])
    if adicionales:
        g.append(adicionales)
    return g


def argumentos(aj, carpeta, registro, formato=None):
    return [a for linea in grupos(aj, carpeta, registro, formato) for a in linea]


def de_analisis(aj):
    """Las que influyen al analizar: si vale la lista entera y las escritas a mano (cookies, red…)."""
    return ["--yes-playlist" if aj["lista"] == "si" else "--no-playlist", *separar_adicionales(aj["adicionales"])]


def orden_legible(aj, carpeta, registro, enlace, formato=None):
    """La orden tal como se escribiría en la terminal, en varias líneas.

    «--» evita que un enlace que empiece por «-» pase por opción.
    """
    lineas = ["yt-dlp --ignore-config"] + [shlex.join(li) for li in grupos(aj, carpeta, registro, formato)]
    lineas.append("-- " + (shlex.quote(enlace) if enlace else _("ENLACE")))
    return " \\\n  ".join(lineas)


def indices(texto, total):
    """Posiciones (desde 1) que indica «1:5,8» en una lista de ese total; None si no se entiende."""
    texto = texto.replace(" ", "")
    if not texto:
        return set(range(1, total + 1))
    elegidos = set()
    for trozo in texto.split(","):
        inicio, dos_puntos, fin = trozo.replace("-", ":").partition(":")
        try:
            a = int(inicio) if inicio else 1
            b = (int(fin) if fin else total) if dos_puntos else a
        except ValueError:
            return None
        elegidos.update(range(max(a, 1), min(b, total) + 1))
    return elegidos


def texto_indices(elegidos, total):
    """Lo contrario de indices(): «1:3,5». Vacío si están todos."""
    if len(elegidos) == total:
        return ""
    tramos = []
    for i in sorted(elegidos):
        if tramos and tramos[-1][1] == i - 1:
            tramos[-1][1] = i
        else:
            tramos.append([i, i])
    return ",".join(str(a) if a == b else f"{a}:{b}" for a, b in tramos)
