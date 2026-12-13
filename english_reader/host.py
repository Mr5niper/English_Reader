"""Window host: creates the pywebview window (drawn by WebView2, which is
already part of Windows) and starts the app."""
import os
import sys
from pathlib import Path

import webview
from webview.dom import DOMEventHandler

from . import config, single_instance
from .api import Api
from .logs import get as _get_logger

log = _get_logger("host")

WEB_DIR = "english_reader/web"


def _index_path() -> str:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidate = Path(base) / WEB_DIR / "index.html"
        if candidate.is_file():
            return str(candidate)
    return str(Path(__file__).resolve().parent / "web" / "index.html")


def dropped_paths(event) -> list:
    """The file paths in a drop event. pywebview adds pywebviewFullPath to
    each dropped file; a dropped folder shows up the same way."""
    try:
        files = event["dataTransfer"].get("files", [])
    except (KeyError, AttributeError, TypeError):
        return []
    return [f["pywebviewFullPath"] for f in files
            if isinstance(f, dict) and f.get("pywebviewFullPath")]


def run() -> int:
    log.info("%s %s starting", config.APP_NAME, config.APP_VERSION)
    if not single_instance.should_continue():
        return 0

    api = Api()
    api._assert_bridge_surface()

    webview.settings["ALLOW_DOWNLOADS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = False

    window = webview.create_window(
        title=config.APP_NAME,
        url=_index_path(),
        js_api=api,
        width=config.WINDOW_WIDTH,
        height=config.WINDOW_HEIGHT,
        min_size=(config.MIN_WIDTH, config.MIN_HEIGHT),
        maximized=api.initial_maximized(),
        background_color=api.initial_background(),
        text_select=True,
        confirm_close=False,
    )
    api.attach(window)

    window.events.maximized += lambda: api.set_maximized(True)
    window.events.restored += lambda: api.set_maximized(False)
    window.events.closing += lambda: api.close()

    def on_drop(event):
        paths = dropped_paths(event)
        if paths:
            api.import_paths(paths)

    def bind(win):
        api.apply_titlebar()
        try:
            win.dom.document.events.drop += DOMEventHandler(
                on_drop, True, True)
        except Exception:
            log.warning("drag and drop is not available", exc_info=True)

    start = {
        "func": bind,
        "args": window,
        # The page keeps its theme in the window's own storage so it can be
        # applied before first paint, which needs the storage to persist.
        "private_mode": False,
        "storage_path": str(config.DATA_DIR / "webview"),
    }
    os.makedirs(start["storage_path"], exist_ok=True)
    icon = config.resource_path("icon.ico")
    if Path(icon).is_file():
        start["icon"] = icon
    if os.environ.get("ENGLISH_READER_DEBUG"):
        start["debug"] = True
        webview.settings["OPEN_DEVTOOLS_IN_DEBUG"] = True

    try:
        webview.start(**start)
    except Exception:
        # Never let a decorative failure such as an icon the platform cannot
        # load stop the program opening.
        log.warning("startup failed; retrying without the window icon",
                    exc_info=True)
        start.pop("icon", None)
        webview.start(**start)
    api.close()
    return 0
