# English Reader

Paste text in almost any language, or open a PDF, a scanned book or a set of
page pictures, and English Reader reads it, translates it into English and
reads it aloud. The window is drawn with WebView2, which already ships with
Windows, so the whole program is one executable.

- **Version**: 1.1.0.0
- **License**: MIT
- **OS**: Windows 10 or 11 (WebView2 runtime required, see below)
- **Python**: exactly **3.13.12** (only to build it)

---

## Features

* Translates text from 37 languages, or detects the language on its own, into
  English. Line breaks and paragraphs are kept. It uses free translation
  services (Microsoft, then Google) and, in Automatic mode, whichever works
  on your network. Long text is sent in pieces, spaced out.
* Reads the English aloud with a voice you choose:
  * **Neural (online)**: Microsoft Edge's neural English voices, in several
    accents (US, UK, Australian, Canadian, Irish, Indian and others). Best
    sound. Needs the internet.
  * **Windows (offline)**: the English voices installed in Windows itself.
    Works with no network. How many there are, and how good, depends on what
    is installed on the PC.
* Speed from 0.5x to 2x, volume, pause and resume, replay, and a seek bar.
* Save the audio: MP3 for the neural voices, WAV for the Windows voices.
* **Open files...**, **Open folder...**, or drop files or a folder onto the
  window. It reads, with no other software needed:
  * text files (`.txt`, `.md`, `.csv`, `.srt`, `.log` and similar, or any
    other file that is plain text),
  * **PDF**: pages that have a text layer are read directly; pages that are
    only a picture (a scan) are read with OCR,
  * **pictures**: PNG, JPG, TIFF (including multi-page), BMP, GIF, WebP, read
    with OCR,
  * Word (`.docx`), e-books (`.epub`) and web pages (`.html`).

  Several files, or a folder, are read in natural name order (page 2 before
  page 10) as one document. A progress bar shows the pages done, and **Stop**
  cancels.
* **Clean up** tidies text that came from a scan or PDF so a voice does not
  stumble: it joins words split across two lines (`exam-` / `ple`), joins
  wrapped lines into paragraphs, removes page numbers, and removes headers
  and footers that repeat from page to page. It runs by itself on text from
  PDFs and pictures (Settings can turn that off or pick which steps run), and
  the button runs it on any text in the box.
* **Save text...** saves the original or the English text as a `.txt` file
  (UTF-8).
* **Translate only** shows the English text without reading it.
* Shows the English text next to the original, ready to copy.
* If an online voice cannot be reached, it falls back to a Windows voice (when
  one is installed). This is a setting, on by default.
* Light, dark or automatic theme. The Windows title bar follows it.
* Only one copy runs. Starting it again brings the running window forward.

### Keyboard

| Keys | Action |
|------|--------|
| `Ctrl+Enter` | Speak |
| `Esc` | Stop |

### Limits

* Up to **200,000 characters** can be spoken or translated at a time. Longer
  text is refused with a message rather than cut off. A larger import (up to
  5,000,000 characters) still opens and can be cleaned up and saved, but it
  cannot yet be read aloud in one go.
* Files up to **800 MB** each.
* OCR quality depends on the scan: straight, sharp pages of printed text read
  best. Handwriting and unusual layouts (columns, tables) can come out wrong.
* Speed changes apply the next time you press **Speak**, because the speed is
  built into the audio. For the Windows voices the speed is approximate.

---

## Privacy: what leaves the PC

* **Translation** sends the text to Microsoft's or Google's translation
  service, depending on **Settings > Translation service**.
* **Neural (online) voices** send the English text to Microsoft's online
  read-aloud service.
* **Windows (offline) voices** keep everything on the PC.
* **Opening files, OCR and Clean up** all happen on the PC. Nothing is sent
  anywhere until you translate or use an online voice.

For text that must not leave the PC, turn off **Translate to English** and
choose a **Windows (offline)** voice. Nothing is then sent anywhere.

The online voices and the translation services are reached through unofficial
routes (the `edge-tts` and `deep-translator` libraries and the public
endpoints behind Microsoft Edge and Google Translate), so they can change or
stop working, or refuse a whole network, without notice. The Windows voices do not depend on them.

---

## Running from source

```
py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python run.py
```

Set `ENGLISH_READER_DEBUG=1` before starting to open the browser developer
tools in the window.

## Building the exe

Install **Python 3.13.12** with the "py launcher" option ticked, then double
click `BUILD_EXE.bat`. It:

1. checks for exactly Python 3.13.12,
2. makes a fresh `.venv` (deleting any old one),
3. installs the pinned `requirements.txt` and prints what was installed,
4. runs PyInstaller with command-line flags only (no `.spec` file), and
5. leaves `dist\English Reader.exe`.

The exe is a single file with no console window.

Files the build needs, all in the same folder as `BUILD_EXE.bat`: `run.py`,
`english_reader\`, `icon.ico`, `version_info.txt`, `requirements.txt`.

To change the version, edit `APP_VERSION` in `english_reader\config.py` and
the version numbers in `version_info.txt` (`filevers`, `prodvers`,
`FileVersion` and `ProductVersion`).

### WebView2

The window needs the Microsoft Edge WebView2 runtime. It is part of Windows 11
and is already present on most Windows 10 PCs. If it is missing, install the
"Evergreen" runtime from Microsoft.

---

## Where things are saved

| What | Where |
|------|-------|
| Settings, log, cached voice list | `%USERPROFILE%\.english_reader\` |
| Audio being played | `%TEMP%\english_reader\` (the current file is removed when the program closes if Windows allows it; anything left behind is deleted at the next start) |

**Settings > Open data folder** opens the first one. The log file there is
`english_reader.log`.

## Settings

| Setting | What it does |
|---------|--------------|
| Theme | Match Windows, Light or Dark. Also on the **Theme** button in the top bar. |
| Translation service | Automatic (default) tries Microsoft, then Google, and uses whichever works; the one that worked last is tried first for the rest of that session. Microsoft or Google makes it use only that one. |
| Text reader for scanned pages | Automatic (default) uses Windows OCR when it has the language, otherwise Tesseract if it is installed. Or force one. The note under it says what this PC has. |
| Language of the scans | Automatic, or one of the installed languages of the chosen reader. |
| Read PDF pages with OCR even when they already contain text | For PDFs whose built-in text is wrong or garbled. Slower. Off by default. |
| Tidy text from PDFs and pictures automatically, and its four steps | Join split words, join wrapped lines, remove page numbers, remove repeated headers and footers. The steps also apply to the **Clean up** button. |
| Proxy | A proxy address such as `http://proxy.example.com:8080`, used for translation and for the online voices. Leave empty if you do not use one. |
| Use a Windows voice if an online voice cannot be reached | On by default. |
| Refresh voice list | Asks the online service for its current voices and looks again at the Windows voices. |

The voice, speed, volume, "Translate to English" box and source language are
remembered too.

## Troubleshooting

| Message or problem | What to do |
|--------------------|------------|
| "The translation services are refusing requests from this network right now." | Every service refused: a network where many people use these services can be limited as a whole. The program already tries each service, and retries three times (after 3, 8 and 20 seconds, with "The translation services asked us to slow down" on the status line). Wait a few minutes, try another network, or turn off **Translate to English** if the text is already English. The message ends with each service's own reason. |
| "Could not reach a translation service." | Check the internet connection, set a proxy in Settings if your network needs one, or turn off **Translate to English** if the text is already English. The message ends with each service's own reason. |
| "Could not get audio from the online voice service." | Same causes. Pick a **Windows (offline)** voice, or leave the fallback setting on. |
| No **Windows (offline)** voices in the list | Windows has no English voice installed, or PowerShell is blocked on this PC. Add one in Windows Settings > Time & language > Speech. |
| "No text reader is available for scanned pages." | Windows OCR has no language pack for the wanted language and Tesseract is not installed. Add the language in Windows Settings > Time & language > Language & region (Language options > Optical character recognition), or install Tesseract. English is normally already there. |
| "Windows OCR is not available in this build." | The exe was built without the Windows OCR packages. Rebuild with `BUILD_EXE.bat`; see the log file. |
| "No text was found in that file." | The page pictures are blank or too unclear to read. Try a sharper scan, or set the language in Settings. |
| Words joined together or paragraphs split wrongly after **Clean up** | The steps guess from the layout. Turn off the step that is wrong in Settings, then press **Clean up** again on the original text. A word that is hyphenated in the book itself (such as "well-known" falling at a line end) is joined to "wellknown", which cannot be told apart from a split word. |
| "The audio engine could not start" | The PC has no usable audio output device. |
| The window is blank or looks broken | The WebView2 runtime is probably missing; see above. |

See [ARCHITECTURE.md](ARCHITECTURE.md) for how the code fits together and
[USER_GUIDE.md](USER_GUIDE.md) for a walk-through.
