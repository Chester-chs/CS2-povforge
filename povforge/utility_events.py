"""One row per actual player throw, with its own projectile and freeze-time spawn."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from math import isfinite
from numbers import Real

from . import demo
from .planner import match_round_starts


_KINDS = {"smokegrenade": "smoke", "flashbang": "flash", "hegrenade": "he",
          "molotov": "fire", "incgrenade": "fire"}
_EFFECTS = {"smokegrenade_detonate": "smoke", "flashbang_detonate": "flash",
            "hegrenade_detonate": "he", "inferno_startburn": "fire"}
_SIDES = {2: "T", 3: "CT"}


def _xyz(row, fields="XYZ"):
    try:
        point = [float(getattr(row, field)) for field in fields]
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    return point if all(map(isfinite, point)) else None


def _text(value):
    return value if isinstance(value, str) else ""


def _rows(events, name):
    frame = events.get(name)
    if frame is None or not {"tick", "user_steamid"} <= set(frame.columns):
        return
    for row in frame.itertuples(index=False):
        # An invalid player must not poison the batched input lookup, and a
        # missing event time must not be mistaken for the start of the demo.
        sid = demo._sid(row.user_steamid)
        if (sid and sid.isascii() and sid.isdecimal() and len(sid) <= 20 and 0 < int(sid) < 2**64
                and isinstance(row.tick, Real) and isfinite(row.tick) and row.tick == int(row.tick)):
            yield int(row.tick), sid, row


def _flights(parser):
    """Index the first and last samples of each projectile. Entity IDs get reused."""
    try:
        frame = parser.parse_grenades()
    except Exception:
        return {}  # Older/incomplete recordings may only have game events.
    fields = ["grenade_entity_id", "grenade_type", "steamid", "tick"]
    if frame is None or frame.empty or not set(fields).issubset(frame.columns):
        return {}
    types = [name for name, kind in demo.PROJECTILE_KIND.items() if kind in _EFFECTS.values()]
    # Discard inventory entries before sorting. A full game has millions of them.
    frame = frame.loc[frame.grenade_type.isin(types), fields].dropna().sort_values(
        ["grenade_entity_id", "tick"])
    first = (frame.grenade_entity_id.ne(frame.grenade_entity_id.shift())
             | frame.grenade_type.ne(frame.grenade_type.shift())
             | frame.steamid.ne(frame.steamid.shift(fill_value=0))
             | frame.tick.diff().gt(2))
    launches = frame[first].copy()
    launches["last"] = frame.tick[first.shift(-1, fill_value=True)].to_numpy()
    return {(int(row.tick), demo._sid(row.steamid), demo.PROJECTILE_KIND[row.grenade_type]):
            (int(row.grenade_entity_id), int(row.last)) for row in launches.itertuples(index=False)}


def _positions(parser, data, events, launches):
    """Sample the post-update state at each spawn and release in a single pass."""
    ticks = {tick for tick, *_ in launches}
    spawn_ticks = {}
    starts = match_round_starts(data)
    for i, r in enumerate(data.rounds):
        # Without round_start the planner falls back to the freeze end. An
        # explicit spawn since the preceding round is still useful in a split demo.
        if i and starts[i] == r.freeze_end_tick and starts[i] not in data.round_starts:
            starts[i] = data.rounds[i - 1].end_tick + 1
    for tick, sid, _ in _rows(events, "player_spawn"):
        i = bisect_right(starts, tick) - 1
        if i >= 0 and tick <= data.rounds[i].freeze_end_tick:
            key = (data.rounds[i].number, sid)
            spawn_ticks[key] = max(tick, spawn_ticks.get(key, -1))
    # The first round of a broadcast can start after player_spawn. Stay inside
    # freeze time even then, never use a player's first sample after release.
    ticks.update(spawn_ticks.values())
    frozen = {r.number: (max(start, r.freeze_end_tick - 1), r.freeze_end_tick)
              for start, r in zip(starts, data.rounds)}
    for pair in frozen.values():
        ticks.update(pair)
    frame = parser.parse_ticks(["X", "Y", "Z", "last_place_name", "team_num", "is_alive"],
                               ticks=sorted(ticks))
    if frame is None or not {"tick", "steamid"} <= set(frame.columns):
        return {}, {}
    samples = {(int(p.tick), demo._sid(p.steamid)): p for p in frame.itertuples(index=False) if p.tick in ticks}
    spawns = {}
    for _, sid, _, r, _ in launches:
        key = (r.number, sid)
        if key in spawns:
            continue
        # player_spawn's user_X/Y/Z can still describe the PREVIOUS round.
        for t in (spawn_ticks.get(key), *frozen[r.number]):
            sample = samples.get((t, sid))
            if sample and demo._flag(getattr(sample, "is_alive", None)) and _xyz(sample) is not None:
                spawns[key] = sample
                break
    return samples, spawns


def analyze(data: demo.DemoData) -> list[dict]:
    """Read supported throws in played rounds. An unconfirmed effect stays unknown."""
    if not data.rounds:
        return []
    parser = demo._parser(data.path)
    events = dict(parser.parse_events(["grenade_thrown", "player_spawn", *_EFFECTS], player=["team_num"]))
    freezes = [r.freeze_end_tick for r in data.rounds]
    launches = []
    for tick, sid, row in _rows(events, "grenade_thrown"):
        weapon = _text(getattr(row, "weapon", None)).lower().removeprefix("weapon_")
        kind = _KINDS.get(weapon)
        i = bisect_right(freezes, tick) - 1
        if kind and i >= 0 and tick <= data.rounds[i].end_tick:
            launches.append((tick, sid, kind, data.rounds[i], row))
    if not launches:
        return []
    launches.sort(key=lambda row: row[:3])
    samples, spawns = _positions(parser, data, events, launches)
    effects = defaultdict(list)
    for event, kind in _EFFECTS.items():
        for _, sid, row in _rows(events, event):
            effects[sid, kind].append(row)
    flights = _flights(parser) if effects else {}
    counts = Counter((r.number, sid, kind) for _, sid, kind, r, _ in launches)
    stops = {r.number: demo.event_round_end(data, r) for r in data.rounds}
    last_round = data.rounds[-1].number
    if stops[last_round] == data.last_tick and data.last_tick not in data.round_starts:
        stops[last_round] += 1  # A cut-off recording can end on a detonation.
    names = {player.steamid: player.name for player in data.players}
    result = []
    ids = Counter()
    for tick, sid, kind, r, event in launches:
        player = samples.get((tick, sid))
        spawn = spawns.get((r.number, sid))
        team = _SIDES.get(demo._int(getattr(player, "team_num", None)))
        spawn_team = _SIDES.get(demo._int(getattr(spawn, "team_num", None)))
        team = team or _SIDES.get(demo._int(getattr(event, "user_team_num", None))) or spawn_team
        if not team:
            continue
        candidates = [row for row in effects[sid, kind] if tick <= row.tick < stops[r.number]]
        flight = flights.get((tick, sid, kind))
        if flight:
            entity, last = flight
            if kind == "fire":
                # A fire creates a new inferno entity on the tick the bottle
                # disappears. A bottle extinguished in smoke may create none.
                candidates = [row for row in candidates if row.tick == last + 1]
            else:
                candidates = [row for row in candidates
                              if demo._int(getattr(row, "entityid", None)) == entity and row.tick <= last + 1]
        elif counts[r.number, sid, kind] != 1:
            candidates = []  # Don't guess between overlapping throws.
        effect = candidates[0] if len(candidates) == 1 else None
        key = f"{r.number}-{tick}-{sid}-{kind}"
        ids[key] += 1
        result.append({
            "id": key if ids[key] == 1 else f"{key}-{ids[key]}",
            "round": r.number, "steamid": sid, "player": _text(getattr(event, "user_name", None)) or names.get(sid, ""),
            "team": team, "kind": kind, "tick": tick,
            "end_tick": int(effect.tick) if effect else None,
            "time": (tick - r.freeze_end_tick) / data.tickrate,
            "origin": _xyz(player), "target": _xyz(effect, "xyz"),
            "spawn": _xyz(spawn) if spawn_team == team else None,
            "place": _text(getattr(player, "last_place_name", None)),
            # user_last_place_name on a detonation describes the thrower.
            "target_place": "",
        })
    return result
