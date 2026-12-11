# English Reader: User Guide

English Reader turns text in another language into English and reads it to
you. This guide goes through the window and the common jobs.

## The window

* **Original text** (left): where you paste, type or load text.
  * **From**: the language of the text. Leave it on **Detect automatically**
    unless the program keeps guessing wrong.
  * **Translate to English**: tick it for text in another language. Untick it
    when the text is already English.
  * **Open file...**: loads a text file. You can also drop a file onto this
    card.
  * **Clear**: empties the box.
  * **Translate only**: shows the English without reading it.
* **English** (right): the English text. **Copy** puts it on the clipboard.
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
* **Proxy**: only if your network requires one.
* **Use a Windows voice if an online voice cannot be reached**.
* **Refresh voice list** and **Open data folder**.

Changes are saved straight away.

## Limits

* Up to 200,000 characters at a time.
* Text files up to 2 MB. Files that are not plain UTF-8 (for example
  Windows-1252 or UTF-16) load correctly with **Open file...**; a file dropped
  onto the window is read as UTF-8.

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
