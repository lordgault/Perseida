# SPDX-License-Identifier: GPL-3.0-or-later
"""Analiza y descarga de verdad con el yt-dlp incluido, desde un servidor local. Necesita ffmpeg."""

import functools
import http.server
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from perseida import cola as C, config, motor, opciones

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Curso</title>
<item><title>Clase 1</title><link>{u}/a.mp4</link></item>
<item><title>Clase 2</title><link>{u}/noexiste.mp4</link></item>
<item><title>Clase 3</title><link>{u}/b.mp4</link></item></channel></rss>"""


class Servidor(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def copyfile(self, origen, destino):
        if "lento" not in self.path:
            return super().copyfile(origen, destino)
        while trozo := origen.read(20000):
            destino.write(trozo)
            time.sleep(0.05)


@unittest.skipUnless(shutil.which("ffmpeg"), "falta ffmpeg")
class Descargas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        web = Path(cls.tmp.name) / "web"
        web.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=4", "-f", "lavfi", "-i",
                        "sine=d=4", "-c:v", "libx264", "-b:v", "4M", "-minrate", "4M", "-maxrate", "4M", "-bufsize", "4M",
                        "-x264-params", "nal-hrd=cbr", "-c:a", "aac", str(web / "a.mp4")], check=True)
        for n in ("b", "lento"):
            shutil.copy(web / "a.mp4", web / f"{n}.mp4")
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Servidor, directory=str(web)))
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"
        (web / "lista.rss").write_text(RSS.format(u=cls.url))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=self.tmp.name))
        self.avisos = queue.Queue()
        self.cola = C.Cola(lambda f, *a: self.avisos.put((f, a)), lambda _d: None, self.d / "cola.json")

    def esperar(self, condicion, segundos=40):
        limite = time.monotonic() + segundos
        while not condicion():
            f, a = self.avisos.get(timeout=max(0.01, limite - time.monotonic()))
            f(*a)

    def nueva(self, ruta, **cambios):
        aj = config.Ajustes(self.d / "ajustes.json")
        aj["nombre"] = "titulo"
        for k, v in cambios.items():
            aj[k] = v
        d = C.Descarga(ruta, f"{self.url}/{ruta}",
                       opciones.argumentos(aj, self.d / "vídeos", self.d / "ya.txt") + motor.SEGUIMIENTO, "")
        self.cola.anadir(d)
        return d

    def analizar(self, enlace):
        fin = []
        motor.analizar(["--no-playlist"], enlace, lambda f, *a: self.avisos.put((f, a)), lambda *a: fin.append(a))
        self.esperar(lambda: fin)
        return fin[0]

    def test_analizar(self):
        info, _e = self.analizar(self.url + "/a.mp4")
        self.assertEqual(info["title"], "a")
        info, _e = self.analizar(self.url + "/lista.rss")
        self.assertEqual(len(info["entries"]), 3)
        info, errores = self.analizar("--version")      # un enlace nunca pasa por opción
        self.assertIsNone(info)
        self.assertEqual(motor.explicar(errores), "yt-dlp no reconoce este enlace")

    def test_video_y_repetido(self):
        d = self.nueva("a.mp4")
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        self.assertEqual((d.estado, d.detalle), (C.TERMINADA, ""))
        self.assertEqual(Path(d.archivos[0]), self.d / "vídeos" / "a.mp4")
        self.assertTrue(Path(d.archivos[0]).exists())
        otra = self.nueva("a.mp4")
        self.esperar(lambda: otra.estado not in C.ACTIVAS)
        self.assertEqual(otra.estado, C.OMITIDA)
        Path(d.archivos[0]).unlink()
        self.cola.reintentar(otra)
        self.esperar(lambda: otra.estado not in C.ACTIVAS)
        self.assertEqual(otra.estado, C.TERMINADA)
        self.assertTrue(Path(otra.archivos[0]).exists())

    def test_mp3(self):
        d = self.nueva("a.mp4", tipo="audio")
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        self.assertEqual((d.estado, Path(d.archivos[0]).name), (C.TERMINADA, "a.mp3"))

    def test_lista_con_un_error(self):
        d = self.nueva("lista.rss")
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        self.assertEqual((d.estado, len(d.archivos)), (C.ERROR, 2))
        self.assertIn("404", d.mensaje)
        self.assertTrue(d.parte.startswith("3 de 3"), d.parte)
        self.assertNotIn("UDF", d.detalle)

    def test_cancelar_y_seguir(self):
        d, otra = self.nueva("lento.mp4"), self.nueva("b.mp4")
        self.assertEqual((d.estado, otra.estado), (C.CURSO, C.ESPERA))
        self.esperar(lambda: d.fraccion and d.fraccion > 0.1)
        self.cola.cancelar(d)
        self.esperar(lambda: d.estado == C.CANCELADA)
        self.esperar(lambda: otra.estado == C.TERMINADA)
        self.assertTrue(list((self.d / "vídeos").glob("lento*.part")))
        self.cola.reintentar(d)
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        self.assertEqual(d.estado, C.TERMINADA)

    def test_historial(self):
        d = self.nueva("lento.mp4")
        self.esperar(lambda: d.fraccion)
        self.cola.cerrar()
        leida = C.Cola(None, None, self.d / "cola.json").lista
        self.assertEqual([(x.titulo, x.estado) for x in leida], [("lento.mp4", C.CANCELADA)])
        self.cola.ruta.write_text('{"descargas": [{"titulo": 1}, 7]}')
        self.assertEqual(C.Cola(None, None, self.cola.ruta).lista, [])
