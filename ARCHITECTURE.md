# Architecture

Notes for anyone working on the code. To run or build the program, see
[README.md](README.md).

The structure follows Elysian Player: pywebview draws a page with WebView2,
Python owns all state, and the page polls a small snapshot.

## Layout

| File | Role |
|------|------|
| `run.py` | Entry point. |
| `english_reader/host.py` | Creates the window, starts pywebview. |
| `english_reader/api.py` | The object pywebview exposes to JavaScript. All state, and the worker thread. |
| `english_reader/importer.py` | Turns files into pages of text: text, PDF (text layer or OCR per page), pictures, Word, e-book, HTML. Natural name order for folders and multiple files. |
| `english_reader/ocr.py` | The OCR engines: Windows OCR (winocr) and, if installed, the Tesseract program run as a separate process. Picks one and returns a `Recognizer`. |
| `english_reader/cleanup.py` | Tidies page text: running headers and footers, page numbers, split words, wrapped lines. |
| `english_reader/translate.py` | Splits text and translates it through Microsoft, Google, or Google's web page, falling back between them. |
| `english_reader/voices.py` | The voice list: online (edge-tts) and Windows (SAPI through PowerShell). |
| `english_reader/synth.py` | Turns English text into an MP3 (online voice) or WAV (Windows voice). |
| `english_reader/player.py` | Playback on just_playback (miniaudio). |
| `english_reader/settings.py` | The settings file, with validation. |
| `english_reader/single_instance.py` | One copy at a time; raises the running window. |
| `english_reader/web/` | `index.html`, `style.css`, `app.js`. The whole interface. |

## One source of truth

Application state lives on the Python side. The page sends requests and
polls `get_tick()`, a small snapshot: the state (`idle`, `translating`,
`synthesizing`, `importing`), the status message, the import progress, whether
audio is playing or paused, the position and duration, and three revision
numbers. The English text, the imported text and the voice list are bigger,
so the page fetches them (`get_english()`, `get_imported()`, `get_voices()`)
only when their revision number changes.

The poll runs every 150 ms while working or playing, 600 ms otherwise, and
2 s when the window is hidden. Playback runs inside the audio engine and is
unaffected by the polling rate.

Nothing on the bridge waits for the network, a voice or the disk.
`speak()` and `translate_text()` validate the request, bump a generation
number and queue a job for the single worker thread, then return at once.

## Jobs, cancelling and staleness

Every request and every cancel bumps `Api._gen`. A job carries the number it
was queued under; at each step the worker compares it to the current one and
throws its result away if they differ. That is what makes **Stop** and "a
newer Speak" safe: an older job that is still running can finish, but it can
never play, change the English text or change the status line. Cancelling
also kills a running PowerShell voice process (`SynthJob.cancel()`); an online
request cannot be interrupted and is simply discarded when it returns.

Two small caches avoid repeating work: the last translation (keyed by text and
source language) and the last audio file (keyed by English text, voice and
speed). Changing only the voice reuses the translation; speaking the same
thing again replays the file.

## Importing files

`open_files()`, `open_folder()` and `import_paths()` (called with the paths
of dropped files, by the drop handler in `host.py`) queue an `import` job on
the same worker and generation counter as speaking, so Stop cancels an import
and a stale import can never replace the text. `importer.import_files()` reads
the files in order and reports `(done, total, label)` per page; it checks the
cancel flag before every page.

A PDF page is read from its text layer (pypdfium2) if it has at least 25
letters or digits, and otherwise drawn at 300 dpi and sent to the OCR engine.
The engine is created the first time a page needs it, so text-only imports
never touch OCR. Pictures and multi-page TIFFs are always OCRed. The result
is a list of pages, not one string, because `cleanup.clean_pages()` finds a
running header or page number by seeing the same line near the edge of many
pages. Text from PDFs and pictures is cleaned automatically (a setting);
plain text, Word, e-book and HTML imports are left as they are.

Dropped files arrive on the Python side: pywebview adds
`pywebviewFullPath` to each file of a DOM drop event, which a page cannot see.
The page only clears its highlight.

## Translation

`translate.py` has three services, each a small class with a `limit` (the
largest request it takes) and a `translate()` that raises `ProviderError`:

* **Microsoft**: the translator built into Microsoft Edge. It gets a short-lived
  sign-in token from `edge.microsoft.com` (kept for 8 minutes, refreshed once
  on a 401) and posts the text to `api-edge.cognitive.microsofttranslator.com`.
* **Google**: the JSON endpoint on `translate.googleapis.com` (`client=gtx`).
* **Google (web page)**: `deep-translator`, which reads translate.google.com.

A `ProviderError` has a kind: `blocked` (HTTP 403, 429 or 503, or
deep-translator's `TooManyRequests`), `network` (could not connect, timed
out, proxy or certificate error) or `other`.

Text is first cut into pieces of up to 8000 characters (`split_for_translation`,
which keeps line breaks), and each service cuts a piece up again to its own
limit. Requests to a service are at least `MIN_GAP_S` apart. For each piece,
`_translate_piece` tries the services in order, moving to the next the moment
one fails. The order is Microsoft, Google, Google (web page) in Automatic mode
with the service that last worked moved to the front, or just the chosen
service's group when Settings forces one. Only when every service has failed,
and at least one said `blocked`, does it wait (`RETRY_WAITS_S`) and go round
again; if they all just could not connect, waiting would not help and it stops
at once. While waiting, a `progress` callback puts a message on the status
line, and the wait is broken into short steps so **Stop** or a newer request
ends it at once. When nothing works, `failure_message()` says whether the
services were refusing the network or could not be reached, and lists each
service's own reason.

## Voices and synthesis

Both kinds of voice end in an audio file that the same player opens, so
playback, seeking and saving behave the same for every voice.

The Windows voices go through PowerShell and `System.Speech`, with no extra
Python dependency. The voice name, rate and file paths are passed in
environment variables (`ER_VOICE`, `ER_RATE`, `ER_TEXT`, `ER_OUT`) and the
script text is a fixed constant, so nothing the person pastes is ever part of
a command. The text itself goes through a temporary UTF-8 file. The child
process is started with `CREATE_NO_WINDOW` so the windowed exe never flashes a
console.

The online voice list is cached in `edge_voices.json`. On a first launch with
no network and no cache, a short built-in list is shown so the drop-down is
never empty.

If an online voice fails and the fallback setting is on, the worker retries
once with the first Windows voice and says so in the status line.

## Bridge surface

pywebview builds `window.pywebview.api` by walking the public attributes of
the object. Anything that is not a method meant for JavaScript therefore has a
leading underscore. `Api._JS_BRIDGE` lists what JavaScript may call and
`Api._HOST_PUBLIC` lists the host-side entry points. `_assert_bridge_surface()`
runs at startup and refuses to launch if the public surface is anything else.

## Window

The window uses the native title bar (not a frameless one), so resizing,
snapping and the minimise, maximise and close buttons are Windows' own. The
title bar's light or dark appearance is set through `DwmSetWindowAttribute`
(`Api.apply_titlebar`) to match the page theme.

The page applies a saved theme before first paint: an inline script in
`index.html` reads it from `localStorage` and sets `data-theme`. This needs
the window's storage to persist, which is why `host.py` starts pywebview with
`private_mode=False` and a `storage_path`.

## Status messages

`get_tick()` carries the backend's message. The page also has its own
(an empty request, a failed file open). The poll redraws the status line on
every tick, so a page-side message is held in `S.local` until the backend has
a status of its own or eight seconds pass (`localMsg()` in `app.js`).
When there is no message at all, the page derives "Playing.", "Paused." or
"Ready." from the playback state, so a finished reading never claims to still
be playing.

## Build

`BUILD_EXE.bat` is Elysian Player's build with this program's dependencies:
exactly Python 3.13.12, a fresh `.venv` every run, pinned requirements, and
PyInstaller on the command line with no `.spec` file. `english_reader\web` is
bundled as data, and the modules loaded through imports PyInstaller cannot
always follow (`webview`, `edge_tts`, `deep_translator`, `aiohttp`) are
collected explicitly, as are `pypdfium2` and `pypdfium2_raw` (PDFium's DLL)
and `winocr`. The `winrt` packages Windows OCR uses ship their own PyInstaller
hook.

## Licenses of what is used

English Reader is MIT. The libraries it bundles are compatible with that:
pypdfium2 (BSD-3-Clause / Apache-2.0, bundles PDFium), Pillow (MIT-CMU),
winocr and the winrt packages (MIT). Tesseract (Apache-2.0) is only run if
the person has installed it, as a separate program. PyMuPDF (AGPL) and
Ghostscript (AGPL) are deliberately not used.
