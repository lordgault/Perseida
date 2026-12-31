# SPDX-License-Identifier: GPL-3.0-or-later
"""Que no falte ninguna opción de yt-dlp: cada una tiene control, o está apuntada como que no lo lleva.

Si una versión nueva de yt-dlp añade opciones, esta prueba dice cuáles hay que repasar. Necesita encontrar yt_dlp:
PYTHONPATH=perseida/piezas/yt-dlp
"""

import optparse
import unittest

from perseida import config, opciones
from tests.test_opciones import ajustes, yt_dlp

# Con control desde antes de la 1.0.
ANTERIORES = """
--proxy --source-address --force-ipv4 --force-ipv6 --socket-timeout --xff --geo-verification-proxy
--playlist-items --no-playlist --yes-playlist --match-filters --date --datebefore --dateafter --min-filesize
--max-filesize --age-limit --download-archive --no-download-archive --max-downloads --break-on-existing
--concurrent-fragments --limit-rate --retries --fragment-retries --retry-sleep --download-sections --paths
--output --cookies --cookies-from-browser --write-thumbnail --sleep-requests --sleep-interval
--max-sleep-interval --format --format-sort --list-formats --merge-output-format --write-subs
--write-auto-subs --sub-langs --username --password --twofactor --video-password --extract-audio
--audio-format --audio-quality --remux-video --recode-video --embed-subs --embed-thumbnail --embed-metadata
--embed-chapters --convert-subs --convert-thumbnails --split-chapters --remove-chapters
--force-keyframes-at-cuts --sponsorblock-mark --sponsorblock-remove --sponsorblock-api --extractor-args
--live-from-start --wait-for-video --update --update-to --version
""".split()

# Con control en la 1.0: las pone alguno de los ajustes.
NUEVAS = """
--prefer-free-formats --check-formats --format-sort-force --audio-multistreams --video-multistreams
--keep-video --fixup --sub-format --sleep-subtitles --playlist-random --lazy-playlist --abort-on-error
--skip-playlist-after-errors --concat-playlist --break-match-filters --hls-use-mpegts --write-description
--write-info-json --write-comments --write-all-thumbnails --write-link --restrict-filenames
--windows-filenames --output-na-placeholder --mtime --xattrs --embed-info-json --skip-download
--parse-metadata --replace-in-metadata --sponsorblock-chapter-title --netrc --netrc-location --mark-watched
--client-certificate --client-certificate-key --client-certificate-password --ap-mso --ap-username
--ap-password --impersonate --throttled-rate --http-chunk-size --buffer-size --file-access-retries
--extractor-retries --abort-on-unavailable-fragments --legacy-server-connect --add-headers --downloader
--downloader-args --postprocessor-args --compat-options --use-extractors --ignore-dynamic-mpd
--hls-split-discontinuity --remote-components --verbose --print-traffic
""".split()

# Perseida hace lo mismo sin pasarla: buscar, varios enlaces, elegir subtítulos, largo del título…
DE_OTRA_FORMA = """
--default-search --batch-file --list-subs --trim-filenames --list-impersonate-targets --ap-list-mso
--rm-cache-dir
""".split()

# Sin control a propósito: ejecutan órdenes, quitan protecciones, las usa Perseida o son de terminal.
SIN_CONTROL = """
--exec --netrc-cmd --use-postprocessor --plugin-dirs --enable-file-urls --prefer-insecure
--no-check-certificates --force-overwrites --ignore-config --config-locations --js-runtimes --ffmpeg-location
--cache-dir --newline --progress --progress-template --progress-delta --print --dump-single-json
--flat-playlist --ignore-no-formats-error --load-info-json --help --quiet --simulate --dump-json
--print-to-file --console-title --color --encoding --bidi-workaround --list-extractors
--extractor-descriptions --list-thumbnails --dump-pages --write-pages --alias --preset-alias --ignore-errors
--break-per-input --force-write-archive --check-all-formats --format-sort-reset --write-url-link
--write-webloc-link --write-desktop-link --keep-fragments
""".split()

# Las que ya son el valor inicial, o lo ponen.
RARAS = set("""
--skip-unavailable-fragments --resize-buffer --continue --part --write-playlist-metafiles --clean-info-json
--post-overwrites --allow-dynamic-mpd
""".split())


@unittest.skipUnless(yt_dlp, "Python no encuentra yt-dlp")
class Catalogo(unittest.TestCase):
    def test_estan_todas(self):
        from yt_dlp.options import create_parser
        visibles = {o._long_opts[0]: o for g in create_parser().option_groups for o in g.option_list
                    if o.help != optparse.SUPPRESS_HELP}
        conocidas = [*ANTERIORES, *NUEVAS, *DE_OTRA_FORMA, *SIN_CONTROL]
        self.assertEqual(len(conocidas), len(set(conocidas)))
        self.assertEqual(set(conocidas) - set(visibles), set())
        # Las demás solo devuelven otra a su valor inicial («--no-…») o ya son el valor inicial.
        negativas = {n for n in visibles if n not in conocidas}
        raras = {n for n in negativas if not n.startswith("--no-")}
        self.assertEqual(raras, RARAS)

    def test_los_ajustes_ponen_las_nuevas(self):
        base = {k: True for k, v in config.INICIALES.items() if type(v) is bool}
        base.update(nombre="titulo", orden_formatos="res", codec="h264", pistas="todas", reparar="force", contenedor="mkv", subtitulos=True,
                    subtitulos_web="srt", pausa_subtitulos="1", orden_lista="azar", fallos_lista="3", filtro_titulo="a",
                    filtro_incumple="parar", si_falta="x", meta_title="a", cambia_busca="a", sponsorblock=True, sb_intro="marcar",
                    titulo_marcas="x", netrc_ruta="/x", cert_web="e.org", cert_archivo="/c", cert_llave="/k", cert_clave="p",
                    ap_web="e.org", ap_proveedor="Comcast_SSO", ap_usuario="u", ap_clave="p", navegador_fingido="any", agente="x",
                    lentitud="1K", trozo="1M", bufer="1K", reintentos_disco="1", reintentos_web="1", descargador="curl",
                    descargador_args="-s", ffmpeg_args="Merger:-y", compatibilidad="no-certifi", extractores="all", informe="todo")
        base["cortes"] = "entero"
        puestas = set()
        for cambios in ({}, {"orden_lista": ""}, {"fallos_lista": "1"}, {"que_se_guarda": "aparte"}):
            aj = ajustes(**{**base, **cambios})
            a = opciones.argumentos(aj, "/tmp/v", "/tmp/d") + opciones.credenciales(aj, "https://e.org/v")
            yt_dlp.parse_options([*a, "https://e.org/v"])
            puestas |= {x.partition("=")[0] for x in a if x.startswith("--")}
        self.assertEqual(set(NUEVAS) - puestas, set())


if __name__ == "__main__":
    unittest.main()
