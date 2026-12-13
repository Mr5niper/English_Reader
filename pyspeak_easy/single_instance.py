"""Only one copy runs. A second launch brings the first one forward.

Adapted from the Flying Probe Dashboard launcher: a named mutex holds the
claim, and a second copy finds the running window by its title and raises
it. Attaching to the foreground window's input queue for a moment is what
lets SetForegroundWindow work when the person is typing in another program;
without it the taskbar button only flashes.
"""
import ctypes
import sys
import time

from . import config
from .logs import get as _get_logger

log = _get_logger("single")

IS_WINDOWS = sys.platform == "win32"
WAIT_OTHER_S = 15
_MUTEX_NAME = "Local\\EnglishReader-single-instance"
_HOLD = None            # keeps the claim until the process ends


def claim() -> bool:
    """True when this is the only copy. Never raises: if the check itself
    fails, start anyway."""
    global _HOLD
    if not IS_WINDOWS:
        return True
    try:
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL,
                                   wintypes.LPCWSTR]
        k.CreateMutexW.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k.CreateMutexW(None, False, _MUTEX_NAME)
        if not handle:
            return True
        if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
            k.CloseHandle(handle)
            return False
        _HOLD = handle
        return True
    except Exception:
        log.warning("could not check for a running copy; starting anyway",
                    exc_info=True)
        return True


def raise_running_window() -> bool:
    """Bring the running copy's window to the front. True when found."""
    if not IS_WINDOWS:
        return False
    try:
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        u.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND,
                                    wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.FindWindowExW.restype = wintypes.HWND
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR,
                                    ctypes.c_int]
        u.GetClassNameW.restype = ctypes.c_int
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD,
                                        wintypes.BOOL]
        u.AttachThreadInput.restype = wintypes.BOOL
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.BringWindowToTop.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.IsIconic.argtypes = [wintypes.HWND]
        u.IsIconic.restype = wintypes.BOOL
        u.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        u.AllowSetForegroundWindow.restype = wintypes.BOOL
        k.GetCurrentThreadId.restype = wintypes.DWORD

        hwnd = None
        found = None
        while True:
            found = u.FindWindowExW(None, found, None, config.APP_NAME)
            if not found:
                break
            cls = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(found, cls, 256)
            if cls.value != "CabinetWClass":    # not an Explorer folder
                hwnd = found
                break
        if not hwnd:
            return False
        u.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)               # SW_RESTORE
        fg = u.GetForegroundWindow()
        target = u.GetWindowThreadProcessId(fg, None) if fg else 0
        mine = k.GetCurrentThreadId()
        attached = bool(target and target != mine
                        and u.AttachThreadInput(target, mine, True))
        try:
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
        finally:
            if attached:
                u.AttachThreadInput(target, mine, False)
        return True
    except Exception:
        log.warning("could not bring the running window forward",
                    exc_info=True)
        return False


def should_continue() -> bool:
    """True when this copy should go on. False when another copy is running
    (its window has been raised) or could not be reached. A copy that is
    still starting has its window within a second or two, so it is waited
    for."""
    deadline = time.monotonic() + WAIT_OTHER_S
    while not claim():
        if raise_running_window():
            return False
        if time.monotonic() > deadline:
            log.warning("another copy holds the claim but has no window")
            return False
        time.sleep(0.3)
    return True
