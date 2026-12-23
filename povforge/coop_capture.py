"""Capture clutch shots from each observer's native screen and demo inventory."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path

from . import camera, demo, hlae, pro_settings
from .media import bounded_size, probe
from .model import Player
from .movie_profile import private_video, video_values


def _lookup(settings, sid, name):
    # Share the app's source override, negative cache and last-good offline copy.
    from .gui.server import player_look
    return player_look({"player_look_urls": settings.look_urls}, sid, name)


def _scaling(settings, size, fit):
    """How a window of this size is brought to the size of the video."""
    if size[0] * settings.height == size[1] * settings.width:
        return "native"
    return "stretched" if fit == "stretch" else "black_bars"


def player_profile(settings, sid, name):
    saved = settings.looks.get(sid, {})
    # Without published settings: the window chosen for this player, else the one for everybody.
    window = saved if saved.get("picture_only") else asdict(settings)
    default = (settings.width, settings.height, "native")
    if window["game_width"] and window["game_height"]:
        size = bounded_size(int(window["game_width"]), int(window["game_height"]))
        default = (*size, _scaling(settings, size, window["fit"]))
    if not settings.player_look:
        return (*default, [], {})
    reference = pro_settings.known_players().get(sid, {})
    custom = settings.look_urls.get(sid)        # their page, or "off": not this pro, so nothing published
    if custom and custom.rstrip("/") != reference.get("source", "").rstrip("/"):
        reference = {}
    reference_look = pro_settings.look(reference) if reference else {}
    live = _lookup(settings, sid, name)
    if live.get("state") == "own":
        return (*default, ["cl_show_observer_crosshair 2"], {})     # the user, even when a known pro
    if saved.get("picture_only") or custom == "off":
        saved = {}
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
            scale = _scaling(settings, (width, height),
                             saved.get("fit") or found.get("fit") or reference_look.get("fit"))
    elif not found and not saved and not reference:
        hlae._log(f"No published video settings for {name}; using {width}×{height} and the demo's observer view.")
    fields = {**reference.get("fields", {}), **found.get("not_applied", {}), **found.get("capture_fields", {})}
    commands, video = video_values(fields)
    allow = pro_settings.NUMERIC | pro_settings.BOOLEAN | {"cl_crosshairstyle", "cl_hud_color"}
    original = saved.get("commands") or found.get("commands") or reference_look.get("commands", [])
    allowed = [c for c in original if isinstance(c, str) and hlae.LOOK_COMMAND.fullmatch(c)
               and c.split()[0] in allow]
    return width, height, scale, allowed + commands + ["cl_show_observer_crosshair 2"], video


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


FIREARMS = frozenset("""
    ak47 aug awp bizon cz75auto deagle dualberettas famas fiveseven g3sg1 galilar
    glock18 m249 m4a1s m4a4 mac10 mag7 mp5sd mp7 mp9 negev nova p2000 p250 p90
    r8revolver sawedoff scar20 sg553 ssg08 tec9 ump45 usps xm1014 zeusx27
""".split())
GUN_ALIASES = {"glock": "glock18", "deserteagle": "deagle", "m4a1": "m4a4", "m4a1silencer": "m4a1s",
               "galil": "galilar", "elite": "dualberettas", "hkp2000": "p2000", "uspsilencer": "usps",
               "sg556": "sg553", "taser": "zeusx27", "revolver": "r8revolver", "ppbizon": "bizon"}


def gun_key(name):
    token = re.sub(r"[^a-z0-9]", "", str(name).lower().removeprefix("weapon_"))
    token = GUN_ALIASES.get(token, token)
    return token if token in FIREARMS else ""


def pickup_events(parser):
    pickups = {}
    # Include both an original purchase and a later hand-off from another player.
    for kind, frame in parser.parse_events(["item_pickup", "item_purchase"]):
        for row in frame.to_dict("records"):
            sid = demo._sid(row.get("user_steamid") if kind == "item_pickup" else row.get("steamid"))
            item = gun_key(row.get("item") or row.get("item_name"))
            # Some CS2 events use a shared classname for both loadout variants.
            item = {60: "m4a1s", 61: "usps", 63: "cz75auto", 64: "r8revolver"}.get(row.get("defindex"), item)
            if not sid or not item or row.get("was_sold") is True:
                continue
            tick = demo._int(row.get("tick"))
            if kind == "item_purchase" and tick == 1:
                continue  # The parser's initial inventory snapshot is not a purchase.
            if tick > 0:
                pickups.setdefault(sid, {}).setdefault(item, set()).add(tick)
    return {sid: {item: tuple(sorted(ticks)) for item, ticks in groups.items()} for sid, groups in pickups.items()}


@lru_cache(maxsize=8)
def _all_pickups(path, size, mtime):
    return pickup_events(demo._parser(path))


def material_marks(rows, events, start, end, rate):
    """Warm only the guns appearing in this take, at their own equipment events."""
    visible, inventory = set(), set()
    for tick, row in rows.items():
        if start <= tick <= end:
            visible.add(gun_key(row.get("active_weapon_name")))
            held = row.get("inventory")
            if isinstance(held, (list, tuple)):
                inventory.update(gun_key(w) for w in held)
    guns = (visible - {""}) or (inventory - {""})
    pickups = tuple(sorted({tick for gun in guns for tick in events.get(gun, ()) if tick <= start}))
    # Pick a stable, painted weapon *before* the take. A fixed "five seconds before
    # START" can fall during a weapon switch and abandon the pending sticker load.
    anchor = None
    last_item, since, previous = None, None, -1
    for tick in sorted(t for t in rows if start - 30 * rate <= t <= start):
        row = rows[tick]
        gun, paint = gun_key(row.get("active_weapon_name")), row.get("active_weapon_skin")
        item = (gun, paint) if gun in guns and isinstance(paint, str) and paint else None
        if item is None or item != last_item or tick - previous > rate / 2:
            since = tick
        last_item, previous = item, tick
        # Allow one second to draw the weapon, and at least 1.5 s to stream after
        # refreshing. The anchor belongs to the equip interval, not to the edit.
        if item and tick - since >= math.ceil(2.5 * rate):
            candidate = since + math.ceil(rate)
            if candidate <= start - 5 * rate:
                anchor = candidate
    return pickups, anchor


def _demo_materials(path, shots, look_enabled, rate):
    stat = path.stat()
    try:
        pickups = _all_pickups(path, stat.st_size, stat.st_mtime_ns)
    except Exception as exc:
        hlae._log(f"Equipment events unavailable; using continuous real-time warmup ({exc}).")
        pickups = {}
    plans, views, samples = {}, {}, {}
    step = max(1, round(rate / 4))
    ticks = {shot["start"] for shot in shots}
    starts = {(shot["steamid"], shot["start"]) for shot in shots}
    for shot in shots:
        first = max(0, shot["start"] - math.ceil(30 * rate))
        ticks.update(range(first // step * step, shot["end"] + 1, step))
    players = sorted({int(shot["steamid"]) for shot in shots})
    try:
        fields = ["inventory", "active_weapon_name", "active_weapon_skin"]
        if look_enabled:
            fields += [*VIEW_FIELDS, "viewmodel_left_handed", "crosshair_code"]
        frame = demo._parser(path).parse_ticks(fields, ticks=sorted(ticks), players=players)
        for row in frame.to_dict("records"):
            sid = demo._sid(row.get("steamid"))
            samples.setdefault(sid, {})[row["tick"]] = row
            if look_enabled and (sid, row["tick"]) in starts:
                views[sid, row["tick"]] = demo_commands(row)
    except Exception as exc:
        hlae._log(f"Demo inventory samples unavailable; observing in real time ({exc}).")
    for shot in shots:
        sid = shot["steamid"]
        plans[shot["id"]] = material_marks(samples.get(sid, {}), pickups.get(sid, {}),
                                            shot["start"], shot["end"], rate)
    return plans, views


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
    marks, views = _demo_materials(Path(plan.demo_path), shots, settings.player_look, plan.tickrate)
    profiles, takes = {}, {}
    for shot in shots:
        sid, key = shot["steamid"], shot["id"]
        name = shot.get("player") or sid
        if sid not in profiles:
            profiles[sid] = player_profile(settings, sid, name)
        width, height, fit, commands, video = profiles[sid]
        look = commands + views.get((sid, shot["start"]), [])       # no views with matching off
        native = replace(settings, width=width, height=height, game_width=0, game_height=0,
                         window_mode="windowed", looks={}, look_urls={}, look_commands=look)
        # Each interval starts with a fresh playdemo. Rewinding after a round
        # result can otherwise leave its victory banner on an earlier enemy POV.
        session = Path(job) / "native" / key
        folder = private_video(session, steam, (width, height), video)
        cfg = folder / "cfg" / "cs2_video.txt"
        digest = hashlib.sha256(cfg.read_bytes()).hexdigest() if cfg.is_file() else "engine-default"
        before, refresh = marks.get(key, ((), None))
        movie = hlae.MovieSession(folder, before, {"settings": video, "hardware_profile": digest},
                                  speed=16 if before else 1, refresh_tick=refresh)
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
