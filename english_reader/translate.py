"""Translate text into English with Google Translate (via deep-translator).

This needs an internet connection. There is no offline translator in the
program; turn translation off in the window when the text is already English.
"""
import re

from . import config

# (code, name). "auto" lets Google work out the language.
LANGUAGES = [
    ("auto", "Detect automatically"),
    ("ar", "Arabic"), ("bn", "Bengali"), ("bg", "Bulgarian"),
    ("zh-CN", "Chinese (Simplified)"), ("zh-TW", "Chinese (Traditional)"),
    ("hr", "Croatian"), ("cs", "Czech"), ("da", "Danish"), ("nl", "Dutch"),
    ("fi", "Finnish"), ("fr", "French"), ("de", "German"), ("el", "Greek"),
    ("he", "Hebrew"), ("hi", "Hindi"), ("hu", "Hungarian"),
    ("id", "Indonesian"), ("it", "Italian"), ("ja", "Japanese"),
    ("ko", "Korean"), ("ms", "Malay"), ("no", "Norwegian"), ("fa", "Persian"),
    ("pl", "Polish"), ("pt", "Portuguese"), ("ro", "Romanian"),
    ("ru", "Russian"), ("sr", "Serbian"), ("sk", "Slovak"),
    ("es", "Spanish"), ("sv", "Swedish"), ("tl", "Tagalog"), ("th", "Thai"),
    ("tr", "Turkish"), ("uk", "Ukrainian"), ("ur", "Urdu"),
    ("vi", "Vietnamese"),
]
_CODES = {code for code, _ in LANGUAGES}

_SENTENCE_END = re.compile(r"(?<=[.!?。！？])\s+")


class TranslateError(RuntimeError):
    """A translation failure with a message fit to show the person."""


def valid_language(code: str) -> bool:
    return code in _CODES


def _split_long_line(line: str, limit: int) -> list[str]:
    """Break one over-long line at sentence ends, then at spaces, then hard."""
    parts: list[str] = []
    current = ""
    pieces = _SENTENCE_END.split(line)
    for piece in pieces:
        while len(piece) > limit:
            cut = piece.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            head, piece = piece[:cut], piece[cut:].lstrip()
            if current:
                parts.append(current)
                current = ""
            parts.append(head)
        if not piece:
            continue
        if current and len(current) + 1 + len(piece) > limit:
            parts.append(current)
            current = piece
        else:
            current = (current + " " + piece) if current else piece
    if current:
        parts.append(current)
    return parts


def split_for_translation(text: str, limit: int = config.TRANSLATE_CHUNK) \
        -> list[str]:
    """Cut text into pieces of at most `limit` characters, keeping line
    breaks (and so paragraphs) where they were. Joining the pieces with a
    newline gives the original lines back."""
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in text.split("\n"):
        for part in (_split_long_line(line, limit) if len(line) > limit
                     else [line]):
            added = len(part) + (1 if current else 0)
            if current and size + added > limit:
                chunks.append("\n".join(current))
                current, size = [], 0
                added = len(part)
            current.append(part)
            size += added
    if current:
        chunks.append("\n".join(current))
    return chunks


def translate_to_english(text: str, source: str = "auto", proxy: str = "",
                         should_stop=None) -> str:
    """Return `text` in English. `should_stop` is polled between pieces so a
    newer request can abandon a long one."""
    if not valid_language(source):
        raise TranslateError("Unknown source language.")
    try:
        from deep_translator import GoogleTranslator
    except Exception as exc:
        raise TranslateError(f"The translation library is missing: {exc}")

    proxies = {"http": proxy, "https": proxy} if proxy else None
    translator = GoogleTranslator(source=source, target="en",
                                  proxies=proxies)
    out: list[str] = []
    for chunk in split_for_translation(text):
        if should_stop and should_stop():
            return ""
        if not chunk.strip():
            out.append(chunk)       # blank lines pass through untouched
            continue
        try:
            out.append(translator.translate(chunk) or "")
        except Exception as exc:
            raise TranslateError(
                "Translation failed. It needs an internet connection; if "
                "your network uses a proxy, set it in Settings. If the "
                "text is already English, turn translation off. "
                f"({type(exc).__name__}: {exc})") from exc
    return "\n".join(out)
