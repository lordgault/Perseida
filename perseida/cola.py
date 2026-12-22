# SPDX-License-Identifier: GPL-3.0-or-later
"""Cola de descargas: una en marcha y las demás en espera. Recuerda la lista al cerrar."""

from pathlib import Path

from . import config, motor
from .i18n import _

ESPERA, CURSO, TERMINADA, ERROR, CANCELADA, OMITIDA = "espera", "curso", "terminada", "error", "cancelada", "omitida"
ACTIVAS = (ESPERA, CURSO)
MAXIMO = 200     # descargas acabadas que se recuerdan


class Descarga:
    GUARDADO = ("titulo", "enlace", "argumentos", "resumen", "estado", "archivos", "mensaje", "detalle")

    def __init__(self, titulo, enlace, argumentos, resumen):
        self.titulo, self.enlace, self.argumentos, self.resumen = titulo, enlace, argumentos, resumen
        self.estado = ESPERA
        self.archivos = []
        self.mensaje = self.detalle = ""
        self.reiniciar()

    def reiniciar(self):
        self.fraccion = None        # None: no se sabe cuánto falta
        self.velocidad = self.quedan = None
        self.fase = _("Preparando")
        self.parte = ""             # «2 de 12: título», en las listas

    def a_json(self):
        return {k: getattr(self, k) for k in self.GUARDADO}

    @classmethod
    def de_json(cls, d):
        x = cls(str(d["titulo"]), str(d["enlace"]), [str(a) for a in d["argumentos"]], str(d["resumen"]))
        x.archivos = [str(a) for a in d["archivos"]]
        x.estado, x.mensaje, x.detalle = d["estado"], str(d["mensaje"]), str(d["detalle"])
        if x.estado in ACTIVAS:     # la aplicación se cerró sin acabarla
            x.estado, x.mensaje = CANCELADA, _("Se quedó a medias al cerrar")
        elif x.estado not in (TERMINADA, ERROR, CANCELADA, OMITIDA):
            raise ValueError(x.estado)
        return x


class Cola:
    """al_cambiar(descarga): ha cambiado esa descarga. al_cambiar(None): ha cambiado la lista."""

    def __init__(self, despachar, al_cambiar, ruta=None):
        self._despachar, self._al_cambiar = despachar, al_cambiar
        self.ruta = ruta or config.carpeta_datos() / "descargas.json"
        self.lista = []
        self._proceso = None
        for d in config.leer_json(self.ruta).get("descargas") or []:
            try:
                self.lista.append(Descarga.de_json(d))
            except (KeyError, TypeError, ValueError):
                continue

    def cuenta(self, *estados):
        return sum(d.estado in estados for d in self.lista)

    @property
    def en_curso(self):
        return next((d for d in self.lista if d.estado == CURSO), None)

    def guardar(self):
        acabadas = [d for d in self.lista if d.estado not in ACTIVAS]
        for d in acabadas[:-MAXIMO]:
            self.lista.remove(d)
        try:
            config.guardar_json(self.ruta, {"descargas": [d.a_json() for d in self.lista]})
        except OSError:
            pass        # sin disco se pierde el historial, no la descarga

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
        self.lista.remove(d)
        d.estado, d.mensaje, d.detalle, d.archivos = ESPERA, "", "", []
        d.reiniciar()
        self.anadir(d)

    def vaciar(self):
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
            self._proceso = motor.Proceso([*d.argumentos, "--", d.enlace], self._despachar,
                                          lambda li: self._linea(d, li), lambda c, e: self._fin(d, c, e))
        except OSError as e:
            d.estado, d.mensaje, d.detalle = ERROR, _("No se ha podido abrir yt-dlp"), str(e)
            self._cambia_lista()
            self._siguiente()
            return
        self._cambia_lista()

    def _linea(self, d, linea):
        marca, datos = motor.interpretar(linea)
        if marca is None or self._proceso.cancelado:
            return
        if marca == motor.PROGRESO:
            p = datos.get("p") or {}
            total = p.get("total_bytes") or p.get("total_bytes_estimate")
            d.fraccion = min(1, (p.get("downloaded_bytes") or 0) / total) if total else None
            d.velocidad, d.quedan = p.get("speed"), p.get("eta")
            d.fase = _("Bajando el audio") if (datos.get("i") or {}).get("vcodec") == "none" else _("Bajando el vídeo")
        elif marca == motor.PROCESO:
            if datos.get("status") != "started":
                return
            d.fraccion = d.velocidad = d.quedan = None
            d.fase = {"Merger": _("Uniendo vídeo y audio"), "ExtractAudio": _("Convirtiendo el audio")}.get(
                datos.get("postprocessor"), _("Preparando el archivo"))
        elif marca == motor.VIDEO:
            if datos.get("playlist_autonumber"):
                d.parte = _("{n} de {total}: {titulo}").format(
                    n=datos["playlist_autonumber"], total=datos.get("n_entries") or "?", titulo=datos.get("title") or "")
        elif marca == motor.ARCHIVO:
            d.archivos.append(datos)
        self._al_cambiar(d)

    def _fin(self, d, codigo, errores):
        cancelado = self._proceso.cancelado
        self._proceso = None
        if cancelado:
            d.estado, d.mensaje = CANCELADA, _("Cancelada. Al reintentar sigue por donde iba")
        elif codigo == 0 and d.archivos:
            d.estado = TERMINADA
        elif codigo == 0:
            d.estado, d.mensaje = OMITIDA, _("No se ha bajado nada: ya lo habías descargado o lo descartan tus opciones")
        else:
            d.estado, d.mensaje, d.detalle = ERROR, motor.explicar(errores), errores
            if d.archivos:
                d.mensaje = _("Descargados: {n}. Alguno ha fallado: {error}").format(
                    n=len(d.archivos), error=d.mensaje)
        self._cambia_lista()
        self._siguiente()

    @staticmethod
    def archivo_existente(d):
        return next((a for a in reversed(d.archivos) if Path(a).exists()), None)
