"""Constants and paths shared by the whole program."""
import os
import sys
import tempfile
from pathlib import Path

APP_NAME = "English Reader"
APP_VERSION = "1.1.0.0"

WINDOW_WIDTH = 1100
WINDOW_HEIGHT = 720
MIN_WIDTH = 820
MIN_HEIGHT = 560

# Settings, the voice cache and the log live in the user's home folder, not
# next to the exe, so the exe can sit anywhere (including a read-only share).
DATA_DIR = Path.home() / ".english_reader"
SETTINGS_FILE = DATA_DIR / "settings.json"
LOG_FILE = DATA_DIR / "english_reader.log"
EDGE_VOICE_CACHE = DATA_DIR / "edge_voices.json"

# Synthesized audio is written here and cleaned up on exit.
TEMP_DIR = Path(tempfile.gettempdir()) / "english_reader"

# Longest input accepted. Anything longer is refused with a message rather
# than quietly cut off, so the person never hears half of what they pasted.
MAX_CHARS = 200_000

# Largest single file Open will read (a scanned book can be large), and the
# most text one import may produce.
MAX_IMPORT_FILE_BYTES = 800_000_000
MAX_IMPORT_CHARS = 5_000_000

SPEED_MIN = 0.5
SPEED_MAX = 2.0

DEFAULT_VOICE = "edge:en-US-AriaNeural"


def resource_path(relative: str) -> str:
    """A bundled file: inside the PyInstaller extraction folder when frozen,
    next to the repo root when running from source."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, relative)
    return os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), relative)
