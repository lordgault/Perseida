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
EXTENSION = ".%(ext)s"
# Lo que se añade al nombre de un tramo, para que dos del mismo vídeo no se llamen igual: « 00.01.20-00.03.45».
TRAMO = " %(section_start>%H.%M.%S)s-%(section_end>%H.%M.%S|)s"
# Y al de cada capítulo, cuando se guardan además por separado: « - 001 Introducción».
CAPITULO = " - %(section_number)03d %(section_title).50B"


def con_sufijo(plantilla, sufijo):
    return plantilla.removesuffix(EXTENSION) + sufijo + EXTENSION


# Todas las que puede poner la aplicación.
PROPIAS = {con_sufijo(p, s) for p in PLANTILLAS.values() for s in ("", TRAMO)} | {
    "chapter:" + con_sufijo(p, CAPITULO) for p in PLANTILLAS.values()}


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


# ----- cortes -----
def _segundos(texto):
    """«1:02:03», «1:20» u «80.5» en segundos; None si no es un tiempo."""
    if not re.fullmatch(r"(\d{1,3}:){0,2}\d+(\.\d+)?", texto, re.ASCII):
        return None
    total = 0
    for parte in texto.split(":"):
        total = total * 60 + float(parte)
    return total


def leer_tramos(texto, duracion=None):
    """[(inicio, fin)…] de «1:20-3:45, 10:00-». Sin fin, None: hasta el final. Lanza Fallo si algo no vale."""
    tramos = []
    for trozo in re.split("[;,]", texto):
        trozo = trozo.strip()
        if not trozo:
            continue
        inicio, guion, fin = (p.strip() for p in trozo.replace("–", "-").partition("-"))
        a = _segundos(inicio) if inicio else 0
        b = _segundos(fin) if fin else None
        if not guion or a is None or (fin and b is None) or not (inicio or fin) or (b is not None and b <= a):
            raise Fallo(_("No se entiende el tramo «{tramo}». Escríbelo así: 1:20-3:45").format(tramo=trozo))
        if duracion and a >= duracion:
            raise Fallo(_("El tramo «{tramo}» empieza después del final del vídeo.").format(tramo=trozo))
        if duracion and b is not None and b >= duracion:
            b = None
        tramos.append((a, b))
    if not tramos:
        raise Fallo(_("Escribe al menos un tramo en la página «Cortes»."))
    return _sin_repetir(tramos)


def _sin_repetir(tramos):
    """Sin los que darían el mismo nombre de archivo, que no lleva las décimas."""
    vistos = {}
    for a, b in tramos:
        vistos.setdefault((int(a), b if b is None else int(b)), (a, b))
    return list(vistos.values())


def tramos(aj, video=None):
    """Los que hay que bajar, o [] si es el vídeo entero. video: lo que respondió el análisis, si se ha hecho."""
    if aj["cortes"] == "entero":
        return []
    if video and "entries" in video:
        raise Fallo(_("Los capítulos y los tramos sueltos son para un solo vídeo, no para una lista."))
    # Los tramos los baja ffmpeg, que solo sabe usar un proxy HTTP y no elige la dirección de origen.
    este = proxy(aj)
    if aj["direccion_origen"].strip() or ("://" in este and not este.lower().startswith("http://")):
        raise Fallo(_("Los capítulos y los tramos sueltos solo se pueden bajar sin proxy o con uno HTTP, "
                      "y sin dirección IP propia en la página «Red»."))
    if aj["cortes"] == "tramos":
        return leer_tramos(aj["cortes_tramos"], (video or {}).get("duration"))
    capitulos = (video or {}).get("chapters") or []
    elegidos = indices(aj["cortes_capitulos"], len(capitulos)) if aj["cortes_capitulos"] else None
    if not elegidos:
        raise Fallo(_("Marca al menos un capítulo en la página «Cortes»."))
    return _sin_repetir([(c["start_time"], c["end_time"]) for i, c in enumerate(capitulos, 1) if i in elegidos])


def _cortes(aj, trozos):
    """Las opciones de las páginas «Cortes» y «SponsorBlock»."""
    exacto = ["--force-keyframes-at-cuts"] if aj["corte_exacto"] else []
    if trozos:
        # Los tiempos de SponsorBlock y de los capítulos son los del vídeo entero: aquí cortarían por otro sitio.
        salida = [a for ini, fin in trozos
                  for a in ("--download-sections", f"*{ini:.3f}-" + ("inf" if fin is None else f"{fin:.3f}"))]
        return [salida + exacto]
    g = []
    textos = [t.strip() for t in aj["quitar_capitulos"].split(",") if t.strip()]
    if textos:
        g.append([a for t in textos for a in ("--remove-chapters", "(?i)" + re.escape(t))])
    if aj["partir_capitulos"]:
        g.append(["--split-chapters", "-o", "chapter:" + con_sufijo(PLANTILLAS[aj["nombre"]], CAPITULO)])
    quitar = marcar = False
    if aj["sponsorblock"]:
        marcar, quitar = ([c for c in config.SB_CORTABLES + config.SB_SOLO_MARCAR if aj["sb_" + c] == que]
                          for que in ("marcar", "quitar"))
        linea = (["--sponsorblock-mark", ",".join(marcar)] if marcar else []) + (
            ["--sponsorblock-remove", ",".join(quitar)] if quitar else [])
        direccion = aj["sb_servidor"].strip()
        if linea and direccion:
            if not servidor(direccion):
                raise Fallo(_("El servidor de SponsorBlock tiene que ser una dirección que empiece por http:// o https://."))
            linea += ["--sponsorblock-api", direccion]
        if linea:
            g.append(linea)
    if exacto and (textos or quitar or aj["partir_capitulos"]):
        g.append(exacto)
    return g


def _marca_sponsorblock(aj):
    return aj["sponsorblock"] and any(aj["sb_" + c] == "marcar" for c in config.SB_CORTABLES + config.SB_SOLO_MARCAR)


# ----- todo junto -----
# Qué pistas se prefieren para que quepan en cada tipo de archivo, a igual resolución.
PREFERIDAS = {"mp4": "ext:mp4:m4a", "webm": "ext:webm:webm", "mov": "vcodec:h264,acodec:aac"}
CON_CALIDAD = ("mp3", "aac", "m4a", "opus")      # los demás no pierden calidad al convertir
SIN_CARATULA = ("webm", "wav")      # yt-dlp da error si se le pide


def _video(aj, formato):
    tipo, recodificar = aj["contenedor"], aj["recodificar"] and aj["contenedor"] != "mkv"
    orden = ["res:" + aj["resolucion"]] if aj["resolucion"] else []
    if tipo in ("webm", "mov") or recodificar:
        orden = orden or ["res"]
        orden.append(PREFERIDAS[tipo])
    g = [["-S", ",".join(orden)]] if orden and not formato else []
    if recodificar:     # si no caben, se unen en MKV y se convierte ese
        return [*g, ["--merge-output-format", tipo + "/mkv", "--recode-video", tipo]]
    return [*g, ["--merge-output-format", tipo, "--remux-video", tipo]]


def grupos(aj, carpeta, registro, formato=None, info=None):
    """Opciones agrupadas por líneas, para poder mostrarlas.

    carpeta: destino de las descargas. registro: archivo donde yt-dlp apunta lo ya descargado.
    formato: el elegido en la tabla para este enlace (ver motor.formatos), o None.
    info: la respuesta del análisis (ver motor.resumir), o None.
    Las credenciales van aparte: ver credenciales().
    """
    g = []
    video = aj["tipo"] == "video"
    trozos = tramos(aj, info)
    if formato:
        codigo = formato["id"]
        g.append(["-f", f"{codigo}+ba/{codigo}" if formato["tipo"] == "video" else codigo])
    if video:
        g += _video(aj, formato)
    else:
        calidad = ["--audio-quality", aj["calidad_audio"]] if (
            aj["calidad_audio"] and aj["audio"] in CON_CALIDAD) else []
        g.append(["-x", "--audio-format", aj["audio"], *calidad])

    idiomas = ",".join(p.strip() for p in aj["idiomas_subtitulos"].split(",") if p.strip())
    if video and aj["subtitulos"] and idiomas:
        g.append(["--write-subs", "--sub-langs", idiomas])
        if aj["subtitulos_automaticos"]:
            g.append(["--write-auto-subs"])
        if aj["subtitulos_dentro"] == "si":
            g.append(["--embed-subs", *(["--convert-subs", "vtt"] if aj["contenedor"] == "webm" else [])])
        elif aj["subtitulos_formato"]:
            g.append(["--convert-subs", aj["subtitulos_formato"]])

    g.append(["--yes-playlist" if aj["lista"] == "si" else "--no-playlist"])
    elementos = aj["elementos_lista"].replace(" ", "")
    if elementos:
        g.append(["-I", elementos])
    if aj["no_repetir"] and not trozos:     # un trozo no es el vídeo: el entero se tiene que poder bajar después
        g.append(["--download-archive", str(registro)])

    g.append(["-P", str(carpeta)])
    g.append(["-o", con_sufijo(PLANTILLAS[aj["nombre"]], TRAMO if trozos else "")])
    if aj["miniatura"] and aj["contenedor" if video else "audio"] not in SIN_CARATULA:
        g.append(["--embed-thumbnail"])
    if aj["miniatura_aparte"]:
        g.append(["--write-thumbnail", "--convert-thumbnails", aj["miniatura_formato"]])
    if aj["datos"]:
        g.append(["--embed-metadata"])
    # Sin decirlo, --embed-metadata los incluye. Los de un tramo tendrían los tiempos del vídeo entero.
    g.append(["--embed-chapters" if not trozos and (aj["capitulos"] or _marca_sponsorblock(aj))
              else "--no-embed-chapters"])
    g += _cortes(aj, trozos)

    for opciones in (red(aj), cookies(aj), repartir(separar_adicionales(aj["adicionales"]))[0]):
        if opciones:
            g.append(opciones)
    return g


def argumentos(aj, carpeta, registro, formato=None, info=None):
    return [a for linea in grupos(aj, carpeta, registro, formato, info) for a in linea]


def de_analisis(aj, enlace):
    """Las que influyen al analizar: si vale la lista entera, la red, las cuentas y las escritas a mano."""
    return ["--yes-playlist" if aj["lista"] == "si" else "--no-playlist", *red(aj), *cookies(aj),
            *repartir(separar_adicionales(aj["adicionales"]))[0], *credenciales(aj, enlace)]


def comillas(texto):
    """Como shlex.quote, pero también vale en fish, donde «\\» y «%» tienen otro significado."""
    if re.fullmatch(r"[\w@+=:,./-]+", texto, re.ASCII):
        return texto
    return "'" + re.sub(r"['\\]", lambda m: "'\"'\"'" if m[0] == "'" else "'\"\\\\\"'", texto) + "'"


def orden_legible(aj, carpeta, registro, enlace, formato=None, info=None):
    """La orden tal como se escribiría en la terminal, en varias líneas y sin contraseñas.

    «--» evita que un enlace que empiece por «-» pase por opción.
    """
    lineas = grupos(aj, carpeta, registro, formato, info)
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
