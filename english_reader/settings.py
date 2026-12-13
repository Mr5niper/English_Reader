"""Saved settings: one small JSON file, written atomically."""
import json
import os

from . import config
from .logs import get as _get_logger

log = _get_logger("settings")

DEFAULTS = {
    "theme": "system",            # system | light | dark
    "voice": config.DEFAULT_VOICE,
    "speed": 1.0,
    "volume": 0.8,
    "translate": True,
    "source_lang": "auto",
    "translator": "auto",         # auto | microsoft | google
    "proxy": "",
    "fallback_offline": True,     # use a Windows voice if the online one fails
    "ocr_engine": "auto",         # auto | windows | tesseract
    "ocr_lang": "auto",           # auto, or a language code of the engine
    "ocr_force": False,           # OCR PDF pages even if they have text
    "clean_import": True,         # tidy text from PDFs and pictures
    "clean_hyphens": True,
    "clean_lines": True,
    "clean_numbers": True,
    "clean_headers": True,
    "maximized": False,
}


def _coerce(key: str, value):
    """Return a clean value for key, or raise ValueError."""
    if key == "theme":
        if value not in ("system", "light", "dark"):
            raise ValueError("theme")
        return value
    if key in ("speed", "volume"):
        v = float(value)
        lo, hi = (config.SPEED_MIN, config.SPEED_MAX) if key == "speed" \
            else (0.0, 1.0)
        return min(hi, max(lo, v))
    if key in ("translate", "fallback_offline", "maximized", "ocr_force",
               "clean_import", "clean_hyphens", "clean_lines",
               "clean_numbers", "clean_headers"):
        return bool(value)
    if key == "ocr_engine":
        if value not in ("auto", "windows", "tesseract"):
            raise ValueError("ocr_engine")
        return value
    if key == "translator":
        if value not in ("auto", "microsoft", "google"):
            raise ValueError("translator")
        return value
    if key in ("voice", "source_lang", "proxy", "ocr_lang"):
        s = str(value).strip()
        if len(s) > 300:
            raise ValueError(key)
        return s
    raise ValueError(key)


def clean(key: str, value):
    return _coerce(key, value)


def load() -> dict:
    data = dict(DEFAULTS)
    try:
        with open(config.SETTINGS_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        for key in DEFAULTS:
            if key in saved:
                try:
                    data[key] = _coerce(key, saved[key])
                except (ValueError, TypeError):
                    pass
    except FileNotFoundError:
        pass
    except Exception:
        log.warning("could not read settings; using defaults", exc_info=True)
    return data


def save(data: dict) -> None:
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = str(config.SETTINGS_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({k: data[k] for k in DEFAULTS}, f, indent=2)
        os.replace(tmp, config.SETTINGS_FILE)
    except Exception:
        log.warning("could not save settings", exc_info=True)
