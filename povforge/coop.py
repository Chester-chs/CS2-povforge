"""Find clutch rounds and cut live and replay views on the original demo clock."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass

from . import camera
from .demo import DemoData, event_round_end


def event_key(demo, attacker, tick, victim):
    """Stable identity used by the manual editor's saved per-victim selection."""
    return json.dumps([str(demo).replace("\\", "/").lower(), str(attacker), int(tick), str(victim)],
                      ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class CoopView:
    """A half-open interval. An empty steamid is a result card after both deaths."""

    steamid: str
    start_tick: int
    end_tick: int
    teammate_replay: bool = False
    result_from: int | None = None   # All POV targets are dead; let the game's native observer show the result.


def normalize_camera(raw, *, automatic=False):
    """Preserve the victim selections made by saved manual co-op jobs."""
    raw = raw if isinstance(raw, dict) else {}
    choice = camera.normalize_camera({"victim": automatic, **raw, "placement": "end"})
    # Older queued jobs stored the pre-death length under the victim key.
    durations = raw.get("durations")
    legacy_length = durations.get("victim") if isinstance(durations, dict) else None
    if type(legacy_length) in (int, float) and math.isfinite(legacy_length):
        choice["durations"]["victim"] = min(1.5, max(.5, legacy_length))
    selected = raw.get("selected")
    if isinstance(selected, list):
        choice["selected"] = list(dict.fromkeys(key for key in selected[:50000]
                                                if isinstance(key, str) and len(key) <= 2048))
    return choice


def clutch_rounds(demo: DemoData, sides: dict[int, dict[str, int]], *, automatic=False) -> list[dict]:
    """Return JSON-ready candidates for the inspector and the recording planner.

    Sides are the living players at freeze end, determined for each round. A side
    enters a clutch when the last pair (or one survivor in automatic mode)
    faces at least one living opponent.
    """
    rows = []
    for r in demo.rounds:
        side = sides.get(r.number, {})
        end = min(r.end_tick + 1, demo.last_tick)
        result_end = end
        if automatic:
            result_end = max(end, min(demo.last_tick, event_round_end(demo, r),
                                      r.end_tick + max(1, round(4.5 * demo.tickrate))))
        events = sorted((d for d in demo.deaths if r.freeze_end_tick <= d.tick < result_end
                         and d.victim_steamid in side), key=lambda d: d.tick)
        first_death = {}
        for event in events:
            first_death.setdefault(event.victim_steamid, event)
        deaths = {sid: event.tick for sid, event in first_death.items() if event.tick < end}
        for team, enemy_team in ((2, 3), (3, 2)):
            allies = sorted((sid for sid, t in side.items() if t == team),
                            key=lambda sid: deaths.get(sid, end), reverse=True)
            for size in ((2, 1) if automatic else (2,)):
                if len(allies) < size:
                    continue
                players = sorted(allies[:size])
                # Simultaneous deaths must leave a real interval with all selected players alive.
                start = deaths.get(allies[size], end) if len(allies) > size else r.freeze_end_tick
                opponents = sum(t == enemy_team and deaths.get(sid, end) > start for sid, t in side.items())
                if not opponents or start >= min(r.end_tick, *(deaths.get(sid, end) for sid in players)):
                    continue
                body_start = start
                if automatic:
                    # Solo rounds retain their setup and early kills. Give a pair enough
                    # context for a rotation/approach before the triggering teammate dies.
                    body_start = (r.freeze_end_tick if size == 1 else
                                  max(r.freeze_end_tick, start - round(10 * demo.tickrate)))
                kills = [{"tick": d.tick, "attacker": d.attacker_steamid, "victim": d.victim_steamid,
                          "weapon": d.weapon or "", "headshot": d.headshot}
                         for d in first_death.values() if body_start <= d.tick < end
                         and d.attacker_steamid in players and side[d.victim_steamid] == enemy_team]
                winner = demo.winners.get(r.end_tick)
                row = {"round": r.number, "players": players, "start_tick": start, "end_tick": end,
                       "round_end_tick": r.end_tick, "opponents": opponents,
                       "deaths": {sid: deaths[sid] for sid in players if sid in deaths},
                       "kills": kills, "won": winner == team if winner in (2, 3) else None}
                if automatic:
                    primary = max(players, key=lambda sid: (sum(k["attacker"] == sid and k["tick"] >= start
                                                               for k in kills), deaths.get(sid, end)))
                    teammate = next((sid for sid in players if sid != primary), "")
                    row.update(primary=primary, teammate=teammate, body_start_tick=body_start,
                               banner_end_tick=result_end)
                    views = _automatic_views(row, side, first_death, demo.tickrate)
                    row["auto_views"] = [vars(view) for view in views]
                    row["body_seconds"] = sum(v.end_tick - v.start_tick for v in views) / demo.tickrate
                rows.append(row)
    return rows


def _automatic_views(row, sides, first_death, rate):
    """Keep every live tick once; rewind a teammate kill only after it happens."""
    start, end = row["body_start_tick"], row["banner_end_tick"]
    primary, mate = row["primary"], row["teammate"]
    alive_until = {sid: first_death[sid].tick if sid in first_death else end for sid in sides}
    # If the bomb is still live after both selected players die, use a survivor's
    # own view for the objective and native result banner.
    backup = sorted((sid for sid in sides if sides[sid] in (2, 3) and sid not in (primary, mate)),
                    key=lambda sid: (-alive_until[sid], sid))
    order = [sid for sid in (primary, mate, *backup) if sid]
    live = []
    cursor = start
    for sid in order:
        stop = min(end, alive_until[sid])
        if stop > cursor:
            live.append(CoopView(sid, cursor, stop))
            cursor = stop
    if cursor < end:
        last = live[-1]
        live[-1] = CoopView(last.steamid, last.start_tick, end, result_from=cursor)
    if not mate:
        return live

    replay_ticks = [k["tick"] for k in row["kills"] if k["attacker"] == mate
                    and k["tick"] < min(alive_until[primary], alive_until[mate])]
    lead = max(1, round(3.5 * rate))
    clusters = []
    for tick in replay_ticks:
        if clusters and tick - clusters[-1][-1] <= lead:
            clusters[-1].append(tick)
        else:
            clusters.append([tick])
    # All insertions occur while the main player is alive and the first live
    # view is active. Trades and later kills stay on the uninterrupted live clock.
    shots = []
    cursor = start
    for cluster in clusters:
        cut = min(cluster[-1] + max(1, round(.2 * rate)), alive_until[primary], alive_until[mate])
        shots.append(CoopView(primary, cursor, cut))
        shots.append(CoopView(mate, max(start, cluster[0] - lead), cut, teammate_replay=True))
        cursor = cut
    if cursor < live[0].end_tick:
        shots.append(CoopView(primary, cursor, live[0].end_tick, result_from=live[0].result_from))
    return shots + live[1:]


def plan_round(row: dict, primary: str, teammate: str,
               switches: Iterable[tuple[int, str]] = ()) -> list[CoopView]:
    """Plan a gapless timeline using absolute demo ticks for the requested cuts."""
    if primary == teammate or {primary, teammate} != set(row["players"]):
        raise ValueError("Select the two surviving teammates for this clutch.")
    start, end, deaths = row["start_tick"], row["end_tick"], row["deaths"]
    selected = {}
    for tick, sid in switches:
        if type(tick) is not int or not start <= tick < end or tick in selected:
            raise ValueError("Each camera switch needs a unique tick inside the clutch.")
        if sid not in (primary, teammate) or tick >= deaths.get(sid, end):
            raise ValueError("Camera switches can only follow a living selected teammate.")
        selected[tick] = sid

    boundaries = sorted({start, end, *deaths.values(), *selected})
    views = []
    active = primary
    for tick, stop in zip(boundaries, boundaries[1:]):
        active = selected.get(tick, active)
        if active and tick >= deaths.get(active, end):
            other = teammate if active == primary else primary
            active = other if tick < deaths.get(other, end) else ""
        if views and views[-1].steamid == active:
            views[-1] = CoopView(active, views[-1].start_tick, stop)
        else:
            views.append(CoopView(active, tick, stop))
    return views
