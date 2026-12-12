"""One PovForge window per state folder.

Starting PovForge while it already runs brings the open window back instead of a
second copy: two copies would both watch the matchmaking folder and both run the
recording queue. A named mutex tells whether a copy runs. Its window is found by
state folder, process and title. A copy without one (a browser window, or still finishing a
recording after its window closed) gets a new window onto its own page.
"""
from __future__ import annotations

import ctypes
import functools
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

TITLE = "PovForge"
WM_RESTORE_TRAY = 0x8000 + 0x503  # WM_APP: let the owning WinForms thread show its hidden form.
_ALREADY_EXISTS = 183
_SW_SHOW, _SW_RESTORE = 5, 9
_QUERY_LIMITED_INFORMATION = 0x1000


@functools.lru_cache(maxsize=1)
def _api():
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    user32.EnumWindows.argtypes = (ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
                                   wintypes.LPARAM)
    user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    for name in ("IsWindowVisible", "IsIconic", "SetForegroundWindow", "BringWindowToTop"):
        getattr(user32, name).argtypes = (wintypes.HWND,)
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.AllowSetForegroundWindow.argtypes = (wintypes.DWORD,)
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.MessageBoxW.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)
    return kernel32, user32, wintypes


def _program(pid: int) -> str:
    """The program file of a process, or "" when it cannot be read."""
    kernel32, _, wintypes = _api()
    handle = kernel32.OpenProcess(_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return os.path.normcase(buffer.value)
    finally:
        kernel32.CloseHandle(handle)


def _this_program() -> str:
    # A virtual environment's python.exe starts the real interpreter as a child, so the file
    # this process runs is the one to compare, not sys.executable.
    return _program(os.getpid()) or os.path.normcase(sys.executable)


def windows(program: str | None = None, *, owner_pid: int | None = None) -> list[int]:
    """Matching visible windows, then tray windows only if their owner is known."""
    _, user32, wintypes = _api()
    program = os.path.normcase(program or _this_program())
    found, hidden = [], []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.GetWindowTextLengthW(hwnd) == len(TITLE):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid() or (owner_pid is not None and pid.value != owner_pid):
                return True
            visible = user32.IsWindowVisible(hwnd)
            if not visible and owner_pid is None:
                return True
            text = ctypes.create_unicode_buffer(len(TITLE) + 1)
            user32.GetWindowTextW(hwnd, text, len(TITLE) + 1)
            if text.value == TITLE and _program(pid.value) == program:
                (found if visible else hidden).append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found + hidden


class Instance:
    """Made before the window opens. ``first`` is False when another copy already runs."""

    def __init__(self, state: Path):
        self.state = Path(state)
        self.file = self.state / "instance.json"
        self.first = True
        self._handle = None
        if sys.platform != "win32":
            return
        kernel32, _, _ = _api()
        key = hashlib.sha256(str(self.state.resolve()).casefold().encode("utf-8")).hexdigest()[:24]
        handle = kernel32.CreateMutexW(None, False, "Local\\PovForge-" + key)
        already = ctypes.get_last_error() == _ALREADY_EXISTS
        # Without a mutex the answer is unknown: start as before rather than refuse to.
        if handle:
            self._handle = handle
            self.first = not already

    def close(self) -> None:
        if self._handle:
            _api()[0].CloseHandle(self._handle)
            self._handle = None

    def remember(self, url: str) -> None:
        """Where this copy's page is, for a later start that finds no window to show."""
        from ..fsutil import atomic_write_text
        try:
            atomic_write_text(self.file, json.dumps({"pid": os.getpid(), "url": url}))
        except OSError:
            pass

    def forget(self) -> None:
        try:
            if json.loads(self.file.read_text(encoding="utf-8")).get("pid") == os.getpid():
                self.file.unlink()
        except (OSError, ValueError, AttributeError):
            pass

    def _owner(self) -> tuple[int, str]:
        """The state folder identifies the right copy even if several share a title."""
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
            pid, url = data.get("pid"), data.get("url")
        except (OSError, ValueError, AttributeError):
            return 0, ""
        if type(pid) is not int or not 0 < pid < 0xffffffff or pid == os.getpid():
            return 0, ""
        port = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/?", url) if isinstance(url, str) else None
        if not port or int(port[1]) > 65535:
            return 0, ""
        return pid, url

    def running_url(self) -> str:
        """The running copy's page, when the file names a live copy of this program."""
        pid, url = self._owner()
        return url if pid and sys.platform == "win32" and _program(pid) == _this_program() else ""

    def show_running(self, wait: float = 12.0) -> bool:
        """Bring the running copy's window to the front; a copy that is starting gets ``wait`` seconds."""
        if sys.platform != "win32":
            return False
        _, user32, _ = _api()
        deadline = time.monotonic() + wait
        while True:
            pid, _ = self._owner()
            candidates = windows(owner_pid=pid) if pid else []
            for hwnd in candidates:
                if not user32.IsWindowVisible(hwnd):
                    # ShowWindow alone would leave WinForms' Visible state out of sync.
                    user32.AllowSetForegroundWindow(pid)
                    if user32.PostMessageW(hwnd, WM_RESTORE_TRAY, 0, 0):
                        return True
                    continue
                user32.ShowWindow(hwnd, _SW_RESTORE if user32.IsIconic(hwnd) else _SW_SHOW)
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.25)

    @staticmethod
    def tell_running() -> None:
        if sys.platform == "win32":
            _api()[1].MessageBoxW(None, "PovForge 已经打开，请在任务栏或系统托盘中找到它。\n"
                                  "PovForge is already open. Look in the taskbar or system tray.", TITLE, 0x40)
