# SPDX-License-Identifier: GPL-3.0-or-later
"""Filtros, directos, países y opciones por web, con el yt-dlp incluido y un servidor local. Necesita ffmpeg."""

import http.server
import json
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from perseida import cola as C, config, motor, opciones


def ajustes(**cambios):
    aj = config.Ajustes(Path("/no/existe/ajustes.json"))
    for clave, valor in cambios.items():
        aj[clave] = valor
    return aj


class Web(http.server.BaseHTTPRequestHandler):
    """Los archivos de su carpeta y «directo.m3u8», que avanza un trozo por segundo."""

    def log_message(self, *_a):
        pass

    def do_GET(self):
        s, nombre = self.server, self.path.strip("/")
        if nombre == "directo.m3u8":
            n = min(int(time.time() - s.inicio), 40)
            datos = "\n".join(["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:1", f"#EXT-X-MEDIA-SEQUENCE:{n}",
                               *(x for i in range(n, n + 4) for x in ("#EXTINF:1.0,", f"s{i:03}.ts"))]).encode() + b"\n"
        else:
            datos = (s.carpeta / nombre).read_bytes()
        self.send_response(200)
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        try:
            self.wfile.write(datos)
        except OSError:
            pass


@unittest.skipUnless(shutil.which("ffmpeg"), "falta ffmpeg")
class DeVerdad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        web = Path(cls.tmp.name) / "web"
        web.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x120:r=10", "-f", "lavfi", "-i", "sine",
                        "-t", "45", "-g", "10", "-c:v", "libx264", "-c:a", "aac", "-f", "hls", "-hls_time", "1",
                        "-hls_list_size", "0", "-hls_segment_filename", str(web / "s%03d.ts"), str(web / "todo.m3u8")], check=True)
        for n, fuente in (("v.mp4", ["testsrc=s=160x120:d=2"]), ("a.m4a", ["sine=d=2"])):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", *fuente, str(web / n)], check=True)
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
        cls.srv.daemon_threads, cls.srv.carpeta, cls.srv.inicio = True, web, time.time()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=self.tmp.name))
        self.videos = self.d / "vídeos"
        self.avisos = queue.Queue()
        self.cola = C.Cola(lambda f, *a: self.avisos.put((f, a)), lambda _d: None, self.d / "cola.json")

    def esperar(self, condicion, segundos=40):
        limite = time.monotonic() + segundos
        while not condicion():
            f, a = self.avisos.get(timeout=max(0.01, limite - time.monotonic()))
            f(*a)

    def ficha(self, **datos):
        ruta = self.d / "ficha.json"
        base = {"id": "x", "title": "Gatos & perros: \"uno\"", "extractor": "generic", "extractor_key": "Generic",
                "webpage_url": self.url + "/", "upload_date": "20260610", "duration": 600, "formats": [
                    {"format_id": "v", "url": self.url + "/v.mp4", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "filesize": 9_000_000},
                    {"format_id": "a", "url": self.url + "/a.m4a", "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "filesize": 2_000_000}]}
        ruta.write_text(json.dumps({k: v for k, v in {**base, **datos}.items() if v is not None}))
        return ruta

    def nueva(self, ruta, **cambios):
        cambios = {"no_repetir": False, "nombre": "titulo", **cambios}
        cambios["adicionales"] = f"--load-info-json '{ruta}' " + cambios.get("adicionales", "")
        d = C.Descarga("t", "", opciones.argumentos(ajustes(**cambios), self.videos, self.d / "ya.txt"), "")
        self.cola.anadir(d)
        return d

    def pasa(self, ruta, **cambios):
        d = self.nueva(ruta, **cambios)
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        self.assertIn(d.estado, (C.TERMINADA, C.OMITIDA), d.detalle)
        self.assertEqual(d.estado == C.TERMINADA, bool(d.archivos))
        return d.estado == C.TERMINADA

    def test_filtros(self):
        entera, vacia = self.ficha(), None
        for cambios, sale in (
                ({"filtro_titulo": "gatos & PERROS"}, 1), ({"filtro_titulo": ": \"uno\""}, 1), ({"filtro_titulo": "g.tos"}, 0),
                ({"filtro_sin_titulo": "perros"}, 0), ({"filtro_desde": "10-06-2026", "filtro_hasta": "2026-06-10"}, 1),
                ({"filtro_desde": "11-06-2026"}, 0), ({"filtro_dura_min": "10", "filtro_dura_max": "10:00"}, 1),
                ({"filtro_dura_min": "10:01"}, 0), ({"filtro_pesa_max": "10"}, 0), ({"filtro_pesa_max": "12M"}, 1),
                ({"filtro_pesa_min": "11,5", "filtro_sin_dato": "descartar"}, 0),
                ({"filtro_pesa_min": "10,5", "filtro_sin_dato": "descartar"}, 1),
                ({"filtro_titulo": "gatos", "adicionales": "--match-filters 'duration<5' --match-filters 'duration>5'"}, 1),
                ({"filtro_titulo": "loros", "adicionales": "--match-filters 'duration<5' --match-filters 'duration>5'"}, 0)):
            with self.subTest(cambios):
                self.assertEqual(self.pasa(entera, **cambios), bool(sale))
        vacia = self.ficha(upload_date=None, duration=None)
        for clave in ("filtro_desde", "filtro_dura_min"):
            valor = "01-01-2026" if clave == "filtro_desde" else "3"
            self.assertTrue(self.pasa(vacia, **{clave: valor}))
            self.assertFalse(self.pasa(vacia, **{clave: valor, "filtro_sin_dato": "descartar"}))
        self.assertFalse(self.pasa(self.ficha(age_limit=18), filtro_edad="12"))
        self.assertFalse(self.pasa(self.ficha(is_live=True), directos="no"))

    def test_un_solo_archivo_sin_suma(self):
        uno = self.ficha(formats=[{"format_id": "0", "url": self.url + "/v.mp4", "ext": "mp4", "vcodec": "avc1",
                                   "acodec": "mp4a", "filesize": 9_000_000}])
        self.assertTrue(self.pasa(uno, filtro_pesa_max="10", filtro_sin_dato="descartar"))
        self.assertFalse(self.pasa(uno, filtro_pesa_max="8"))

    def test_parar_en_repetido_y_maximo(self):
        for cambios in ({"maximo_videos": "1"}, {"no_repetir": True, "parar_en_repetido": True}):
            self.assertTrue(self.pasa(self.ficha(), **cambios))
        self.assertFalse(self.pasa(self.ficha(), no_repetir=True, parar_en_repetido=True))

    def directo(self, **cambios):
        ficha = self.ficha(is_live=True, title="Directo", formats=[
            {"format_id": "h", "url": self.url + "/directo.m3u8", "ext": "mp4", "protocol": "m3u8_native", "vcodec": "avc1", "acodec": "mp4a"}])
        self.srv.inicio = time.time()
        d = self.nueva(ficha, **cambios)
        self.esperar(lambda: d.en_directo)
        self.assertEqual(d.fase, "Grabando el directo")
        time.sleep(5)
        return d

    def test_parar_y_guardar(self):
        for cambios, final, pistas in (({}, ".mp4", ["h264", "aac"]), ({"contenedor": "webm"}, ".mkv", ["h264", "aac"]),
                                       ({"tipo": "audio"}, ".mp3", ["mp3"])):
            with self.subTest(final):
                self.videos = self.d / final[1:]
                d = self.directo(**cambios)
                self.cola.parar(d)
                self.esperar(lambda: d.estado not in C.ACTIVAS)
                self.assertEqual(d.estado, C.TERMINADA, d.detalle)
                archivo = Path(d.archivos[0])
                self.assertEqual((archivo.parent, archivo.suffix), (self.videos, final))
                r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name", "-of", "json",
                                    str(archivo)], capture_output=True, text=True, check=True)
                r = json.loads(r.stdout)
                self.assertGreater(float(r["format"]["duration"]), 3)
                self.assertEqual([p["codec_name"] for p in r["streams"]], pistas)
                self.assertEqual([p.name for p in self.videos.iterdir() if p.name.startswith(".")], [])

    def test_cancelar_un_directo(self):
        d = self.directo()
        self.cola.cancelar(d)
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        self.assertEqual((d.estado, d.archivos), (C.CANCELADA, []))


class Opciones(unittest.TestCase):
    def test_valores_malos(self):
        for malo in ({"filtro_desde": "31-02-2026"}, {"filtro_hasta": "ayer"}, {"filtro_dura_min": "a"}, {"filtro_pesa_max": "5 kilos"},
                     {"filtro_dura_min": "9", "filtro_dura_max": "8"}, {"maximo_videos": "0"}, {"filtro_edad": "-1"},
                     {"yt_idioma": "es;x=1"}, {"web_otras": "youtube"}, {"web_otras": "--exec:x"}):
            with self.subTest(malo), self.assertRaises(opciones.Fallo):
                opciones.argumentos(ajustes(**malo), "/v", "/r")

    def test_opciones_de_una_web_juntas(self):
        self.assertEqual(opciones.webs(ajustes(yt_idioma="es", yt_cliente="tv", x_via="legacy", web_otras="youtube:skip=dash a:b=c")),
                         ["--extractor-args", "youtube:lang=es;player_client=tv;skip=dash",
                          "--extractor-args", "twitter:api=legacy", "--extractor-args", "a:b=c"])

    def test_claves_de_una_web(self):
        aj = ajustes(web_otras="youtube:po-token=SECRETO;skip=dash", adicionales="--extractor-args=x:api_key=SECRETO")
        self.assertNotIn("SECRETO", opciones.orden_legible(aj, "/v", "/r", "https://a.es"))
        guardar = opciones.sin_secretos(opciones.argumentos(aj, "/v", "/r"))
        self.assertNotIn("SECRETO", " ".join(guardar))
        self.assertIn("youtube:skip=dash", guardar)
        for clave in ("web_otras", "adicionales"):
            self.assertNotIn("SECRETO", config.FILTROS[clave](aj[clave]))

    def test_esperar_solo_si_no_ha_empezado(self):
        aj = ajustes(directo_esperar=True)
        self.assertNotIn("--wait-for-video", opciones.argumentos(aj, "/v", "/r", None, {"live_status": "not_live"}))
        self.assertIn("--wait-for-video", opciones.argumentos(aj, "/v", "/r", None, {"live_status": "is_upcoming"}))

    def test_paises(self):
        try:
            from yt_dlp.utils import GeoUtils
        except ImportError:
            self.skipTest("yt-dlp no está instalado")
        self.assertEqual(set(config.PAISES) - set(GeoUtils._country_ip_map), set())


if __name__ == "__main__":
    unittest.main()
