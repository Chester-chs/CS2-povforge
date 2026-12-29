"""Capture short, separate views of the actual detonation in the offline CS2 demo."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

from . import coop_capture, coop_render, hlae, pipeline
from .execute_locations import _point
from .fsutil import atomic_write_text
from .media import bounded_fps, probe
from .model import Plan
from .utility_locations import _SITES


def _look_at(eye, target, *, fov=83, lower=0):
    dx, dy, dz = (a - b for a, b in zip(target, eye, strict=True))
    pitch = -math.degrees(math.atan2(dz, math.hypot(dx, dy))) + lower
    yaw = math.degrees(math.atan2(dy, dx))
    return dict(x=eye[0], y=eye[1], z=eye[2], rX=round(max(-89, min(89, pitch)), 4),
                rY=round(yaw, 4), rZ=0, fov=fov)


def _mirage_a(target, kind):
    """Keep the stairs, the palace balcony and the ramp opening in context."""
    x, y, z = target
    if kind == "flash" and z > 140:
        # Leave part of the site and skyline below an overhead pop.
        if z > 460:
            return _look_at((-655, -2170, -35), target, fov=103, lower=19)
        return _look_at((-340, -2010, -40), target, fov=92, lower=11)
    if kind == "flash" and x < -490 and y > -1680:
        # A second-wave pop can be hidden behind both smokes from the site floor.
        # Watch the seam from above the stairs, keeping the connector wall in view.
        eye = (-605, -1830, 239) if x < -710 else (-772, -1760, 211)
        return _look_at(eye, (x, y, z - 18), fov=77)
    if x > -95 and y < -1780:
        eye = (-246, -1920, 54) if z > -100 else (-270, -1866, -146)
    elif y < -2200:
        eye = (-454, -1994, 66)
    elif x < -575:
        eye = (-391, -1945, 54)
    elif x < -320 and y > -1830:
        eye = (-203, -1936, 73)
    else:
        return None
    return _look_at(eye, (x, y, z + (48 if kind == "smoke" else 18)))


def _context(data, rows, throws):
    """Take fallback viewpoints from walkable positions in this match.

    No navigation mesh, external map service or assumption about a map's Z origin.
    An observer is never a substitute for a missing effect coordinate.
    """
    from . import demo

    if not rows:
        return [], {}
    rate = data.tickrate
    ticks = set()
    for row in rows:
        end = row["end_tick"]
        ticks.update(range(max(1, end - round(8 * rate)), min(data.last_tick, end + round(3 * rate)),
                           max(1, round(rate / 2))))
    parser, eyes = None, set()
    try:
        parser = demo._parser(data.path)
        if ticks:
            df = parser.parse_ticks(["X", "Y", "Z", "is_alive"], ticks=sorted(ticks))
            eyes = {(round(p.X), round(p.Y), round(p.Z + 64)) for p in df.itertuples(index=False)
                    if demo._flag(p.is_alive) and _point((p.X, p.Y, p.Z))}
    except (OSError, ValueError, TypeError, RuntimeError, AttributeError, KeyError):
        pass
    return sorted(eyes), _smoke_windows(parser, data, rows, throws)


def _smoke_windows(parser, data, rows, throws):
    """Include unselected and defensive smokes, with the demo's own expiry times."""
    from . import demo

    number = rows[0]["round"]
    first = next((r.freeze_end_tick for r in getattr(data, "rounds", ()) if r.number == number), 0)
    last = max(r["end_tick"] for r in rows)
    # Same fallback as demo.load_utility, scaled to this demo's clock.
    lifetime = round(20 * data.tickrate)
    clouds = {(r["end_tick"], tuple(r["target"])): r["end_tick"] + lifetime for r in throws
              if r.get("kind") == "smoke" and r.get("round") == number
              and type(r.get("end_tick")) is int and first <= r["end_tick"] <= last and _point(r.get("target"))}
    if parser is None:
        return clouds
    try:
        events = dict(parser.parse_events(["smokegrenade_detonate", "smokegrenade_expired"]))
        expires = {}
        if events.get("smokegrenade_expired") is not None:
            for p in events["smokegrenade_expired"].itertuples(index=False):
                expires.setdefault(p.entityid, []).append(demo._int(p.tick))
        for p in events["smokegrenade_detonate"].itertuples(index=False):
            tick, point = demo._int(p.tick), (p.x, p.y, p.z)
            if first <= tick <= last and _point(point):
                ends = expires.get(getattr(p, "entityid", None), ())
                clouds[tick, point] = min((t for t in ends if t > tick), default=tick + lifetime)
    except (OSError, ValueError, TypeError, RuntimeError, AttributeError, KeyError, OverflowError):
        pass  # Keep the confirmed throws even when optional events are unavailable.
    return clouds


def _smoke_depth(eye, target, smokes):
    """Approximate how much of this finite 3D view segment crosses other clouds."""
    if not smokes:
        return 0.
    dx, dy, dz = (a - b for a, b in zip(target, eye, strict=True))
    length = math.hypot(dx, dy, dz)
    depth = 0.
    # A soft framing penalty, not a simulation of CS2's volumetric smoke.
    for x, y, z in smokes:
        x, y, z = x - eye[0], y - eye[1], z + 64 - eye[2]
        along = (x * dx + y * dy + z * dz) / length
        half_sq = 128**2 - (x * x + y * y + z * z - along**2)
        if half_sq > 0:
            half = math.sqrt(half_sq)
            depth += max(0, min(length, along + half) - max(0, along - half))
    return depth


def _walked_lane(eye, destination, eyes):
    """Nearby live samples suggest open space, even without wall geometry."""
    for t in (.25, .5, .75):
        step = tuple(a + t * (b - a) for a, b in zip(eye, destination, strict=True))
        if not any(p != eye and math.dist(step, p) <= 64 for p in eyes):
            return False
    return True


def _fallback(map_name, site, target, kind, eyes, smokes=()):
    # Prefer viewpoints inside the same named site, facing its perimeter.
    x, y, z = target
    boxes = [b for b in _SITES.get(map_name, ()) if b[0] == site]
    if not boxes:
        return None
    _, x1, y1, z1, x2, y2, z2 = min(boxes, key=lambda b: math.hypot(
        max(b[1] - x, 0, x - b[4]), max(b[2] - y, 0, y - b[5])))
    floor = max(z1, min(z, z2 - 84))
    desired = 390 if kind == "smoke" else 325
    high = kind == "flash" and z - floor > 230
    if high:
        desired = max(desired, min(690, (z - floor) * .8))
    possible = []
    for ex, ey, ez in eyes:
        dist = math.hypot(ex - x, ey - y)
        if not 180 < dist < 820 or abs(ez - floor - 64) > 130:
            continue
        outside = math.hypot(max(x1 - ex, 0, ex - x2), max(y1 - ey, 0, ey - y2))
        score = abs(dist - desired) + 2 * outside + .4 * abs(ez - floor - 75)
        eye = (ex, ey, ez)
        possible.append((score + 4 * _smoke_depth(eye, target, smokes), eye))
    if possible:
        possible.sort()
        best, eye = possible[0]
        # Prefer a sampled approach over a similar framing through unknown
        # space. Compare at walking height even for a flash high above the site.
        for score, candidate in possible:
            if score > best + 80:
                break
            if _walked_lane(candidate, (x, y, floor + 64), eyes):
                eye = candidate
                break
    else:
        # Some older demos omit position samples. Aim from inside this site.
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        dx, dy = cx - x, cy - y
        if math.hypot(dx, dy) < 40:
            dx, dy = 0, 1
        dist = math.hypot(dx, dy)
        # Don't extrapolate beyond a narrow site. Try the facing direction
        # first, then the other three sides if a smoke blocks that approach.
        options = [(round(max(x1 + 16, min(x2 - 16, x + desired * vx / dist))),
                    round(max(y1 + 16, min(y2 - 16, y + desired * vy / dist))),
                    round(min(z2 - 8, floor + 91)))
                   for vx, vy in ((dx, dy), (-dy, dx), (dy, -dx), (-dx, -dy))]
        usable = [p for p in options if math.hypot(x - p[0], y - p[1]) > 40]
        if not usable:
            return None
        eye = min(usable, key=lambda p: abs(math.hypot(x - p[0], y - p[1]) - desired)
                  + 4 * _smoke_depth(p, target, smokes))
    return _look_at(eye, (x, y, z + (40 if kind == "smoke" else 9)),
                    fov=98 if high else 88, lower=14 if high else 0)


def landing_shots(data, plan, throws):
    """Convert only server-resolved positions and effect times to fixed camera shots."""
    by_id = {row["id"]: row for row in throws}
    valid, fixed = [], {}
    intervals = {w["throw_id"]: w for w in plan.get("landings", ())}
    if len(intervals) != len(plan.get("landings", ())) or not intervals.keys() <= by_id.keys():
        raise ValueError("Invalid landing selection.")
    for identity, w in intervals.items():
        row = by_id[identity]
        point, effect = row.get("target"), row.get("end_tick")
        if not _point(point) or not (isinstance(effect, int)
                and row["round"] == plan["round"] and row["team"] == "T"
                and 0 <= w["start_tick"] <= effect < w["end_tick"] <= data.last_tick):
            raise ValueError("No reliable effect position or clock for this landing.")
        if data.map_name == "de_mirage" and plan["site"] == "A" and row.get("site") == "A":
            fixed[identity] = _mirage_a(point, row["kind"])
        if not fixed.get(identity):
            valid.append(row)
    eyes, clouds = _context(data, valid, by_id.values())
    result = []
    for identity, w in intervals.items():
        row = by_id[identity]
        view = fixed.get(identity)
        if not view:
            tick, target = row["end_tick"], row["target"]
            own = (tick, tuple(target)) if row["kind"] == "smoke" else None
            smokes = sorted({point for (start, point), end in clouds.items()
                             if start <= tick < end and (start, point) != own})
            view = _fallback(data.map_name, plan["site"], target, row["kind"], eyes, smokes)
        if not view:
            continue
        # Stable across renames, order changes and switches of entry player.
        suffix = hashlib.sha256(json.dumps([identity, view], sort_keys=True).encode()).hexdigest()[:14]
        result.append((identity, dict(id=f"land_{row['end_tick']}_{suffix}", cam="landing",
            view=view, steamid=row["steamid"], start=max(1, w["start_tick"] - math.ceil(.65 * data.tickrate)),
            end=min(data.last_tick, w["end_tick"] + math.ceil(.4 * data.tickrate)))))
    return sorted(result, key=lambda pair: (pair[1]["start"], pair[0]))


def cache_program(driver: bytes) -> bytes:
    """Reuse v1.4.1's verified takes for this exact timeout-only revision."""
    # The guard aborts stalled sessions and changes no successful frame.
    # Pin the whole program so any later change (even inside that guard)
    # automatically partitions the cache again. Preserve the original EOLs.
    digest = hashlib.sha256(driver.replace(b"\r\n", b"\n")).hexdigest()
    if digest != "7a67657fc47dcb5508b8ca55bcdbe1bac2cd82b3f7e55f4b703b8a7fe92bbf06":
        return driver
    start = driver.index(b"        // A lost demo clock")
    stop = driver.index(b"        previous = tick;", start)
    return driver[:start] + driver[stop:]


def capture_root(cfg, key, fps):
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{24}", key):
        raise ValueError("Invalid capture reference.")
    fmt = [cfg.record.width, cfg.record.height, fps, cfg.record.video_options]
    driver = cache_program(Path(__file__).with_name("landing_director.js").read_bytes())
    signature = hashlib.sha256(driver + json.dumps(fmt).encode()).hexdigest()[:10]
    return pipeline.work_root(cfg) / "execute landings" / f"{key}-{signature}"


def capture_landings(cfg, data, plan, throws, work, key, placeholder):
    """One independent replay session for the whole wave. Retain its verified native takes."""
    if plan.get("order") == "quick" or not plan.get("landing") or not plan.get("landings"):
        return {}
    pairs = landing_shots(data, plan, throws)
    if not pairs:
        return {}
    rate = data.tickrate
    shots = hlae._validated_shots([item for _, item in pairs])
    if placeholder:
        result = {}
        for identity, shot in pairs:
            out = work / (shot["id"] + ".mp4")
            coop_render._placeholder(cfg, out, (shot["end"] - shot["start"]) / rate)
            result[identity] = out, shot["start"], "native", None
        return result
    from .reel import _log

    _log(f"录制 {len(shots)} 个道具落点 / Capturing {len(shots)} effect views")
    # A fixed camera uses the export dimensions, independent of player settings.
    camera = replace(cfg.record, player_look=False, game_width=0, game_height=0, looks={}, look_urls={},
                     look_commands=[], player_hud=False, game_hud="full", continuous_match=False,
                     fps=int(bounded_fps(max(cfg.record.fps, math.ceil(rate)))), preroll_seconds=2.75)
    # Different camera programs and formats must never displace an earlier take.
    path = capture_root(cfg, key, camera.fps)
    first = next(p for p in data.players if p.steamid == shots[0]["steamid"])
    take = Plan(str(Path(data.path).resolve()), data.map_name, rate, first)
    try:
        paths = hlae.record(take, path, camera, cfg.compose.ffmpeg, extra_shots=shots, shots_only=True)
    except RuntimeError as error:
        log = path / "cs2_console.log"
        if log.is_file() and "[povforge] ERROR landing" in log.read_text(encoding="utf-8", errors="replace"):
            raise RuntimeError("未能锁定独立落点视角，请检查 HLAE 或关闭落点镜头后重试。 "
                               "The effect camera was not available. Check HLAE or turn off landing shots.") from error
        raise
    starts = hlae.actual_starts(path)
    receipt = path / "shots" / "manifest.json"
    manifest = json.loads(receipt.read_text(encoding="utf-8"))
    windows = {w["throw_id"]: w for w in plan["landings"]}
    results = {}
    for (identity, shot), video in zip(pairs, paths, strict=True):
        cid = shot["id"]
        try:
            info = probe(video, cfg.compose.ffmpeg, local_only=True)
            stop = manifest[cid]["stop"]
            if (not manifest[cid]["complete"] or stop["reason"] != "end_tick"
                    or not math.isfinite(stop["tick"]) or stop["tick"] < shot["end"]
                    or (info.width, info.height) != (camera.width, camera.height)
                    or not math.isclose(info.fps, camera.fps, abs_tol=.01) or info.frames < 1):
                raise ValueError("Missing end or invalid video stream.")
            start = coop_capture.source_start(starts[cid], stop["tick"], info, rate)
            window = windows[identity]
            if (not math.isfinite(start) or start > window["start_tick"] + .5 * rate / info.fps
                    or start + info.frames * rate / info.fps < window["end_tick"] - .5 * rate / info.fps):
                raise ValueError("Missing frames at the effect boundary.")
        except (KeyError, TypeError, ValueError, OverflowError, subprocess.CalledProcessError) as error:
            # Invalidate only this receipt. A retry can reuse all other verified cameras.
            if isinstance(manifest.get(cid), dict):
                manifest[cid]["complete"] = False
                atomic_write_text(receipt, json.dumps(manifest, indent=2))
            raise RuntimeError("落点录像不完整，请重试补录。 Unverified effect recording. Retry the shot.") from error
        results[identity] = video, start, "native", None
    return results
