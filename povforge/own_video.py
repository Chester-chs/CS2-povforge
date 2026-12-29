"""The resolution this PC's user plays CS2 at, read from their own Steam settings.

Their own demos are recorded in the same picture they play in, so the size has to
come from CS2 itself. Everything here only reads: no game file is ever written.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from . import settings_guard
from .media import bounded_size

STEAM_ID_BASE = 76561197960265728     # SteamID64 = this + the account number in userdata
FITS = ("stretch", "pad")
WIDE = (16, 9)
SHAPES = ((5, 4), (4, 3), (3, 2), (16, 10), WIDE, (43, 18), (32, 9))
# Demos hold every player's crosshair and viewmodel, but not their resolution. The user can
# tell the app what someone else plays with; otherwise it is 16:9.
PICTURES = {f"{w}:{h}-{fit}": (w, h, fit) for w, h in ((4, 3), (16, 10)) for fit in FITS}
_SIZE = re.compile(r'^\s*"setting\.(defaultres|defaultresheight)"\s+"(\d{3,5})"\s*$', re.MULTILINE)


def video_file(steam: Path, steamid: str) -> Path | None:
    """The CS2 video settings of one Steam account, whether or not the file exists."""
    if not re.fullmatch(r"[0-9]{17}", str(steamid)):
        return None
    account = int(steamid) - STEAM_ID_BASE
    if not 0 < account < 2**32:
        return None
    return Path(steam) / "userdata" / str(account) / "730" / "local" / "cfg" / "cs2_video.txt"


def read_size(path: Path) -> tuple[int, int] | None:
    """The resolution chosen in CS2's video settings, or None when the file doesn't say."""
    try:
        # While CS2 is recording, the live file can hold the recording's window size.
        text = settings_guard.original(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    found = {key: int(value) for key, value in _SIZE.findall(text)}
    width, height = found.get("defaultres", 0), found.get("defaultresheight", 0)
    return (width, height) if 640 <= width <= 7680 and 480 <= height <= 4320 else None


def played_size(steam: Path | None, accounts: list[str], steamid: str = "") -> tuple[int, int] | None:
    """The resolution ``steamid`` plays at when that account is used on this PC; otherwise
    that of the account signed in last. ``accounts`` are this PC's, most recent first."""
    if steam is None:
        return None
    first = [str(steamid)] if str(steamid) in accounts else []
    for sid in dict.fromkeys(first + list(accounts)):
        path = video_file(steam, sid)
        size = read_size(path) if path else None
        if size:
            return size
    return None


def same_shape(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return abs(a[0] * b[1] / (a[1] * b[0]) - 1) < 0.01      # 1366x768 and 1360x768 count as 16:9


def screen_shape(*sizes: tuple[int, int] | None) -> tuple[int, int] | None:
    """The common screen shape nearest to the widest of these sizes. Given the desktop's pixels
    and the panel's millimetres, it is the panel's real shape even while the desktop runs at 4:3."""
    ratios = [size[0] / size[1] for size in sizes if size and size[0] > 0 and size[1] > 0]
    if not ratios:
        return None
    return min(SHAPES, key=lambda shape: abs(math.log(shape[0] / shape[1] / max(ratios))))


def layout(size: tuple[int, int], shape: tuple[int, int] | None = None, desktop: tuple[int, int] | None = None,
           fit: str = "stretch") -> dict:
    """How to record someone who plays at ``size`` on this PC: {"window", "frame", "fit"}.

    The CS2 window has their resolution, as far as the ``desktop`` has room for it. A 16:9
    picture, or one with the ``shape`` of the screen itself, is also the finished video,
    untouched ("native"). Anything else, such as 4:3, is stretched to the screen's shape or
    gets black bars, as their screen shows it.
    """
    width, height = bounded_size(*size)
    if desktop and (width > desktop[0] or height > desktop[1]):
        scale = min(desktop[0] / width, desktop[1] / height)
        width, height = bounded_size(int(width * scale), int(height * scale))
    window, shape = (width, height), shape or WIDE
    if same_shape(window, WIDE) or same_shape(window, shape):
        return {"window": window, "frame": window, "fit": "native"}
    lines = next(n for n in (1080, 1440, 2160) if n >= height)
    return {"window": window, "frame": bounded_size(round(lines * shape[0] / shape[1]), lines),
            "fit": fit if fit in FITS else "stretch"}


def window_in(own: dict, frame: tuple[int, int]) -> tuple[int, int, str] | None:
    """Their CS2 window (width, height, fit) for a video of size ``frame``; None = the frame itself."""
    window = tuple(own["window"])
    if window == tuple(frame):
        return None
    if same_shape(window, frame):
        return (*window, "stretch")                 # only scaled
    # An undistorted picture (16:10, ultrawide) keeps its shape in a video of another shape.
    return (*window, "pad" if own["fit"] == "native" else own["fit"])


def pictures(saved) -> dict[str, str]:
    """The usable part of the saved choices for other players: {steamid: a key of PICTURES}."""
    if not isinstance(saved, dict):
        return {}
    return {str(sid): choice for sid, choice in saved.items() if isinstance(choice, str) and choice in PICTURES}


def picture_window(choice: str, frame: tuple[int, int]) -> tuple[int, int, str] | None:
    """The CS2 window of another player whose picture the user set to ``choice``; None = the frame itself."""
    if choice not in PICTURES:
        return None
    width, height, fit = PICTURES[choice]
    return (*bounded_size(frame[1] * width // height, frame[1]), fit)
