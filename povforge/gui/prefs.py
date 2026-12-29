"""Where PovForge keeps its own files, and the settings it saves between runs (app.json)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .. import fsutil
from ..key_bindings import normalize_bindings


def app_dir() -> Path:
    base = os.environ.get("POVFORGE_STATE") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "povforge"


DEFAULT_OUTPUT_NAME = "职业选手POV"   # new installs; saved choices are never changed


def default_output() -> Path:
    videos = Path.home() / "Videos"
    return (videos if videos.is_dir() else Path.home()) / DEFAULT_OUTPUT_NAME


WORK_DIR_NAME = "工作文件"     # inside the output folder; same as Config.work_dir_name

ACCENTS = ("blue", "purple", "pink", "red", "orange", "yellow", "green", "white")   # white replaced graphite
FONTS = ("system", "segoe", "yahei", "simsun", "arial")
FRAME_RATES = (24, 30, 60, 120, 144, 240)
SIDEBAR_MODES = ("match", "kill_events", "kills_deaths", "duel", "coop", "kills", "commentary", "utility", "execute",
                 "auto", "assistant")
# Slider ranges of the appearance page: setting -> (lowest, highest, value of a new install).
GLASS_TRANSPARENCY_MAX = 80     # 0 is the standard glass; past 80 the labels on it get hard to read
SLIDERS = {"popup_radius": (0, 28, 14), "glass_transparency": (0, GLASS_TRANSPARENCY_MAX, 0)}
# Music: ranking the user's own tracks stays on this PC and is on; searching for music
# sends the search words to Openverse, so it stays off until the user turns it on.
MUSIC_SWITCHES = {"music_recommend": True, "music_online": False}
# AI assistants (MCP): off until the user allows them; the address option is a second switch.
AGENT_SWITCHES = {"agent_access": False, "agent_http": False}
AGENT_HTTP_PORT = 18765
# The chat inside PovForge (povforge.assistant): which company, and per company the model and
# an address other than its own. The API keys are never here (assistant-keys.json, encrypted).
ASSISTANT_DEFAULTS = {"assistant_provider": "deepseek", "assistant_models": {}, "assistant_urls": {}}
MUSIC_LIBRARY_MAX = 50
MUSIC_DIR_NAME = "音乐"        # inside the output folder: music downloaded from Openverse


def sidebar_order(value) -> list[str]:
    """Keep known modes once, append any new ones, and store the default as an empty list."""
    if not isinstance(value, list):
        return []
    known = [key for key in value if key in SIDEBAR_MODES]
    ordered = list(dict.fromkeys([*known, *SIDEBAR_MODES]))
    return [] if tuple(ordered) == SIDEBAR_MODES else ordered


def music_entries(value) -> list[dict]:
    """The music list as it may be stored: a path and a name, and for a track from
    Openverse its credit line, licence and page."""
    kept = []
    for m in value[:MUSIC_LIBRARY_MAX] if isinstance(value, list) else []:
        if not isinstance(m, dict) or not m.get("path"):
            continue
        entry = {"path": str(m["path"]), "name": str(m.get("name") or "")[:80]}
        for key, limit in (("credit", 400), ("license", 40)):
            if isinstance(m.get(key), str) and m[key]:
                entry[key] = m[key][:limit]
        link = m.get("link")
        if isinstance(link, str) and link.startswith("https://") and len(link) <= 600:
            entry["link"] = link
        kept.append(entry)
    return kept


def record_fps(prefs: dict) -> int:
    value = prefs.get("record_fps", 60)
    return value if type(value) is int and value in FRAME_RATES else 60


_PREFS_WRITE_LOCK = threading.RLock()
_PREFS_UNREADABLE: dict[str, str] = {}   # app.json path -> name of the unreadable copy kept beside it


def update_appearance(prefs: dict, values: dict) -> None:
    for key, allowed in (("appearance", ("auto", "light", "dark")), ("accent", ACCENTS), ("font", FONTS)):
        if values.get(key) in allowed:
            prefs[key] = values[key]
    for key, (low, high, _) in SLIDERS.items():
        value = values.get(key)
        if type(value) is int and low <= value <= high:
            prefs[key] = value


def load_prefs() -> dict:
    f = app_dir() / "app.json"
    prefs = {"output": str(default_output()), "demo_folders": [str(Path.home() / "Downloads")],
             "demo_order": [],
             "intro": True, "keyboard": False, "reel_keyboard": False, "utility_keyboard": True, "execute_keyboard": True,
             "key_bindings": {}, "lang": "",
             "upload": True, "appearance": "auto", "accent": "blue", "font": "system",
             **{key: new for key, (_, _, new) in SLIDERS.items()},
             **MUSIC_SWITCHES,
             **AGENT_SWITCHES, "agent_http_port": AGENT_HTTP_PORT,
             **{k: (v.copy() if isinstance(v, dict) else v) for k, v in ASSISTANT_DEFAULTS.items()},
             "by_player": True,          # finished videos go into a folder per player
             "record_res": "1080",       # fixed app output size
             "record_fps": 60, "check_video": True, "record_profiles": [],
             "player_folders": {},       # steamid -> {"folder": name on disk, "name": in-game name}
             "folders_set": False,       # first run: the user picks where demos are and where videos go
             "auto_mm": False, "auto_mm_mode": "kills",   # record new official-matchmaking downloads
             "notes_seen": False,        # the first-use notes were read
             "player_look": True,        # record with each player's own look (crosshair, viewmodel, 4:3 ...)
             "player_look_urls": {},     # steamid -> prosettings.net page, or "off" = not this pro
             "player_pictures": {},      # steamid -> what someone else plays with, see own_video.PICTURES
             "own_fit": "stretch"}       # the user's own 4:3 picture on their screen: "stretch" or "pad" (bars)
    _PREFS_UNREADABLE.pop(str(f), None)
    if f.exists():
        try:
            saved = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("The settings file does not hold settings.")
            saved.setdefault("folders_set", True)    # set up before this existed: keep their folders
            prefs.update(saved)
        except (OSError, ValueError, RecursionError) as e:
            # Start from the defaults, but keep what was there: the next save must not destroy it.
            # A file that only could not be opened (in use, no permission) may be fine: it stays
            # in place and is moved aside only when a save would otherwise replace it.
            kept = None if isinstance(e, OSError) else fsutil.quarantine(f)
            _PREFS_UNREADABLE[str(f)] = kept.name if kept else ""
            print(f"Settings could not be read ({e}); " +
                  (f"the file was kept as {kept}" if kept else f"{f} is left in place"), flush=True)
    # A partially edited settings file can still be valid JSON. Reject only
    # unusable fields and never start the watcher on an unknown directory.
    if not isinstance(prefs["output"], str) or not prefs["output"].strip() or "\0" in prefs["output"]:
        prefs.update(output=str(default_output()), folders_set=False, auto_mm=False)
    for field in ("demo_folders", "demo_files", "demo_order"):
        if field in prefs:
            entries = prefs[field] if isinstance(prefs[field], list) else []
            prefs[field] = [v for v in entries if isinstance(v, str) and v.strip() and "\0" not in v]
    folders = prefs.get("player_folders")
    prefs["player_folders"] = {
        sid: entry for sid, entry in (folders.items() if isinstance(folders, dict) else ())
        if isinstance(entry, dict) and isinstance(entry.get("folder"), str) and entry["folder"].strip()
    }
    if not isinstance(prefs.get("player_look_urls"), dict):
        prefs["player_look_urls"] = {}
    if prefs["lang"] not in ("", "zh", "en"):
        prefs["lang"] = ""
    since = prefs.get("auto_mm_since")
    if type(since) not in (int, float) or not 0 < since < 2**63:
        prefs.pop("auto_mm_since", None)
        prefs["auto_mm"] = False
    if "auto_mm_folder" in prefs and (not isinstance(prefs["auto_mm_folder"], str)
                                     or "\0" in prefs["auto_mm_folder"]
                                     or not Path(prefs["auto_mm_folder"]).is_absolute()):
        prefs.pop("auto_mm_folder")
        prefs["auto_mm"] = False
    prefs.pop("upload_4k", None)
    prefs.pop("minimap", None)
    prefs.pop("show_enemies", None)
    prefs["mode_order"] = sidebar_order(prefs.get("mode_order"))
    prefs["record_res"] = "1080"
    prefs["record_fps"] = record_fps(prefs)
    if prefs.get("own_fit") not in ("stretch", "pad"):
        prefs["own_fit"] = "stretch"
    from ..own_video import pictures
    prefs["player_pictures"] = pictures(prefs.get("player_pictures"))
    if prefs.get("font") not in FONTS:
        prefs["font"] = "system"
    if prefs.get("accent") == "graphite":       # the quiet choice of 0.33 and older
        prefs["accent"] = "white"
    if prefs.get("accent") not in ACCENTS:
        prefs["accent"] = "blue"
    for key, (low, high, new) in SLIDERS.items():
        if type(prefs.get(key)) is not int or not low <= prefs[key] <= high:
            prefs[key] = new
    # commentary_review: read and correct the recognised captions before recording (on unless turned off)
    for key, new in {**MUSIC_SWITCHES, **AGENT_SWITCHES, "close_to_tray": True, "auto_mm": False,
                     "keyboard": False, "reel_keyboard": False, "utility_keyboard": True, "execute_keyboard": True,
                     "commentary_review": True}.items():
        if type(prefs.get(key)) is not bool:
            prefs[key] = new
    if not prefs["auto_mm"]:
        prefs.pop("auto_mm_steamid", None)
    try:
        labels = prefs["key_bindings"]
        prefs["key_bindings"] = normalize_bindings(labels) if labels else {}
    except ValueError:
        prefs["key_bindings"] = {}
    if type(prefs.get("agent_http_port")) is not int or not 1024 <= prefs["agent_http_port"] <= 65535:
        prefs["agent_http_port"] = AGENT_HTTP_PORT
    assistant_settings(prefs)
    if "music_library" in prefs:
        prefs["music_library"] = music_entries(prefs["music_library"])
    from ..record_profiles import saved
    prefs['record_profiles'] = saved(prefs)
    return prefs


def assistant_settings(prefs: dict) -> None:
    """Keep only chat settings that can be used: a known provider, model names and addresses
    that pass the same checks as when they were entered."""
    from ..assistant import providers
    if not isinstance(prefs.get("assistant_provider"), str) or prefs["assistant_provider"] not in providers.BY_ID:
        prefs["assistant_provider"] = ASSISTANT_DEFAULTS["assistant_provider"]
    for key, check in (("assistant_models", providers.check_model), ("assistant_urls", providers.check_url)):
        kept = {}
        saved = prefs.get(key)
        for provider, value in (saved.items() if isinstance(saved, dict) else ()):
            if provider in providers.BY_ID:
                try:
                    kept[provider] = check(value)
                except ValueError:
                    pass
        prefs[key] = kept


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
