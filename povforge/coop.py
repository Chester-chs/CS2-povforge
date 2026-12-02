"""Find last-two-alive teammate clutches and plan their continuous POV timeline."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .demo import DemoData


@dataclass(frozen=True)
class CoopView:
    """A half-open interval. An empty steamid is a result card after both deaths."""

    steamid: str
    start_tick: int
    end_tick: int


def clutch_rounds(demo: DemoData, sides: dict[int, dict[str, int]]) -> list[dict]:
    """Return JSON-ready candidates for the inspector and the recording planner.

    Sides are the living players at freeze end, determined for each round. A side
    enters a clutch when exactly two allies and at least one opponent remain.
    """
    rows = []
    for r in demo.rounds:
        side = sides.get(r.number, {})
        end = min(r.end_tick + 1, demo.last_tick)
        events = sorted((d for d in demo.deaths if r.freeze_end_tick <= d.tick < end
                         and d.victim_steamid in side), key=lambda d: d.tick)
        first_death = {}
        for event in events:
            first_death.setdefault(event.victim_steamid, event)
        deaths = {sid: event.tick for sid, event in first_death.items()}
        for team, enemy_team in ((2, 3), (3, 2)):
            allies = sorted((sid for sid, t in side.items() if t == team),
                            key=lambda sid: deaths.get(sid, end), reverse=True)
            if len(allies) < 2:
                continue
            pair = sorted(allies[:2])
            # The third longest-lived ally's death starts the 2vN. Simultaneous
            # deaths must leave a real interval with both selected players alive.
            start = deaths.get(allies[2], end) if len(allies) > 2 else r.freeze_end_tick
            if start >= min(r.end_tick, *(deaths.get(sid, end) for sid in pair)):
                continue
            opponents = sum(t == enemy_team and deaths.get(sid, end) > start for sid, t in side.items())
            if not opponents:
                continue
            kills = [{"tick": d.tick, "attacker": d.attacker_steamid, "victim": d.victim_steamid,
                      "weapon": d.weapon or "", "headshot": d.headshot}
                     for d in first_death.values() if d.tick >= start and d.attacker_steamid in pair
                     and side[d.victim_steamid] == enemy_team]
            winner = demo.winners.get(r.end_tick)
            rows.append({"round": r.number, "players": pair, "start_tick": start, "end_tick": end,
                         "round_end_tick": r.end_tick, "opponents": opponents,
                         "deaths": {sid: deaths[sid] for sid in pair if sid in deaths},
                         "kills": kills, "won": winner == team if winner in (2, 3) else None})
    return rows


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
