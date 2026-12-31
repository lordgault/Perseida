# SPDX-License-Identifier: GPL-3.0-or-later
"""Convierte los ajustes en opciones de yt-dlp.

Opciones comprobadas en la documentación de yt-dlp 2026.12.12.
"""

import datetime
import json
import re
import shlex
from urllib.parse import quote, quote_plus, unquote, urlsplit

from . import archivos, config
from .i18n import _

# «.180B» recorta a 180 bytes: Linux no admite nombres de más de 255 y yt-dlp añade los suyos.
PLANTILLAS = {
    "titulo": "%(title).180B.%(ext)s",
    "canal": "%(uploader).50B - %(title).120B.%(ext)s",
    "fecha": "%(upload_date)s - %(title).160B.%(ext)s",
    "id": "%(title).150B [%(id).30B].%(ext)s",
}
EXTENSION = ".%(ext)s"
# Lo que se añadía al nombre de un tramo hasta la 0.3. Ahora lo pone cortes.nombre().
TRAMO = " %(section_start>%H.%M.%S)s-%(section_end>%H.%M.%S|)s"
# Lo que se añade al de cada capítulo, cuando se guardan además por separado: « - 001 Introducción».
CAPITULO = " - %(section_number)03d %(section_title).50B"


def con_sufijo(plantilla, sufijo):
    return plantilla.removesuffix(EXTENSION) + sufijo + EXTENSION


class Fallo(ValueError):
    """Hay algo mal en los ajustes. El texto se enseña al usuario."""


def revisa(campo, pagina):
    return Fallo(_("Revisa «{campo}» en la página «{pagina}».").format(campo=campo, pagina=pagina))


def plantilla(aj):
    """La del nombre del archivo, que puede llevar carpetas: «%(uploader)s/%(title)s.%(ext)s»."""
    largo = aj["largo_titulo"].strip()
    if largo and not re.fullmatch(r"[1-9]\d{0,2}", largo, re.ASCII):
        raise revisa(_("Largo máximo del título"), _("Archivos"))
    if aj["nombre"] != "propio":
        # En bytes, como el límite de Linux.
        return re.sub(r"(%\(title\)\.)(\d+)B", lambda m: f"{m[1]}{min(int(m[2]), int(largo or 999))}B", PLANTILLAS[aj["nombre"]])
    texto = aj["plantilla"].strip()
    sin_ext = texto.removesuffix(EXTENSION)
    # Ni fuera de la carpeta elegida, ni con «tipo:» delante, que en yt-dlp es otra cosa.
    if not sin_ext or re.match(r"[/~]|\w+:", texto) or ".." in re.split(r"[/\\]", sin_ext) or sin_ext.endswith("/") \
            or "$" in texto or "\0" in texto:
        raise Fallo(_("Revisa el nombre escrito a tu gusto en la página «Archivos»."))
    return sin_ext + EXTENSION


def con_carpeta_de_lista(aj):
    """Si cada lista va a su carpeta. No, si ya la crea el nombre escrito a mano."""
    return aj["carpeta_lista"] and not (aj["nombre"] == "propio" and re.search(r"%\(playlist[^/]*/", aj["plantilla"]))


def puestas(argumentos):
    """Posiciones de las plantillas que ha puesto la aplicación, y no el usuario a mano: la primera «-o» sin tipo
    y la de los capítulos."""
    vistas, salida = False, []
    for i in range(1, len(argumentos)):
        if argumentos[i - 1] != "-o":
            continue
        if not vistas and not argumentos[i].startswith("chapter:"):
            vistas = True
            salida.append(i)
        elif argumentos[i].startswith("chapter:") and argumentos[i - 2] == "--split-chapters":
            salida.append(i)
    return salida


# ----- lo que se escribe a mano -----
# Opciones con las que alguien se identifica ante una web.
CREDENCIALES = ("--username", "--password", "--twofactor", "--video-password", "--ap-mso", "--ap-username",
                "--ap-password", "--client-certificate", "--client-certificate-key",
                "--client-certificate-password", "--add-headers")
CORTAS_CREDENCIALES = "up2"
CORTAS_CON_VALOR = "2INOPRSafoprtu"
# Cabeceras que no son credenciales.
CABECERAS_LIBRES = archivos.CABECERAS_LIBRES
# Las de conexión que hacen falta para bajar la miniatura.
CONEXION = {"--proxy": 1, "--source-address": 1, "--socket-timeout": 1, "--force-ipv4": 0, "--force-ipv6": 0,
            "--no-check-certificates": 0, "--legacy-server-connect": 0, "--impersonate": 1, "--geo-verification-proxy": 1}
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


def _tiene_corta(parte, letras):
    """Si en un grupo de opciones cortas («-in») está alguna de esas."""
    if len(parte) < 2 or parte[0] != "-" or parte[1] == "-":
        return False
    for letra in parte[1:]:
        if letra in letras:
            return True
        if letra in CORTAS_CON_VALOR:
            return False
    return False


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


# Los que identifican al usuario, dentro de --extractor-args.
ARGUMENTOS_SECRETOS = ("po_token", "refresh_token", "api_key", "hls_key", "visitor_data", "data_sync_id", "device_id",
                       "innertube_key", "client_id", "app_info", "profile_id")


def _web_limpia(valor, cambiar):
    """«web:a=1;po_token=X» con cambiar(«po_token=X») en lugar de lo secreto; None quita ese argumento."""
    web, dos_puntos, resto = valor.partition(":")
    salida = []
    for trozo in resto.split(";"):
        secreto = trozo.partition("=")[0].strip().lower().replace("-", "_") in ARGUMENTOS_SECRETOS
        trozo = cambiar(trozo) if secreto else trozo
        if trozo is not None:
            salida.append(trozo)
    return web + dos_puntos + ";".join(salida) if any(salida) else ""


def _valores(partes, opciones, cambiar):
    """Aplica una función al valor de cada una de esas opciones. Si devuelve vacío, se quita la opción."""
    salida, i = [], 0
    while i < len(partes):
        parte = partes[i]
        i += 1
        if not _es(parte, opciones):
            salida.append(parte)
            continue
        nombre, igual, valor = parte.partition("=")
        if igual:
            valor = cambiar(valor)
            salida += [f"{nombre}={valor}"] if valor else []
        elif i < len(partes):
            valor = cambiar(partes[i])
            i += 1
            salida += [parte, valor] if valor else []
        else:
            salida.append(parte)
    return salida


def _webs(partes, cambiar):
    return _valores(partes, ("--extractor-args",), lambda v: _web_limpia(v, cambiar))


def sin_secretos(partes):
    """Las opciones que se pueden escribir en el disco."""
    return _webs(_proxys(repartir(partes)[0], proxy_sin_clave), lambda _t: None)


def _adicionales_para_guardar(texto):
    try:
        partes = shlex.split(texto)
    except ValueError:      # a medio escribir: no se sabe qué lleva
        return ""
    limpias = sin_secretos(partes)
    return texto if limpias == partes else shlex.join(limpias)


def _webs_para_guardar(texto):
    limpias = [_web_limpia(v, lambda _t: None) for v in texto.split()]
    return texto if limpias == texto.split() else " ".join(v for v in limpias if v)


config.FILTROS.update(adicionales=_adicionales_para_guardar, proxy=proxy_sin_clave, geo_proxy=proxy_sin_clave,
                      web_otras=_webs_para_guardar)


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


def valores_secretos(partes):
    """Lo que hay que tapar en un texto: contraseñas de los proxys y claves de cada web."""
    vistos = []

    def del_proxy(valor):
        clave = valor.rpartition("@")[0].rpartition("://")[2].partition(":")[2]
        vistos.extend((clave, unquote(clave)))
        return valor
    _proxys(partes, del_proxy)
    _webs(partes, lambda t: vistos.append(t.partition("=")[2]) or t)
    return [v for v in vistos if v]


def tapar(texto, secretos):
    """El texto sin esos valores, tampoco escritos como en una dirección web."""
    formas = {f for s in secretos for f in (s, quote(s, safe=""), quote_plus(s), json.dumps(s)[1:-1], json.dumps(s, ensure_ascii=False)[1:-1])}
    for forma in sorted(formas, key=len, reverse=True):
        if len(forma) > 3:
            texto = texto.replace(forma, OCULTO)
    return texto


# Cabeceras con las que una web reconoce al usuario, en el informe de yt-dlp. Delante pueden llevar un «\\n» escrito.
_CABECERAS = re.compile(r"(?i)((?:set-)?cookie2?|(?:proxy-)?authorization|x-(?=[\w-]{0,60}(?:auth|token|key|session|visitor|csrf))[\w-]{1,80})"
                        r"(['\"]?\s*[:=]\s*)(?:(?!\\r|\\n).)+")


def tapar_informe(texto, secretos):
    return _CABECERAS.sub(lambda m: m[1] + m[2] + OCULTO, tapar(texto, secretos))


def credenciales(aj, enlace):
    """Las opciones de identificación que corresponden a ese enlace. Nunca se guardan."""
    salida = []
    if aj["cuenta_usuario"] and aj["cuenta_clave"] and de_esa_web(enlace, aj["cuenta_web"]):
        salida += ["--username", aj["cuenta_usuario"], "--password", aj["cuenta_clave"]]
        if aj["cuenta_codigo"].strip():
            salida += ["--twofactor", aj["cuenta_codigo"].strip()]
    if aj["cert_archivo"].strip() and de_esa_web(enlace, aj["cert_web"]):
        salida += ["--client-certificate", aj["cert_archivo"].strip()]
        if aj["cert_llave"].strip():
            salida += ["--client-certificate-key", aj["cert_llave"].strip()]
        if aj["cert_clave"]:
            salida += ["--client-certificate-password", aj["cert_clave"]]
    if aj["ap_proveedor"].strip() and aj["ap_usuario"] and aj["ap_clave"] and de_esa_web(enlace, aj["ap_web"]):
        salida += ["--ap-mso", aj["ap_proveedor"].strip(), "--ap-username", aj["ap_usuario"], "--ap-password", aj["ap_clave"]]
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
    return any(aj[usuario] and not aj[clave] and de_esa_web(enlace, aj[web]) for usuario, clave, web in (
        ("cuenta_usuario", "cuenta_clave", "cuenta_web"), ("ap_usuario", "ap_clave", "ap_web")))


# ----- red y cookies -----
NUMERO = r"\d+(\.\d+)?"
TAMANO = NUMERO + r"[KMGkmg]?"
VECES = r"\d+|infinite"
RED = (   # ajuste, opción, forma válida, nombre en la ventana
    ("limite", "--limit-rate", TAMANO, _("Velocidad máxima")),
    ("fragmentos", "--concurrent-fragments", r"[1-9]\d?", _("Fragmentos a la vez")),
    ("reintentos", "--retries", VECES, _("Reintentos")),
    ("reintentos_fragmento", "--fragment-retries", VECES, _("Reintentos de cada fragmento")),
    ("espera_reintentos", "--retry-sleep", NUMERO, _("Espera entre reintentos")),
    ("pausa", "--sleep-interval", NUMERO, _("Pausa entre descargas")),
    ("pausa_maxima", "--max-sleep-interval", NUMERO, _("Pausa máxima")),
    ("pausa_peticiones", "--sleep-requests", NUMERO, _("Pausa entre peticiones")),
    ("lentitud", "--throttled-rate", TAMANO, _("Velocidad por la que se vuelve a pedir")),
    ("trozo", "--http-chunk-size", TAMANO, _("Tamaño de cada petición")),
    ("bufer", "--buffer-size", TAMANO, _("Memoria intermedia")),
    ("reintentos_disco", "--file-access-retries", VECES, _("Reintentos al escribir en el disco")),
    ("reintentos_web", "--extractor-retries", VECES, _("Reintentos al analizar")),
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
    if aj["conexion_antigua"]:
        salida += ["--legacy-server-connect"]
    if aj["navegador_fingido"]:
        salida += ["--impersonate", aj["navegador_fingido"].replace("any", "")]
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
    for clave, cabecera in (("agente", "User-Agent"), ("referencia", "Referer")):
        valor = aj[clave].strip()
        if valor:
            salida += ["--add-headers", f"{cabecera}:{valor}"]
    if aj["faltan_fragmentos"]:
        salida += ["--abort-on-unavailable-fragments"]
    return salida


def cookies(aj):
    """De dónde salen las claves que no se escriben en la aplicación."""
    netrc = ["--netrc", *(["--netrc-location", aj["netrc_ruta"].strip()] if aj["netrc_ruta"].strip() else [])] if aj["netrc"] else []
    return _cookies(aj) + netrc


def _cookies(aj):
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


# ----- países -----
def paises(aj):
    salida = ["--xff", aj["pais"]] if aj["pais"] else []
    if aj["geo_proxy"].strip():
        salida += ["--geo-verification-proxy", aj["geo_proxy"].strip()]
    return salida


# ----- opciones de cada web -----
def webs(aj):
    """Las de --extractor-args, juntas por web: si se repite, yt-dlp solo hace caso a la última."""
    por_web = {}
    idioma = aj["yt_idioma"].strip()
    if idioma:
        if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", idioma):
            raise Fallo(_("Revisa «{campo}» en la página «Opciones por web».").format(campo=_("Idioma del título")))
        por_web["youtube"] = ["lang=" + idioma]
    if aj["yt_cliente"]:
        por_web.setdefault("youtube", []).append("player_client=" + aj["yt_cliente"])
    if aj["x_via"]:
        por_web["twitter"] = ["api=" + aj["x_via"]]
    for texto in aj["web_otras"].split():
        web, dos_puntos, resto = texto.partition(":")
        if not re.fullmatch(r"\w[\w+.-]*", web) or not dos_puntos or not resto:
            raise Fallo(_("No se entiende «{texto}». Escríbelo así: web:opción=valor").format(texto=texto))
        por_web.setdefault(web.lower(), []).append(resto)
    return [a for web, valores in por_web.items() for a in ("--extractor-args", f"{web}:{';'.join(valores)}")]


# ----- filtros -----
def _fecha(texto):
    """«31-12-2026» o «2026-12-31» como «20261231»; None si no es una fecha."""
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", texto, re.ASCII)
    if m:
        a, me, d = m[3], m[2], m[1]
    else:
        m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", texto, re.ASCII)
        a, me, d = m.groups() if m else (0, 0, 0)
    try:
        return datetime.date(int(a), int(me), int(d)).strftime("%Y%m%d")
    except ValueError:
        return None


def _minutos(texto):
    """«10» son minutos; con dos puntos, como en los tramos. En segundos, o None."""
    return _segundos(texto) if ":" in texto else float(texto) * 60 if re.fullmatch(NUMERO, texto, re.ASCII) else None


def _peso(texto):
    """«50» son megas; también «500K» o «1,5G»."""
    m = re.fullmatch(rf"({NUMERO})\s*([KMG]?)B?", texto.replace(",", ".").upper(), re.ASCII)
    return int(float(m[1]) * {"K": 1e3, "": 1e6, "M": 1e6, "G": 1e9}[m[3]]) if m else None


DE_FILTROS = ("filtro_desde", "filtro_hasta", "filtro_dura_min", "filtro_dura_max", "filtro_pesa_min", "filtro_pesa_max",
              "filtro_titulo", "filtro_sin_titulo", "filtro_edad", "filtro_sin_dato", "filtro_incumple", "parar_en_repetido", "maximo_videos")


def hay_filtros(aj):
    return any(aj[c] != config.INICIALES[c] for c in DE_FILTROS if c not in ("filtro_sin_dato", "filtro_incumple"))


def condiciones(aj):
    """Los filtros de «Filtros» para --match-filters: basta con que se cumpla uno de la lista."""
    # Con «?», el que no dice ese dato también pasa.
    igual = "?" if aj["filtro_sin_dato"] == "bajar" else ""

    def leer(clave, funcion, nombre):
        texto = aj[clave].strip()
        valor = funcion(texto) if texto else None
        if texto and valor is None:
            raise Fallo(_("Revisa «{campo}» en la página «Filtros».").format(campo=nombre))
        return valor

    def limites(claves, funcion, nombres):
        a, b = (leer(c, funcion, n) for c, n in zip(claves, nombres))
        if a is not None and b is not None and a > b:
            raise Fallo(_("«{uno}» no puede ser mayor que «{otro}» en la página «Filtros».").format(uno=nombres[0], otro=nombres[1]))
        return [(op, v) for op, v in ((">=", a), ("<=", b)) if v is not None]

    y = [f"upload_date{op}{igual}{v}" for op, v in
         limites(("filtro_desde", "filtro_hasta"), _fecha, (_("Publicado desde"), _("Publicado hasta")))]
    y += [f"duration{op}{igual}{v:g}" for op, v in
          limites(("filtro_dura_min", "filtro_dura_max"), _minutos, (_("Duración mínima"), _("Duración máxima")))]
    for clave, op in (("filtro_titulo", "~="), ("filtro_sin_titulo", "!~=")):
        if aj[clave].strip():
            y.append(f"title{op}(?i){re.escape(aj[clave].strip())}")
    if aj["filtro_edad"].strip():
        if not re.fullmatch(r"\d{1,2}", aj["filtro_edad"].strip(), re.ASCII):
            raise Fallo(_("Revisa «{campo}» en la página «Filtros».").format(campo=_("Edad de quien lo va a ver")))
        y.append(f"age_limit<=?{int(aj['filtro_edad'])}")
    pesos = limites(("filtro_pesa_min", "filtro_pesa_max"), _peso, (_("Tamaño mínimo"), _("Tamaño máximo")))
    if not pesos:
        return [" & ".join(y)] if y else []
    # El tamaño puede venir en cualquiera de los dos campos: con imagen y sonido aparte, la suma está en el segundo.
    campos = ("filesize", "filesize_approx")
    if igual:
        return [" & ".join(y + [f"{c}{op}?{v}" for c in campos for op, v in pesos])]
    return [" & ".join(y + [f"{c}{op}{'' if c == seguro else '?'}{v}" for c in campos for op, v in pesos]) for seguro in campos]


SIN_DIRECTOS = "!is_live"


def filtros(aj):
    """(los que saltan el vídeo, los que paran la lista)."""
    propios = condiciones(aj)
    sin_directos = [SIN_DIRECTOS] if aj["directos"] == "no" else []
    if aj["filtro_incumple"] == "parar":
        return sin_directos, propios
    return [" & ".join([f, *sin_directos]) for f in propios] or sin_directos, []


def con_filtro(partes, filtros):
    """Las opciones, exigiendo además uno de esos filtros. Varios --match-filters sueltos serían «o»."""
    if not filtros:
        return list(partes)
    suyos, salida, i = [], [], 0
    while i < len(partes):
        parte = partes[i]
        i += 1
        if _es(parte, ("--no-match-filters",)) and len(parte) > 5:
            suyos = []
        elif _es(parte, ("--match-filters",)):
            _nombre, igual, valor = parte.partition("=")
            if not igual:
                valor = partes[i] if i < len(partes) else ""
                i += 1
            suyos.append(valor)
        else:
            salida.append(parte)
    juntos = [f"{suyo} & {f}" if suyo and suyo != "-" else f for suyo in suyos or [""] for f in filtros]
    return salida + [a for f in juntos for a in ("--match-filters", f)]


# ----- ffmpeg y la red -----
# yt-dlp encarga a ffmpeg los directos y algunos vídeos. Aquí se decide cuándo se le deja.
def ffmpeg_sin_red(partes):
    """Si con esta conexión solo descarga yt-dlp."""
    vistos = [""]
    _proxys([p for p in partes if not p.startswith(("--geo", "--cn"))], lambda v: vistos.append(v) or v)
    este = vistos[-1].strip().lower()
    return ("://" in este and not este.startswith("http://")) or any(_es(p, ("--source-address",)) for p in partes)


def hay_proxy(partes):
    vistos = [""]
    _proxys([p for p in partes if not p.startswith(("--geo", "--cn"))], lambda v: vistos.append(v) or v)
    return bool(vistos[-1].strip())


def proxy_con_clave(partes):
    vistos = []
    _proxys(partes, lambda v: vistos.append(v) or v)
    return any(proxy_sin_clave(v) != v for v in vistos)


def con_identidad(partes, credenciales):
    """Si la descarga lleva cookies o claves."""
    return bool(credenciales) or any(
        _es(p, ("--cookies", "--cookies-from-browser", "--netrc", "--netrc-cmd")) or _tiene_corta(p, "n") for p in partes)


def lleva_cabeceras(credenciales):
    return any(_es(p, ("--add-headers",)) for p in credenciales)


def usa_sponsorblock(partes):
    return any(_es(p, ("--sponsorblock-mark", "--sponsorblock-remove")) for p in partes)


def _pide_ffmpeg(partes):
    """Si a mano se ha pedido que descargue ffmpeg."""
    vistos = [bool(_es(p, ("--download-sections", "--hls-prefer-ffmpeg"))) for p in partes]
    _valores(partes, ("--downloader", "--external-downloader"), lambda v: vistos.append("ffmpeg" in v) or v)
    return any(vistos)


def externos(partes):
    """Los programas de descarga ajenos que se piden."""
    vistos = []
    _valores(partes, ("--downloader", "--external-downloader"), lambda v: vistos.append(v.rpartition(":")[2].strip()) or v)
    return [v for v in vistos if v.lower() not in ("native", "")]


def sin_externos(partes):
    return _valores(partes, ("--downloader", "--external-downloader"),
                    lambda v: "" if v.rpartition(":")[2].strip().lower() != "native" else v)


def une_lista(partes):
    """Si yt-dlp unirá los vídeos de la lista en uno: hasta entonces no se pueden mover."""
    vistos = [""]
    _valores(partes, ("--concat-playlist",), lambda v: vistos.append(v.strip()) or v)
    return vistos[-1] not in ("", "never")


# Escritas a mano, solo enseñan datos: no se baja nada.
INFORMATIVAS = ("--help", "--version", "--simulate", "--list-extractors", "--extractor-descriptions", "--list-impersonate-targets",
                "--list-formats", "--list-subs", "--list-thumbnails", "--ap-list-mso", "--dump-json", "--dump-single-json",
                "--get-url", "--get-title", "--get-id", "--get-duration", "--get-filename", "--get-format", "--get-description",
                "--get-thumbnail")


def informativa(partes):
    # Enteras: «--list» también es el principio de otras.
    return any(p in INFORMATIVAS or _tiene_corta(p, "hsFjJge") for p in partes)


def recorta(partes):
    return any(_es(p, ("--trim-filenames", "--trim-file-names")) for p in partes)


def tiene_exec(partes):
    return any(_es(p, ("--exec",)) for p in partes)


def _para_analizar(partes):
    """Sin las que impiden analizar o harían algo más que mirar."""
    salida, i = [], 0
    while i < len(partes):
        parte = partes[i]
        i += 1
        if _es(parte, ("--max-downloads",)):
            i += "=" not in parte
        elif not _es(parte, ("--mark-watched",)) and parte not in (
                "--help", "--version", "--list-extractors", "--extractor-descriptions", "--list-impersonate-targets", "--ap-list-mso"):
            salida.append(parte)
    return salida


def es_directo(info):
    """También uno que todavía no ha empezado."""
    return (info or {}).get("live_status") in ("is_live", "is_upcoming")


def comprobar(partes, credenciales, info):
    """Lanza Fallo si no se puede bajar así. Devuelve True si hay que pedir permiso: un directo con cookies o claves."""
    fuera, identidad = ffmpeg_sin_red(partes), con_identidad(partes, credenciales)
    if (fuera or identidad) and _pide_ffmpeg(partes):
        raise Fallo(_("Con cookies, claves o este proxy no se pueden usar «--download-sections» ni ffmpeg para descargar. "
                      "Los tramos se eligen en la página «Cortes»."))
    ajenos = [e for e in externos(partes) if e.lower() != "ffmpeg"]
    if ajenos and (fuera or identidad or proxy_con_clave(partes)):
        raise Fallo(_("Con cookies, claves o este proxy solo puede descargar yt-dlp. Quita el otro programa en la página «Avanzado»."))
    if hay_proxy(partes) and any(a.rpartition("/")[2] not in ("aria2c", "curl", "wget") for a in ajenos):
        raise Fallo(_("Ese programa de descarga no usa el proxy. Elige otro en la página «Avanzado»."))
    if not es_directo(info):
        return False
    if fuera:
        raise Fallo(_("Los directos solo se pueden grabar sin proxy o con uno HTTP, "
                      "y sin dirección IP propia en la página «Red»."))
    return identidad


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
    if aj["cortes"] == "entero" or aj["que_se_guarda"] == "aparte":
        return []
    if video and "entries" in video:
        raise Fallo(_("Los capítulos y los tramos sueltos son para un solo vídeo, no para una lista."))
    if es_directo(video):
        raise Fallo(_("De un directo no se pueden bajar capítulos ni tramos sueltos."))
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
    if trozos:      # se baja entero y lo parte cortes.py: los tiempos son los del vídeo sin tocar
        return []
    g = []
    textos = [t.strip() for t in aj["quitar_capitulos"].split(",") if t.strip()]
    if textos:
        g.append([a for t in textos for a in ("--remove-chapters", "(?i)" + re.escape(t))])
    if aj["partir_capitulos"]:
        g.append(["--split-chapters", "-o", "chapter:" + con_sufijo(plantilla(aj), CAPITULO)])
    quitar = marcar = False
    if aj["sponsorblock"]:
        marcar, quitar = ([c for c in config.SB_CORTABLES + config.SB_SOLO_MARCAR if aj["sb_" + c] == que]
                          for que in ("marcar", "quitar"))
        linea = (["--sponsorblock-mark", ",".join(marcar)] if marcar else []) + (
            ["--sponsorblock-remove", ",".join(quitar)] if quitar else [])
        direccion = aj["sb_servidor"].strip()
        if linea and direccion:
            suyo = servidor(direccion)
            if not suyo or not (direccion.lower().startswith("https://") or suyo in ("localhost", "127.0.0.1", "::1")):
                raise Fallo(_("El servidor de SponsorBlock tiene que empezar por https://. Cámbialo en su página."))
            linea += ["--sponsorblock-api", direccion]
        if marcar and aj["titulo_marcas"].strip():
            linea += ["--sponsorblock-chapter-title", _texto_o_plantilla(aj["titulo_marcas"].strip())]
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
CON_CALIDAD = ("mp3", "aac", "m4a", "opus", "vorbis")      # los demás no pierden calidad al convertir
SIN_CARATULA = ("webm", "wav")      # yt-dlp da error si se le pide


def contenedor(aj):
    """Con varias pistas, siempre MKV: en los demás no caben todas."""
    return "mkv" if aj["pistas"] != "una" else aj["contenedor"]


def _pistas(aj, formato):
    """Qué se baja (-f), si hay varias pistas o un formato elegido en la tabla."""
    codigo = formato["id"] if formato else "bv*"
    if aj["tipo"] == "video" and not (formato and formato["tipo"] == "audio"):
        if aj["pistas"] == "audios":
            final = f"{codigo}+ba/{codigo}" + ("" if formato else "/b")
            return ["-f", f"{codigo}+mergeall[vcodec=none]/{final}", "--audio-multistreams"]
        if aj["pistas"] == "todas" and not formato:
            return ["-f", "mergeall", "--video-multistreams", "--audio-multistreams"]
    if not formato:
        return []
    return ["-f", f"{codigo}+ba/{codigo}" if formato["tipo"] == "video" else codigo]


def _video(aj, formato):
    tipo = contenedor(aj)
    recodificar = aj["recodificar"] and tipo != "mkv"
    orden = ["res:" + aj["resolucion"]] if aj["resolucion"] else []
    if aj["codec"]:
        orden = orden or ["res"]
        orden.append("vcodec:" + aj["codec"] + (",acodec:aac" if aj["codec"] == "h264" else ""))
    if tipo in ("webm", "mov") or recodificar:
        orden = orden or ["res"]
        orden.append(PREFERIDAS[tipo])
    escrito = aj["orden_formatos"].replace(" ", "").strip(",")
    if escrito:
        if not re.fullmatch(r"[+\w][\w+:~.,-]*", escrito, re.ASCII):
            raise revisa(_("Orden de preferencia"), _("Formato"))
        orden.insert(0, escrito)
    forzar = ["--format-sort-force"] if aj["orden_forzado"] and escrito else []
    g = [["-S", ",".join(orden), *forzar]] if orden and not formato else []
    if recodificar:     # si no caben, se unen en MKV y se convierte ese
        return [*g, ["--merge-output-format", tipo + "/mkv", "--recode-video", tipo]]
    return [*g, ["--merge-output-format", tipo, "--remux-video", tipo]]


# ----- metadatos -----
METADATOS = ("title", "artist", "album", "genre", "date", "comment")


def _texto_o_plantilla(texto):
    """Lo escrito, que puede llevar campos como «%(uploader)s». Los demás «%» son solo eso."""
    return re.sub(r"%(?!\()", "%%", texto)


def metadatos(aj):
    g = []
    if aj["cambia_busca"]:
        # También cambia el nombre del archivo.
        g.append(["--replace-in-metadata", aj["cambia_en"], re.escape(aj["cambia_busca"]), aj["cambia_por"].replace("\\", r"\\")])
    if not aj["datos"]:
        return g
    if aj["artista_en_titulo"]:
        g.append(["--parse-metadata", "title:%(artist)s - %(title)s"])
    for campo in METADATOS:
        texto = aj["meta_" + campo].strip()
        if texto:
            # Una palabra suelta sería para yt-dlp el nombre de un campo.
            texto = f"%(perseida|{texto})s" if re.fullmatch(r"[A-Za-z_]+", texto) else _texto_o_plantilla(texto).replace(":", r"\:")
            g.append(["--parse-metadata", f"{texto}:(?s)(?P<meta_{campo}>.+)"])
    return g


# ----- listas -----
def al_reves(texto):
    """«1:3,5» del último al primero: «5,3:1:-1»."""
    salida = []
    for trozo in reversed((texto or ":").replace(" ", "").split(",")):
        m = re.fullmatch(r"(\d*)([:-]?)(\d*)", trozo, re.ASCII)
        if not m or not trozo:
            raise Fallo(_("Para bajar la lista al revés, elige los vídeos con números y tramos, como 1:5,8."))
        inicio, tramo, fin = m.groups()
        salida.append(f"{fin}:{inicio}:-1" if tramo else inicio)
    return ",".join(salida)


def _lista(aj):
    g = [["--yes-playlist" if aj["lista"] == "si" else "--no-playlist"]]
    elementos = aj["elementos_lista"].replace(" ", "")
    if aj["orden_lista"] == "reves":
        elementos = al_reves(elementos)
    if elementos:
        g.append(["-I", elementos])
    if aj["orden_lista"] == "azar":
        g.append(["--playlist-random"])
    elif not aj["orden_lista"] and aj["lista_sin_esperar"]:     # yt-dlp no la puede reordenar sin tenerla entera
        g.append(["--lazy-playlist"])
    fallos = aj["fallos_lista"].strip()
    if fallos:
        if not re.fullmatch(r"[1-9]\d*", fallos, re.ASCII):
            raise revisa(_("Dejar la lista tras estos fallos"), _("Listas"))
        g.append(["--abort-on-error"] if fallos == "1" else ["--skip-playlist-after-errors", fallos])
    return g


def _se_une(aj, info):
    """Los vídeos por partes que da así la web se unen siempre."""
    return aj["unir_lista"] or (info or {}).get("_type") == "multi_video"


# ----- lo que se guarda al lado -----
def _aparte(aj):
    g = []
    if aj["miniatura_aparte"]:
        g.append(["--write-all-thumbnails" if aj["miniaturas_todas"] else "--write-thumbnail",
                  "--convert-thumbnails", aj["miniatura_formato"]])
    if aj["descripcion_aparte"]:
        g.append(["--write-description"])
    if aj["datos_aparte"] or aj["comentarios"]:
        g.append(["--write-info-json", *(["--write-comments"] if aj["comentarios"] else [])])
    if aj["enlace_aparte"]:
        g.append(["--write-link"])
    return g


# ----- avanzado -----
def _avanzado(aj):
    g = []

    def texto(clave, forma, nombre):
        valor = aj[clave].strip()
        if valor and not re.fullmatch(forma, valor):
            raise revisa(nombre, _("Avanzado"))
        return valor

    if aj["descargador"]:
        suyas = aj["descargador_args"].strip()
        g.append(["--downloader", aj["descargador"], *(["--downloader-args", f"{aj['descargador']}:{suyas}"] if suyas else [])])
    ffmpeg = texto("ffmpeg_args", r"[\w+]+:.+", _("Opciones para ffmpeg"))
    if ffmpeg:
        g.append(["--postprocessor-args", ffmpeg])
    compatibilidad = texto("compatibilidad", r"[\w, -]+", _("Compatibilidad")).replace(" ", "")
    if compatibilidad:
        g.append(["--compat-options", compatibilidad])
    extractores = texto("extractores", r"[^\s-]\S*|-\w\S*", _("Extractores"))
    if extractores:
        g.append([f"--use-extractors={extractores}"])
    if aj["reparar"]:
        g.append(["--fixup", aj["reparar"]])
    for clave, opcion in (("sin_mpd_dinamico", "--ignore-dynamic-mpd"), ("hls_partir", "--hls-split-discontinuity"),
                          ("hls_seguro", "--hls-use-mpegts"), ("intermedios", "--keep-video"), ("js_remoto", "--remote-components=ejs:github")):
        if aj[clave]:
            g.append([opcion])
    return g


INFORME = {"no": [], "si": ["--verbose"], "todo": ["--verbose", "--print-traffic"]}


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
    aparte = aj["que_se_guarda"] == "aparte"
    if _pistas(aj, formato):
        g.append(_pistas(aj, formato))
    if aj["libres"]:
        g.append(["--prefer-free-formats"])
    if aj["comprobar_formatos"]:
        g.append(["--check-formats"])
    if video:
        g += _video(aj, formato)
    else:
        calidad = ["--audio-quality", aj["calidad_audio"]] if (
            aj["calidad_audio"] and aj["audio"] in CON_CALIDAD) else []
        g.append(["-x", "--audio-format", aj["audio"], *calidad])
        if aj["audio"] == "alac":       # yt-dlp 2026.12.12 lo pide mal y saldría AAC
            g.append(["--postprocessor-args", "ExtractAudio:-acodec alac"])

    idiomas = ",".join(p.strip() for p in aj["idiomas_subtitulos"].split(",") if p.strip())
    if video and aj["subtitulos"] and idiomas:
        g.append(["--write-subs", "--sub-langs", idiomas])
        if aj["subtitulos_automaticos"]:
            g.append(["--write-auto-subs"])
        if aj["subtitulos_web"]:
            g.append(["--sub-format", aj["subtitulos_web"] + "/best"])
        pausa = aj["pausa_subtitulos"].strip().replace(",", ".")
        if pausa:
            if not re.fullmatch(NUMERO, pausa, re.ASCII):
                raise revisa(_("Pausa entre subtítulos"), _("Subtítulos"))
            g.append(["--sleep-subtitles", pausa])
        if aj["subtitulos_dentro"] != "no" and not aparte:
            g.append(["--embed-subs", *(["--convert-subs", "vtt"] if contenedor(aj) == "webm" else []),
                      *(["--compat-options", "no-keep-subs"] if aj["subtitulos_dentro"] == "si" else [])])
        elif aj["subtitulos_formato"]:
            g.append(["--convert-subs", aj["subtitulos_formato"]])

    g += _lista(aj)
    une = _se_une(aj, info)
    if not info or "entries" in info:
        g.append(["--concat-playlist", "always" if une else "never"])
    # Un trozo no es el vídeo: el entero se tiene que poder bajar después. Y para unirlos hacen falta todos.
    recordar = aj["no_repetir"] and not trozos and not une and not aparte
    if recordar:
        g.append(["--download-archive", str(registro)])

    g.append(["-P", str(carpeta)])
    g.append(["-o", plantilla(aj)])
    if aj["si_falta"]:
        g.append(["--output-na-placeholder=" + aj["si_falta"]])
    for clave, opcion in (("nombre_simple", "--restrict-filenames"), ("nombre_windows", "--windows-filenames"),
                          ("fecha_web", "--mtime"), ("atributos", "--xattrs")):
        if aj[clave]:
            g.append([opcion])
    if aj["miniatura"] and (contenedor(aj) if video else aj["audio"]) not in SIN_CARATULA:
        g.append(["--embed-thumbnail"])
    fuera = _aparte(aj)
    g += fuera
    if aparte:
        if not fuera and "--write-subs" not in [a for li in g for a in li]:
            raise Fallo(_("Elige qué se guarda junto al vídeo en la página «Archivos», o los subtítulos."))
        g.append(["--skip-download"])
    g += metadatos(aj)
    if aj["datos"]:
        g.append(["--embed-metadata"])
    if aj["datos_mkv"] and video and contenedor(aj) == "mkv":
        g.append(["--embed-info-json"])
    # Sin decirlo, --embed-metadata los incluye. Los de un tramo tendrían los tiempos del vídeo entero.
    g.append(["--embed-chapters" if not trozos and (aj["capitulos"] or _marca_sponsorblock(aj))
              else "--no-embed-chapters"])
    g += _cortes(aj, trozos)

    if recordar and aj["parar_en_repetido"]:
        g.append(["--break-on-existing"])
    maximo = aj["maximo_videos"].strip()
    if maximo:
        if not re.fullmatch(r"[1-9]\d*", maximo, re.ASCII):
            raise Fallo(_("Revisa «{campo}» en la página «Filtros».").format(campo=_("Bajar como mucho")))
        g.append(["--max-downloads", maximo])
    if aj["directo_principio"]:
        g.append(["--live-from-start"])
    if aj["directo_esperar"] and (info or {}).get("live_status") == "is_upcoming":     # con otro vídeo no pararía nunca
        g.append(["--wait-for-video", "60"])

    escritas, (saltan, paran) = repartir(separar_adicionales(aj["adicionales"]))[0], filtros(aj)
    if saltan and any(_es(p, ("--match-filters", "--no-match-filters")) for p in escritas):
        escritas = con_filtro(escritas, saltan)
    elif saltan:
        g.append(con_filtro([], saltan))
    if paran:
        g.append([a for f in paran for a in ("--break-match-filters", f)])
    g += _avanzado(aj)
    if aj["vistos"]:
        g.append(["--mark-watched"])
    for opciones in (red(aj), paises(aj), webs(aj), cookies(aj), INFORME[aj["informe"]], escritas):
        if opciones:
            g.append(opciones)
    return g


def argumentos(aj, carpeta, registro, formato=None, info=None):
    return [a for linea in grupos(aj, carpeta, registro, formato, info) for a in linea]


def _para_ver(aj):
    """De «Avanzado», lo que cambia la respuesta de la web."""
    utiles = ("--use-extractors", "--compat-options", "--ignore-dynamic-mpd", "--hls-split-discontinuity", "--remote-components")
    return [a for li in _avanzado(aj) if li[0].startswith(utiles) for a in li]


# ----- buscar y varios enlaces -----
def busqueda(aj, palabras):
    """El enlace con el que yt-dlp busca esas palabras."""
    cuantos = aj["busca_cuantos"].strip()
    if not re.fullmatch(r"[1-9]\d{0,2}", cuantos, re.ASCII):
        raise revisa(_("Cuántos resultados"), _("Inicio"))
    return f"{aj['busca_en']}{cuantos}:{' '.join(palabras.split())}"


def enlaces(texto):
    """Los de un texto con uno por línea, sin repetir. Las que empiezan por «#», «;» o «]» son comentarios, como en yt-dlp."""
    lineas = (li.strip() for li in texto.splitlines())
    return list(dict.fromkeys(li for li in lineas if li and li[0] not in "#;]"))


def de_analisis(aj, enlace):
    """Las que influyen al analizar: si vale la lista entera, la red, las cuentas y las escritas a mano."""
    # Sin lo último, de un directo que no ha empezado solo se sabría que da error.
    return ["--yes-playlist" if aj["lista"] == "si" else "--no-playlist", *red(aj), *paises(aj), *webs(aj), *cookies(aj),
            *(["--ignore-no-formats-error"] if aj["directo_esperar"] else []), *_para_ver(aj),
            *_para_analizar(repartir(separar_adicionales(aj["adicionales"]))[0]), *credenciales(aj, enlace)]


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
    secretas = credenciales(aj, enlace)
    if lleva_cabeceras(secretas) and any(usa_sponsorblock(li) for li in lineas):
        lineas.append(["--no-sponsorblock"])
    lineas = [_webs(_proxys(li, _tapar_proxy), lambda t: t.partition("=")[0] + "=" + OCULTO) for li in lineas]
    if secretas:
        lineas.append(_tapar_credenciales(secretas))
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
