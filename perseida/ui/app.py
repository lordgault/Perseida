# SPDX-License-Identifier: GPL-3.0-or-later
"""Aplicación y ventana principal."""

import signal
import subprocess
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from .. import APP_ID, ETAPA, __version__, archivos, cola as C, config, motor, opciones, versiones  # noqa: E402
from ..i18n import _  # noqa: E402
from .paginas import PAGINAS  # noqa: E402
from .widgets import ancho  # noqa: E402


VERSION = __version__ + (f" ({ETAPA})" if ETAPA else "")


def en_la_ventana(funcion, *args):
    """Lleva un aviso de otro hilo al de la ventana."""
    GLib.idle_add(lambda: (funcion(*args), False)[1])


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.win = None
        self.enlace = ""
        self._guardado = self._reloj_tamano = self._reloj_ancho = 0
        self.analisis = None        # el proceso que está analizando el enlace
        self.miniatura = None       # el que está bajando la imagen
        self.info = None            # lo que ha respondido yt-dlp
        self.lista = []             # los vídeos, si el enlace es una lista
        self.formato = None         # el elegido en la tabla de formatos

    def do_startup(self):
        Adw.Application.do_startup(self)
        GLib.set_application_name("Perseida")
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        estilos = ["style.css"]
        if (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 6):
            estilos.append("style-vars.css")
        for nombre in estilos:
            css = Gtk.CssProvider()
            css.load_from_path(str(Path(__file__).with_name(nombre)))
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        # Sin instalar y en la AppImage, el icono no está donde lo busca el sistema.
        aqui = Path(__file__).resolve()
        for iconos in (aqui.parents[2] / "data" / "icons", aqui.parents[4] / "share" / "icons"):
            if iconos.is_dir():
                Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(iconos))
        # Ctrl+C o cerrar la terminal: salir bien, parando también yt-dlp.
        for senal in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, senal, self.quit)
        for nombre, funcion, tecla in (("about", self._acerca, None), ("quit", self._salir, "<Control>q")):
            accion = Gio.SimpleAction.new(nombre, None)
            accion.connect("activate", funcion)
            self.add_action(accion)
            if tecla:
                self.set_accels_for_action("app." + nombre, [tecla])

    def do_activate(self):
        if not self.win:
            config.proteger()
            self.ajustes = config.Ajustes()
            self.cola = C.Cola(en_la_ventana, self._cola_cambiada,
                               credenciales=lambda enlace: opciones.credenciales(self.ajustes, enlace))
            self._crear()
            self.ajustes.al_cambiar(self._ajuste_cambiado)
            self.actualizar_orden()
            self._cola_cambiada(None)
            self.mostrar("inicio")
            self._abrir_version()
        self.win.present()

    def do_shutdown(self):
        if self._guardado:
            GLib.source_remove(self._guardado)
            self._guardar()
        if self.win:
            self.olvidar_analisis()
            self.cola.cerrar()
        Adw.Application.do_shutdown(self)

    # ----- ventana -----
    def _crear(self):
        self.win = Adw.ApplicationWindow(application=self, title="Perseida",
                                         width_request=360, height_request=400)
        self._recuperar_tamano()
        self.win.connect("close-request", self._cerrar)

        lateral = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["sidebar-top"])
        self.pila = Gtk.Stack(hexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.paginas, self.filas = {}, {}
        for titulo, clases in PAGINAS:
            lateral.append(Gtk.Label(label=titulo, xalign=0, css_classes=["sidebar-group"]))
            lista = Gtk.ListBox(css_classes=["navigation-sidebar"])
            lista.connect("row-activated", lambda _l, fila: self.mostrar(fila.clave))
            lateral.append(lista)
            for clase in clases:
                pagina = clase(self)
                self.paginas[clase.clave] = pagina
                self.pila.add_named(pagina.widget, clase.clave)
                caja = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6)
                caja.append(Gtk.Image(icon_name=clase.icono))
                caja.append(Gtk.Label(label=clase.titulo, xalign=0, hexpand=True))
                if clase.clave == "descargas":
                    self.pendientes = Gtk.Label(css_classes=["value-label"], margin_end=6)
                    caja.append(self.pendientes)
                fila = Gtk.ListBoxRow(child=caja)
                fila.clave = clase.clave
                lista.append(fila)
                self.filas[clase.clave] = (lista, fila)

        # WindowHandle deja arrastrar la ventana desde la barra lateral.
        asa = Gtk.WindowHandle(css_classes=["sidebar-box"], child=Gtk.ScrolledWindow(
            child=lateral, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))

        barra = Adw.HeaderBar(title_widget=Adw.WindowTitle(
            title="Perseida", subtitle=_("Descarga vídeo y audio con yt-dlp")))
        self.boton_carpeta = Gtk.Button(css_classes=["pill"], tooltip_text=_("Carpeta donde se guardará. Pulsa para cambiarla"),
                                        child=Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=16))
        self.boton_carpeta.connect("clicked", lambda *_a: self.elegir_carpeta_lista() if self.carpeta_lista() else self.elegir_carpeta())
        barra.pack_start(self.boton_carpeta)
        menu = Gio.Menu()
        menu.append(_("Acerca de Perseida"), "app.about")
        menu.append(_("Salir"), "app.quit")
        barra.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True,
                                      tooltip_text=_("Menú")))
        self.etiqueta_cola = Gtk.Label(css_classes=["pill", "pill-accent"], valign=Gtk.Align.CENTER)
        barra.pack_end(self.etiqueta_cola)
        self.boton_nueva = Gtk.Button(label=_("Hay un yt-dlp nuevo"), css_classes=["pill", "pill-warn"],
                                      valign=Gtk.Align.CENTER, visible=False)
        self.boton_nueva.connect("clicked", lambda *_a: self.mostrar("ytdlp"))
        barra.pack_end(self.boton_nueva)

        vista = Adw.ToolbarView(content=self.pila)
        vista.add_top_bar(barra)
        self.barra_estado = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["statusbar"])
        self.version = ""
        vista.add_bottom_bar(self.barra_estado)

        self.panel = Adw.NavigationSplitView(
            sidebar=Adw.NavigationPage(title=_("Páginas"), child=asa),
            content=Adw.NavigationPage(title="Perseida", child=vista),
            min_sidebar_width=210, max_sidebar_width=240)
        self.avisos = Adw.ToastOverlay(child=self.panel)
        self.win.set_content(self.avisos)

        # En una ventana estrecha se ve la barra lateral o la página, no las dos.
        estrecha = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720px"))
        estrecha.add_setter(self.panel, "collapsed", True)
        estrecha.add_setter(self.paginas["inicio"].tarjeta, "orientation", Gtk.Orientation.VERTICAL)
        self.win.add_breakpoint(estrecha)

    def mostrar(self, clave):
        lista, fila = self.filas[clave]
        for otra in {l for l, _f in self.filas.values()} - {lista}:
            otra.unselect_all()
        lista.select_row(fila)
        self.pila.set_visible_child_name(clave)
        self.panel.set_show_content(True)

    def avisar(self, texto):
        self.avisos.add_toast(Adw.Toast(title=GLib.markup_escape_text(texto), timeout=4))

    def solo_si(self, clave, valor, widget, ocultar=True):
        """Muestra (o activa) el widget solo cuando el ajuste tiene ese valor, o uno de esos."""
        valores = valor if isinstance(valor, tuple) else (valor,)
        poner = widget.set_visible if ocultar else widget.set_sensitive
        poner(self.ajustes[clave] in valores)
        self.ajustes.al_cambiar(lambda k: poner(self.ajustes[clave] in valores) if k == clave else None)

    # ----- tamaño de la ventana -----
    @property
    def _ruta_ventana(self):
        return config.carpeta_config() / "ventana.json"

    def _recuperar_tamano(self):
        d = config.leer_json(self._ruta_ventana)
        medidas = [d.get("ancho"), d.get("alto")]
        if not all(type(m) is int and m > 0 for m in medidas):
            medidas = [1180, 800]
        self.win.set_default_size(max(360, medidas[0]), max(400, medidas[1]))
        if d.get("maximizada") is True:
            self.win.maximize()

        # Se guarda al cambiarlo, no solo al cerrar: así vale aunque se cierre desde la terminal.
        self.win.connect("realize", lambda w: w.get_surface().connect("layout", self._tamano_cambiado))
        self.win.connect("realize", lambda w: w.get_surface().connect("layout", self._recolocada))
        self.win.connect("notify::maximized", self._tamano_cambiado)

    def _recolocada(self, *_a):
        # La medida nueva se sabe al terminar de recolocar la ventana, no durante el aviso.
        if not self._reloj_ancho:
            self._reloj_ancho = GLib.idle_add(self._ajustar_ancho)

    def _ajustar_ancho(self):
        self._reloj_ancho = 0
        disponible = self.pila.get_width()
        if disponible > 0:
            for pagina in self.paginas.values():
                pagina.poner_ancho(ancho(disponible))
        return False

    def _tamano_cambiado(self, *_a):
        if self._reloj_tamano:
            GLib.source_remove(self._reloj_tamano)
        self._reloj_tamano = GLib.timeout_add(400, self._guardar_tamano)

    def _guardar_tamano(self):
        self._reloj_tamano = 0
        maximizada = self.win.is_maximized()
        d = config.leer_json(self._ruta_ventana)
        if not maximizada and not self.win.is_fullscreen():     # maximizada, se conserva el de antes
            # Pegada a un lado de la pantalla, GTK no apunta el tamaño en default-size.
            pegada = self.win.get_surface().get_state() & (
                Gdk.ToplevelState.TILED | Gdk.ToplevelState.TOP_TILED | Gdk.ToplevelState.BOTTOM_TILED
                | Gdk.ToplevelState.LEFT_TILED | Gdk.ToplevelState.RIGHT_TILED)
            d["ancho"], d["alto"] = ((self.win.get_width(), self.win.get_height()) if pegada
                                     else self.win.get_default_size())
        d["maximizada"] = maximizada
        try:
            config.guardar_json(self._ruta_ventana, d)
        except OSError:
            pass
        return False

    def _cerrar(self, *_a):
        if self._reloj_tamano:
            GLib.source_remove(self._reloj_tamano)
            self._guardar_tamano()
        n = self.cola.cuenta(*C.ACTIVAS)
        if not n:
            return False
        aviso = Adw.AlertDialog(heading=_("¿Salir con descargas pendientes?"), body=_(
            "Quedan {n} sin acabar. Se guardan en la lista y podrás reintentarlas al volver a abrir.").format(n=n))
        aviso.add_response("seguir", _("Seguir descargando"))
        aviso.add_response("salir", _("Salir"))
        aviso.set_response_appearance("salir", Adw.ResponseAppearance.DESTRUCTIVE)
        aviso.connect("response", lambda _d, r: self.quit() if r == "salir" else None)
        aviso.present(self.win)
        return True

    # ----- analizar -----
    # Ajustes que solo valen para el enlace actual.
    DEL_ENLACE = ("elementos_lista", "nombre_lista", "carpeta_elegida", "clave_video", "cortes", "cortes_capitulos", "cortes_tramos",
                  *("meta_" + c for c in opciones.METADATOS))

    def cambiar_enlace(self, enlace):
        if enlace != self.enlace:
            self.enlace = enlace
            self.olvidar_analisis()
            self.actualizar_orden()

    def olvidar_analisis(self):
        for proceso in (self.analisis, self.miniatura):
            if proceso:
                proceso.matar()
        self.analisis = self.miniatura = self.info = None
        self.lista = []
        self.formato = None
        for clave in self.DEL_ENLACE:
            self.ajustes[clave] = config.INICIALES[clave]
        self.paginas["inicio"].ver(None)
        self.paginas["formato"].ver_formatos([])
        self.paginas["listas"].ver_lista("", [])
        self.paginas["cortes"].ver_capitulos([])
        self.paginas["subtitulos"].ver_idiomas({}, {})

    def analizar(self):
        if not self.enlace or self.analisis:
            return
        # Los pudo escribir antes de analizar.
        escritos = {k: self.ajustes[k] for k in self.DEL_ENLACE}
        self.olvidar_analisis()
        for clave, valor in escritos.items():
            self.ajustes[clave] = valor
        try:
            self.analisis = proceso = motor.analizar(
                opciones.de_analisis(self.ajustes, self.enlace), self.enlace, en_la_ventana,
                lambda info, errores: self._analizado(proceso, info, errores))
        except opciones.Fallo as e:
            self.avisar(str(e))
            return
        except OSError as e:
            self.paginas["inicio"].ver_fallo(_("No se ha podido empezar el análisis"), str(e))
            return
        if opciones.falta_clave(self.ajustes, self.enlace):
            self.avisar(_("Falta la contraseña de {web} en la página «Cuentas». Se analiza sin ella.").format(
                web=self.ajustes["cuenta_web"]))
        self.paginas["inicio"].ver("espera")

    def _analizado(self, proceso, info, errores):
        if proceso is not self.analisis:    # ya se está con otro enlace
            return
        self.analisis = None
        inicio = self.paginas["inicio"]
        errores = opciones.tapar_informe(errores, [])
        # Esperando directos, yt-dlp responde también si no hay nada que bajar.
        if not info or (self.ajustes["directo_esperar"] and "entries" not in info and not info["formats"]
                        and info.get("live_status") != "is_upcoming"):
            inicio.ver_fallo(motor.explicar(errores), errores)
            return
        self.info = info
        if info.get("_type") in ("playlist", "multi_video"):
            self.lista = info.get("entries") or []
            self.paginas["listas"].ver_lista(info.get("title") or _("Lista"), self.lista)
            if not self.ajustes["nombre_lista"]:
                self.ajustes["nombre_lista"] = archivos.carpeta_de_lista(info.get("title") or "")
            elementos = self.ajustes["elementos_lista"]
            if elementos:       # marca los que se escribieron antes de analizar
                self.ajustes["elementos_lista"] = ""
                self.ajustes["elementos_lista"] = elementos
        else:
            self.paginas["formato"].ver_formatos(motor.formatos(info))
            self.paginas["cortes"].ver_capitulos(info["chapters"])
            self.paginas["subtitulos"].ver_idiomas(info["subtitles"], info["automatic_captions"])
        inicio.ver_info(info)
        self._mostrar_eleccion()
        self._pedir_miniatura(info)

    def _pedir_miniatura(self, info):
        direccion = motor.miniatura(info)
        try:
            conexion = opciones.de_miniatura(self.ajustes)
            if direccion and conexion is not None:
                self.miniatura = motor.bajar_miniatura(conexion, direccion, en_la_ventana,
                                                       lambda datos: self._ver_miniatura(info, datos))
        except (opciones.Fallo, OSError):
            pass        # sin miniatura se puede descargar igual

    def _ver_miniatura(self, info, datos):
        if info is not self.info:
            return
        self.miniatura = None
        if datos:
            try:
                self.paginas["inicio"].ver_imagen(Gdk.Texture.new_from_bytes(GLib.Bytes.new(datos)))
            except GLib.Error:
                pass

    def elegir_formato(self, formato):
        """formato: uno de motor.formatos(), o None para seguir los ajustes."""
        self.formato = None         # para que cambiar el tipo no lo tome por un cambio del usuario
        if formato:
            self.ajustes["tipo"] = "audio" if formato["tipo"] == "audio" else "video"
        self.formato = formato
        self.actualizar_orden()

    def _resumen(self):
        """Lo que se va a bajar, en pocas palabras: «Vídeo MP4, hasta 1080p»."""
        aj = self.ajustes
        exacto = _("código {id}").format(id=self.formato["id"]) if self.formato else None
        if aj["tipo"] == "audio":
            partes = [_("Audio original") if aj["audio"] == "best" else _("Audio {tipo}").format(tipo=aj["audio"].upper()), exacto]
        else:
            limite = _("hasta {n}p").format(n=aj["resolucion"]) if aj["resolucion"] else _("la mejor calidad")
            partes = [_("Vídeo {tipo}").format(tipo=opciones.contenedor(aj).upper()), exacto or limite]
        if aj["que_se_guarda"] == "aparte":
            partes = [_("Sin el vídeo, solo lo de al lado")]
        try:
            n = len(opciones.tramos(aj, self.info))
        except opciones.Fallo:
            n = 0               # lo dirá al descargar
        if n:
            partes.append(_("un tramo") if n == 1 else _("{n} tramos").format(n=n))
        if opciones.es_directo(self.info):
            partes.append(_("directo"))
        if opciones.hay_filtros(aj):
            partes.append(_("con filtros"))
        return ", ".join(p for p in partes if p)

    def _mostrar_eleccion(self):
        texto = self._resumen()
        if self.lista:
            elegidos = opciones.indices(self.ajustes["elementos_lista"], len(self.lista))
            if elegidos is not None:
                texto = _("{n} vídeos").format(n=len(elegidos)) + " · " + texto
        self.paginas["inicio"].ver_eleccion(texto)

    # ----- descargar -----
    def _registro(self):
        """Uno para vídeos y otro para audios: tener el vídeo no impide bajar luego su audio."""
        return config.carpeta_datos() / ("descargados-audio.txt" if self.ajustes["tipo"] == "audio" else "descargados.txt")

    def descargar(self):
        if not self.info:
            return
        try:
            argumentos = opciones.argumentos(self.ajustes, self.destino(), self._registro(), self.formato, self.info)
            credenciales = opciones.credenciales(self.ajustes, self.enlace)
            permiso = opciones.comprobar(argumentos, credenciales, self.info)
            tramos = opciones.tramos(self.ajustes, self.info)
        except opciones.Fallo as e:
            self.avisar(str(e))
            return
        d = C.Descarga(self.info.get("title") or self.enlace, self.enlace, argumentos, self._resumen(), credenciales,
                       tramos, self.ajustes["corte_exacto"], permiso)
        if permiso:
            self._pedir_permiso(d)
        else:
            self._anadir(d)

    def descargar_varios(self, enlaces):
        """Van a la cola sin analizar, con los ajustes de ahora menos los que son solo del enlace actual."""
        aj = {k: self.ajustes[k] for k in config.INICIALES}
        aj.update({k: config.INICIALES[k] for k in self.DEL_ENLACE})
        try:
            nuevas = []
            for enlace in enlaces:
                argumentos = opciones.argumentos(aj, self.carpeta(), self._registro())
                credenciales = opciones.credenciales(aj, enlace)
                opciones.comprobar(argumentos, credenciales, None)
                nuevas.append(C.Descarga(enlace, enlace, argumentos, "", credenciales,
                                         separa_listas=opciones.con_carpeta_de_lista(aj)))
        except opciones.Fallo as e:
            self.avisar(str(e))
            return
        for d in nuevas:
            self.cola.anadir(d)
        if nuevas:
            self.mostrar("descargas")

    def _anadir(self, d):
        self.cola.anadir(d)
        self.mostrar("descargas")
        if d.sin_sponsorblock:
            self.avisar(_("SponsorBlock no se usa en esta descarga, porque lleva cabeceras con clave."))

    def _pedir_permiso(self, d):
        aviso = Adw.AlertDialog(heading=_("¿Grabar el directo con tus claves?"), body=_(
            "Mientras se graba, cualquier otra persona o programa que use este mismo equipo puede ver tus cookies o claves "
            "de esa web, y con ellas entrar en tu cuenta. En una red que no sea de confianza, como una wifi pública, "
            "también es menos seguro."))
        aviso.add_response("no", _("Cancelar"))
        aviso.add_response("si", _("Grabar"))
        aviso.set_response_appearance("si", Adw.ResponseAppearance.DESTRUCTIVE)
        aviso.connect("response", lambda _d, r: self._anadir(d) if r == "si" else None)
        aviso.present(self.win)

    def reintentar(self, d):
        try:
            self.cola.reintentar(d)
        except opciones.Fallo as e:
            self.avisar(str(e))

    def _cola_cambiada(self, d):
        pagina = self.paginas["descargas"]
        if d is not None:
            pagina.actualizar(d)
        else:
            pagina.rehacer(self.cola)
            self.paginas["inicio"].contar(self.cola)
            n = self.cola.cuenta(*C.ACTIVAS)
            for w, texto in ((self.pendientes, str(n)), (self.etiqueta_cola, _("{n} en la cola").format(n=n))):
                w.set_label(texto)
                w.set_visible(n > 0)
        self._pintar_estado()

    def _pintar_estado(self):
        d = self.cola.en_curso
        partes = ["Perseida " + VERSION, self.version and "yt-dlp " + self.version]
        if d:
            partes.append(d.fase + (f" {d.fraccion * 100:.0f} %" if d.fraccion is not None else ""))
        self.barra_estado.set_label(" · ".join(p for p in partes if p))

    # ----- versión de yt-dlp -----
    def _en_hilo(self, trabajo, al_acabar):
        """al_acabar(resultado, error): error es el texto para el usuario, o None."""
        def hacer():
            try:
                r = trabajo(), None
            except (versiones.Fallo, OSError, subprocess.SubprocessError) as e:
                r = None, str(e) or _("yt-dlp no ha respondido")
            en_la_ventana(al_acabar, *r)
        threading.Thread(target=hacer, daemon=True).start()

    def _abrir_version(self):
        self.ocupada = None         # lo que se está haciendo con las versiones, para enseñarlo
        self.lista_versiones, toca = versiones.lista_guardada()
        elegida = self.ajustes["ytdlp"]
        if elegida and not versiones.guardada(elegida):     # se ha borrado su archivo
            self.ajustes["ytdlp"] = elegida = ""
        motor.usar(versiones.ruta(elegida))
        self._leer_version()
        self.ajustes.al_cambiar(lambda k: self._pintar_version() if k == "buscar_versiones" else None)
        if toca and self.ajustes["buscar_versiones"] and versiones.proxy_valido(opciones.proxy(self.ajustes)):
            self.buscar_versiones(False)

    def _con_conexion(self, seguir):
        """Antes de conectar con pypi.org o GitHub: usa el proxy o, si no puede, pide permiso."""
        proxy = opciones.proxy(self.ajustes)
        versiones.usar_proxy(proxy)
        if versiones.proxy_valido(proxy):
            seguir()
            return
        aviso = Adw.AlertDialog(heading=_("¿Conectar sin el proxy?"), body=_(
            "Las versiones de yt-dlp se buscan y se bajan sin pasar por un proxy SOCKS. "
            "pypi.org y GitHub verán tu dirección de internet."))
        aviso.add_response("no", _("Cancelar"))
        aviso.add_response("si", _("Conectar sin proxy"))
        aviso.connect("response", lambda _d, r: seguir() if r == "si" else None)
        aviso.present(self.win)

    def _leer_version(self):
        self._en_hilo(motor.version, self._version_leida)

    def _version_leida(self, version, _error):
        self.version = version
        self._pintar_version()

    def _nueva(self):
        """La versión de la que hay que avisar, o None."""
        if not self.ajustes["buscar_versiones"] or not self.lista_versiones:
            return None
        ultima = self.lista_versiones[0]
        en_uso = self.ajustes["ytdlp"] or versiones.INCLUIDA
        if versiones.clave(ultima) <= versiones.clave(en_uso) or ultima == self.ajustes["ytdlp_descartada"]:
            return None
        return ultima

    def _pintar_version(self):
        faltan = [nombre for nombre, hay in (("ffmpeg", motor.ffmpeg()), ("deno", motor.motor_js())) if not hay]
        nueva = self._nueva()
        boton = ()
        if self.ocupada:
            datos = self.ocupada, _("Puede tardar unos segundos."), "hero-ok"
        elif not self.version:
            datos = _("yt-dlp no funciona"), _("Elige otra versión en la página «yt-dlp»."), "hero-error"
        elif nueva:
            datos = (_("Hay una versión nueva de yt-dlp"),
                     _("Usas la {usada} y ha salido la {nueva}.").format(usada=self.version, nueva=nueva), "hero-warn")
            boton = _("Actualizar"), lambda: self.usar_version(nueva)
        elif faltan:
            datos = (_("Falta {pieza}").format(pieza=", ".join(faltan)),
                     _("Sin ffmpeg no se unen vídeo y audio; sin deno puede fallar YouTube."), "hero-warn")
        else:
            datos = _("Todo listo"), _("Se usa yt-dlp {version}.").format(version=self.version), "hero-ok"
        for pagina in ("inicio", "ytdlp"):
            estado = self.paginas[pagina].estado
            estado.poner(*datos)
            estado.poner_boton(*boton)
        self.boton_nueva.set_visible(bool(nueva) and not self.ocupada)
        self.paginas["ytdlp"].ver_versiones(self.lista_versiones, self.ajustes["ytdlp"] or versiones.INCLUIDA,
                                            bool(self.ocupada))
        self._pintar_estado()

    def buscar_versiones(self, pedida):
        """pedida: la ha pedido el usuario, así que se le dice el resultado."""
        if not self.ocupada:
            self._con_conexion(lambda: self._buscar_versiones(pedida))

    def _buscar_versiones(self, pedida):
        self.ocupada = _("Buscando versiones de yt-dlp…")
        self._pintar_version()
        self._en_hilo(versiones.consultar, lambda lista, error: self._versiones_leidas(lista, error, pedida))

    def _versiones_leidas(self, lista, error, pedida):
        self.ocupada = None
        if lista:
            self.lista_versiones = lista
        self._pintar_version()
        if pedida:
            self.avisar(error or (_("La versión más reciente es la {v}.").format(v=lista[0])))

    def usar_version(self, version):
        if self.ocupada:
            return
        if versiones.guardada(version):
            self._usar_version(version)
        else:
            self._con_conexion(lambda: self._usar_version(version))

    def _usar_version(self, version):
        self.ocupada = _("Preparando yt-dlp {version}…").format(version=version)
        self._pintar_version()
        self._en_hilo(lambda: versiones.bajar(version), lambda _r, error: self._version_preparada(version, error))

    def _version_preparada(self, version, error):
        self.ocupada = None
        if error:
            self.avisar(error)
            self._pintar_version()
            return
        anterior = self.ajustes["ytdlp"] or versiones.INCLUIDA
        ultima = max([anterior, version, *self.lista_versiones[:1]], key=versiones.clave)
        # Si se queda en una que no es la última, es a propósito: no insistir hasta que salga otra.
        self.ajustes["ytdlp_descartada"] = "" if version == ultima else ultima
        self.ajustes["ytdlp"] = "" if version == versiones.INCLUIDA else version
        motor.usar(versiones.ruta(version))
        if not self.cola.en_curso and not self.analisis:    # podrían estar usando la de antes
            versiones.limpiar({version, *self.lista_versiones})
        self.avisar(_("Ahora se usa yt-dlp {version}.").format(version=version))
        self._leer_version()

    def abrir_carpeta(self, d):
        archivo = self.cola.archivo_existente(d)
        if archivo is None:
            self.avisar(_("El archivo ya no está donde se guardó."))
            return
        Gtk.FileLauncher(file=Gio.File.new_for_path(archivo)).open_containing_folder(
            self.win, None, self._carpeta_abierta)

    def _carpeta_abierta(self, lanzador, resultado):
        try:
            lanzador.open_containing_folder_finish(resultado)
        except GLib.Error:
            self.avisar(_("No se ha podido abrir la carpeta: {ruta}").format(ruta=lanzador.get_file().get_parent().get_path()))

    def detalle(self, titulo, texto):
        etiqueta = Gtk.Label(label=texto, xalign=0, wrap=True, css_classes=["orden", "card"])
        etiqueta.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        aviso = Adw.AlertDialog(heading=titulo, body=_("Esto es lo que ha dicho yt-dlp, en inglés:"),
                                extra_child=Gtk.ScrolledWindow(child=etiqueta, min_content_height=200,
                                                               hscrollbar_policy=Gtk.PolicyType.NEVER))
        aviso.add_response("copiar", _("Copiar"))
        aviso.add_response("cerrar", _("Cerrar"))
        aviso.connect("response", lambda _d, r: self.win.get_clipboard().set(texto) if r == "copiar" else None)
        aviso.present(self.win)

    # ----- ajustes -----
    CARPETAS = {"video": ("carpeta", GLib.UserDirectory.DIRECTORY_VIDEOS),
                "audio": ("carpeta_audio", GLib.UserDirectory.DIRECTORY_MUSIC)}

    def carpeta(self, tipo=None):
        """La de los vídeos o la de los audios; sin tipo, la de lo que se va a descargar."""
        clave, del_sistema = self.CARPETAS[tipo or self.ajustes["tipo"]]
        return Path(self.ajustes[clave] or GLib.get_user_special_dir(del_sistema) or Path.home())

    def carpeta_lista(self):
        """La de la lista analizada, o None si no es una lista o no va aparte."""
        if not self.lista or not opciones.con_carpeta_de_lista(self.ajustes):
            return None
        if self.ajustes["carpeta_elegida"]:
            return Path(self.ajustes["carpeta_elegida"])
        # Si se vacía el nombre, vuelve a valer el de la lista.
        return self.carpeta() / (archivos.nombre_carpeta(self.ajustes["nombre_lista"])
                                 or archivos.carpeta_de_lista(self.info.get("title") or ""))

    def destino(self):
        """Donde se guardará lo que se está preparando."""
        return self.carpeta_lista() or self.carpeta()

    def elegir_carpeta_lista(self):
        Gtk.FileDialog(title=_("Carpeta de la lista"), initial_folder=Gio.File.new_for_path(str(self.carpeta()))).select_folder(
            self.win, None, self._carpeta_lista_elegida)

    def _carpeta_lista_elegida(self, dialogo, resultado):
        ruta = self._ruta_elegida(dialogo, resultado)
        if ruta:
            self.ajustes["carpeta_elegida"] = ruta

    def elegir_carpeta(self, tipo=None):
        tipo = tipo or self.ajustes["tipo"]
        dialogo = Gtk.FileDialog(title=_("Carpeta de los audios") if tipo == "audio" else _("Carpeta de los vídeos"))
        if self.carpeta(tipo).is_dir():
            dialogo.set_initial_folder(Gio.File.new_for_path(str(self.carpeta(tipo))))
        dialogo.select_folder(self.win, None, self._carpeta_elegida, tipo)

    def elegir_archivo(self, clave, titulo):
        Gtk.FileDialog(title=titulo).open(self.win, None, self._archivo_elegido, clave)

    def _archivo_elegido(self, dialogo, resultado, clave):
        try:
            ruta = dialogo.open_finish(resultado).get_path()
        except GLib.Error:      # el usuario ha cancelado
            return
        if ruta:
            self.ajustes[clave] = ruta

    def vaciar_cache(self):
        if self.cola.en_curso or self.analisis:
            self.avisar(_("Espera a que acabe lo que se está bajando o analizando."))
            return
        self._en_hilo(motor.vaciar_cache, lambda _r, error: self.avisar(error or _("Datos vaciados.")))

    def ver_proveedores(self):
        self._en_hilo(motor.proveedores, self._ver_proveedores)

    def _ver_proveedores(self, lista, error):
        if not lista:
            self.avisar(error or _("yt-dlp no ha dado la lista."))
            return
        tabla = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        busca = Gtk.SearchEntry(placeholder_text=_("Buscar"))
        aviso = Adw.AlertDialog(heading=_("Proveedores"), body=_("Pulsa el tuyo."))

        def elegido(_l, fila):
            self.ajustes["ap_proveedor"] = fila.codigo
            aviso.close()
        for codigo, nombre in lista:
            fila = Adw.ActionRow(title=GLib.markup_escape_text(nombre), subtitle=GLib.markup_escape_text(codigo), activatable=True)
            fila.codigo, fila.texto = codigo, f"{codigo} {nombre}".lower()
            tabla.append(fila)
        tabla.connect("row-activated", elegido)
        tabla.set_filter_func(lambda f: busca.get_text().lower().strip() in f.texto)
        busca.connect("search-changed", lambda *_a: tabla.invalidate_filter())
        caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        caja.append(busca)
        caja.append(Gtk.ScrolledWindow(child=tabla, min_content_height=300, min_content_width=360))
        aviso.set_extra_child(caja)
        aviso.add_response("cerrar", _("Cerrar"))
        aviso.present(self.win)

    def _ruta_elegida(self, dialogo, resultado):
        try:
            ruta = dialogo.select_folder_finish(resultado).get_path()
        except GLib.Error:      # el usuario ha cancelado
            return None
        if not ruta:
            self.avisar(_("Esa carpeta no está en este equipo y no se puede usar."))
        return ruta

    def _carpeta_elegida(self, dialogo, resultado, tipo):
        ruta = self._ruta_elegida(dialogo, resultado)
        if ruta:
            self.ajustes[self.CARPETAS[tipo][0]] = ruta

    def actualizar_orden(self):
        self.boton_carpeta.get_child().set_label(self.destino().name or "/")
        self.paginas["listas"].ver_carpeta(self.carpeta_lista())
        try:
            orden = opciones.orden_legible(self.ajustes, self.destino(),
                                           self._registro(), self.enlace, self.formato, self.info)
            fallo = ""
        except opciones.Fallo as e:
            orden, fallo = None, str(e)
        self.paginas["opciones"].pintar(orden, fallo)
        if self.info:
            self._mostrar_eleccion()

    def _ajuste_cambiado(self, clave):
        if clave in ("tipo", "resolucion") and self.formato:     # deja de valer el formato exacto
            self.formato = None
            self.paginas["formato"].poner_automatico()
        self.actualizar_orden()
        if self._guardado:      # se guarda medio segundo después del último cambio
            GLib.source_remove(self._guardado)
        self._guardado = GLib.timeout_add(500, self._guardar)

    def _guardar(self):
        self._guardado = 0
        try:
            self.ajustes.guardar()
        except OSError as e:
            self.avisar(_("No se han podido guardar los ajustes: {error}").format(error=e.strerror))
        return False

    # ----- menú -----
    def _salir(self, *_a):
        if self.win:
            self.win.close()

    def _acerca(self, *_a):
        Adw.AboutDialog(
            application_name="Perseida", application_icon=APP_ID, developer_name="Patrick",
            version=VERSION, license_type=Gtk.License.GPL_3_0,
            comments=_("Interfaz gráfica para yt-dlp.\n\nDescarga solo contenido que tengas derecho a guardar.\n\n"
                       "Los fragmentos de patrocinios salen de SponsorBlock (sponsor.ajay.app), con licencia CC BY-NC-SA 4.0."),
        ).present(self.win)
