"""Capture clutch shots from each observer's native screen and demo inventory."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from . import camera, demo, hlae, pro_settings
from .media import bounded_size, probe
from .model import Player
from .movie_profile import private_video, video_values


@lru_cache(maxsize=1)
def _catalog() -> dict:
    return json.loads(Path(__file__).with_name("player_profiles.json").read_text(encoding="utf-8"))


def _lookup(settings, sid, name):
    # Share the app's source override, negative cache and last-good offline copy.
    from .gui.server import player_look
    urls = dict(settings.look_urls)
    if sid in _catalog():
        urls.setdefault(sid, _catalog()[sid]["source"])  # A SteamID survives in-match nickname changes.
    return player_look({"player_look_urls": urls}, sid, name)


def player_profile(settings, sid, name):
    default = (settings.width, settings.height, "native")
    if not settings.player_look or settings.look_urls.get(sid) == "off":
        return (*default, [], {})
    reference = _catalog().get(sid, {})
    custom = settings.look_urls.get(sid)
    if custom and custom.rstrip("/") != reference.get("source", "").rstrip("/"):
        reference = {}
    reference_look = pro_settings.look(reference) if reference else {}
    live = _lookup(settings, sid, name)
    saved = settings.looks.get(sid, {})
    found = live if live.get("state") == "found" else {}
    exact = saved.get("resolution") or found.get("resolution") or ""
    # Profiles saved with older app versions store the effective window instead.
    if not exact and saved.get("game_width") and saved.get("game_height"):
        exact = f"{saved['game_width']}x{saved['game_height']}"
    match = re.fullmatch(r"(\d{3,4})x(\d{3,4})", exact or reference_look.get("resolution", ""))
    width, height, scale = default
    if match:
        w, h = map(int, match.groups())
        if 320 <= w <= 7680 and 240 <= h <= 4320:
            width, height = bounded_size(w, h)
            fit = saved.get("fit") or found.get("fit") or reference_look.get("fit")
            if width * settings.height != height * settings.width:
                scale = "stretched" if fit == "stretch" else "black_bars"
    elif not found and not saved and not reference:
        hlae._log(f"No published video settings for {name}; using {width}×{height} and the demo's observer view.")
    fields = {**reference.get("fields", {}), **found.get("not_applied", {}), **found.get("capture_fields", {})}
    commands, video = video_values(fields)
    allow = pro_settings.NUMERIC | pro_settings.BOOLEAN | {"cl_crosshairstyle", "cl_hud_color"}
    original = saved.get("commands") or found.get("commands") or reference_look.get("commands", [])
    allowed = [c for c in original if isinstance(c, str) and hlae.LOOK_COMMAND.fullmatch(c)
               and c.split()[0] in allow]
    return width, height, scale, allowed + commands + ["cl_show_observer_crosshair 2", "cl_drawhud_force_radar 0"], video


VIEW_FIELDS = {"viewmodel_fov": (54, 68), "viewmodel_offset_x": (-2.5, 2.5),
               "viewmodel_offset_y": (-2, 2), "viewmodel_offset_z": (-2, 2)}


def demo_commands(row):
    """Demo values at the take take priority over a player's public profile."""
    commands = []
    for key, (low, high) in VIEW_FIELDS.items():
        value = row.get(key)
        if isinstance(value, (float, int)) and low <= value <= high:
            commands.append(f"{key} {value:g}")
    left = row.get("viewmodel_left_handed")
    if type(left) is bool:
        commands.append(f"cl_prefer_lefthanded {int(left)}")
    code = row.get("crosshair_code")
    if isinstance(code, str) and pro_settings.CODE.fullmatch(code):
        commands.append(f"apply_crosshair_code {code}")
    return commands


def pickup_events(parser):
    pickups = {}
    # Include both an original purchase and a later hand-off from another player.
    for kind, frame in parser.parse_events(["item_pickup", "item_purchase"]):
        for row in frame.to_dict("records"):
            sid = demo._sid(row.get("user_steamid") if kind == "item_pickup" else row.get("steamid"))
            item = str(row.get("item") or row.get("item_name") or "").casefold().replace(" ", "")
            if (not sid or not item or row.get("was_sold") is True or "grenade" in item or
                    item in {"hegrenade", "flashbang", "molotov", "incendiary", "decoy", "c4", "kevlar",
                             "kevlarvest", "vesthelm", "vest", "assaultsuit", "defuser", "defusekit", "helmet"}):
                continue
            tick = demo._int(row.get("tick"))
            if tick > 0:
                pickups.setdefault(sid, set()).add(tick)
    return {sid: tuple(sorted(ticks)) for sid, ticks in pickups.items()}


@lru_cache(maxsize=8)
def _all_pickups(path, size, mtime):
    return pickup_events(demo._parser(path))


def _demo_materials(path, shots, look_enabled):
    stat = path.stat()
    try:
        pickups = _all_pickups(path, stat.st_size, stat.st_mtime_ns)
    except Exception as exc:
        hlae._log(f"Equipment events unavailable; using continuous real-time warmup ({exc}).")
        pickups = {}
    views = {}
    if look_enabled:
        try:
            ticks = sorted({shot["start"] for shot in shots})
            players = sorted({int(shot["steamid"]) for shot in shots})
            frame = demo._parser(path).parse_ticks([*VIEW_FIELDS, "viewmodel_left_handed", "crosshair_code"],
                                                   ticks=ticks, players=players)
            for row in frame.to_dict("records"):
                views[demo._sid(row.get("steamid")), row["tick"]] = demo_commands(row)
        except Exception as exc:
            hlae._log(f"Demo viewmodel values unavailable; using the observed player's native camera ({exc}).")
    return pickups, views


def source_start(start, stop, info, tickrate):
    """Relate HLAE's first encoded frame to the demo clock of this native take."""
    # START is logged when the stream is armed. Sometimes the offline encoder
    # only begins issuing video frames a few ticks later. The last frame and
    # the observed stop bound the encoded timeline. Small ordinary round-off
    # (<1.5 frames) does not warrant changing the director's original clock.
    inferred = stop - info.frames / info.fps * tickrate
    delay = (inferred - start) / tickrate
    if abs(delay) > max(.25, 2 / info.fps):
        raise ValueError("Recorded frame count disagrees with the observed demo interval.")
    return inferred if delay > 1.5 / info.fps else start


def record_shots(plan, job, settings, ffmpeg, shots):
    """Return native takes, actual start ticks, fit modes and safe opponent cutoffs."""
    shots = hlae._validated_shots(shots)
    if not shots:
        return {}
    steam = hlae._steam_dir()
    if not steam:
        raise RuntimeError("Cannot find Steam's settings folder for isolated recording.")
    pickups, views = _demo_materials(Path(plan.demo_path), shots, settings.player_look)
    profiles, takes = {}, {}
    for shot in shots:
        sid, key = shot["steamid"], shot["id"]
        name = shot.get("player") or sid
        if sid not in profiles:
            profiles[sid] = player_profile(settings, sid, name)
        width, height, fit, commands, video = profiles[sid]
        own = settings.player_look and settings.look_urls.get(sid) != "off"
        look = commands + (views.get((sid, shot["start"]), []) if own else [])
        native = replace(settings, width=width, height=height, game_width=0, game_height=0,
                         window_mode="windowed", looks={}, look_urls={}, look_commands=look)
        # Each interval starts with a fresh playdemo. Rewinding after a round
        # result can otherwise leave its victory banner on an earlier enemy POV.
        session = Path(job) / "native" / key
        folder = private_video(session, steam, (width, height), video)
        cfg = folder / "cfg" / "cs2_video.txt"
        digest = hashlib.sha256(cfg.read_bytes()).hexdigest() if cfg.is_file() else "engine-default"
        before = tuple(t for t in pickups.get(sid, ()) if t <= shot["start"])
        movie = hlae.MovieSession(folder, before, {"settings": video, "hardware_profile": digest}, speed=16 if pickups else 1)
        hlae._log(f"Recording {name} at {width}×{height} ({fit}), {settings.fps} FPS.")
        path, = hlae.record(replace(plan, player=Player(sid, name), segments=[]), session, native, ffmpeg,
                            extra_shots=[shot], shots_only=True, movie=movie)
        actual = hlae.actual_starts(session).get(key)
        info = probe(path, ffmpeg)
        if (not isinstance(actual, (int, float)) or not math.isfinite(actual)
                or (info.width, info.height) != (width, height) or info.frames <= 0
                or not math.isclose(info.fps, native.fps, abs_tol=.01)):
            path.unlink(missing_ok=True)
            raise RuntimeError(f"Could not verify {name}'s native capture size, frame rate or start tick.")
        receipt = json.loads((session / "shots" / "manifest.json").read_text(encoding="utf-8"))[key]["stop"]
        try:
            actual = source_start(actual, receipt["tick"], info, plan.tickrate)
        except ValueError as exc:
            path.unlink(missing_ok=True)
            raise RuntimeError(f"Could not align {name}'s take to the demo clock: {exc}") from exc
        end = None
        if "death" in shot:
            if receipt["reason"] == "after_death":
                end = max(shot["death"], receipt["tick"] - plan.tickrate * camera.VICTIM_SWITCH_MARGIN)
        takes[key] = path, actual, fit, end
    return takes
