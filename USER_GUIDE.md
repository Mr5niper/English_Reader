# English Reader: User Guide

English Reader turns text in another language into English and reads it to
you. This guide goes through the window and the common jobs.

## The window

* **Original text** (left): where you paste, type or load text.
  * **From**: the language of the text. Leave it on **Detect automatically**
    unless the program keeps guessing wrong.
  * **Translate to English**: tick it for text in another language. Untick it
    when the text is already English.
  * **Open files...**: loads text files, PDFs, pictures of pages, Word
    files, e-books or web pages. You can also drop files or a folder onto the
    window.
  * **Open folder...**: reads every supported file in a folder, in name order.
  * **Clean up**: tidies text from a scan or PDF (see below).
  * **Save text...**: saves this text as a `.txt` file.
  * **Clear**: empties the box.
  * **Translate only**: shows the English without reading it.
* **English** (right): the English text. **Copy** puts it on the clipboard.
  **Save text...** saves it as a `.txt` file.
* **Voice, Speed, Volume** (bottom): choose how it sounds.
* **Speak, Pause, Stop**, the position bar and **Save audio...**.
* **Settings** and **Theme** (top right).

## Read some text aloud

1. Paste the text into **Original text**.
2. Pick a **Voice**. Voices under **Neural (online)** sound best but need the
   internet. Voices under **Windows (offline)** work without it.
3. Press **Speak** (or `Ctrl+Enter`).

The status line under the controls shows "Translating...", then "Preparing
audio...", then "Playing." The English text appears on the right as soon as
the translation is done.

While it plays:

* **Pause** pauses and becomes **Resume**.
* Drag the position bar to jump to another part.
* **Stop** (or `Esc`) stops. The button then reads **Replay**, which plays
  the same audio again from the start.

Pressing **Speak** again with the same text, voice and speed replays the
audio without translating or preparing it a second time.

## Read a PDF, a scanned book or page pictures

1. Press **Open files...** and choose the PDF or the pictures (select several
   to read them as one document), or **Open folder...** for a folder of page
   pictures. You can also drop them onto the window.
2. A progress bar shows the pages as they are read. Reading a scanned page
   takes a moment, so a long book takes a while. **Stop** cancels.
3. The text appears in **Original text**, ready to read. Look it over: this is
   the text version, so you never need to look at the pictures.
4. If it is not in English, tick **Translate to English** and press **Speak**
   (or **Translate only** to just read the English).

A PDF that already has text in it is read directly and quickly. Only the pages
that are just a picture use OCR.

Text from PDFs and pictures is tidied automatically: words split across lines
are joined, wrapped lines become paragraphs, and page numbers and headers or
footers that repeat on every page are removed. If you paste or edit text and
want the same tidying, press **Clean up**. In **Settings** you can turn the
automatic tidying off, or switch off any one step.

Text over 200,000 characters (a long book) opens and can be cleaned up and
saved, but cannot yet be read aloud in one go.

Scanned pages are read in the language chosen under **Settings > Language of
the scans** (Automatic uses your Windows language). English works with
nothing to install. Other languages need their Windows OCR language pack, or
Tesseract; the README says where to add them.

## Change the voice or speed

* Pick another voice in the **Voice** list and press **Speak**. If the text
  and the language are unchanged, it is not translated again, only read in
  the new voice.
* **Speed** goes from 0.5x to 2x. It takes effect the next time you press
  **Speak**. With a Windows voice the speed is approximate.
* **Volume** changes straight away, while it plays.

## Save the audio as a file

After a reading has been prepared, press **Save audio...** and choose where
to put it. Neural voices save an **MP3**; Windows voices save a **WAV**.

## Text that is already in English

Untick **Translate to English** and press **Speak**. The text is read as it
is.

## Keep text on this PC

Translation and the neural voices send text over the internet (to Microsoft
and Google). To keep text on this PC, untick **Translate to English** and
choose a **Windows (offline)** voice.

## Settings

Press **Settings** for:

* **Theme**: Match Windows, Light or Dark.
* **Translation service**: Automatic, Microsoft or Google. Leave it on
  Automatic unless you want to force one.
* **Text reader for scanned pages** and **Language of the scans**: which OCR
  engine reads pictures, and in which language. The note under the first
  shows what this PC has.
* **Read PDF pages with OCR even when they already contain text**, for PDFs
  whose built-in text is wrong.
* **Tidy text from PDFs and pictures automatically**, and the four steps it
  runs (also used by **Clean up**).
* **Proxy**: only if your network requires one.
* **Use a Windows voice if an online voice cannot be reached**.
* **Refresh voice list** and **Open data folder**.

Changes are saved straight away.

## Limits

* Up to 200,000 characters at a time.
* Files up to 800 MB each. Text that is not plain UTF-8 (for example
  Windows-1252 or UTF-16) is read correctly.
* One import can be up to 5,000,000 characters.

## If translation says the services are refusing requests

English Reader uses free translation services from Microsoft and Google. In
**Automatic** mode (the default) it tries Microsoft first, then Google, and
uses whichever works on your network. If every one of them refuses, the
status line says so, and ends with each service's own reason. This can happen
on a network where many people use these services.

It already waits and retries on its own (the status line says "The
translation services asked us to slow down"). If it still gives up, wait a
few minutes and press **Speak** again, or try another network. If the text is
already English, untick **Translate to English**.

## If something goes wrong

The status line shows the problem in red. The README has a table of the
common messages and what to do about each. The log file is in the data folder
(**Settings > Open data folder**), named `english_reader.log`.
