# SPDX-License-Identifier: GPL-3.0-or-later
"""Piezas comunes: cabecera de página, fichas y filas unidas a un ajuste."""

from gi.repository import Adw, GLib, Gtk

from ..i18n import IDIOMA, _


def etiqueta(texto, *clases, **props):
    return Gtk.Label(label=texto, xalign=0, wrap=True, css_classes=list(clases), **props)


def cabecera(icono, titulo, descripcion):
    caja = Gtk.Box(spacing=14)
    caja.append(Gtk.Image(icon_name=icono, pixel_size=22, css_classes=["page-icon"],
                          valign=Gtk.Align.CENTER))
    textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
    textos.append(etiqueta(titulo, "title-1"))
    textos.append(etiqueta(descripcion, "dim-label"))
    caja.append(textos)
    return caja


def grupo(titulo="", descripcion="", filas=()):
    g = Adw.PreferencesGroup(title=titulo, description=descripcion)
    for fila in filas:
        g.add(fila)
    return g


def plegado(titulo, filas, nota=""):
    """Un grupo que se abre al pulsarlo, para lo que se usa poco."""
    fila = Adw.ExpanderRow(title=titulo, subtitle=nota)
    for f in filas:
        fila.add_row(f)
    return grupo(filas=[fila])


def fila_dato(titulo, subtitulo="", **props):
    """Fila con textos que vienen de fuera: pueden llevar «&» o «<» y no son formato."""
    return Adw.ActionRow(title=GLib.markup_escape_text(titulo), subtitle=GLib.markup_escape_text(subtitulo), **props)


def boton(texto, funcion, *clases):
    b = Gtk.Button(label=texto, valign=Gtk.Align.CENTER, css_classes=list(clases))
    b.connect("clicked", lambda *_a: funcion())
    return b


class Estado(Gtk.Box):
    """Cuadro de estado con icono, título y explicación."""

    def __init__(self, icono, titulo="", texto="", clase="hero-ok"):
        super().__init__(spacing=16, css_classes=["card", "hero", clase])
        self.append(Gtk.Image(icon_name=icono, pixel_size=26, css_classes=["hero-icon"],
                              valign=Gtk.Align.CENTER))
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        self._titulo, self._texto = etiqueta(titulo, "title-3"), etiqueta(texto, "dim-label")
        textos.append(self._titulo)
        textos.append(self._texto)
        self.append(textos)
        self.boton = Gtk.Button(valign=Gtk.Align.CENTER, visible=False)
        self.boton.connect("clicked", lambda *_a: self._accion())
        self.append(self.boton)

    def poner_boton(self, texto=None, accion=None, destacado=True, activo=True):
        """Sin texto, no hay botón."""
        self._accion = accion
        self.boton.set_visible(texto is not None)
        self.boton.set_label(texto or "")
        self.boton.set_sensitive(activo)
        self.boton.set_css_classes(["suggested-action"] if destacado else [])

    def poner(self, titulo, texto, clase):
        self._titulo.set_label(titulo)
        self._texto.set_label(texto)
        self.set_css_classes(["card", "hero", clase])


class Ficha(Gtk.Box):
    """Ficha con un dato: rótulo, valor y nota."""

    def __init__(self, rotulo, valor, nota):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=["card", "tile"])
        self.append(etiqueta(rotulo, "caption", "dim-label"))
        self._valor = etiqueta(valor, "tile-value")
        self.append(self._valor)
        self.append(etiqueta(nota, "caption", "dim-label"))

    def poner(self, valor, clase=None):
        self._valor.set_label(valor)
        self._valor.set_css_classes(["tile-value"] + ([clase] if clase else []))


def vaciar(caja):
    while hijo := caja.get_first_child():
        caja.remove(hijo)


def tamano(n):
    """Bytes en texto: «12,4 MB»."""
    for unidad in ("B", "kB", "MB", "GB"):
        if n < 1000 or unidad == "GB":
            cifra = f"{n:.0f}" if unidad in ("B", "kB") else f"{n:.1f}"
            return (cifra.replace(".", ",") if IDIOMA == "es" else cifra) + " " + unidad
        n /= 1000


def fecha(aaaammdd):
    a, m, d = aaaammdd[:4], aaaammdd[4:6], aaaammdd[6:]
    return f"{d}-{m}-{a}" if IDIOMA == "es" else f"{a}-{m}-{d}"


def duracion(segundos):
    """Segundos en texto: «1:02:03» o «12:48»."""
    h, resto = divmod(int(segundos), 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def _unir(aj, clave, poner):
    """Pone el valor actual y lo mantiene al día si el ajuste cambia desde otra página."""
    poner(aj[clave])
    aj.al_cambiar(lambda k: poner(aj[clave]) if k == clave else None)


def fila_interruptor(aj, clave, titulo, subtitulo=""):
    fila = Adw.SwitchRow(title=titulo, subtitle=subtitulo)
    _unir(aj, clave, fila.set_active)
    fila.connect("notify::active", lambda f, _p: aj.__setitem__(clave, f.get_active()))
    return fila


def fila_desplegable(aj, clave, titulo, opciones, subtitulo=""):
    """opciones: pares (valor, texto)."""
    valores = [v for v, _t in opciones]
    fila = Adw.ComboRow(title=titulo, subtitle=subtitulo,
                        model=Gtk.StringList.new([t for _v, t in opciones]))
    _unir(aj, clave, lambda v: fila.set_selected(valores.index(v)))
    fila.connect("notify::selected", lambda f, _p: aj.__setitem__(clave, valores[f.get_selected()]))
    return fila


def fila_segmentos(aj, clave, titulo, opciones, subtitulo=""):
    """Fila con dos o tres botones, de los que solo uno está pulsado."""
    fila = Adw.ActionRow(title=titulo, subtitle=subtitulo)
    caja = Gtk.Box(css_classes=["linked", "segmentos"], valign=Gtk.Align.CENTER)
    botones = {}
    for valor, texto in opciones:
        b = Gtk.ToggleButton(label=texto)
        if botones:
            b.set_group(next(iter(botones.values())))
        botones[valor] = b
        caja.append(b)
    _unir(aj, clave, lambda v: botones[v].set_active(True))
    for valor, b in botones.items():
        b.connect("toggled", lambda b, v=valor: aj.__setitem__(clave, v) if b.get_active() else None)
    fila.add_suffix(caja)
    return fila


def fila_texto(aj, clave, titulo, secreta=False):
    fila = (Adw.PasswordEntryRow if secreta else Adw.EntryRow)(title=titulo)

    def poner(v):
        if fila.get_text() != v:    # al escribir, no mover el cursor
            fila.set_text(v)
    _unir(aj, clave, poner)
    fila.connect("changed", lambda f: aj.__setitem__(clave, f.get_text()))
    return fila


def fila_archivo(app, clave, titulo):
    """Un archivo del equipo, que se puede quitar."""
    fila = Adw.ActionRow(title=titulo)
    quitar = boton(_("Quitar"), lambda: app.ajustes.__setitem__(clave, ""))
    fila.add_suffix(quitar)
    fila.add_suffix(boton(_("Elegir…"), lambda: app.elegir_archivo(clave, titulo)))

    def poner(v):
        fila.set_subtitle(GLib.markup_escape_text(v or _("Ninguno")))
        quitar.set_visible(bool(v))
    _unir(app.ajustes, clave, poner)
    return fila


ANCHO = 1000        # el que se intenta dar al contenido, en píxeles
MARGEN = 200        # hueco a cada lado cuando la ventana es ancha


def ancho(disponible):
    """El del contenido, como en AE-5 Control. En una ventana ancha deja MARGEN a cada lado; si así quedara
    más estrecho que ANCHO, usa ANCHO, y Adw.Clamp lo encoge si no cabe."""
    return max(ANCHO, disponible - 2 * MARGEN)
