# SPDX-License-Identifier: GPL-3.0-or-later
"""Idioma de la interfaz: español si es el del sistema; si no, inglés.

Los textos del código están en español. El inglés está en po/en.po y, compilado, en locale/en/;
tras cambiarlo: msgfmt -o perseida/locale/en/LC_MESSAGES/perseida.mo po/en.po
"""

import gettext
import os
from pathlib import Path

DOMAIN = "perseida"
LOCALEDIR = Path(__file__).resolve().parent / "locale"


def idioma(entorno=os.environ):
    """«es» o «en»: el primero de los dos en las preferencias del sistema; sin ninguno, «en»."""
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for codigo in entorno.get(variable, "").split(":"):
            if codigo[:2] in ("es", "en") and not codigo[2:3].isalpha():
                return codigo[:2]
    return "en"


IDIOMA = idioma()
_t = gettext.NullTranslations() if IDIOMA == "es" else gettext.translation(DOMAIN, str(LOCALEDIR), ["en"])


def _(text):
    return _t.gettext(text)
