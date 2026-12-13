"""The list of voices the person can pick from.

Two groups:

  Neural (online)    Microsoft Edge's neural voices, through edge-tts. Best
                     sound, many accents, needs the internet.
  Windows (offline)  The voices installed in Windows itself (SAPI), asked for
                     through PowerShell. Works with no network; the number
                     and quality depend on what is installed.

Each voice has an id of the form "edge:<ShortName>" or "sapi:<Name>".
"""
import asyncio
import json
import subprocess
import sys

from . import config
from .logs import get as _get_logger

log = _get_logger("voices")

GROUP_EDGE = "Neural (online)"
GROUP_SAPI = "Windows (offline)"

# Shown when the online list has never been fetched and there is no cache,
# so the drop-down is never empty on a first launch without a network.
_BUILTIN_EDGE = [
    ("en-US-AriaNeural", "en-US", "Female"),
    ("en-US-JennyNeural", "en-US", "Female"),
    ("en-US-MichelleNeural", "en-US", "Female"),
    ("en-US-GuyNeural", "en-US", "Male"),
    ("en-US-ChristopherNeural", "en-US", "Male"),
    ("en-US-EricNeural", "en-US", "Male"),
    ("en-GB-SoniaNeural", "en-GB", "Female"),
    ("en-GB-LibbyNeural", "en-GB", "Female"),
    ("en-GB-RyanNeural", "en-GB", "Male"),
    ("en-AU-NatashaNeural", "en-AU", "Female"),
    ("en-AU-WilliamNeural", "en-AU", "Male"),
    ("en-CA-ClaraNeural", "en-CA", "Female"),
    ("en-IE-EmilyNeural", "en-IE", "Female"),
    ("en-IN-NeerjaNeural", "en-IN", "Female"),
]


def _edge_entry(short_name: str, locale: str, gender: str) -> dict:
    # "en-US-AriaNeural" -> "Aria"
    base = short_name.split("-", 2)[-1]
    if base.endswith("Neural"):
        base = base[:-len("Neural")]
    region = locale.split("-", 1)[-1] if "-" in locale else locale
    return {
        "id": "edge:" + short_name,
        "name": f"{base} ({region}, {gender})",
        "group": GROUP_EDGE,
        "locale": locale,
        "gender": gender,
    }


def builtin_edge_voices() -> list[dict]:
    return [_edge_entry(*v) for v in _BUILTIN_EDGE]


def edge_entries_from_service(raw: list[dict]) -> list[dict]:
    """Turn edge-tts's voice list into our entries, English voices only
    (the text is always read in English)."""
    out = []
    for v in raw:
        locale = str(v.get("Locale", ""))
        if not locale.lower().startswith("en"):
            continue
        short = v.get("ShortName")
        if not short:
            continue
        out.append(_edge_entry(short, locale, str(v.get("Gender", ""))))
    out.sort(key=lambda e: (e["locale"], e["name"]))
    return out


def load_edge_cache() -> list[dict]:
    try:
        with open(config.EDGE_VOICE_CACHE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and data:
            return [e for e in data if isinstance(e, dict) and "id" in e]
    except FileNotFoundError:
        pass
    except Exception:
        log.warning("could not read the voice cache", exc_info=True)
    return []


def fetch_edge_voices(proxy: str = "") -> list[dict]:
    """Ask the service for its voices. Raises on any failure."""
    import edge_tts

    raw = asyncio.run(edge_tts.list_voices(proxy=proxy or None))
    entries = edge_entries_from_service(raw)
    if not entries:
        raise RuntimeError("the service returned no English voices")
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(config.EDGE_VOICE_CACHE, "w", encoding="utf-8") as f:
            json.dump(entries, f)
    except Exception:
        log.warning("could not write the voice cache", exc_info=True)
    return entries


# ---- Windows (SAPI) voices ------------------------------------------------

def no_window_flag() -> int:
    """Stops a console window flashing when the windowed exe starts
    PowerShell."""
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) \
        if sys.platform == "win32" else 0


POWERSHELL = ["powershell.exe", "-NoProfile", "-NonInteractive",
              "-ExecutionPolicy", "Bypass", "-Command"]

_LIST_SCRIPT = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "foreach($v in $s.GetInstalledVoices()){if($v.Enabled){"
    "$i=$v.VoiceInfo;\"$($i.Name)|$($i.Culture.Name)|$($i.Gender)\"}}"
    ";$s.Dispose()"
)


def parse_sapi_output(text: str) -> list[dict]:
    """Parse the "Name|Culture|Gender" lines PowerShell prints. English
    voices only."""
    out = []
    for line in text.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 3 or not parts[0]:
            continue
        name, culture, gender = parts
        if not culture.lower().startswith("en"):
            continue
        region = culture.split("-", 1)[-1] if "-" in culture else culture
        out.append({
            "id": "sapi:" + name,
            "name": f"{name} ({region}, {gender})",
            "group": GROUP_SAPI,
            "locale": culture,
            "gender": gender,
        })
    return out


def list_sapi_voices() -> list[dict]:
    if sys.platform != "win32":
        return []
    try:
        done = subprocess.run(
            POWERSHELL + [_LIST_SCRIPT], capture_output=True, timeout=30,
            creationflags=no_window_flag())
        return parse_sapi_output(done.stdout.decode("utf-8", "replace"))
    except Exception:
        log.warning("could not list the Windows voices", exc_info=True)
        return []
