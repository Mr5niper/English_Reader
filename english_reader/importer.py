"""Turning files into text.

Handles plain text, PDF (the text layer when there is one, OCR for pages
that have none), pictures (OCR), Word (.docx), e-books (.epub) and web pages
(.html). A folder, or several files at once, is read in natural name order
(page2 before page10) and treated as one document.

The result is a list of pages, one string per page, so that cleanup.py can
spot a running header or page number that repeats from page to page.
"""
import codecs
import html.parser
import os
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from . import config
from .logs import get as _get_logger

log = _get_logger("importer")

TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".srt", ".vtt", ".log",
            ".json", ".xml", ".ini", ".rst"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif",
             ".webp"}
PDF_EXT = {".pdf"}
DOC_EXT = {".docx", ".epub", ".html", ".htm", ".xhtml"}
SUPPORTED_EXT = TEXT_EXT | IMAGE_EXT | PDF_EXT | DOC_EXT

# A PDF page with fewer letters than this has no usable text layer and is
# read with OCR instead.
MIN_TEXT_CHARS = 25
OCR_DPI = 300
MAX_PIXELS = 400_000_000        # refuse picture bombs before decoding


class ImportFailure(Exception):
    """Carries a message that is fit to show to the person."""


class Cancelled(Exception):
    pass


@dataclass
class Result:
    pages: list = field(default_factory=list)
    names: list = field(default_factory=list)
    scanned: bool = False           # came from a PDF or a picture
    ocr_pages: int = 0
    empty_pages: int = 0
    engine: str = ""
    warnings: list = field(default_factory=list)


def natural_key(path: str):
    name = os.path.basename(path).lower()
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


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


def collect(paths) -> list[str]:
    """Files to read, in reading order. Folders are expanded one level."""
    files: list[str] = []
    skipped = 0
    for p in paths:
        p = str(p)
        if os.path.isdir(p):
            try:
                names = os.listdir(p)
            except OSError as exc:
                raise ImportFailure(f"Could not read the folder: {exc}")
            found = [os.path.join(p, n) for n in names
                     if os.path.isfile(os.path.join(p, n))
                     and os.path.splitext(n)[1].lower() in SUPPORTED_EXT]
            files.extend(sorted(found, key=natural_key))
        elif os.path.isfile(p):
            files.append(p)
        else:
            skipped += 1
    # Several files given at once are read in name order. A single file or a
    # folder is already in the right order.
    if len(paths) > 1 and not any(os.path.isdir(str(p)) for p in paths):
        files.sort(key=natural_key)
    if not files:
        raise ImportFailure(
            "Nothing to read there. Supported files: text, PDF, pictures "
            "(PNG, JPG, TIFF, BMP, GIF, WebP), Word (.docx), e-books "
            "(.epub) and web pages (.html).")
    return files


# ---- format readers ---------------------------------------------------------

class _HtmlText(html.parser.HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "section", "article", "blockquote", "pre", "table", "ul", "ol",
             "dd", "dt", "hr"}
    SKIP = {"script", "style", "head", "svg", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n\n" if tag != "br" else "\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    p = _HtmlText()
    p.feed(markup)
    p.close()
    text = re.sub(r"[ \t ]+", " ", "".join(p.parts))
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


_MAX_MEMBER = 200_000_000


def _zip_read(z: zipfile.ZipFile, name: str) -> bytes:
    info = z.getinfo(name)
    if info.file_size > _MAX_MEMBER:
        raise ImportFailure("That file has a part that is too large to read.")
    return z.read(name)


def read_docx(path: str) -> str:
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(_zip_read(z, "word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ImportFailure("That Word file could not be read. Only .docx "
                            "files work, not the older .doc.")
    paras = []
    for p in root.iter(W + "p"):
        bits = []
        for node in p.iter():
            if node.tag == W + "t" and node.text:
                bits.append(node.text)
            elif node.tag == W + "tab":
                bits.append("\t")
            elif node.tag in (W + "br", W + "cr"):
                bits.append("\n")
        paras.append("".join(bits))
    return "\n\n".join(t for t in paras if t.strip())


def read_epub(path: str) -> list[str]:
    """One string per chapter file, in reading order."""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            container = ET.fromstring(_zip_read(z, "META-INF/container.xml"))
            rootfile = next(e.get("full-path") for e in container.iter()
                            if e.tag.endswith("rootfile"))
            opf = ET.fromstring(_zip_read(z, rootfile))
            base = os.path.dirname(rootfile)
            manifest = {}
            for e in opf.iter():
                if e.tag.endswith("}item") or e.tag == "item":
                    manifest[e.get("id")] = e.get("href")
            order = [e.get("idref") for e in opf.iter()
                     if e.tag.endswith("itemref")]
            chapters = []
            for ref in order:
                href = manifest.get(ref)
                if not href:
                    continue
                href = href.split("#")[0]
                from urllib.parse import unquote
                member = (base + "/" + unquote(href)).lstrip("/") if base \
                    else unquote(href)
                member = os.path.normpath(member).replace("\\", "/")
                if member not in names:
                    continue
                if not member.lower().endswith((".xhtml", ".html", ".htm",
                                                ".xml")):
                    continue
                text = html_to_text(
                    decode_text(_zip_read(z, member)))
                if text.strip():
                    chapters.append(text)
    except (zipfile.BadZipFile, KeyError, StopIteration, ET.ParseError):
        raise ImportFailure("That e-book could not be read. It may be "
                            "protected, or not a valid .epub file.")
    if not chapters:
        raise ImportFailure("That e-book has no readable text.")
    return chapters


def _looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:4096] and not data.startswith(
        (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))


# ---- the importer -----------------------------------------------------------

def _open_pdf(path: str):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(path)
    except Exception as exc:
        msg = str(exc).lower()
        if "password" in msg:
            raise ImportFailure("That PDF is password protected.")
        raise ImportFailure(f"That PDF could not be opened ({exc}).")


def _image_frames(path: str):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        img = Image.open(path)
        n = getattr(img, "n_frames", 1)
    except Exception as exc:
        raise ImportFailure(f"Could not open the picture "
                            f"{os.path.basename(path)}: {exc}")
    return img, n


def count_units(files: list[str]) -> int:
    """Pages of work, so the progress bar knows its total."""
    total = 0
    for f in files:
        ext = os.path.splitext(f)[1].lower()
        try:
            if ext in PDF_EXT:
                pdf = _open_pdf(f)
                total += len(pdf)
                pdf.close()
            elif ext in IMAGE_EXT:
                img, n = _image_frames(f)
                img.close()
                total += n
            else:
                total += 1
        except ImportFailure:
            total += 1
    return max(1, total)


def import_files(paths, make_recognizer, options: dict, progress,
                 should_stop) -> Result:
    """Read `paths`. `make_recognizer()` is called the first time a page
    needs OCR. `progress(done, total, label)` is called as pages finish."""
    files = collect(paths)
    for f in files:
        size = os.path.getsize(f)
        if size > config.MAX_IMPORT_FILE_BYTES:
            raise ImportFailure(
                f"{os.path.basename(f)} is {size / 1e6:.0f} MB; the limit is "
                f"{config.MAX_IMPORT_FILE_BYTES / 1e6:.0f} MB.")
    total = count_units(files)
    res = Result()
    state = {"done": 0, "rec": None}

    def tick(label):
        state["done"] += 1
        progress(state["done"], total, label)

    def check():
        if should_stop():
            raise Cancelled()

    def ocr(img, label) -> str:
        if state["rec"] is None:
            state["rec"] = make_recognizer()
            res.engine = state["rec"].label
        res.ocr_pages += 1
        return state["rec"].recognize(img)

    def add_page(text: str):
        if not text.strip():
            res.empty_pages += 1
        res.pages.append(text)

    for path in files:
        check()
        name = os.path.basename(path)
        ext = os.path.splitext(path)[1].lower()
        res.names.append(name)
        progress(state["done"], total, f"Reading {name}")

        if ext in PDF_EXT:
            res.scanned = True
            _read_pdf(path, name, options, ocr, add_page, tick, check)
        elif ext in IMAGE_EXT:
            res.scanned = True
            _read_images(path, name, ocr, add_page, tick, check)
        elif ext == ".docx":
            add_page(read_docx(path))
            tick(name)
        elif ext == ".epub":
            for chapter in read_epub(path):
                add_page(chapter)
            tick(name)
        elif ext in (".html", ".htm", ".xhtml"):
            with open(path, "rb") as f:
                add_page(html_to_text(decode_text(f.read())))
            tick(name)
        else:
            with open(path, "rb") as f:
                data = f.read()
            if ext not in TEXT_EXT and _looks_binary(data):
                raise ImportFailure(
                    f"{name} is not a file type that can be read.")
            add_page(decode_text(data))
            tick(name)

    if all(not p.strip() for p in res.pages):
        raise ImportFailure("No text was found in that file." if res.scanned
                            else "That file has no text in it.")
    return res


def _read_pdf(path, name, options, ocr, add_page, tick, check):
    pdf = _open_pdf(path)
    try:
        count = len(pdf)
        force = bool(options.get("force_ocr"))
        for i in range(count):
            check()
            page = pdf[i]
            try:
                text = ""
                if not force:
                    tp = page.get_textpage()
                    try:
                        text = tp.get_text_bounded() or ""
                    finally:
                        tp.close()
                if sum(1 for c in text if c.isalnum()) >= MIN_TEXT_CHARS:
                    add_page(text.replace("\r\n", "\n").replace("\r", "\n"))
                else:
                    img = page.render(scale=OCR_DPI / 72).to_pil()
                    try:
                        add_page(ocr(img, f"{name} page {i + 1}"))
                    finally:
                        img.close()
            finally:
                page.close()
            tick(f"{name}: page {i + 1} of {count}")
    finally:
        pdf.close()


def _read_images(path, name, ocr, add_page, tick, check):
    img, n = _image_frames(path)
    try:
        for i in range(n):
            check()
            img.seek(i)
            frame = img.copy()
            try:
                add_page(ocr(frame, name))
            finally:
                frame.close()
            tick(name if n == 1 else f"{name}: frame {i + 1} of {n}")
    finally:
        img.close()
