# SPDX-License-Identifier: GPL-3.0-or-later
"""Cola de descargas: una en marcha y las demás en espera. Recuerda la lista al cerrar."""

import re
from pathlib import Path

from . import archivos, config, cortes, motor, opciones
from .i18n import _

ESPERA, CURSO, TERMINADA, ERROR, CANCELADA, OMITIDA = "espera", "curso", "terminada", "error", "cancelada", "omitida"
ACTIVAS = (ESPERA, CURSO)
MAXIMO = 200     # descargas acabadas que se recuerdan


class Descarga:
    """argumentos: los de opciones.argumentos(). credenciales: las de opciones.credenciales(), que no se guardan.
    tramos: los de opciones.tramos(); exacto: cortarlos en el punto justo.
    directo: el usuario ha dado permiso para grabarlo con sus cookies o claves."""
    GUARDADO = ("titulo", "enlace", "argumentos", "resumen", "estado", "archivos", "mensaje", "detalle", "trabajo",
                "tramos", "exacto", "directo", "separa_listas")

    def __init__(self, titulo, enlace, argumentos, resumen, credenciales=(), tramos=(), exacto=False, directo=False,
                 separa_listas=False):
        self.separa_listas = separa_listas      # sin analizar: si resulta ser una lista, va a su carpeta
        self.tramos, self.exacto, self.directo = [tuple(t) for t in tramos], exacto, directo
        self.titulo, self.enlace, self.argumentos, self.resumen = titulo, enlace, argumentos, resumen
        self.credenciales = list(credenciales)
        self.recuperada = False     # viene del disco, así que ha perdido sus credenciales
        self.trabajo = archivos.nueva()
        self.estado = ESPERA
        self.archivos = []
        self.mensaje = self.detalle = ""
        self.reiniciar()

    def reiniciar(self):
        self.fraccion = None        # None: no se sabe cuánto falta
        self.velocidad = self.quedan = None
        self.fase = _("Esperando a que empiece") if "--wait-for-video" in self.argumentos else _("Preparando")
        self.en_directo = False     # se está grabando: se puede parar y guardar
        self.entero = None          # el vídeo del que se sacan los tramos
        self.informe = ""           # el detallado de yt-dlp, si se ha pedido. No se guarda
        self.dentro = ""            # esa carpeta
        self.sin_mover = ""         # el error al llevar un archivo a su carpeta
        self.parte = ""             # «2 de 12: título», en las listas

    def a_json(self):
        d = {k: getattr(self, k) for k in self.GUARDADO}
        d["argumentos"] = opciones.sin_secretos(self.argumentos)
        d["detalle"] = self.tapado(self.detalle)
        return d

    def tapado(self, texto):
        """El texto sin las contraseñas de esta descarga ni las cabeceras con las que la web la reconoce."""
        return opciones.tapar_informe(texto, self._secretos)

    @property
    def _secretos(self):
        salida = opciones.valores_secretos(self.argumentos)
        for valor in self.credenciales:
            valor = valor.partition("=")[2] if valor.startswith("--") else valor
            salida += [valor, valor.partition(":")[2].strip()]
        return salida

    @property
    def une(self):
        """Si al acabar la lista se unen sus vídeos en uno."""
        return not self.tramos and opciones.une_lista(self.argumentos)

    @property
    def destino(self):
        """La carpeta elegida por el usuario, que está en los argumentos."""
        a = self.argumentos
        return Path(a[a.index("-P") + 1]) if "-P" in a[:-1] else None

    @property
    def carpeta(self):
        return self.destino / self.trabajo if self.destino else None

    @property
    def sin_red(self):
        """Si ffmpeg no puede conectarse en esta descarga."""
        return opciones.ffmpeg_sin_red(self.argumentos) or (
            not self.directo and opciones.con_identidad(self.argumentos, self.credenciales))

    @property
    def sin_sponsorblock(self):
        """Con cabeceras de identificación no se usa."""
        return opciones.lleva_cabeceras(self.credenciales) and opciones.usa_sponsorblock(self.argumentos)

    def para_ytdlp(self):
        """Los argumentos, con la carpeta de trabajo en lugar de la de destino."""
        a = list(self.argumentos)
        if self.destino:
            # Tantos niveles como carpetas puede llevar el nombre.
            niveles = max((v.count("/") for i, v in enumerate(a) if i and a[i - 1] in ("-o", "--output") or v.startswith(("-o", "--o"))),
                          default=0)
            a[a.index("-P") + 1] = str(self.carpeta) + "/.v-0" * niveles
            # Con --trim-filenames, yt-dlp recortaría también el nombre de la subcarpeta.
            if not opciones.recorta(a):
                for i in opciones.puestas(a):
                    clase, dos_puntos, nombre = a[i].rpartition("chapter:")
                    a[i] = clase + dos_puntos + archivos.SUBCARPETA + nombre
        if self.sin_red:
            a = opciones.con_filtro(a, [opciones.SIN_DIRECTOS])
        if self.sin_sponsorblock:
            a.append("--no-sponsorblock")
        if opciones.con_identidad(a, self.credenciales):    # puede llevar las de ahora, si se ha reabierto la aplicación
            a = opciones.sin_externos(a) + ["--no-embed-info-json"]
        elif opciones.proxy_con_clave(a):
            a = opciones.sin_externos(a)
        return a + self.credenciales

    def limpiar(self):
        """Borra lo que quedara a medias. Si hay algo entero que no se pudo mover, no borra nada."""
        if self.destino and not any(Path(a).is_relative_to(self.carpeta) and Path(a).exists() for a in self.archivos):
            archivos.borrar(self.carpeta, self.destino)

    @classmethod
    def de_json(cls, d):
        argumentos, tramos, exacto = _tramos_antiguos(_sin_seguimiento([str(a) for a in d["argumentos"]]))
        tramos = tramos or [(float(a), None if b is None else float(b)) for a, b in d.get("tramos") or []]
        x = cls(str(d["titulo"]), str(d["enlace"]), argumentos, str(d["resumen"]), (), tramos,
                exacto or d.get("exacto") is True, d.get("directo") is True, d.get("separa_listas") is True)
        x.recuperada = True
        if archivos.NOMBRE.fullmatch(str(d.get("trabajo"))):
            x.trabajo = d["trabajo"]
        x.archivos = [str(a) for a in d["archivos"]]
        x.estado, x.mensaje, x.detalle = d["estado"], str(d["mensaje"]), str(d["detalle"])
        if x.estado in ACTIVAS:     # la aplicación se cerró sin acabarla
            x.estado, x.mensaje = CANCELADA, _("Se quedó a medias al cerrar")
        elif x.estado not in (TERMINADA, ERROR, CANCELADA, OMITIDA):
            raise ValueError(x.estado)
        return x


def _sin_seguimiento(argumentos):
    """Las opciones sin las de seguimiento, que ahora van aparte."""
    salida = []
    for i, a in enumerate(argumentos):
        siguiente = argumentos[i + 1] if i + 1 < len(argumentos) else ""
        es = [any(m in t for m in ("download:UDP ", "postprocess:UDF ", "before_dl:UDV ", "after_move:UDR ")) for t in (a, siguiente)]
        if not es[0] and not (es[1] and a in ("--progress-template", "--print")):
            salida.append(a)
    return salida


def _tramos_antiguos(argumentos):
    """Las descargas que guardó la 0.3 llevaban los tramos entre las opciones. (argumentos, tramos, exacto)."""
    forma = re.compile(r"\*(\d+\.\d{3})-(inf|\d+\.\d{3})")
    salida, tramos, i = [], [], 0
    while i < len(argumentos):
        m = argumentos[i] == "--download-sections" and i + 1 < len(argumentos) and forma.fullmatch(argumentos[i + 1])
        if m:
            tramos.append((float(m[1]), None if m[2] == "inf" else float(m[2])))
            i += 2
        else:
            salida.append(argumentos[i])
            i += 1
    if not tramos:
        return argumentos, [], False
    exacto = "--force-keyframes-at-cuts" in salida
    return [a.replace(opciones.TRAMO, "") for a in salida if a != "--force-keyframes-at-cuts"], tramos, exacto


class Cola:
    """credenciales(enlace): las que hay ahora para ese enlace, para reintentar las descargas recuperadas.
    al_cambiar(descarga): ha cambiado esa descarga. al_cambiar(None): ha cambiado la lista."""

    def __init__(self, despachar, al_cambiar, ruta=None, credenciales=lambda _enlace: []):
        self._credenciales = credenciales
        self._despachar, self._al_cambiar = despachar, al_cambiar
        self.ruta = ruta or config.carpeta_datos() / "descargas.json"
        self.lista = []
        self._proceso = None
        for d in config.leer_json(self.ruta).get("descargas") or []:
            try:
                self.lista.append(Descarga.de_json(d))
            except (KeyError, TypeError, ValueError):
                continue
        if self.lista:
            self.guardar()

    def cuenta(self, *estados):
        return sum(d.estado in estados for d in self.lista)

    @property
    def en_curso(self):
        return next((d for d in self.lista if d.estado == CURSO), None)

    def guardar(self):
        acabadas = [d for d in self.lista if d.estado not in ACTIVAS]
        for d in acabadas[:-MAXIMO]:
            self.lista.remove(d)
            d.limpiar()
        try:
            config.guardar_json(self.ruta, {"descargas": [d.a_json() for d in self.lista]})
        except (OSError, ValueError):
            pass        # se pierde el historial, no la descarga

    def _cambia_lista(self):
        self.guardar()
        self._al_cambiar(None)

    # ----- órdenes del usuario -----
    def anadir(self, descarga):
        self.lista.append(descarga)
        self._cambia_lista()
        self._siguiente()

    def cancelar(self, d):
        if d.estado == ESPERA:
            d.estado, d.mensaje = CANCELADA, _("Cancelada antes de empezar")
            self._cambia_lista()
        elif d.estado == CURSO and self._proceso:
            d.fase = _("Cancelando")
            if d.en_directo:        # si se lo pide por las buenas, yt-dlp guarda lo grabado
                self._proceso.matar()
            else:
                self._proceso.cancelar()
            self._al_cambiar(d)

    def parar(self, d):
        """Deja de grabar un directo y guarda lo que haya."""
        if d.estado == CURSO and isinstance(self._proceso, motor.Proceso) and not self._proceso.cancelado:
            d.fase = _("Parando")
            self._proceso.parar()
            self._al_cambiar(d)

    def reintentar(self, d):
        if d.estado in ACTIVAS:
            return
        if d.estado == OMITIDA:     # la ha pedido otra vez a propósito
            d.argumentos = ["--no-download-archive" if a == "--download-archive" else a
                            for i, a in enumerate(d.argumentos)
                            if i == 0 or d.argumentos[i - 1] != "--download-archive"]
        if d.recuperada:            # si falta algo, lanza opciones.Fallo y se queda como estaba
            d.credenciales = list(self._credenciales(d.enlace))
            d.recuperada = False
        self.lista.remove(d)
        d.estado, d.mensaje, d.detalle, d.archivos = ESPERA, "", "", []
        d.reiniciar()
        self.anadir(d)

    def vaciar(self):
        for d in self.lista:
            if d.estado not in ACTIVAS:
                d.limpiar()
        self.lista = [d for d in self.lista if d.estado in ACTIVAS]
        self._cambia_lista()

    def cerrar(self):
        """Al salir: para la descarga en marcha. Lo bajado se aprovecha al reintentar."""
        if self._proceso:
            self._proceso.matar()
        self.guardar()

    # ----- ejecución -----
    def _siguiente(self):
        if self._proceso or self.en_curso:
            return
        d = next((x for x in self.lista if x.estado == ESPERA), None)
        if d is None:
            return
        d.estado = CURSO
        try:
            if d.destino:
                archivos.crear(d.carpeta, d.destino)
            self._proceso = motor.descargar(d.para_ytdlp(), d.enlace, self._despachar,
                                            lambda c, x: self._dato(d, c, x), lambda c, e: self._bajada(d, c, e), d.sin_red)
        except OSError as e:
            d.estado, d.mensaje, d.detalle = ERROR, _("No se ha podido empezar la descarga"), str(e)
            self._cambia_lista()
            self._siguiente()
            return
        self._cambia_lista()

    def _entregar(self, d, ruta):
        if not d.destino:
            return ruta
        try:
            return archivos.entregar(ruta, d.carpeta, d.destino, d.dentro) or ruta
        except OSError as e:
            d.sin_mover = str(e)
            return ruta

    def _dato(self, d, clase, datos):
        if clase == motor.ARCHIVO and d.tramos:
            d.entero = datos
        elif clase == motor.ARCHIVO and d.une:      # yt-dlp los necesita donde están hasta unirlos
            pass
        elif clase == motor.ARCHIVO:    # aunque se esté cancelando: ese ya está entero
            ruta = self._entregar(d, datos)
            if ruta not in d.archivos:
                d.archivos.append(ruta)
        elif self._proceso.cancelado:
            return
        elif clase == motor.PROGRESO and d.en_directo:
            d.fraccion = d.velocidad = d.quedan = None
            d.fase = _("Parando") if self._proceso.parado else _("Grabando el directo")
        elif clase == motor.PROGRESO:
            p = datos.get("p") or {}
            total = p.get("total_bytes") or p.get("total_bytes_estimate")
            d.fraccion = min(1, (p.get("downloaded_bytes") or 0) / total) if total else None
            d.velocidad, d.quedan = p.get("speed"), p.get("eta")
            d.fase = _("Bajando el audio") if (datos.get("i") or {}).get("vcodec") == "none" else _("Bajando el vídeo")
        elif clase == motor.PROCESO:
            if datos.get("status") != "started":
                return
            d.fraccion = d.velocidad = d.quedan = None
            d.fase = {"Merger": _("Uniendo vídeo y audio"), "ExtractAudio": _("Convirtiendo el audio"),
                      "VideoConvertor": _("Convirtiendo el vídeo"), "Concat": _("Uniendo la lista"), "ModifyChapters": _("Quitando fragmentos"),
                      "SplitChapters": _("Separando los capítulos")}.get(
                datos.get("postprocessor"), _("Preparando el archivo"))
        elif clase == motor.VIDEO:
            d.en_directo = datos.get("is_live") is True
            if d.en_directo:        # ffmpeg no cuenta por dónde va
                d.fase = _("Grabando el directo")
            if d.separa_listas and isinstance(datos.get("playlist_title"), str):
                d.dentro = archivos.carpeta_de_lista(motor.texto_limpio(datos["playlist_title"]))
            if datos.get("playlist_autonumber"):
                d.parte = _("{n} de {total}: {titulo}").format(
                    n=datos["playlist_autonumber"], total=datos.get("n_entries") or "?", titulo=motor.texto_limpio(datos.get("title") or ""))
        self._al_cambiar(d)

    def _bajada(self, d, codigo, errores):
        """yt-dlp ha acabado. Falta sacar los tramos, si los hay, o arreglar un directo que se ha parado."""
        p = self._proceso
        if codigo == 101 and not any(li.startswith("ERROR") for li in errores.splitlines()):
            codigo = 0              # ha parado por un filtro o por el máximo de vídeos
        directo, d.en_directo = d.en_directo, False
        preparar = None
        if not p.cancelado and p.parado and codigo and d.destino:
            preparar, d.fase = lambda: cortes.rescate(d.carpeta, d.argumentos), _("Guardando lo grabado")
        elif not p.cancelado and codigo == 0 and d.tramos and d.entero and d.destino:
            preparar, d.fase = lambda: cortes.ordenes(d.entero, d.tramos, d.exacto, d.carpeta), _("Cortando")
        if not preparar:
            self._fin(d, codigo, errores)
            if directo and d.estado == CANCELADA:
                d.mensaje = _("Cancelada, sin guardar lo grabado")
                self._cambia_lista()
            return
        d.fraccion = d.velocidad = d.quedan = None

        def avance(fraccion):
            d.fraccion = fraccion
            self._al_cambiar(d)

        def fin(codigo, fallos, hechos):
            if not codigo and not self._proceso.cancelado:
                for ruta in hechos:
                    d.archivos.append(self._entregar(d, ruta))
                if not hechos:
                    codigo, fallos = 1, fallos or errores or _("No ha salido ningún archivo")
            self._fin(d, codigo, fallos, True)
        self._proceso = cortes.Taller(preparar, self._despachar, avance, fin)
        self._al_cambiar(d)

    def _fin(self, d, codigo, errores, cortada=False):
        p, cancelado = self._proceso, self._proceso.cancelado
        self._proceso = None
        if isinstance(p, motor.Proceso):
            d.informe = d.tapado(p.informe)
        if d.destino and (codigo == 0 or d.une) and not cancelado and not cortada:
            try:
                d.archivos += archivos.recoger(d.carpeta, d.destino, d.dentro)
            except OSError as e:
                d.sin_mover = str(e)
        errores = d.tapado(errores)
        if d.titulo == d.enlace and len(d.archivos) == 1:       # se añadió sin analizar
            d.titulo = Path(d.archivos[0]).stem
        if d.sin_mover:             # lo descargado sigue en la carpeta de trabajo: no se borra
            d.estado, d.detalle = ERROR, d.sin_mover
            d.mensaje = _("No se ha podido mover el archivo desde {carpeta}").format(carpeta=d.carpeta)
        elif cancelado:
            d.estado, d.mensaje = CANCELADA, _("Cancelada. Al reintentar sigue por donde iba")
        elif d.archivos and motor.solo_falla_sponsorblock(errores):
            d.estado, d.detalle = TERMINADA, errores
            d.mensaje = _("SponsorBlock no ha respondido: se ha guardado sin cortes ni marcas")
        elif codigo == 0 and d.archivos:
            d.estado = TERMINADA
            if d.sin_sponsorblock:
                d.mensaje = _("sin SponsorBlock, porque lleva cabeceras con clave")
        elif codigo == 0 and opciones.informativa(d.argumentos):
            d.estado, d.mensaje = OMITIDA, _("No se ha bajado nada: una de tus opciones adicionales solo enseña datos")
            d.detalle = d.tapado(p.salida)[:20000] if isinstance(p, motor.Proceso) else ""
        elif codigo == 0 and d.sin_red:
            d.estado = OMITIDA
            d.mensaje = _("No se ha bajado nada: ya lo tenías, lo descartan tus filtros o es un directo, "
                          "que con tus claves o tu proxy no se graba sin analizarlo antes")
        elif codigo == 0:
            d.estado, d.mensaje = OMITIDA, _("No se ha bajado nada: ya lo habías descargado o lo descartan tus filtros")
        else:
            d.estado, d.mensaje, d.detalle = ERROR, motor.explicar(errores), errores
            if d.archivos:
                d.mensaje = _("Descargados: {n}. Alguno ha fallado: {error}").format(
                    n=len(d.archivos), error=d.mensaje)
        if d.estado in (TERMINADA, OMITIDA):
            d.limpiar()
        self._cambia_lista()
        self._siguiente()

    @staticmethod
    def archivo_existente(d):
        return next((a for a in reversed(d.archivos) if Path(a).exists()), None)
