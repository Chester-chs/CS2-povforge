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
import stat
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import chain
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __version__, fsutil

STATIC = Path(__file__).parent / "static"
DEMO_SUFFIXES = (".dem", ".dem.zst", ".dem.gz", ".dem.bz2")
MATCH_SELECTION_LIMIT = 20
MATCH_PACK_SUFFIXES = (".rar", ".zip")
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
                 ".woff2": "font/woff2", ".png": "image/png", ".json": "application/json"}


# --- settings for the app ------------------------------------------------------

def app_dir() -> Path:
    base = os.environ.get("POVFORGE_STATE") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "povforge"


DEFAULT_OUTPUT_NAME = "职业选手POV"   # new installs; saved choices are never changed


def default_output() -> Path:
    videos = Path.home() / "Videos"
    return (videos if videos.is_dir() else Path.home()) / DEFAULT_OUTPUT_NAME


ACCENTS = ("blue", "purple", "pink", "red", "orange", "yellow", "green", "graphite")
FONTS = ("system", "segoe", "yahei", "simsun", "arial")
_PREFS_WRITE_LOCK = threading.Lock()
_INSPECT_LOCK = threading.Lock()
MAX_BODY_BYTES = 32 * 1024 * 1024        # any request; the largest accepted one is an editor image (24 MiB)
REJECTED_BODY_BYTES = 1024 * 1024        # how much of a refused request is read before answering
REJECTED_BODY_SECONDS = 2.0              # ... and for how long in total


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
_PREFS_UNREADABLE: dict[str, str] = {}   # app.json path -> name of the unreadable copy kept beside it


def update_appearance(prefs: dict, values: dict) -> None:
    for key, allowed in (("appearance", ("auto", "light", "dark")), ("accent", ACCENTS), ("font", FONTS)):
        if values.get(key) in allowed:
            prefs[key] = values[key]
    radius = values.get("popup_radius")
    if type(radius) is int and 0 <= radius <= 28:
        prefs["popup_radius"] = radius


def load_prefs() -> dict:
    f = app_dir() / "app.json"
    prefs = {"output": str(default_output()), "demo_folders": [str(Path.home() / "Downloads")],
             "demo_order": [],
             "intro": True, "keyboard": True, "lang": "",
             "upload": True, "appearance": "auto", "accent": "blue", "font": "system", "popup_radius": 14,
             "by_player": True,          # finished videos go into a folder per player
             "record_res": "1080",       # fixed app output size
             "record_fps": 60, "check_video": True, "record_profiles": [],
             "player_folders": {},       # steamid -> {"folder": name on disk, "name": in-game name}
             "folders_set": False,       # first run: the user picks where demos are and where videos go
             "auto_mm": False, "auto_mm_mode": "kills",   # record new official-matchmaking downloads
             "notes_seen": False,        # the first-use notes were read
             "player_look": True,        # record with each player's own look (crosshair, viewmodel, 4:3 ...)
             "player_look_urls": {}}     # steamid -> prosettings.net page, or "off" = use my own settings
    _PREFS_UNREADABLE.pop(str(f), None)
    if f.exists():
        try:
            saved = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("The settings file does not hold settings.")
            saved.setdefault("folders_set", True)    # set up before this existed: keep their folders
            prefs.update(saved)
        except (OSError, ValueError) as e:
            # Start from the defaults, but keep what was there: the next save must not destroy it.
            # A file that only could not be opened (in use, no permission) may be fine: it stays
            # in place and is moved aside only when a save would otherwise replace it.
            kept = None if isinstance(e, OSError) else fsutil.quarantine(f)
            _PREFS_UNREADABLE[str(f)] = kept.name if kept else ""
            print(f"Settings could not be read ({e}); " +
                  (f"the file was kept as {kept}" if kept else f"{f} is left in place"), flush=True)
    prefs.pop("upload_4k", None)
    prefs.pop("minimap", None)
    prefs.pop("show_enemies", None)
    prefs["record_res"] = "1080"
    prefs["record_fps"] = record_fps(prefs)
    if prefs.get("font") not in FONTS:
        prefs["font"] = "system"
    if type(prefs.get("popup_radius")) is not int or not 0 <= prefs["popup_radius"] <= 28:
        prefs["popup_radius"] = 14
    from ..record_profiles import saved
    prefs['record_profiles'] = saved(prefs)
    return prefs


def prefs_notice() -> dict | None:
    """Set when the saved settings could not be read and the app started from the
    defaults: {"kept": name of the copy beside app.json, "" while it is still in place}."""
    kept = _PREFS_UNREADABLE.get(str(app_dir() / "app.json"))
    return None if kept is None else {"kept": kept}


def save_prefs(prefs: dict) -> None:
    target = app_dir() / "app.json"
    # A simultaneous appearance and match-order save share one preferences
    # object. Snapshot inside the lock so an older write cannot land last.
    with _PREFS_WRITE_LOCK:
        if _PREFS_UNREADABLE.get(str(target)) == "" and target.exists():
            kept = fsutil.quarantine(target)    # still in place: keep it before writing a new one
            if kept is None and target.exists():
                raise OSError(f"Settings were not saved: {target} could not be read and could not be "
                              "moved aside, so it was left as it is.")
            if kept:
                _PREFS_UNREADABLE[str(target)] = kept.name
                print(f"Unreadable settings were kept as {kept}", flush=True)
        # Written beside the destination, so a failed save leaves the previous file intact.
        fsutil.atomic_write_text(target, json.dumps(prefs, indent=2, ensure_ascii=False))


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # a JSON string is a valid TOML basic string


def write_job_config(prefs: dict, videos: Path | None = None, looks: dict | None = None) -> Path:
    """povforge.toml for one run, from the app's switches; ``videos`` = folder for the finished video."""
    lines = ["[output]", f"dir = {_toml_str(prefs['output'])}"]
    if videos is not None:
        videos.mkdir(parents=True, exist_ok=True)
        lines.append(f"videos = {_toml_str(str(videos))}")
    lines += ["",
             "[overlay]", f"keyboard = {str(bool(prefs['keyboard'])).lower()}", "",
             "[intro]", f"enabled = {str(bool(prefs['intro'])).lower()}", "",
             "[highlights]", "enabled = false", "",      # highlights are made as a reel now
             "[upload]", f"enabled = {str(bool(prefs.get('upload', True))).lower()}"]
    w, h = record_size(prefs)
    lines += ["", "[record]", f"width = {w}", f"height = {h}", f"fps = {record_fps(prefs)}",
              'video_options = "-c:v libx264 -pix_fmt yuv420p -preset veryfast -crf 12"',
              f"player_look = {str(bool(prefs.get('player_look', True))).lower()}"]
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
    lines += ["", "[compose]", "crf = 15", 'preset = "medium"', ""]
    f = app_dir() / "last-run.toml"
    app_dir().mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines), encoding="utf-8")
    return f


# --- recording size ----------------------------------------------------------------

SIZES = {"1080": (1920, 1080)}
FRAME_RATES = (24, 30, 60, 120, 144, 240)


def record_fps(prefs: dict) -> int:
    value = prefs.get("record_fps", 60)
    return value if type(value) is int and value in FRAME_RATES else 60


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
    """The app always outputs 1080p, including after loading older preferences."""
    return SIZES["1080"]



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

WORK_DIR_NAME = "工作文件"     # same as Config.work_dir_name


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
    """A player's recording look: found on prosettings.net, missing, or turned off.
    Cached for a week (failures for half a day) so recording rarely waits on the network."""
    from .. import pro_settings
    sid = str(steamid)
    choice = (prefs.get("player_look_urls") or {}).get(sid, "")
    base = {"steamid": sid, "name": name}
    if choice == "off":
        return {**base, "state": "off"}
    url = choice if pro_settings.valid_url(choice) else pro_settings.page_url(name)
    if not url:
        return {**base, "state": "missing", "url": ""}
    with _looks_lock:
        cached = _read_looks().get(sid)
    if isinstance(cached, dict) and cached.get("url") == url and not refresh:
        age = time.time() - float(cached.get("fetched", 0))
        if age < (LOOK_DAYS * 86400 if cached.get("state") == "found" else LOOK_ERROR_HOURS * 3600):
            return {**cached, **base}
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


# --- demos ---------------------------------------------------------------------

def is_demo(p: Path) -> bool:
    return p.is_file() and p.name.lower().endswith(DEMO_SUFFIXES)


def demo_source(path: Path) -> Path:
    """Use the archive for a verified adjacent extraction of that exact revision."""
    from ..demo import is_unpacked_copy
    if path.suffix.lower() == ".dem":
        for suffix in (".zst", ".gz", ".bz2"):
            archive = path.with_name(path.name + suffix)
            if is_unpacked_copy(path, archive):
                return archive
    return path


def _folder_demos(folders: list[str], pack_cache: Path):
    """Follow explicitly selected roots, then skip nested directory links and caches."""
    pending = []
    for folder in folders:
        try:
            pending.append(Path(folder).expanduser().resolve(strict=True))
        except (OSError, RuntimeError):  # Missing root, inaccessible target or link cycle.
            continue
    visited = set()
    while pending:
        directory = pending.pop()
        if (directory in visited or directory == pack_cache or pack_cache in directory.parents
                or directory.name.casefold() in {'.povforge-demos', WORK_DIR_NAME}):
            continue
        visited.add(directory)
        try:
            info = directory.lstat()
            if (stat.S_ISLNK(info.st_mode)
                    or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
                        elif entry.name.lower().endswith(DEMO_SUFFIXES + MATCH_PACK_SUFFIXES):
                            yield Path(entry.path)
                    except OSError:  # An entry may move or become inaccessible during a refresh.
                        continue
        except OSError:
            continue


def find_demos(folders: list[str], limit: int | None = None, *, files=()) -> list[dict]:
    return scan_demos(folders, limit, files=files)["demos"]


def _library_demo_aliases(paths, cache: Path) -> dict[Path, Path]:
    from ..archive_library import canonical_demo_paths
    from ..demo import is_unpacked_copy
    paths = dict.fromkeys(paths)
    original_archives = {}
    if any(p.is_relative_to(cache) for p in paths):
        for source in paths:
            if source.suffix.lower() != ".dem":
                raw = source.with_suffix("")
                if is_unpacked_copy(raw, source):
                    original_archives[raw] = source
    # Compare verified raw bytes with pack members, but keep using the original
    # compressed demo as the selectable path, including for already-open drafts.
    aliases = canonical_demo_paths(chain(paths, original_archives), cache)
    for raw, source in original_archives.items():
        aliases[source] = aliases[raw]
    return {p: original_archives.get(canonical, canonical) for p, canonical in aliases.items()}


_MAP_NUMBER = re.compile(
    r"(?<![a-z0-9])(?:map|m)[ _.\-]*0?([1-9])(?![a-z0-9])"
    r"|(?:地图|图)\s*0?([1-9一二三四五六七八九])(?![\d十])"
    r"|第\s*0?([1-9一二三四五六七八九])\s*(?:张)?(?:地图|图)", re.IGNORECASE)
_PACK_NUMBER = re.compile(r"^0?([1-9])(?=[ _.\-)]|$)")


def _map_in_series(name: str, *, packed: bool = False) -> tuple[str, int | None]:
    stem = name.casefold().rsplit(".dem", 1)[0]
    marker = _MAP_NUMBER.search(stem)
    if marker is None and packed:
        marker = _PACK_NUMBER.match(stem)
    if marker is None:
        return "", None
    digit = next(group for group in marker.groups() if group)
    number = int(digit) if digit.isascii() else "一二三四五六七八九".index(digit) + 1
    return stem[:marker.start()].rstrip(" ._-"), number


def scan_demos(folders: list[str], limit: int | None = None, *, files=(), extract=False, selected=()) -> dict:
    from ..archive_library import archive_demos
    cache = (app_dir() / "match-archives").resolve()
    imports = dict.fromkeys(Path(p) for p in files)
    sources = dict.fromkeys(chain(imports, _folder_demos(folders, cache)))
    members = {}
    issues = []
    for source in sources:
        try:
            if source.suffix.lower() in MATCH_PACK_SUFFIXES:
                if source.is_file():
                    members[source] = archive_demos(source, cache, extract=extract)
            elif is_demo(source):
                members[source] = [demo_source(source).resolve()]
        except (ValueError, OSError) as exc:
            if source.suffix.lower() in MATCH_PACK_SUFFIXES:
                issues.append({"archive": source.name, "error": str(exc)})
    aliases = _library_demo_aliases(chain.from_iterable(members.values()), cache)
    alternate_paths = {}
    for member, canonical in aliases.items():
        if member != canonical:
            alternate_paths.setdefault(canonical, []).append(str(member))

    def paths_from(sources):
        return list(dict.fromkeys(aliases[p] for source in sources for p in members.get(source, ())))

    pack_names = {}
    pack_order = {}
    for source in sorted(p for p in members if p.suffix.lower() in MATCH_PACK_SUFFIXES):
        for position, member in enumerate(members[source]):
            canonical = aliases[member]
            pack_names.setdefault(canonical, set()).add(source.name)
            # Keep the original member's map number even when a renamed loose copy
            # becomes the selectable path. Multiple archives can reference that copy.
            _, number = _map_in_series(member.name, packed=True)
            if canonical not in pack_order or (pack_order[canonical][1] is None and number is not None):
                pack_order[canonical] = (source, number, position)

    known = _known_demos()
    series_order = {}
    out = []
    for p in dict.fromkeys(aliases.values()):
        try:
            st = p.stat()
            cached = _inspection_file(_inspection_key(p)).is_file()
        except OSError:  # A download may move or disappear during a refresh.
            continue
        row = {"path": str(p), "name": p.name, "size": st.st_size, "mtime": st.st_mtime,
               "cached": cached, "faceit": bool(re.search(r"1-[0-9a-f]{8}-", p.name, re.I))}
        if p in pack_order:
            row["archives"] = sorted(pack_names[p])
            group, number, position = pack_order[p]
        else:
            prefix, number = _map_in_series(p.name)
            group = (p.parent, prefix) if number is not None else p
            position = 0
        if number is not None:
            row["map_number"] = number
        series_order[row["path"]] = (group, number or 10, position)
        if p in alternate_paths:
            row["aliases"] = sorted(alternate_paths[p])
        k = known.get(row["path"])
        if k:
            row["map"], row["score"] = k.get("map", ""), k.get("score", "")
        out.append(row)
    out.sort(key=lambda d: (-d["mtime"], d["path"]))
    # The newest map establishes its series' position in the library. The pack's
    # own entry order breaks ties, including among unnumbered bonus recordings.
    groups = {}
    for row in out:
        groups.setdefault(series_order[row["path"]][0], []).append(row)
    out = []
    for group in groups.values():
        out.extend(sorted(group, key=lambda row: series_order[row["path"]][1:]))
    picked = set(paths_from(selected))
    picked_paths = [row["path"] for row in out if Path(row["path"]) in picked]
    if limit is not None:
        imported = set(paths_from(imports))
        out = [row for index, row in enumerate(out) if index < limit or Path(row["path"]) in imported]
    return {"demos": out, "issues": issues, "paths": picked_paths}


def _known_demos() -> dict:
    f = app_dir() / "demos.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _remember_demo(path: str, map_pretty: str, score: str) -> None:
    known = _known_demos()
    known[path] = {"map": map_pretty, "score": score}
    app_dir().mkdir(parents=True, exist_ok=True)
    (app_dir() / "demos.json").write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")


_inspect_cache: dict[str, dict] = {}


def inspect_demo(path: str, work_dir: Path) -> dict:
    from ..demo import load_demo, load_scoreboard, prepare_demo, event_round_end
    from ..faceit import match_id
    from ..intro import pretty_map

    src = Path(path)
    key = f"{src.resolve()}|{src.stat().st_mtime}"
    if key in _inspect_cache:
        return _inspect_cache[key]
    dem = prepare_demo(src, work_dir / "demos")
    d = load_demo(dem)
    try:
        teams = load_scoreboard(dem, len(d.rounds))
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
        rows = table.get(sid)
        if not rows:
            return {"rounds_k": kills.get(sid, []), "rounds_event_k": event_kills.get(sid, []), "rounds_died": died.get(sid, []),
                    "rounds_hs": [0] * n, "rounds_clutch": [0] * n, "rounds_won": [None] * n}
        return {"rounds_k": [r.kills for r in rows], "rounds_event_k": event_kills.get(sid, []), "rounds_died": died.get(sid, []),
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
    _inspect_cache[key] = info
    score = f"{out_teams[0]['score']}:{out_teams[1]['score']}" if len(out_teams) >= 2 and out_teams[1]["score"] is not None else ""
    _remember_demo(str(src), info["map_pretty"], score)
    return info


INSPECT_VERSION = 5       # v5 reads teams when a player disconnected (v4 lost all duels)
_inspect_locks = [threading.Lock() for _ in range(32)]


def _inspection_key(src: Path) -> str:
    st = src.stat()
    # Keep the existing disk key so an app update does not discard valid results.
    return f"{src.resolve()}|{st.st_mtime}|{st.st_size}|v{INSPECT_VERSION}"


def _inspection_file(key: str) -> Path:
    import hashlib
    return app_dir() / "demo-info" / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def inspect_isolated(path: str, work_dir: Path, details: bool = False, *, coop: bool = False) -> dict:
    """inspect_demo in a child process: reading a big demo then can't stall the
    app, and a crash in the demo parser can't take the app down with it."""
    # Concurrent clicks/windows share one parse. Bounded locks avoid accumulating
    # one lock per demo; distinct stripes can still parse independently.
    with _inspect_locks[hash(_inspection_key(Path(path))) % len(_inspect_locks)]:
        return _inspect_saved(path, work_dir, details, coop)


def _inspect_saved(path: str, work_dir: Path, details: bool = False, coop: bool = False) -> dict:
    from ..recording_details import VERSION as details_version
    src = Path(path)
    key = _inspection_key(src)
    def usable(info):
        return ((not details or info.get('recording_details', {}).get('version') == details_version)
                and (not coop or info.get('coop_version') == 2 and isinstance(info.get('coop_rounds'), list)
                     and info.get('tickrate', 0) > 0))
    if key in _inspect_cache and usable(_inspect_cache[key]):
        return _inspect_cache[key]
    saved = _inspection_file(key)
    if saved.exists():                        # read before, even in an earlier session
        try:
            info = json.loads(saved.read_text(encoding="utf-8"))
            if not isinstance(info, dict):
                raise ValueError("Invalid demo cache")
            if usable(info):
                _inspect_cache[key] = info
                return info
        except Exception:
            pass
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run(cli_command("inspect", str(src), "--json", "--work", str(work_dir)),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=900, env=env, creationflags=flags)
    out = [l for l in r.stdout.splitlines() if l.startswith("{")]
    if r.returncode != 0 or not out:
        tail = (r.stderr or r.stdout).strip().splitlines()
        raise RuntimeError(tail[-1] if tail else f"Reading the demo failed (exit code {r.returncode}).")
    info = json.loads(out[-1])
    if _inspection_key(src) != key:
        raise RuntimeError("The demo changed while it was being read. Please open it again.")
    _inspect_cache[key] = info
    try:
        fsutil.atomic_write_text(saved, json.dumps(info, ensure_ascii=False))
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


class Job:
    """One `povforge run` child process and what it has reported so far."""

    STAGES = ["read", "record", "overlays", "intro", "compose", "extras", "cut", "done"]

    def __init__(self):
        self.lock = threading.Lock()
        self.on_finish = None        # called (outside the lock) when the child process ends
        self.reset()

    def reset(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.cancelling = False
        self._finish_notified = False
        self.state = "idle"          # idle | running | done | error | cancelled
        self.stage = ""
        self.lines: list[str] = []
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
        self.trial = False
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
            return {"state": self.state, "stage": self.stage, "lines": self.lines[-200:],
                    "recorded": self.recorded, "planned": self.planned, "step": list(self.step),
                    "result": self.result, "highlights": self.highlights, "cover": self.cover,
                    "description": self.description, "title": self.title, "error": self.error,
                    "player": self.player, "demo": self.demo, "item": self.item, "kind": self.kind,
                    "trial": self.trial, "sample": self.sample,
                    "source": list(self.source),
                    "elapsed": time.time() - self.started if self.started else 0}

    def start(self, item: dict, prefs: dict) -> None:
        """Start a queue item: a whole-match recording or a highlight reel."""
        kind = item.get("kind", "match")
        with self.lock:
            if self.busy:
                raise RuntimeError("A recording is already running.")
            self.reset()
            self.state, self.stage, self.started = "running", "read", time.time()
            self.player, self.demo, self.item, self.kind = item["name"], item.get("path", ""), item.get("id", 0), kind
            self.trial = item.get("trial") is True
            self.planned = sorted(item.get("rounds") or [])
        try:
            self._launch(item, prefs, kind)
        except Exception as e:
            with self.lock:
                self.state, self.error = "error", str(e)
            raise

    def _launch(self, item: dict, prefs: dict, kind: str) -> None:
        checks = recording_storage(prefs, item)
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
        cfg = write_job_config(prefs, videos, looks)
        if kind == "reel":
            spec = app_dir() / "reels" / f"reel-{item.get('id', 0)}.json"
            spec.parent.mkdir(parents=True, exist_ok=True)
            spec.write_text(json.dumps({"title": item["name"], "items": item["reel"],
                                        "effects": item.get("effects") or {}}, ensure_ascii=False),
                            encoding="utf-8")
            args = ["--config", str(cfg), "reel", str(spec)]
        else:
            args = ["--config", str(cfg), "run", item["path"], item["steamid"]]
            if item.get("rounds"):
                args += ["--rounds", rounds_spec(item["rounds"])]
        if item.get("trial") is True:
            args.append("--trial")
        if os.environ.get("POVFORGE_PLACEHOLDER"):  # testing without CS2
            args.append("--placeholder")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.proc = subprocess.Popen(cli_command(*args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", env=env,
                                     creationflags=flags)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc=None) -> None:
        proc = self.proc if proc is None else proc
        assert proc and proc.stdout
        for raw in proc.stdout:
            line = raw.rstrip()
            if line:
                self._take(line, proc)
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

    def cancel(self) -> None:
        with self.lock:
            if self.state != "running" or not self.proc or self.cancelling:
                return
            proc = self.proc
            self.cancelling = True
            self.state = "cancelled"
        try:
            self._cancel_process(proc)
        finally:
            with self.lock:
                self.cancelling = False
            self._notify_finished(proc)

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
        self.items, self.save_error = queue_store.load(store)
        # An unreadable snapshot stays where it is until something has to be saved.
        self.unreadable = bool(self.save_error) and store is not None and Path(store).exists()
        self.next_id = max((i['id'] for i in self.items), default=0) + 1
        self.recovered = any(i['state']=='queued' for i in self.items)
        self.paused = self.recovered
        job.on_finish = self._finished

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

    def add(self, path: str, steamid: str, name: str, rounds: list[int], map_pretty: str, *, trial=False) -> dict:
        return self._add({"kind": "match", "path": path, "steamid": steamid, "name": name, "rounds": rounds,
                          "map": map_pretty, "trial": trial is True})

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
                           "rounds": [], "trial": False, "batch_id": batch_id})
        self._add_many(fields, batch_id=batch_id)

    def add_reel(self, title: str, items: list[dict], summary: str = "", fx: dict | None = None, *, trial=False) -> dict:
        """A highlight reel: items are {demo, steamid, round} in the order they appear;
        ``fx`` the effects chosen for it (see effects.py)."""
        from .. import effects
        from ..reel import ReelItem
        reel = []
        for source in items:
            fields = {"demo": str(source["demo"]), "steamid": str(source["steamid"]), "round": int(source["round"]),
                      "mode": str(source.get("mode", "kills")), "opponent": str(source.get("opponent", "")),
                      "weapons": source.get("weapons", [])}
            if fields["mode"] == "coop":
                fields.update(teammate=source.get("teammate", ""), switches=source.get("switches", []),
                              auto_director=source.get("auto_director", False))
            validated = ReelItem(**fields)
            fields["weapons"] = list(validated.weapons)
            if validated.mode == "coop":
                fields["switches"] = [list(cut) for cut in validated.switches]
                fields["teammate_name"] = str(source.get("teammate_name") or "")[:160]
            reel.append({**fields, "name": str(source.get("name") or "")})
        if not reel:
            raise ValueError("No rounds in the reel.")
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
        return self._add({"kind": "reel", "name": title or "Highlights", "reel": reel, "rounds": [],
                          "path": "", "steamid": "", "map": summary, "effects": options, "trial": trial is True})

    def record_trial_selection(self, item_id: int) -> dict:
        """Queue the original selection and the exact options used for its trial."""
        from copy import deepcopy
        with self.lock:
            source = next((i for i in self.items if i["id"] == item_id), None)
            if not source or source.get("trial") is not True or source["state"] != "done":
                raise ValueError("The sample is unavailable.")
            fields = {k: deepcopy(source[k]) for k in ("kind", "path", "steamid", "name", "rounds", "map", "reel", "effects")
                      if k in source}
            saved = deepcopy(source.get("settings") or {})
        return self._add(fields, saved_settings=saved)

    def _add(self, fields: dict, *, saved_settings=None) -> dict:
        return self._add_many([fields], saved_settings=saved_settings)[0]

    def _add_many(self, rows: list[dict], *, batch_id=None, saved_settings=None) -> list[dict]:
        from ..queue_store import MAX_ITEMS, settings
        with self.lock:
            if batch_id:
                previous = [i for i in self.items if i.get("batch_id") == batch_id]
                if previous:
                    changed = len(previous) != len(rows) or any(
                        item.get(key) != value for item, row in zip(previous, rows) for key, value in row.items())
                    if changed:
                        raise ValueError("This batch ID already belongs to another selection.")
                    return previous
                if len(self.items) + len(rows) > MAX_ITEMS:
                    raise ValueError("The recording queue is full.")
            options = settings(self.prefs if saved_settings is None else saved_settings)
            items = [{"id": self.next_id + n, **fields, "state": "queued", "result": "", "highlights": "",
                      "cover": "", "description": "", "title": "", "error": "", "settings": options}
                     for n, fields in enumerate(rows)]
            self.next_id += len(items)
            self.items.extend(items)
            was_paused = self.paused
            if not self.recovered:
                self.paused = False
            self._save()
            if batch_id and self.save_error:
                del self.items[-len(items):]
                self.next_id -= len(items)
                self.paused = was_paused
                raise OSError(self.save_error)
        self._start_next()
        return items

    def _start_next(self) -> None:
        with self.lock:
            if (self.paused or (self.checker is not None and self.checker.busy)
                    or getattr(self.job, "busy", self.job.state == "running")
                    or any(i["state"] == "running" for i in self.items)):
                return
            item = next((i for i in self.items if i["state"] == "queued"), None)
            if item is None:
                return
            item["state"] = "running"
            from ..recordings import signature
            from ..queue_store import settings
            task_prefs = {**self.prefs, **settings(item.get('settings', {}))}
            mode = (item.get('reel') or [{}])[0].get('mode', 'kills') if item.get('kind') == 'reel' else 'match'
            item['_record_profile'] = signature(task_prefs, mode)
            self._save()
        try:
            self.job.start({**item, '_live_prefs':self.prefs}, task_prefs)
        except Exception as e:
            with self.lock:
                item["state"], item["error"] = "error", str(e)
                self.paused = True
                self._save()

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
            remember(app_dir(), completed, self.prefs, snap.get('elapsed', 0))
        self._start_next()

    def resume(self) -> None:
        with self.lock:
            self.paused = False
            self.recovered = False
            self._save()
        self._start_next()

    def retry(self, item_id: int) -> None:
        with self.lock:
            for i in self.items:
                if i["id"] == item_id and i["state"] in ("error", "cancelled"):
                    i["state"], i["error"] = "queued", ""
            self.paused = False
            self.recovered = False
            self._save()
        self._start_next()

    def remove(self, item_id: int) -> None:
        with self.lock:
            self.items = [i for i in self.items if i["id"] != item_id or i["state"] == "running"]
            self._save()

    def clear_finished(self) -> None:
        with self.lock:
            self.items = [i for i in self.items if i["state"] in ("queued", "running")]
            self._save()


# --- updates -----------------------------------------------------------------------------

RELEASES_API = "https://api.github.com/repos/Chester-chs/CS2-povforge/releases/latest"
RELEASES_PAGE = "https://github.com/Chester-chs/CS2-povforge/releases/latest"


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


DOWNLOADS = "https://github.com/Chester-chs/CS2-povforge/releases/download/"
SETUP_ASSET = "PovForge-Setup.exe"
FILES_ASSET = "PovForge-windows.zip"     # the whole app, file by file: updates fetch only what changed
SUMS_ASSET = "SHA256SUMS.txt"            # "<sha256>  <file>" lines; readable without GitHub's API
PROJECT_PAGES = "https://github.com/Chester-chs/CS2-povforge/"
RELEASE_TAG = re.compile(r"v[0-9A-Za-z.-]{1,40}")    # the only tags used to build download addresses


def _plain_notes(md: str, limit: int = 900) -> str:
    """Release notes as plain text for the update sheet."""
    md = re.split(r"(?m)^\*\*Windows", md or "")[0]                # what's new only, not install help
    md = re.sub(r"(?m)^\*\*What's new.*\n", "", md)
    md = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md)             # [text](url) -> text
    md = md.replace("**", "").replace("`", "").replace("\r", "")
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    return md if len(md) <= limit else md[:limit].rsplit("\n", 1)[0] + "\n…"


def _published_sha256(tag: str, name: str) -> str:
    """The checksum a release lists for one of its files, "" when it lists none."""
    import urllib.request
    if not RELEASE_TAG.fullmatch(tag):
        return ""
    try:
        req = urllib.request.Request(f"{DOWNLOADS}{tag}/{SUMS_ASSET}", headers={"User-Agent": "PovForge"})
        with urllib.request.urlopen(req, timeout=10) as r:
            text = r.read(65536).decode("ascii", "replace")
    except Exception:
        return ""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    return ""


def latest_release() -> dict:
    """The newest release: version, page, installer url/size/sha256, notes. Raises on failure."""
    import urllib.request
    try:
        req = urllib.request.Request(RELEASES_API, headers={"User-Agent": "PovForge",
                                                           "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.load(r)
        tag = data.get("tag_name", "")
        info = {"version": tag.lstrip("v"), "url": data.get("html_url", RELEASES_PAGE),
                "notes": _plain_notes(data.get("body", "")), "setup": "", "size": 0, "sha256": ""}
        for a in data.get("assets", []):
            if a.get("name") == FILES_ASSET:
                info["zip"] = a.get("browser_download_url", "")
            if a.get("name") == SETUP_ASSET:
                info["setup"] = a.get("browser_download_url", "")
                info["size"] = int(a.get("size") or 0)
                digest = a.get("digest") or ""
                if digest.startswith("sha256:"):
                    info["sha256"] = digest[7:].lower()
    except Exception:
        # API blocked or rate-limited: the release page redirects to the newest tag
        req = urllib.request.Request(RELEASES_PAGE, headers={"User-Agent": "PovForge"})
        with urllib.request.urlopen(req, timeout=10) as r:
            url = r.geturl()
        tag = url.rstrip("/").rsplit("/", 1)[-1]
        if not RELEASE_TAG.fullmatch(tag):
            raise RuntimeError("Couldn't find the latest release.")
        info = {"version": tag.lstrip("v"), "url": url, "notes": "",
                "setup": f"{DOWNLOADS}{tag}/{SETUP_ASSET}", "size": 0, "sha256": "",
                "zip": f"{DOWNLOADS}{tag}/{FILES_ASSET}"}
    if not info["setup"].startswith(DOWNLOADS):
        info["setup"] = ""        # only ever download our own release assets
    if info["setup"] and not info["sha256"]:
        info["sha256"] = _published_sha256(tag, SETUP_ASSET)     # no API answer, or an asset without a digest
    if not str(info["url"]).startswith(PROJECT_PAGES):
        info["url"] = RELEASES_PAGE
    if not info.get("zip", "").startswith(DOWNLOADS):
        info["zip"] = ""
    return info


def check_update(current: str) -> dict | None:
    """Newest release on GitHub if it's newer than this one (quietly None on any problem)."""
    try:
        info = latest_release()
    except Exception:
        return None
    if info["version"] and _version_tuple(info["version"]) > _version_tuple(current):
        return info
    return None


def can_self_update() -> bool:
    """Only the installed Windows app can update itself (it was put there by the installer)."""
    return sys.platform == "win32" and getattr(sys, "frozen", False) and \
        (Path(sys.executable).parent / "unins000.exe").is_file()


class Updater:
    """Check for a new version, download its installer, run it quietly and quit.
    The installer closes this app, installs over it and opens the new version."""

    def __init__(self, current: str, busy, quit_app):
        self.current, self.busy, self.quit_app = current, busy, quit_app
        self.lock = threading.Lock()
        self.state, self.info, self.error, self.fraction, self.done_mb = "idle", None, "", -1.0, 0
        self.total_mb = 0

    def status(self) -> dict:
        with self.lock:
            return self.status_unlocked()

    def check(self) -> dict:
        with self.lock:
            if self.state in ("downloading", "installing"):
                return self.status_unlocked()
            self.state, self.error = "checking", ""
        try:
            info = latest_release()
            newer = bool(info["version"]) and _version_tuple(info["version"]) > _version_tuple(self.current)
            with self.lock:
                self.info = info if newer else None
                self.state = "available" if newer else "current"
        except Exception as e:
            with self.lock:
                self.state, self.error = "error", f"{e}"
        return self.status()

    def status_unlocked(self) -> dict:
        return {"state": self.state, "current": self.current, "info": self.info, "error": self.error,
                "fraction": self.fraction, "done_mb": self.done_mb, "total_mb": self.total_mb,
                "can_install": can_self_update() or bool(os.environ.get("POVFORGE_PLACEHOLDER"))}

    def install(self) -> dict:
        with self.lock:
            fresh = self.state not in ("available", "downloading", "installing")
        if fresh:                       # not looked up by this updater yet (or a while ago): do it now
            self.check()
        with self.lock:
            if self.state in ("downloading", "installing"):
                return self.status_unlocked()
            if self.state != "available" or not self.info or not self.info.get("setup"):
                if self.state == "available":
                    self.state, self.error = "error", "This release has no installer to download."
                return self.status_unlocked()
            if self.busy():
                self.error = "busy"
                return self.status_unlocked()
            self.state, self.error, self.fraction, self.done_mb = "downloading", "", 0.0, 0
        threading.Thread(target=self._work, daemon=True).start()
        return self.status()

    def _work(self) -> None:
        info = self.info or {}
        if info.get("zip") and can_self_update():
            try:
                self._delta(info)
                return
            except Exception as e:          # fall back to the full installer
                print(f"Incremental update failed, using the installer: {e}", flush=True)
                with self.lock:
                    self.state, self.fraction, self.done_mb, self.total_mb = "downloading", 0.0, 0, 0
        self._full(info)

    def _delta(self, info: dict) -> None:
        """Download only the files that changed, swap them in after quitting."""
        from .. import selfupdate

        def progress(done: int, total: int) -> None:
            with self.lock:
                self.done_mb, self.total_mb = done >> 20, max(1, round(total / 1048576))
                self.fraction = done / total if total else -1.0
        work = app_dir() / "update"
        plan = selfupdate.prepare(selfupdate.app_dir(), info["zip"], self.current, work, progress)
        print(f"Update {self.current} -> {plan['version']}: {len(plan['changed'])} file(s), "
              f"{plan['bytes'] / 1048576:.1f} MB", flush=True)
        with self.lock:
            self.state, self.fraction = "installing", 1.0
        selfupdate.apply(selfupdate.app_dir(), work, plan, app_dir() / "update.log", wait_pid=os.getpid())
        time.sleep(1.5)                     # let the page hear "installing" first
        self.quit_app()

    def _full(self, info: dict) -> None:
        import hashlib
        import tempfile
        import urllib.request
        try:
            if not info.get("sha256"):
                # Never run an installer that cannot be compared with what the release published.
                webbrowser.open(info.get("url") or RELEASES_PAGE)
                raise RuntimeError("This update could not be checked automatically, so it was not installed. "
                                   f"The release page was opened: download {SETUP_ASSET} there.")
            folder = Path(tempfile.mkdtemp(prefix="povforge-update-"))
            dest = folder / f"PovForge-Setup-{info['version']}.exe"
            h = hashlib.sha256()
            req = urllib.request.Request(info["setup"], headers={"User-Agent": "PovForge"})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
                total = int(r.headers.get("Content-Length") or info.get("size") or 0)
                done = 0
                while chunk := r.read(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    with self.lock:
                        self.done_mb = done >> 20
                        self.fraction = done / total if total else -1.0
            if info.get("size") and done != info["size"]:
                raise RuntimeError("The download is incomplete. Try again.")
            if h.hexdigest() != info["sha256"]:
                raise RuntimeError("The download doesn't match the release (checksum differs). Try again.")
            with self.lock:
                self.state, self.fraction = "installing", 1.0
            if os.environ.get("POVFORGE_PLACEHOLDER") and not can_self_update():
                return                      # test mode: stop before running anything
            run_installer(dest)
            time.sleep(1.5)                 # let the page hear "installing" first
            self.quit_app()
        except Exception as e:
            with self.lock:
                self.state, self.error = "error", str(e)


def run_installer(setup: Path) -> None:
    """Start the installer on its own (it must outlive this app). /SILENT shows only a
    progress window; /update=1 makes it open the new PovForge when it's done."""
    flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/update=1"],
                     creationflags=flags, close_fds=True, cwd=str(setup.parent))


# --- setup (HLAE, FFmpeg, CS2) ------------------------------------------------------

class Setup:
    def __init__(self):
        self.lock = threading.Lock()
        self.installing = ""
        self.message = ""
        self.fraction = -1.0
        self.error = ""

    def status(self) -> dict:
        from .. import hlae, settings_guard, tools
        from ..config import Config
        cfg = Config()
        out = {"windows": sys.platform == "win32" or bool(os.environ.get("POVFORGE_PLACEHOLDER")),
               "placeholder": bool(os.environ.get("POVFORGE_PLACEHOLDER")), "problems": []}

        def check(key, fn, default=""):
            try:
                out[key] = fn()
            except Exception as e:  # each check on its own: one failure mustn't blank the panel
                out[key] = default
                if not isinstance(e, RuntimeError):
                    out["problems"].append(f"{key}: {e}")

        check("hlae", lambda: str(hlae.find_hlae(cfg.record)))
        check("ffmpeg", lambda: tools.find_ffmpeg() or "")
        check("ffmpeg_bundled", lambda: bool(tools.bundled_ffmpeg()), False)
        check("cs2", lambda: str(hlae.find_cs2(cfg.record)) if sys.platform == "win32" else "")
        check("procs", lambda: sorted(hlae.running_processes()), [])
        procs = set(out.pop("procs"))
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
        self.job = Job()
        from ..video_quality import Manager
        self.checker = Manager(app_dir(), on_idle=lambda: self.queue._start_next())
        self.queue = Queue(self.job, self.prefs, store=app_dir() / 'queue.json', checker=self.checker)
        self.setup = Setup()
        self.update: dict | None = None
        self.quit = lambda: None            # set by main() once the server exists
        self.updater = Updater(__version__, busy=lambda: self.job.busy or self.checker.busy or self.inspecting > 0,
                               quit_app=lambda: self.quit())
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

    def busy(self) -> bool:
        return (self.job.busy or (getattr(self, 'checker', None) is not None and self.checker.busy)
                or bool(self.setup.installing) or self.inspecting > 0
                or self.updater.status()["state"] in ("downloading", "installing"))

    def quit_reason(self, now: float) -> str:
        """Why the app should close now ('' = keep running). The window is what
        counts: while it's open the app stays, however rarely a hidden or
        minimised page gets to check in (browsers slow those pages down)."""
        if self.busy():
            return ""
        if self.bye_at and self.last_seen <= self.bye_at and now - self.bye_at > 8:
            return "window closed"
        if self.window is not None:
            if self.window.poll() is None:
                return ""
            return "window closed" if now - self.last_seen > 10 else ""
        return "no window for 3 minutes" if now - self.last_seen > 180 else ""


def make_handler(app: App):
    from ..library_player import LibraryPlayer
    from .movie_editor import MovieEditor, IMAGE_LIMIT
    player=LibraryPlayer()
    editor = MovieEditor()
    class Handler(BaseHTTPRequestHandler):
        csrf_token = secrets.token_urlsafe(32)

        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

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
            left = min(max(self._body_length(), 0), REJECTED_BODY_BYTES)
            deadline = time.monotonic() + REJECTED_BODY_SECONDS     # in all, however slowly it arrives
            try:
                while left > 0 and (wait := deadline - time.monotonic()) > 0:
                    self.connection.settimeout(wait)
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
            return (self._valid_host() and (origin is None or origin == f"http://{self.headers.get('Host')}")
                    and secrets.compare_digest(self.headers.get("X-Povforge-Token", ""), self.csrf_token))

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
                                       "prefs": app.prefs, "prefs_notice": prefs_notice(), "update": app.update,
                                       "setup": app.setup.status(), "job": app.job.snapshot(),
                                       "queue": app.queue.snapshot(), "auto": app.auto.status(),
                                       "screen": app.screen, "sizes": fitting_sizes(app.screen),
                                       "effects": {"defaults": effects.DEFAULTS, "presets": effects.PRESETS,
                                                   "transitions": list(effects.TRANSITIONS),
                                                   "grades": [g for g in effects.GRADES if g != "match"]}})
                if url.path == '/api/library/video':
                    path=player.get((q.get('id') or [''])[0])
                    if path is None: return self._send(404,b'not found','text/plain')
                    return self._video(path)
                if url.path == '/api/editor/media':
                    try:
                        media, kind = editor.media((q.get('id') or [''])[0])
                    except (KeyError, ValueError):
                        return self._send(404, b'not found', 'text/plain')
                    return self._file(media) if kind == 'image' else self._video(media)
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
                if url.path == "/api/demos":
                    return self._json(self._demo_library()["demos"])
                if url.path == '/api/library':
                    from ..recordings import list_videos
                    from .. import video_quality
                    data = list_videos(app_dir(), app.prefs)
                    reports = video_quality._load(app_dir())
                    checker = getattr(app, 'checker', None)
                    for row in data['items']:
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

        def do_POST(self) -> None:
            if not self._same_origin():
                return self._refuse("Request rejected. Reopen PovForge and try again.", 403)
            if self._body_length() < 0:
                return self._refuse("Request is too large.", 413)
            if self.headers.get("Transfer-Encoding"):
                # Only Content-Length bodies are read; an unread chunked body would be
                # taken for the next request on this connection.
                return self._refuse("Send the request with a Content-Length.", 411)
            url = urlparse(self.path)
            try:
                if url.path.startswith('/api/editor/'):
                    return self._edit(url)
                b = self._body()
                if url.path == "/api/demos/refresh":
                    return self._json(self._demo_library(extract=True))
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
                    status = dict(app.setup.status())
                    # These conditions belong to the app's current recording;
                    # queued work begins after its normal cleanup finishes.
                    if getattr(getattr(app, 'job', None), 'busy', False):
                        status.update(cs2_running=False, settings_pending=False)
                    checks = recording_storage(preflight_prefs, item) + environment(status)
                    return self._json({'checks':checks,'ok':not any(r['state']=='error' for r in checks)})
                if url.path.startswith('/api/profiles/'):
                    from .. import record_profiles
                    import copy
                    updated = copy.deepcopy(app.prefs)
                    try:
                        selected = None
                        if url.path == '/api/profiles/save':
                            record_profiles.save(updated,b.get('name'),b.get('mode'),b.get('weapons',[]))
                        elif url.path == '/api/profiles/apply':
                            selected = record_profiles.apply(updated,b.get('name'))
                        elif url.path == '/api/profiles/remove':
                            record_profiles.remove(updated,b.get('name'))
                        else:
                            return self._json({'error':'Unknown profile action.'},404)
                    except (ValueError, TypeError) as e:
                        return self._json({'error':str(e)},400)
                    save_prefs(updated);app.prefs.update(updated)
                    return self._json({'prefs':updated,'profile':selected} if selected else updated)
                if url.path == '/api/diagnostics/export':
                    from .. import diagnostics
                    folder = pick_folder(app.prefs.get('output',''))
                    if not folder: return self._json({'cancelled':True})
                    job = app.job.snapshot()
                    # A selected historical task contributes only its bounded error,
                    # never the currently running task's unrelated log or identity.
                    if type(b.get('id')) is int and b['id'] != job.get('item'):
                        item = next((i for i in app.queue.snapshot()['items'] if i['id']==b['id']),None)
                        if item is not None:
                            job = {k:item.get(k,'') for k in ('state','kind','error')}
                            job.update(player=item.get('name',''),lines=[])
                    report = diagnostics.build(__version__,app.prefs,app.setup.status(),job)
                    path = diagnostics.write(folder,report)
                    return self._json({'path':str(path)})
                if url.path == '/api/library/check':
                    from ..recordings import list_videos
                    try: path = Path(b.get('path')).resolve()
                    except (ValueError,TypeError,OSError): return self._json({'error':'Video unavailable.'},404)
                    rows = list_videos(app_dir(),app.prefs)['items']
                    if not any(Path(r['path']).resolve()==path and not r.get('missing') for r in rows):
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
                if url.path == "/api/player-look":
                    from .. import pro_settings
                    sid, name = str(b.get("steamid") or ""), str(b.get("name") or "")[:64]
                    if not re.fullmatch(r"\d{1,20}|[A-Za-z0-9_-]{1,64}", sid):
                        return self._json({"error": "invalid player"}, 400)
                    urls = app.prefs.setdefault("player_look_urls", {})
                    if "url" in b:
                        choice = str(b.get("url") or "").strip()
                        if choice in ("", "auto"):
                            urls.pop(sid, None)
                        elif choice == "off" or pro_settings.valid_url(choice):
                            urls[sid] = choice
                        else:
                            return self._json({"error": "invalid url"}, 400)
                        save_prefs(app.prefs)
                    return self._json({"look": player_look(app.prefs, sid, name, refresh=bool(b.get("refresh"))),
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
                    if b.get("refresh"):
                        app.auto.accounts(refresh=True)
                    try:
                        app.auto.configure(values)
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                    return self._json({"auto": app.auto.status(), "prefs": app.prefs})
                if url.path == "/api/inspect":
                    path = b.get("path", "")
                    if not is_demo(Path(path)):
                        return self._json({"error": "not_a_demo"}, 400)
                    _count_inspection(app, 1)
                    try:
                        return self._json(inspect_isolated(path, work_dir(app.prefs), details=True,
                                                           coop=b.get("coop") is True))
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
                    kind = b.get("kind") if b.get("kind") in FILE_KINDS else "video"
                    start = str(Path(app.prefs["output"]) if kind == "video" else Path.home() / "Music")
                    if not Path(start).is_dir():
                        start = str(Path.home())
                    return self._json({"path": pick_file(start, kind)})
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
                    if "demo_order" in b:
                        order = b["demo_order"]
                        if not isinstance(order, list) or not all(isinstance(path, str) and path for path in order):
                            return self._json({"error": "Invalid match order."}, 400)
                        app.prefs["demo_order"] = list(dict.fromkeys(order))
                    for k in ("intro", "keyboard", "lang", "upload"):
                        if k in b:
                            app.prefs[k] = b[k]
                    if isinstance(b.get("music_library"), list):
                        app.prefs["music_library"] = [{"path": str(m.get("path") or ""), "name": str(m.get("name") or "")[:80]}
                                                      for m in b["music_library"][:50]
                                                      if isinstance(m, dict) and m.get("path")]
                    if "by_player" in b:
                        app.prefs["by_player"] = bool(b["by_player"])
                    if type(b.get("player_look")) is bool:
                        app.prefs["player_look"] = b["player_look"]
                    if b.get("notes_seen") is True:       # can be acknowledged, not un-read
                        app.prefs["notes_seen"] = True
                    if type(b.get('check_video')) is bool:
                        app.prefs['check_video'] = b['check_video']
                    app.prefs["record_res"] = "1080"
                    if type(b.get("record_fps")) is int and b["record_fps"] in FRAME_RATES:
                        app.prefs["record_fps"] = b["record_fps"]
                    app.prefs.pop("upload_4k", None)
                    update_appearance(app.prefs, b)
                    if "reel_fx" in b:
                        from .. import effects
                        app.prefs["reel_fx"] = effects.normalize(b["reel_fx"])
                    if isinstance(b.get("fx_presets"), list):
                        from .. import effects
                        app.prefs["fx_presets"] = [{"name": str(x.get("name") or "")[:40],
                                                    "fx": effects.normalize(x.get("fx")),
                                                    "source": str(x.get("source") or "")[:200]}
                                                   for x in b["fx_presets"][:30]
                                                   if isinstance(x, dict) and str(x.get("name") or "").strip()]
                    save_prefs(app.prefs)
                    return self._json(app.prefs)
                if url.path == "/api/queue/add-matches":
                    if not isinstance(b, dict):
                        return self._json({"error": "Invalid match selection."}, 400)
                    try:
                        app.queue.add_matches(b.get("matches"), b.get("batch_id"))
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                    return self._json({**app.job.snapshot(), "queue": app.queue.snapshot()})
                if url.path in ("/api/run", "/api/queue/add"):
                    app.queue.add(b["path"], b["steamid"], b.get("name", ""),
                                  [int(r) for r in b.get("rounds") or []], b.get("map", ""),
                                  trial=b.get('trial') is True)
                    return self._json({**app.job.snapshot(), "queue": app.queue.snapshot()})
                if url.path == "/api/queue/add-reel":
                    app.queue.add_reel(b.get("title", ""), b.get("items") or [], b.get("summary", ""),
                                       b.get("effects"), trial=b.get('trial') is True)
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
                if url.path == "/api/open-url":
                    u = b.get("url", "")
                    if u.startswith("https://github.com/Chester-chs/"):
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
                    if editor.has_session() or app.inspecting or app.job.busy or any(i["state"] in ("queued", "running") for i in app.queue.snapshot()["items"]):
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
                        row = next((r for r in rows if not r.get('missing') and Path(r['path']).resolve() == path), None)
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
            self._send(200, Path(f).read_bytes(), CONTENT_TYPES.get(Path(f).suffix.lower(), "application/octet-stream"))

        def _video(self, path: Path) -> None:
            from ..reference import byte_range
            size = path.stat().st_size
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
            self.send_header("Content-Type", {'.mov':'video/quicktime','.mkv':'video/x-matroska'}.get(path.suffix.lower(),'video/mp4'))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(end - start + 1))
            if header:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with path.open("rb") as stream:
                    stream.seek(start)
                    left = end - start + 1
                    while left > 0:
                        chunk = stream.read(min(65536, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except ConnectionError:
                pass    # the player stopped or seeked: headers are sent, there is nothing to answer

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
    app = App()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"PovForge is running at {url} (close this window to quit)", flush=True)
    native = None
    if open_browser:
        from .native_window import create
        native = create(url)
        app.window = native or open_window(url)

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
        app.references.close()
        app.checker.close()
        if auto is not None:
            auto.close()
