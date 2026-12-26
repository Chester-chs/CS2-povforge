"""Turn rounds and deaths into the list of clips to record.

The optional continuous mode uses a single take and a separate round index.
The shortened mode uses one clip per round:
  * a clip starts when freeze time ends, so buy time, timeouts and halftime
    are never recorded;
  * it stops a moment after the followed player dies, so we jump straight to
    the next round instead of watching teammates;
  * if the player survives, it stops a moment after the round is decided.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from typing import Callable, Iterable

from .model import Death, MatchRound, Round, Segment


@dataclass
class PlanOptions:
    pre_roll_seconds: float = 3.0     # start this long before freeze time ends
    post_death_seconds: float = 2.0   # keep the kill feed on screen briefly
    post_round_seconds: float = 2.0   # show the round result briefly
    min_segment_seconds: float = 1.0  # drop clips shorter than this


def pov_stop(round_stop: int, death: int | None, rate: float,
             post_death: float = PlanOptions.post_death_seconds) -> int:
    """Last exclusive tick of this POV, before a new round or a spectator switch."""
    if death is None:
        return round_stop
    return min(round_stop, death + max(1, round(post_death * rate)))


def round_picture_stop(r: Round, event_stop: int, deaths: list[Death], rate: float, *,
                       final: bool, post_round: float = PlanOptions.post_round_seconds) -> int:
    """A GOTV file can run for minutes after the last result, with no next round_start."""
    if not final:
        return event_stop
    last_event = max(r.end_tick, max((d.tick for d in deaths), default=r.end_tick))
    return min(event_stop, last_event + max(1, round(post_round * rate)))


def match_start_tick(
    start_ticks: Iterable[int],
    freeze_end_ticks: Iterable[int],
    round_end_ticks: Iterable[int],
) -> int:
    """Where the match proper starts: the last match start or restart that a played
    round follows, so warmup and knife rounds before it are left out.

    A restart with no played round after it, as at the end of a match that was split
    into parts, is passed over and the rounds before it are kept. 0 when no start is
    followed by a played round.
    """
    freezes = sorted(set(freeze_end_ticks))
    last_end = max(round_end_ticks, default=None)
    for start in sorted(set(start_ticks), reverse=True):
        i = bisect.bisect_left(freezes, start)
        if i < len(freezes) and last_end is not None and last_end > freezes[i]:
            return start
    return 0


def build_rounds(
    freeze_end_ticks: Iterable[int],
    round_end_ticks: Iterable[int],
    match_start_tick: int,
    last_tick: int,
    restart_ticks: Iterable[int] = (),
) -> list[Round]:
    """Pair every freeze-end with the round end that follows it.

    Warmup and knife rounds before the match start (see match_start_tick) are
    ignored. A round with no end event (demo cut off) ends at the last tick,
    unless the match was restarted during it: it was never finished then.
    """
    freezes = sorted(t for t in set(freeze_end_ticks) if t >= match_start_tick)
    ends = sorted(set(round_end_ticks))
    last_restart = max(restart_ticks, default=None)
    rounds: list[Round] = []
    for i, f in enumerate(freezes):
        next_f = freezes[i + 1] if i + 1 < len(freezes) else None
        j = bisect.bisect_right(ends, f)
        end = ends[j] if j < len(ends) else None
        if end is None or (next_f is not None and end > next_f):
            if next_f is not None or (last_restart is not None and last_restart > f):
                # No end event before the next round started, or before the match
                # was restarted: not a real round, skip it.
                continue
            end = last_tick
        rounds.append(Round(number=len(rounds) + 1, freeze_end_tick=f, end_tick=end))
    return rounds


def plan_segments(
    rounds: list[Round],
    deaths: list[Death],
    player_steamid: str,
    tickrate: float,
    last_tick: int,
    opts: PlanOptions | None = None,
    alive_at: Callable[[int], bool] | None = None,
) -> list[Segment]:
    """One segment per round the player actually played in."""
    opts = opts or PlanOptions()
    pre = round(opts.pre_roll_seconds * tickrate)
    post_death = round(opts.post_death_seconds * tickrate)
    post_round = round(opts.post_round_seconds * tickrate)
    min_len = round(opts.min_segment_seconds * tickrate)

    my_deaths = sorted(d.tick for d in deaths if d.victim_steamid == player_steamid)

    segments: list[Segment] = []
    for r in rounds:
        # Skip rounds where the player isn't in the game (disconnected, not
        # yet substituted in, spectating...).
        probe = min(r.freeze_end_tick + 1, last_tick)
        if alive_at is not None and not alive_at(probe):
            continue

        start = max(0, r.freeze_end_tick - pre)
        round_stop = min(r.end_tick + post_round, last_tick)

        i = bisect.bisect_left(my_deaths, r.freeze_end_tick)
        death = my_deaths[i] if i < len(my_deaths) else None

        if death is not None and death <= r.end_tick:
            end, why = min(death + post_death, round_stop), "death"
        elif r.end_tick >= last_tick:
            end, why = last_tick, "demo_end"
        else:
            end, why = round_stop, "round_end"
            if death is not None and death < end:
                # Died after the round was decided (exit frag): cut there.
                end = min(death + post_death, end)

        if end - start < min_len:
            continue
        segments.append(Segment(r.number, start, end, why))
    return segments


def match_round_starts(demo) -> list[int]:
    """Pair each *played* freeze end with the most recent round_start, excluding warmup."""
    starts = sorted(getattr(demo, "round_starts", ()))
    result = []
    previous = -1
    for r in demo.rounds:
        i = bisect.bisect_right(starts, r.freeze_end_tick) - 1
        # Older demos may have only an announcement for the first round.
        # Without either event, don't guess where the warmup ended.
        announcement = getattr(demo, "match_start", 0)
        if i >= 0 and starts[i] > previous:
            result.append(starts[i])
        elif not result and 0 < announcement <= r.freeze_end_tick:
            result.append(announcement)
        else:
            result.append(r.freeze_end_tick)
        previous = r.end_tick
    return result


def continuous_match(demo, steamid: str) -> tuple[list[Segment], list[MatchRound]]:
    """One physical recording, with a separate logical index so deaths never split it."""
    starts = match_round_starts(demo)
    if not starts or demo.tickrate <= 0 or starts[-1] >= demo.last_tick:
        raise ValueError("No playable match in this demo.")
    deaths = sorted(d.tick for d in demo.deaths if d.victim_steamid == steamid)
    chapters = []
    for r, start, stop in zip(demo.rounds, starts, starts[1:] + [demo.last_tick]):
        if not start <= r.freeze_end_tick < stop:
            raise ValueError(f"Invalid round start for round {r.number}.")
        i = bisect.bisect_left(deaths, start)
        death = deaths[i] if i < len(deaths) and deaths[i] < stop else None
        chapters.append(MatchRound(r.number, start, r.freeze_end_tick, min(r.end_tick, stop), death))
    return [Segment(chapters[0].round_number, starts[0], demo.last_tick, "continuous")], chapters
