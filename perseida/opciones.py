# SPDX-License-Identifier: GPL-3.0-or-later
"""Convierte los ajustes en opciones de yt-dlp.

Opciones comprobadas en la documentación de yt-dlp 2026.12.12.
"""

import re
import shlex
from urllib.parse import urlsplit

from . import config
from .i18n import _

# «.180B» recorta a 180 bytes: Linux no admite nombres de más de 255 y yt-dlp añade los suyos.
PLANTILLAS = {
    "titulo": "%(title).180B.%(ext)s",
    "canal": "%(uploader).50B - %(title).120B.%(ext)s",
    "fecha": "%(upload_date)s - %(title).160B.%(ext)s",
    "id": "%(title).150B [%(id).30B].%(ext)s",
}


class Fallo(ValueError):
    """Hay algo mal en los ajustes. El texto se enseña al usuario."""


# ----- lo que se escribe a mano -----
# Opciones con las que alguien se identifica ante una web.
CREDENCIALES = ("--username", "--password", "--twofactor", "--video-password", "--ap-mso", "--ap-username",
                "--ap-password", "--client-certificate", "--client-certificate-key",
                "--client-certificate-password", "--add-headers")
CORTAS_CREDENCIALES = "up2"
CORTAS_CON_VALOR = "2INOPRSafoprtu"
# Cabeceras que no son credenciales.
CABECERAS_LIBRES = ("user-agent", "referer", "origin", "accept", "accept-language", "accept-encoding", "dnt")
# Las de conexión que hacen falta para bajar la miniatura.
CONEXION = {"--proxy": 1, "--source-address": 1, "--socket-timeout": 1, "--force-ipv4": 0, "--force-ipv6": 0,
            "--no-check-certificates": 0, "--legacy-server-connect": 0, "--geo-verification-proxy": 1}
# Pueden traer otras opciones dentro, que desde aquí no se ven.
OPACAS = ("--config-locations", "--alias", "--preset-alias")
OCULTO = "••••"


def separar_adicionales(texto):
    """Lista de opciones escritas a mano. Lanza Fallo si no se pueden usar."""
    try:
        partes = shlex.split(texto)
    except ValueError as e:
        raise Fallo(_("Hay unas comillas sin cerrar en «Opciones adicionales».")) from e
    if "--" in partes:      # lo que fuera detrás se tomaría por enlaces
        raise Fallo(_("En «Opciones adicionales» no se puede usar «--» suelto."))
    return partes


def _es(parte, opciones):
    """La opción de esa lista a la que se refiere, también abreviada («--passw»), o None."""
    nombre = parte.partition("=")[0]
    if len(nombre) < 3 or not nombre.startswith("--"):
        return None
    return nombre if nombre in opciones else next((o for o in opciones if o.startswith(nombre)), None)


def _corta(parte):
    """(posición, letra) de una credencial en un grupo de opciones cortas («-iu»), o None."""
    if len(parte) < 2 or parte[0] != "-" or parte[1] == "-":
        return None
    for i, letra in enumerate(parte[1:], 1):
        if letra in CORTAS_CREDENCIALES:
            return i, letra
        if letra in CORTAS_CON_VALOR:
            return None
    return None


def _cabecera_libre(valor):
    return valor.partition(":")[0].strip().lower() in CABECERAS_LIBRES


def repartir(partes):
    """(las demás, credenciales): separa las opciones que identifican al usuario ante una web."""
    demas, secretas = [], []
    i = 0
    while i < len(partes):
        parte = partes[i]
        larga, corta = _es(parte, CREDENCIALES), _corta(parte)
        if not larga and not corta:
            demas.append(parte)
            i += 1
            continue
        if larga:
            dentro = "=" in parte
        else:
            dentro = corta[0] < len(parte) - 1
            if corta[0] > 1:        # «-iu ana»: la «-i» no es secreta
                demas.append(parte[:corta[0]])
                parte = "-" + parte[corta[0]:]
        trozo = [parte] if dentro else [parte, *partes[i + 1:i + 2]]
        i += 1 if dentro else 2
        valor = trozo[0].partition("=")[2] if dentro else trozo[-1]
        (demas if larga == "--add-headers" and _cabecera_libre(valor) else secretas).extend(trozo)
    return demas, secretas


def proxy_sin_clave(valor):
    """El mismo proxy sin el usuario y la contraseña."""
    antes, arroba, servidor = valor.rpartition("@")
    if not arroba:
        return valor
    esquema, barras, _resto = antes.partition("://")
    return esquema + barras + servidor if barras else servidor


def _proxys(partes, cambiar):
    """Aplica una función al valor de cada proxy."""
    salida, espera = [], False
    for parte in partes:
        if espera:
            salida.append(cambiar(parte))
            espera = False
        elif _es(parte, ("--proxy", "--geo-verification-proxy", "--cn-verification-proxy")):
            nombre, igual, valor = parte.partition("=")
            salida.append(nombre + igual + (cambiar(valor) if igual else ""))
            espera = not igual
        else:
            salida.append(parte)
    return salida


def sin_secretos(partes):
    """Las opciones que se pueden escribir en el disco."""
    return _proxys(repartir(partes)[0], proxy_sin_clave)


def _adicionales_para_guardar(texto):
    try:
        partes = shlex.split(texto)
    except ValueError:      # a medio escribir: no se sabe qué lleva
        return ""
    limpias = sin_secretos(partes)
    return texto if limpias == partes else shlex.join(limpias)


config.FILTROS.update(adicionales=_adicionales_para_guardar, proxy=proxy_sin_clave)


def _tapar_credenciales(partes):
    """Las que devuelve credenciales(), con los valores tapados, para enseñarlas."""
    salida, espera = [], ""
    for parte in partes:
        if espera:
            nombre, dos_puntos, _valor = parte.partition(":")
            cabecera = dos_puntos and _es(espera, CREDENCIALES) == "--add-headers"
            salida.append(f"{nombre}: {OCULTO}" if cabecera else OCULTO)
            espera = ""
        elif parte.startswith("--") and "=" in parte:
            salida.append(parte.partition("=")[0] + "=" + OCULTO)
        elif not parte.startswith("--") and len(parte) > 2:
            salida.append(parte[:2] + OCULTO)
        else:
            salida.append(parte)
            espera = parte
    return salida


def _tapar_proxy(valor):
    if proxy_sin_clave(valor) == valor:
        return valor
    esquema, barras, _resto = valor.partition("://")
    servidor_proxy = valor.rpartition("@")[2]
    return f"{esquema}{barras}{OCULTO}@{servidor_proxy}" if barras else f"{OCULTO}@{servidor_proxy}"


# ----- de qué web es un enlace -----
def servidor(texto):
    """El servidor de una dirección web, en minúsculas y sin «www.»; vacío si hay alguna duda."""
    if re.search(r"[\s\\\x00-\x1f\x7f]", texto) or "__youtubedl_smuggle" in texto:
        return ""
    try:
        partes = urlsplit(texto)
        if partes.scheme.lower() not in ("http", "https") or "@" in partes.netloc:
            return ""
        nombre = (partes.hostname or "").rstrip(".").lower()
        nombre = nombre if nombre.isascii() else nombre.encode("idna").decode()
    except ValueError:      # incluye los errores de IDNA
        return ""
    return nombre.removeprefix("www.")


def de_esa_web(enlace, web):
    """Si el enlace es de esa web o de un subdominio suyo. web: «ejemplo.com» o una dirección entera."""
    web = web.strip()
    suya = servidor(web if "://" in web else "https://" + web)
    este = servidor(enlace)
    if not suya or not este:
        return False
    return este == suya or ("." in suya and not re.fullmatch(r"[\d.]+", suya) and este.endswith("." + suya))


def credenciales(aj, enlace):
    """Las opciones de identificación que corresponden a ese enlace. Nunca se guardan."""
    salida = []
    if aj["cuenta_usuario"] and aj["cuenta_clave"] and de_esa_web(enlace, aj["cuenta_web"]):
        salida += ["--username", aj["cuenta_usuario"], "--password", aj["cuenta_clave"]]
        if aj["cuenta_codigo"].strip():
            salida += ["--twofactor", aj["cuenta_codigo"].strip()]
    if aj["clave_video"]:
        salida += ["--video-password", aj["clave_video"]]
    secretas = repartir(separar_adicionales(aj["adicionales"]))[1]
    if secretas:
        if not aj["adicionales_web"].strip():
            raise Fallo(_("Indica de qué web son la contraseña o las cabeceras escritas en «Opciones adicionales»."))
        if de_esa_web(enlace, aj["adicionales_web"]):
            salida += secretas
    return salida


def lleva_credenciales(aj):
    """Si hay alguna escrita en «Opciones adicionales»."""
    try:
        return bool(repartir(shlex.split(aj["adicionales"]))[1])
    except ValueError:
        return False


def falta_clave(aj, enlace):
    """Si el enlace es de la web de la cuenta y no se ha escrito la contraseña."""
    return bool(aj["cuenta_usuario"] and not aj["cuenta_clave"] and de_esa_web(enlace, aj["cuenta_web"]))


# ----- red y cookies -----
NUMERO = r"\d+(\.\d+)?"
RED = (   # ajuste, opción, forma válida, nombre en la ventana
    ("limite", "--limit-rate", NUMERO + r"[KMGkmg]?", _("Velocidad máxima")),
    ("fragmentos", "--concurrent-fragments", r"[1-9]\d?", _("Fragmentos a la vez")),
    ("reintentos", "--retries", r"\d+|infinite", _("Reintentos")),
    ("reintentos_fragmento", "--fragment-retries", r"\d+|infinite", _("Reintentos de cada fragmento")),
    ("espera_reintentos", "--retry-sleep", NUMERO, _("Espera entre reintentos")),
    ("pausa", "--sleep-interval", NUMERO, _("Pausa entre descargas")),
    ("pausa_maxima", "--max-sleep-interval", NUMERO, _("Pausa máxima")),
    ("pausa_peticiones", "--sleep-requests", NUMERO, _("Pausa entre peticiones")),
)


def conexion(aj):
    """Las opciones que deciden por dónde se conecta yt-dlp."""
    salida = []
    if aj["proxy"].strip():
        salida += ["--proxy", aj["proxy"].strip()]
    if aj["ip"]:
        salida += ["--force-ipv" + aj["ip"]]
    if aj["direccion_origen"].strip():
        salida += ["--source-address", aj["direccion_origen"].strip()]
    maximo = aj["tiempo_maximo"].strip().replace(",", ".")
    if maximo:
        if not re.fullmatch(NUMERO, maximo) or not float(maximo):
            raise Fallo(_("Revisa «{campo}» en la página «Red».").format(campo=_("Tiempo máximo de espera")))
        salida += ["--socket-timeout", maximo]
    return salida


def red(aj):
    salida = conexion(aj)
    for clave, opcion, forma, nombre in RED:
        valor = aj[clave].strip().replace(",", ".")
        if not valor:
            continue
        if not re.fullmatch(forma, valor):
            raise Fallo(_("Revisa «{campo}» en la página «Red».").format(campo=nombre))
        salida += [opcion, valor]
    # yt-dlp exige que la máxima acompañe a la otra y no sea menor.
    if "--max-sleep-interval" in salida:
        minima = aj["pausa"].strip().replace(",", ".")
        if not minima or float(minima) > float(aj["pausa_maxima"].strip().replace(",", ".")):
            raise Fallo(_("Revisa «{campo}» en la página «Red».").format(campo=_("Pausa máxima")))
    return salida


def cookies(aj):
    if aj["cookies"] == "navegador":
        perfil = aj["cookies_perfil"].strip()
        return ["--cookies-from-browser", aj["cookies_navegador"] + (":" + perfil if perfil else "")]
    if aj["cookies"] == "archivo":
        if not aj["cookies_archivo"]:
            raise Fallo(_("Elige el archivo de cookies en la página «Cuentas»."))
        return ["--cookies", aj["cookies_archivo"]]
    return []


def de_miniatura(aj):
    """Las de conexión, también las escritas a mano; None si no se puede saber por dónde hay que ir."""
    partes, salida, i = separar_adicionales(aj["adicionales"]), conexion(aj), 0
    while i < len(partes):
        parte = partes[i]
        i += 1
        if _es(parte, OPACAS):
            return None
        opcion = _es(parte, CONEXION)
        if opcion:
            salida.append(parte)
            if CONEXION[opcion] and "=" not in parte:
                salida += partes[i:i + 1]
                i += 1
        elif re.fullmatch(r"-[A-Za-z]*[46][A-Za-z]*", parte):
            salida.append("-4" if "4" in parte else "-6")
    return salida


def proxy(aj):
    """El proxy que usará yt-dlp, venga de donde venga; vacío si no hay."""
    vistos = [aj["proxy"].strip()]
    try:
        _proxys([p for p in separar_adicionales(aj["adicionales"]) if not p.startswith(("--geo", "--cn"))],
                lambda v: vistos.append(v) or v)
    except Fallo:
        pass
    return vistos[-1]


def grupos(aj, carpeta, registro, formato=None):
    """Opciones agrupadas por líneas, para poder mostrarlas.

    carpeta: destino de las descargas. registro: archivo donde yt-dlp apunta lo ya descargado.
    formato: el elegido en la tabla para este enlace (ver motor.formatos), o None.
    Las credenciales van aparte: ver credenciales().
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

    for opciones in (red(aj), cookies(aj), repartir(separar_adicionales(aj["adicionales"]))[0]):
        if opciones:
            g.append(opciones)
    return g


def argumentos(aj, carpeta, registro, formato=None):
    return [a for linea in grupos(aj, carpeta, registro, formato) for a in linea]


def de_analisis(aj, enlace):
    """Las que influyen al analizar: si vale la lista entera, la red, las cuentas y las escritas a mano."""
    return ["--yes-playlist" if aj["lista"] == "si" else "--no-playlist", *red(aj), *cookies(aj),
            *repartir(separar_adicionales(aj["adicionales"]))[0], *credenciales(aj, enlace)]


def comillas(texto):
    """Como shlex.quote, pero también vale en fish, donde «\\» y «%» tienen otro significado."""
    if re.fullmatch(r"[\w@+=:,./-]+", texto, re.ASCII):
        return texto
    return "'" + re.sub(r"['\\]", lambda m: "'\"'\"'" if m[0] == "'" else "'\"\\\\\"'", texto) + "'"


def orden_legible(aj, carpeta, registro, enlace, formato=None):
    """La orden tal como se escribiría en la terminal, en varias líneas y sin contraseñas.

    «--» evita que un enlace que empiece por «-» pase por opción.
    """
    lineas = grupos(aj, carpeta, registro, formato)
    lineas = [_proxys(li, _tapar_proxy) for li in lineas]
    propias = _tapar_credenciales(credenciales(aj, enlace))
    if propias:
        lineas.append(propias)
    texto = ["yt-dlp --ignore-config"] + [" ".join(comillas(p) for p in li) for li in lineas]
    texto.append("-- " + (comillas(enlace) if enlace else _("ENLACE")))
    return " \\\n  ".join(texto)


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
