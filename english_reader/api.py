"""The object exposed to JavaScript as pywebview.api.

All application state lives here, on the Python side. The page polls
get_tick() for a small snapshot and fetches the bigger things (the English
text, the voice list) only when their revision number changes. Every method
the page can call either reads a snapshot or queues work for the single
worker thread; nothing on this boundary waits on the network, a voice or a
disk, so the window never freezes.

pywebview builds window.pywebview.api by walking the PUBLIC attributes of
this object. Anything that is not a method meant for JavaScript therefore
needs a leading underscore. _assert_bridge_surface() runs at startup and
refuses to launch if the public surface is not exactly what is listed in
_JS_BRIDGE and _HOST_PUBLIC.
"""
import codecs
import itertools
import os
import queue
import shutil
import sys
import threading

from . import config
from . import settings as settings_store
from . import synth as synth_mod
from . import translate as translate_mod
from . import voices as voices_mod
from .logs import get as _get_logger
from .player import Player, PlayerError
from .synth import SynthError, SynthJob
from .translate import TranslateError

log = _get_logger("api")

IDLE, TRANSLATING, SYNTHESIZING = "idle", "translating", "synthesizing"
_BUSY = (TRANSLATING, SYNTHESIZING)


def decode_text(data: bytes) -> str:
    """Bytes of a text file to a string: UTF-8 (with or without a byte-order
    mark), UTF-16 with a mark, otherwise Windows-1252. Line endings are
    normalised to \\n."""
    if data.startswith(codecs.BOM_UTF8):
        text = data.decode("utf-8-sig")
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Api:
    _JS_BRIDGE = (
        "boot", "get_tick", "get_english", "get_voices", "speak",
        "translate_text", "play_pause", "stop", "seek", "set_volume",
        "set_setting", "save_audio", "open_text_file", "refresh_voices",
        "open_data_folder",
    )
    _HOST_PUBLIC = ("attach", "apply_titlebar", "set_maximized", "close",
                    "initial_background", "initial_maximized")

    def __init__(self):
        self._window = None
        self._settings = settings_store.load()
        self._player = Player()
        self._player.set_volume(self._settings["volume"])
        self._lock = threading.RLock()
        self._closing = False

        self._state = IDLE
        self._message = ""
        self._is_error = False

        self._english = ""
        self._english_rev = 0
        self._voices: list[dict] = []
        self._sapi: list[dict] = []
        self._voices_rev = 0
        self._voices_loading = False

        # Bumped for every new request and for a cancel. A job whose number
        # is no longer current is stale and throws its result away.
        self._gen = 0
        self._synth_job: SynthJob | None = None
        self._jobs: queue.Queue = queue.Queue()

        self._audio_path: str | None = None
        self._audio_key = None
        self._translation_key = None
        self._translation = ""
        self._seq = itertools.count(1)

        synth_mod.cleanup_old_audio()
        self._worker = threading.Thread(target=self._work, daemon=True,
                                        name="worker")
        self._worker.start()
        self.refresh_voices()

    # ---- host side ------------------------------------------------------

    def attach(self, window) -> None:
        self._window = window

    def set_maximized(self, flag) -> None:
        self._settings["maximized"] = bool(flag)
        settings_store.save(self._settings)

    def initial_background(self) -> str:
        return "#16181d" if self._resolved_dark() else "#f6f7f9"

    def initial_maximized(self) -> bool:
        return bool(self._settings["maximized"])

    def close(self) -> None:
        with self._lock:
            if self._closing:
                return
            self._closing = True
            self._gen += 1
            if self._synth_job:
                self._synth_job.cancel()
        self._jobs.put(None)
        self._player.stop()
        settings_store.save(self._settings)
        path = self._audio_path
        if path:
            try:
                os.remove(path)
            except OSError:
                pass        # still open in the player; cleaned next launch

    def _assert_bridge_surface(self) -> None:
        public = {n for n in dir(self) if not n.startswith("_")}
        allowed = set(self._JS_BRIDGE) | set(self._HOST_PUBLIC)
        extra = public - allowed
        missing = allowed - public
        bad = [n for n in allowed & public if not callable(getattr(self, n))]
        if extra or missing or bad:
            raise RuntimeError(
                f"bridge surface is wrong: extra={sorted(extra)} "
                f"missing={sorted(missing)} not-methods={sorted(bad)}")

    # ---- reads ----------------------------------------------------------

    def boot(self) -> dict:
        s = {k: v for k, v in self._settings.items() if k != "maximized"}
        return {
            "version": config.APP_VERSION,
            "settings": s,
            "languages": [{"code": c, "name": n}
                          for c, n in translate_mod.LANGUAGES],
            "services": [{"code": c, "name": n}
                         for c, n in translate_mod.SERVICES],
            "max_chars": config.MAX_CHARS,
            "speed_min": config.SPEED_MIN,
            "speed_max": config.SPEED_MAX,
            "player_error": self._player.error,
        }

    def get_tick(self) -> dict:
        p = self._player
        with self._lock:
            audio_ok = bool(self._audio_path
                            and os.path.exists(self._audio_path))
            return {
                "state": self._state,
                "message": self._message,
                "is_error": self._is_error,
                "playing": p.playing,
                "paused": p.paused,
                "position": p.position,
                "duration": p.duration,
                "has_audio": audio_ok,
                "audio_ext": (os.path.splitext(self._audio_path)[1][1:]
                              if audio_ok else ""),
                "english_rev": self._english_rev,
                "voices_rev": self._voices_rev,
                "voices_loading": self._voices_loading,
            }

    def get_english(self) -> dict:
        with self._lock:
            return {"rev": self._english_rev, "text": self._english}

    def get_voices(self) -> dict:
        with self._lock:
            return {"rev": self._voices_rev, "voices": list(self._voices),
                    "selected": self._pick_voice(self._settings["voice"])}

    def _pick_voice(self, wanted: str) -> str:
        ids = [v["id"] for v in self._voices]
        if wanted in ids:
            return wanted
        if config.DEFAULT_VOICE in ids:
            return config.DEFAULT_VOICE
        return ids[0] if ids else wanted

    # ---- requests -------------------------------------------------------

    def speak(self, text="", opts=None) -> dict:
        return self._submit("speak", text, opts)

    def translate_text(self, text="", opts=None) -> dict:
        return self._submit("translate", text, opts)

    def _clean_opts(self, opts) -> dict:
        opts = opts if isinstance(opts, dict) else {}
        out = {
            "translate": bool(opts.get("translate",
                                       self._settings["translate"])),
            "source_lang": str(opts.get("source_lang",
                                        self._settings["source_lang"])),
            "voice": str(opts.get("voice", self._settings["voice"])),
            "speed": settings_store.clean(
                "speed", opts.get("speed", self._settings["speed"])),
        }
        if not translate_mod.valid_language(out["source_lang"]):
            raise ValueError("Unknown source language.")
        return out

    def _submit(self, kind: str, text, opts) -> dict:
        text = str(text or "")
        if not text.strip():
            return {"ok": False, "error": "Type or paste some text first."}
        if len(text) > config.MAX_CHARS:
            return {"ok": False, "error": (
                f"That text is {len(text):,} characters; the limit is "
                f"{config.MAX_CHARS:,}. Please use a shorter piece.")}
        try:
            o = self._clean_opts(opts)
        except (ValueError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}
        for key in ("translate", "source_lang", "voice", "speed"):
            self._settings[key] = o[key]
        settings_store.save(self._settings)
        with self._lock:
            if self._closing:
                return {"ok": False, "error": "The window is closing."}
            if self._synth_job:
                self._synth_job.cancel()
            self._gen += 1
            self._player.stop()
            self._state = TRANSLATING if (o["translate"] or
                                          kind == "translate") \
                else SYNTHESIZING
            self._message = "Translating..." if self._state == TRANSLATING \
                else "Preparing audio..."
            self._is_error = False
            job = {"kind": kind, "text": text, "opts": o, "gen": self._gen}
        self._jobs.put(job)
        return {"ok": True}

    def stop(self) -> dict:
        with self._lock:
            if self._state in _BUSY:
                self._gen += 1
                if self._synth_job:
                    self._synth_job.cancel()
                self._state = IDLE
                self._message = "Cancelled."
                self._is_error = False
        self._player.stop()
        return {"ok": True}

    def play_pause(self) -> dict:
        p = self._player
        if p.paused:
            p.resume()
        elif p.playing:
            p.pause()
        else:
            path = self._audio_path
            if path and os.path.exists(path):
                try:
                    p.play(path)
                except PlayerError as exc:
                    self._set(IDLE, str(exc), error=True)
        return {"ok": True}

    def seek(self, fraction=0.0) -> dict:
        try:
            frac = min(1.0, max(0.0, float(fraction)))
        except (TypeError, ValueError):
            return {"ok": False}
        dur = self._player.duration
        if dur > 0:
            self._player.seek(frac * dur)
        return {"ok": True}

    def set_volume(self, volume=0.8) -> dict:
        """Live volume while dragging. Saved separately through set_setting
        when the slider is released."""
        try:
            self._player.set_volume(float(volume))
        except (TypeError, ValueError):
            return {"ok": False}
        return {"ok": True}

    def set_setting(self, key="", value=None) -> dict:
        try:
            clean = settings_store.clean(key, value)
        except (ValueError, TypeError):
            return {"ok": False, "error": "That setting is not valid."}
        self._settings[key] = clean
        settings_store.save(self._settings)
        if key == "theme":
            self.apply_titlebar()
        return {"ok": True, "value": clean}

    def refresh_voices(self) -> dict:
        with self._lock:
            if self._voices_loading:
                return {"ok": True}
            self._voices_loading = True
        threading.Thread(target=self._load_voices, daemon=True,
                         name="voices").start()
        return {"ok": True}

    def open_data_folder(self) -> dict:
        try:
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(config.DATA_DIR))
            return {"ok": True, "path": str(config.DATA_DIR)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---- files ----------------------------------------------------------

    def open_text_file(self) -> dict:
        win = self._window
        if win is None:
            return {"ok": False, "error": "The window is not ready."}
        import webview
        try:
            picked = win.create_file_dialog(
                webview.FileDialog.OPEN,
                file_types=("Text files (*.txt;*.md;*.csv;*.srt;*.log)",
                            "All files (*.*)"))
        except Exception as exc:
            return {"ok": False, "error": f"Could not open the dialog: {exc}"}
        if not picked:
            return {"ok": False, "cancelled": True}
        path = picked if isinstance(picked, str) else picked[0]
        try:
            size = os.path.getsize(path)
            if size > config.MAX_FILE_BYTES:
                return {"ok": False, "error": (
                    f"That file is {size / 1e6:.1f} MB; the limit is "
                    f"{config.MAX_FILE_BYTES / 1e6:.0f} MB.")}
            with open(path, "rb") as f:
                text = decode_text(f.read())
        except OSError as exc:
            return {"ok": False, "error": f"Could not read the file: {exc}"}
        return {"ok": True, "text": text, "name": os.path.basename(path)}

    def save_audio(self) -> dict:
        path = self._audio_path
        if not path or not os.path.exists(path):
            return {"ok": False, "error": "There is no audio yet. Press "
                                          "Speak first."}
        win = self._window
        if win is None:
            return {"ok": False, "error": "The window is not ready."}
        import webview
        ext = os.path.splitext(path)[1]
        label = "MP3 audio (*.mp3)" if ext == ".mp3" else "WAV audio (*.wav)"
        try:
            picked = win.create_file_dialog(
                webview.FileDialog.SAVE, save_filename="English Reader" + ext,
                file_types=(label,))
        except Exception as exc:
            return {"ok": False, "error": f"Could not open the dialog: {exc}"}
        if not picked:
            return {"ok": False, "cancelled": True}
        dest = picked if isinstance(picked, str) else picked[0]
        if not dest.lower().endswith(ext):
            dest += ext
        try:
            shutil.copyfile(path, dest)
        except OSError as exc:
            return {"ok": False, "error": f"Could not save: {exc}"}
        return {"ok": True, "name": os.path.basename(dest)}

    # ---- window chrome --------------------------------------------------

    def _resolved_dark(self) -> bool:
        theme = self._settings["theme"]
        if theme != "system":
            return theme == "dark"
        if sys.platform != "win32":
            return False
        try:
            import winreg
            with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Themes"
                    r"\Personalize") as k:
                return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        except Exception:
            return False

    def apply_titlebar(self) -> None:
        """Make the native title bar match the page's light or dark theme.
        Windows 10 (1903+) and 11 only; on anything else it quietly does
        nothing."""
        if sys.platform != "win32" or self._window is None:
            return
        try:
            import ctypes
            hwnd = int(self._window.native.Handle.ToInt64())
            value = ctypes.c_int(1 if self._resolved_dark() else 0)
            dwm = ctypes.windll.dwmapi
            for attribute in (20, 19):      # 20 on current builds, 19 before
                if dwm.DwmSetWindowAttribute(
                        hwnd, attribute, ctypes.byref(value),
                        ctypes.sizeof(value)) == 0:
                    break
        except Exception:
            log.debug("could not set the title bar theme", exc_info=True)

    # ---- state helpers --------------------------------------------------

    def _set(self, state: str, message: str, error: bool = False,
             gen: int | None = None) -> None:
        with self._lock:
            if gen is not None and gen != self._gen:
                return
            self._state = state
            self._message = message
            self._is_error = error

    def _set_english(self, text: str) -> None:
        with self._lock:
            self._english = text
            self._english_rev += 1

    def _set_voices(self, items: list[dict]) -> None:
        with self._lock:
            self._voices = items
            self._voices_rev += 1

    def _load_voices(self) -> None:
        try:
            edge = voices_mod.load_edge_cache() \
                or voices_mod.builtin_edge_voices()
            self._set_voices(edge + self._sapi)
            self._sapi = voices_mod.list_sapi_voices()
            self._set_voices(edge + self._sapi)
            try:
                edge = voices_mod.fetch_edge_voices(self._settings["proxy"])
                self._set_voices(edge + self._sapi)
            except Exception as exc:
                log.info("online voice list not refreshed: %s", exc)
        finally:
            with self._lock:
                self._voices_loading = False

    # ---- the worker -----------------------------------------------------

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            if job["gen"] != self._gen:
                continue
            try:
                self._run(job)
            except Exception:
                log.exception("job failed")
                self._set(IDLE, "Something went wrong. Details are in the "
                                "log (Settings > Open data folder).",
                          error=True, gen=job["gen"])

    def _run(self, job: dict) -> None:
        gen, o, text = job["gen"], job["opts"], job["text"]

        def stale() -> bool:
            return gen != self._gen or self._closing

        english = text
        if o["translate"] or job["kind"] == "translate":
            key = (text, o["source_lang"])
            if key == self._translation_key:
                english = self._translation
            else:
                self._set(TRANSLATING, "Translating...", gen=gen)
                try:
                    english = translate_mod.translate_to_english(
                        text, o["source_lang"], self._settings["proxy"],
                        stale,
                        lambda m: self._set(TRANSLATING, m, gen=gen),
                        self._settings["translator"])
                except TranslateError as exc:
                    self._set(IDLE, str(exc), error=True, gen=gen)
                    return
                if stale():
                    return
                if not english.strip():
                    self._set(IDLE, "The translation came back empty.",
                              error=True, gen=gen)
                    return
                self._translation_key, self._translation = key, english
        self._set_english(english)

        if job["kind"] == "translate":
            self._set(IDLE, "Translated.", gen=gen)
            return

        audio_key = (english, o["voice"], round(o["speed"], 2))
        note = ""
        fresh = False
        if (audio_key == self._audio_key and self._audio_path
                and os.path.exists(self._audio_path)):
            path = self._audio_path
        else:
            self._set(SYNTHESIZING, "Preparing audio...", gen=gen)
            made = self._make_audio(job, english)
            if made is None:
                return
            path, note = made
            fresh = True
        if stale():
            if fresh:
                self._discard(path)
            return
        try:
            self._player.play(path)
        except PlayerError as exc:
            if fresh:
                self._discard(path)
            self._set(IDLE, str(exc), error=True, gen=gen)
            return
        if fresh:
            old = self._audio_path
            self._audio_path, self._audio_key = path, audio_key
            if old and old != path:
                self._discard(old)
        # No message of its own: the page shows Playing / Paused / Ready from
        # the playback state, so a finished track never claims to be playing.
        self._set(IDLE, note, gen=gen)

    def _make_audio(self, job: dict, english: str):
        """Returns (path, note) or None when it failed or went stale."""
        gen, o = job["gen"], job["opts"]
        proxy = self._settings["proxy"]
        attempts = [o["voice"]]
        note = ""
        for index, voice in enumerate(attempts):
            try:
                ext = synth_mod.extension_for(voice)
            except SynthError as exc:
                self._set(IDLE, str(exc), error=True, gen=gen)
                return None
            path = str(config.TEMP_DIR / f"er_{os.getpid()}_"
                       f"{next(self._seq)}.{ext}")
            sj = SynthJob()
            with self._lock:
                if gen != self._gen:
                    return None
                self._synth_job = sj
            try:
                synth_mod.synthesize(english, voice, o["speed"], proxy, path,
                                     sj)
                return path, note
            except SynthError as exc:
                self._discard(path)
                if sj.cancelled or gen != self._gen:
                    return None
                fallback = self._fallback_voice(voice)
                if index == 0 and fallback:
                    attempts.append(fallback["id"])
                    note = (f"The online voice was not reachable, so "
                            f"{fallback['name']} was used instead.")
                    continue
                self._set(IDLE, str(exc), error=True, gen=gen)
                return None
        return None

    def _fallback_voice(self, voice_id: str):
        if not voice_id.startswith("edge:"):
            return None
        if not self._settings["fallback_offline"]:
            return None
        return self._sapi[0] if self._sapi else None

    @staticmethod
    def _discard(path: str) -> None:
        try:
            os.remove(path)
        except OSError:
            pass
