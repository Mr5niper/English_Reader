"""Reading the text out of a picture.

Two engines, both optional and both offline:

  windows    Windows' own OCR (Windows.Media.Ocr), reached through the
             winocr package. Nothing to install for English; other languages
             need the matching Windows OCR language pack.
  tesseract  The Tesseract program, if it is installed on this PC (found on
             PATH or in the usual Program Files folder). It is run as a
             separate program, never bundled, so its own license stays its
             own.

"auto" uses Windows OCR when it has the wanted language, else Tesseract.
"""
import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .logs import get as _get_logger
from .voices import no_window_flag

log = _get_logger("ocr")

ENGINES = (("auto", "Automatic"), ("windows", "Windows OCR"),
           ("tesseract", "Tesseract"))

_TESSERACT_HOMES = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)
_LANG_PACK_HELP = (
    'Add it in Windows Settings > Time & language > Language & region '
    '(Language options > Optical character recognition), or run '
    '"Add-WindowsCapability -Online -Name Language.OCR~~~<tag>~0.0.1.0" '
    'in an administrator PowerShell.')


class OcrError(Exception):
    """Carries a message that is fit to show to the person."""


# ---- Windows OCR ----------------------------------------------------------

def _windows_modules():
    """(OcrEngine, Language, winocr) or raises OcrError."""
    if sys.platform != "win32":
        raise OcrError("Windows OCR is only available on Windows.")
    try:
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.globalization import Language
        import winocr
    except Exception as exc:        # not installed, or the build left it out
        log.warning("windows ocr import failed: %s", exc)
        raise OcrError("Windows OCR is not available in this build.")
    return OcrEngine, Language, winocr


def windows_languages() -> list[tuple[str, str]]:
    """[(tag, display name)] of the OCR languages installed in Windows."""
    try:
        OcrEngine, _, _ = _windows_modules()
        return [(str(l.language_tag), str(l.display_name))
                for l in OcrEngine.available_recognizer_languages]
    except OcrError:
        return []
    except Exception:
        log.warning("could not list Windows OCR languages", exc_info=True)
        return []


# ---- Tesseract ------------------------------------------------------------

def tesseract_path() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    for p in _TESSERACT_HOMES:
        if os.path.isfile(p):
            return p
    return None


def tesseract_languages(path: str) -> list[tuple[str, str]]:
    try:
        out = subprocess.run(
            [path, "--list-langs"], capture_output=True, text=True,
            timeout=20, creationflags=no_window_flag())
    except (OSError, subprocess.SubprocessError):
        return []
    text = (out.stdout or "") + "\n" + (out.stderr or "")
    codes = [ln.strip() for ln in text.splitlines()
             if re.fullmatch(r"[A-Za-z_]{2,20}", ln.strip())
             and ln.strip() != "osd"]
    return [(c, c) for c in codes]


def status() -> dict:
    """What the Settings dialog shows: which engines work here and which
    languages each can read."""
    win = windows_languages()
    tpath = tesseract_path()
    tess = tesseract_languages(tpath) if tpath else []
    return {
        "engines": [{"code": c, "name": n} for c, n in ENGINES],
        "windows": [{"code": c, "name": n} for c, n in win],
        "tesseract": [{"code": c, "name": n} for c, n in tess],
        "tesseract_path": tpath or "",
    }


# ---- one recognizer -------------------------------------------------------

class Recognizer:
    """Reads text from PIL images with one engine and one language."""

    def __init__(self, engine: str, lang: str, label: str):
        self.engine = engine
        self.lang = lang
        self.label = label          # e.g. "Windows OCR (English)"
        self._tess = None
        self._max_dim = 0
        if engine == "windows":
            OcrEngine, Language, winocr = _windows_modules()
            self._winocr = winocr
            self._max_dim = int(OcrEngine.max_image_dimension)
        else:
            self._tess = tesseract_path()

    def recognize(self, img) -> str:
        img = _prepare(img, self._max_dim)
        if self.engine == "windows":
            return self._windows(img)
        return self._tesseract(img)

    def _windows(self, img) -> str:
        winocr = self._winocr

        async def run():
            return await winocr.recognize_pil(img, self.lang)

        result = asyncio.run(run())
        lines = [str(line.text) for line in result.lines]
        return "\n".join(lines)

    def _tesseract(self, img) -> str:
        with tempfile.TemporaryDirectory(prefix="er_ocr_") as tmp:
            src = os.path.join(tmp, "page.png")
            img.save(src)
            cmd = [self._tess, src, "stdout", "--psm", "3"]
            if self.lang:
                cmd += ["-l", self.lang]
            try:
                done = subprocess.run(
                    cmd, capture_output=True, timeout=300,
                    creationflags=no_window_flag())
            except subprocess.TimeoutExpired:
                raise OcrError("Tesseract took too long on one page.")
            except OSError as exc:
                raise OcrError(f"Could not run Tesseract: {exc}")
            if done.returncode != 0:
                err = done.stderr.decode("utf-8", "replace").strip()
                raise OcrError("Tesseract failed: " + (err[-200:] or
                                                       f"code {done.returncode}"))
            return done.stdout.decode("utf-8", "replace").replace("\r\n", "\n")


def _prepare(img, max_dim: int):
    """RGB, and no larger than the engine accepts."""
    from PIL import Image
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
    if max_dim and max(img.size) > max_dim:
        scale = max_dim / max(img.size)
        img = img.resize((max(1, int(img.width * scale)),
                          max(1, int(img.height * scale))), Image.LANCZOS)
    return img


# ---- choosing ---------------------------------------------------------------

def _tess_code(tag: str) -> str:
    """A Windows language tag (en-US) to a Tesseract language (eng)."""
    base = tag.split("-")[0].lower()
    table = {"en": "eng", "es": "spa", "fr": "fra", "de": "deu", "it": "ita",
             "pt": "por", "nl": "nld", "pl": "pol", "ru": "rus", "uk": "ukr",
             "tr": "tur", "sv": "swe", "da": "dan", "no": "nor", "nb": "nor",
             "fi": "fin", "cs": "ces", "el": "ell", "hu": "hun", "ro": "ron",
             "ja": "jpn", "ko": "kor", "ar": "ara", "he": "heb", "hi": "hin",
             "id": "ind", "vi": "vie", "th": "tha", "zh": "chi_sim"}
    return table.get(base, base)


def make_recognizer(engine: str = "auto", lang: str = "auto") -> Recognizer:
    """Pick and prepare an engine, or raise OcrError saying what to do."""
    engine = engine if engine in ("auto", "windows", "tesseract") else "auto"
    problems: list[str] = []

    if engine in ("auto", "windows"):
        try:
            OcrEngine, Language, _ = _windows_modules()
            tag = lang
            if lang == "auto" or not lang:
                eng = OcrEngine.try_create_from_user_profile_languages()
                if eng is not None:
                    tag = str(eng.recognizer_language.language_tag)
                else:
                    tag = "en-US"
            if OcrEngine.is_language_supported(Language(tag)):
                name = tag
                for t, n in windows_languages():
                    if t == tag:
                        name = n
                return Recognizer("windows", tag, f"Windows OCR ({name})")
            problems.append(
                f"Windows has no OCR language pack for \"{tag}\". "
                + _LANG_PACK_HELP)
        except OcrError as exc:
            problems.append(str(exc))
        except Exception as exc:
            log.warning("windows ocr setup failed", exc_info=True)
            problems.append(f"Windows OCR could not start: {exc}")
        if engine == "windows":
            raise OcrError(problems[-1])

    path = tesseract_path()
    if path:
        have = [c for c, _ in tesseract_languages(path)]
        code = lang if lang in have else _tess_code(
            "en-US" if lang in ("auto", "") else lang)
        if have and code not in have:
            problems.append(f"Tesseract does not have the language "
                            f"\"{code}\" installed.")
        else:
            return Recognizer("tesseract", code, f"Tesseract ({code})")
    elif engine == "tesseract":
        raise OcrError("Tesseract was not found. Install it, or choose "
                       "Windows OCR in Settings.")
    else:
        problems.append("Tesseract is not installed (optional).")

    raise OcrError("No text reader is available for scanned pages. "
                   + " ".join(problems))
