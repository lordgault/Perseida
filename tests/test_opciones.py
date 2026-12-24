# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas sin ventana. Desde la carpeta del código: python3 -B -m unittest discover -s tests -t ."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path

from perseida import config, opciones

try:
    import yt_dlp
except ImportError:
    yt_dlp = None


def ajustes(**cambios):
    aj = config.Ajustes(Path("/no/existe/ajustes.json"))
    for clave, valor in cambios.items():
        aj[clave] = valor
    return aj


def args(aj, formato=None):
    return opciones.argumentos(aj, "/tmp/mis vídeos", "/tmp/d.txt", formato)


class Opciones(unittest.TestCase):
    def test_audio_sin_opciones_de_video(self):
        a = args(ajustes(tipo="audio", audio="mp3", subtitulos=True))
        self.assertIn("-x", a)
        self.assertNotIn("-S", a)
        self.assertNotIn("--write-subs", a)

    def test_mejor_resolucion_no_pone_limite(self):
        self.assertNotIn("-S", args(ajustes(resolucion="")))

    def test_formato_exacto(self):
        a = args(ajustes(), {"id": "137", "tipo": "video"})
        self.assertEqual(a[a.index("-f") + 1], "137+ba/137")
        self.assertNotIn("-S", a)

    def test_indices(self):
        self.assertEqual(opciones.indices("1:3, 5", 9), {1, 2, 3, 5})
        self.assertEqual(opciones.indices("7:", 9), {7, 8, 9})
        self.assertEqual(opciones.indices("2-3", 9), {2, 3})
        self.assertEqual(opciones.indices("", 2), {1, 2})
        self.assertIsNone(opciones.indices("1:10:2", 9))
        for e in ({1, 2, 3, 5}, {2}, set(range(1, 10))):
            self.assertEqual(opciones.indices(opciones.texto_indices(e, 9), 9), e)

    def test_adicionales(self):
        self.assertIn("a b", args(ajustes(adicionales='--limit-rate 5M --proxy "a b"')))
        with self.assertRaises(ValueError):
            args(ajustes(adicionales='--proxy "a'))

    def test_orden_legible_equivale_a_los_argumentos(self):
        import shlex
        aj = ajustes(subtitulos=True, elementos_lista="1:5", adicionales="--limit-rate 5M", proxy="h:1", pausa="1,5")
        texto = opciones.orden_legible(aj, "/tmp/mis vídeos", "/tmp/d.txt", "https://e.org/?a=1&b=2")
        self.assertEqual(shlex.split(texto.replace("\\\n", ""))[2:],
                         args(aj) + ["--", "https://e.org/?a=1&b=2"])

    def test_red(self):
        a = args(ajustes(limite="4,2M", reintentos="infinite", ip="4", pausa="1", pausa_maxima="3", tiempo_maximo="20"))
        for opcion, valor in (("--limit-rate", "4.2M"), ("--retries", "infinite"), ("--max-sleep-interval", "3"),
                              ("--socket-timeout", "20")):
            self.assertEqual(a[a.index(opcion) + 1], valor)
        self.assertIn("--force-ipv4", a)
        for malo in ({"limite": "mucho"}, {"fragmentos": "0"}, {"pausa_maxima": "3"}, {"pausa": "5", "pausa_maxima": "3"},
                     {"tiempo_maximo": "0"}, {"reintentos": "--exec"}, {"cookies": "archivo"}):
            with self.assertRaises(opciones.Fallo):
                args(ajustes(**malo))

    @unittest.skipIf(yt_dlp is None, "yt-dlp no está instalado")
    def test_yt_dlp_acepta_todas_las_combinaciones(self):
        claves = [k for k in config.OPCIONES if not k.startswith("cookies")]
        for valores in itertools.product(*(config.OPCIONES[k] for k in claves)):
            for marcado in (True, False):
                aj = ajustes(**dict(zip(claves, valores)), elementos_lista="1:5, 8" if marcado else "",
                             **{k: marcado for k, v in config.INICIALES.items() if type(v) is bool})
                r = yt_dlp.parse_options(args(aj) + ["--", "https://ejemplo.org/v"])
                self.assertEqual(r.urls, ["https://ejemplo.org/v"])


class Guardado(unittest.TestCase):
    def test_ida_y_vuelta(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "sub" / "a.json"
            aj = config.Ajustes(ruta)
            aj["tipo"] = "audio"
            aj.guardar()
            self.assertEqual(config.Ajustes(ruta)["tipo"], "audio")

    def test_nombre_de_las_primeras_pruebas(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "a.json"
            ruta.write_text('{"nombre": "titulo", "carpeta": "/x"}')
            aj = config.Ajustes(ruta)
            self.assertEqual((aj["nombre"], aj["carpeta"]), ("id", "/x"))
            aj["nombre"] = "titulo"         # elegido ahora: se respeta
            aj.guardar()
            self.assertEqual(config.Ajustes(ruta)["nombre"], "titulo")

    def test_archivo_estropeado_o_con_valores_malos(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "a.json"
            for texto in ("{", "[]", json.dumps({"tipo": "otro", "miniatura": "si", "sobra": 1})):
                ruta.write_text(texto)
                self.assertEqual(config.Ajustes(ruta)._valores, config.INICIALES)


if __name__ == "__main__":
    unittest.main()
