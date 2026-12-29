"""Read the inputs for a grenade lineup, independently of the other selected throws.

The event is projectile creation. On a 64 Hz match the throw animation began
6–7 or 13–14 ticks earlier. A jump can start on either side of that transition.
Use the transition itself, never a fixed offset when the demo supplies it.
"""

from __future__ import annotations

from collections import defaultdict
from math import ceil

import numpy as np

from . import demo


_CMD = "usercmd_buttonstate_1"
_CHANGED = "usercmd_buttonstate_2"
_ANIM = "Grenade.m_bThrowAnimating"
_PIN = "Grenade.m_bPinPulled"
_STRENGTH = "Grenade.m_flThrowStrength"
_JUMP_THROW = "Grenade.m_bJumpThrow"
_LAST_JUMP = "CCSPlayerPawn.CCSPlayer_MovementServices.m_nLastJumpTick"
_DUCK = "CCSPlayerPawn.CCSPlayer_MovementServices.m_flDuckAmount"
_FIELDS = ["X", "Y", "Z", "yaw", "pitch", "is_alive", _CMD, _CHANGED, "buttons",
           _ANIM, _PIN, _JUMP_THROW, _LAST_JUMP, _DUCK]
_DIRECTIONS = ("FORWARD", "LEFT", "BACK", "RIGHT")
_BITS = demo.BUTTON_BITS
_ATTACK = _BITS["FIRE"] | _BITS["RIGHTCLICK"]
_MOUSE = {_BITS["FIRE"]: "left", _BITS["RIGHTCLICK"]: "right", _ATTACK: "both"}


def _fallback(tick, freeze, rate):
    release = max(freeze, tick - ceil(0.22 * rate))
    aim = max(freeze, release - ceil(0.06 * rate))
    return dict(known=False, aim_verified=False, actions=[], one_step=False, source="",
                release_source="estimated", jump_source="",
                presses=[], mouse="unknown", mouse_presses=[],
                release_tick=release, jump_tick=None, move_tick=None, aligned_tick=aim, aim_tick=aim, stand_tick=aim,
                start_tick=max(freeze, tick - round(5 * rate)))


def _window(tick, freeze, rate):
    # Look farther back for the actual approach, not for a fixed-length clip.
    # Only the final stretch needs every tick for button edges and micro-adjustments.
    start = max(freeze, tick - round(15 * rate))
    dense = max(start, tick - ceil(5 * rate))
    step = max(1, round(rate / 8))
    return [start, *range(start + step - start % step, dense, step),
            *range(max(start + 1, dense), tick + 1)]


def _release(t, tick, rate, values):
    recent = (t >= tick - ceil(0.35 * rate)) & (t < tick)
    animation = np.flatnonzero(recent & (values(_ANIM) == 1))
    if len(animation):
        return int(t[animation[0]]), _ANIM
    # A falling edge is meaningful only for two adjacent observations. The
    # old server mask reports attack release one tick later than usercmd.
    for name in (_PIN, _CMD, "buttons"):
        raw = values(name)
        down = raw == 1 if name == _PIN else (np.nan_to_num(raw).astype(np.uint64) & _ATTACK) != 0
        edge = down[:-1] & ~down[1:] & np.isfinite(raw[1:]) & (np.diff(t) == 1)
        candidates = np.flatnonzero(edge & recent[1:])
        if len(candidates):
            releases = t[candidates + 1] - (name == "buttons")
            # With no animation or pin data, a new click after the actual
            # release can have its own falling edge before projectile creation.
            delay = (tick - releases) / rate
            closest = np.minimum(abs(delay - 0.10), abs(delay - 0.21)).argmin()
            return int(releases[closest]), name
    return None, "estimated"


def _mouse(t, release, rate, values):
    """Measure the final continuous hold. Do not extend clicks across release."""
    strength = values(_STRENGTH)[t == release]
    power = strength[0] if len(strength) else np.nan
    for name, lag in ((_CMD, 0), ("buttons", 1)):
        # Only the attack bits in the legacy server mask need this one-tick
        # shift. The input at release itself is already a new command.
        times = t - lag
        end = np.searchsorted(times, release)
        if not end or times[end - 1] != release - 1:
            continue
        held = np.nan_to_num(values(name)[:end]).astype(np.uint64) & _ATTACK
        if not held[-1]:
            continue
        start = end - 1
        while start and held[start - 1] and times[start] > t[0]:
            gap = times[start] - times[start - 1]
            # For a long hold preceding the dense window, only join sparse
            # samples that share a pressed button. Never infer an early switch.
            if gap > 1 and (times[start] > t[-1] - 5 * rate or not held[start] & held[start - 1]):
                break
            start -= 1
        held = held[start:]
        ticks = times[start:end]
        presses = []
        for key in ("FIRE", "RIGHTCLICK"):
            down = (held & _BITS[key]) != 0
            changes = np.diff(np.r_[False, down, False].astype(int))
            for i, j in zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1)):
                presses.append((int(ticks[i]), int(ticks[j - 1]) + 1, key))
        # On a staggered release the last snapshot can show just one button.
        # Require actual overlap near the end of THIS hold, and prefer the
        # final single button if strength has returned to a full/underhand throw.
        overlap = ticks[held == _ATTACK]
        if (len(overlap) and release - 1 - overlap[-1] <= round(0.05 * rate)
                and (not np.isfinite(power) or 0.35 <= power <= 0.65)):
            return "both", sorted(presses)
        return _MOUSE[int(held[-1])], sorted(presses)
    return "unknown", []


def _takeoff(t, z, near, rate):
    """Fallback for missing jump netvars + scroll-wheel taps absent from the mask."""
    # Require sustained upward velocity across consecutive updates. A single
    # height change (step, curb, teleport) must not turn into a jump instruction.
    count = max(2, round(0.05 * rate))
    speed = np.diff(z) * rate
    rising = (np.diff(t) == 1) & (speed >= 150) & (speed <= 355)
    if len(rising) < count:
        return None
    sustained = np.convolve(rising, np.ones(count, dtype=int), mode="valid") == count
    for i in np.flatnonzero(sustained & ~np.r_[False, sustained[:-1]]):
        first = i if i and speed[i - 1] > 8 else i + 1
        if near[first]:
            return int(t[first])
    return None


def _jump(t, tick, release, rate, values, keys, source):
    # LastJumpTick is in the server clock, so use *changes*, not the value.
    # It also catches a scroll-wheel jump absent from both button masks.
    near = ((t >= release - ceil(rate * 0.16)) & (t <= release + ceil(rate * 0.07)) & (t < tick))
    actual = np.flatnonzero(near & np.r_[False, np.diff(values(_LAST_JUMP)) > 0])
    taps = np.flatnonzero(near & keys["JUMP"] & ~np.r_[False, keys["JUMP"][:-1]])
    tagged = np.any((values(_JUMP_THROW) == 1) & (t >= release))
    if len(actual):
        jump = int(t[actual[-1]])
        # Input and the first movement update can straddle a tick boundary.
        earlier = t[taps][(t[taps] >= jump - 1) & (t[taps] < jump)]
        return (int(earlier[0]) if len(earlier) else jump), _LAST_JUMP
    if len(taps):
        return int(t[taps[np.argmin(abs(t[taps] - release))]]), source
    if tagged or not np.isfinite(values(_JUMP_THROW)[t >= release]).any():
        jump = _takeoff(t, values("Z"), near, rate)
        if jump is not None:
            return jump, "Z"
    return (release, _JUMP_THROW) if tagged else (None, "")


def _movement(t, release, jump, rate, keys):
    # The direction can start with the jump, even if the mouse was already
    # released. Ignore landing strafes and earlier positioning keys.
    direction = sum(_BITS[k] * keys[k] for k in _DIRECTIONS)
    pivot = max(release, jump or release)
    nearby = ((t >= min(release, jump or release) - 1)
              & (t <= pivot + (round(0.025 * rate) if jump is not None else 0)))
    moving = np.flatnonzero(nearby & (direction != 0))
    if not len(moving):
        return [], None
    pos = moving[np.argmin(abs(t[moving] - pivot))]
    mask = direction[pos]
    # W+A to W is a continuing run, not a fresh step from rest.
    while pos and direction[pos - 1] & mask == mask:
        pos -= 1
    return [k for k in _DIRECTIONS if mask & _BITS[k]], int(t[pos])


def _one_step(t, xyz, rate, move, until, directions):
    """Require a short, grounded stride from rest. Holding W into a wall is not a step."""
    if (move is None or len(directions) != 1 or not 0.075 <= (until - move) / rate <= 0.32):
        return False
    before = xyz[(t >= move - ceil(0.14 * rate)) & (t < move)]
    stride = xyz[(t >= move) & (t < until)]
    if (len(before) < max(2, round(0.1 * rate)) or len(stride) != until - move
            or not np.isfinite(stride).all()):
        return False
    distance = np.linalg.norm(stride[-1, :2] - before[-1, :2])
    return bool(np.max(np.linalg.norm(before - before[-1], axis=1)) <= 1.5
                and 2 <= distance <= 40 and np.ptp(stride[:, 2]) <= 6)


def _confirmed_presses(t, keys, actions, rate, pivot, jump):
    """Short input edges for cached takes whose command track misses a jump or button."""
    edges = []
    for action in actions:
        if action == "JUMP":
            # A scroll-wheel takeoff can be visible only in LastJumpTick.
            edges.append((jump, jump + demo.MIN_PRESS_TICKS, action))
            continue
        # Only supplement the launch itself. The full recording's key track
        # handles unrelated earlier movements.
        active = t[(t >= pivot - rate) & keys[action]]
        if not len(active):
            if action == "DUCK":  # measured duck amount at takeoff
                edges.append((pivot, pivot + demo.MIN_PRESS_TICKS, action))
            continue
        for run in np.split(active, np.flatnonzero(np.diff(active) != 1) + 1):
            begin, last = int(run[0]), int(run[-1])
            edges.append((begin, max(last + 1, begin + demo.MIN_PRESS_TICKS), action))
    return edges


def _lineup(t, xyz, yaw, pitch, rate, motion):
    """Find the last settled viewpoint before the jump, run-up or release."""
    cut = min(motion["release_tick"], motion["jump_tick"] or motion["release_tick"])
    before = np.flatnonzero(t < cut)
    if not len(before) or cut - t[before[-1]] > 2:
        return
    last = before[-1]
    # Prefer a settled frame with the final aim, allowing for yaw wrapping at ±180°.
    error = np.hypot((yaw - yaw[last] + 180) % 360 - 180, pitch - pitch[last])
    aligned = last
    while aligned and error[aligned - 1] <= 0.20 and t[last] - t[aligned - 1] <= rate:
        aligned -= 1
    motion["aligned_tick"] = int(t[aligned])
    aim = max(aligned, last - 1)
    # Keep both buttons visible during a staggered release only if there
    # really was an equally well-aimed overlap. Never stretch a released key.
    if motion["mouse"] == "both":
        held = sum(((t >= a) & (t < b)).astype(int) for a, b, _ in motion["mouse_presses"])
        overlap = np.flatnonzero(held[aligned:aim + 1] == 2)
        if len(overlap):
            aim = aligned + overlap[-1]

    # Find a stationary interval leading into this action. A turn, walk or
    # unrelated stop several seconds before a running throw is not its lineup.
    move = motion["move_tick"]
    anchor = min(cut, move if move is not None else cut)
    dt = np.diff(t) / rate
    still = np.linalg.norm(np.diff(xyz, axis=0), axis=1) <= np.maximum(0.15, 5 * dt)
    still &= t[1:] < cut
    changes = np.diff(np.r_[False, still, False].astype(int))
    stops = np.flatnonzero(changes == 1)
    ends = np.flatnonzero(changes == -1)
    valid = ((t[ends] - t[stops] >= 0.12 * rate)
             & ((cut - t[ends] <= 1.3 * rate) | (abs(anchor - t[ends]) <= 0.25 * rate)))
    if np.any(valid):
        first, end = stops[valid][-1], ends[valid][-1]
        # Freeze before a short run if the crosshair is already on the mark.
        if t[first] < anchor <= t[end] and t[end] - anchor <= 0.10 * rate:
            end = np.searchsorted(t, anchor) - 1
        if aligned <= end:
            aim = min(aim, end)
        motion["stand_tick"] = int(t[min(aim, end)])
        # Include walking into the corner, even after the thrower waits there.
        # Do not expand for an idle player already parked at the search boundary.
        close = np.linalg.norm(xyz - xyz[end], axis=1) <= 12
        while first and close[first - 1]:
            first -= 1
        arrived = first and np.isfinite(xyz[first - 1]).all()
        ran = (move is not None and abs(move - t[end]) <= 0.25 * rate
               and np.linalg.norm(xyz[last, :2] - xyz[end, :2]) > 2)
        if arrived or ran:
            approach = t[first] if arrived else t[end]
            motion["start_tick"] = int(min(motion["start_tick"], max(t[0], approach - round(0.8 * rate))))
    else:
        motion["stand_tick"] = int(t[aim])
    motion["aim_tick"] = int(t[aim])
    # Recorded buttons can be reliable even when the view angles are absent.
    # In that case an execute can show the method but must not teach a guessed aim.
    motion["aim_verified"] = bool(np.isfinite([yaw[last], pitch[last], yaw[aim], pitch[aim]]).all())


def _analyze(frame, tick, rate, motion):
    if frame.empty:
        return
    t = frame.tick.to_numpy(dtype=np.int64)
    # Never infer continuity through a disconnect, death or missed samples.
    gaps = np.flatnonzero(np.diff(t) > max(1, round(rate / 8)))
    start = gaps[-1] + 1 if len(gaps) else 0
    if "is_alive" in frame:
        dead = np.flatnonzero(frame.is_alive.eq(False).to_numpy(dtype=bool, na_value=False))
        if len(dead):
            start = max(start, dead[-1] + 1)
    if start >= len(t) or tick - t[-1] > 1:
        return
    frame, t = frame.iloc[start:], t[start:]
    missing = np.full(len(t), np.nan)

    def values(name):
        return frame[name].to_numpy(dtype=float, na_value=np.nan) if name in frame else missing

    release, evidence = _release(t, tick, rate, values)
    if release is not None:
        motion.update(release_tick=release, release_source=evidence)
        motion["mouse"], motion["mouse_presses"] = _mouse(t, release, rate, values)
    release = motion["release_tick"]
    # Keep raw, unstretched inputs. Overlay presses are normally held on screen
    # for four ticks, which would turn short taps into spurious combinations.
    pair = (t == release - 1) | (t == release)
    source = next((s for s in (_CMD, "buttons")
                   if np.isfinite(values(s)[pair]).all() and np.any(values(s)[pair] != 0)), "")
    held = demo._mask(frame[source]) if source else np.zeros(len(t), dtype=np.uint64)
    changed = demo._mask(frame[_CHANGED]) if source == _CMD and _CHANGED in frame else None
    keys = demo.decode_buttons(held, changed, min_ticks=1)
    jump, jump_source = _jump(t, tick, release, rate, values, keys, source)
    directions, move = _movement(t, release, jump, rate, keys)
    pivot = min(release, jump or release)
    duck = np.any(((t == pivot) | (t == pivot - 1)) & (keys["DUCK"] | (values(_DUCK) >= 0.8)))
    xyz = np.column_stack([values(c) for c in "XYZ"])
    available = (t >= pivot - 1) & (t <= max(release, jump or release))
    if (source and evidence != "estimated" and pair.sum() == 2
            and np.isfinite(values(source)[available]).all()):
        actions = directions + (["JUMP"] if jump is not None else []) + (["DUCK"] if duck else [])
        motion.update(known=True, source=source, actions=actions,
                      presses=_confirmed_presses(t, keys, actions, rate, pivot, jump),
                      one_step=_one_step(t, xyz, rate, move, jump or release, directions))
    motion.update(jump_tick=jump, jump_source=jump_source, move_tick=move)
    if motion["aim_tick"] >= pivot:
        motion["aim_tick"] = motion["stand_tick"] = max(motion["start_tick"], pivot - 1)
        motion["aligned_tick"] = motion["aim_tick"]
    _lineup(t, xyz, values("yaw"), values("pitch"), rate, motion)


def enrich(data: demo.DemoData, rows: list[dict]) -> list[dict]:
    """Return ordered copies. Only selected players and sample ticks are read, in one pass."""
    if not rows:
        return []
    rate = data.tickrate
    freezes = {r.number: r.freeze_end_tick for r in data.rounds}
    result, wanted, ticks = [], defaultdict(list), set()
    for row in rows:
        tick, freeze = row["tick"], freezes[row["round"]]
        motion = _fallback(tick, freeze, rate)
        result.append(dict(row, motion=motion))
        if tick <= freeze:
            continue
        window = _window(tick, freeze, rate)
        wanted[str(row["steamid"])].append((tick, window, motion))
        ticks.update(window)
    if not wanted:
        return result
    try:
        parser = demo._parser(data.path)
        selection = dict(players=sorted(map(int, wanted)), ticks=sorted(ticks))
    except Exception:
        return result
    # Some older parser versions reject the entire request for an
    # unsupported grenade field. Still use the original button edges.
    common = ["X", "Y", "Z", "yaw", "pitch", "is_alive"]
    for fields in ([*_FIELDS, _STRENGTH], _FIELDS, [*common, _CMD, _CHANGED, "buttons"],
                   [*common, "buttons"], [_CMD, _CHANGED], [_CMD], ["buttons"]):
        try:
            raw = parser.parse_ticks(fields, **selection)
            break
        except Exception:
            continue
    else:
        return result
    if raw is None or raw.empty or not {"tick", "steamid"} <= set(raw.columns):
        return result
    for sid, frame in raw.groupby("steamid", sort=False):
        frame = frame.sort_values("tick").drop_duplicates("tick", keep="last")
        times = frame.tick.to_numpy()
        for tick, window, motion in wanted.get(demo._sid(sid), ()):
            left, right = np.searchsorted(times, [window[0], tick + 1])
            part = frame.iloc[left:right]
            # Maintain the same sparse/dense samples for every selection.
            _analyze(part[part.tick.isin(window)], tick, rate, motion)
    return result
