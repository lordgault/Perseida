# Perseida

![Icono de Perseida](data/icons/hicolor/scalable/apps/io.github.lordgault.Perseida.svg)

**Español** · [English](#english)

Perseida es una interfaz gráfica para [yt-dlp](https://github.com/yt-dlp/yt-dlp), el programa de terminal que descarga vídeo y audio. Es para GNU/Linux.

![Ventana de Perseida con un vídeo listo para descargar](capturas/inicio.png)

> ⚠️ **Hecho con IA.** El código, la traducción, el icono y la documentación los ha escrito Claude, una IA de Anthropic, siguiendo las indicaciones de Patrick, autor del proyecto, que lo ha dirigido y probado en su PC. Revísalo antes de usarlo, como con cualquier programa.

Descarga solo contenido que tengas derecho a guardar.

## Qué hace

- Descarga vídeo en MP4, MKV, WebM o MOV, con la resolución que elijas, o solo el audio en MP3, AAC, M4A, Opus, Vorbis, FLAC, ALAC, WAV o el formato original.
- Busca vídeos por palabras en YouTube y otras webs, y añade varios enlaces de una vez.
- Baja solo los capítulos o los tramos que quieras, o guarda cada capítulo por separado. Para eso baja el vídeo entero y lo corta en tu equipo.
- Quita o marca los patrocinios y otros fragmentos de los vídeos de YouTube con [SponsorBlock](https://sponsor.ajay.app). De inicio está apagado.
- Descarga listas enteras o los vídeos que marques, en orden, al revés o al azar, y recuerda los que ya tienes. También puede unirlos en uno. Cada lista va a una carpeta con su nombre, que puedes cambiar.
- Filtra por título, fecha, duración, tamaño o edad, y puede parar al llegar a un número de vídeos o a uno que ya tengas.
- Graba directos. Si lo paras, guarda lo grabado hasta ese momento.
- Guarda subtítulos, carátula, capítulos y datos del vídeo. Puedes cambiar el título, el artista, el álbum y otros datos.
- Pone el nombre que quieras a los archivos, también en carpetas, y guarda aparte la descripción, los comentarios o la miniatura.
- Pone las descargas en cola. Si cancelas una, al reintentarla sigue por donde iba.
- Guarda los vídeos en tu carpeta Vídeos y los audios en Música. Puedes cambiar las dos.
- Avisa cuando sale una versión nueva de yt-dlp y la instala con un botón. Si falla, puedes volver a una anterior. Antes de usar una versión comprueba su firma.
- Usa las cookies de tu navegador, un archivo de cookies o un usuario y contraseña para los vídeos que piden iniciar sesión. Las contraseñas no se guardan.
- Permite poner un proxy, limitar la velocidad y elegir los reintentos, las pausas y el país que se dice a la web.
- Se hace pasar por un navegador en las webs que rechazan a yt-dlp.
- Tiene opciones propias para YouTube, X y otras webs.
- No sustituye los archivos que ya tengas: si el nombre existe, añade « (2)».
- Admite cualquier otra opción de yt-dlp escrita a mano, y enseña la orden equivalente en la terminal.

Lleva su propio yt-dlp: no usa ni cambia el que tengas instalado, ni su configuración. La interfaz sale en español si tu sistema está en español, y en inglés en los demás casos.

## Instalar

Descarga el archivo de la [última versión](https://github.com/lordgault/Perseida/releases/latest). Los tres formatos son para procesadores de 64 bits de Intel y AMD (x86_64).

### .deb (Ubuntu 26.04)

```
sudo apt install ./perseida_1.0_amd64.deb
```

Usa el ffmpeg de Ubuntu, que se instala solo si falta. Para quitarla: `sudo apt remove perseida`.

### Flatpak

```
flatpak install perseida-1.0-x86_64.flatpak
```

Necesita GNOME 51, que Flatpak descarga de Flathub si no lo tienes. Tiene permiso para usar internet y para escribir en tu carpeta personal y en otros discos (`/media`, `/run/media` y `/mnt`), para poder guardar donde elijas.

### AppImage

```
chmod +x perseida-1.0-x86_64.AppImage
./perseida-1.0-x86_64.AppImage
```

Usa Python 3.11, GTK 4 y libadwaita 1.5, o posteriores, de tu sistema. Si te faltan, instala `python3-gi`, `gir1.2-gtk-4.0` y `gir1.2-adw-1` (Ubuntu y Debian) o `python3-gobject`, `gtk4` y `libadwaita` (Fedora), o usa el Flatpak.

## Conexiones

Además de conectarse a las webs de las que descargas, Perseida consulta en pypi.org si hay una versión nueva de yt-dlp, como mucho cada 12 horas. Se puede apagar en la página «yt-dlp». Las versiones que elijas se bajan de GitHub. Si pones un proxy HTTP, estas consultas también pasan por él. Con uno SOCKS no pueden: Perseida no busca sola y te avisa antes de conectar.

## Cuentas y cookies

- YouTube no admite usuario y contraseña: hay que usar cookies.
- Leer las de Firefox funciona sin nada más. Chrome, Chromium y parecidos las guardan cifradas: en el `.deb` se instala `python3-secretstorage` para abrirlas; en el Flatpak pueden no leerse.
- También puede usar el archivo `.netrc`, si ya lo tienes, un certificado de cliente o la cuenta de un proveedor de televisión de Estados Unidos (Adobe Pass).
- El usuario y la contraseña solo se envían con los enlaces de la web que indiques, y se olvidan al cerrar.
- Es más seguro usar cookies que escribir claves en cabeceras. Si compartes el equipo con otras personas, evita usar tus cuentas para grabar directos: Perseida pide permiso antes.

## Opciones de yt-dlp

La 1.0 repasa todas las opciones de yt-dlp 2026.12.12, una por una. Las que no tienen control en la ventana son las que ejecutan otros programas, quitan una protección o solo sirven en la terminal. Se pueden escribir a mano en «Opciones adicionales».

## Para desarrolladores

### Abrirla desde el código

Necesita Python 3.11 o posterior, GTK 4 y libadwaita 1.5 o posterior. En Ubuntu son los paquetes `python3-gi`, `gir1.2-gtk-4.0` y `gir1.2-adw-1`.

```
/usr/bin/python3 -B -m perseida
```

También usa `ffmpeg` y, para YouTube, `deno` o `nodejs` del sistema, si se abre así. Para hacerse pasar por un navegador hace falta `curl_cffi` (de la 0.10 a la 0.17); los paquetes ya lo llevan.

Los ajustes se guardan en `~/.config/perseida/`; la lista de descargas, lo ya descargado y las versiones de yt-dlp que se bajen, en `~/.local/share/perseida/`; la caché de yt-dlp, en `~/.cache/perseida/`. Cada descarga trabaja en una carpeta oculta `.perseida-…` dentro de la de destino, que se borra al acabar o al vaciar la lista.

### Idiomas

Español e inglés, según el idioma del sistema. Los textos del código están en español y el inglés, en `po/en.po`. Tras cambiarlo:

```
msgfmt -o perseida/locale/en/LC_MESSAGES/perseida.mo po/en.po
```

### Construir los paquetes

```
APPIMAGETOOL=/ruta/a/appimagetool sh empaquetado/todos.sh [CARPETA]
```

Construye los tres en `~/perseida-build/paquetes/vX.Y` y, si se indica una carpeta, los copia allí. No instala nada. La primera vez baja deno (43 MB) y la última versión de ffmpeg (65 MB) de GitHub, y curl_cffi (14 MB) de pypi.org, y comprueba sus sumas. El Flatpak tarda varios minutos. Para construir uno solo está el `construir.sh` de cada carpeta de `empaquetado/`.

- `.deb`: para Ubuntu 26.04. Usa el ffmpeg de Ubuntu. Necesita `curl`, `python3` y `dpkg-deb`.
- AppImage: usa Python 3.11, GTK 4 y libadwaita 1.5 (o posteriores) del sistema. Necesita [appimagetool](https://github.com/AppImage/appimagetool/releases).
- Flatpak: usa GNOME 51, de Flathub. Necesita `flatpak`.

### Versiones de yt-dlp

La aplicación consulta en pypi.org qué versiones estables hay, al abrirse y como mucho cada 12 horas; se puede apagar en la página «yt-dlp». Cuando el usuario elige una, la baja de GitHub y comprueba la firma, la suma y que se abre antes de usarla.

### Pruebas

```
/usr/bin/python3 -B -m unittest discover -s tests -t .
```

Las de descarga usan un servidor local y necesitan ffmpeg. Las que comparan las opciones con yt-dlp se omiten si Python no lo encuentra: con `PYTHONPATH=perseida/piezas/yt-dlp` delante usan el incluido.

### Piezas incluidas

En `perseida/piezas/`:

- `yt-dlp` 2026.12.12, el archivo oficial de https://github.com/yt-dlp/yt-dlp/releases (Unlicense).
- `mutagen` 1.48.1, de https://pypi.org/project/mutagen/ (GPL-2.0 o posterior). yt-dlp lo usa para poner la carátula.

Los paquetes añaden:

- `deno` 2.9.10, el archivo oficial de https://github.com/denoland/deno/releases (MIT).
- `ffmpeg` y `ffprobe` (no en el `.deb`), de https://github.com/yt-dlp/FFmpeg-Builds (GPL-3.0 o posterior); la versión exacta y su código fuente se indican dentro del paquete, en `share/doc/perseida/copyright`.
- `curl_cffi` 0.17.1 (MIT), con `certifi` 2026.11.20 (MPL-2.0) y la parte compilada de `cffi` 2.1.1 (MIT-0), de pypi.org. yt-dlp lo usa para hacerse pasar por un navegador.

## Licencia y autoría

GPL-3.0 o posterior. Autor: Patrick. El código, la traducción y el icono los ha escrito Claude (IA). La AppImage y el Flatpak llevan ffmpeg, también GPL-3.0 o posterior; su código fuente se indica en las notas de cada versión.

Los fragmentos de patrocinios son datos de [SponsorBlock](https://sponsor.ajay.app), con licencia [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).

---

## English

Perseida is a graphical interface for [yt-dlp](https://github.com/yt-dlp/yt-dlp), the command-line program that downloads video and audio. It runs on GNU/Linux.

> ⚠️ **Made with AI.** The code, translation, icon and documentation were written by Claude, an AI by Anthropic, following the directions of Patrick, the author of the project, who directed it and tested it on his PC. Review it before using it, as with any program.

Only download content you have the right to keep.

### What it does

- Downloads video in MP4, MKV, WebM or MOV at the resolution you choose, or audio only in MP3, AAC, M4A, Opus, Vorbis, FLAC, ALAC, WAV or the original format.
- Searches for videos by words on YouTube and other sites, and adds several links at once.
- Downloads only the chapters or sections you want, or saves each chapter separately. To do so it downloads the whole video and cuts it on your computer.
- Removes or marks sponsors and other segments in YouTube videos with [SponsorBlock](https://sponsor.ajay.app). It is off by default.
- Downloads whole playlists or the videos you select, in order, reversed or at random, and remembers the ones you already have. It can also join them into one. Each playlist goes to a folder with its name, which you can change.
- Filters by title, date, length, size or age, and can stop after a number of videos or at one you already have.
- Records live streams. If you stop one, it saves what was recorded up to then.
- Saves subtitles, cover art, chapters and video details. You can change the title, artist, album and other fields.
- Names files the way you want, folders included, and saves the description, comments or thumbnail separately.
- Queues downloads. If you cancel one, retrying it picks up where it left off.
- Saves videos in your Videos folder and audio in Music. You can change both.
- Tells you when a new yt-dlp version is out and installs it with a button. If it fails, you can go back to an earlier one. It checks the signature of each version before using it.
- Uses your browser's cookies, a cookies file or a username and password for videos that require signing in. Passwords are not saved.
- Lets you set a proxy, limit the speed and choose retries, pauses and the country reported to the site.
- Poses as a browser on sites that reject yt-dlp.
- Has specific options for YouTube, X and other sites.
- Does not replace files you already have: if the name exists, it adds “ (2)”.
- Accepts any other yt-dlp option typed by hand, and shows the equivalent terminal command.

It includes its own yt-dlp: it does not use or change the one you have installed, or its configuration. The interface is in Spanish on Spanish systems and in English everywhere else.

### Install

Download the file from the [latest release](https://github.com/lordgault/Perseida/releases/latest). All three formats are for 64-bit Intel and AMD processors (x86_64).

- **.deb (Ubuntu 26.04):** `sudo apt install ./perseida_1.0_amd64.deb`. It uses Ubuntu's ffmpeg. To remove it: `sudo apt remove perseida`.
- **Flatpak:** `flatpak install perseida-1.0-x86_64.flatpak`. It needs GNOME 51, which Flatpak downloads from Flathub if you don't have it. It can use the internet and write to your home folder and other disks (`/media`, `/run/media` and `/mnt`), so you can save wherever you choose.
- **AppImage:** `chmod +x perseida-1.0-x86_64.AppImage`, then `./perseida-1.0-x86_64.AppImage`. It uses your system's Python 3.11, GTK 4 and libadwaita 1.5, or newer. If you don't have them, use the Flatpak.

### Connections

Besides the sites you download from, Perseida asks pypi.org whether there is a new yt-dlp version, at most every 12 hours. You can turn this off on the “yt-dlp” page. The versions you choose are downloaded from GitHub. If you set an HTTP proxy, these requests use it too. They cannot use a SOCKS one: Perseida does not check on its own and warns you before connecting.

### Accounts and cookies

- YouTube does not accept a username and password: use cookies.
- Firefox cookies work out of the box. Chrome, Chromium and similar browsers encrypt theirs: the `.deb` installs `python3-secretstorage` to open them; the Flatpak may not be able to read them.
- It can also use the `.netrc` file, if you already have one, a client certificate or a US TV provider account (Adobe Pass).
- Your username and password are only sent with links to the site you name, and are forgotten on closing.
- Cookies are safer than typing keys into headers. If you share your computer with other people, avoid using your accounts to record live streams: Perseida asks for permission first.

### yt-dlp options

Version 1.0 reviews every option of yt-dlp 2026.12.12, one by one. Those without a control in the window run other programs, remove a protection or only make sense in a terminal. You can type them by hand under “Additional options”.

### License

GPL-3.0 or later. The AppImage and the Flatpak include ffmpeg, also GPL-3.0 or later; the notes of each release say where its source code is.

Sponsor segments are data from [SponsorBlock](https://sponsor.ajay.app), licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
