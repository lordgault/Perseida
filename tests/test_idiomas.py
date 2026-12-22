# SPDX-License-Identifier: GPL-3.0-or-later
"""El inglés está completo y se elige según el sistema."""

import ast
import gettext
import string
import unittest
from pathlib import Path

from perseida import i18n

PAQUETE = Path(i18n.__file__).parent


def textos():
    """Todos los textos que el código pasa a _()."""
    for archivo in PAQUETE.rglob("*.py"):
        for n in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "_" and isinstance(n.args[0], ast.Constant):
                yield n.args[0].value


def huecos(texto):
    return {campo for _t, campo, _f, _c in string.Formatter().parse(texto) if campo is not None}


class Ingles(unittest.TestCase):
    def test_completo(self):
        catalogo = gettext.translation(i18n.DOMAIN, str(i18n.LOCALEDIR), ["en"])._catalog
        for texto in set(textos()):
            with self.subTest(texto):
                self.assertTrue(catalogo.get(texto))
                self.assertEqual(huecos(texto), huecos(catalogo[texto]))


class Eleccion(unittest.TestCase):
    def test_idioma(self):
        for entorno, esperado in (({"LANG": "es_ES.UTF-8"}, "es"), ({"LANG": "en_GB.UTF-8"}, "en"),
                                  ({"LANG": "de_DE.UTF-8"}, "en"), ({"LANG": "est_EE"}, "en"), ({}, "en"),
                                  ({"LANG": "en_US.UTF-8", "LC_MESSAGES": "es_MX"}, "es"),
                                  ({"LANGUAGE": "ca:es:en", "LANG": "ca_ES.UTF-8"}, "es")):
            self.assertEqual(i18n.idioma(entorno), esperado, entorno)


if __name__ == "__main__":
    unittest.main()
