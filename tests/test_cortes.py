# SPDX-License-Identifier: GPL-3.0-or-later
"""Cortes, SponsorBlock y conversión de verdad, con un vídeo, una web y un SponsorBlock locales. Necesita ffmpeg."""

import http.server
import json
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from perseida import cola as C, config, motor, opciones

CODIGO = "abcdefghijk"
CAPITULOS = [(0, 4, "Intro"), (4, 12, "Dos / dos"), (12, 20, "Tres")]
FRAGMENTOS = [{"category": "sponsor", "actionType": "skip", "segment": [6, 10], "videoDuration": 20, "description": ""}]


class Web(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_a):
        pass

    def do_GET(self):
        s = self.server
        s.visto.append(self.path)
        if self.path.startswith("/api/"):
            datos, estado = json.dumps([{"videoID": CODIGO, "segments": FRAGMENTOS}]).encode(), 200
        elif self.path.startswith("/roto/"):
            datos, estado = b"", 500
        else:
            datos, estado = (s.carpeta / self.path.strip("/")).read_bytes(), 200
        total, rango = len(datos), re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if rango:       # ffmpeg lo necesita para bajar solo un tramo
            a, b = int(rango[1]), int(rango[2] or total - 1)
            datos, estado = datos[a:b + 1], 206
        self.send_response(estado)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(datos)))
        if rango:
            self.send_header("Content-Range", f"bytes {a}-{b}/{total}")
        self.end_headers()
        try:
            self.wfile.write(datos)
        except OSError:
            pass


def sonda(ruta, *campos):
    return subprocess.run(["ffprobe", "-v", "error", "-of", "csv=p=0", *campos, str(ruta)],
                          capture_output=True, text=True, check=True).stdout.split("\n")[:-1]


def duracion(ruta):
    return float(sonda(ruta, "-show_entries", "format=duration")[0])


def codecs(ruta):
    return [c.strip(",") for c in sonda(ruta, "-show_entries", "stream=codec_name")]


@unittest.skipUnless(shutil.which("ffmpeg"), "falta ffmpeg")
class Cortes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        web = Path(cls.tmp.name) / "web"
        web.mkdir()
        # Un fotograma clave por segundo, para que los cortes rápidos también sean previsibles.
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x120:d=20:r=10", "-f", "lavfi", "-i",
                        "sine=d=20", "-c:v", "libx264", "-g", "10", "-c:a", "aac", "-movflags", "+faststart",
                        str(web / "v.mp4")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x120:d=1", "-frames:v", "1",
                        str(web / "m.png")], check=True)
        (web / "s.srt").write_text("1\n00:00:01,000 --> 00:00:03,000\nHola\n")
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
        cls.srv.daemon_threads = True
        cls.srv.carpeta, cls.srv.visto = web, []
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.info = {
            "id": CODIGO, "title": "Prueba", "extractor": "youtube", "extractor_key": "Youtube", "duration": 20,
            "webpage_url": cls.url + "/v.mp4", "thumbnails": [{"id": "0", "url": cls.url + "/m.png"}],
            "formats": [{"format_id": "0", "url": cls.url + "/v.mp4", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a"}],
            "subtitles": {"es": [{"url": cls.url + "/s.srt", "ext": "srt"}]},
            "chapters": [{"start_time": a, "end_time": b, "title": t} for a, b, t in CAPITULOS]}
        cls.ficha = Path(cls.tmp.name) / "ficha.json"
        cls.ficha.write_text(json.dumps(cls.info))

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=self.tmp.name))
        self.videos = self.d / "vídeos"
        self.srv.visto.clear()
        self.avisos = queue.Queue()
        self.cola = C.Cola(lambda f, *a: self.avisos.put((f, a)), lambda _d: None, self.d / "cola.json")

    def bajar(self, estado=C.TERMINADA, **cambios):
        aj = config.Ajustes(self.d / "ajustes.json")
        cambios = {"nombre": "titulo", "sb_servidor": self.url,
                   "adicionales": f"--load-info-json '{self.ficha}'", **cambios}
        for k, v in cambios.items():
            aj[k] = v
        # Sin enlace: yt-dlp lee la ficha, que hace de respuesta de YouTube.
        info = motor.resumir(self.info)
        d = C.Descarga("t", "", opciones.argumentos(aj, self.videos, self.d / "ya.txt", None, info), "", (),
                       opciones.tramos(aj, info), aj["corte_exacto"])
        self.cola.anadir(d)
        limite = time.monotonic() + 50
        while d.estado in C.ACTIVAS:
            f, a = self.avisos.get(timeout=max(0.01, limite - time.monotonic()))
            f(*a)
        self.assertEqual(d.estado, estado, d.detalle)
        return d

    def nombres(self):
        return sorted(p.name for p in self.videos.iterdir())

    def test_tramos_y_despues_el_entero(self):
        self.bajar(cortes="tramos", cortes_tramos="0:02-0:05, 0:15-")
        self.assertEqual(self.nombres(), ["Prueba 00.00.02-00.00.05.mp4", "Prueba 00.00.15-00.00.20.mp4"])
        for archivo, dura in zip(sorted(self.videos.iterdir()), (3, 5)):
            self.assertAlmostEqual(duracion(archivo), dura, delta=0.5)
            self.assertEqual(sonda(archivo, "-show_entries", "chapter=id"), [])
        self.bajar()        # un tramo no cuenta como el vídeo descargado
        self.assertAlmostEqual(duracion(self.videos / "Prueba.mp4"), 20, delta=0.5)

    def test_capitulos_elegidos_en_mp3(self):
        self.bajar(cortes="capitulos", cortes_capitulos="1,3", tipo="audio")
        self.assertEqual(self.nombres(), ["Prueba 00.00.00-00.00.04.mp3", "Prueba 00.00.12-00.00.20.mp3"])

    def test_un_tramo_no_usa_sponsorblock(self):
        self.bajar(cortes="tramos", cortes_tramos="5-15", sponsorblock=True, corte_exacto=True)
        self.assertAlmostEqual(duracion(next(self.videos.iterdir())), 10, delta=0.3)
        self.assertFalse(any("/api/" in v for v in self.srv.visto))

    def test_tramo_exacto_y_lo_que_lo_acompana(self):
        for tipo, codec in (("mp4", "h264"), ("mkv", "h264"), ("webm", "vp9")):
            with self.subTest(tipo):
                self.videos = self.d / tipo
                self.bajar(cortes="tramos", cortes_tramos="0:01.5-0:04", corte_exacto=True, contenedor=tipo,
                           recodificar=True, subtitulos=True, idiomas_subtitulos="es", subtitulos_dentro="no", miniatura_aparte=True)
                base = "Prueba 00.00.01-00.00.04"
                self.assertEqual(self.nombres(), sorted([f"{base}.{tipo}", base + ".es.srt", base + ".jpg"]))
                self.assertAlmostEqual(duracion(self.videos / f"{base}.{tipo}"), 2.5, delta=0.6)
                self.assertEqual(codecs(self.videos / f"{base}.{tipo}")[0], codec)
                self.assertIn("00:00:00,000 --> ", (self.videos / (base + ".es.srt")).read_text())

    def test_tramos_en_cada_audio(self):
        for tipo in ("mp3", "aac", "m4a", "opus", "flac", "wav", "best"):
            with self.subTest(tipo):
                self.videos = self.d / tipo
                self.bajar(cortes="tramos", cortes_tramos="2-5", tipo="audio", audio=tipo)
                self.assertAlmostEqual(duracion(next(self.videos.iterdir())), 3, delta=0.2)

    def test_tramo_ya_existente(self):
        for _vez in range(2):
            self.bajar(cortes="tramos", cortes_tramos="2-5")
        self.assertEqual(self.nombres(), ["Prueba 00.00.02-00.00.05 (2).mp4", "Prueba 00.00.02-00.00.05.mp4"])

    def test_tramos_guardados_por_la_0_3(self):
        nombre = opciones.con_sufijo(opciones.PLANTILLAS["titulo"], opciones.TRAMO)
        d = C.Descarga.de_json({"titulo": "t", "enlace": "https://a.es", "resumen": "", "estado": "cancelada", "archivos": [],
                                "mensaje": "", "detalle": "", "argumentos": [
                                    "--download-sections", "*1.000-2.500", "--download-sections", "*9.000-inf",
                                    "--force-keyframes-at-cuts", "-P", "/v", "-o", nombre]})
        self.assertEqual((d.tramos, d.exacto), ([(1, 2.5), (9, None)], True))
        self.assertEqual(d.argumentos, ["-P", "/v", "-o", opciones.PLANTILLAS["titulo"]])
        otra = C.Descarga.de_json(json.loads(json.dumps(d.a_json())))
        self.assertEqual((otra.tramos, otra.exacto), (d.tramos, d.exacto))

    def test_separar_capitulos(self):
        for _vez in range(2):
            self.bajar(partir_capitulos=True, no_repetir=False)
        una = ["Prueba - 001 Intro.mp4", "Prueba - 002 Dos ⧸ dos.mp4", "Prueba - 003 Tres.mp4", "Prueba.mp4"]
        self.assertEqual(self.nombres(), sorted(una + [n.replace("Prueba", "Prueba (2)") for n in una]))
        self.assertAlmostEqual(duracion(self.videos / una[1]), 8, delta=0.5)

    def test_quitar_capitulos(self):
        self.bajar(quitar_capitulos="INTRO, tres")
        self.assertAlmostEqual(duracion(self.videos / "Prueba.mp4"), 8, delta=0.5)

    def test_sponsorblock(self):
        self.bajar(sponsorblock=True, no_repetir=False)
        self.assertAlmostEqual(duracion(self.videos / "Prueba.mp4"), 16, delta=0.5)
        self.bajar(sponsorblock=True, sb_sponsor="marcar", capitulos=False)
        otro = self.videos / "Prueba (2).mp4"
        self.assertAlmostEqual(duracion(otro), 20, delta=0.5)
        self.assertIn("[SponsorBlock]: Sponsor", sonda(otro, "-show_entries", "chapter_tags=title"))

    def test_sponsorblock_no_responde(self):
        d = self.bajar(sponsorblock=True, sb_servidor=self.url + "/roto", adicionales=f"--load-info-json '{self.ficha}' --extractor-retries 0")
        self.assertIn("SponsorBlock", d.mensaje)
        self.assertEqual(self.nombres(), ["Prueba.mp4"])

    def test_sin_capitulos(self):
        self.bajar(capitulos=False)
        self.assertEqual(sonda(self.videos / "Prueba.mp4", "-show_entries", "chapter=id"), [])

    def test_tipos_de_archivo(self):
        d = self.bajar(C.ERROR, contenedor="webm", no_repetir=False)
        self.assertIn("MKV", d.mensaje)
        self.bajar(contenedor="webm", recodificar=True, no_repetir=False)
        self.assertEqual(codecs(self.videos / "Prueba.webm")[0], "vp9")
        for tipo in ("mov", "mp4"):     # aquí cabe: no se convierte
            self.bajar(contenedor=tipo, recodificar=True, no_repetir=False)
            self.assertIn("h264", codecs(self.videos / f"Prueba.{tipo}"))

    def test_subtitulos(self):
        self.bajar(subtitulos=True, idiomas_subtitulos="es", contenedor="webm", recodificar=True, no_repetir=False)
        self.assertIn("webvtt", codecs(self.videos / "Prueba.webm"))
        self.videos = self.d / "aparte"
        self.bajar(subtitulos=True, idiomas_subtitulos="es", subtitulos_dentro="no", subtitulos_formato="vtt")
        self.assertEqual(self.nombres(), ["Prueba.es.vtt", "Prueba.mp4"])

    def test_audio_y_miniatura(self):
        for tipo, codec in (("flac", "flac"), ("opus", "opus"), ("m4a", "aac"), ("wav", "pcm_s16le")):
            with self.subTest(tipo):
                self.videos = self.d / tipo
                self.bajar(tipo="audio", audio=tipo, calidad_audio="128K", miniatura_aparte=True,
                           miniatura_formato="webp", no_repetir=False)
                self.assertIn(codec, codecs(self.videos / f"Prueba.{tipo}"))
                self.assertEqual(self.nombres(), sorted([f"Prueba.{tipo}", "Prueba.webp"]))


if __name__ == "__main__":
    unittest.main()
