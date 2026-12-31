# SPDX-License-Identifier: GPL-3.0-or-later
"""Las opciones de la 1.0, con descargas de verdad desde un servidor local. Necesita ffmpeg."""

import json
import shutil
import subprocess
import threading
import unittest
from pathlib import Path

from perseida import archivos, cola as C, config, motor, opciones
from tests.test_descargas import Base

LISTA = """<?xml version="1.0"?><rss version="2.0"><channel><title>Curso</title>
<item><title>A</title><link>{u}/a.mp4</link></item><item><title>B</title><link>{u}/b.mp4</link></item></channel></rss>"""


def datos(ruta, *mas):
    r = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams", *mas, str(ruta)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


class Avanzadas(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        (Path(cls.tmp.name) / "web" / "dos.rss").write_text(LISTA.format(u=cls.url))

    def baja(self, ruta="a.mp4", **cambios):
        d = self.nueva(ruta, **cambios)
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        return d

    def quedan(self):
        """Todo lo que hay en la carpeta de vídeos, también lo oculto."""
        v = self.d / "vídeos"
        return sorted(str(x.relative_to(v)) for x in v.rglob("*") if x.is_file())

    def analiza(self, **cambios):
        aj, fin = config.Ajustes(self.d / "x.json"), []
        for k, v in cambios.items():
            aj[k] = v
        enlace = self.url + "/dos.rss"
        motor.analizar(opciones.de_analisis(aj, enlace), enlace, lambda f, *a: self.avisos.put((f, a)), lambda *a: fin.append(a))
        self.esperar(lambda: fin)
        return fin[0][0]

    # ----- lo que fallaba en la 0.4 -----
    def test_recortar_nombres(self):
        d = self.baja(adicionales="--trim-filenames 20")
        self.assertEqual((d.estado, self.quedan()), (C.TERMINADA, ["a.mp4"]))

    def test_unir_lista(self):
        for cambios in ({"unir_lista": True, "lista": "si"}, {"adicionales": "--concat-playlist always", "lista": "si"}):
            shutil.rmtree(self.d / "vídeos", ignore_errors=True)
            (self.d / "ya.txt").unlink(missing_ok=True)
            d = self.baja("dos.rss", **cambios)
            self.assertEqual(d.estado, C.TERMINADA, d.detalle)
            v = self.d / "vídeos"
            largos = sorted(round(float(datos(v / n)["format"]["duration"])) for n in self.quedan())
            self.assertEqual(largos[-1], 8, self.quedan())

    def test_unir_lista_con_un_fallo_entrega_lo_bajado(self):
        d = self.baja("lista.rss", unir_lista=True, lista="si")
        self.assertEqual(d.estado, C.ERROR)
        self.assertEqual(len(self.quedan()), 2, self.quedan())
        self.assertEqual(len(d.archivos), 2)

    def test_solo_ensenan_datos(self):
        d = self.baja(adicionales="--list-formats")
        self.assertEqual(d.estado, C.OMITIDA)
        self.assertIn("solo enseña datos", d.mensaje)
        self.assertIn("mp4", d.detalle)

    def test_analizar_con_opciones_que_lo_impedian(self):
        for suelta in ("--max-downloads 1", "--max-downloads=1", "--version", "--mark-watched"):
            self.assertEqual(len(self.analiza(adicionales=suelta, lista="si")["entries"]), 2, suelta)

    # ----- lo nuevo -----
    def test_metadatos(self):
        textos = {"title": "Mi canción: parte 1 \\ 100 %", "artist": "Ñu, y otros", "album": "title", "genre": "Pop",
                  "date": "2026", "comment": "con %(id)s y (a|b)"}
        d = self.baja(datos=True, **{"meta_" + k: v for k, v in textos.items()})
        self.assertEqual(d.estado, C.TERMINADA, d.detalle)
        puestos = datos(d.archivos[0])["format"]["tags"]
        textos["comment"] = "con a y (a|b)"
        self.assertEqual({k: puestos.get(k) for k in textos}, textos)

    def test_cambiar_un_texto(self):
        d = self.baja(cambia_busca="a", cambia_por=r"x\1.y")
        self.assertEqual(Path(d.archivos[0]).name, "x⧹1.y.mp4")

    def test_nombre_propio_en_carpetas(self):
        self.baja(nombre="propio", plantilla="Curso/%(uploader)s/%(title)s", si_falta="Nadie")
        self.assertEqual(self.quedan(), ["Curso/Nadie/a.mp4"])

    def test_solo_lo_de_al_lado(self):
        d = self.baja(que_se_guarda="aparte", datos_aparte=True, enlace_aparte=True)
        self.assertEqual(d.estado, C.TERMINADA, d.mensaje + d.detalle)
        self.assertEqual(len(self.quedan()), 2, self.quedan())
        self.assertFalse([n for n in self.quedan() if n.endswith(".mp4")])
        self.assertEqual(self.baja().estado, C.TERMINADA)     # el vídeo no consta como descargado

    def test_audio(self):
        for formato, codec in (("alac", "alac"), ("vorbis", "vorbis")):
            d = self.baja(tipo="audio", audio=formato, no_repetir=False)
            self.assertEqual(d.estado, C.TERMINADA, d.detalle)
            self.assertEqual(datos(d.archivos[0])["streams"][0]["codec_name"], codec)

    def test_lista_al_reves(self):
        d = self.baja("dos.rss", lista="si", orden_lista="reves")
        self.assertEqual([Path(a).stem.lower() for a in d.archivos], ["b", "a"])

    def test_filtro_que_para_la_lista(self):
        d = self.baja("dos.rss", lista="si", filtro_titulo="a", filtro_incumple="parar")
        self.assertEqual((d.estado, len(d.archivos)), (C.TERMINADA, 1), d.mensaje + d.detalle)

    def test_sin_analizar_toma_el_titulo_del_archivo(self):
        aj = config.Ajustes(self.d / "ajustes.json")
        enlace = self.url + "/a.mp4"
        d = C.Descarga(enlace, enlace, opciones.argumentos(aj, self.d / "vídeos", self.d / "ya.txt"), "")
        self.cola.anadir(d)
        self.esperar(lambda: d.estado not in C.ACTIVAS)
        self.assertEqual(d.titulo, "a [a]")

    def test_cada_lista_a_su_carpeta_sin_analizarla(self):
        aj = config.Ajustes(self.d / "ajustes.json")
        aj["nombre"], aj["lista"] = "titulo", "si"
        for ruta, donde in (("dos.rss", "Curso/"), ("a.mp4", "")):
            shutil.rmtree(self.d / "vídeos", ignore_errors=True)
            aj["no_repetir"] = False
            d = C.Descarga("t", f"{self.url}/{ruta}", opciones.argumentos(aj, self.d / "vídeos", self.d / "ya.txt"), "", separa_listas=True)
            self.cola.anadir(d)
            self.esperar(lambda: d.estado not in C.ACTIVAS)
            self.assertEqual(d.estado, C.TERMINADA, d.detalle)
            self.assertTrue(all(n.startswith(donde) for n in self.quedan()), self.quedan())
            self.assertEqual(any("/" in n for n in self.quedan()), bool(donde))

    def test_nombre_de_la_carpeta(self):
        for titulo, nombre in (("Mariah Carey", "Mariah Carey"), ("Mariah Carey - Videos", "Mariah Carey"),
                               ("Mariah Carey - Topic - Releases", "Mariah Carey"), ("Uploads from Mariah Carey", "Mariah Carey"),
                               ("Album - Music Box", "Music Box"), ("Mariah Carey (Tracks)", "Mariah Carey"),
                               ("AC/DC: en vivo", "AC-DC_ en vivo"), ("A$AP Rocky", "A$AP Rocky"), ("../..", "-"), ("..", ""),
                               ("/etc", "-etc"), ("$HOME", "HOME"), ("~", ""), (".oculta", "oculta"), ("a\nb", "a b")):
            self.assertEqual(archivos.carpeta_de_lista(titulo), nombre, titulo)
        self.assertLessEqual(len(archivos.nombre_carpeta("ñ" * 300).encode()), 150)

    def test_informe(self):
        d = self.baja(informe="todo", agente="Perseida/prueba")
        self.assertEqual(d.estado, C.TERMINADA)
        self.assertIn("[debug]", d.informe)
        self.assertIn("Perseida/prueba", d.informe)
        self.assertNotIn("informe", d.a_json())

    @unittest.skipUnless(motor.finge_navegadores(), "falta curl_cffi")
    def test_hacerse_pasar_por_un_navegador(self):
        for navegador, senal in (("firefox", "Firefox/"), ("any", "Mozilla/")):
            d = self.baja(navegador_fingido=navegador, informe="todo", no_repetir=False)
            self.assertEqual(d.estado, C.TERMINADA, d.detalle)
            self.assertIn(senal, d.informe)

    def test_otro_programa(self):
        if not shutil.which("curl"):
            self.skipTest("falta curl")
        d = self.baja(descargador="curl")
        self.assertEqual((d.estado, self.quedan()), (C.TERMINADA, ["a.mp4"]), d.detalle)

    def test_todo_a_la_vez(self):
        d = self.baja(nombre_windows=True, fecha_web=True, atributos=False, datos_mkv=True, contenedor="mkv", reparar="force",
                      libres=True, comprobar_formatos=True, orden_formatos="res,fps", orden_forzado=True, codec="h264",
                      trozo="1M", bufer="16K", lentitud="1K", reintentos_disco="5", reintentos_web="2", faltan_fragmentos=True,
                      conexion_antigua=True, referencia="https://e.org/", hls_seguro=True, hls_partir=True,
                      sin_mpd_dinamico=True, js_remoto=True, lista_sin_esperar=True, fallos_lista="2")
        self.assertEqual(d.estado, C.TERMINADA, d.detalle)
        self.assertTrue(d.archivos[0].endswith("a.mkv"))


if __name__ == "__main__":
    unittest.main()
