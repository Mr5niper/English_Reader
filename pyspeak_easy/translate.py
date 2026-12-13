"""Translate text into English.

Three free services, none of which needs an account. In Automatic mode they
are tried in this order, and the one that last worked is tried first next
time:

  Microsoft          The translator built into Microsoft Edge.
  Google             Google's translate endpoint that returns JSON.
  Google (web page)  The translate.google.com page, through deep-translator.

All of them need an internet connection, and all are reached through
unofficial routes, so any of them can stop working or start refusing a
network without notice. When one refuses (too many requests, or the network
is blocked) the next is tried straight away; only when every one is refusing
does the program wait and go round again.
"""
import re
import time

import requests

from .logs import get as _get_logger

log = _get_logger("translate")

# (code, name). "auto" lets the service work out the language.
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

# What the person can choose in Settings.
SERVICES = [("auto", "Automatic"), ("microsoft", "Microsoft"),
            ("google", "Google")]

# Microsoft names a few languages differently.
_MS_CODES = {"zh-CN": "zh-Hans", "zh-TW": "zh-Hant", "no": "nb",
             "tl": "fil", "sr": "sr-Cyrl"}

# Requests to one service are sent at least MIN_GAP_S apart. When every
# service is refusing, the whole round is repeated after each wait in
# RETRY_WAITS_S before giving up. (Module values so tests can shorten them.)
MIN_GAP_S = 0.4
RETRY_WAITS_S = (3, 8, 20)

# Text is cut into pieces of this size first; a service with a smaller limit
# cuts a piece up again.
PIECE_LIMIT = 8000

_USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 "
               "Edg/124.0.0.0")

_SENTENCE_END = re.compile(r"(?<=[.!?。！？])\s+")


class TranslateError(RuntimeError):
    """A translation failure with a message fit to show the person."""


class ProviderError(Exception):
    """One service failing. kind is "blocked" (it is refusing requests from
    this network or this rate), "network" (could not reach it) or "other"."""

    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


def valid_language(code: str) -> bool:
    return code in _CODES


# ---- cutting text up --------------------------------------------------------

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


def split_for_translation(text: str, limit: int = PIECE_LIMIT) -> list[str]:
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


# ---- talking to the services ------------------------------------------------

def _new_session(proxy: str) -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = _USER_AGENT
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    return s


def _http(call):
    """Run one HTTP call, turning network failures into ProviderError."""
    try:
        return call()
    except requests.exceptions.ProxyError as exc:
        raise ProviderError("network", f"proxy error ({_short(exc)})")
    except requests.exceptions.SSLError as exc:
        raise ProviderError("network", f"secure connection failed "
                                       f"({_short(exc)})")
    except requests.exceptions.Timeout:
        raise ProviderError("network", "timed out")
    except requests.exceptions.ConnectionError as exc:
        raise ProviderError("network", f"could not connect ({_short(exc)})")
    except requests.exceptions.RequestException as exc:
        raise ProviderError("other", _short(exc))


def _short(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return text if len(text) <= 160 else text[:157] + "..."


def _check(resp) -> None:
    code = resp.status_code
    if code in (403, 429, 503):
        raise ProviderError("blocked", f"refused the request (HTTP {code})")
    if code >= 400:
        raise ProviderError("other", f"HTTP {code}")


class _Microsoft:
    name, label, limit = "microsoft", "Microsoft", 8000
    _AUTH = "https://edge.microsoft.com/translate/auth"
    _URL = "https://api-edge.cognitive.microsofttranslator.com/translate"
    _TOKEN_SECONDS = 480        # the token lasts about ten minutes

    def __init__(self):
        self._token = ""
        self._token_at = 0.0

    def _get_token(self, session, force: bool) -> str:
        if (not force and self._token
                and time.monotonic() - self._token_at < self._TOKEN_SECONDS):
            return self._token
        resp = _http(lambda: session.get(self._AUTH, timeout=15))
        _check(resp)
        token = (resp.text or "").strip()
        if not token or "<" in token or len(token) < 20:
            raise ProviderError("other", "did not return a sign-in token")
        self._token, self._token_at = token, time.monotonic()
        return token

    def translate(self, session, text: str, source: str) -> str:
        params = {"api-version": "3.0", "to": "en"}
        if source != "auto":
            params["from"] = _MS_CODES.get(source, source)
        for attempt in (0, 1):
            token = self._get_token(session, force=attempt == 1)
            resp = _http(lambda: session.post(
                self._URL, params=params, json=[{"Text": text}],
                headers={"Authorization": "Bearer " + token}, timeout=30))
            if resp.status_code == 401 and attempt == 0:
                continue            # token expired: get a fresh one once
            _check(resp)
            try:
                return resp.json()[0]["translations"][0]["text"]
            except Exception:
                raise ProviderError("other", "gave an unexpected reply")
        raise ProviderError("other", "would not accept its sign-in token")


class _GoogleApi:
    name, label, limit = "google_api", "Google", 1500
    _URL = "https://translate.googleapis.com/translate_a/single"

    def translate(self, session, text: str, source: str) -> str:
        resp = _http(lambda: session.get(
            self._URL, timeout=20,
            params={"client": "gtx", "sl": source, "tl": "en", "dt": "t",
                    "q": text}))
        _check(resp)
        try:
            data = resp.json()
            return "".join(seg[0] for seg in data[0] if seg and seg[0])
        except Exception:
            raise ProviderError("other", "gave an unexpected reply")


class _GoogleWeb:
    name, label, limit = "google_web", "Google (web page)", 4500

    def translate(self, session, text: str, source: str) -> str:
        from deep_translator import GoogleTranslator
        try:
            from deep_translator.exceptions import TooManyRequests
        except Exception:
            class TooManyRequests(Exception):
                pass
        proxies = dict(session.proxies) if session.proxies else None
        try:
            return GoogleTranslator(
                source=source, target="en", proxies=proxies).translate(text) \
                or ""
        except TooManyRequests:
            raise ProviderError("blocked", "refused the request (too many "
                                           "requests)")
        except Exception as exc:
            kind = "network" if "Connection" in type(exc).__name__ \
                else "other"
            raise ProviderError(kind, _short(exc))


_MICROSOFT = _Microsoft()
_GOOGLE_API = _GoogleApi()
_GOOGLE_WEB = _GoogleWeb()
_last_good = None           # the service that last worked, in this run


def _services_for(choice: str) -> list:
    if choice == "microsoft":
        return [_MICROSOFT]
    if choice == "google":
        return [_GOOGLE_API, _GOOGLE_WEB]
    order = [_MICROSOFT, _GOOGLE_API, _GOOGLE_WEB]
    if _last_good in order:
        order.remove(_last_good)
        order.insert(0, _last_good)
    return order


def _wait(seconds: float, should_stop) -> bool:
    """Sleep in short steps. True when asked to stop meanwhile."""
    end = time.monotonic() + seconds
    while True:
        if should_stop and should_stop():
            return True
        left = end - time.monotonic()
        if left <= 0:
            return False
        time.sleep(min(0.1, left))


def _run_service(service, session, piece: str, source: str, should_stop):
    """Translate one piece with one service, cutting it up again if the
    service takes less. None when asked to stop."""
    out = []
    sent = False
    for part in split_for_translation(piece, service.limit):
        if should_stop and should_stop():
            return None
        if not part.strip():
            out.append(part)
            continue
        if sent and _wait(MIN_GAP_S, should_stop):
            return None
        out.append(service.translate(session, part, source))
        sent = True
    return "\n".join(out)


def failure_message(failures: dict) -> str:
    """The text shown when every service failed. `failures` maps a service
    label to its ProviderError."""
    blocked = any(f.kind == "blocked" for f in failures.values())
    if blocked:
        head = ("The translation services are refusing requests from this "
                "network right now. This can happen when many people share "
                "one connection. Wait a few minutes and try again, or try "
                "another network.")
    else:
        head = ("Could not reach a translation service. Check the internet "
                "connection; if your network uses a proxy, set it in "
                "Settings.")
    detail = "; ".join(f"{label}: {err.detail}"
                       for label, err in failures.items())
    return (f"{head} If the text is already English, turn off Translate to "
            f"English. ({detail})")


def _translate_piece(services, session, piece, source, should_stop,
                     progress):
    """One piece, going through the services and, while they are all
    refusing, waiting and going round again. None when asked to stop."""
    global _last_good
    waits = tuple(RETRY_WAITS_S)
    failures: dict = {}
    for attempt in range(len(waits) + 1):
        failures = {}
        for service in services:
            try:
                text = _run_service(service, session, piece, source,
                                    should_stop)
            except ProviderError as exc:
                log.info("%s failed: %s (%s)", service.label, exc.detail,
                         exc.kind)
                failures[service.label] = exc
                continue
            if text is None:
                return None
            _last_good = service
            return text
        if not any(f.kind == "blocked" for f in failures.values()):
            break               # waiting only helps when it is a rate limit
        if attempt == len(waits):
            break
        if progress:
            progress("The translation services asked us to slow down. "
                     f"Trying again in {waits[attempt]} seconds...")
        if _wait(waits[attempt], should_stop):
            return None
    raise TranslateError(failure_message(failures))


def translate_to_english(text: str, source: str = "auto", proxy: str = "",
                         should_stop=None, progress=None,
                         service: str = "auto") -> str:
    """Return `text` in English. `should_stop` is polled between pieces so a
    newer request can abandon a long one; `progress(message)` is called when
    there is something to tell the person while waiting."""
    if not valid_language(source):
        raise TranslateError("Unknown source language.")
    services = _services_for(service)
    session = _new_session(proxy)
    out: list[str] = []
    sent = False
    for piece in split_for_translation(text):
        if should_stop and should_stop():
            return ""
        if not piece.strip():
            out.append(piece)       # blank lines pass through untouched
            continue
        if sent and _wait(MIN_GAP_S, should_stop):
            return ""
        result = _translate_piece(services, session, piece, source,
                                  should_stop, progress)
        if result is None:
            return ""
        out.append(result)
        sent = True
    return "\n".join(out)
