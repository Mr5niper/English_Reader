"""Tidy text that came out of a scan or a PDF so a voice reads it smoothly.

Scanned and PDF text keeps the layout of the printed page: a line break at
the end of every printed line, words split with a hyphen across two lines,
and a page number and running title at the top or bottom of every page. A
voice reads all of that aloud, so this module removes it.

The input is a list of pages (a PDF or a set of images gives one string per
page). Plain text is treated as one page, or as several if it contains form
feed characters. Every step can be switched off with the options dict.
"""
import re

DEFAULT_OPTIONS = {
    "hyphens": True,     # join words split across lines: exam-\nple -> example
    "lines": True,       # join the lines of a paragraph into one line
    "numbers": True,     # remove page numbers
    "headers": True,     # remove running headers and footers
}

# Characters that PDF and OCR text often carries as one glyph.
_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi",
              "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}
_LIGATURE_RE = re.compile("[" + "".join(_LIGATURES) + "]")

# A line that is only a page number: 12, Page 12, - 12 -, 12 of 300, [12].
_NUMBER_LINE = re.compile(
    r"""^\s*(?:
        (?:page|p\.?|pg\.?)\s*\d{1,5}(?:\s*(?:of|/)\s*\d{1,5})?
      | [-–—\[(]*\s*\d{1,5}\s*[-–—\])]*
      | \d{1,5}\s*(?:of|/)\s*\d{1,5}
      | [ivxl]{1,6}
    )\s*$""", re.IGNORECASE | re.VERBOSE)
_ROMAN_ONLY = re.compile(r"^[ivxl]+$", re.IGNORECASE)
# Lines like these are page numbers wherever they appear, even in plain text.
_EXPLICIT_NUMBER = re.compile(
    r"^\s*(?:(?:page|pg\.?)\s*\d{1,5}(?:\s*(?:of|/)\s*\d{1,5})?"
    r"|[-–—]\s*\d{1,5}\s*[-–—]"
    r"|\d{1,5}\s+of\s+\d{1,5})\s*$", re.IGNORECASE)
_TERMINAL = ".!?:;”’\"')]…"
_LETTER_HYPHEN = re.compile(r"[^\W\d_]-$")
_FIRST_LOWER = re.compile(r"^[^\W\d_]")


def _is_number_line(line: str, strict_roman: bool = True) -> bool:
    s = line.strip()
    if not s or not _NUMBER_LINE.match(s):
        return False
    if _ROMAN_ONLY.match(s):
        # Only small Roman numerals that are all lower case or all upper
        # case, so a stray word is not taken for one.
        return len(s) <= 6 and (s.islower() or s.isupper())
    return True


def _key(line: str) -> str:
    """A line with its digits blanked, so 'Chapter 3 - 14' and
    'Chapter 3 - 15' count as the same running header."""
    s = re.sub(r"\d+", "#", line.lower())
    s = re.sub(r"[^\w#]+", " ", s)
    return s.strip()


def _normalise_chars(text: str) -> str:
    text = text.replace("­", "").replace("\x00", "").replace("\x0c", "\n")
    text = _LIGATURE_RE.sub(lambda m: _LIGATURES[m.group()], text)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _page_lines(page: str) -> list[str]:
    return [ln.rstrip() for ln in _normalise_chars(page).split("\n")]


def _edge_indexes(lines: list[str], count: int = 2):
    """Indexes of the first and last `count` non-empty lines of a page."""
    idx = [i for i, ln in enumerate(lines) if ln.strip()]
    return idx[:count], idx[-count:] if idx else []


def _strip_headers_and_numbers(pages: list[list[str]], opts: dict) -> None:
    """Edits `pages` in place."""
    n_text = sum(1 for p in pages if any(ln.strip() for ln in p))
    multi = len(pages) >= 2

    if opts["numbers"]:
        for lines in pages:
            if multi:
                head, tail = _edge_indexes(lines)
                for i in set(head + tail):
                    if _is_number_line(lines[i]):
                        lines[i] = ""
            # Explicit "Page 12" style lines are page numbers anywhere.
            for i, ln in enumerate(lines):
                if ln.strip() and _EXPLICIT_NUMBER.match(ln):
                    lines[i] = ""

    if opts["headers"] and multi and n_text >= 3:
        counts: dict[str, int] = {}
        edges = []
        for lines in pages:
            head, tail = _edge_indexes(lines)
            found = set()
            for i in set(head + tail):
                k = _key(lines[i])
                if k and k != "#":
                    found.add((i, k))
            edges.append(found)
            for _, k in found:
                counts[k] = counts.get(k, 0) + 1
        # Appears on at least 40% of the pages (and at least 3): a running
        # head. 40% rather than 50% so a header that alternates between
        # left and right pages (a title, then a chapter name) still counts.
        need = max(3, int(0.4 * n_text + 0.999))
        for lines, found in zip(pages, edges):
            for i, k in found:
                if counts[k] >= need and len(lines[i]) <= 120:
                    lines[i] = ""


def _typical_length(lines: list[str]) -> int:
    lens = sorted(len(ln.strip()) for ln in lines if len(ln.strip()) >= 20)
    if not lens:
        return 0
    return lens[int(len(lens) * 0.75)]


def _join_hyphens(lines: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        if _LETTER_HYPHEN.search(ln.rstrip()) and i + 1 < n:
            j = i + 1
            while j < n and not lines[j].strip():
                j += 1
            # Only across a page-break gap of blank lines the page numbers
            # left behind; a real paragraph gap (two blanks or more would be
            # normal text) is not joined.
            if j < n and j - i <= 2 and _FIRST_LOWER.match(lines[j].lstrip()) \
                    and lines[j].lstrip()[0].islower():
                lines[j] = ln.rstrip()[:-1] + lines[j].lstrip()
                i = j
                continue
        out.append(ln)
        i += 1
    return out


def _join_paragraphs(lines: list[str]) -> list[str]:
    typical = _typical_length(lines)
    out: list[str] = []
    cur = ""
    prev_len = 0
    for ln in lines:
        s = ln.strip()
        if not s:
            if cur:
                out.append(cur)
                cur = ""
            if not out or out[-1] != "":
                out.append("")
            continue
        if cur:
            short = typical and prev_len < 0.7 * typical
            ends = cur[-1] in _TERMINAL
            starts_new = s[0].isupper() or s[0].isdigit() or s[0] in "“\"'("
            if short and (ends or starts_new):
                out.append(cur)
                out.append("")
                cur = s
            else:
                cur = cur + " " + s
        else:
            cur = s
        prev_len = len(s)
    if cur:
        out.append(cur)
    return out


def clean_pages(pages: list[str], options: dict | None = None) -> str:
    """Clean a list of page texts and return one string, paragraphs
    separated by a blank line."""
    opts = dict(DEFAULT_OPTIONS)
    if options:
        opts.update({k: bool(v) for k, v in options.items() if k in opts})
    split = [_page_lines(p) for p in pages]
    _strip_headers_and_numbers(split, opts)

    lines: list[str] = []
    for page in split:
        lines.extend(page)
        lines.append("")
    # Tabs and runs of spaces are layout, not text.
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in lines]

    if opts["hyphens"]:
        lines = _join_hyphens(lines)
    if opts["lines"]:
        lines = _join_paragraphs(lines)

    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n") + ("\n" if text.strip() else "")


def clean_text(text: str, options: dict | None = None) -> str:
    """Clean one string. Form feeds separate pages if there are any."""
    pages = text.split("\x0c") if "\x0c" in text else [text]
    return clean_pages(pages, options)
