"""Turn English text into an audio file.

edge:  edge-tts writes an MP3.
sapi:  PowerShell drives System.Speech and writes a WAV. The values go in
       through environment variables, never spliced into the script text, so
       nothing the person pastes can be read as a command.

Both end in a file that the player (miniaudio) opens, which keeps playback,
seeking and saving the same for every voice.
"""
import asyncio
import math
import os
import subprocess

from . import config
from .logs import get as _get_logger
from .voices import POWERSHELL, no_window_flag

log = _get_logger("synth")


class SynthError(RuntimeError):
    """A synthesis failure with a message fit to show the person."""


class SynthJob:
    """Lets another thread abandon a synthesis that is in progress."""

    def __init__(self):
        self.cancelled = False
        self.proc: subprocess.Popen | None = None

    def cancel(self) -> None:
        self.cancelled = True
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass


def edge_rate(speed: float) -> str:
    """1.0 -> "+0%", 1.5 -> "+50%", 0.5 -> "-50%"."""
    return f"{round((speed - 1.0) * 100):+d}%"


def sapi_rate(speed: float) -> int:
    """SAPI's rate runs -10..10 in steps of roughly 10 percent each, so the
    step count is the logarithm of the speed to base 1.1."""
    step = round(math.log(speed) / math.log(1.1))
    return max(-10, min(10, step))


def split_voice_id(voice_id: str) -> tuple[str, str]:
    kind, _, name = voice_id.partition(":")
    if kind not in ("edge", "sapi") or not name:
        raise SynthError("That voice is not available.")
    return kind, name


def extension_for(voice_id: str) -> str:
    kind, _ = split_voice_id(voice_id)
    return "mp3" if kind == "edge" else "wav"


def synthesize(text: str, voice_id: str, speed: float, proxy: str,
               out_path: str, job: SynthJob) -> str:
    """Write the audio for `text` to `out_path` and return that path."""
    kind, name = split_voice_id(voice_id)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    if kind == "edge":
        _edge(text, name, speed, proxy, out_path)
    else:
        _sapi(text, name, speed, out_path, job)
    if job.cancelled:
        raise SynthError("Cancelled.")
    try:
        if os.path.getsize(out_path) < 100:
            raise SynthError("The voice produced no audio.")
    except OSError:
        raise SynthError("The voice produced no audio.")
    return out_path


def _edge(text: str, name: str, speed: float, proxy: str,
          out_path: str) -> None:
    try:
        import edge_tts

        async def go():
            comm = edge_tts.Communicate(text, name, rate=edge_rate(speed),
                                        proxy=proxy or None)
            await comm.save(out_path)

        asyncio.run(go())
    except Exception as exc:
        raise SynthError(
            "Could not get audio from the online voice service. It needs "
            "an internet connection; if your network uses a proxy, set it "
            "in Settings. You can also pick a Windows (offline) voice. "
            f"({type(exc).__name__}: {exc})") from exc


_SAPI_SCRIPT = (
    "Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$s.SelectVoice($env:ER_VOICE);$s.Rate=[int]$env:ER_RATE;"
    "$s.SetOutputToWaveFile($env:ER_OUT);"
    "$s.Speak([IO.File]::ReadAllText($env:ER_TEXT,"
    "[Text.Encoding]::UTF8));$s.Dispose()"
)


def sapi_env(base: dict, text_file: str, out_path: str, name: str,
             speed: float) -> dict:
    env = dict(base)
    env.update({"ER_TEXT": text_file, "ER_OUT": out_path, "ER_VOICE": name,
                "ER_RATE": str(sapi_rate(speed))})
    return env


def _sapi(text: str, name: str, speed: float, out_path: str,
          job: SynthJob) -> None:
    text_file = out_path + ".txt"
    try:
        with open(text_file, "w", encoding="utf-8") as f:
            f.write(text)
        env = sapi_env(os.environ, text_file, out_path, name, speed)
        job.proc = subprocess.Popen(
            POWERSHELL + [_SAPI_SCRIPT], env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=no_window_flag())
        try:
            _, err = job.proc.communicate(timeout=900)
        except subprocess.TimeoutExpired:
            job.proc.kill()
            raise SynthError("The Windows voice took too long.")
        if job.cancelled:
            return
        if job.proc.returncode != 0:
            detail = err.decode("utf-8", "replace").strip()[:300]
            raise SynthError(
                "The Windows voice could not read this text. "
                f"({detail or 'PowerShell failed'})")
    except SynthError:
        raise
    except Exception as exc:
        raise SynthError(
            f"The Windows voice failed. ({type(exc).__name__}: {exc})") \
            from exc
    finally:
        try:
            os.remove(text_file)
        except OSError:
            pass


def cleanup_old_audio() -> None:
    """Delete audio left in the temp folder by earlier runs. A file still
    held open by the player is skipped; it goes next time."""
    try:
        for entry in os.scandir(config.TEMP_DIR):
            if entry.name.startswith("er_"):
                try:
                    os.remove(entry.path)
                except OSError:
                    pass
    except FileNotFoundError:
        pass
    except Exception:
        log.debug("temp cleanup failed", exc_info=True)
