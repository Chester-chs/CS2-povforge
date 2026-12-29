"""Recording backend: CS2 played through HLAE.

HLAE (Half-Life Advanced Effects, https://github.com/advancedfx/advancedfx,
MIT) is installed separately by the user. We launch CS2 through it, load our
director script (director.js) with HLAE's ``mirv_script_load``, and HLAE's
``mirv_streams`` renders each clip offline at a fixed frame rate.

The launch options and console settings follow what CS Demo Manager
(https://github.com/akiver/cs-demo-manager, MIT) does for CS2; no code is
copied from either project.

CS2 runs with -insecure (VAC off) for the session. Never join online servers
while it runs.
"""

from __future__ import annotations

import json
import hashlib
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from functools import cache
from pathlib import Path

from . import settings_guard, tools
from .fsutil import atomic_write_text
from .maps import parse_keyvalues
from .model import Plan, Segment

CFG_NAME = "povforge_job"
_MUX_VERSION = 2  # Preserve all video frames when the recorded WAV ends early.
_NATIVE_RADAR_VERSION = 2  # Earlier takes requested radar only before loading the demo.


@dataclass
class RecordSettings:
    width: int = 1920
    height: int = 1080
    fps: int = 60
    hlae_path: str = ""          # empty = look in the usual places
    cs2_path: str = ""           # cs2.exe; empty = find it through Steam
    window_mode: str = "windowed"  # windowed | fullscreen
    video_options: str = "-c:v libx264 -pix_fmt yuv420p -preset veryfast -crf 16"
    preroll_seconds: float = 2.0  # time spent at the clip start before recording
    spec_mode: str = ""           # optional spec_mode value, if a CS2 update needs it
    game_hud: str = "full"        # killfeed keeps the native radar and kill notices alongside a drawn HUD
    extra_setup: str = ""         # extra console commands, separated by ;
    timeout_factor: float = 3.0   # give up after this many times the video length (+10 min)
    player_hud: bool = False      # try cl_spec_stats 0 (on its own it doesn't replace the spectator card)
    # Recording the pro's own look (see pro_settings.py). width/height stay the
    # finished video size; the game window may differ (e.g. 4:3) and its frames
    # are then stretched or letterboxed to the video size.
    player_look: bool = False     # also use the player's own crosshair from the demo
    look_urls: dict = field(default_factory=dict)  # player-specific source override or "off"
    # steamid -> {game_width, game_height, fit, commands}; with "picture_only" no published
    # settings were found, only the window is known.
    looks: dict = field(default_factory=dict)
    game_width: int = 0           # 0 = same as width
    game_height: int = 0
    fit: str = "stretch"          # stretch | pad
    look_commands: list = field(default_factory=list)
    native_radar: bool = True     # Accepted in older TOML files; every new take includes CS2's radar.
    continuous_match: bool = False  # Opt in only for a newly planned whole match.

    def limit_output(self) -> None:
        from .media import bounded_size, bounded_fps
        self.native_radar = True
        self.width, self.height = bounded_size(self.width, self.height)
        self.fps = int(bounded_fps(self.fps))
        if self.game_width and self.game_height:
            self.game_width, self.game_height = bounded_size(self.game_width, self.game_height)
        else:
            self.game_width = self.game_height = 0
        if self.fit not in ("stretch", "pad"):
            self.fit = "stretch"


LOOK_COMMAND = re.compile(r"(?:[a-z][a-z0-9_]{2,48} -?\d{1,4}(?:\.\d{1,4})?"
                          r"|apply_crosshair_code CSGO(?:-[A-Za-z0-9]{5}){5}"
                          r"|cl_show_observer_crosshair [0-2])")
VICTIM_FLASH_OPACITY = 0.2


def game_size(s: RecordSettings) -> tuple[int, int]:
    """The CS2 window size for recording."""
    return (s.game_width, s.game_height) if s.game_width and s.game_height else (s.width, s.height)


def for_player(s: RecordSettings, steamid: str, crosshair_code: str = "") -> RecordSettings:
    """The settings for recording ``steamid``: their window size and look commands."""
    if not s.player_look and not s.looks:
        return s
    look = s.looks.get(str(steamid)) or {}
    commands = [str(c) for c in look.get("commands", []) if LOOK_COMMAND.fullmatch(str(c))][:80]
    if s.player_look:
        # The observed player's crosshair, and theirs also as our own in case
        # this CS2 build draws the viewer's crosshair in demos.
        commands.append("cl_show_observer_crosshair 2")
        if crosshair_code and LOOK_COMMAND.fullmatch(f"apply_crosshair_code {crosshair_code}"):
            commands.append(f"apply_crosshair_code {crosshair_code}")
    try:
        gw, gh = int(look.get("game_width") or 0), int(look.get("game_height") or 0)
    except (TypeError, ValueError):
        gw = gh = 0
    out = replace(s, looks={}, look_commands=commands, game_width=gw, game_height=gh,
                  fit=look.get("fit") if look.get("fit") in ("stretch", "pad") else "stretch")
    out.limit_output()
    return out


# --- finding things -------------------------------------------------------------

def _demo_prediction(demo: str | Path | None) -> int:
    if not demo:
        return 1
    from .demo import use_server_view
    return 0 if use_server_view(Path(demo)) else 1


def quality_key(settings: RecordSettings, *, placeholder: bool = False, match: Plan | None = None,
                demo: str | Path | None = None, exact: bool = False) -> dict:
    """Picture settings and capture method required to reuse this take."""
    key = {"width": settings.width, "height": settings.height, "fps": settings.fps}
    if placeholder:
        key["placeholder"] = True
    else:
        key["native_radar"] = _NATIVE_RADAR_VERSION
        # Keep existing caches for other demos. Never reuse a predicted arena
        # take (including one borrowed from a full match) for a server-view clip.
        if not _demo_prediction(match.demo_path if match else demo):
            key["demo_predict"] = 0
        if settings.extra_setup:
            key["extra_setup_hash"] = hashlib.sha256(settings.extra_setup.encode()).hexdigest()
        # The old GUI and CLI used different default encoders but stored the
        # same receipt. Preserve both for legacy reads. New writes always pin
        # the exact options, including the encoder, to distinguish later edits.
        if match is None:
            defaults = RecordSettings()
            custom = {name: getattr(settings, name) for name in (
                "game_hud", "player_hud", "video_options", "spec_mode", "preroll_seconds", "window_mode"
            ) if getattr(settings, name) != getattr(defaults, name)}
            gui = {"video_options": "-c:v libx264 -pix_fmt yuv420p -preset veryfast -crf 12"}
            if exact or (custom and custom != gui):
                key["capture_hash"] = hashlib.sha256(json.dumps(custom, sort_keys=True).encode()).hexdigest()
    if settings.game_width or settings.look_commands or settings.player_look:
        key["look"] = {"game": list(game_size(settings)), "fit": settings.fit,
                       "commands": list(settings.look_commands), "player_look": settings.player_look}
    if match is not None:
        # A continuous take has an independent camera schedule, even when its
        # first round, demo and player match an earlier single-round recording.
        # Planning may be followed by a separate CLI 'record' or 'compose'
        # invocation. In both cases the saved plan determines the mode.
        capture = asdict(settings)
        capture.pop("continuous_match")
        identity = [match.to_dict(), capture, _MUX_VERSION]
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode("utf-8"))
        digest.update(Path(__file__).with_name("director.js").read_bytes())
        key["continuous"] = digest.hexdigest()
    return key


def quality_matches(job: Path, settings: RecordSettings, *, placeholder: bool = False,
                    match: Plan | None = None, demo: str | Path | None = None,
                    isolated_shots: bool = False) -> bool:
    try:
        previous = json.loads((job / "record-quality.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    if not isinstance(previous, dict):
        return False
    legacy = "capture_hash" not in previous
    requested = quality_key(settings, placeholder=placeholder, match=match, demo=demo, exact=not legacy)
    if legacy and isolated_shots:
        # The independent shot receipts below already bind every RecordSettings
        # field, including the 2.75 s seek lead used by the landing camera.
        requested.pop("capture_hash", None)
    return previous == requested


def prepare_quality_cache(job: Path, settings: RecordSettings, *, placeholder: bool = False,
                          match: Plan | None = None, demo: str | Path | None = None,
                          isolated_shots: bool = False) -> None:
    """Keep analysis, but move incompatible takes aside before a new recording."""
    job.mkdir(parents=True, exist_ok=True)
    if not quality_matches(job, settings, placeholder=placeholder, match=match, demo=demo,
                           isolated_shots=isolated_shots):
        archive = job / "previous-quality" / str(time.time_ns())
        if job.resolve() not in archive.resolve().parents:
            raise ValueError("Recording archive path escapes the job folder")
        for name in ("clips", "raw", "shots", "parts", "overlays", "recorded.json",
                     "shot-cuts.json", "cs2_console.log", "record-quality.json"):
            source = job / name
            if source.exists():
                if source.resolve().parent != job.resolve():
                    raise ValueError("Recording cache path escapes the job folder")
                archive.mkdir(parents=True, exist_ok=True)
                source.replace(archive / name)
    metadata = job / "record-quality.json"
    current = quality_key(settings, placeholder=placeholder, match=match, demo=demo, exact=True)
    atomic_write_text(metadata, json.dumps(current))

def find_hlae(s: RecordSettings) -> Path:
    candidates = []
    if s.hlae_path:
        candidates.append(Path(s.hlae_path))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "hlae" / "HLAE.exe")
    on_path = shutil.which("HLAE")
    if on_path:
        candidates.append(Path(on_path))
    local = os.environ.get("LOCALAPPDATA", "")
    candidates += [
        tools.hlae_exe(),                      # downloaded by `povforge setup` / the app
        Path("C:/Tools/hlae/HLAE.exe"),
        Path("C:/hlae/HLAE.exe"),
        Path(local) / "HLAE" / "HLAE.exe" if local else None,
        Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "HLAE" / "HLAE.exe",
    ]
    for c in candidates:
        if c is not None and c.is_file() and tools.compatible_hlae(c):
            return c
    raise RuntimeError(
        "HLAE 2.193.2 or newer is required. Download the recording add-on in Setup or run `povforge setup`."
    )


def _steam_dir() -> Path | None:
    if sys.platform != "win32":
        return None
    import winreg
    # Steam can register its installation under HKLM even when the current
    # desktop context cannot read its per-user SteamPath.
    for hive, name, view in (
        (winreg.HKEY_CURRENT_USER, "SteamPath", 0),
        (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_32KEY),
        (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_64KEY),
    ):
        try:
            with winreg.OpenKey(hive, r"Software\Valve\Steam", 0, winreg.KEY_READ | view) as key:
                value = winreg.QueryValueEx(key, name)[0]
            if isinstance(value, str) and value:
                root = Path(value)
                if root.is_absolute() and (root / "Steam.exe").is_file() and (root / "userdata").is_dir():
                    return root
        except OSError:
            continue
    return None


def steam_libraries(steam_dir: Path) -> list[Path]:
    vdf = steam_dir / "steamapps" / "libraryfolders.vdf"
    libs = [steam_dir]
    if vdf.is_file():
        kv = parse_keyvalues(vdf.read_text(encoding="utf-8", errors="replace"))
        root = kv.get("libraryfolders", kv)
        for entry in root.values():
            if isinstance(entry, dict) and "path" in entry:
                libs.append(Path(entry["path"].replace("\\\\", "\\")))
    return libs


def find_cs2(s: RecordSettings) -> Path:
    if s.cs2_path:
        p = Path(s.cs2_path)
        if p.is_file():
            return p
        raise RuntimeError(f"cs2_path does not exist: {p}")
    rel = Path("steamapps/common/Counter-Strike Global Offensive/game/bin/win64/cs2.exe")
    steam = _steam_dir()
    libs = steam_libraries(steam) if steam else []
    for drive in "CDEFG":
        libs += [Path(f"{drive}:/SteamLibrary"), Path(f"{drive}:/Steam"),
                 Path(f"{drive}:/Program Files (x86)/Steam")]
    for lib in libs:
        exe = lib / rel
        if exe.is_file():
            return exe
    raise RuntimeError("CS2 not found. Set [record] cs2_path in povforge.toml to your cs2.exe.")


def csgo_dir(cs2_exe: Path) -> Path:
    """.../game/bin/win64/cs2.exe -> .../game/csgo"""
    return cs2_exe.parents[2] / "csgo"


PROCESS_TOOL_TIMEOUT = 15      # seconds for tasklist / taskkill


def _force_close_cs2() -> None:
    """Ask Windows to end CS2. The callers check afterwards whether it really closed,
    so a taskkill that hangs or cannot start is not an error here."""
    try:
        subprocess.run(["taskkill", "/im", "cs2.exe", "/f"], capture_output=True, timeout=PROCESS_TOOL_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError):
        pass


def running_processes() -> set[str]:
    """Lower-case names of running programs. Uses the Windows API directly, so no
    console window flashes up (the app checks this every few seconds)."""
    if sys.platform != "win32":
        return set()
    try:
        return _process_names_win32()
    except Exception:
        # A stuck tasklist raises after the timeout instead of hanging the caller; "nothing is
        # running" must never be guessed, because settings are restored only once CS2 has closed.
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                             errors="replace", timeout=PROCESS_TOOL_TIMEOUT,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return {line.split('","')[0].strip('"').lower() for line in out.splitlines() if line}


def _process_names_win32() -> set[str]:
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snap in (None, wintypes.HANDLE(-1).value):
        raise OSError("process snapshot failed")
    names = set()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            names.add(entry.szExeFile.lower())
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    if not names:
        raise OSError("no processes listed")
    return names


ANTI_CHEAT = {"faceit.exe": "FACEIT", "faceitclient.exe": "FACEIT", "faceitservice.exe": "FACEIT AC",
              "5eclient.exe": "5E", "perfectworldarena.exe": "完美世界"}


# --- job files ------------------------------------------------------------------

def clip_id(seg: Segment) -> str:
    return f"r{seg.round_number:02d}"


def _capture_hud(s: RecordSettings) -> list[str]:
    return ["cl_drawhud 1", f"cl_draw_only_deathnotices {int(s.game_hud == 'killfeed')}",
            "cl_drawhud_force_radar 1"]


def setup_commands(s: RecordSettings, *, demo: str | Path | None = None) -> list[str]:
    s.limit_output()
    cmds = [
        "sv_cheats 1",
        "demo_timescale 1",
        "demo_ui_mode 0",                       # no demo playback bar
        "spec_show_xray 0",
        "mp_display_kill_assists 1",
        f"cl_demo_predict {_demo_prediction(demo)}",
        "r_show_build_info 0",
        "cl_trueview_show_status 0",
        # Experimental: hides the demo spectator card only together with a
        # Panorama mod, so it's off by default and the card stays.
        *(["cl_spec_stats 0"] if s.player_hud else []),
        "cl_spec_show_bindings 0",
        "cl_hud_telemetry_frametime_show 0",
        "cl_hud_telemetry_net_misdelivery_show 0",
        "cl_hud_telemetry_ping_show 0",
        "cl_hud_telemetry_serverrecvmargin_graph_show 0",
        "mirv_streams record screen enabled 1",
        f'mirv_streams settings add ffmpeg povforge "{s.video_options} {{QUOTE}}{{AFX_STREAM_PATH}}\\\\video.mp4{{QUOTE}}"',
        "mirv_streams record screen settings povforge",
        f"mirv_streams record fps {s.fps}",
        "mirv_streams record startMovieWav 1",
    ]
    cmds += [c.strip() for c in s.extra_setup.split(";") if c.strip()]
    cmds += [c for c in s.look_commands if LOOK_COMMAND.fullmatch(c)]
    return cmds + _capture_hud(s)


def _validated_shots(extra_shots: list[dict] | None) -> list[dict]:
    """Keep shot names within their job folder and validate director input."""
    shots, seen = [], set()
    for item in extra_shots or []:
        cid = str(item.get("id", ""))
        if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", cid)
                or re.fullmatch(r"r\d+", cid, re.I)
                or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", cid, re.I)
                or cid.lower() in seen):
            raise ValueError(f"Invalid or duplicate camera shot ID: {cid!r}")
        start, end = item.get("start"), item.get("end")
        if type(start) is not int or type(end) is not int or not 0 <= start < end:
            raise ValueError(f"Invalid camera shot range: {cid}")
        cam, steamid = item.get("cam", "pov"), str(item.get("steamid", ""))
        if cam not in ("pov", "landing") or not re.fullmatch(r"[0-9]{1,20}", steamid):
            raise ValueError(f"Invalid camera or player for shot: {cid}")
        shot = {"id": cid, "start": start, "end": end, "steamid": steamid, "cam": cam}
        if cam == "landing":
            # A numeric, fixed observer pose. Never accept a command, filename
            # or free-form script through the shot description.
            view = item.get("view")
            if (not isinstance(view, dict) or set(view) != {"x", "y", "z", "rX", "rY", "rZ", "fov"}
                    or any(type(v) not in (int, float) or not -32768 <= v <= 32768 for v in view.values())
                    or not -89 <= view["rX"] <= 89 or not -180 <= view["rY"] <= 180
                    or view["rZ"] != 0 or not 30 <= view["fov"] <= 120
                    or any(k in item for k in ("focus", "resultFrom", "death"))):
                raise ValueError(f"Invalid landing camera pose: {cid}")
            shot["view"] = view.copy()
        elif "view" in item:
            raise ValueError(f"Unexpected camera pose: {cid}")
        if "focus" in item:
            focus = item["focus"]
            if type(focus) not in (int, float) or not math.isfinite(focus) or focus < 0:
                raise ValueError(f"Invalid camera focus tick: {cid}")
            shot["focus"] = focus
        if "death" in item:
            # The victim dies inside the shot; past it the director lets CS2's own
            # death view play and may stop early when the camera leaves the victim.
            death = item["death"]
            if type(death) is not int or not start < death <= end:
                raise ValueError(f"Invalid camera death tick: {cid}")
            shot["death"] = death
        if "resultFrom" in item:
            # Once both teams' last observable pawns are gone, allow the
            # native observer to show the actual round result and MVP banner.
            result = item["resultFrom"]
            if type(result) is not int or not start < result < end or "death" in item:
                raise ValueError(f"Invalid camera result tick: {cid}")
            shot["resultFrom"] = result
        if item.get("player"):
            shot["player"] = str(item["player"])
        shots.append(shot)
        seen.add(cid.lower())
    if any(x["cam"] == "landing" for x in shots) and not all(x["cam"] == "landing" for x in shots):
        raise ValueError("Landing cameras require a separate replay session.")
    return shots


def _director_file(shots: list[dict]) -> Path:
    fixed = any(s.get("cam") == "landing" for s in shots)
    return Path(__file__).with_name("landing_director.js" if fixed else "director.js")


def build_job(plan: Plan, segments: list[Segment], raw_dir: Path, s: RecordSettings,
              *, extra_shots: list[dict] | None = None) -> dict:
    s.limit_output()
    fwd = lambda p: str(Path(p).resolve()).replace("\\", "/")  # noqa: E731
    shots = _validated_shots(extra_shots)
    if segments and any(shot["cam"] == "landing" for shot in shots):
        raise ValueError("Landing cameras require a separate replay session.")
    setup = setup_commands(s, demo=plan.demo_path)
    if not segments and shots and all("death" in shot for shot in shots):
        setup.append(f"r_spectator_flashbang_opacity {VICTIM_FLASH_OPACITY:g}")
    clips = [{"id": clip_id(sg), "start": sg.start_tick, "end": sg.end_tick} for sg in segments]
    if segments and plan.continuous_rounds:
        if segments != plan.segments or len(clips) != 1:
            raise ValueError("The whole match must be recorded as a single take.")
        clips[0]["rounds"] = [asdict(r) for r in plan.continuous_rounds]
        clips[0]["startTolerance"] = math.ceil(2 * plan.tickrate / s.fps)
    return {
        "player": plan.player.name,
        "steamid": plan.player.steamid,
        "demo": fwd(plan.demo_path),
        "outDir": fwd(raw_dir),
        "tickrate": plan.tickrate,
        "clips": clips + shots,
        "prerollTicks": int(round((max(1, s.preroll_seconds) if plan.continuous_rounds
                                    else s.preroll_seconds) * plan.tickrate)),
        "specMode": s.spec_mode,
        "setup": setup,
        "captureHud": _capture_hud(s),
        "frameStage": 12,          # FRAME_RENDER_PASS in CS2 (HLAE docs)
        "bootFrames": 300,
        "loadTimeoutFrames": 20000,
        "seekRetryFrames": 900,
        "finishFrames": 180,
        "quitWhenDone": True,
    }


def demo_crosshair(demo_path: str, steamid: str) -> str:
    """The crosshair share code the player used in this demo ('' if unknown)."""
    try:
        from .demo import player_crosshair
        return player_crosshair(demo_path, steamid)
    except Exception:
        return ""


def write_director(job: dict, path: Path) -> Path:
    template = _director_file(job.get("clips", [])).read_text(encoding="utf-8")
    path.write_text(template.replace("__POVFORGE_JOB__", json.dumps(job, ensure_ascii=False)),
                    encoding="utf-8")
    return path


@contextmanager
def _loader_script(director: Path, csgo: Path, hlae: Path):
    """Keep the script argument ASCII even when the job and player names are not.

    HLAE constructs a Windows filesystem path from the narrow console argument
    before loading the UTF-8 script. Invalid byte sequences can terminate CS2.
    Only the script needs staging. All paths inside the job stay unchanged.
    """
    original = director.resolve().as_posix()
    if original.isascii():
        yield original
        return

    # A Windows profile (and therefore TEMP) can itself contain non-ASCII
    # characters. HLAE also accepts paths relative to its snippets directory.
    snippets = hlae.parent / "resources" / "AfxHookSource2" / "snippets"
    for parent in (Path(tempfile.gettempdir()), csgo / "cfg", snippets):
        relative = parent == snippets
        if not relative and not parent.resolve().as_posix().isascii():
            continue
        try:
            scratch = tempfile.TemporaryDirectory(prefix="povforge-", dir=parent, ignore_cleanup_errors=True)
        except OSError:
            continue
        with scratch as folder:
            script = Path(folder) / "director.js"
            shutil.copyfile(director, script)
            yield (script.relative_to(parent) if relative else script.resolve()).as_posix()
        return
    raise RuntimeError("无法为 HLAE 创建临时脚本，请检查临时目录的写入权限。"
                       " Could not stage the HLAE script. Check temporary folder permissions.")


def ensure_ffmpeg_ini(hlae: Path, ffmpeg: str) -> None:
    """Tell HLAE where FFmpeg is (HLAE reads ffmpeg\\ffmpeg.ini next to HLAE.exe)."""
    if (hlae.parent / "ffmpeg" / "bin" / "ffmpeg.exe").is_file():
        return
    exe = tools.find_ffmpeg(ffmpeg)
    if not exe:
        raise RuntimeError("FFmpeg not found. Run `povforge setup` to download it.")
    ini = hlae.parent / "ffmpeg" / "ffmpeg.ini"
    ini.parent.mkdir(exist_ok=True)
    ini.write_text(f"[Ffmpeg]\nPath={Path(exe).resolve()}\n", encoding="utf-8")


@dataclass(frozen=True)
class MovieSession:
    """A single native take with its own local CS2 settings and uninterrupted demo history."""
    folder: Path
    pickups: tuple[int, ...]
    video: dict
    speed: int = 16
    refresh_tick: int | None = None  # DEM-confirmed stable weapon before START


def launch_command(hlae: Path, cs2: Path, s: RecordSettings, *, movie_dir: Path | None = None) -> list[str]:
    game_args = ["-insecure", "-novid", "-condebug", "-console", "-afxDisableSteamStorage"]
    if s.window_mode == "fullscreen":
        game_args += ["-fullscreen"]
    else:
        game_args += ["-sw"]
    width, height = game_size(s)
    game_args += ["-width", str(width), "-height", str(height), "+exec", CFG_NAME]
    if movie_dir:
        game_args.append("-noborder")
    return [
        str(hlae), "-noGui", "-autoStart", "-noConfig", "-afxDisableSteamStorage",
        *(["-addEnv", f"USRLOCALCSGO={movie_dir.resolve()}"] if movie_dir else []),
        "-customLoader",
        "-hookDllPath", str(hlae.parent / "x64" / "AfxHookSource2.dll"),
        "-programPath", str(cs2),
        "-cmdLine", " ".join(game_args),
    ]


# --- results --------------------------------------------------------------------

_LOG = re.compile(r"\[povforge\] (START|END) ([A-Za-z][A-Za-z0-9_-]*) tick=([\d.]+)(?: why=(\w+))?")


def read_console_log(log: Path) -> dict[str, dict[str, float]]:
    """{'r03': {'START': 18376.4, 'END': 22054.0}, ...} from CS2's console.log."""
    out: dict[str, dict[str, float]] = {}
    if not log.exists():
        return out
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _LOG.search(line)
        if m:
            event, cid, tick, reason = m.groups()
            if event == "START":
                out[cid] = {"START": float(tick)}
            elif reason in {"end_tick", "demo_end", "after_death"}:
                out.setdefault(cid, {})["END"] = float(tick)
    return out


def _logged_start(seg: Segment, events: dict) -> float | None:
    ev = events.get(clip_id(seg), {})
    start, end = ev.get("START"), ev.get("END")
    if (_valid_tick(start) and _valid_tick(end)
            and seg.start_tick - 1 < start < seg.end_tick and end >= seg.end_tick):
        return start
    return None


def cached_round_start(job: Path, seg: Segment, starts: dict) -> float | None:
    """A borrowed take needs the same clock for cuts, markers and overlays."""
    cid = clip_id(seg)
    start = starts.get(cid)
    if _valid_tick(start) and seg.start_tick - 1 < start < seg.end_tick:
        return start
    receipt = job / "recorded.json"
    if not receipt.exists():
        return seg.start_tick  # Older jobs never recorded an offset.
    start = _logged_start(seg, read_console_log(job / "cs2_console.log"))
    if start is not None:
        # Later renderers read the receipt again, independently of the cut.
        starts[cid] = start
        atomic_write_text(receipt, json.dumps(starts, indent=2))
    return start


def latest_take(raw_dir: Path, cid: str) -> Path | None:
    takes = sorted((raw_dir / cid).glob("take*"))
    for take in reversed(takes):
        videos = [v for v in take.rglob("video.*") if v.stat().st_size > 0]
        if videos:
            return take
    return None


def fit_filter(src: tuple[int, int], size: tuple[int, int], fit: str) -> str | None:
    """Filter turning a take of the game window into the video size ('' = none needed)."""
    if tuple(src) == tuple(size):
        return None
    w, h = size
    if fit == "pad":
        return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    return f"scale={w}:{h}:flags=lanczos,setsar=1"     # stretched, as on the player's screen


def mux_take(take: Path, out: Path, ffmpeg: str, s: RecordSettings | None = None) -> None:
    video = next(v for v in take.rglob("video.*") if v.stat().st_size > 0)
    audio = next(iter(take.rglob("audio.wav")), None)
    tmp = out.with_name(out.stem + ".tmp.mp4")
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(video)]
    if audio is not None and audio.stat().st_size > 44:
        from .media import probe

        # HLAE can stop its WAV before its video; pad silence instead of cutting video frames.
        info = probe(video, ffmpeg)
        duration = max(info.duration, info.frames / info.fps if info.fps > 0 else 0)
        samples = math.ceil(duration * 48000)
        cmd += ["-i", str(audio), "-map", "0:v", "-map", "1:a",
                "-af", f"aresample=48000,apad,atrim=end_sample={samples}",
                # A millisecond MP4 edit list can round the padded WAV back below
                # the final video timestamp. Keep one tick per audio sample.
                "-movie_timescale", "48000", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-shortest"]
    vf = None
    if s is not None and game_size(s) != (s.width, s.height):
        from .media import probe
        info = probe(video, ffmpeg)
        vf = fit_filter((info.width, info.height), (s.width, s.height), s.fit)
    if vf:
        cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p"]
    else:
        cmd += ["-c:v", "copy"]
    cmd += [str(tmp)]
    subprocess.run(cmd, check=True)
    tmp.replace(out)


# --- the whole recording step ---------------------------------------------------

def _log(msg: str) -> None:
    print(msg, flush=True)


def _put_settings_back(finished: bool, *, saved_log: Path | None = None) -> None:
    """Restore the player's CS2 settings once CS2 is closed. If recording was
    interrupted, the recording CS2 is closed at once (forced, so it doesn't
    save anything) before restoring."""
    if not finished and "cs2.exe" in running_processes():
        _force_close_cs2()
    for _ in range(60):  # CS2 writes its settings while closing
        if "cs2.exe" not in running_processes():
            break
        time.sleep(2)
    if "cs2.exe" in running_processes():
        raise RuntimeError("CS2 is still open, so your settings could not be put back yet. "
                           "The backup is kept. Close CS2, then run: povforge restore-settings")
    time.sleep(2)
    try:
        if saved_log is not None:
            settings_guard.save_console_log(saved_log)
    finally:
        # A failed log export must not strand the player's settings.
        try:
            changed = settings_guard.restore()
        except Exception as e:
            raise RuntimeError(f"Could not restore your CS2 settings ({e}). The backup is kept. "
                               "Run: povforge restore-settings") from e
        if settings_guard.pending():
            raise RuntimeError("Your CS2 settings could not be fully restored. The backup is kept. "
                               "Run: povforge restore-settings")
        _log(f"Your CS2 settings are back as before ({changed} file(s) put back).")


def _check_recording_processes() -> None:
    if sys.platform != "win32":
        raise RuntimeError("Recording needs Windows with CS2 installed. "
                           "Use --placeholder to test everything else.")
    procs = running_processes()
    if "cs2.exe" in procs:
        raise RuntimeError("CS2 is already running. Close it first.")
    running = sorted({name for exe, name in ANTI_CHEAT.items() if exe in procs})
    if running:
        raise RuntimeError(
            f"{', '.join(running)} is running. Its anti-cheat stops CS2 from starting through HLAE "
            "(CS2 closes after a few seconds). Quit it completely (tray icon -> Exit), then run again.")


def check_match_length(plan: Plan, info, start: float, fps: float, intro: float = 0.0) -> None:
    """Check the video frames as well as the container (audio can outlast video)."""
    seg = plan.segments[0]
    if not seg.start_tick <= start <= seg.start_tick + math.ceil(2 * plan.tickrate / fps):
        raise ValueError("Continuous recording missed the first round start.")
    expected = intro + (seg.end_tick - start) / plan.tickrate
    tolerance = max(0.1, 2 / fps)
    if (not math.isfinite(info.duration) or info.duration + tolerance < expected
            or not math.isfinite(info.fps) or info.fps <= 0
            or info.frames / info.fps + tolerance < expected):
        raise ValueError("Continuous recording does not cover the entire match.")


def check_match_clip(job: Path, plan: Plan, path: Path, ffmpeg: str, fps: float) -> None:
    """A cached filename alone cannot establish that the camera reached the last tick."""
    from .media import probe
    seg = plan.segments[0]
    cid = clip_id(seg)
    log = job / "cs2_console.log"
    events = read_console_log(log).get(cid, {})
    start = events.get("START")
    if (start is None or actual_starts(job).get(cid) != start or events.get("END", -1) < seg.end_tick
            or not re.search(rf"\[povforge\] END {re.escape(cid)} tick=[\d.]+ why=end_tick\b",
                             log.read_text(encoding="utf-8", errors="replace"))):
        raise ValueError("Missing confirmed match start or end.")
    check_match_length(plan, probe(path, ffmpeg), start, fps)


def time_limit(seconds: float, s: RecordSettings) -> float:
    """After how long a recording counts as stuck. CS2 renders frame by frame, so a larger
    picture or a higher frame rate needs longer than 1080p at 60 FPS."""
    width, height = game_size(s)
    return seconds * s.timeout_factor * max(1, width * height * s.fps / (1920 * 1080 * 60)) + 600


def record(plan: Plan, job_dir: Path, s: RecordSettings, ffmpeg: str = "ffmpeg",
           *, extra_shots: list[dict] | None = None, shots_only: bool = False,
           movie: MovieSession | None = None) -> list[Path]:
    """Record missing clips and camera shots.

    Normally returns the ordinary clip paths. With ``shots_only`` it returns
    the requested shots, in input order, and leaves ordinary clips untouched.
    """
    s.limit_output()
    shots = _validated_shots(extra_shots)
    if any(v["cam"] == "landing" for v in shots) and (not shots_only or movie is not None):
        raise ValueError("Landing cameras require a separate replay session.")
    if movie is not None and (not shots_only or len(shots) != 1 or movie.speed not in (1, 16)
                              or movie.folder.resolve() != job_dir.resolve() / "movie-config"
                              or (movie.refresh_tick is not None and
                                  (type(movie.refresh_tick) is not int or not 0 <= movie.refresh_tick < shots[0]["start"]))
                              or any(type(t) is not int or not 0 <= t <= shots[0]["start"] for t in movie.pickups)):
        raise ValueError("A movie session needs one isolated POV and its earlier pickup ticks.")
    victims = [shot for shot in shots if "death" in shot]
    if victims and ((not shots_only and plan.segments) or len(victims) != len(shots)):
        # CS2 applies spectator flash opacity to the whole session. Finish the main
        # angles with their own settings, then start the separate opponent pass.
        other = [shot for shot in shots if "death" not in shot]
        primary = record(plan, job_dir, s, ffmpeg, extra_shots=other, shots_only=shots_only)
        replays = record(plan, job_dir, s, ffmpeg, extra_shots=victims, shots_only=True)
        if not shots_only:
            return primary
        by_id = {path.stem: path for path in primary + replays}
        return [by_id[shot["id"]] for shot in shots]
    if movie is None and (s.player_look or s.looks):
        code = demo_crosshair(plan.demo_path, plan.player.steamid) if s.player_look else ""
        s = for_player(s, plan.player.steamid, code)
    isolated = shots_only and not plan.segments and not any((job_dir / "clips").glob("clip_*.mp4"))
    prepare_quality_cache(job_dir, s, match=plan if plan.continuous_rounds else None,
                          demo=plan.demo_path, isolated_shots=isolated)
    clips_dir = job_dir / "clips"
    raw_dir = job_dir / "raw"
    clips_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    clips = [clips_dir / f"clip_{i:03d}.mp4" for i in range(len(plan.segments))]
    shot_paths = [job_dir / "shots" / f"{item['id']}.mp4" for item in shots]
    starts_file = job_dir / "recorded.json"
    starts = actual_starts(job_dir)
    if not plan.continuous_rounds and not starts_file.exists():
        # Adding a round or a camera writes this legacy job's first receipt.
        # Keep the original clock for each take that is already present.
        starts.update({clip_id(seg): seg.start_tick for seg, out in zip(plan.segments, clips) if out.is_file()})
    manifest_file = job_dir / "shots" / "manifest.json"
    if shots:
        manifest = _cache_mapping(manifest_file)
        manifest_file.parent.mkdir(parents=True, exist_ok=True)
        demo = Path(plan.demo_path)
        stat = demo.stat()
        capture_settings = asdict(s)
        capture_settings.pop("continuous_match")  # never changes an isolated camera shot
        driver = _director_file(shots).read_bytes()
        if any(item["cam"] == "landing" for item in shots):
            from .execute_landings import cache_program
            driver = cache_program(driver)
        identity = {"demo": str(demo.resolve()), "size": stat.st_size, "mtime": stat.st_mtime_ns,
                    "tickrate": plan.tickrate, "settings": capture_settings, "mux_version": _MUX_VERSION,
                    "director": hashlib.sha256(driver).hexdigest()}
        if movie:
            identity["movie"] = {"video": movie.video, "pickups": movie.pickups, "speed": movie.speed,
                                 "refreshTick": movie.refresh_tick}
        for item, out in zip(shots, shot_paths):
            cid = item["id"]
            # The co-op director label is diagnostic. Older cached co-op shots
            # named the same SteamID only; their footage remains interchangeable.
            capture = {k: v for k, v in item.items() if k != "player"} if cid.startswith("coop_") else item
            if "death" in item:
                capture = {**capture, "spectatorFlashOpacity": VICTIM_FLASH_OPACITY}
            signature = hashlib.sha256(json.dumps([identity, capture], sort_keys=True).encode("utf-8")).hexdigest()
            cached = manifest.get(cid, {})
            if not isinstance(cached, dict):
                cached = {}
            # Persist where a dead victim's native POV really stopped. A cached
            # take with an unknown stop could show the next observer instead.
            stop = cached.get("stop")
            needs_stop = movie is not None or "death" in item or item["cam"] == "landing"
            valid_stop = not needs_stop or (isinstance(stop, dict) and
                        _valid_tick(stop.get("tick")) and
                        (stop.get("reason") == "end_tick" or
                         (stop.get("reason") == "after_death" and "death" in item and stop["tick"] >= item["death"])))
            if (cached.get("signature") != signature or cached.get("complete") is not True
                    or not valid_stop or not out.is_file() or out.stat().st_size == 0
                    or cid not in starts or not item["start"] - 1 < starts[cid] < item["end"]):
                out.unlink(missing_ok=True)
                # IDs are validated; also resolve the final target before recursive removal.
                raw_shot = (raw_dir / cid).resolve()
                if raw_shot.parent != raw_dir.resolve():
                    raise ValueError("Camera raw path escapes the job folder")
                if raw_shot.exists():
                    shutil.rmtree(raw_shot)
                starts.pop(cid, None)
                manifest[cid] = {"signature": signature, "complete": False}
        atomic_write_text(manifest_file, json.dumps(manifest, indent=2))

    @cache
    def main_deaths() -> dict[str, int]:
        # Older jobs rebuild this index from the demo. Reusing a complete clip
        # or collecting a normal end_tick take does not require the index.
        if plan.continuous_rounds:
            return {}  # deaths change the camera policy; they never end the take
        from .pipeline import victim_rounds
        rounds = victim_rounds(job_dir, plan)
        deaths = {}
        for seg in plan.segments:
            tick = rounds.get(str(seg.round_number), {}).get("deaths", {}).get(plan.player.steamid)
            if type(tick) is int and seg.start_tick <= tick <= seg.end_tick:
                deaths[clip_id(seg)] = tick
        return deaths

    def collect() -> None:
        saved_console = job_dir / "cs2_console.log"
        console_text = saved_console.read_text(encoding="utf-8", errors="replace") if saved_console.exists() else ""
        events = read_console_log(saved_console)
        failed = set(re.findall(
            r"\[povforge\] END ([A-Za-z][A-Za-z0-9_-]*) tick=[\d.]+ why=(?:camera_error|error)\b",
            console_text,
        ))
        for cid in failed:
            # The next session replaces the console log. Remove failed material now
            # so a later empty retry cannot make an old partial take appear valid.
            failed_raw = (raw_dir / cid).resolve()
            if failed_raw.parent != raw_dir.resolve():
                raise ValueError("Failed recording path escapes the job folder")
            if failed_raw.exists():
                shutil.rmtree(failed_raw)
            starts.pop(cid, None)
        if failed:
            atomic_write_text(starts_file, json.dumps(starts, indent=2))
        for seg, out in ([] if shots_only else zip(plan.segments, clips)):
            cid = clip_id(seg)
            if (not plan.continuous_rounds and out.is_file() and starts_file.exists()
                    and not seg.start_tick - 1 < starts.get(cid, -1) < seg.end_tick):
                # A damaged clock must not shift the round's index, overlays or
                # captions to the planned seek. Only trust a complete matching log.
                start = _logged_start(seg, events)
                if cid not in failed and start is not None:
                    starts[cid] = start
                    atomic_write_text(starts_file, json.dumps(starts, indent=2))
                else:
                    out.replace(out.with_suffix(f".incomplete-{time.time_ns()}.mp4"))
                    _log(f"Unverified recording clock for {cid}; preserving the clip and recording it again.")
            if plan.continuous_rounds and out.exists():
                try:
                    check_match_clip(job_dir, plan, out, ffmpeg, s.fps)
                except (ValueError, KeyError, IndexError, RuntimeError, subprocess.SubprocessError) as e:
                    out.replace(out.with_suffix(f".incomplete-{time.time_ns()}.mp4"))
                    _log(f"Ignored incomplete continuous take ({e}).")
            if cid in failed:
                continue  # never turn a failed camera take into a resumable ordinary clip
            take = latest_take(raw_dir, cid)
            if take is not None and not out.exists():
                ev = events.get(cid, {})
                completed = re.search(
                    rf"\[povforge\] END {re.escape(cid)} tick=[\d.]+ why=(end_tick|demo_end|after_death)\b",
                    console_text,
                )
                start, end = ev.get("START"), ev.get("END")
                after_death = completed is not None and completed[1] == "after_death"
                # If an old job's demo/index is temporarily unavailable, keep
                # its raw take. Only a verified mismatch invalidates footage.
                required_end = main_deaths().get(cid) if after_death else seg.end_tick
                try:
                    from .media import probe
                    if required_end is None or (after_death and start is not None and start > required_end):
                        raise ValueError("no matching player death in the recorded interval")
                    if (not completed or start is None or end is None
                            or not seg.start_tick - 1 < start < seg.end_tick or end < required_end):
                        raise ValueError("no complete START/END for the planned interval")
                    video = next(v for v in take.rglob("video.*") if v.stat().st_size > 0)
                    info = probe(video, ffmpeg)
                    if plan.continuous_rounds:
                        if completed[1] != "end_tick":
                            raise ValueError("Continuous recording stopped before a confirmed match end.")
                        check_match_length(plan, info, start, s.fps)
                    expected = (end - start) / plan.tickrate
                    tolerance = max(0.1, 2 / s.fps)
                    if (info.width <= 0 or info.height <= 0 or info.frames <= 0
                            or not math.isfinite(info.duration) or info.duration <= 0
                            or info.duration + tolerance < expected):
                        raise ValueError("video does not cover the completed recording")
                except (ValueError, KeyError, IndexError, StopIteration, RuntimeError,
                        subprocess.SubprocessError) as e:
                    # A forced stop can leave a nonempty but unfinalized MP4.
                    # Remove only this failed take so retry can record it again.
                    bad_raw = (raw_dir / cid).resolve()
                    if bad_raw.parent != raw_dir.resolve():
                        raise ValueError("Interrupted recording path escapes the job folder") from e
                    out.unlink(missing_ok=True)
                    out.with_name(out.stem + ".tmp.mp4").unlink(missing_ok=True)
                    shutil.rmtree(bad_raw)
                    starts.pop(cid, None)
                    atomic_write_text(starts_file, json.dumps(starts, indent=2))
                    _log(f"Discarded incomplete recording {cid}; it will be recorded again ({e}).")
                else:
                    # Valid footage must survive output errors (disk full, permissions,
                    # encoder failure). Let the caller report them and preserve the take.
                    mux_take(take, out, ffmpeg, s)
                    starts[cid] = start
                    atomic_write_text(starts_file, json.dumps(starts, indent=2))
                    if plan.continuous_rounds:
                        check_match_clip(job_dir, plan, out, ffmpeg, s.fps)
            if out.exists():
                # the clip holds the same picture: the raw take is no longer needed
                shutil.rmtree(raw_dir / clip_id(seg), ignore_errors=True)

    collect()
    todo = [] if shots_only else [seg for seg, out in zip(plan.segments, clips) if not out.exists()]
    shot_todo = [item for item, out in zip(shots, shot_paths) if not out.exists()]
    result = shot_paths if shots_only else clips
    if not todo and not shot_todo:
        return result

    # A job planned before its old demo was converted still names the original:
    # CS2 loads the converted copy (same ticks), or the user is told to convert.
    from .demo_upgrade import check_playable
    playable_demo = check_playable(plan.demo_path)
    _check_recording_processes()
    hlae, cs2 = find_hlae(s), find_cs2(s)

    csgo = csgo_dir(cs2)
    cfg = csgo / "cfg" / f"{CFG_NAME}.cfg"
    console_log = csgo / "console.log"
    saved_log = job_dir / "cs2_console.log"
    # Back up the player's CS2 settings before anything else touches them.
    steam = _steam_dir()
    if steam is None or not settings_guard.settings_folders(steam, None):
        raise RuntimeError("Cannot identify the Steam account settings to back up. "
                           "Open Steam, sign in and retry the recording.")
    n = settings_guard.backup(steam, csgo)
    _log(f"Backed up your CS2 settings ({n} files); they are put back after recording.")
    finished = False
    log_reset = False
    try:
        ensure_ffmpeg_ini(hlae, ffmpeg)
        spec = build_job(plan, todo, raw_dir, s, extra_shots=shot_todo)
        # Converted event fields can have inconsistent lengths. Only playdemo
        # needs the converted file, including when rebuilding an old death index.
        spec["demo"] = Path(playable_demo).resolve().as_posix()
        for clip in spec["clips"][:len(todo)]:
            death = main_deaths().get(clip["id"])
            if death is not None:
                clip["death"] = death
        if movie:
            spec["linearWarmup"] = {"pickups": movie.pickups, "speed": movie.speed,
                                    "tailTicks": max(1, round(.35 * plan.tickrate)), "refreshTick": movie.refresh_tick}
        director = write_director(spec, job_dir / "director.js")
        with _loader_script(director, csgo, hlae) as script:
            settings_guard.install_job_cfg(cfg, script)
            settings_guard.prepare_console_log()
            saved_log.unlink(missing_ok=True)
            seconds = (sum(sg.duration_seconds(plan.tickrate) for sg in todo)
                       + sum((item["end"] - item["start"]) / plan.tickrate for item in shot_todo))
            count = len(todo) + len(shot_todo)
            limit = time_limit(seconds, s)
            if movie:
                # Natural playback from the start of a long demo and real-time
                # equipment pickups can take much longer than the recorded clip.
                warmup_seconds = shot_todo[0]["start"] / plan.tickrate / movie.speed + 10 * len(movie.pickups)
                limit += warmup_seconds * s.timeout_factor
            _log(f"Starting CS2 through HLAE to record {count} clips (~{seconds / 60:.1f} min of video). "
                 "Don't use the PC for games meanwhile; CS2 will close by itself when done.")
            # HLAE starts CS2 and normally exits right away; don't wait on it.
            command = launch_command(hlae, cs2, s, movie_dir=movie.folder) if movie else launch_command(hlae, cs2, s)
            subprocess.Popen(command,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            log_reset = True
            began = time.time()
            while time.time() - began < 60 and "cs2.exe" not in running_processes():
                time.sleep(2)
            if "cs2.exe" not in running_processes():
                raise RuntimeError("CS2 did not start. Is Steam running? Is HLAE up to date?")
            started = time.time()
            done = set()
            while "cs2.exe" in running_processes():
                if time.time() - began > limit:
                    _force_close_cs2()
                    raise RuntimeError("Recording took far too long and was stopped. "
                                       f"Check {saved_log} for [povforge] lines.")
                events = read_console_log(console_log)
                for cid, ev in events.items():
                    if "END" in ev and cid not in done:
                        done.add(cid)
                        _log(f"Recorded {cid} ({len(done)}/{count})")
                time.sleep(5)
            finished = True
            if not done and not read_console_log(console_log) and time.time() - started < 90:
                raise RuntimeError(
                    "CS2 closed right after starting, before recording began. Usual causes: an anti-cheat "
                    "client (FACEIT, 5E, Perfect World) still running in the background, or HLAE needing "
                    "an update after a CS2 patch.")
    finally:
        _put_settings_back(finished, saved_log=saved_log if log_reset else None)
        if log_reset and saved_log.exists():
            for cid, ev in read_console_log(saved_log).items():
                if "START" in ev:
                    starts[cid] = ev["START"]
            atomic_write_text(starts_file, json.dumps(starts, indent=2))

    collect()
    log_text = saved_log.read_text(encoding="utf-8", errors="replace") if saved_log.exists() else ""
    cuts = shot_cuts(job_dir)
    for item, out in zip(shots, shot_paths):
        cid = item["id"]
        if out.exists():
            continue
        # A failed view or an interrupted demo must not be cached as a successful shot.
        completed = re.search(rf"\[povforge\] END {re.escape(cid)} tick=([\d.]+) why=(end_tick|after_death)\b", log_text)
        take = latest_take(raw_dir, cid)
        if completed and cid in starts and take is not None:
            mux_take(take, out, ffmpeg, s)
            manifest[cid]["complete"] = True
            if movie or "death" in item or item["cam"] == "landing":
                manifest[cid]["stop"] = {"tick": float(completed.group(1)), "reason": completed.group(2)}
            # The camera left the dead victim: frames from that tick on may show
            # another player, so the replay must stop before it (see camera.py).
            if completed.group(2) == "after_death":
                cuts[cid] = float(completed.group(1))
            else:
                cuts.pop(cid, None)
    if shots:
        atomic_write_text(job_dir / "shot-cuts.json", json.dumps(cuts, indent=2))
        atomic_write_text(manifest_file, json.dumps(manifest, indent=2))
    missing = ([] if shots_only else [clip_id(sg) for sg, out in zip(plan.segments, clips) if not out.exists()])
    missing += [item["id"] for item, out in zip(shots, shot_paths) if not out.exists()]
    if missing:
        raise RuntimeError(f"These clips were not recorded: {', '.join(missing)}. "
                           f"See {job_dir / 'cs2_console.log'}; run the same command again to retry them.")
    return result


def _cache_mapping(path: Path) -> dict:
    """An interrupted write cannot verify a take. Leave access errors visible."""
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, RecursionError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _valid_tick(value) -> bool:
    return type(value) in (int, float) and 0 <= value < 2**63


def shot_cuts(job_dir: Path) -> dict[str, float]:
    """{shot id: demo tick at which the camera left the dead victim}."""
    def read(path):
        try:
            return _cache_mapping(path)
        except OSError:
            return {}

    cuts = {k: float(v) for k, v in read(job_dir / "shot-cuts.json").items()
            if _valid_tick(v)}
    # The manifest accompanies each verified take and wins over stale or missing
    # legacy timing metadata. Reusing a recording must retain its handoff limit.
    for sid, entry in read(job_dir / "shots" / "manifest.json").items():
        if not isinstance(entry, dict) or entry.get("complete") is not True:
            continue
        stop = entry.get("stop")
        if not isinstance(stop, dict):
            continue
        tick = stop.get("tick")
        if stop.get("reason") == "after_death" and _valid_tick(tick):
            cuts[sid] = float(tick)
        elif stop.get("reason") == "end_tick" and _valid_tick(tick):
            cuts.pop(sid, None)
    return cuts


def actual_starts(job_dir: Path) -> dict[str, float]:
    return {cid: tick for cid, tick in _cache_mapping(job_dir / "recorded.json").items()
            if _valid_tick(tick)}
