"""Build a complete map clock and the requested highlight cuts from a parsed demo."""

from __future__ import annotations

import math

from .. import cut_rules, highlights, lead_in
from ..demo import DemoData, event_round_end, find_player
from ..model import Round
from ..planner import PlanOptions
from .model import DemoRound, Kill, Timeline, Window


def _scores(data: DemoData, sides: dict[int, dict[str, int]]) -> dict[int, tuple[int, int]]:
    """Unordered pre-round scores. A shared player links sides across any number of halves."""
    scores = {}
    previous = {}
    t = ct = 0
    for number, r in enumerate(data.rounds, 1):
        if number != r.number:
            break  # A partial map has no known starting score.
        scores[number] = min(t, ct), max(t, ct)
        winner = data.winners.get(r.end_tick)
        if winner not in (2, 3):
            break
        current = sides.get(number, {})
        # Swapping the scores at a tie has no effect. Otherwise all returning players
        # must agree on whether the teams switched, even in a short overtime half.
        if t != ct:
            swaps = {previous[sid] != current[sid] for sid in previous.keys() & current.keys()}
            if len(swaps) != 1:
                break
            if swaps.pop():
                t, ct = ct, t
        if winner == 2:
            t += 1
        else:
            ct += 1
        previous = current
    return scores


def _window(r: Round, rate: float, stop: int, name: str, sid: str,
            ticks: list[int], deaths: dict[str, int]) -> Window:
    """Match the default reel cut, using death timing without reading movement data."""
    first = r.freeze_end_tick
    if sid in deaths:
        stop = min(stop, deaths[sid] + max(1, round(PlanOptions.post_death_seconds * rate)))
    # Fire or a grenade can score after the recording of the attacker's POV ends.
    visible = [tick for tick in ticks if tick < stop]
    if visible:
        start = lead_in.choose_start(visible[0], first, rate, deaths.values())
        stop = min(stop, visible[-1] + max(1, round(cut_rules.AFTER * rate)))
    else:
        # reel._cut_points keeps the last eight recorded seconds of a kill-less clutch.
        stop = min(stop, r.end_tick + round(PlanOptions.post_round_seconds * rate))
        start = max(first, stop - round(8 * rate))
    return Window(name, (start - first) / rate, (stop - first) / rate)


def build_timeline(data: DemoData, sides: dict[int, dict[str, int]], *,
                   player: str | None = None, rounds: set[int] | None = None) -> Timeline:
    """Keep all rounds and named kills for alignment. Selection only changes the windows.

    Explicit rounds override the usual highlight threshold. Without a player, include
    each scorer and clutch winner in those rounds. A selected player can also request
    the end of a round with no kills.
    """
    rate = data.tickrate
    if not math.isfinite(rate) or rate <= 0:
        raise ValueError("The demo needs a positive, finite tickrate.")
    if not data.rounds:
        raise ValueError("The demo has no playable rounds.")
    ends = {r.number: event_round_end(data, r) for r in data.rounds}
    if rounds is not None:
        if not rounds:
            raise ValueError("Select at least one round.")
        missing = rounds.difference(ends)
        if missing:
            raise ValueError("Rounds absent from this demo: " + ", ".join(map(str, sorted(missing))))

    names = {p.steamid: p.name.strip() for p in data.players if p.name.strip()}
    focus = find_player(data.players, player).steamid if player is not None else None
    if focus is not None and focus not in names:
        raise ValueError("The selected player has no nickname in this demo.")
    scores = _scores(data, sides)
    table = highlights.round_table(data.rounds, data.deaths, data.winners, sides, event_ends=ends)
    ordered = sorted(data.deaths, key=lambda d: d.tick)
    result = []
    for i, r in enumerate(data.rounds):
        first, stop = r.freeze_end_tick, ends[r.number]
        if not 0 <= first < stop:
            raise ValueError(f"Invalid timing for demo round {r.number}.")
        roster = sides.get(r.number, {})
        deaths = {}
        ticks: dict[str, list[int]] = {}
        kills = []
        for d in ordered:
            if not first <= d.tick < stop:
                continue
            deaths.setdefault(d.victim_steamid, d.tick)
            attacker = d.attacker_steamid
            if not attacker or not d.is_frag(roster):
                continue
            ticks.setdefault(attacker, []).append(d.tick)
            if attacker in names and d.victim_steamid in names:
                kills.append(Kill((d.tick - first) / rate, names[attacker], names[d.victim_steamid]))

        windows = []
        for sid, name in names.items():
            if focus is not None and sid != focus:
                continue
            mine = ticks.get(sid, [])
            clutch = table[sid][i].clutch if sid in table else 0
            if rounds is None:
                if not cut_rules.is_highlight(len(mine), clutch):
                    continue
            elif r.number not in rounds or (focus is None and not mine and not clutch):
                continue
            elif roster and sid not in roster and not mine and sid not in deaths:
                continue  # The selected player sat out this round.
            windows.append(_window(r, rate, stop, name, sid, mine, deaths))
        result.append(DemoRound(r.number, first, (stop - first) / rate, scores.get(r.number),
                                tuple(kills), tuple(windows)))
    return Timeline(data.map_name, rate, tuple(names.values()), tuple(result))
