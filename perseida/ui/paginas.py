# SPDX-License-Identifier: GPL-3.0-or-later
"""Las páginas de la ventana."""

from gi.repository import Adw, GLib, Gtk, Pango

from .. import cola as C, config, motor, opciones, versiones
from ..i18n import _
from . import widgets as W

TIPOS = [("video", _("Vídeo")), ("audio", _("Solo audio"))]
RESOLUCIONES = [("", _("La mejor")), ("2160", "4K"), ("1440", "1440p"), ("1080", "1080p"),
                ("720", "720p"), ("480", "480p")]


class Pagina:
    clave = icono = titulo = descripcion = ""

    def __init__(self, app):
        self.app = app
        self.aj = app.ajustes
        self.caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, margin_top=18,
                            margin_bottom=32, margin_start=18, margin_end=18)
        self.caja.append(W.cabecera(self.icono, self.titulo, self.descripcion))
        self.crear()
        self.limite = Adw.Clamp(child=self.caja)
        self.poner_ancho(W.ANCHO)
        self.widget = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=self.limite)

    def poner_ancho(self, ancho):
        self.limite.set_maximum_size(ancho)
        self.limite.set_tightening_threshold(ancho)

    def crear(self):
        raise NotImplementedError


class Inicio(Pagina):
    clave, icono = "inicio", "go-home-symbolic"
    titulo, descripcion = _("Inicio"), _("Pega un enlace y elige cómo quieres el archivo.")

    def crear(self):
        self.enlace = Adw.EntryRow(title=_("Enlace del vídeo o de la lista"))
        self.enlace.connect("changed", self._cambia)
        self.enlace.connect("entry-activated", lambda *_a: self.app.analizar())
        self.enlace.add_suffix(W.boton(_("Pegar"), self._pegar))
        self.analizar = W.boton(_("Analizar"), self._analizar_o_parar, "suggested-action")
        self.enlace.add_suffix(self.analizar)
        self.caja.append(W.grupo(filas=[self.enlace]))

        self.resultado = Gtk.Stack(vhomogeneous=False, visible=False)
        espera = Gtk.Box(spacing=12, css_classes=["card", "tile"])
        self.girando = Gtk.Spinner()
        espera.append(self.girando)
        espera.append(W.etiqueta(_("Analizando el enlace…")))
        self.resultado.add_named(espera, "espera")
        self.fallo = Gtk.Box(spacing=12, css_classes=["card", "tile"])
        self.fallo_texto = W.etiqueta("", "error", hexpand=True)
        self.fallo.append(self.fallo_texto)
        self.fallo_detalle = ""
        self.fallo.append(W.boton(_("Ver detalle"), lambda: self.app.detalle(self.fallo_texto.get_label(), self.fallo_detalle)))
        self.resultado.add_named(self.fallo, "fallo")
        self.resultado.add_named(self._crear_tarjeta(), "tarjeta")
        self.caja.append(self.resultado)

        resolucion = W.fila_desplegable(self.aj, "resolucion", _("Resolución máxima"), RESOLUCIONES)
        mas = Adw.ActionRow(title=_("Más opciones de formato"), activatable=True)
        mas.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        mas.connect("activated", lambda *_a: self.app.mostrar("formato"))
        self.caja.append(W.grupo(_("Cómo lo quieres"), _("Es lo mismo que se elige en «Formato»."), [
            W.fila_segmentos(self.aj, "tipo", _("Qué se descarga"), TIPOS), resolucion, mas]))
        self.app.solo_si("tipo", "video", resolucion)

        fichas = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=12,
                             row_spacing=12, min_children_per_line=2, max_children_per_line=4)
        self.fichas = [W.Ficha(rotulo, "0", nota) for rotulo, nota in (
            (_("En curso"), _("Descargando ahora")), (_("En espera"), _("En la cola")),
            (_("Terminadas"), _("En la lista")), (_("Con error"), _("Para reintentar")))]
        for ficha in self.fichas:
            fichas.append(Gtk.FlowBoxChild(child=ficha, focusable=False))
        self.caja.append(fichas)
        self.estado = W.Estado("software-update-available-symbolic")
        self.caja.append(self.estado)
        self._boton_analizar()

    def _crear_tarjeta(self):
        self.tarjeta = Gtk.Box(spacing=16, css_classes=["card", "tile"])
        self.imagen = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, height_request=135, css_classes=["miniatura"],
                                  overflow=Gtk.Overflow.HIDDEN)
        self.marco = Adw.Clamp(maximum_size=240, tightening_threshold=240, width_request=240, child=self.imagen,
                               valign=Gtk.Align.START, halign=Gtk.Align.START)
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        self.t_titulo = W.etiqueta("", "title-3", lines=3, ellipsize=Pango.EllipsizeMode.END)
        self.t_datos = W.etiqueta("", "dim-label")
        self.t_formato = W.etiqueta("", "valor")
        botones = Gtk.Box(spacing=10, margin_top=6)
        botones.append(W.boton(_("Descargar"), self.app.descargar, "suggested-action"))
        self.ver_mas = W.boton("", lambda: self.app.mostrar("listas" if self.app.lista else "formato"))
        botones.append(self.ver_mas)
        for w in (self.t_titulo, self.t_datos, self.t_formato, botones):
            textos.append(w)
        self.tarjeta.append(self.marco)
        self.tarjeta.append(textos)
        return self.tarjeta

    def _cambia(self, *_a):
        self.app.cambiar_enlace(self.enlace.get_text().strip())
        self._boton_analizar()

    def _boton_analizar(self):
        analizando = self.app.analisis is not None
        self.analizar.set_label(_("Parar") if analizando else _("Analizar"))
        self.analizar.set_sensitive(analizando or bool(self.app.enlace))

    def _pegar(self):
        self.enlace.get_clipboard().read_text_async(None, self._pegado)

    def _pegado(self, portapapeles, resultado):
        try:
            texto = portapapeles.read_text_finish(resultado)
        except GLib.Error:
            texto = None
        if texto and texto.strip():
            self.enlace.set_text(texto.strip().splitlines()[0])
        else:
            self.app.avisar(_("No hay ningún enlace copiado."))

    def _analizar_o_parar(self):
        if self.app.analisis:
            self.app.olvidar_analisis()
        else:
            self.app.analizar()

    # ----- lo llama la aplicación -----
    def ver(self, que):
        """que: None, «espera», «fallo» o «tarjeta»."""
        self.girando.set_spinning(que == "espera")
        self.resultado.set_visible(que is not None)
        if que:
            self.resultado.set_visible_child_name(que)
        self._boton_analizar()

    def ver_fallo(self, texto, detalle):
        self.fallo_texto.set_label(texto + ".")
        self.fallo_detalle = detalle
        self.ver("fallo")

    def ver_info(self, info):
        self.imagen.set_paintable(None)
        self.marco.set_visible(False)
        self.t_titulo.set_label(info.get("title") or self.app.enlace)
        autor = info.get("uploader") or info.get("channel")
        fecha = str(info.get("upload_date") or "")
        self.t_datos.set_label(" · ".join(str(x) for x in (
            autor, _("Lista de {n} vídeos").format(n=len(self.app.lista)) if self.app.lista else None,
            W.duracion(info["duration"]) if info.get("duration") else None,
            W.fecha(fecha) if len(fecha) == 8 else None) if x))
        self.t_datos.set_visible(bool(self.t_datos.get_label()))
        self.ver_mas.set_label(_("Elegir vídeos") if self.app.lista else _("Ver formatos"))
        self.ver("tarjeta")

    def ver_imagen(self, textura):
        self.imagen.set_paintable(textura)
        self.marco.set_visible(True)

    def ver_eleccion(self, texto):
        self.t_formato.set_label(texto)
        self.t_formato.set_visible(bool(texto))

    def contar(self, cola):
        cuentas = [cola.cuenta(e) for e in (C.CURSO, C.ESPERA, C.TERMINADA, C.ERROR)]
        for ficha, n, clase in zip(self.fichas, cuentas, (None, None, "good", "bad")):
            ficha.poner(str(n), clase if n else None)


class FilaDescarga(Gtk.Box):
    """Una descarga en la lista. Se rehace si cambia de estado; si no, solo se mueve la barra."""

    def __init__(self, app, d):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["card", "tile"])
        self.d, self.estado = d, d.estado
        arriba = Gtk.Box(spacing=10)
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER, spacing=2)
        textos.append(W.etiqueta(d.titulo, lines=2, ellipsize=Pango.EllipsizeMode.END))
        self.nota = W.etiqueta("", "caption", {C.TERMINADA: "success", C.ERROR: "error"}.get(d.estado, "dim-label"))
        textos.append(self.nota)
        arriba.append(textos)
        cola = app.cola
        self.parar = W.boton(_("Parar y guardar"), lambda: cola.parar(d), "suggested-action")
        self.parar.set_visible(False)
        if d.estado in C.ACTIVAS:
            arriba.append(self.parar)
            arriba.append(W.boton(_("Cancelar"), lambda: cola.cancelar(d)))
        else:
            if d.detalle:
                arriba.append(W.boton(_("Ver detalle"), lambda: app.detalle(d.mensaje, d.detalle)))
            if d.archivos:
                arriba.append(W.boton(_("Abrir carpeta"), lambda: app.abrir_carpeta(d)))
            if d.estado != C.TERMINADA:
                arriba.append(W.boton(_("Descargar otra vez") if d.estado == C.OMITIDA else _("Reintentar"),
                                      lambda: app.reintentar(d)))
        self.append(arriba)
        self.barra = Gtk.ProgressBar(visible=d.estado == C.CURSO)
        self.append(self.barra)
        self.actualizar()

    def actualizar(self):
        d = self.d
        self.parar.set_visible(d.estado == C.CURSO and d.en_directo)
        if d.estado == C.CURSO:
            if d.fraccion is None:
                self.barra.pulse()
            else:
                self.barra.set_fraction(d.fraccion)
            partes = [d.parte, d.fase, f"{d.fraccion * 100:.0f} %" if d.fraccion is not None else None,
                      W.tamano(d.velocidad) + "/s" if d.velocidad else None,
                      _("quedan {t}").format(t=W.duracion(d.quedan)) if d.quedan else None]
        elif d.estado == C.ESPERA:
            partes = [_("En espera"), d.resumen]
        elif d.estado == C.TERMINADA:
            partes = [_("Terminada"), d.mensaje, _("{n} archivos").format(n=len(d.archivos)) if len(d.archivos) > 1 else None, d.resumen]
        else:
            partes = [d.mensaje]
        self.nota.set_label(" · ".join(p for p in partes if p))


class Descargas(Pagina):
    clave, icono = "descargas", "folder-download-symbolic"
    titulo, descripcion = _("Descargas"), _("Lo que se está bajando y lo que ya ha terminado.")

    def crear(self):
        self.vacia = Adw.StatusPage(icon_name=self.icono, title=_("No hay descargas"), vexpand=True,
                                    description=_("Aquí aparecerán en el orden en que las añadas.\nSe bajan de una en una."))
        self.caja.append(self.vacia)
        self.zonas = []
        for titulo, nota in ((_("En curso y en espera"), _("Se descargan de una en una, en este orden.")),
                             (_("Acabadas"), _("Vaciar la lista no borra los archivos."))):
            filas = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            g = W.grupo(titulo, nota, [filas])
            self.caja.append(g)
            self.zonas.append((g, filas))
        self.zonas[1][0].set_header_suffix(W.boton(_("Vaciar la lista"), lambda: self.app.cola.vaciar()))
        self.filas = {}

    def rehacer(self, cola):
        activas = [d for d in cola.lista if d.estado in C.ACTIVAS]
        acabadas = [d for d in reversed(cola.lista) if d.estado not in C.ACTIVAS]
        antes, self.filas = self.filas, {}
        for (g, caja), descargas in zip(self.zonas, (activas, acabadas)):
            W.vaciar(caja)
            g.set_visible(bool(descargas))
            for d in descargas:
                fila = antes.get(d)
                if fila is None or fila.estado != d.estado:
                    fila = FilaDescarga(self.app, d)
                self.filas[d] = fila
                caja.append(fila)
        self.vacia.set_visible(not cola.lista)

    def actualizar(self, d):
        if d in self.filas:
            self.filas[d].actualizar()


class Formato(Pagina):
    clave, icono = "formato", "video-x-generic-symbolic"
    titulo, descripcion = _("Formato"), _("Calidad de la imagen y tipo de archivo.")

    def crear(self):
        self.caja.append(W.grupo(filas=[W.fila_segmentos(self.aj, "tipo", _("Qué se descarga"), TIPOS)]))
        recodificar = W.fila_interruptor(self.aj, "recodificar", _("Convertir si no cabe"),
                                         _("Si el vídeo no es compatible con ese tipo de archivo. Puede tardar mucho"))
        video = W.grupo(_("Vídeo"), _("Si no existe la calidad elegida, se baja la inmediatamente inferior."), [
            W.fila_desplegable(self.aj, "resolucion", _("Resolución máxima"), RESOLUCIONES),
            W.fila_segmentos(self.aj, "contenedor", _("Tipo de archivo"), [("mp4", "MP4"), ("mkv", "MKV"), ("webm", "WebM"), ("mov", "MOV")],
                             _("MKV admite cualquier vídeo")),
            recodificar])
        calidad = W.fila_desplegable(self.aj, "calidad_audio", _("Calidad"), [
            ("", _("Normal")), ("0", _("La mejor")), ("320K", "320 kbps"), ("256K", "256 kbps"), ("192K", "192 kbps"),
            ("128K", "128 kbps")], _("No puede mejorar la del original"))
        audio = W.grupo(_("Audio"), _("Se guarda el sonido sin la imagen."), [
            W.fila_desplegable(self.aj, "audio", _("Formato"), [
                ("mp3", "MP3"), ("aac", "AAC"), ("m4a", "M4A"), ("opus", "Opus"), ("flac", "FLAC"), ("wav", "WAV"),
                ("best", _("Original"))], _("«Original» no lo convierte y no pierde calidad")),
            calidad])
        self.app.solo_si("audio", opciones.CON_CALIDAD, calidad)
        for tipo, g in (("video", video), ("audio", audio)):
            self.caja.append(g)
            self.app.solo_si("tipo", tipo, g)
        self.tabla = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.formatos = W.grupo(_("Formatos de este vídeo"), _("Para elegir uno exacto en lugar de lo de arriba."), [self.tabla])
        self.formatos.set_visible(False)
        self.caja.append(self.formatos)

    def ver_formatos(self, formatos):
        self.tabla.remove_all()
        self.formatos.set_visible(bool(formatos))
        automatico = None
        for f in [None, *formatos]:
            marca = Gtk.CheckButton(valign=Gtk.Align.CENTER, group=automatico, active=f is None)
            automatico = automatico or marca
            if f is None:
                fila = Adw.ActionRow(title=_("Automático"), subtitle=_("Según lo elegido arriba"))
            else:
                tipo = {"video": _("solo imagen; se le añade el mejor audio"), "audio": _("solo audio")}.get(f["tipo"])
                fila = W.fila_dato(" · ".join(x for x in (f["imagen"], f["ext"], f["codec"]) if x) or f["id"],
                                   " · ".join(x for x in (_("Código {id}").format(id=f["id"]), tipo) if x))
                if f["bytes"]:
                    fila.add_suffix(Gtk.Label(label=W.tamano(f["bytes"]), css_classes=["value-label"]))
            fila.add_prefix(marca)
            fila.set_activatable_widget(marca)
            marca.connect("toggled", lambda m, f=f: self.app.elegir_formato(f) if m.get_active() else None)
            self.tabla.append(fila)
        self.automatico = automatico

    def poner_automatico(self):
        if self.formatos.get_visible():
            self.automatico.set_active(True)


class Cortes(Pagina):
    clave, icono = "cortes", "edit-cut-symbolic"
    titulo, descripcion = _("Cortes"), _("Baja solo una parte del vídeo o sepáralo por capítulos.")

    def crear(self):
        self.caja.append(W.grupo(_("Para el enlace actual"), _("Cada capítulo o tramo se guarda en su archivo."), [
            W.fila_segmentos(self.aj, "cortes", _("Qué se baja"), [
                ("entero", _("Entero")), ("capitulos", _("Capítulos")), ("tramos", _("Tramos"))])]))
        tramos = W.grupo(descripcion=_("Separa varios con comas. «10:00-» va hasta el final."), filas=[
            W.fila_texto(self.aj, "cortes_tramos", _("Tramos, por ejemplo: 1:20-3:45, 10:00-12:30"))])
        self.caja.append(tramos)
        self.app.solo_si("cortes", "tramos", tramos)
        self.tabla = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.sin_capitulos = W.etiqueta(_("No hay capítulos. Analiza en «Inicio» un vídeo que los tenga."), "dim-label")
        capitulos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        capitulos.append(self.sin_capitulos)
        capitulos.append(self.tabla)
        self.caja.append(capitulos)
        self.app.solo_si("cortes", "capitulos", capitulos)
        nota = W.etiqueta(_("Primero se baja el vídeo entero y después se corta en tu equipo: hace falta espacio para todo. "
                            "No se aplica SponsorBlock ni lo de «Con el vídeo entero»."), "caption", "dim-label")
        self.caja.append(nota)
        self.app.solo_si("cortes", ("capitulos", "tramos"), nota)
        entero = W.grupo(_("Con el vídeo entero"), _("Solo sirve si el vídeo tiene capítulos."), [
            W.fila_interruptor(self.aj, "partir_capitulos", _("Guardar además cada capítulo por separado")),
            W.fila_texto(self.aj, "quitar_capitulos", _("Quitar los capítulos que se llamen, por ejemplo: intro, sorteo"))])
        self.caja.append(entero)
        self.app.solo_si("cortes", "entero", entero, ocultar=False)
        self.caja.append(W.grupo(filas=[W.fila_interruptor(
            self.aj, "corte_exacto", _("Corte exacto"),
            _("Corta en el punto justo, también con SponsorBlock. Tarda más, porque convierte el vídeo"))]))
        self.ver_capitulos([])

    def ver_capitulos(self, capitulos):
        self.tabla.remove_all()
        self.tabla.set_visible(bool(capitulos))
        self.sin_capitulos.set_visible(not capitulos)
        elegidos = set()

        def marcado(marca, n):
            (elegidos.add if marca.get_active() else elegidos.discard)(n)
            self.aj["cortes_capitulos"] = ",".join(str(i) for i in sorted(elegidos))

        for n, c in enumerate(capitulos, 1):
            marca = Gtk.CheckButton(valign=Gtk.Align.CENTER)
            marca.connect("toggled", marcado, n)
            fila = W.fila_dato(f"{n}. {c.get('title') or ''}", W.duracion(c["start_time"]) + (
                " – " + W.duracion(c["end_time"]) if c["end_time"] is not None else ""), title_lines=2)
            fila.add_prefix(marca)
            fila.set_activatable_widget(marca)
            self.tabla.append(fila)


class SponsorBlock(Pagina):
    clave, icono = "sponsorblock", "media-skip-forward-symbolic"
    titulo, descripcion = "SponsorBlock", _("Quita o marca los patrocinios y otros fragmentos de los vídeos de YouTube.")

    TIPOS = {
        "sponsor": (_("Patrocinio"), _("Publicidad pagada")),
        "selfpromo": (_("Autopromoción"), _("Productos propios, donaciones y menciones sin pagar")),
        "interaction": (_("Recordatorios"), _("«Suscríbete», «dale a me gusta»…")),
        "intro": (_("Presentación"), _("Animación o pausa sin contenido")),
        "outro": (_("Despedida"), _("Créditos y tarjetas finales")),
        "preview": (_("Avance o resumen"), _("De este vídeo o de otros")),
        "hook": (_("Gancho o saludo"), _("Lo que se dice al empezar para que te quedes")),
        "filler": (_("Relleno"), _("Bromas y rodeos. Puede quitar mucho")),
        "music_offtopic": (_("Partes sin música"), _("Solo en vídeos musicales")),
        "poi_highlight": (_("Momento destacado"), _("Solo se puede marcar")),
        "chapter": (_("Capítulos de los voluntarios"), _("Solo se pueden marcar")),
    }

    def crear(self):
        self.caja.append(W.grupo(filas=[W.fila_interruptor(
            self.aj, "sponsorblock", _("Usar SponsorBlock"), _("Una base de datos hecha por voluntarios"))]))
        que = {"no": _("Dejar"), "marcar": _("Marcar"), "quitar": _("Quitar")}
        tipos = W.grupo(_("Qué se hace con cada fragmento"), _("«Marcar» lo añade como capítulo."), [
            W.fila_segmentos(self.aj, "sb_" + c, titulo, [(v, que[v]) for v in config.OPCIONES["sb_" + c]], nota)
            for c, (titulo, nota) in self.TIPOS.items()])
        servidor = W.grupo(_("Servidor"), filas=[
            W.fila_texto(self.aj, "sb_servidor", _("Dirección, con https://. Vacía, la oficial: https://sponsor.ajay.app"))])
        for g in (tipos, servidor):
            self.caja.append(g)
            self.app.solo_si("sponsorblock", True, g, ocultar=False)
        self.caja.append(W.etiqueta(
            _("El servidor recibe una parte de la huella del código del vídeo, no el código, y ve tu dirección de internet "
              "si no usas un proxy. No se usa en las descargas que llevan cabeceras con clave. Datos de SponsorBlock (sponsor.ajay.app), con licencia CC BY-NC-SA 4.0."),
            "caption", "dim-label"))


class Subtitulos(Pagina):
    clave, icono = "subtitulos", "media-view-subtitles-symbolic"
    titulo, descripcion = _("Subtítulos"), _("Idiomas y dónde se guardan.")

    def crear(self):
        formato = W.fila_desplegable(self.aj, "subtitulos_formato", _("Formato del archivo"), [
            ("", _("El que dé la web")), ("srt", "SRT"), ("vtt", "VTT"), ("ass", "ASS"), ("lrc", "LRC")])
        detalle = W.grupo(_("Cuáles y dónde"), filas=[
            W.fila_texto(self.aj, "idiomas_subtitulos", _("Idiomas, separados por comas (es,en)")),
            W.fila_interruptor(self.aj, "subtitulos_automaticos", _("Incluir los automáticos"),
                               _("Los que genera la web; suelen tener errores")),
            W.fila_segmentos(self.aj, "subtitulos_dentro", _("Dónde se guardan"),
                             [("si", _("En el vídeo")), ("no", _("Archivo aparte"))]),
            formato])
        self.app.solo_si("subtitulos_dentro", "no", formato)
        self.caja.append(W.grupo(filas=[W.fila_interruptor(self.aj, "subtitulos", _("Descargar subtítulos"),
                                                         _("Solo con vídeo; con «Solo audio» no se bajan"))]))
        self.caja.append(detalle)
        self.app.solo_si("subtitulos", True, detalle, ocultar=False)


class Listas(Pagina):
    clave, icono = "listas", "view-list-symbolic"
    titulo, descripcion = _("Listas"), _("Descarga varios vídeos de una vez.")

    def crear(self):
        self.caja.append(W.grupo(filas=[
            W.fila_segmentos(self.aj, "lista", _("Si el enlace es un vídeo de una lista"),
                             [("no", _("Solo el vídeo")), ("si", _("La lista entera"))]),
            W.fila_texto(self.aj, "elementos_lista", _("Qué vídeos: 1:5 o 1,3,8. Vacío, todos")),
            W.fila_interruptor(self.aj, "no_repetir", _("No repetir los ya descargados"),
                               _("Perseida recuerda lo que has bajado"))]))
        self.tabla = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.videos = W.grupo(" ", filas=[self.tabla])
        self.videos.set_visible(False)
        self.caja.append(self.videos)
        self.marcas = []
        self._marcando = False
        self.aj.al_cambiar(lambda k: self._leer_texto() if k == "elementos_lista" else None)

    VISIBLES = 300

    def ver_lista(self, titulo, videos):
        self.tabla.remove_all()
        self.marcas, self.total = [], len(videos)
        self.videos.set_visible(bool(videos))
        self.videos.set_title(GLib.markup_escape_text(titulo))
        self.videos.set_description(
            _("Se muestran los {n} primeros de {total}. Para los demás, usa el campo de arriba.").format(
                n=self.VISIBLES, total=self.total) if self.total > self.VISIBLES
            else _("{total} vídeos. Marca los que quieras.").format(total=self.total))
        for n, v in enumerate(videos[:self.VISIBLES], 1):
            marca = Gtk.CheckButton(valign=Gtk.Align.CENTER, active=True)
            marca.connect("toggled", self._marcada, n)
            fila = W.fila_dato(f"{n}. {v.get('title') or v.get('url') or ''}",
                               W.duracion(v["duration"]) if v.get("duration") else "", title_lines=2)
            fila.add_prefix(marca)
            fila.set_activatable_widget(marca)
            self.tabla.append(fila)
            self.marcas.append(marca)

    def _marcada(self, marca, n):
        if self._marcando:
            return
        elegidos = opciones.indices(self.aj["elementos_lista"], self.total) or set()
        (elegidos.add if marca.get_active() else elegidos.discard)(n)
        if not elegidos:        # vacío querría decir «todos»
            self._marcando = True
            marca.set_active(True)
            self._marcando = False
            self.app.avisar(_("Tiene que quedar al menos un vídeo."))
            return
        self._marcando = True
        self.aj["elementos_lista"] = opciones.texto_indices(elegidos, self.total)
        self._marcando = False

    def _leer_texto(self):
        if self._marcando or not self.marcas:
            return
        elegidos = opciones.indices(self.aj["elementos_lista"], self.total)
        if elegidos is None:    # a medio escribir, o una forma que solo entiende yt-dlp
            return
        self._marcando = True
        for n, marca in enumerate(self.marcas, 1):
            marca.set_active(n in elegidos)
        self._marcando = False


class Filtros(Pagina):
    clave, icono = "filtros", "edit-find-symbolic"
    titulo, descripcion = _("Filtros"), _("Baja solo los vídeos que cumplan todo lo que pongas. Útil en listas y canales.")

    def crear(self):
        def texto(clave, titulo):
            return W.fila_texto(self.aj, clave, titulo)

        self.caja.append(W.grupo(_("Título"), _("Da igual que esté en mayúsculas o minúsculas."), [
            texto("filtro_titulo", _("El título contiene")), texto("filtro_sin_titulo", _("El título no contiene"))]))
        self.caja.append(W.grupo(_("Fecha"), _("Por ejemplo: 31-12-2026."), [
            texto("filtro_desde", _("Publicado desde")), texto("filtro_hasta", _("Publicado hasta"))]))
        self.caja.append(W.grupo(_("Duración"), _("En minutos, o con dos puntos: 1:30:00."), [
            texto("filtro_dura_min", _("Duración mínima")), texto("filtro_dura_max", _("Duración máxima"))]))
        self.caja.append(W.grupo(_("Tamaño"), _("En MB, o con su letra: 500K, 1,5G. Suele ser aproximado."), [
            texto("filtro_pesa_min", _("Tamaño mínimo")), texto("filtro_pesa_max", _("Tamaño máximo"))]))
        self.caja.append(W.grupo(filas=[W.fila_segmentos(
            self.aj, "filtro_sin_dato", _("Si la web no da la fecha, la duración o el tamaño"),
            [("bajar", _("Bajarlo")), ("descartar", _("Descartarlo"))])]))
        self.caja.append(W.grupo(_("Edad"), _("Descarta los vídeos marcados para más edad. Muchas webs no lo indican."), [
            texto("filtro_edad", _("Edad de quien lo va a ver"))]))
        repetido = W.fila_interruptor(self.aj, "parar_en_repetido", _("Parar al llegar a uno que ya tienes"),
                                      _("Necesita «No repetir los ya descargados», en «Listas»"))
        self.app.solo_si("no_repetir", True, repetido, ocultar=False)
        self.caja.append(W.grupo(_("Cuándo parar"), filas=[
            texto("maximo_videos", _("Bajar como mucho, en vídeos")), repetido]))
        g = W.grupo(filas=[])
        g.set_header_suffix(W.boton(_("Quitar los filtros"), self._quitar))
        self.caja.append(g)

    def _quitar(self):
        for clave in opciones.DE_FILTROS:
            self.aj[clave] = config.INICIALES[clave]


class Directos(Pagina):
    clave, icono = "directos", "media-record-symbolic"
    titulo, descripcion = _("Directos"), _("Graba emisiones en directo. Se paran con «Parar y guardar», en «Descargas».")

    def crear(self):
        self.caja.append(W.grupo(filas=[
            W.fila_segmentos(self.aj, "directos", _("Si un vídeo es un directo"),
                             [("si", _("Grabarlo")), ("no", _("Descartarlo"))])]))
        g = W.grupo(_("Al grabar"), filas=[
            W.fila_interruptor(self.aj, "directo_principio", _("Desde el principio"),
                               _("Experimental. Solo en YouTube, Twitch, TVer, mellow-fan y WhoWatch")),
            W.fila_interruptor(self.aj, "directo_esperar", _("Esperar si aún no ha empezado"),
                               _("Vuelve a mirar cada minuto, o a la hora anunciada. La cola espera también"))])
        self.caja.append(g)
        self.app.solo_si("directos", "si", g, ocultar=False)
        self.caja.append(W.etiqueta(
            _("Los directos los graba ffmpeg. Si llevan tus cookies o claves, quien use este mismo equipo podría verlas "
              "mientras se graba: Perseida te pregunta antes. No se pueden grabar con un proxy que no sea HTTP."),
            "caption", "dim-label"))


class Webs(Pagina):
    clave, icono = "webs", "web-browser-symbolic"
    titulo, descripcion = _("Opciones por web"), _("Ajustes que solo entiende una web. Déjalos como están si todo va bien.")

    def crear(self):
        self.caja.append(W.grupo("YouTube", filas=[
            W.fila_texto(self.aj, "yt_idioma", _("Idioma del título y la descripción, por ejemplo: es")),
            W.fila_desplegable(self.aj, "yt_cliente", _("Presentarse como"), [
                ("", _("Automático")), *((c, c) for c in config.OPCIONES["yt_cliente"] if c)],
                _("Prueba otro si un vídeo falla"))]))
        self.caja.append(W.grupo("X (Twitter)", filas=[
            W.fila_desplegable(self.aj, "x_via", _("Cómo se leen los mensajes"), [
                ("", _("Automático")), *((c, c) for c in config.OPCIONES["x_via"] if c)],
                _("Sin efecto con la sesión iniciada"))]))
        self.caja.append(W.grupo(
            _("Otras webs"), _("Separa varias con espacios. Las claves, como «po_token», no se guardan al cerrar."),
            [W.fila_texto(self.aj, "web_otras", _("web:opción=valor, por ejemplo: vimeo:client=web"))]))
        enlace = Gtk.LinkButton(uri="https://github.com/yt-dlp/yt-dlp#extractor-arguments",
                                label=_("Lista de opciones, en inglés"), halign=Gtk.Align.START)
        self.caja.append(enlace)


class Archivos(Pagina):
    clave, icono = "archivos", "folder-symbolic"
    titulo, descripcion = _("Archivos"), _("Carpeta, nombre y datos que se guardan.")

    def crear(self):
        self.carpetas = {}
        for tipo, titulo in (("video", _("Carpeta de los vídeos")), ("audio", _("Carpeta de los audios"))):
            fila = self.carpetas[tipo] = Adw.ActionRow(title=titulo)
            fila.add_suffix(W.boton(_("Cambiar…"), lambda t=tipo: self.app.elegir_carpeta(t)))
        self.nombre = W.fila_desplegable(self.aj, "nombre", _("Nombre del archivo"), [
            ("titulo", _("Título")), ("canal", _("Canal y título")), ("fecha", _("Fecha y título")),
            ("id", _("Título y código"))])
        self.caja.append(W.grupo(filas=[*self.carpetas.values(), self.nombre]))
        self.caja.append(W.grupo(_("Dentro del archivo"), _("Datos que se guardan con el vídeo o el audio."), [
            W.fila_interruptor(self.aj, "miniatura", _("Miniatura como carátula"), _("WebM y WAV no la admiten")),
            W.fila_interruptor(self.aj, "datos", _("Título, autor y fecha")),
            W.fila_interruptor(self.aj, "capitulos", _("Capítulos"))]))
        formato = W.fila_segmentos(self.aj, "miniatura_formato", _("Formato de la imagen"),
                                   [("jpg", "JPG"), ("png", "PNG"), ("webp", "WebP")])
        self.caja.append(W.grupo(_("Junto al archivo"), filas=[
            W.fila_interruptor(self.aj, "miniatura_aparte", _("Guardar la miniatura como imagen")), formato]))
        self.app.solo_si("miniatura_aparte", True, formato)
        self.aj.al_cambiar(lambda _k: self._pintar())
        self._pintar()

    def _pintar(self):
        for tipo, fila in self.carpetas.items():
            fila.set_subtitle(GLib.markup_escape_text(str(self.app.carpeta(tipo))))
        self.nombre.set_subtitle(_("Ejemplo: {nombre}").format(nombre={
            "titulo": _("Amanecer en la costa"), "canal": _("Mi canal - Amanecer en la costa"),
            "fecha": _("20260503 - Amanecer en la costa"),
            "id": _("Amanecer en la costa [a1B2c3]")}[self.aj["nombre"]]))


class Cuentas(Pagina):
    clave, icono = "cuentas", "avatar-default-symbolic"
    titulo, descripcion = _("Cuentas"), _("Para los vídeos que piden iniciar sesión.")

    def crear(self):
        self.caja.append(W.grupo(
            _("Cookies"), _("Es lo que hay que usar con YouTube, que no admite usuario y contraseña. "
                            "Cada web recibe solo las suyas."),
            [W.fila_segmentos(self.aj, "cookies", _("De dónde se toman"),
                              [("no", _("No usar")), ("navegador", _("Navegador")), ("archivo", _("Archivo"))])]))
        navegador = W.grupo(filas=[
            W.fila_desplegable(self.aj, "cookies_navegador", _("Navegador"), [
                ("firefox", "Firefox"), ("chrome", "Chrome"), ("chromium", "Chromium"), ("brave", "Brave"),
                ("edge", "Edge"), ("opera", "Opera"), ("vivaldi", "Vivaldi")],
                _("Tiene que tener la sesión iniciada en la web")),
            W.fila_texto(self.aj, "cookies_perfil", _("Perfil o carpeta. Vacío, el último usado"))])
        self.aviso_llavero = W.etiqueta(
            _("Los navegadores que no son Firefox guardan las cookies cifradas y pueden no leerse, "
              "sobre todo desde el Flatpak."), "caption", "dim-label")
        self.caja.append(navegador)
        self.caja.append(self.aviso_llavero)
        self.archivo = Adw.ActionRow(title=_("Archivo de cookies"))
        self.archivo.add_suffix(W.boton(_("Elegir…"), lambda: self.app.elegir_cookies()))
        archivo = W.grupo(filas=[self.archivo])
        self.caja.append(archivo)
        self.app.solo_si("cookies", "navegador", navegador)
        self.app.solo_si("cookies", "archivo", archivo)
        self.caja.append(W.grupo(
            _("Usuario y contraseña"), _("Solo se envían con los enlaces de esa web. "
                                         "La contraseña se olvida al cerrar Perseida."),
            [W.fila_texto(self.aj, "cuenta_web", _("Web, por ejemplo: ejemplo.com")),
             W.fila_texto(self.aj, "cuenta_usuario", _("Usuario")),
             W.fila_texto(self.aj, "cuenta_clave", _("Contraseña"), secreta=True),
             W.fila_texto(self.aj, "cuenta_codigo", _("Código de verificación, si lo pide"))]))
        self.caja.append(W.grupo(
            _("Vídeo con contraseña"), _("Vale solo para el enlace actual."),
            [W.fila_texto(self.aj, "clave_video", _("Contraseña del vídeo"), secreta=True)]))
        self.aj.al_cambiar(lambda k: self._pintar() if k.startswith("cookies") else None)
        self._pintar()

    def _pintar(self):
        self.archivo.set_subtitle(GLib.markup_escape_text(self.aj["cookies_archivo"] or _("Ninguno")))
        self.aviso_llavero.set_visible(self.aj["cookies"] == "navegador" and self.aj["cookies_navegador"] != "firefox")


class Red(Pagina):
    clave, icono = "red", "network-wired-symbolic"
    titulo, descripcion = _("Red"), _("Conexión, velocidad y reintentos. Lo que dejes vacío lo decide yt-dlp.")

    def crear(self):
        self.caja.append(W.grupo(
            _("Conexión"), _("Si el proxy lleva contraseña, se olvida al cerrar Perseida."),
            [W.fila_texto(self.aj, "proxy", _("Proxy, por ejemplo: socks5://127.0.0.1:9050")),
             W.fila_segmentos(self.aj, "ip", _("Tipo de dirección"), [("", _("Cualquiera")), ("4", "IPv4"), ("6", "IPv6")]),
             W.fila_texto(self.aj, "direccion_origen", _("Dirección IP de este equipo que se usa")),
             W.fila_texto(self.aj, "tiempo_maximo", _("Tiempo máximo de espera, en segundos"))]))
        self.caja.append(W.grupo(
            _("Países"), _("Cambia un dato de la petición, no tu dirección de internet: solo engaña a algunas webs."),
            [W.fila_desplegable(self.aj, "pais", _("Decir que estás en"), [
                ("", _("Automático")), ("never", _("Nunca otro país")), *config.PAISES.items()]),
             W.fila_texto(self.aj, "geo_proxy", _("Proxy solo para comprobar el país"))]))
        self.caja.append(W.grupo(_("Velocidad"), filas=[
            W.fila_texto(self.aj, "limite", _("Velocidad máxima por segundo: 500K o 4,2M")),
            W.fila_texto(self.aj, "fragmentos", _("Fragmentos a la vez, de 1 a 99"))]))
        self.caja.append(W.grupo(_("Reintentos"), _("Un número o «infinite», sin límite."), [
            W.fila_texto(self.aj, "reintentos", _("Veces que se reintenta un archivo")),
            W.fila_texto(self.aj, "reintentos_fragmento", _("Veces que se reintenta un fragmento")),
            W.fila_texto(self.aj, "espera_reintentos", _("Segundos entre un intento y otro"))]))
        self.caja.append(W.grupo(_("Pausas"), _("En segundos. Ayudan si la web protesta por demasiadas peticiones."), [
            W.fila_texto(self.aj, "pausa", _("Antes de cada descarga de una lista")),
            W.fila_texto(self.aj, "pausa_maxima", _("Pausa máxima, para que varíe entre las dos")),
            W.fila_texto(self.aj, "pausa_peticiones", _("Entre peticiones al analizar"))]))


class Adicionales(Pagina):
    clave, icono = "opciones", "utilities-terminal-symbolic"
    titulo, descripcion = _("Opciones adicionales"), _("Cualquier otra opción de yt-dlp, escrita a mano.")

    def crear(self):
        self.texto = W.fila_texto(self.aj, "adicionales", _("Por ejemplo: --limit-rate 5M"))
        self.texto.add_suffix(W.boton(_("Vaciar"), lambda: self.texto.set_text("")))
        self.caja.append(W.grupo(_("Opciones de yt-dlp"),
                                 _("Para lo que todavía no tiene su propio botón. Se añaden a todo lo demás."), [self.texto]))
        self.web = W.fila_texto(self.aj, "adicionales_web", _("¿De qué web son la contraseña o las cabeceras?"))
        self.grupo_web = W.grupo(descripcion=_(
            "Solo se enviarán con los enlaces de esa web, y no se guardan al cerrar. Si la web lleva a otra, "
            "las cabeceras van también a esa otra: es más seguro usar cookies, en la página «Cuentas»."), filas=[self.web])
        self.caja.append(self.grupo_web)
        self.aj.al_cambiar(lambda k: self._ver_web() if k == "adicionales" else None)
        self._ver_web()
        self.orden = Gtk.Label(xalign=0, wrap=True, selectable=True, css_classes=["orden", "card"])
        self.orden.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        g = W.grupo(_("Orden equivalente en la terminal"), _("Cambia sola según lo que elijas en las demás páginas. Las contraseñas salen tapadas."), [self.orden])
        self.copiar = W.boton(_("Copiar"), self._copiar)
        g.set_header_suffix(self.copiar)
        self.caja.append(g)

    def _ver_web(self):
        self.grupo_web.set_visible(opciones.lleva_credenciales(self.aj))

    def pintar(self, orden, fallo):
        """orden: el texto, o None si hay algo mal en los ajustes; fallo dice qué."""
        self.copiar.set_sensitive(orden is not None)
        if orden is None:
            self.texto.add_css_class("error")
            self.orden.set_label(fallo)
        else:
            self.texto.remove_css_class("error")
            self.orden.set_label(orden)

    def _copiar(self):
        self.orden.get_clipboard().set(self.orden.get_label())
        self.app.avisar(_("Orden copiada."))


class YtDlp(Pagina):
    clave, icono = "ytdlp", "software-update-available-symbolic"
    titulo, descripcion = "yt-dlp", _("Versión en uso, actualizaciones y piezas incluidas.")

    def crear(self):
        self.estado = W.Estado(self.icono)
        self.caja.append(self.estado)
        self.tabla = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        g = W.grupo(_("Elegir otra versión"),
                    _("Si la nueva falla, elige una anterior. Las que no estén guardadas se bajan de internet."), [self.tabla])
        self.buscar = W.boton(_("Buscar ahora"), lambda: self.app.buscar_versiones(True))
        g.set_header_suffix(self.buscar)
        self.caja.append(g)
        self.caja.append(W.grupo(filas=[W.fila_interruptor(
            self.aj, "buscar_versiones", _("Avisar de las versiones nuevas"),
            _("Al abrir la aplicación consulta pypi.org, como mucho dos veces al día"))]))
        js, ff = motor.motor_js(), motor.ffmpeg()
        filas = []
        for nombre, para, ruta in ((js[0] if js else "deno", _("Necesario para YouTube"), js and js[1]),
                                   ("ffmpeg", _("Une vídeo y audio, y convierte formatos"), ff)):
            donde = _("no se encuentra") if not ruta else _("incluido en la aplicación") if motor.incluida(ruta) else ruta
            fila = W.fila_dato(nombre, f"{para} · {donde}")
            fila.add_suffix(Gtk.Label(label=_("Listo") if ruta else _("Falta"),
                                      css_classes=["success" if ruta else "error"]))
            filas.append(fila)
        self.caja.append(W.grupo(_("Otras piezas"), filas=filas))

    def ver_versiones(self, lista, en_uso, ocupada):
        """ocupada: se está buscando o bajando una versión."""
        self.buscar.set_sensitive(not ocupada)
        self.tabla.remove_all()
        for v in sorted({*lista, versiones.INCLUIDA, en_uso}, key=versiones.clave, reverse=True):
            notas = [_("la más reciente") if lista and v == lista[0] else None,
                     _("incluida en la aplicación") if v == versiones.INCLUIDA else None,
                     _("anterior a la incluida: puede faltarle alguna opción") if versiones.clave(v) < versiones.clave(versiones.INCLUIDA) else None,
                     _("guardada") if v != versiones.INCLUIDA and versiones.guardada(v) else None]
            nota = " · ".join(n for n in notas if n)
            fila = W.fila_dato(v, nota[:1].upper() + nota[1:])
            if v == en_uso:
                fila.add_suffix(Gtk.Label(label=_("En uso"), css_classes=["success"]))
            else:
                b = W.boton(_("Usar esta"), lambda v=v: self.app.usar_version(v))
                b.set_sensitive(not ocupada)
                fila.add_suffix(b)
            self.tabla.append(fila)


PAGINAS = [
    (_("Descargar"), (Inicio, Descargas)),
    (_("Ajustes de descarga"), (Formato, Cortes, SponsorBlock, Subtitulos, Listas, Filtros, Directos,
                                  Archivos, Cuentas, Red, Webs, Adicionales)),
    (_("Sistema"), (YtDlp,)),
]
