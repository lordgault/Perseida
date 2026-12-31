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
    def _combinaciones(self, parte):
        valores = [(k, v) for k, vs in config.OPCIONES.items() if not k.startswith("cookies") for v in vs]
        marcas = [k for k, v in config.INICIALES.items() if type(v) is bool]
        info = {"duration": 60, "chapters": [{"title": "a", "start_time": 0, "end_time": 30}]}
        for (k1, v1), (k2, v2) in itertools.islice(itertools.combinations(valores, 2), parte, None, 4):      # cada valor con cada otro
            if k1 == k2 or (k1.startswith("sb_") and k2.startswith("sb_")):
                continue
            for marcado in (True, False):
                aj = ajustes(**{**{k: marcado for k in marcas}, "elementos_lista": "1:5, 8" if marcado else "",
                                "quitar_capitulos": "a*(b, c" if marcado else "", "cortes_capitulos": "1",
                                "cortes_tramos": "1-2", "nombre": "id", "miniatura_aparte": True, k1: v1, k2: v2})
                if aj["nombre"] == "propio":
                    aj["plantilla"] = "%(uploader)s/%(title)s"
                r = yt_dlp.parse_options(opciones.argumentos(aj, "/tmp/mis vídeos", "/tmp/d.txt", None, info)
                                         + ["--", "https://ejemplo.org/v"])
                self.assertEqual(r.urls, ["https://ejemplo.org/v"])

    # En cuatro partes, para poder pasarlas a la vez.
    def test_yt_dlp_acepta_las_combinaciones_1(self):
        self._combinaciones(0)

    def test_yt_dlp_acepta_las_combinaciones_2(self):
        self._combinaciones(1)

    def test_yt_dlp_acepta_las_combinaciones_3(self):
        self._combinaciones(2)

    def test_yt_dlp_acepta_las_combinaciones_4(self):
        self._combinaciones(3)

    def test_tramos(self):
        leer = opciones.leer_tramos
        self.assertEqual(leer("1:20-3:45, 10:00-; -5"), [(80, 225), (600, None), (0, 5)])
        self.assertEqual(leer("1:02:03–1:02:04.5"), [(3723, 3724.5)])
        self.assertEqual(leer("5-90", 60), [(5, None)])
        self.assertEqual(leer("5-9, 5.2-9.3"), [(5, 9)])        # tendrían el mismo nombre
        for malo in ("", "5", "-", "9-5", "a-b", "5-6-7", "1:2:3:4-", "*5-9"):
            with self.assertRaises(opciones.Fallo, msg=malo):
                leer(malo)
        with self.assertRaises(opciones.Fallo):
            leer("70-80", 60)

    def test_cuando_no_se_puede_cortar(self):
        base = dict(cortes="tramos", cortes_tramos="5-9")
        self.assertNotIn("--download-sections", args(ajustes(**base)))     # se baja entero
        self.assertEqual(opciones.tramos(ajustes(**base, proxy="socks5://h:1")), [(5, 9)])
        for malo, info in (({"cortes": "capitulos"}, None), ({}, {"entries": []}), ({}, {"live_status": "is_live"})):
            with self.assertRaises(opciones.Fallo, msg=malo):
                opciones.argumentos(ajustes(**{**base, **malo}), "/tmp", "/tmp/d", None, info)

    def test_sponsorblock(self):
        a = args(ajustes(sponsorblock=True, sb_intro="marcar", sb_servidor="https://otro.org"))
        for opcion, valor in (("--sponsorblock-remove", "sponsor"), ("--sponsorblock-mark", "intro"),
                              ("--sponsorblock-api", "https://otro.org")):
            self.assertEqual(a[a.index(opcion) + 1], valor)
        self.assertNotIn("--sponsorblock-remove", args(ajustes()))
        for malo in ("--exec", "http://otro.org", "ftp://otro.org"):
            with self.assertRaises(opciones.Fallo, msg=malo):
                args(ajustes(sponsorblock=True, sb_servidor=malo))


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
