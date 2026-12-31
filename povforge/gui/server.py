"""PovForge app: a small local web server plus a page that drives the pipeline.

Run with ``povforge gui`` (or the packaged PovForge.exe). It listens on
127.0.0.1 only and opens a native WebView2 window on Windows (with a browser
fallback). Recording runs ``povforge run`` as a child process, so
the app shows the same steps and messages as the command line.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as _ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __version__, cut_rules, fsutil
from ..key_bindings import keyboard_options, normalize_bindings
from .demos import (DEMO_SUFFIXES, MATCH_PACK_SUFFIXES, _demo_revision, _inspection_file, _inspection_key, _known_demos,
                    _remember_demo, demo_source, is_demo, scan_demos)
from .prefs import (AGENT_SWITCHES, FRAME_RATES, MUSIC_SWITCHES, SIDEBAR_MODES, WORK_DIR_NAME, app_dir, load_prefs,
                    music_entries, prefs_notice, record_fps, save_prefs, sidebar_order, update_appearance)
from .updater import Updater
# Not used here, but other modules and the tests reach them through this one.
from .demos import INSPECT_VERSION, find_demos      # noqa: F401
from .prefs import default_output                   # noqa: F401

STATIC = Path(__file__).parent / "static"
MATCH_SELECTION_LIMIT = 20
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
                 ".woff2": "font/woff2", ".png": "image/png", ".json": "application/json"}


# --- requests in progress, and the settings handed to one recording -------------------
# (the app's own saved settings are in prefs.py)

_INSPECT_LOCK = threading.Lock()
MAX_BODY_BYTES = 32 * 1024 * 1024        # any request; the largest accepted one is an editor image (24 MiB)
AGENT_BODY_BYTES = 1024 * 1024           # an AI assistant's call: a few names and paths
REVIEW_BODY_BYTES = 8 * 1024 * 1024      # the captions of one selection, far above any real reel
MEDIA_GRANTS = 256                       # addresses of audio the page may play; the oldest goes first
REJECTED_BODY_BYTES = 1024 * 1024        # how much of a refused request is read before answering
REJECTED_BODY_SECONDS = 2.0              # ... and for how long in total
REJECTED_BODY_PAUSE = 0.25               # a body of unknown length ends when nothing comes for this long


def _count_inspection(app, step: int) -> None:
    # Request threads and the matchmaking watcher count together: an unlocked += loses updates,
    # and a wrong count either keeps the app from quitting or lets an update interrupt a read.
    with _INSPECT_LOCK:
        app.inspecting = getattr(app, "inspecting", 0) + step


@contextmanager
def inspecting(app):
    """Marks a demo being read: the app neither quits nor updates meanwhile."""
    _count_inspection(app, 1)
    try:
        yield
    finally:
        _count_inspection(app, -1)
def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # a JSON string is a valid TOML basic string


def write_job_config(prefs: dict, videos: Path | None = None, looks: dict | None = None,
                     sizes: dict | None = None) -> Path:
    """povforge.toml for one run, from the app's switches; ``videos`` = folder for the finished video.
    ``sizes`` (see ``task_sizes``) = the video's size and the CS2 windows of players not in ``looks``."""
    lines = ["[output]", f"dir = {_toml_str(prefs['output'])}"]
    if videos is not None:
        videos.mkdir(parents=True, exist_ok=True)
        lines.append(f"videos = {_toml_str(str(videos))}")
    labels = normalize_bindings(prefs.get("key_bindings"))
    lines += ["", "[overlay]", f"keyboard = {str(prefs.get('keyboard') is True).lower()}",
             f"reel_keyboard = {str(prefs.get('reel_keyboard') is True).lower()}",
             f"utility_keyboard = {str(prefs.get('utility_keyboard', True) is True).lower()}",
             f"execute_keyboard = {str(prefs.get('execute_keyboard', True) is True).lower()}", "",
             "[overlay.key_bindings]", *(f"{key} = {_toml_str(label)}" for key, label in labels.items()), "",
             "[intro]", f"enabled = {str(bool(prefs['intro'])).lower()}", "",
             "[highlights]", "enabled = false", "",      # highlights are made as a reel now
             "[upload]", f"enabled = {str(bool(prefs.get('upload', True))).lower()}"]
    w, h = sizes["frame"] if sizes else record_size(prefs)
    lines += ["", "[record]", f"width = {w}", f"height = {h}", f"fps = {record_fps(prefs)}",
              'video_options = "-c:v libx264 -pix_fmt yuv420p -preset veryfast -crf 12"',
              f"player_look = {str(bool(prefs.get('player_look', True))).lower()}"]
    window = lambda size: [f"game_width = {size[0]}", f"game_height = {size[1]}", f"fit = {_toml_str(size[2])}"]  # noqa: E731
    if sizes and sizes["everyone"]:
        lines += window(sizes["everyone"])
    from .. import pro_settings
    lines += ["", "[record.look_urls]"]
    for sid, url in (prefs.get("player_look_urls") or {}).items():
        if re.fullmatch(r"\d{1,20}", str(sid)) and (url == "off" or pro_settings.valid_url(url)):
            lines.append(f'"{sid}" = {_toml_str(url)}')
    for sid, look in (looks or {}).items():
        if not re.fullmatch(r"\d{1,20}", str(sid)) or not isinstance(look, dict):
            continue
        game = look.get("game") if isinstance(look.get("game"), list) else None
        lines += ["", f'[record.looks."{sid}"]',
                  f"resolution = {_toml_str(str(look.get('resolution') or ''))}",
                  f"source = {_toml_str(str(look.get('source') or ''))}",
                  f"game_width = {int(game[0]) if game else 0}", f"game_height = {int(game[1]) if game else 0}",
                  f"fit = {_toml_str(look.get('fit') if look.get('fit') in ('stretch', 'pad') else 'stretch')}",
                  "commands = [" + ", ".join(_toml_str(str(c)) for c in look.get("commands", [])[:80]) + "]"]
    for sid, size in (sizes or {}).get("players", {}).items():
        if re.fullmatch(r"\d{1,20}", sid) and sid not in (looks or {}):
            lines += ["", f'[record.looks."{sid}"]', "picture_only = true", *window(size), "commands = []"]
    lines += ["", "[compose]", "crf = 15", 'preset = "medium"', ""]
    if prefs.get("utility_language") == "en":
        lines.append('chapter_lang = "en"')
    f = app_dir() / "last-run.toml"
    app_dir().mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines), encoding="utf-8")
    return f


# --- recording size ----------------------------------------------------------------

SIZES = {"1080": (1920, 1080)}


def screen_size() -> tuple[int, int] | None:
    """The main screen's resolution in real pixels (Windows), or None if unknown."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class DEVMODE(ctypes.Structure):
            _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                        ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
                        ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                        ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG),
                        ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
                        ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                        ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                        ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD),
                        ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
                        ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                        ("dmDisplayFrequency", wintypes.DWORD)]
        dm = DEVMODE()
        dm.dmSize = ctypes.sizeof(DEVMODE)
        if ctypes.windll.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):   # ENUM_CURRENT_SETTINGS
            return int(dm.dmPelsWidth), int(dm.dmPelsHeight)
    except Exception:
        pass
    return None


def fitting_sizes(screen: tuple[int, int] | None) -> list[str]:
    """The 16:9 recording sizes that fit on the screen (CS2 records in a window on it)."""
    if screen is None:
        return list(SIZES)
    sw, sh = screen
    fit = [k for k, (w, h) in SIZES.items() if w <= sw and h <= sh]
    return fit


def record_size(prefs: dict, screen: tuple[int, int] | None = None) -> tuple[int, int]:
    """1080p, including after loading older preferences. Videos of the user's own play
    follow their CS2 resolution instead (``task_sizes``)."""
    return SIZES["1080"]


def panel_size() -> tuple[int, int] | None:
    """The main screen's physical width and height in millimetres, or None if unknown."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        user.GetDC.argtypes, user.GetDC.restype = [wintypes.HWND], wintypes.HDC
        user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        gdi.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
        dc = user.GetDC(None)
        try:
            size = gdi.GetDeviceCaps(dc, 4), gdi.GetDeviceCaps(dc, 6)       # HORZSIZE, VERTSIZE
        finally:
            user.ReleaseDC(None, dc)
        return size if min(size) > 0 else None
    except Exception:
        return None


def own_accounts() -> list[str]:
    """Only Steam's currently active account for the default CS2 resolution.

    The matchmaking watcher owns login history. Picture matching never reads it.
    """
    if sys.platform == "win32":
        import winreg
        from ..own_video import STEAM_ID_BASE
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess") as key:
                number, kind = winreg.QueryValueEx(key, "ActiveUser")
            if kind == winreg.REG_DWORD and 0 < number < 2**32:
                return [str(STEAM_ID_BASE + number)]
        except OSError:
            pass
    return []


def _local_player(steam: Path | None, sid: str) -> bool:
    """Check a player already selected in a demo, without scanning Steam accounts."""
    from ..own_video import video_file
    path = video_file(steam, sid) if steam else None
    return bool(path and path.parents[2].is_dir())


def own_displays(prefs: dict, selected=()) -> dict:
    """How the user's own play is recorded: {steamid: own_video.layout plus their resolution as
    "size"}, for the active account and selected local players, plus "pc" for the PC itself.
    None where CS2's settings can't be read. This is also in the page's state, where an empty
    name would keep PowerShell and others from reading any of it."""
    from .. import hlae, own_video
    try:
        accounts = own_accounts()
        steam, desktop = hlae._steam_dir(), screen_size()
        for sid in dict.fromkeys(selected):
            if sid not in accounts and _local_player(steam, sid):
                accounts.append(sid)
        shape = own_video.screen_shape(desktop, panel_size())
    except Exception:
        return {"pc": None}
    out = {}
    for sid in (*accounts, "pc"):
        size = own_video.played_size(steam, accounts, sid)
        out[sid] = {"size": size, **own_video.layout(size, shape, desktop, prefs.get("own_fit"))} if size else None
    return out


# --- a folder per player ----------------------------------------------------------

MULTI_FOLDER = {"zh": "多人集锦", "en": "Multi-player reels"}
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
VIDEO_EXT = (".mp4", ".mkv", ".mov")


def folder_name(s: str) -> str:
    """A name that works as a Windows folder."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(s)).strip(" .")[:60].strip(" .")
    if not s or s.lower() in _RESERVED or s == WORK_DIR_NAME:
        s = (s or "player") + "_"
    return s


def player_folder(prefs: dict, steamid: str, name: str = "") -> str:
    """The folder for a player's videos: their in-game name the first time, then kept
    (a new nickname doesn't split their videos; the user can rename the folder)."""
    folders = prefs.setdefault("player_folders", {})
    entry = folders.get(steamid)
    if entry is None:
        base = folder_name(name or steamid)
        taken = {e["folder"].lower() for e in folders.values()}
        folder, n = base, 2
        while folder.lower() in taken or folder in MULTI_FOLDER.values():
            folder, n = f"{base} ({n})", n + 1
        entry = folders[steamid] = {"folder": folder, "name": name or steamid}
    elif name:
        entry["name"] = name
    return entry["folder"]


def videos_folder(prefs: dict, item: dict) -> Path | None:
    """Where a queue item's video goes: the player's folder, or the multi-player folder
    for a reel of several players (None = the output folder itself)."""
    if item.get('trial') is True:
        from ..trial import FOLDER
        return work_dir(prefs) / FOLDER
    if not prefs.get("by_player", True):
        return None
    base = Path(prefs["output"])
    if item.get("kind") == "reel":
        ids = list(dict.fromkeys(str(i["steamid"]) for i in item.get("reel", [])))
        if len(ids) != 1:
            return base / MULTI_FOLDER.get(prefs.get("lang") or "zh", MULTI_FOLDER["zh"])
        name = next((i.get("name") for i in item["reel"] if i.get("name")), "")
        sid = ids[0]
    else:
        sid, name = str(item.get("steamid", "")), item.get("name", "")
    folder = player_folder(prefs, sid, name)
    custom = prefs["player_folders"][sid].get("path")
    return Path(custom) if custom else base / folder


def _move_into(src: Path, folder: Path) -> Path:
    """Move a file or folder into ``folder`` without overwriting anything."""
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / src.name
    if dest.exists():
        if src.is_dir() and dest.is_dir():
            for child in list(src.iterdir()):
                _move_into(child, dest)
            try:
                src.rmdir()
            except OSError:
                pass
            return dest
        stem, suffix, n = src.stem, src.suffix, 2
        while dest.exists():
            dest, n = folder / f"{stem} ({n}){suffix}", n + 1
    src.replace(dest)
    return dest


def _archive_video_files(video: Path, dest: Path, work: Path) -> None:
    """Retain older upload materials and the time index when organizing finished videos."""
    from ..video_index import relocate
    relocate(video, dest, work)
    for suffix in (".jpg", ".txt"):
        extra = video.with_suffix(suffix)
        if extra.is_file():
            _move_into(extra, work / "投稿素材" / dest.stem)


def rename_player_folder(prefs: dict, steamid: str, new: str) -> None:
    """Rename a player's folder, on disk too (merging into a folder of that name if there is one)."""
    folders = prefs.get("player_folders", {})
    entry = folders.get(steamid)
    if entry is None:
        raise ValueError("unknown player")
    new = folder_name(new)
    if new == entry["folder"]:
        return
    if any(e["folder"].lower() == new.lower() for sid, e in folders.items() if sid != steamid):
        raise ValueError("taken")
    base = Path(prefs["output"])
    src, dst = base / entry["folder"], base / new
    if src.is_dir():
        if dst.exists() and src.resolve() != dst.resolve():
            for child in list(src.iterdir()):
                _move_into(child, dst)
            src.rmdir()
        else:
            src.replace(dst)              # also a change of upper/lower case only
    entry["folder"] = new


def _video_owners(base: Path) -> dict[str, tuple[str, str]]:
    """Finished video name -> (steamid, player name), from the jobs that made them."""
    owners: dict[str, tuple[str, str]] = {}
    for root in (base / WORK_DIR_NAME, base):
        if not root.is_dir():
            continue
        for rec in root.glob("*/published.json"):
            try:
                video = json.loads(rec.read_text(encoding="utf-8")).get("video", "")
                player = json.loads((rec.parent / "plan.json").read_text(encoding="utf-8"))["player"]
                if video:
                    owners[video] = (str(player["steamid"]), str(player["name"]))
            except Exception:
                continue
    return owners


def _known_players(base: Path) -> dict[str, str]:
    """steamid -> name of every player with a job in the work folder."""
    out: dict[str, str] = {}
    for root in (base / WORK_DIR_NAME, base):
        if root.is_dir():
            for f in root.glob("*/plan.json"):
                try:
                    p = json.loads(f.read_text(encoding="utf-8"))["player"]
                    out[str(p["steamid"])] = str(p["name"])
                except Exception:
                    continue
    return out


def organize_existing(prefs: dict) -> str:
    """Once: sort the videos already in the output folder into player folders.

    If the output folder already is one player's folder (say .../Pro POV/donk with
    only donk666's videos), it becomes that player's folder and its parent the new
    output folder, so nothing in it has to move but the work files. Returns a note."""
    prefs["organized"] = True
    base = Path(prefs["output"])
    if not base.is_dir():
        return ""
    videos = [v for v in base.iterdir() if v.is_file() and v.suffix.lower() in VIDEO_EXT]
    owners = _video_owners(base)
    players = _known_players(base)
    whose: dict[Path, tuple[str, str]] = {}
    for v in videos:
        if v.name in owners:
            whose[v] = owners[v.name]
        else:                                          # a reel: named after its player by default
            for sid, name in sorted(players.items(), key=lambda x: -len(x[1])):
                if name and v.stem.lower().startswith(name.lower()):
                    whose[v] = (sid, name)
                    break
    ids = {sid for sid, _ in whose.values()}
    if len(ids) == 1 and len(whose) == len(videos):
        sid, name = next(iter(whose.values()))
        here = base.name.lower()
        if here and (here in name.lower() or name.lower() in here) and base.parent != base:
            parent = base.parent
            if (base / WORK_DIR_NAME).is_dir():
                _move_into(base / WORK_DIR_NAME, parent)
            for video in videos:
                _archive_video_files(video, video, parent / WORK_DIR_NAME)
            prefs.setdefault("player_folders", {})[sid] = {"folder": base.name, "name": name}
            prefs["output"] = str(parent)
            print(f"Sorted by player: {base} is now {name}'s folder in {parent}", flush=True)
            return str(parent)
    moved = 0
    for v, (sid, name) in whose.items():
        dest = _move_into(v, base / player_folder(prefs, sid, name))
        _archive_video_files(v, dest, base / WORK_DIR_NAME)
        moved += 1
    if moved:
        print(f"Sorted by player: {moved} video(s) moved into player folders in {base}", flush=True)
    return str(base) if moved else ""


# --- work files ------------------------------------------------------------------

def work_dir(prefs: dict) -> Path:
    return Path(prefs["output"]) / WORK_DIR_NAME


def recording_storage(prefs: dict, item: dict) -> list[dict]:
    from ..preflight import storage
    import copy
    target = videos_folder(copy.deepcopy(prefs), item)
    paths = {'output':Path(prefs['output']), 'work':work_dir(prefs)}
    if target is not None:
        paths['destination'] = target
    return storage(paths)


# --- each player's own look (prosettings.net) ------------------------------------------

_looks_lock = threading.Lock()
LOOK_DAYS, LOOK_ERROR_HOURS = 7, 12


def _looks_file() -> Path:
    return app_dir() / "player-looks.json"


def _read_looks() -> dict:
    try:
        data = json.loads(_looks_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_looks(data: dict) -> None:
    fsutil.atomic_write_text(_looks_file(), json.dumps(dict(list(data.items())[-500:]), ensure_ascii=False))


def player_look(prefs: dict, steamid: str, name: str, *, refresh: bool = False, lookup=None) -> dict:
    """Whose settings record this player: "own" (the user), "found" (a pro's, from prosettings.net),
    or the player's own as far as the demo has them: "off" (the user said they are not this pro),
    "missing" or "error". Cached for a week (failures for half a day) so recording rarely waits
    on the network."""
    from .. import hlae, pro_settings
    sid = str(steamid)
    base = {"steamid": sid, "name": name}
    if sid in own_accounts() or _local_player(hlae._steam_dir(), sid):
        return {**base, "state": "own"}            # the user: never looked up, whatever was entered before
    if prefs.get("player_look", True) is not True:
        return {**base, "state": "off"}
    choice = (prefs.get("player_look_urls") or {}).get(sid, "")
    if choice == "off":
        return {**base, "state": "off"}
    if not pro_settings.valid_url(choice):
        choice = pro_settings.known_players().get(sid, {}).get("source", "")
    known_url = pro_settings.valid_url(choice)
    url = choice if known_url else pro_settings.page_url(name)
    if not url:
        return {**base, "state": "missing", "url": ""}
    with _looks_lock:
        cached = _read_looks().get(sid)
    if isinstance(cached, dict) and cached.get("url") == url and not refresh:
        stamp = cached.get("fetched")
        age = time.time() - stamp if type(stamp) in (int, float) and 0 <= stamp < 2**63 else -1
        if 0 <= age < (LOOK_DAYS * 86400 if cached.get("state") == "found" else LOOK_ERROR_HOURS * 3600):
            return {**cached, **base}
    if not known_url and not refresh:
        # Only the explicit lookup button may send a nickname from a private demo.
        return {**base, "state": "local", "url": ""}
    try:
        look = (lookup or pro_settings.lookup)(url=url)
        entry = {"state": "found", "url": url, **look, "fetched": time.time()}
    except Exception as e:
        missing = getattr(e, "code", None) == 404
        if isinstance(cached, dict) and cached.get("state") == "found" and cached.get("url") == url and not missing:
            return {**cached, **base, "stale": True}       # offline: keep the last good copy
        entry = {"state": "missing" if missing else "error", "url": url, "error": str(e)[:200], "fetched": time.time()}
    with _looks_lock:
        data = _read_looks()
        data.pop(sid, None)
        data[sid] = entry
        try:
            _write_looks(data)
        except OSError:
            pass
    return {**entry, **base}


def task_players(item: dict) -> list[tuple[str, str]]:
    """(steamid, name) of everyone whose first person a task records."""
    if item.get("kind") != "reel":
        return [(str(item.get("steamid", "")), str(item.get("name", "")))]
    out = {}
    for r in item.get("reel", []):
        out.setdefault(str(r.get("steamid", "")), str(r.get("name") or "").split(" → ")[0])
        if r.get("teammate"):
            out.setdefault(str(r["teammate"]), str(r.get("teammate_name") or ""))
        if r.get("opponent"):
            names = str(r.get("name") or "").split(" → ")
            out.setdefault(str(r["opponent"]), names[1] if len(names) > 1 else "")
    return [(sid, name) for sid, name in out.items() if sid]


def task_looks(prefs: dict, item: dict, lookup=None) -> dict:
    if not prefs.get("player_look", True):
        return {}
    looks = {}
    for sid, name in task_players(item):
        try:
            entry = player_look(prefs, sid, name, lookup=lookup)
        except Exception:
            continue
        if entry.get("state") == "found":
            looks[sid] = entry
    return looks


def task_sizes(prefs: dict, item: dict, looks: dict) -> dict:
    """The size of a task's video and the CS2 window of everyone without published settings:
    {"frame", "everyone", "players": {steamid: window}}; a window is (width, height, fit),
    None or absent when it is simply the frame.

    The user is recorded at their own resolution, which also decides the video's size when
    no pro is in it. A demo doesn't say what other players use, so they get 16:9 or what the
    user chose for them, and a video with several people is always 16:9."""
    from .. import own_video
    players = [sid for sid, _ in task_players(item) if sid not in looks]
    displays = own_displays(prefs, players)
    mine = [sid for sid in displays if sid in players]          # whatever their order in the task
    matching = prefs.get("player_look", True)
    own = displays[mine[0] if mine else "pc"] if mine or not matching else None
    frame = record_size(prefs)
    if own and not looks and (not matching or len(mine) == len(players)
                              or own_video.same_shape(own["frame"], own_video.WIDE)):
        frame = own["frame"]
    if not matching:                    # everyone is recorded with this PC's settings
        return {"frame": frame, "everyone": own_video.window_in(own, frame) if own else None, "players": {}}
    chosen = own_video.pictures(prefs.get("player_pictures"))
    # Also those who are not in the task's list: a clutch reel replays opponents in their own picture.
    windows = {sid: own_video.window_in(display, frame) for sid, display in displays.items()
               if sid != "pc" and display and sid not in looks}
    windows |= {sid: own_video.picture_window(choice, frame) for sid, choice in chosen.items() if sid not in displays}
    return {"frame": frame, "everyone": None, "players": {sid: size for sid, size in windows.items() if size}}


def folder_size(path: Path, *, exclude: str | None = None) -> int:
    total = 0
    for root, dirs, files in os.walk(path):
        if Path(root) == path and exclude in dirs:
            dirs.remove(exclude)
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def clean_work(prefs: dict) -> int:
    """Remove disposable recording data while keeping the published video indexes."""
    from ..video_index import INDEX_DIR
    d = work_dir(prefs)
    if not d.is_dir() or d.name != WORK_DIR_NAME:
        return 0
    if d.is_symlink() or getattr(d, "is_junction", lambda: False)():
        raise ValueError("The work folder is a link. Check the chosen output folder.")
    size = folder_size(d, exclude=INDEX_DIR)
    for child in d.iterdir():
        if child.name == INDEX_DIR:
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    if not any(d.iterdir()):
        d.rmdir()
    return size


# --- reading a demo (finding them is in demos.py) -----------------------------------

_INSPECT_COUNT = 12
_INSPECT_BYTES = 12 * 1024 * 1024
_inspect_cache: dict[tuple[str, tuple[int, ...]], tuple[dict, int]] = {}
_inspect_cache_lock = threading.Lock()


def _inspection_size(value) -> int:
    """Conservative heap estimate for JSON data. Count shared keys each time."""
    size = sys.getsizeof(value)
    if isinstance(value, dict):
        size += sum(sys.getsizeof(k) + _inspection_size(v) for k, v in value.items())
    elif isinstance(value, (list, tuple)):
        size += sum(_inspection_size(v) for v in value)
    return size


def _cached_inspection(key) -> dict | None:
    with _inspect_cache_lock:
        entry = _inspect_cache.pop(key, None)
        if entry is not None:
            _inspect_cache[key] = entry
            return entry[0]
    return None


def _remember_inspection(key, info: dict) -> None:
    # Inspections on different stripes run concurrently. Keep their expensive
    # parsing outside this lock. Eviction never removes the on-disk results.
    try:
        size = _inspection_size(info)
    except RecursionError:
        size = _INSPECT_BYTES + 1
    with _inspect_cache_lock:
        # A richer inspection supersedes a cached summary for the same
        # revision even if the new result will only fit on disk.
        _inspect_cache.pop(key, None)
        if size > _INSPECT_BYTES:
            return
        total = size + sum(n for _, n in _inspect_cache.values())
        while _inspect_cache and (len(_inspect_cache) >= _INSPECT_COUNT or total > _INSPECT_BYTES):
            _, evicted = _inspect_cache.pop(next(iter(_inspect_cache)))
            total -= evicted
        _inspect_cache[key] = (info, size)


def _check_demo_revision(src: Path, revision: list[int]) -> None:
    if _demo_revision(src) != revision:
        raise RuntimeError("读取期间 Demo 已更换，请重新打开。 The demo changed while it was being read. Please open it again.")


def inspect_demo(path: str, work_dir: Path) -> dict:
    from ..demo import load_demo, load_scoreboard, unpack_demo, event_round_end
    from ..faceit import match_id
    from ..intro import pretty_map

    src = Path(path)
    revision = _demo_revision(src)
    key = (_inspection_key(src), tuple(revision))
    cached = _cached_inspection(key)
    if cached is not None:
        return cached
    dem = unpack_demo(src, work_dir / "demos")
    d = load_demo(dem)
    try:
        tick = getattr(d, "scoreboard_tick", None)
        teams = load_scoreboard(dem, len(d.rounds), tick) if tick is not None else load_scoreboard(dem, len(d.rounds))
    except Exception:
        teams = []
    # per player and round: kills, and whether they died
    ends = [event_round_end(d, r) for r in d.rounds]
    starts = [r.freeze_end_tick for r in d.rounds]

    def round_of(tick: int) -> int | None:
        for i, (a, b) in enumerate(zip(starts, ends)):
            if a <= tick < b:
                return i
        return None

    n = len(d.rounds)
    kills = {p.steamid: [0] * n for p in d.players}
    event_kills = {p.steamid: [0] * n for p in d.players}
    from ..reel_events import first_person_kills
    for i, (a, b) in enumerate(zip(starts, ends)):
        for death in first_person_kills([death for death in d.deaths if a <= death.tick < b]):
            if death.attacker_steamid in event_kills:
                event_kills[death.attacker_steamid][i] += 1
    died = {p.steamid: [False] * n for p in d.players}
    for death in d.deaths:
        i = round_of(death.tick)
        if i is None:
            continue
        if death.victim_steamid in died:
            died[death.victim_steamid][i] = True
        a = death.attacker_steamid
        if a in kills and death.is_frag():
            kills[a][i] += 1
    # kills, headshots and won clutches per round (for the highlight reel)
    table = {}
    sides = {}
    sides_error = ""
    try:
        from ..demo import round_sides
        from ..highlights import round_table
        sides = round_sides(dem, d.rounds)
        table = round_table(d.rounds, d.deaths, d.winners, sides,
                            event_ends={r.number: end for r, end in zip(d.rounds, ends)})
    except Exception as exc:
        # Keep the demo usable, but say so: without sides there are no duels,
        # victim replays, headshot or clutch counts.
        sides_error = f"{type(exc).__name__}: {exc}"
        print(f"Reading the teams of {src.name} failed: {sides_error}", flush=True)

    def per_round(sid: str) -> dict:
        # Every list has one entry per round, also for a player the demo's tables miss:
        # the page reads an empty list as "no rounds at all".
        rows = table.get(sid)
        event_k, gone = event_kills.get(sid, [0] * n), died.get(sid, [False] * n)
        if not rows:
            return {"rounds_k": kills.get(sid, [0] * n), "rounds_event_k": event_k, "rounds_died": gone,
                    "rounds_hs": [0] * n, "rounds_clutch": [0] * n, "rounds_won": [None] * n}
        return {"rounds_k": [r.kills for r in rows], "rounds_event_k": event_k, "rounds_died": gone,
                "rounds_hs": [r.headshots for r in rows], "rounds_clutch": [r.clutch for r in rows],
                "rounds_won": [r.won for r in rows]}

    known = {p.steamid for t in teams for p in t.players}
    loose = [p for p in d.players if p.steamid not in known]
    out_teams = [{"name": t.name, "score": t.score,
                  "players": [{"steamid": p.steamid, "name": p.name, "k": p.kills, "d": p.deaths,
                               "a": p.assists, "adr": round(p.adr), "hs": round(p.hs_pct), **per_round(p.steamid)}
                              for p in t.players]} for t in teams]
    if loose:
        out_teams.append({"name": "", "score": None,
                          "players": [{"steamid": p.steamid, "name": p.name, "k": None, "d": None, "a": None,
                                       "adr": None, "hs": None, **per_round(p.steamid)} for p in loose]})
    from ..coop import clutch_rounds
    from ..reel_events import duel_events
    info = {"path": str(src), "name": src.name, "map": d.map_name, "map_pretty": pretty_map(d.map_name),
            "duels": duel_events(d, sides), "sides_error": sides_error, "tickrate": d.tickrate,
            "coop_version": 2, "coop_rounds": clutch_rounds(d, sides, automatic=True),
            "rounds": n, "minutes": round(d.last_tick / d.tickrate / 60, 1), "faceit_match": match_id(src.name),
            "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(src.stat().st_mtime)), "teams": out_teams}
    from ..recording_details import build
    info['recording_details'] = build(d)
    _check_demo_revision(src, revision)
    _remember_inspection(key, info)
    score = f"{out_teams[0]['score']}:{out_teams[1]['score']}" if len(out_teams) >= 2 and out_teams[1]["score"] is not None else ""
    _remember_demo(str(src), info["map_pretty"], score, revision=revision)
    return info


def demo_upgrade_status(path: str, work: Path) -> dict:
    """Whether today's CS2 can play this demo: upgrade '' / 'needed' / 'unsupported'.
    Never cached with the demo's details: converting changes it."""
    from .. import demo_upgrade
    from ..demo import unpack_demo
    try:
        raw = unpack_demo(path, work / "demos")
        return {"upgrade": demo_upgrade.state(raw),
                "demo_version": demo_upgrade.patch_label(demo_upgrade.patch_number(raw)),
                "upgraded": demo_upgrade.converted_copy(raw) is not None,
                "upgrade_source": demo_upgrade.SOURCE_URL}
    except Exception as e:      # a check that fails must not hide the demo
        print(f"Checking the CS2 version of {Path(path).name} failed: {e}", flush=True)
        return {"upgrade": "", "demo_version": "", "upgraded": False, "upgrade_source": demo_upgrade.SOURCE_URL}


_inspect_locks = [threading.Lock() for _ in range(32)]


def _inspect_cause(output: str, *, allow_plain: bool = True) -> str:
    """Prefer the final exception over its traceback, notes and PyInstaller footer."""
    plain = ""
    # A JSON string (e.g. a player name) may contain Unicode line separators.
    for raw in reversed(output.split("\n")):
        line = re.sub(r"^\[PYI-\d+:ERROR\]\s*", "", raw.strip())
        if not line or line.startswith(("[PYI-", "Failed to execute script ", "{")):
            continue
        if re.match(r"(?:\w+\.)*\w*(?:Error|Exception)(?::|$)|\[(?:Errno|WinError) \d+\]", line):
            return line
        if allow_plain and not plain and not raw[0].isspace() and not line.startswith(("[", "}", "]", '"', 'File "')):
            plain = line
    return "" if "Traceback (" in output else plain


def _inspect_message(src: Path, cause: str) -> str:
    """Keep one short diagnostic. The GUI and assistant both surface this message."""
    from ..diagnostics import redact

    kind, _, detail = cause.partition(":")
    code = re.match(r"\s*(\[(?:Errno|WinError) \d+\])", detail)
    prefix = f"{kind}: " + (code[1] + " " if code else "")
    if kind == "PermissionError":
        if "demos.json" in detail:
            return prefix + "无法写入比赛历史。 Check write access to demos.json."
        return prefix + "访问被拒绝，请检查 Demo 和工作目录的权限。 Permission denied. Check file and folder access."
    if kind == "FileNotFoundError":
        return prefix + "找不到所需文件，请确认 Demo 仍在原位置。 File not found. Check the demo location."
    if kind == "MemoryError":
        return prefix + "可用内存不足。 Not enough memory to read the demo."
    if kind == "KeyError":  # Keys can be match participants.
        return prefix + "缺少比赛数据。 A required value is missing from the demo."

    message = redact(cause.replace(str(src), "[demo]").replace(src.name, "[demo]"))
    if message == "[sensitive line removed]" or re.search(
            r"(?i)\b(?:players?|player_(?:id|name)|steam_?id(?:64)?|steam_\d|cookie|token|credentials?|passwd|pwd)\b"
            r"|\d{15,}|\[U:\d+:"
            r"|(?:\d{1,3}\.){3}\d{1,3}|(?<!\w)(?:[\da-f]{1,4}:[\da-f]{0,4}:|::[\da-f])", message):
        return "解析失败，已隐藏敏感信息。 Demo reader error (sensitive details hidden)."
    return message if len(message) <= 300 else message[:299] + "…"


def inspect_isolated(path: str, work_dir: Path, details: bool = False, *, coop: bool = False) -> dict:
    """inspect_demo in a child process: reading a big demo then can't stall the
    app, and a crash in the demo parser can't take the app down with it."""
    # Concurrent clicks/windows share one parse. Bounded locks avoid accumulating
    # one lock per demo; distinct stripes can still parse independently.
    src = Path(path)
    try:
        with _inspect_locks[hash(_inspection_key(src)) % len(_inspect_locks)]:
            return _inspect_saved(path, work_dir, details, coop)
    except subprocess.TimeoutExpired:
        raise RuntimeError("读取 Demo 超时。 Reading the demo timed out.") from None
    except OSError as exc:
        raise RuntimeError(_inspect_message(src, f"{type(exc).__name__}: {exc}")) from None


def _inspect_saved(path: str, work_dir: Path, details: bool = False, coop: bool = False) -> dict:
    from ..recording_details import VERSION as details_version
    src = Path(path)
    revision = _demo_revision(src)
    disk_key = _inspection_key(src)
    key = (disk_key, tuple(revision))
    def usable(info):
        data, rate = info.get('recording_details'), info.get('tickrate')
        return ((not details or isinstance(data, dict) and data.get('version') == details_version)
                and (not coop or info.get('coop_version') == 2 and isinstance(info.get('coop_rounds'), list)
                     and type(rate) in (int, float) and 0 < rate < float('inf')))
    cached = _cached_inspection(key)
    if cached is not None and usable(cached):
        return cached
    saved = _inspection_file(disk_key)
    if saved.exists():                        # read before, even in an earlier session
        try:
            info = json.loads(saved.read_text(encoding="utf-8"))
            if not isinstance(info, dict):
                raise ValueError("Invalid demo cache")
        except (ValueError, OSError, RecursionError):
            info = None
        # Bind a legacy summary on first reuse. The filename alone cannot
        # distinguish a new file that preserves the old size and timestamp.
        if info is not None and "_source_revision" not in info and usable(info):
            known = _known_demos().get(str(src), {})
            if known.get("revision", revision) == revision:
                _check_demo_revision(src, revision)
                info["_source_revision"] = revision
                try:
                    fsutil.atomic_write_text(saved, json.dumps(info, ensure_ascii=False))
                except (OSError, UnicodeError):
                    info = None
        if info is not None and info.pop("_source_revision", None) == revision and usable(info):
            _check_demo_revision(src, revision)
            _remember_inspection(key, info)
            return info
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run(cli_command("inspect", str(src), "--json", "--work", str(work_dir)),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=900, env=env, creationflags=flags)
    out = [l for l in r.stdout.split("\n") if l.startswith("{")]
    if r.returncode != 0 or not out:
        # stdout belongs to --json. Never display arbitrary match data as an error.
        cause = _inspect_cause(r.stderr) or _inspect_cause(r.stdout, allow_plain=False)
        if cause:
            raise RuntimeError(_inspect_message(src, cause))
        if not r.returncode:
            raise RuntimeError("Demo 解析器未返回结果。 The demo reader returned no result.")
        raise RuntimeError(f"Reading the demo failed (exit code {r.returncode}).")
    info = json.loads(out[-1])
    _check_demo_revision(src, revision)
    _remember_inspection(key, info)
    try:
        fsutil.atomic_write_text(saved, json.dumps({**info, "_source_revision": revision}, ensure_ascii=False))
    except OSError:
        pass  # Saving an optional cache must not prevent opening the demo.
    return info


def analyze_isolated(path: str) -> dict:
    """style.analyze in a child process (it can take a while on a long video).
    ``path`` may also be a link: the child downloads a small copy first."""
    from ..style import is_link
    if not is_link(path) and not Path(path).is_file():
        raise ValueError("The video was not found.")
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run(cli_command("analyze-style", str(path).strip(), "--json"), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800, env=env, creationflags=flags)
    out = [l for l in r.stdout.splitlines() if l.startswith("{")]
    if r.returncode != 0 or not out:
        tail = (r.stderr or r.stdout).strip().splitlines()
        raise RuntimeError(tail[-1] if tail else f"Reading the video failed (exit code {r.returncode}).")
    return json.loads(out[-1])


def stop_reference_process(proc) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/pid", str(proc.pid), "/t", "/f"],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=15)


def reference_isolated(*args: str, owner=None) -> dict:
    """Bounded reference task; timeout also stops its own download/encoder children."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    launch = owner.launch if owner is not None else subprocess.Popen
    proc = launch(cli_command("reference", *args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                  text=True, encoding="utf-8", errors="replace",
                  env=dict(os.environ, PYTHONIOENCODING="utf-8"), creationflags=flags,
                  start_new_session=sys.platform != "win32")
    try:
        try:
            stdout, stderr = proc.communicate(timeout=900)
        except subprocess.TimeoutExpired:
            stop_reference_process(proc)
            proc.communicate()
            raise RuntimeError("Reference preparation timed out. Try a shorter local video.") from None
    finally:
        if owner is not None:
            with owner.process_lock:
                owner.processes.discard(proc)
    lines = [line for line in stdout.splitlines() if line.startswith("{")]
    if proc.returncode or not lines:
        detail = (stderr or stdout).strip().splitlines()
        raise RuntimeError(detail[-1] if detail else "Reference processing failed.")
    return json.loads(lines[-1])


class ReferenceLibrary:
    """Only opaque session IDs can expose selected preview media to the browser."""
    def __init__(self):
        import tempfile
        self.temp = tempfile.TemporaryDirectory(prefix="povforge-references-", ignore_cleanup_errors=True)
        self.items: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.process_lock = threading.Lock()
        self.processes = set()
        self.closed = False

    def launch(self, *args, **kwargs):
        with self.process_lock:
            if self.closed:
                raise RuntimeError("Reference session is closed.")
            proc = subprocess.Popen(*args, **kwargs)
            self.processes.add(proc)
            return proc

    def prepare(self, source: str) -> dict:
        import uuid
        if not self.lock.acquire(blocking=False):
            raise ValueError("A reference is already being prepared.")
        folder = Path(self.temp.name) / uuid.uuid4().hex
        try:
            if self.closed:
                raise RuntimeError("Reference session is closed.")
            result = reference_isolated("prepare", source, "--folder", str(folder), owner=self)
            key = folder.name
            with self.process_lock:
                if self.closed:
                    raise RuntimeError("Reference session is closed.")
                self.items[key] = result
            # The window uses one current source; retain a few recent sources for in-flight requests.
            while len(self.items) > 4:
                old = next(iter(self.items))
                self.items.pop(old)
                shutil.rmtree(Path(self.temp.name) / old, ignore_errors=True)
            return {"id": key, "title": result["title"], "duration": result["duration"],
                    "preview": f"/api/style/video?id={key}"}
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        finally:
            self.lock.release()

    def get(self, key: str) -> dict:
        if self.closed or key not in self.items:
            raise ValueError("Reference expired. Import it again.")
        return self.items[key]

    def close(self) -> None:
        with self.process_lock:
            self.closed = True
            processes = list(self.processes)
        for proc in processes:
            stop_reference_process(proc)
        self.items.clear()
        self.temp.cleanup()


# --- recording job -----------------------------------------------------------------

def cli_command(*args: str) -> list[str]:
    if getattr(sys, "frozen", False):          # packaged app: povforge-cli.exe sits next to PovForge.exe
        cli = Path(sys.executable).with_name("povforge-cli.exe")
        return [str(cli if cli.exists() else sys.executable), *args]
    return [sys.executable, "-m", "povforge.cli", *args]


def rounds_spec(rounds: list[int]) -> str:
    """[1,2,3,7,9,10] -> '1-3,7,9-10'."""
    rs = sorted(set(rounds))
    parts, i = [], 0
    while i < len(rs):
        j = i
        while j + 1 < len(rs) and rs[j + 1] == rs[j] + 1:
            j += 1
        parts.append(str(rs[i]) if i == j else f"{rs[i]}-{rs[j]}")
        i = j + 1
    return ",".join(parts)


def _reel_commentary(source: str, item: dict) -> str:
    """Validate on admission and again before a recovered or waiting task starts."""
    from .. import effects
    from ..commentary.inputs import normalize_source
    from ..commentary.captions import language
    from ..commentary.style import normalize_style

    if not isinstance(source, str):
        raise ValueError("Invalid commentary source.")
    language(item.get("commentary_subtitles", "auto"))
    if "commentary_style" in item:
        normalize_style(item["commentary_style"])
    rows = item.get("reel") or []
    if (item.get("kind") != "reel" or item.get("trial") or len({r["demo"] for r in rows}) != 1
            or any(r.get("mode", "kills") != "kills" for r in rows)):
        raise ValueError("「解说与字幕」请只选一个 Demo，不支持试录。 "
                         "Commentary & subtitles requires a single demo and does not support trial recording.")
    if effects.normalize(item.get("effects")) != effects.normalize({}):
        raise ValueError("请关闭特效、回放和音乐，保留正常速度。 "
                         "Use the default reel settings without effects, replays or music.")
    normalized = normalize_source(source)
    # The picker already returned a resolved path. If a parent directory has
    # since been redirected, the new target was never picked.
    if not normalized.startswith("https://") and normalized != source:
        raise ValueError("The commentary video moved. Select it again.")
    return normalized


def _reel_rows(items: list, commentary: str, *, reviewed=False) -> list[dict]:
    """Reel rows as a task stores them. Admission and the caption review must read a selection alike."""
    from ..reel import ReelItem
    if not isinstance(items, list) or len(items) > 10000:
        raise ValueError("Invalid reel selection.")
    reel = []
    for source in items:
        if (not isinstance(source, dict) or type(source.get("round")) is not int
                or not isinstance(source.get("demo"), str) or not isinstance(source.get("steamid"), str)):
            raise ValueError("Invalid reel selection.")
        fields = {"demo": source["demo"], "steamid": source["steamid"], "round": source["round"],
                  "mode": str(source.get("mode", "kills")), "opponent": str(source.get("opponent", "")),
                  "weapons": source.get("weapons", []), "traits": source.get("traits", [])}
        if "keep_outro" in source and source["keep_outro"] is not False:
            if not commentary:
                raise ValueError("请先添加赛事解说。 Choose a commentary source first.")
            fields["keep_outro"] = source["keep_outro"]
        for key in ("cut_start", "cut_end", "outro_seconds", "commentary_start", "commentary_end", "end_round"):
            if source.get(key) is not None:
                if not commentary:
                    raise ValueError("手动选段请先添加赛事解说。 Choose commentary before editing rounds.")
                fields[key] = source[key]
        if fields["mode"] in ("utility", "execute"):
            if not reviewed:
                raise ValueError("Select utility from the match overview first.")
            fields["revision"] = source["revision"]
            if fields["mode"] == "execute":
                fields.update(execute_id=source["execute_id"], entry=source["entry"])
                if "edit" in source:
                    fields["edit"] = source["edit"]
            else:
                fields["throw_id"] = source["throw_id"]
        if fields["mode"] == "coop":
            fields.update(teammate=source.get("teammate", ""), switches=source.get("switches", []),
                          auto_director=source.get("auto_director", False))
        validated = ReelItem(**fields)
        fields["weapons"], fields["traits"] = list(validated.weapons), list(validated.traits)
        if validated.edit is not None:
            fields["edit"] = validated.edit
        if validated.mode == "coop":
            fields["switches"] = [list(cut) for cut in validated.switches]
            fields["teammate_name"] = str(source.get("teammate_name") or "")[:160]
        reel.append({**fields, "name": str(source.get("name") or "")})
    if not reel:
        raise ValueError("No rounds in the reel.")
    return reel


def caption_store():
    """Drafts and confirmed captions live beside the queue, outside the work files that can be cleared."""
    from ..commentary.review import Store
    return Store(app_dir() / "captions")


def _confirmed_captions(value, task: dict) -> dict:
    """The proofread captions a task names must exist, be intact and belong to this very selection.
    Checked when the task is added and again before it starts, however long it waited."""
    from ..commentary import review, reviewed
    if not isinstance(value, dict) or not isinstance(value.get("sha256"), str):
        raise ValueError(reviewed.DAMAGED)
    language = task.get("commentary_subtitles", "auto")
    source = task.get("commentary", "")
    if not source or language == "off":
        raise ValueError(reviewed.MISMATCH)
    frozen = reviewed.load(caption_store().confirmed(value["sha256"]), value["sha256"])
    if frozen.language != language or frozen.request != review.request_digest(task["reel"], source, language):
        raise ValueError(reviewed.MISMATCH)
    return {"sha256": frozen.sha256, "captions": sum(len(s.captions) for s in frozen.segments)}


def recording_start(owner):
    """All GUI, assistant and automatic starts use the application's update lock."""
    updater = getattr(owner, "updater", None)
    return updater.recording_start() if updater is not None else nullcontext(True)


class Job:
    """One `povforge run` child process and what it has reported so far."""

    STAGES = ["read", "record", "overlays", "intro", "compose", "extras", "cut", "done"]

    def __init__(self, *, updater=None):
        self.updater = updater
        self.lock = threading.Lock()
        self.on_finish = None        # called (outside the lock) when the child process ends
        self.reset()

    def reset(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.cancelling = False
        self._finish_notified = False
        self.state = "idle"          # idle | running | done | error | cancelled
        self.stage = ""
        self.lines: deque[str] = deque(maxlen=200)
        self.recorded: list[int] = []
        self.planned: list[int] = []
        self.step = (0, 0)           # (done, total) within the current stage
        self.result = ""
        self.highlights = ""
        self.cover = ""
        self.description = ""
        self.title = ""
        self.error = ""
        self.player = ""
        self.demo = ""
        self.item = 0                # queue item being recorded
        self.kind = "match"          # match | reel
        self.continuous_match = False
        self.trial = False
        self.frame: tuple[int, int] | None = None      # the finished video's size
        self.sample = {}
        self.source = (0, 0)         # reel: which demo of how many
        self.started = 0.0

    @property
    def busy(self) -> bool:
        return (self.state == "running" or self.cancelling
                or (self.proc is not None and self.proc.poll() is None))

    def restore_settings(self) -> None:
        """Serialize manual recovery with startup; never restore a live game's files."""
        from .. import hlae, settings_guard
        with self.lock:
            if self.busy or "cs2.exe" in hlae.running_processes():
                raise RuntimeError("Close CS2 and wait for recording cleanup before restoring settings.")
            settings_guard.restore()

    def snapshot(self) -> dict:
        with self.lock:
            return {"state": self.state, "stage": self.stage, "lines": list(self.lines),
                    "recorded": self.recorded, "planned": self.planned, "step": list(self.step),
                    "result": self.result, "highlights": self.highlights, "cover": self.cover,
                    "description": self.description, "title": self.title, "error": self.error,
                    "player": self.player, "demo": self.demo, "item": self.item, "kind": self.kind,
                    "trial": self.trial, "sample": self.sample, "continuous_match": self.continuous_match,
                    "source": list(self.source), "frame": list(self.frame) if self.frame else None,
                    "started": self.started,
                    "elapsed": time.time() - self.started if self.started else 0}

    def start(self, item: dict, prefs: dict) -> None:
        """Start a queue item: a whole-match recording or a highlight reel."""
        from ..recordings import continuous_task
        kind = item.get("kind", "match")
        with recording_start(self) as allowed, self.lock:
            if not allowed:
                raise RuntimeError("正在安装更新，请稍后录制。 An update is being installed.")
            if self.busy:
                raise RuntimeError("A recording is already running.")
            planned = sorted(item.get("rounds") or [])
            continuous = continuous_task(item)
            self.reset()
            self.state, self.stage, self.started = "running", "read", time.time()
            self.player, self.demo, self.item, self.kind = item.get("name", ""), item.get("path", ""), item.get("id", 0), kind
            self.trial = item.get("trial") is True
            self.continuous_match = continuous
            self.planned = planned
        try:
            self._launch(item, prefs, kind)
        except Exception as e:
            with self.lock:
                if not self.cancelling or self.proc is not None:
                    self.state, self.error = "error", str(e)
                    raise
                # Cancellation won the race before Popen. There is no reader
                # thread to notify the queue when preparation has unwound.
                self.cancelling, self._finish_notified = False, True
            if self.on_finish:
                self.on_finish()

    def _launch(self, item: dict, prefs: dict, kind: str) -> None:
        source = item.get("commentary", "")
        if source != "" and _reel_commentary(source, item) != source:
            raise ValueError("The commentary source changed. Select the video again.")
        # Captions the user confirmed are read before anything else: a task whose set is missing,
        # damaged or made for another selection stops here and asks for a new confirmation.
        confirmed = _confirmed_captions(item["commentary_captions"], item) if "commentary_captions" in item else None
        checks = recording_storage(prefs, item)
        if self.cancelling:
            raise RuntimeError("Cancelled during recording preparation.")
        if any(row['state'] == 'error' for row in checks):
            raise RuntimeError('Output/work folder is not writable, is not a directory, or has less than 512 MB free. Check Recording & saving.')
        videos = videos_folder(prefs, item)
        live = item.get('_live_prefs', prefs)
        if live is not prefs:
            for sid, entry in prefs.get('player_folders', {}).items():
                live.setdefault('player_folders', {}).setdefault(sid, entry)
        save_prefs(live)                          # never replace current UI preferences with an old task
        looks = task_looks(prefs, item)
        for sid, look in looks.items():
            self._take(f"Using {look.get('name') or sid}'s own settings from {look.get('url')}")
        sizes = task_sizes(prefs, item, looks)
        self.frame = sizes["frame"]
        self._take("Video size {}x{}".format(*self.frame))
        cfg = write_job_config(prefs, videos, looks, sizes)
        if kind == "reel":
            spec = app_dir() / "reels" / f"reel-{item.get('id', 0)}.json"
            spec.parent.mkdir(parents=True, exist_ok=True)
            payload = {"title": item["name"], "items": item["reel"], "effects": item.get("effects") or {}}
            if source:
                payload["commentary"] = source
                payload["commentary_subtitles"] = item.get("commentary_subtitles", "auto")
                if "commentary_style" in item:
                    payload["commentary_style"] = item["commentary_style"]
                if confirmed is not None:
                    payload["commentary_captions"] = {
                        "path": str(caption_store().confirmed(confirmed["sha256"])), "sha256": confirmed["sha256"]}
            spec.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            args = ["--config", str(cfg), "reel", str(spec)]
        else:
            args = ["--config", str(cfg), "run", item["path"], item["steamid"]]
            if item.get("rounds"):
                args += ["--rounds", rounds_spec(item["rounds"])]
            elif item.get("continuous_match") is not True:
                # Existing v0.x queue entries keep the cut they were created with.
                args.append("--skip-waiting")
        if item.get("trial") is True:
            args.append("--trial")
        if os.environ.get("POVFORGE_PLACEHOLDER"):  # testing without CS2
            args.append("--placeholder")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        command = cli_command(*args)
        with self.lock:
            # A concurrent cancel must either prevent spawning or see the child.
            if self.cancelling:
                raise RuntimeError("Cancelled during recording preparation.")
            proc = self.proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                                text=True, encoding="utf-8", errors="replace", env=env,
                                                creationflags=flags)
        try:
            threading.Thread(target=self._read, args=(proc,), daemon=True).start()
        except (RuntimeError, OSError) as exc:
            # The child already exists. Reap it here if no reader took ownership.
            self._read(proc, failure=exc)

    def _read(self, proc=None, *, failure=None) -> None:
        proc = self.proc if proc is None else proc
        assert proc and proc.stdout
        if failure is None:
            try:
                for raw in proc.stdout:
                    line = raw.rstrip()
                    if line:
                        self._take(line, proc)
            except (OSError, ValueError, RecursionError, OverflowError) as exc:
                failure = exc
        if failure is not None:
            with self.lock:
                if self.proc is not proc or self._finish_notified:
                    return
                cleanup = self.state == "running" and not self.cancelling
                if cleanup:
                    self.cancelling = True
                    self.state, self.result = "error", ""
                    self.error = f"无法读取录制进度 / Recording monitor failed ({type(failure).__name__})."
            if cleanup:
                try:
                    if proc.poll() is None:
                        self._cancel_process(proc)
                finally:
                    with self.lock:
                        self.cancelling = False
        code = proc.wait()
        with self.lock:
            if self.proc is not proc:
                return
            if self.state == "running":
                if code == 0 and self.result:
                    self.state, self.stage = "done", "done"
                else:
                    self.state = "error"
                    self.error = self.error or (self.lines[-1] if self.lines else f"Exit code {code}")
        self._notify_finished(proc)

    def _notify_finished(self, proc) -> None:
        with self.lock:
            if (self.proc is not proc or self.cancelling or self._finish_notified
                    or proc.poll() is None):
                return
            self._finish_notified = True
        if self.on_finish:
            self.on_finish()

    def _take(self, line: str, proc=None) -> None:
        with self.lock:
            if proc is not None and self.proc is not proc:
                return
            self.lines.append(line)
            if self.trial and line.startswith("Trial sample: "):
                try:
                    sample = json.loads(line[len("Trial sample: "):])
                    if isinstance(sample, dict) and type(sample.get('round')) is int:
                        self.sample = sample
                        self.planned = [sample['round']]
                except ValueError:
                    pass
            elif m := re.match(r"Starting CS2 .* record (\d+) clips", line):
                self.stage, self.step = "record", (0, int(m.group(1)))
            elif m := re.match(r"Camera recording \d+/\d+: (\d+) extra shots", line):
                self.stage, self.step = "record", (0, int(m.group(1)))
            elif m := re.match(r"Recorded shot_[A-Za-z0-9_-]+ \((\d+)/(\d+)\)", line):
                self.stage, self.step = "record", (int(m.group(1)), int(m.group(2)))
            elif m := re.match(r"Recorded r(\d+) \((\d+)/(\d+)\)", line):
                self.stage = "record"
                self.recorded.append(int(m.group(1)))
                self.step = (int(m.group(2)), int(m.group(3)))
            elif m := re.match(r"Overlays (\d+)/(\d+)", line):
                self.stage, self.step = "overlays", (int(m.group(1)), int(m.group(2)))
            elif line.startswith(("Taking a screenshot", "Making intro")):
                self.stage, self.step = "intro", (0, 0)
            elif m := re.match(r"Composing (\d+)/(\d+)", line):
                self.stage, self.step = "compose", (int(m.group(1)), int(m.group(2)))
            elif line.startswith("Joining parts"):
                self.stage, self.step = "compose", (1, 1)
            elif line.startswith(("Cutting the highlights", "Making the cover")):
                self.stage, self.step = "extras", (0, 0)
            elif line.startswith("Highlights: "):
                self.highlights = line[12:].strip()
            elif line.startswith("Cover: "):
                self.cover = line[7:].strip()
            elif line.startswith("Description: "):
                self.description = line[13:].strip()
                try:
                    self.title = Path(self.description).read_text(encoding="utf-8").splitlines()[0]
                except Exception:
                    self.title = ""
            elif m := re.match(r"Reel source (\d+)/(\d+)", line):
                self.stage, self.step = "read", (0, 0)
                self.source = (int(m.group(1)), int(m.group(2)))
                self.recorded = []
            elif m := re.match(r"(?:Cutting the reel|Effects: moment|Camera editing) (\d+)/(\d+)", line):
                self.stage, self.step = "cut", (int(m.group(1)), int(m.group(2)))
            elif line.startswith(("Joining the reel", "Effects: joining", "Effects: sound")):
                self.stage, self.step = "cut", (1, 1)
            elif line.startswith("Done: "):
                self.result = line[6:].strip()
            elif line.startswith("Error: "):
                self.error = line[7:].strip()

    def cancel(self, *, expected: tuple | None = None) -> bool:
        with self.lock:
            if expected is not None and expected != (self.item, self.state, self.started, (self.title or self.player or "")[:80]):
                return False
            if self.state != "running" or self.cancelling:
                return False
            proc = self.proc
            self.cancelling = True
            self.state = "cancelled"
            if proc is None:
                return True  # start() finishes the cancellation without touching CS2
        try:
            self._cancel_process(proc)
        finally:
            with self.lock:
                self.cancelling = False
            self._notify_finished(proc)
        return True

    def _cancel_process(self, proc) -> None:
        from .. import hlae, settings_guard
        try:
            if sys.platform == "win32":
                # Stop preparation first, so it cannot launch a game after the
                # ownership check. A historical backup does not authorize this job.
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run(["taskkill", "/pid", str(proc.pid), "/t", "/f"],
                               capture_output=True, creationflags=flags, timeout=15)
                if settings_guard.owned_by(proc.pid):
                    subprocess.run(["taskkill", "/im", "cs2.exe", "/f"], capture_output=True,
                                   creationflags=flags, timeout=15)
            else:
                proc.terminate()
        except (OSError, subprocess.TimeoutExpired) as e:
            self._take(f"Could not stop the recording process: {e}")
        owns_game = settings_guard.owned_by(proc.pid)

        def game_open() -> bool:
            try:
                return "cs2.exe" in hlae.running_processes()
            except (OSError, subprocess.TimeoutExpired):
                return True     # not knowing counts as open: the settings backup stays
        for _ in range(20):
            if (not owns_game or not game_open()) and proc.poll() is not None:
                break
            time.sleep(0.5)
        if (owns_game and game_open()) or proc.poll() is None:
            self._take("Error: The recording process or CS2 is still open. Your settings backup is kept. "
                       "Close both, then run: povforge restore-settings")
            return
        if not owns_game:
            if settings_guard.pending():
                self._take("Error: An earlier CS2 settings backup is still pending. "
                           "Close CS2, then run: povforge restore-settings")
            else:
                self._take("Cancelled before recording; no CS2 settings were changed.")
            return
        try:
            changed = settings_guard.restore()
            if settings_guard.pending():
                self._take("Error: Your CS2 settings could not be fully restored. "
                           "Run: povforge restore-settings")
            else:
                self._take(f"Your CS2 settings are back as before ({changed} file(s) put back).")
        except Exception as e:
            self._take(f"Error: Could not restore your CS2 settings ({e}). "
                       "Run: povforge restore-settings")


class Queue:
    """Recordings waiting their turn; runs them one after another through Job."""

    def __init__(self, job: Job, prefs: dict, *, store: Path | None = None, checker=None):
        from .. import queue_store
        self.job, self.prefs = job, prefs
        self.lock = threading.Lock()
        self.store = store
        self.checker = checker
        self.items, self.save_error, self.next_id = queue_store.load_with_next_id(store)
        # An unreadable snapshot stays where it is until something has to be saved.
        self.unreadable = bool(self.save_error) and store is not None and Path(store).exists()
        self.recovered = any(i['state']=='queued' for i in self.items)
        self.paused = self.recovered
        job.on_finish = self._finished
        self._sweep_captions()

    def _save(self):
        from ..queue_store import save
        if self.recovered and not any(i['state']=='queued' for i in self.items):
            self.recovered=False
            self.paused=False
        if self.unreadable:
            kept = fsutil.quarantine(self.store)
            if kept is None and Path(self.store).exists():
                self.save_error = ('Saved tasks could not be read. The original snapshot was kept, '
                                   'so tasks added now are not saved.')
                return
            self.unreadable = False
            if kept is not None:
                print(f"Saved tasks could not be read; the file was kept as {kept}", flush=True)
        self.save_error = save(self.store, self.items)

    def snapshot(self) -> dict:
        with self.lock:
            return {"items": [dict(i) for i in self.items], "paused": self.paused,
                    "recovered": self.recovered, "save_error": self.save_error}

    def add(self, path: str, steamid: str, name: str, rounds: list[int], map_pretty: str, *, trial=False,
            hold=False, continuous_match=True, require_saved=False) -> dict:
        return self._add({"kind": "match", "continuous_match": not rounds and continuous_match is True,
                          "path": path, "steamid": steamid, "name": name, "rounds": rounds,
                          "map": map_pretty, "trial": trial is True}, hold=hold, require_saved=require_saved)

    def add_matches(self, matches: list[dict], batch_id: str) -> None:
        if not isinstance(batch_id, str) or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", batch_id):
            raise ValueError("Invalid recording batch ID.")
        if not isinstance(matches, list) or not matches:
            raise ValueError("Choose matches for the recording queue.")
        if len(matches) > MATCH_SELECTION_LIMIT:
            raise ValueError(f"Choose up to {MATCH_SELECTION_LIMIT} matches per selection.")
        fields, seen = [], set()
        for row in matches:
            if not isinstance(row, dict):
                raise ValueError("Invalid match selection.")
            path, sid = row.get("path"), row.get("steamid")
            if not isinstance(path, str) or not 1 <= len(path) <= 8192 or not is_demo(Path(path)):
                raise ValueError("A selected demo is unavailable.")
            if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,79}", sid):
                raise ValueError("Choose a player for each match.")
            name, map_name = row.get("name", ""), row.get("map", "")
            if not all(isinstance(v, str) and len(v) <= 160 for v in (name, map_name)):
                raise ValueError("Invalid player or map name.")
            key = demo_source(Path(path)).resolve()
            if key in seen:
                raise ValueError("Choose each match once.")
            seen.add(key)
            fields.append({"kind": "match", "path": str(key), "steamid": sid, "name": name, "map": map_name,
                           "rounds": [], "trial": False, "batch_id": batch_id,
                           "continuous_match": row.get("continuous_match", True) is True})
        self._add_many(fields, batch_id=batch_id)

    def add_reel(self, title: str, items: list[dict], summary: str = "", fx: dict | None = None, *, trial=False,
                 hold=False, reviewed=False, commentary: str = "", commentary_subtitles: str = "auto",
                 commentary_style: dict | None = None, commentary_captions: dict | None = None,
                 require_saved=False) -> dict:
        """A highlight reel: items are {demo, steamid, round} in the order they appear;
        ``fx`` the effects chosen for it (see effects.py). ``commentary_captions`` names the
        captions the user proofread for exactly this selection: {"sha256": ...}."""
        from .. import effects
        if not isinstance(title, str) or not isinstance(summary, str):
            raise ValueError("Invalid reel title or summary.")
        reel = _reel_rows(items, commentary, reviewed=reviewed and not trial and not commentary)
        sources = {row["demo"] for row in reel}
        if len(sources) > MATCH_SELECTION_LIMIT:
            distinct_demos = {demo_source(Path(path)).resolve() for path in sources}
            if len(distinct_demos) > MATCH_SELECTION_LIMIT:
                raise ValueError(f"Choose up to {MATCH_SELECTION_LIMIT} matches per selection.")
        options = effects.normalize(fx)
        if any(row["mode"] == "coop" for row in reel):
            if any(row["mode"] != "coop" for row in reel):
                raise ValueError("Use one content mode per reel.")
            if len({(Path(row["demo"]).resolve(), row["round"]) for row in reel}) != len(reel):
                raise ValueError("Choose one POV plan per match and round.")
            from ..coop import normalize_camera
            options["camera"] = normalize_camera((fx or {}).get("camera"),
                                                 automatic=any(row["auto_director"] for row in reel))
        task = {"kind": "reel", "name": title or "Highlights", "reel": reel, "rounds": [],
                "path": "", "steamid": "", "map": summary, "effects": options, "trial": trial is True}
        if commentary != "":
            task["commentary_subtitles"] = commentary_subtitles
            if commentary_style is not None:
                from ..commentary.style import normalize_style
                task["commentary_style"] = normalize_style(commentary_style)
            task["commentary"] = _reel_commentary(commentary, task)
            if commentary_captions is not None:
                # The task keeps the name of its own frozen set. Editing the draft later makes a new set.
                task["commentary_captions"] = _confirmed_captions(commentary_captions, task)
        elif commentary_subtitles != "auto" or commentary_style is not None or commentary_captions is not None:
            raise ValueError("请先添加赛事解说。 Choose a commentary source first.")
        if reel[0]["mode"] in ("utility", "execute"):
            task["utility_language"] = "en" if self.prefs.get("lang") == "en" else "zh"
            switch = reel[0]["mode"] + "_keyboard"
            return self._add(task, hold=hold, saved_settings={switch: True, **self.prefs}, require_saved=require_saved)
        return self._add(task, hold=hold, require_saved=require_saved)

    def record_trial_selection(self, item_id: int) -> dict:
        """Queue the original selection and the exact options used for its trial."""
        from copy import deepcopy
        with self.lock:
            source = next((i for i in self.items if i["id"] == item_id), None)
            if not source or source.get("trial") is not True or source["state"] != "done":
                raise ValueError("The sample is unavailable.")
            fields = {k: deepcopy(source[k]) for k in ("kind", "path", "steamid", "name", "rounds", "map", "reel", "effects", "continuous_match")
                      if k in source}
            saved = deepcopy(source.get("settings") or {})
        return self._add(fields, saved_settings=saved)

    def _add(self, fields: dict, *, saved_settings=None, hold=False, require_saved=False) -> dict:
        return self._add_many([fields], saved_settings=saved_settings, hold=hold, require_saved=require_saved)[0]

    def _add_many(self, rows: list[dict], *, batch_id=None, saved_settings=None, hold=False,
                  require_saved=False) -> list[dict]:
        """``hold``: work an AI assistant added waits for an explicit start when nothing is
        recording, so the game is never launched by adding alone; behind a running
        recording it takes its turn as usual."""
        from ..queue_store import MAX_ITEMS, settings, validate_selection
        with self.lock:
            for row in rows:
                validate_selection(row)
            if batch_id:
                previous = [i for i in self.items if i.get("batch_id") == batch_id]
                if previous:
                    changed = len(previous) != len(rows) or any(
                        item.get(key) != value for item, row in zip(previous, rows) for key, value in row.items())
                    if changed:
                        raise ValueError("This batch ID already belongs to another selection.")
                    return previous
            if len(self.items) + len(rows) > MAX_ITEMS:
                raise ValueError("录制队列已满，请先清理已完成任务。 The recording queue is full.")
            options = settings(self.prefs if saved_settings is None else saved_settings)
            items = [{"id": self.next_id + n, **fields, "state": "queued", "result": "", "highlights": "",
                      "cover": "", "description": "", "title": "", "error": "", "settings": options}
                     for n, fields in enumerate(rows)]
            self.next_id += len(items)
            self.items.extend(items)
            was_paused = self.paused
            if hold:
                if not (getattr(self.job, "busy", self.job.state == "running")
                        or any(i["state"] == "running" for i in self.items)):
                    self.paused = True
            # Adding another task (including a newly downloaded replay) is
            # never a request to resume a manually paused or held queue.
            self._save()
            if (batch_id or require_saved) and self.save_error:
                del self.items[-len(items):]
                self.next_id -= len(items)
                self.paused = was_paused
                raise OSError(self.save_error)
        self._start_next()
        return items

    def _start_next(self, *, resume=False, expected: tuple | None = None) -> bool:
        # This includes the interval between selecting the next item, saving
        # the running state and entering Job.start, before job.busy is true.
        with recording_start(self.job) as allowed:
            return self._dispatch(allowed, resume, expected)

    def _dispatch(self, allowed: bool, resume: bool, expected: tuple | None) -> bool:
        with self.lock:
            if expected is not None and expected != tuple(i["id"] for i in self.items if i["state"] == "queued"):
                return False
            if not allowed:
                self.paused = True
                return False
            if resume:
                self.paused = self.recovered = False
                self._save()
            if (self.paused or (self.checker is not None and self.checker.busy)
                    or getattr(self.job, "busy", self.job.state == "running")
                    or any(i["state"] == "running" for i in self.items)):
                return resume
            item = next((i for i in self.items if i["state"] == "queued"), None)
            if item is None:
                return False
            item["state"] = "running"
            from ..recordings import signature
            from ..queue_store import settings
            # Tasks saved before reel overlays and custom labels must keep their original look.
            task_prefs = {**self.prefs, "reel_keyboard": False, "key_bindings": {},
                          **settings(item.get('settings', {}))}
            mode = (item.get('reel') or [{}])[0].get('mode', 'kills') if item.get('kind') == 'reel' else 'match'
            if mode == "utility":
                # An old selection used the highlight switch. Respect its saved
                # choice even if the preference changed since it was queued.
                saved = item.get("settings", {})
                enabled = saved.get("utility_keyboard", saved.get("reel_keyboard", True)) is True
                task_prefs.update(utility_keyboard=enabled, reel_keyboard=enabled,
                                  utility_language=item.get("utility_language", "zh"))
            elif mode == "execute":
                # New tasks snapshot this switch. Older tasks predate the overlay
                # and did not give their users a chance to confirm the bindings.
                enabled = item.get("settings", {}).get("execute_keyboard") is True
                task_prefs.update(execute_keyboard=enabled, reel_keyboard=enabled,
                                  utility_language=item.get("utility_language", "zh"))
            item['_record_profile'] = signature(task_prefs, mode, item=item)
            self._save()
        try:
            self.job.start({**item, '_live_prefs':self.prefs}, task_prefs)
        except Exception as e:
            with self.lock:
                item["state"], item["error"] = "error", str(e)
                self.paused = True
                self._save()
            return False
        return True

    def _finished(self) -> None:
        snap = self.job.snapshot()
        with self.lock:
            item = next((i for i in self.items if i["id"] == snap["item"]), None)
            if item is not None:
                item["state"] = snap["state"]
                for k in ("result", "highlights", "cover", "description", "title", "error"):
                    item[k] = snap[k]
                if item.get('trial'):
                    item['sample'] = snap.get('sample', {})
            if snap["state"] == "cancelled":
                self.paused = True       # stopping one recording pauses the rest
            completed = dict(item) if item is not None and not item.get('trial') and snap['state'] == 'done' else None
            if completed and completed.get('_record_profile') and snap.get('frame'):
                completed['_record_profile'] = {**completed['_record_profile'], 'frame': snap['frame']}
            self._save()
            if (completed and completed.get('result') and self.checker is not None
                    and completed.get('settings', {}).get('check_video', True)):
                self.checker.submit(completed['result'])
        if completed:
            from ..recordings import remember
            if completed.get('kind') == 'reel':
                known = _known_demos()
                metadata = [known.get(i['demo']) for i in completed.get('reel', [])] if isinstance(known,dict) else []
                completed['maps'] = list(dict.fromkeys(m['map'] for m in metadata
                    if isinstance(m,dict) and isinstance(m.get('map'),str) and m['map']))
                # Utility inspection is separate from the match library's map cache.
                # Its reviewed task always refers to one demo, even with a custom title.
                if (not completed['maps'] and completed.get('map') and completed.get('reel')
                        and completed['reel'][0].get('mode') in ('utility', 'execute')):
                    from ..intro import pretty_map
                    completed['maps'] = [pretty_map(completed['map'])]
            remember(app_dir(), completed, self.prefs, snap.get('elapsed', 0))
        self._start_next()

    def pause(self) -> None:
        """The recording that runs finishes; nothing after it starts until resume()."""
        with self.lock:
            self.paused = True
            self._save()

    def resume(self, *, expected: tuple | None = None) -> bool:
        return self._start_next(resume=True, expected=expected)

    def retry(self, item_id: int) -> None:
        with self.lock:
            for i in self.items:
                if i["id"] == item_id and i["state"] in ("error", "cancelled"):
                    i["state"], i["error"] = "queued", ""
                    break
            else:
                return  # A stale retry must not start unrelated or recovered work.
            if not any(other is not i and other["state"] == "queued" for other in self.items):
                self.paused = self.recovered = False
            self._save()
        self._start_next()

    def remove(self, item_id: int, *, expected: tuple | None = None) -> bool:
        with self.lock:
            item = next((i for i in self.items if i["id"] == item_id), None)
            if item is None or item["state"] == "running":
                return False
            if expected is not None and expected != (item_id, item["state"], str(item.get("name") or "")[:80]):
                return False
            self.items.remove(item)
            self._save()
            self._sweep_captions()
            return True

    def clear_finished(self) -> None:
        with self.lock:
            self.items = [i for i in self.items if i["state"] in ("queued", "running")]
            self._save()
            self._sweep_captions()

    def _sweep_captions(self) -> None:
        """Confirmed captions belong to tasks. Once no task names a set, its file goes; the draft stays."""
        if self.store is None or self.save_error or self.unreadable:
            return
        try:
            queue = Path(self.store)
            if not (queue.parent / "captions" / "confirmed").is_dir():
                return
            # Quarantine preserves a damaged queue for recovery. Its referenced sets
            # cannot be inferred from the replacement queue, even after a restart.
            if any(queue.parent.glob(queue.name + ".corrupt-*")):
                return
            from ..commentary.review import Store
            used = {i["commentary_captions"]["sha256"] for i in self.items
                    if isinstance(i.get("commentary_captions"), dict)}
            # Beside this queue's own file, so a queue kept elsewhere never touches another one's sets.
            Store(queue.parent / "captions").sweep(used)
        except (ImportError, OSError, KeyError, TypeError, ValueError, RuntimeError):
            pass


# --- setup (HLAE, FFmpeg, CS2) ------------------------------------------------------

class Setup:
    def __init__(self):
        self.lock = threading.Lock()
        self.installing = ""
        self.message = ""
        self.fraction = -1.0
        self.error = ""
        self._path_generation = 0
        self._path_cache = None

    def poll(self) -> dict:
        """Only the UI heartbeat may briefly reuse tool locations."""
        return self.status(cached_paths=True)

    def status(self, *, cached_paths: bool = False) -> dict:
        from .. import hlae, settings_guard, tools
        from ..config import Config
        out = {"windows": sys.platform == "win32" or bool(os.environ.get("POVFORGE_PLACEHOLDER")),
               "placeholder": bool(os.environ.get("POVFORGE_PLACEHOLDER")), "problems": []}

        def check(key, fn, default=""):
            try:
                out[key] = fn()
            except Exception as e:  # each check on its own: one failure mustn't blank the panel
                out[key] = default
                if not isinstance(e, RuntimeError):
                    out["problems"].append(f"{key}: {e}")

        now = time.monotonic()
        with self.lock:
            cached = self._path_cache if cached_paths and not self.installing else None
            if not cached or now >= cached[0]:
                cached = None
                self._path_generation += 1
                generation = self._path_generation
        if cached:
            out.update(cached[1])
        else:
            cfg = Config()
            check("hlae", lambda: str(hlae.find_hlae(cfg.record)))
            check("ffmpeg", lambda: tools.find_ffmpeg() or "")
            check("ffmpeg_bundled", lambda: bool(tools.bundled_ffmpeg()), False)
            check("cs2", lambda: str(hlae.find_cs2(cfg.record)) if sys.platform == "win32" else "")
            paths = {k: out[k] for k in ("hlae", "ffmpeg", "ffmpeg_bundled", "cs2")}
            with self.lock:
                if generation == self._path_generation and not self.installing:
                    self._path_cache = None if out["problems"] else (now + 6, paths)
        # Never cache live process checks or a pending settings restore.
        check("procs", lambda: set(hlae.running_processes()), set())
        procs = out.pop("procs")
        out["anticheat"] = sorted({n for exe, n in hlae.ANTI_CHEAT.items() if exe in procs})
        out["cs2_running"] = "cs2.exe" in procs
        out["steam_running"] = "steam.exe" in procs if sys.platform == "win32" else True
        check("settings_pending", settings_guard.pending, False)
        with self.lock:
            out["installing"], out["message"] = self.installing, self.message
            out["fraction"], out["install_error"] = self.fraction, self.error
        return out

    def install(self, what: str) -> None:
        from .. import tools
        with self.lock:
            if self.installing:
                return
            self._path_generation += 1
            self._path_cache = None
            self.installing, self.message, self.fraction, self.error = what, "", -1.0, ""

        def progress(msg: str, frac: float) -> None:
            with self.lock:
                self.message, self.fraction = msg, frac

        def work() -> None:
            try:
                for w in (["hlae", "ffmpeg"] if what == "all" else [what]):
                    if w == "hlae" and not self.status()["hlae"]:
                        tools.install_hlae(progress)
                    if w == "ffmpeg" and not tools.find_ffmpeg():
                        tools.install_ffmpeg(progress)
            except Exception as e:
                with self.lock:
                    self.error = str(e)
            finally:
                with self.lock:
                    self.installing = ""
                    self._path_generation += 1
                    self._path_cache = None

        threading.Thread(target=work, daemon=True).start()


# --- desktop helpers -------------------------------------------------------------------

def open_path(path: str, select: bool = False) -> None:
    p = Path(path)
    if sys.platform == "win32":
        # Explorer does the opening (with the default app): it is always running, so
        # the start isn't lost when this request's thread ends straight afterwards
        if select:
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            subprocess.Popen(["explorer", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p.parent if select else p)])


FILE_KINDS = {
    "demo": ("CS2 Demo", "*.dem *.dem.zst *.dem.gz *.dem.bz2"),
    "video": ("Video", "*.mp4 *.mov *.mkv *.webm *.avi *.flv *.m4v"),
    "audio": ("Music / game audio", "*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.mp4 *.mov *.mkv *.webm"),
    "movie": ("MP4 / MOV / MKV", "*.mp4 *.mov *.mkv"),
    "image": ("Image", "*.png *.jpg *.jpeg *.webp *.bmp"),
}


def pick_file(initial: str, kind: str = "demo", *, multiple: bool = False) -> str | list[str] | None:
    """Native file dialog (tkinter); runs on its own thread so the server keeps going."""
    result: list[str | list[str] | None] = [None]
    label, pattern = FILE_KINDS.get(kind, FILE_KINDS["demo"])
    if kind == "demo" and multiple:
        label, pattern = "CS2 Demo / RAR / ZIP", pattern + " *.rar *.zip"

    def ask() -> None:
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            try:
                options = dict(title=label, initialdir=initial, filetypes=[(label, pattern), ("All files", "*.*")])
                if multiple:
                    result[0] = list(filedialog.askopenfilenames(**options))
                else:
                    result[0] = filedialog.askopenfilename(**options) or None
            finally:
                root.destroy()
        except Exception:
            result[0] = None

    t = threading.Thread(target=ask)
    t.start()
    t.join()
    return result[0]


def pick_folder(initial: str) -> str | None:
    result: list[str | None] = [None]

    def ask() -> None:
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            result[0] = filedialog.askdirectory(initialdir=initial) or None
            root.destroy()
        except Exception:
            result[0] = None

    t = threading.Thread(target=ask)
    t.start()
    t.join()
    return result[0]


# --- HTTP ------------------------------------------------------------------------------

class App:
    def __init__(self):
        self.references = ReferenceLibrary()
        self.prefs = load_prefs()
        if self.prefs.get("folders_set") and self.prefs.get("by_player", True) and not self.prefs.get("organized"):
            try:
                organize_existing(self.prefs)
            except Exception as e:
                print(f"Sorting the videos by player failed: {e}", flush=True)
            save_prefs(self.prefs)
        self.updater = Updater(__version__, busy=self._update_waits_for, quit_app=lambda: self.quit())
        self.job = Job(updater=self.updater)
        from ..video_quality import Manager
        self.checker = Manager(app_dir(), on_idle=lambda: self.queue._start_next())
        self.queue = Queue(self.job, self.prefs, store=app_dir() / 'queue.json', checker=self.checker)
        self.setup = Setup()
        self.update: dict | None = None
        self.quit = lambda: None            # set by main() once the server exists
        from ..agent.bridge import Bridge
        self.agent = Bridge(self.prefs, app_dir(), command=cli_command)     # AI assistants (MCP), off by default
        from ..assistant.engine import Assistant
        self.assistant = Assistant(self, app_dir(), save_prefs)    # the chat inside PovForge; keys kept apart
        self.last_seen = time.time()   # the page asks for state every second or two
        self.bye_at = 0.0              # the page said it was closing (pagehide)
        self.window = None             # native window lifetime, or the owned browser process
        self.inspecting = 0
        self.screen = screen_size()
        from ..auto_mm import Watcher
        self.auto = Watcher(self.prefs, app_dir(), inspect=self._auto_inspect, queue=self.queue,
                            game_busy=self._game_busy, save_prefs=save_prefs)
        threading.Thread(target=self._check_update, daemon=True).start()

    def _auto_inspect(self, path: str) -> dict:
        with inspecting(self):
            return inspect_isolated(path, work_dir(self.prefs), details=True)

    def _game_busy(self) -> str:
        """'' when a queued recording may launch CS2; otherwise why not (the user's own game)."""
        if self.job.busy:
            return ""                        # the running CS2 is ours; queued work waits its turn
        from .. import hlae
        procs = hlae.running_processes()
        if "cs2.exe" in procs:
            return "cs2"
        if any(exe in procs for exe in hlae.ANTI_CHEAT):
            return "anticheat"
        return ""

    def _check_update(self) -> None:
        # through the updater, so "Update" works straight away from what this found
        st = self.updater.check()
        self.update = st["info"] if st["state"] == "available" else None

    def _update_waits_for(self) -> str:
        """Name the work an update would interrupt, without checking the updater itself."""
        if self.job.busy:
            return "recording"
        if getattr(self, 'checker', None) is not None and self.checker.busy:
            return "checking"
        if getattr(self, 'inspecting', 0) > 0:
            return "reading"
        if getattr(getattr(self, "setup", None), "installing", ""):
            return "setup"
        from ..lyric_video import JOBS
        if JOBS.busy():
            return "lyrics"
        return ""

    def busy(self) -> bool:
        from ..lyric_video import JOBS
        return (self.job.busy or (getattr(self, 'checker', None) is not None and self.checker.busy)
                or bool(self.setup.installing) or self.inspecting > 0 or JOBS.busy()
                or self.updater.status()["state"] in ("downloading", "installing"))

    def quit_reason(self, now: float) -> str:
        """Why the app should close now ('' = keep running). The window is what
        counts: while it's open the app stays, however rarely a hidden or
        minimised page gets to check in (browsers slow those pages down)."""
        if self.busy():
            return ""
        if getattr(self.window, "tray_available", False) and self.window.poll() is None:
            # A hidden WebView can stop polling. Only the native form owns its lifetime.
            return ""
        if self.bye_at and self.last_seen <= self.bye_at and now - self.bye_at > 8:
            return "window closed"
        if self.window is not None:
            if self.window.poll() is None:
                return ""
            return "window closed" if now - self.last_seen > 10 else ""
        return "no window for 3 minutes" if now - self.last_seen > 180 else ""


def _preference_changes(b: dict) -> dict:
    """Validate the entire request before any of it becomes visible to the app."""
    if not isinstance(b, dict):
        raise ValueError("Invalid preferences.")
    changes = keyboard_options(b)
    if "close_to_tray" in b and type(b["close_to_tray"]) is not bool:
        raise ValueError("Invalid close-to-tray setting.")
    if "mode_order" in b:
        modes = b["mode_order"]
        if modes != [] and (not isinstance(modes, list) or len(modes) != len(SIDEBAR_MODES)
                            or not all(key in modes for key in SIDEBAR_MODES)):
            raise ValueError("Invalid sidebar order.")
        changes["mode_order"] = sidebar_order(modes)
    if "demo_order" in b:
        order = b["demo_order"]
        if not isinstance(order, list) or not all(isinstance(path, str) and path for path in order):
            raise ValueError("Invalid match order.")
        changes["demo_order"] = list(dict.fromkeys(order))
    for key in (*MUSIC_SWITCHES, *AGENT_SWITCHES, "intro", "upload", "by_player", "player_look",
                "close_to_tray", "check_video", "commentary_review"):
        if type(b.get(key)) is bool:
            changes[key] = b[key]
    if b.get("lang") in ("", "en", "zh"):
        changes["lang"] = b["lang"]
    if isinstance(b.get("music_library"), list):
        changes["music_library"] = music_entries(b["music_library"])
    if type(b.get("agent_http_port")) is int and 1024 <= b["agent_http_port"] <= 65535:
        changes["agent_http_port"] = b["agent_http_port"]
    if b.get("own_fit") in ("stretch", "pad"):
        changes["own_fit"] = b["own_fit"]
    if b.get("notes_seen") is True:
        changes["notes_seen"] = True
    changes["record_res"] = "1080"
    if type(b.get("record_fps")) is int and b["record_fps"] in FRAME_RATES:
        changes["record_fps"] = b["record_fps"]
    update_appearance(changes, b)
    if "reel_fx" in b or "fx_presets" in b:
        from .. import effects
        if "reel_fx" in b:
            changes["reel_fx"] = effects.normalize(b["reel_fx"])
        if isinstance(b.get("fx_presets"), list):
            changes["fx_presets"] = [{"name": str(x.get("name") or "")[:40],
                                      "fx": effects.normalize(x.get("fx")),
                                      "source": str(x.get("source") or "")[:200]}
                                     for x in b["fx_presets"][:30]
                                     if isinstance(x, dict) and str(x.get("name") or "").strip()]
    return changes


def _save_controls(app, changes: dict) -> dict:
    from .prefs import _PREFS_WRITE_LOCK
    agent = getattr(app, "agent", None)
    with _PREFS_WRITE_LOCK:
        agent_changed = any(k in changes and app.prefs.get(k) != changes[k]
                            for k in (*AGENT_SWITCHES, "agent_http_port"))
        pending = {**app.prefs, **changes}
        pending.pop("upload_4k", None)
        try:
            save_prefs(pending)
        except OSError:
            # Never enable access on a failed write. Explicit revocations stay
            # effective for this session even if they cannot be saved to disk.
            disabled = {k: False for k in AGENT_SWITCHES if changes.get(k) is False}
            if disabled:
                app.prefs.update(disabled)
                if agent is not None:
                    agent.sync()
            raise
        app.prefs.update(changes)
        app.prefs.pop("upload_4k", None)
        response = dict(app.prefs)
    if agent_changed and agent is not None:
        agent.sync()
    return response


class ThreadingHTTPServer(_ThreadingHTTPServer):
    # A cold page requests more styles/scripts in parallel than the stdlib's
    # five-slot listen backlog on Python 3.11/3.12. Avoid loopback SYN retries.
    request_queue_size = 32


def make_handler(app: App):
    from ..library_player import LibraryPlayer
    from .movie_editor import MovieEditor, IMAGE_LIMIT
    from .utility_library import Library
    player=LibraryPlayer()
    editor = MovieEditor()
    utilities = Library()
    # A path typed or posted by the page is not a local file selection. Grants live
    # for this server session; an admitted queue item keeps its own resolved source.
    commentary_files: set[str] = set()
    previews: dict[str, tuple[Path, tuple, str]] = {}
    preview_lock = threading.Lock()
    grants_lock = threading.Lock()
    reviewing = []      # the caption review of this server, made on first use

    def media_stamp(st):
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    def grant_media(sound: Path, folder: Path, suffix: str, kind: str) -> str:
        """A one-session address for one cache file. The page never names a path."""
        if (sound.suffix != suffix or sound.is_symlink() or sound.resolve(strict=True) != sound
                or sound.parent != folder):
            raise ValueError("试听缓存不可用。 Invalid audio preview.")
        # Compare handles on both requests. On Windows stat() and
        # fstat() can report different creation/change timestamps.
        with sound.open("rb") as media:
            st = os.fstat(media.fileno())
            if st.st_nlink != 1:
                raise ValueError("试听缓存不可用。 Invalid audio preview.")
        token = secrets.token_urlsafe(24)
        with grants_lock:       # the review asks for several pieces at once
            while len(previews) >= MEDIA_GRANTS:
                previews.pop(next(iter(previews)))
            previews[token] = (sound, media_stamp(st), kind)
        return "/api/commentary/media/" + token

    def reviews():
        if not reviewing:
            from .. import tools
            from ..config import Config
            from .caption_review import Reviews

            def config():
                cfg = Config(output_dir=Path(app.prefs["output"]), work_dir_name=WORK_DIR_NAME)
                cfg.compose.ffmpeg = tools.find_ffmpeg() or "ffmpeg"
                cfg.record.fps = record_fps(app.prefs)
                return cfg

            def library():
                folders = list(app.prefs["demo_folders"])
                replays = app.auto.folder() if app.prefs.get("auto_mm") else None
                if replays and replays.is_dir():
                    folders.append(str(replays))
                return scan_demos(folders, files=app.prefs.get("demo_files", []))

            reviewing.append(Reviews(app, commentary_files, rows=_reel_rows, source=_reel_commentary, config=config,
                                     work=lambda: work_dir(app.prefs), library=library, grant=grant_media,
                                     keep_alive=lambda: inspecting(app)))
        return reviewing[0]

    class Handler(BaseHTTPRequestHandler):
        csrf_token = secrets.token_urlsafe(32)

        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self._headers(code, len(body), ctype)
            self.wfile.write(body)

        def _headers(self, code: int, length: int, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _json(self, data, code: int = 200) -> None:
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

        def _body_length(self) -> int:
            """Content-Length as sent, or -1 when it is not a size this app accepts."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return -1
            return n if 0 <= n <= MAX_BODY_BYTES else -1

        def _body(self) -> dict:
            n = self._body_length()
            if n < 0:
                raise ValueError("Request is too large.")
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def _refuse(self, message: str, code: int) -> None:
            """Answer a request whose body will not be used. What the client already sent
            is read first (a bounded amount, briefly): closing a socket with unread data
            makes Windows reset the connection, and the client then never sees the answer."""
            self.close_connection = True
            chunked = bool(self.headers.get("Transfer-Encoding"))       # does not say how long it is
            left = REJECTED_BODY_BYTES if chunked else min(max(self._body_length(), 0), REJECTED_BODY_BYTES)
            deadline = time.monotonic() + REJECTED_BODY_SECONDS     # in all, however slowly it arrives
            try:
                while left > 0 and (wait := deadline - time.monotonic()) > 0:
                    self.connection.settimeout(min(wait, REJECTED_BODY_PAUSE) if chunked else wait)
                    chunk = self.rfile.read1(min(left, 65536))
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass
            try:
                self.connection.settimeout(5)
                self._json({"error": message}, code)
            except OSError:
                pass    # the client is gone

        def _demo_library(self, *, extract=False, selected=()):
            folders = list(app.prefs["demo_folders"])
            replays = app.auto.folder() if app.prefs.get("auto_mm") else None
            if replays and replays.is_dir():
                folders.append(str(replays))
            if extract:
                _count_inspection(app, 1)
            try:
                return scan_demos(folders, files=app.prefs.get("demo_files", []),
                                  extract=extract, selected=selected)
            finally:
                if extract:
                    _count_inspection(app, -1)
                    app.last_seen = time.time()

        def _valid_host(self) -> bool:
            # Compare with the socket we actually bound, never a client-supplied origin.
            address, port = self.server.server_address[:2]
            allowed = {f"{address}:{port}"}
            if address == "127.0.0.1":
                allowed.add(f"localhost:{port}")
            hosts = self.headers.get_all("Host", []) if hasattr(self.headers, "get_all") else [self.headers.get("Host", "")]
            return len(hosts) == 1 and hosts[0] in allowed

        def _same_origin(self) -> bool:
            origin = self.headers.get("Origin")
            token = self.headers.get("X-Povforge-Token", "")
            return (self._valid_host() and (origin is None or origin == f"http://{self.headers.get('Host')}")
                    and token.isascii() and secrets.compare_digest(token, self.csrf_token))

        def do_GET(self) -> None:
            if not self._valid_host():
                return self._json({"error": "Forbidden host."}, 403)
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path == "/":
                    page = (STATIC / "index.html").read_text(encoding="utf-8")
                    return self._send(200, page.replace("__POVFORGE_TOKEN__", self.csrf_token).encode("utf-8"),
                                      "text/html; charset=utf-8")
                if url.path.startswith("/static/"):
                    f = (STATIC / url.path[len("/static/"):]).resolve()
                    if STATIC.resolve() in f.parents and f.is_file():
                        return self._file(f)
                    return self._send(404, b"not found", "text/plain")
                if url.path.startswith("/api/"):
                    app.last_seen = time.time()
                if url.path == "/api/state":
                    from .. import effects
                    return self._json({"version": __version__, "match_selection_limit": MATCH_SELECTION_LIMIT,
                                       "tray_available": bool(getattr(getattr(app, "window", None), "tray_available", False)),
                                       "cut_rules": cut_rules.for_page(), "prefs": app.prefs, "prefs_notice": prefs_notice(), "update": app.update,
                                       "setup": getattr(app.setup, "poll", app.setup.status)(), "job": app.job.snapshot(),
                                       "queue": app.queue.snapshot(), "auto": app.auto.status(),
                                       "screen": app.screen, "sizes": fitting_sizes(app.screen),
                                       "own_displays": None,
                                       "effects": {"defaults": effects.DEFAULTS, "presets": effects.PRESETS,
                                                   "transitions": list(effects.TRANSITIONS),
                                                   "grades": [g for g in effects.GRADES if g != "match"]}})
                if url.path == '/api/library/video':
                    path=player.get((q.get('id') or [''])[0])
                    if path is None: return self._send(404,b'not found','text/plain')
                    return self._video(path)
                if url.path.startswith("/api/commentary/media/"):
                    key = url.path.removeprefix("/api/commentary/media/")
                    grant = previews.get(key)
                    if (not grant or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("none", "same-origin")
                            or self.headers.get("Origin") not in (None, f"http://{self.headers.get('Host')}")):
                        return self._send(404, b"not found", "text/plain")
                    path, stamp, kind = grant
                    try:
                        if path.resolve(strict=True) == path and not path.is_symlink():
                            with path.open("rb") as stream:
                                st = os.fstat(stream.fileno())
                                if st.st_nlink == 1 and media_stamp(st) == stamp:
                                    return self._stream_media(stream, st.st_size, kind)
                    except (OSError, RuntimeError):
                        pass
                    return self._send(404, b"not found", "text/plain")
                if url.path == '/api/editor/media':
                    try:
                        with editor.read_media((q.get('id') or [''])[0]) as (media, kind):
                            return self._file(media) if kind == 'image' else self._video(media)
                    except (KeyError, ValueError):
                        return self._send(404, b'not found', 'text/plain')
                if url.path == "/api/style/video":
                    return self._video(Path(app.references.get((q.get("id") or [""])[0])["preview"]))
                if url.path == "/api/job":
                    return self._json({**app.job.snapshot(), "queue": app.queue.snapshot()})
                if url.path == "/api/workfiles":
                    from ..video_index import INDEX_DIR
                    d = work_dir(app.prefs)
                    return self._json({"path": str(d), "bytes": folder_size(d, exclude=INDEX_DIR)})
                if url.path == "/api/update":
                    return self._json(app.updater.status())
                if url.path == "/api/setup":
                    return self._json(app.setup.status())
                if url.path == "/api/lyrics/job":
                    from ..lyric_video import JOBS
                    try:
                        found = JOBS.get(int((q.get("id") or ["0"])[0]), text=True)
                    except ValueError:
                        found = None
                    return self._json(found or {"error": "missing"}, 200 if found else 404)
                if url.path == "/api/demos":
                    return self._json(self._demo_library()["demos"])
                if url.path == '/api/library':
                    from ..recordings import list_videos
                    from .. import video_quality
                    data = list_videos(app_dir(), app.prefs)
                    reports = video_quality._load(app_dir())
                    checker = getattr(app, 'checker', None)
                    for row in data['items']:
                        if row.get('missing'):
                            row['quality'] = None
                            continue
                        row['quality'] = ((checker.status(row['path']) if checker else None)
                                          or video_quality.read(app_dir(), row['path'], data=reports))
                    return self._json(data)
                if url.path == "/api/map-thumbnail":
                    from ..maps import get_map_thumbnail
                    try:
                        thumbnail = get_map_thumbnail((q.get("map") or [""])[0])
                    except (ValueError, OSError):
                        return self._send(404, b"thumbnail unavailable", "text/plain")
                    return self._file(thumbnail)
                if url.path == "/api/radar":
                    from ..maps import get_map
                    name = re.sub(r"[^a-z0-9_]", "", (q.get("map") or [""])[0].lower())
                    return self._file(get_map(name).radar)
                if url.path == "/api/thumb":
                    p = Path((q.get("path") or [""])[0]).resolve()
                    root = Path(app.prefs["output"]).resolve()
                    if root in p.parents and p.suffix.lower() in (".png", ".jpg") and p.is_file():
                        return self._file(p)
                    return self._send(404, b"not found", "text/plain")
                self._send(404, b"not found", "text/plain")
            except Exception as e:
                self._json({"error": str(e)}, 500)

        def _agent_request(self) -> None:
            """/agent/v1/<name>: an AI assistant's call (povforge.agent), with the agent token."""
            bridge = getattr(app, "agent", None)
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                size = -1
            if self.headers.get("Transfer-Encoding") or not 0 <= size <= AGENT_BODY_BYTES:
                self.close_connection = True
                return self._json({"error": "Send a JSON body of at most 1 MB with a Content-Length."}, 413)
            # Read before answering: a refused request still gets its answer, not a reset connection.
            raw = self.rfile.read(size) if size else b""
            auth = self.headers.get("Authorization", "")
            if not (bridge is not None and bridge.enabled() and self._valid_host() and self.headers.get("Origin") is None
                    and auth.isascii() and auth.startswith("Bearer ") and secrets.compare_digest(auth[7:].strip(), bridge.token)):
                return self._json({"error": "PovForge 没有允许 AI 助手控制，或令牌不对。请在设置里打开「允许 AI 助手控制」。"
                                            " / AI assistants are not allowed, or the token is wrong: turn on"
                                            " \"Allow AI assistants\" in PovForge's settings."}, 403)
            from ..agent import service
            name = urlparse(self.path).path[len("/agent/v1/"):]
            try:
                body = json.loads(raw or b"{}")
            except (ValueError, RecursionError):
                return self._json({"error": "The request body is not JSON."}, 400)
            try:
                return self._json(service.call(app, name, body, library=self._demo_library))
            except service.AgentError as e:
                return self._json({"error": str(e)}, 400)
            except KeyError:
                return self._json({"error": f"Unknown agent call: {name}"}, 404)
            except (ValueError, OSError) as e:
                return self._json({"error": f"请求未完成 / Request failed ({type(e).__name__})."}, 400)
            except Exception as e:      # an answer, not a dropped connection the assistant would retry
                print(f"Agent request failed: {type(e).__name__}", flush=True)
                return self._json({"error": "PovForge 出错了 / PovForge failed."}, 500)

        def _assistant(self, path: str, b) -> None:
            """/api/assistant/...: the chat inside PovForge (povforge.assistant). An API key comes in
            once and never goes back out: the page only learns that one is saved."""
            assistant = getattr(app, "assistant", None)
            if assistant is None:
                return self._json({"error": "The chat is not available here."}, 404)
            from ..assistant.engine import ProviderError
            from ..assistant.keys import BadKey
            from ..assistant.providers import BadSetting
            b = b if isinstance(b, dict) else {}
            action = path[len("/api/assistant"):].strip("/")
            try:
                if action == "":
                    return self._json(assistant.info())
                if action == "chat":
                    return self._json(assistant.snapshot())
                if action == "settings":
                    values = {k: b[k] for k in ("provider", "model", "url") if k in b}
                    # A partial change must name its target, even if the active provider changed.
                    previous = b.get("expected")
                    if (("expected" in b and not isinstance(previous, dict))
                            or (previous is None and "provider" not in values)):
                        raise ProviderError("请确认要修改的服务商。", "Confirm which provider to edit.")
                    return self._json(assistant.configure(values, expected=previous))
                target = {k: b[k] for k in ("provider", "url", "model", "settings_revision") if k in b}
                expected = target or None
                if action == "key":
                    return self._json(assistant.set_key(b.get("provider"), b.get("key"), url=b.get("url"),
                                                        expected=target))
                if action == "key/delete":
                    return self._json(assistant.delete_key(target))
                if action == "models":
                    return self._json({"models": assistant.models(expected=expected)})
                if action == "test":
                    return self._json(assistant.test(expected=expected))
                if action == "send":
                    return self._json(assistant.send(b.get("text"), library=self._demo_library, expected=expected))
                if action == "stop":
                    return self._json(assistant.stop())
                if action == "reset":
                    return self._json(assistant.reset())
                if action == "confirm":
                    return self._json(assistant.confirm(b.get("item"), b.get("allow")))
            except ProviderError as e:
                return self._json({"error": e.en if app.prefs.get("lang") == "en" else e.zh}, 400)
            except (BadKey, BadSetting) as e:
                return self._json({"error": str(e)}, 400)
            except OSError as e:
                print(f"Assistant {action} failed: {type(e).__name__}", flush=True)
                return self._json({"error": f"保存失败 / Could not save: {type(e).__name__}"}, 500)
            return self._json({"error": "not found"}, 404)

        def do_POST(self) -> None:
            if urlparse(self.path).path.startswith("/agent/v1/"):
                return self._agent_request()
            if not self._same_origin():
                return self._refuse("Request rejected. Reopen PovForge and try again.", 403)
            if self._body_length() < 0:
                return self._refuse("Request is too large.", 413)
            if self.headers.get("Transfer-Encoding"):
                # Only Content-Length bodies are read; an unread chunked body would be
                # taken for the next request on this connection.
                return self._refuse("Send the request with a Content-Length.", 411)
            url = urlparse(self.path)
            if url.path.startswith("/api/commentary/review/") and self._body_length() > REVIEW_BODY_BYTES:
                return self._refuse("字幕内容过多，无法保存。 Too many captions to save.", 413)
            try:
                if url.path.startswith('/api/editor/'):
                    return self._edit(url)
                b = self._body()
                if url.path == "/api/commentary/preview":
                    return self._commentary_preview(b)
                if url.path == "/api/commentary/windows":
                    return self._commentary_windows(b)
                if url.path.startswith("/api/commentary/review/"):
                    try:
                        return self._json(*reviews().handle(url.path.removeprefix("/api/commentary/review/"), b))
                    finally:
                        app.last_seen = time.time()
                if url.path == "/api/demos/refresh":
                    return self._json(self._demo_library(extract=True))
                if url.path in ("/api/utility/analyze", "/api/queue/add-utility",
                                "/api/execute/analyze", "/api/execute/preview", "/api/queue/add-execute"):
                    name = b.get("path") if isinstance(b, dict) else None
                    if not isinstance(name, str) or not name or len(name) > 8192:
                        return self._json({"error": "Choose a demo from the library."}, 400)
                    try:
                        with inspecting(app):
                            if not any(row["path"] == name for row in self._demo_library()["demos"]):
                                return self._json({"error": "请从比赛库选择 Demo。 Select a listed demo."}, 400)
                            if url.path.endswith("/analyze"):
                                return self._json(utilities.read(Path(name), work_dir(app.prefs),
                                                                 executes=url.path == "/api/execute/analyze"))
                            if url.path == "/api/execute/preview":
                                return self._json(utilities.preview(Path(name), b))
                            title, items, summary = utilities.selection(Path(name), b,
                                                                        execute=url.path == "/api/queue/add-execute")
                            app.queue.add_reel(title, items, summary, reviewed=True)
                            return self._json({**app.job.snapshot(), "queue": app.queue.snapshot()})
                    except ValueError as exc:
                        return self._json({"error": str(exc)}, 400)
                    except (OSError, RuntimeError):
                        return self._json({"error": "无法读取比赛或添加任务。 Cannot read the demo or queue the task."}, 409)
                if url.path == '/api/preflight':
                    from ..preflight import environment
                    sources = b.get('items') or []
                    if b.get('kind') == 'reel' and (not isinstance(sources,list) or len(sources)>10000 or any(
                            not isinstance(s,dict) or not isinstance(s.get('steamid'),str)
                            or not 1<=len(s['steamid'])<=80 or not isinstance(s.get('name',''),str)
                            or len(s.get('name',''))>160 for s in sources)):
                        return self._json({'error':'Invalid preflight selections.'},400)
                    item = {'kind': 'reel', 'reel': sources} if b.get('kind') == 'reel' else {
                        'kind':'match','steamid':str(b.get('steamid') or ''),'name':str(b.get('name') or '')[:80]}
                    item['trial'] = b.get('trial') is True
                    preflight_prefs = app.prefs
                    if 'trial_source' in b:
                        source = next((i for i in app.queue.snapshot()['items'] if i['id'] == b['trial_source']
                                       and i.get('trial') is True and i['state'] == 'done'), None)
                        if not source:
                            return self._json({'error':'The sample is unavailable.'},400)
                        item = {**source, 'trial':False}
                        preflight_prefs = {**app.prefs, **source.get('settings', {})}
                    with recording_start(app) as allowed:
                        if not allowed:
                            return self._json({"error": "正在安装更新。 An update is being installed."}, 409)
                        status = dict(app.setup.status())
                        # These conditions belong to the app's current recording;
                        # queued work begins after its normal cleanup finishes.
                        if getattr(getattr(app, 'job', None), 'busy', False):
                            status.update(cs2_running=False, settings_pending=False)
                        checks = recording_storage(preflight_prefs, item) + environment(status)
                    return self._json({'checks':checks,'ok':not any(r['state']=='error' for r in checks)})
                if url.path.startswith('/api/profiles/'):
                    from .. import record_profiles
                    from .prefs import _PREFS_WRITE_LOCK
                    if url.path not in ("/api/profiles/save", "/api/profiles/apply", "/api/profiles/remove"):
                        return self._json({'error':'Unknown profile action.'}, 404)
                    if not isinstance(b, dict):
                        return self._json({'error':'Invalid profile request.'}, 400)
                    try:
                        selected = None
                        # Only publish fields owned by the profile. A second
                        # window may have revoked access while this was open.
                        with _PREFS_WRITE_LOCK:
                            draft = dict(app.prefs)
                            if url.path == '/api/profiles/apply':
                                selected = record_profiles.apply(draft, b.get('name'))
                                changes = selected["options"]
                            else:
                                if url.path == '/api/profiles/save':
                                    record_profiles.save(draft, b.get('name'), b.get('mode'),
                                                         b.get('weapons', []), b.get('traits', []))
                                else:
                                    record_profiles.remove(draft, b.get('name'))
                                changes = {"record_profiles": draft["record_profiles"]}
                            updated = _save_controls(app, changes)
                    except (ValueError, TypeError) as e:
                        return self._json({'error':str(e)},400)
                    return self._json({'prefs':updated,'profile':selected} if selected else updated)
                if url.path == '/api/diagnostics/export':
                    from .. import diagnostics
                    folder = pick_folder(app.prefs.get('output',''))
                    if not folder: return self._json({'cancelled':True})
                    job = app.job.snapshot()
                    # A selected historical task contributes only its bounded error,
                    # never the currently running task's unrelated log or identity.
                    items = {i['id']: i for i in app.queue.snapshot()['items']}
                    item = items.get(job.get('item'))
                    if type(b.get('id')) is int and b['id'] != job.get('item') and b['id'] in items:
                        item = items[b['id']]
                        job = {k:item.get(k,'') for k in ('state','kind','error')}
                        job.update(player=item.get('name',''),lines=[])
                    # Everyone the task names is hidden, under every name they had in its demos.
                    rows = item.get('reel') or [item] if item else []
                    job['players'] = [name for row in rows for key in ('name','teammate_name')
                                      for name in str(row.get(key) or '').split(' → ')]
                    report = diagnostics.build(__version__,app.prefs,app.setup.status(),job,own_displays(app.prefs)['pc'])
                    path = diagnostics.write(folder,report)
                    return self._json({'path':str(path)})
                if url.path == '/api/library/check':
                    from ..recordings import list_videos
                    try: path = Path(b.get('path')).resolve()
                    except (ValueError,TypeError,OSError): return self._json({'error':'Video unavailable.'},404)
                    rows = list_videos(app_dir(),app.prefs)['items']
                    if not any(not r.get('missing') and Path(r['path']) == path for r in rows):
                        return self._json({'error':'Video unavailable.'},404)
                    with app.queue.lock:
                        if app.job.busy or any(i['state']=='running' for i in app.queue.items):
                            return self._json({'error':'Wait for the recording to finish.'},409)
                        accepted = app.checker.submit(path)
                    return self._json({'accepted':accepted})
                if url.path == '/api/library/play':
                    from ..recordings import list_videos
                    work = Path(app.prefs['output']) / WORK_DIR_NAME if app.prefs.get('output') else None
                    data=player.open(b.get('path'),list_videos(app_dir(),app.prefs)['items'],work)
                    return self._json(data) if data else self._json({'error':'Video is unavailable.'},404)
                if url.path == "/api/bye":
                    app.bye_at = time.time()
                    return self._json({"ok": True})
                if url.path == "/api/window-theme":
                    if type(b.get("dark")) is not bool:
                        return self._json({"error": "Invalid theme"}, 400)
                    from . import window_chrome
                    return self._json({"applied": window_chrome.apply(getattr(app, "window", None), b["dark"])})
                if url.path == "/api/own-displays":
                    players = b.get("players")
                    if (not isinstance(players, list) or not 1 <= len(players) <= 256
                            or any(not isinstance(s, str) or not re.fullmatch(r"[0-9]{17}", s) for s in players)):
                        return self._json({"error": "invalid players"}, 400)
                    displays = own_displays(app.prefs, players)
                    return self._json({s: v for s, v in displays.items() if s == "pc" or s in players})
                if url.path == "/api/player-look":
                    from .. import own_video, pro_settings
                    sid, name = str(b.get("steamid") or ""), str(b.get("name") or "")[:64]
                    if not re.fullmatch(r"\d{1,20}|[A-Za-z0-9_-]{1,64}", sid):
                        return self._json({"error": "invalid player"}, 400)
                    choice, picture = str(b.get("url") or "").strip(), str(b.get("picture", ""))
                    if choice not in ("", "auto", "off") and not pro_settings.valid_url(choice):
                        return self._json({"error": "invalid url"}, 400)
                    if picture not in ("", "16:9", *own_video.PICTURES):
                        return self._json({"error": "invalid picture"}, 400)
                    urls = app.prefs.setdefault("player_look_urls", {})
                    pictures = app.prefs.setdefault("player_pictures", {})
                    if "url" in b:
                        urls.pop(sid, None)
                        if choice not in ("", "auto"):
                            urls[sid] = choice
                    if "picture" in b:
                        pictures.pop(sid, None)
                        if picture in own_video.PICTURES:
                            pictures[sid] = picture
                    if "url" in b or "picture" in b:
                        save_prefs(app.prefs)
                    refresh = (b.get("refresh") is True and "picture" not in b
                               and ("url" not in b or pro_settings.valid_url(choice)))
                    return self._json({"look": player_look(app.prefs, sid, name, refresh=refresh),
                                       "prefs": app.prefs})
                if url.path == "/api/auto-mm":
                    values = {k: b[k] for k in ("enabled", "mode", "steamid") if k in b}
                    if b.get("folder") == "reset":
                        values["folder"] = ""
                    elif b.get("folder") == "pick":
                        start = app.auto.folder()
                        chosen = pick_folder(str(start if start and start.is_dir() else Path.home()))
                        if chosen:
                            values["folder"] = chosen
                    try:
                        app.auto.configure(values)
                        if b.get("refresh") is True:
                            app.auto.accounts(refresh=True)
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                    return self._json({"auto": app.auto.status(), "prefs": app.prefs})
                if url.path == "/api/inspect":
                    path = b.get("path", "")
                    if not is_demo(Path(path)):
                        return self._json({"error": "not_a_demo"}, 400)
                    _count_inspection(app, 1)
                    try:
                        info = inspect_isolated(path, work_dir(app.prefs), details=True,
                                                coop=b.get("coop") is True)
                        return self._json({**info, **demo_upgrade_status(path, work_dir(app.prefs))})
                    finally:
                        _count_inspection(app, -1)
                        app.last_seen = time.time()
                if url.path == "/api/upgrade-demo":
                    path = b.get("path", "")
                    if not is_demo(Path(path)):
                        return self._json({"error": "not_a_demo"}, 400)
                    from .. import demo_upgrade
                    from ..demo import unpack_demo
                    _count_inspection(app, 1)       # the app neither quits nor updates meanwhile
                    try:
                        out = demo_upgrade.upgrade(unpack_demo(path, work_dir(app.prefs) / "demos"))
                        return self._json({"path": str(out), **demo_upgrade_status(path, work_dir(app.prefs))})
                    except Exception as e:      # said on the page, whatever went wrong
                        return self._json({"error": str(e) or type(e).__name__}, 409)
                    finally:
                        _count_inspection(app, -1)
                        app.last_seen = time.time()
                if url.path == "/api/browse":
                    folder = (app.prefs["demo_folders"] or [str(Path.home())])[0]
                    if b.get("multiple") is True:
                        chosen = pick_file(folder, multiple=True) or []
                        if any(not (Path(p).is_file() and str(p).lower().endswith(DEMO_SUFFIXES + MATCH_PACK_SUFFIXES))
                               for p in chosen):
                            return self._json({"error": "请选择 CS2 Demo、RAR 或 ZIP 文件。 Choose CS2 demo, RAR or ZIP files."}, 400)
                        paths = [str(p) for p in dict.fromkeys(demo_source(Path(p)).resolve() for p in chosen)]
                        if paths:
                            app.prefs["demo_files"] = list(dict.fromkeys([*paths, *app.prefs.get("demo_files", [])]))
                            save_prefs(app.prefs)
                        if any(Path(p).suffix.lower() in MATCH_PACK_SUFFIXES for p in paths):
                            return self._json(self._demo_library(extract=True, selected=map(Path, paths)))
                        return self._json({"paths": paths})
                    return self._json({"path": pick_file(folder)})
                if url.path == "/api/pick":
                    commentary = b.get("purpose") == "commentary"
                    if commentary and (b.get("kind") != "video" or b.get("multiple") or "path" in b):
                        return self._json({"error": "Select one commentary video in the file dialog."}, 400)
                    kind = b.get("kind") if b.get("kind") in FILE_KINDS else "video"
                    start = str(Path(app.prefs["output"]) if kind == "video" else Path.home() / "Music")
                    if kind == "audio":     # open where the last track of the music list came from
                        tracks = music_entries(app.prefs.get("music_library"))
                        if tracks and Path(tracks[-1]["path"]).parent.is_dir():
                            start = str(Path(tracks[-1]["path"]).parent)
                    if not Path(start).is_dir():
                        start = str(Path.home())
                    if kind == "audio" and b.get("multiple") is True:
                        return self._json({"paths": pick_file(start, kind, multiple=True) or []})
                    chosen = pick_file(start, kind)
                    if commentary and chosen:
                        from ..commentary.inputs import normalize_source
                        try:
                            chosen = normalize_source(chosen)
                        except ValueError as e:
                            return self._json({"error": str(e)}, 400)
                        commentary_files.add(chosen)
                    return self._json({"path": chosen})
                if url.path == "/api/style/analyze":
                    _count_inspection(app, 1)
                    try:
                        return self._json(analyze_isolated(b.get("path", "")))
                    finally:
                        _count_inspection(app, -1)
                        app.last_seen = time.time()

                if url.path in ("/api/style/prepare", "/api/style/propose"):
                    _count_inspection(app, 1)
                    try:
                        if url.path.endswith("prepare"):
                            return self._json(app.references.prepare(str(b.get("path", ""))))
                        ref = app.references.get(str(b.get("id", "")))
                        return self._json(reference_isolated("analyze", ref["source"],
                            "--start", str(b.get("start", 0)), "--end", str(b.get("end", 0)),
                            "--kind", str(b.get("kind", "auto")), "--description", str(b.get("description", ""))[:500],
                            owner=app.references))
                    finally:
                        _count_inspection(app, -1)
                        app.last_seen = time.time()

                if url.path == "/api/folder":
                    which = b.get("which")
                    initial = app.prefs["output"] if which == "output" else (app.prefs["demo_folders"] or [str(Path.home())])[0]
                    chosen = pick_folder(initial)
                    if chosen:
                        if which == "output":
                            app.prefs["output"] = chosen
                        else:
                            app.prefs["demo_folders"] = [chosen] + [f for f in app.prefs["demo_folders"]
                                                                      if Path(f) != Path(chosen)]
                        save_prefs(app.prefs)
                    return self._json(app.prefs)
                if url.path == "/api/player-output":
                    if app.job.busy:
                        return self._json({"error": "busy"}, 409)
                    sid = b.get("steamid")
                    if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sid):
                        return self._json({"error": "invalid player"}, 400)
                    name = str(b.get("name") or sid)[:128]
                    entry = app.prefs.get("player_folders", {}).get(sid, {})
                    if b.get("reset") is True:
                        entry.pop("path", None)
                    else:
                        initial = entry.get("path") or str(Path(app.prefs["output"]) / entry.get("folder", folder_name(name)))
                        chosen = pick_folder(initial)
                        if not chosen:
                            return self._json(app.prefs)
                        selected = Path(chosen)
                        if not selected.is_absolute() or not selected.is_dir():
                            return self._json({"error": "invalid folder"}, 400)
                        player_folder(app.prefs, sid, name)
                        app.prefs["player_folders"][sid]["path"] = str(selected.resolve())
                    save_prefs(app.prefs)
                    return self._json(app.prefs)
                if url.path == "/api/player-folder":
                    if app.job.busy:
                        return self._json({"error": "busy"}, 409)
                    rename_player_folder(app.prefs, str(b.get("steamid", "")), str(b.get("folder", "")))
                    save_prefs(app.prefs)
                    return self._json(app.prefs)
                if url.path == "/api/folders/confirm":
                    app.prefs["folders_set"] = True
                    save_prefs(app.prefs)
                    return self._json(app.prefs)
                if url.path == "/api/prefs":
                    try:
                        changes = _preference_changes(b)
                    except (TypeError, ValueError) as exc:
                        return self._json({"error": str(exc)}, 400)
                    return self._json(_save_controls(app, changes))
                if url.path == "/api/assistant" or url.path.startswith("/api/assistant/"):
                    return self._assistant(url.path, b)
                if url.path in ("/api/agent", "/api/agent/renew"):
                    if getattr(app, "agent", None) is None:
                        return self._json({"error": "AI assistants are not available here."}, 404)
                    if url.path == "/api/agent/renew":
                        app.agent.renew_http_token()
                    return self._json(app.agent.info())
                if (url.path in ("/api/run", "/api/queue/add", "/api/queue/add-matches")
                        and isinstance(b, dict) and b.get("commentary")):
                    return self._json({"error": "Commentary is only available for a highlight reel."}, 400)
                if url.path == "/api/queue/add-matches":
                    if not isinstance(b, dict):
                        return self._json({"error": "Invalid match selection."}, 400)
                    try:
                        app.queue.add_matches(b.get("matches"), b.get("batch_id"))
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                    return self._json({**app.job.snapshot(), "queue": app.queue.snapshot()})
                if url.path in ("/api/run", "/api/queue/add"):
                    if (not isinstance(b, dict) or type(b.get("trial", False)) is not bool or
                            type(b.get("continuous_match", True)) is not bool):
                        return self._json({"error": "Invalid recording selection."}, 400)
                    try:
                        app.queue.add(b.get("path"), b.get("steamid"), b.get("name", ""),
                                      b.get("rounds", []), b.get("map", ""),
                                      trial=b.get("trial", False), continuous_match=b.get("continuous_match", True))
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                    return self._json({**app.job.snapshot(), "queue": app.queue.snapshot()})
                if url.path == "/api/queue/add-reel":
                    if not isinstance(b, dict) or not isinstance(b.get("commentary", ""), str):
                        return self._json({"error": "Invalid reel or commentary source."}, 400)
                    source = b.get("commentary", "").strip()
                    if type(b.get("trial", False)) is not bool:
                        return self._json({"error": "Invalid trial flag."}, 400)
                    if source and not source.lower().startswith("https://") and source not in commentary_files:
                        return self._json({"error": "请用文件选择框选择赛事录像。 "
                                           "Choose the broadcast in the video file dialog."}, 400)
                    try:
                        app.queue.add_reel(b.get("title", ""), b.get("items") or [], b.get("summary", ""),
                                           b.get("effects"), trial=b.get('trial') is True, commentary=source,
                                           commentary_subtitles=b.get("commentary_subtitles", "auto"),
                                           commentary_style=b.get("commentary_style"),
                                           **({"commentary_captions": b["commentary_captions"]}
                                              if "commentary_captions" in b else {}))
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                    except (TypeError, KeyError, AttributeError):
                        return self._json({"error": "Invalid reel selection."}, 400)
                    return self._json({**app.job.snapshot(), "queue": app.queue.snapshot()})
                if url.path == "/api/trial/play":
                    from ..trial import FOLDER
                    it = next((i for i in app.queue.snapshot()['items'] if i['id'] == b.get('id') and
                               i.get('trial') is True and i['state'] == 'done'), None)
                    if it:
                        work = work_dir({**app.prefs, **it.get('settings', {})}).resolve()
                        path = Path(it['result']).resolve()
                        if path.suffix.lower() == '.mp4' and path.is_relative_to(work / FOLDER):
                            opened = player.open(path, [{'path':str(path),'name':it['name']}], work)
                            if opened:
                                return self._json({'src':opened['src']})
                    return self._json({'error':'试录样片已清理或移动。 Sample unavailable.'},404)
                if url.path == "/api/trial/record":
                    try:
                        queued = app.queue.record_trial_selection(b.get('id'))
                    except ValueError as e:
                        return self._json({'error':str(e)},400)
                    return self._json({**app.job.snapshot(), "queue": app.queue.snapshot(), "queued":queued["id"]})
                if url.path == "/api/queue/remove":
                    app.queue.remove(int(b.get("id", 0)))
                    return self._json(app.queue.snapshot())
                if url.path == "/api/queue/clear":
                    app.queue.clear_finished()
                    return self._json(app.queue.snapshot())
                if url.path == "/api/queue/resume":
                    app.queue.resume()
                    return self._json(app.queue.snapshot())
                if url.path == "/api/queue/retry":
                    app.queue.retry(int(b.get("id", 0)))
                    return self._json(app.queue.snapshot())
                if url.path == "/api/lyrics/recognize":
                    # The lyrics sheet's "AI 识别": the song's own words, on its own clock.
                    from .. import lyric_asr, lyric_video
                    song = Path()
                    if isinstance(b, dict) and b.get("session"):
                        try:            # a song of the open edit, which the page knows only by id
                            song = editor.audio_path(b.get("session"), b.get("id"))
                        except (ValueError, TypeError):
                            song = Path()
                    elif isinstance(b, dict):   # the reel's music: a file the page chose
                        song = Path(str(b.get("path") or ""))
                    if not song.is_file() or song.suffix.lower() not in lyric_video.AUDIO_EXT + lyric_video.VIDEO_EXT:
                        return self._json({"error": "找不到这首歌的文件。 The song's file was not found."}, 400)
                    if app.job.busy:
                        return self._json({"error": "正在录制，录完再识别歌词。 A recording is running; "
                                                    "recognise the lyrics after it."}, 409)
                    if not lyric_asr.ready() and b.get("download") is not True:
                        return self._json({"needs_download": lyric_asr.DOWNLOAD_MB})
                    job = lyric_video.JOBS.start("song", song.name, lambda progress: lyric_video.recognize_song(
                        song, progress=progress, install=True))
                    return self._json({"job": job})
                if url.path.startswith("/api/lyrics/"):
                    from . import lyric_tools
                    return self._json(*lyric_tools.handle(url.path.removeprefix("/api/lyrics/"), b))
                if url.path in ("/api/music/score", "/api/music/search", "/api/music/add"):
                    from . import music
                    answer = {"score": music.score, "search": music.search, "add": music.add}[url.path.rsplit("/", 1)[1]]
                    return self._json(*answer(app.prefs, b if isinstance(b, dict) else {}))
                if url.path == "/api/open-url":
                    u = b.get("url", "")
                    from ..assistant.providers import PROVIDERS
                    from ..demo_upgrade import SOURCE_URL
                    # This project's pages, each chat provider's key page, and the demo converter's source.
                    if isinstance(u, str) and (u.startswith("https://github.com/Chester-chs/") or u == SOURCE_URL
                                               or u in {p["keys"] for p in PROVIDERS if p["keys"]}):
                        webbrowser.open(u)
                    return self._json({"ok": True})
                if url.path == "/api/cancel":
                    app.job.cancel()
                    return self._json(app.job.snapshot())
                if url.path == "/api/reset":
                    if not app.job.busy:
                        app.job.reset()
                    return self._json(app.job.snapshot())
                if url.path == "/api/workfiles/clean":
                    if (editor.has_session() or app.inspecting or app.job.busy or (reviewing and reviewing[0].busy())
                            or any(i["state"] in ("queued", "running") for i in app.queue.snapshot()["items"])):
                        return self._json({"error": "busy"}, 409)
                    freed = clean_work(app.prefs)
                    return self._json({"freed": freed, "bytes": 0, "path": str(work_dir(app.prefs))})
                if url.path == "/api/update/check":
                    st = app.updater.check()
                    app.update = st["info"] if st["state"] == "available" else app.update
                    return self._json(st)
                if url.path == "/api/update/install":
                    return self._json(app.updater.install())
                if url.path == "/api/install":
                    app.setup.install(b.get("what", "all"))
                    return self._json(app.setup.status())
                if url.path == "/api/restore-settings":
                    try:
                        app.job.restore_settings()
                    except RuntimeError as e:
                        return self._json({"error": str(e)}, 409)
                    return self._json(app.setup.status())
                if url.path == "/api/open":
                    p = b.get("path", "")
                    if not p or not Path(p).exists():
                        print(f"Open: not found: {p!r}", flush=True)
                        return self._json({"error": "missing"}, 404)
                    try:
                        open_path(p, bool(b.get("select")))
                    except Exception as e:
                        print(f"Open: {p!r} failed: {e}", flush=True)
                        raise
                    return self._json({"ok": True})
                self._send(404, b"not found", "text/plain")
            except Exception as e:
                self._json({"error": str(e)}, 500)

        def _edit(self, url) -> None:
            from ..recordings import list_videos
            from ..tools import find_ffmpeg
            action = url.path.removeprefix('/api/editor/')
            _count_inspection(app, 1)
            try:
                length = self._body_length()
                if action == 'image':
                    if not 0 < length <= IMAGE_LIMIT:
                        return self._json({'error':'Image must be 24 MB or smaller.'}, 413)
                    sid = (parse_qs(url.query).get('session') or [''])[0]
                    return self._json(editor.add_image(sid, self.rfile.read(length)))
                if not 0 <= length <= 1024 * 1024:
                    return self._json({'error':'Edit request is too large.'}, 413)
                data = self._body()
                if not isinstance(data, dict):
                    raise ValueError('Invalid edit request.')
                sid = data.get('session', '')
                if not isinstance(sid, str):
                    raise ValueError('Invalid editing session.')
                if action in ('open', 'pick'):
                    if action == 'pick':
                        if 'path' in data:
                            raise ValueError('Select the video in the file dialog.')
                        path = pick_file(app.prefs['output'], 'movie')
                        if not path:
                            return self._json({'cancelled':True})
                        row = {}
                    else:
                        path = Path(data['path']).resolve()
                        rows = list_videos(app_dir(), app.prefs)['items']
                        row = next((r for r in rows if not r.get('missing') and Path(r['path']) == path), None)
                        if row is None:
                            return self._json({'error':'Video unavailable.'}, 404)
                    ffmpeg = find_ffmpeg()
                    if not ffmpeg:
                        return self._json({'error':'FFmpeg unavailable.'}, 409)
                    return self._json(editor.open(path, row, row.get('index_work') or work_dir(app.prefs), ffmpeg))
                if action == 'asset':
                    kind = data.get('kind')
                    if kind not in ('image', 'audio', 'game') or 'path' in data:
                        raise ValueError('Select the media in the file dialog.')
                    if not editor.has_session(sid):
                        return self._json({'error':'Editing session unavailable.'}, 404)
                    start = Path.home() / ('Pictures' if kind == 'image' else 'Music')
                    path = pick_file(str(start if start.is_dir() else Path.home()), 'image' if kind == 'image' else 'audio')
                    return self._json(editor.add_file(sid, kind, path) if path else {'cancelled':True})
                if action == 'detect':
                    return self._json(editor.detect(sid))
                if action == 'render':
                    return self._json(editor.render(sid, data.get('action'), data.get('options'), app_dir(),
                                                    app.prefs.get('lang', 'zh')))
                if action == 'close':
                    editor.close(sid)
                    return self._json({'closed':True})
                return self._json({'error':'Unknown editing action.'}, 404)
            except (KeyError, FileNotFoundError):
                return self._json({'error':'File or editing session unavailable.'}, 404)
            except RuntimeError as exc:
                return self._json({'error':str(exc)}, 409)
            except (ValueError, TypeError, IndexError, subprocess.CalledProcessError) as exc:
                return self._json({'error':str(exc)}, 400)
            finally:
                _count_inspection(app, -1)
                app.last_seen = time.time()

        def _file(self, f: Path) -> None:
            f = Path(f)
            with f.open("rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                self._headers(200, size, CONTENT_TYPES.get(f.suffix.lower(), "application/octet-stream"))
                self._write_stream(stream, size)

        def _commentary_windows(self, body) -> None:
            """Resolve explicit broadcast times against this session's selected demo and video."""
            from .. import tools
            from ..commentary import service
            from ..config import Config
            from ..reel import ReelItem

            src = body.get("commentary") if isinstance(body, dict) else None
            rows = body.get("items") if isinstance(body, dict) else None
            if (not isinstance(src, str) or not src.strip()
                    or (not src.strip().lower().startswith("https://") and src not in commentary_files)
                    or not isinstance(rows, list) or not 1 <= len(rows) <= 1000):
                return self._json({"error": "请先选择比赛和解说录像。 Choose a demo and a broadcast."}, 400)
            if not preview_lock.acquire(blocking=False):
                return self._json({"error": "正在准备解说，请稍后重试。 Commentary preview is busy."}, 409)
            try:
                with inspecting(app):
                    items = []
                    for row in rows:
                        if (not isinstance(row, dict) or row.get("mode", "kills") != "kills"
                                or not isinstance(row.get("demo"), str) or not row.get("weapons")
                                or not isinstance(row.get("steamid"), str) or type(row.get("round")) is not int):
                            raise ValueError("请确认回合及武器。 Check the selected rounds and weapons.")
                        items.append(ReelItem(**{k: v for k, v in row.items() if k != "name"}))
                    demo = items[0].demo
                    if (any(it.demo != demo for it in items)
                            or not any(r["path"] == demo for r in self._demo_library()["demos"])):
                        raise ValueError("请从比赛库选择一场比赛。 Choose one demo from the library.")
                    source = _reel_commentary(src, {"kind": "reel", "reel": rows})
                    cfg = Config(output_dir=Path(app.prefs["output"]), work_dir_name=WORK_DIR_NAME)
                    cfg.compose.ffmpeg = tools.find_ffmpeg() or "ffmpeg"
                    cfg.record.fps = record_fps(app.prefs)
                    windows = service.preview_windows(cfg, items, source, lambda _: None)
                    return self._json({"windows": windows})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            except (KeyError, TypeError, OverflowError):
                return self._json({"error": "解说选段无效。 Invalid commentary selection."}, 400)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                return self._json({"error": "无法匹配解说，请检查录像和比赛。 "
                                            "Could not match the broadcast to this demo."}, 409)
            finally:
                app.last_seen = time.time()
                preview_lock.release()

        def _commentary_preview(self, body) -> None:
            from .. import tools
            from ..commentary import inputs, preview
            src = body.get("commentary") if isinstance(body, dict) else None
            demo = body.get("demo") if isinstance(body, dict) else None
            if (not isinstance(demo, str) or not demo or len(demo) > 8192
                    or not isinstance(src, str) or not src.strip()
                    or (not src.strip().lower().startswith("https://") and src not in commentary_files)):
                return self._json({"error": "请先选择比赛和解说录像。 Choose a demo and a broadcast."}, 400)
            if not preview_lock.acquire(blocking=False):
                return self._json({"error": "上一段试听仍在准备，请稍后重试。 Audio preview is busy."}, 409)
            try:
                with inspecting(app):
                    source = inputs.normalize_source(src)
                    if not source.startswith("https://") and source != src:
                        raise ValueError("请重新选择解说录像。 Select the broadcast again.")
                    ffmpeg = tools.find_ffmpeg() or "ffmpeg"
                    cache = work_dir(app.prefs) / "commentary"
                    # Only the file name is needed to choose a Bilibili episode.
                    video = inputs.resolve_video(source, Path(Path(demo).name), cache / "broadcasts",
                                                 ffmpeg, lambda _: None)
                    sound, duration = preview.prepare_audio(video, cache / "previews", ffmpeg)
                    src = grant_media(sound, (cache / "previews").absolute(), ".m4a", "audio/mp4")
                    return self._json({"src": src, "duration": duration})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                return self._json({"error": "无法载入解说，请检查录像、分集或可用空间。 "
                                            "Check the broadcast, episode or available disk space."}, 409)
            finally:
                preview_lock.release()

        def _video(self, path: Path) -> None:
            kind = {'.mov':'video/quicktime','.mkv':'video/x-matroska'}.get(path.suffix.lower(),'video/mp4')
            with path.open("rb") as stream:
                self._stream_media(stream, os.fstat(stream.fileno()).st_size, kind)

        def _stream_media(self, stream, size, kind) -> None:
            from ..reference import byte_range
            header = self.headers.get("Range")
            try:
                start, end = byte_range(header, size) if header else (0, size - 1)
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206 if header else 200)
            self.send_header("Content-Type", kind)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(end - start + 1))
            if header:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            self._write_stream(stream, end - start + 1, start)

        def _write_stream(self, stream, left: int, start: int = 0) -> None:
            try:
                stream.seek(start)
                while left > 0:
                    chunk = stream.read(min(65536, left))
                    if not chunk:
                        self.close_connection = True
                        return
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except OSError:
                # A player may seek away, or a file may become unavailable.
                # Headers are already on the wire. A second JSON response
                # here would be interpreted as part of the image or video.
                self.close_connection = True

    return Handler


def open_window(url: str) -> subprocess.Popen | None:
    """An app-style window (no tabs or address bar) in Edge or Chrome, else the default browser."""
    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        for c in candidates:
            if c.is_file():
                profile = app_dir() / "window"
                # keep the page running normally when the window is hidden or behind others
                return subprocess.Popen([str(c), f"--app={url}", "--window-size=1280,820",
                                         f"--user-data-dir={profile}", "--no-first-run", *NO_THROTTLE])
    for name in ("microsoft-edge", "google-chrome", "chromium"):
        exe = shutil.which(name)
        if exe:
            return subprocess.Popen([exe, f"--app={url}", "--window-size=1280,820", *NO_THROTTLE])
    webbrowser.open(url)
    return None


NO_THROTTLE = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding",
               "--disable-backgrounding-occluded-windows"]


def main(port: int = 0, open_browser: bool = True) -> None:
    instance = None
    if open_browser:
        # A second copy would watch the same matchmaking folder and run the same queue.
        from .single_instance import Instance
        instance = Instance(app_dir())
        if not instance.first:
            print("PovForge is already open: showing its window.", flush=True)
            if not instance.show_running():
                url = instance.running_url()
                if url:
                    open_window(url)
                else:
                    instance.tell_running()
            instance.close()
            return
        from . import taskbar
        taskbar.configure()
    app = App()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"PovForge is running at {url}", flush=True)
    if instance is not None:
        instance.remember(url)
    agent = getattr(app, "agent", None)    # optional, like auto below: hosts without it still run
    if agent is not None:
        agent.start(url)
    native = None
    if open_browser:
        from .native_window import create
        native = create(url)
        app.window = native or open_window(url)
        if native:
            native.configure_tray(app)

    def quit_app():
        server.shutdown()
        if native is not None:
            native.close()
    app.quit = lambda: threading.Thread(target=quit_app, daemon=True).start()

    def watch() -> None:
        # a browser already running with our window profile takes the window over and
        # this process ends at once: then we can't watch the window, only the page
        time.sleep(6)
        if native is None and app.window is not None and app.window.poll() is not None:
            app.window = None
        while True:
            time.sleep(3)
            reason = app.quit_reason(time.time())
            if reason:
                print(f"Quitting: {reason}", flush=True)
                server.shutdown()
                return

    threading.Thread(target=watch, daemon=True).start()
    auto = getattr(app, "auto", None)     # optional: hosts without it still run
    if auto is not None:
        auto.start()
    try:
        if native is None:
            server.serve_forever()
        else:
            # WebView2 owns the main UI thread; HTTP and recording keep their
            # existing background lifetimes, including finishing busy jobs.
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                native.run()
            except Exception as exc:
                print(f'Native window failed; using browser window: {exc}', flush=True)
                native = None
                app.window = open_window(url)
            worker.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if agent is not None:
            agent.close()
        app.references.close()
        app.checker.close()
        if auto is not None:
            auto.close()
        if instance is not None:
            instance.forget()
            instance.close()
