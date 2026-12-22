# SPDX-License-Identifier: GPL-3.0-or-later
"""Versiones de yt-dlp, con un servidor local que hace de PyPI y de GitHub."""

import functools
import http.server
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from perseida import motor, versiones as V

DATOS = Path(__file__).with_name("datos")
SUMAS, FIRMA = (DATOS / "SHA2-256SUMS").read_bytes(), (DATOS / "SHA2-256SUMS.sig").read_bytes()


class Mudo(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_a):
        pass


class Firma(unittest.TestCase):
    def test_buena(self):
        self.assertTrue(V.firma_valida(SUMAS, FIRMA))

    def test_cualquier_cambio_la_invalida(self):
        self.assertFalse(V.firma_valida(SUMAS + b"\n", FIRMA))
        self.assertFalse(V.firma_valida(SUMAS.replace(b"a", b"b", 1), FIRMA))
        for i in [*range(0, 40), len(FIRMA) // 2, len(FIRMA) - 1]:
            if 3 + 6 + int.from_bytes(FIRMA[7:9], "big") <= i < len(FIRMA) - 514 + 0:
                continue        # datos que OpenPGP no firma: identificador de la clave y dos bytes de ayuda
            mala = bytearray(FIRMA)
            mala[i] ^= 1
            self.assertFalse(V.firma_valida(SUMAS, bytes(mala)), i)

    def test_basura(self):
        for mala in (b"", b"\x89", b"\x89\x00\x05\x04\x00\x01\x0a\x00", FIRMA[:-1], FIRMA + b"x", b"<html>"):
            self.assertFalse(V.firma_valida(SUMAS, mala))


class Versiones(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        web = self.web = self.tmp / "web"
        web.mkdir()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Mudo, directory=str(web)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        u = f"http://127.0.0.1:{srv.server_port}/"
        for p in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.tmp / "datos")}),
                  mock.patch.object(V, "LISTA", u + "lista.json"),
                  mock.patch.object(V, "DESCARGA", u + "{version}/{archivo}"),
                  mock.patch.object(V, "INCLUIDA", "2000.01.01")):    # para que la 2026.12.12 haya que bajarla
            p.start()
            self.addCleanup(p.stop)

    def publicar(self, version="2026.12.12"):
        d = self.web / version
        d.mkdir()
        (d / "SHA2-256SUMS").write_bytes(SUMAS)
        (d / "SHA2-256SUMS.sig").write_bytes(FIRMA)
        shutil.copy(motor.INCLUIDO, d / "yt-dlp")
        return d

    def test_lista(self):
        nombres = ["2026.12.6", "2026.12.10.232943.dev0", "2026.12.12", "2025.1.1", "2026.12.6.1", "2026.12.20"]
        (self.web / "lista.json").write_text(json.dumps({"versions": nombres, "files": [
            {"filename": f"yt_dlp-{n}.tar.gz", "yanked": n == "2026.12.20"} for n in nombres]}))
        self.assertEqual(V.lista_guardada(), ([], True))
        lista = ["2026.12.12", "2026.12.06.1", "2026.12.06", "2025.01.01"]
        self.assertEqual(V.consultar(), lista)
        self.assertEqual(V.lista_guardada(), (lista, False))

    def test_lista_estropeada_o_sin_conexion(self):
        for texto in ("<html>", "{}", '{"versions": [], "files": []}'):
            (self.web / "lista.json").write_text(texto)
            self.assertRaises(V.Fallo, V.consultar)
        (self.web / "lista.json").unlink()
        self.assertRaises(V.Fallo, V.consultar)

    def test_bajar_y_limpiar(self):
        self.publicar()
        V.bajar("2026.12.12")
        self.assertEqual(motor.version(V.ruta("2026.12.12")), "2026.12.12")
        self.assertEqual([p.name for p in V.carpeta().iterdir()], ["2026.12.12"])
        V.limpiar({"2026.12.12"})
        self.assertTrue(V.guardada("2026.12.12"))
        V.limpiar(set())
        self.assertFalse(V.guardada("2026.12.12"))

    def no_se_instala(self, version="2026.12.12"):
        self.assertRaises(V.Fallo, V.bajar, version)
        self.assertFalse(V.guardada(version))
        self.assertEqual(list(V.carpeta().iterdir()) if V.carpeta().exists() else [], [])

    def test_archivo_cambiado(self):
        d = self.publicar()
        with open(d / "yt-dlp", "ab") as f:
            f.write(b"x")
        self.no_se_instala()

    def test_sumas_cambiadas(self):
        d = self.publicar()
        (d / "SHA2-256SUMS").write_bytes(SUMAS + b"\n")
        self.no_se_instala()

    def test_version_con_otro_nombre(self):
        self.publicar("2026.12.20")
        self.no_se_instala("2026.12.20")


class Incluida(unittest.TestCase):
    def test_numero(self):
        self.assertEqual(motor.version(motor.INCLUIDO), V.INCLUIDA)


if __name__ == "__main__":
    unittest.main()
