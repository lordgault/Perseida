# SPDX-License-Identifier: GPL-3.0-or-later
"""Cola de descargas: una en marcha y las demás en espera. Recuerda la lista al cerrar."""

from pathlib import Path

from . import archivos, config, motor, opciones
from .i18n import _

ESPERA, CURSO, TERMINADA, ERROR, CANCELADA, OMITIDA = "espera", "curso", "terminada", "error", "cancelada", "omitida"
ACTIVAS = (ESPERA, CURSO)
MAXIMO = 200     # descargas acabadas que se recuerdan


class Descarga:
    """argumentos: los de opciones.argumentos(). credenciales: las de opciones.credenciales(), que no se guardan."""
    GUARDADO = ("titulo", "enlace", "argumentos", "resumen", "estado", "archivos", "mensaje", "detalle", "trabajo")

    def __init__(self, titulo, enlace, argumentos, resumen, credenciales=()):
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
        self.fase = _("Preparando")
        self.sin_mover = ""         # el error al llevar un archivo a su carpeta
        self.parte = ""             # «2 de 12: título», en las listas

    def a_json(self):
        d = {k: getattr(self, k) for k in self.GUARDADO}
        d["argumentos"] = opciones.sin_secretos(self.argumentos)
        d["detalle"] = self.tapado(self.detalle)
        return d

    def tapado(self, texto):
        """El texto sin las contraseñas de esta descarga, por si yt-dlp las repite."""
        for valor in self.credenciales:
            valor = valor.partition("=")[2] if valor.startswith("--") else valor
            for trozo in {valor, valor.partition(":")[2].strip()}:
                if len(trozo) > 3:
                    texto = texto.replace(trozo, opciones.OCULTO)
        return texto

    @property
    def destino(self):
        """La carpeta elegida por el usuario, que está en los argumentos."""
        a = self.argumentos
        return Path(a[a.index("-P") + 1]) if "-P" in a[:-1] else None

    @property
    def carpeta(self):
        return self.destino / self.trabajo if self.destino else None

    def para_ytdlp(self):
        """Los argumentos, con la carpeta de trabajo en lugar de la de destino."""
        a = list(self.argumentos)
        if self.destino:
            a[a.index("-P") + 1] = str(self.carpeta)
            for i, x in enumerate(a):
                if x in opciones.PROPIAS and a[i - 1] == "-o":
                    clase, dos_puntos, nombre = x.rpartition("chapter:")
                    a[i] = clase + dos_puntos + archivos.SUBCARPETA + nombre
        return a + self.credenciales

    def limpiar(self):
        """Borra lo que quedara a medias. Si hay algo entero que no se pudo mover, no borra nada."""
        if self.destino and not any(Path(a).is_relative_to(self.carpeta) and Path(a).exists() for a in self.archivos):
            archivos.borrar(self.carpeta, self.destino)

    @classmethod
    def de_json(cls, d):
        x = cls(str(d["titulo"]), str(d["enlace"]), _sin_seguimiento([str(a) for a in d["argumentos"]]), str(d["resumen"]))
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
            self._proceso.cancelar()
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
                                            lambda c, x: self._dato(d, c, x), lambda c, e: self._fin(d, c, e))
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
            return archivos.entregar(ruta, d.carpeta, d.destino) or ruta
        except OSError as e:
            d.sin_mover = str(e)
            return ruta

    def _dato(self, d, clase, datos):
        if clase == motor.ARCHIVO:      # aunque se esté cancelando: ese ya está entero
            ruta = self._entregar(d, datos)
            if ruta not in d.archivos:
                d.archivos.append(ruta)
        elif self._proceso.cancelado:
            return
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
                      "VideoConvertor": _("Convirtiendo el vídeo"), "ModifyChapters": _("Quitando fragmentos"),
                      "SplitChapters": _("Separando los capítulos")}.get(
                datos.get("postprocessor"), _("Preparando el archivo"))
        elif clase == motor.VIDEO:
            if datos.get("playlist_autonumber"):
                d.parte = _("{n} de {total}: {titulo}").format(
                    n=datos["playlist_autonumber"], total=datos.get("n_entries") or "?", titulo=motor.texto_limpio(datos.get("title") or ""))
        self._al_cambiar(d)

    def _fin(self, d, codigo, errores):
        cancelado = self._proceso.cancelado
        self._proceso = None
        if d.destino and codigo == 0 and not cancelado:
            try:
                d.archivos += archivos.recoger(d.carpeta, d.destino)
            except OSError as e:
                d.sin_mover = str(e)
        errores = d.tapado(errores)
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
        elif codigo == 0:
            d.estado, d.mensaje = OMITIDA, _("No se ha bajado nada: ya lo habías descargado o lo descartan tus opciones")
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
