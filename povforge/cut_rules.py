"""The numbers that decide what a cut contains, in one place.

The recording side uses them, and the app's page gets the same ones with /api/state
to estimate what a reel will hold before anything is recorded. Nothing heavy is
imported here, so the app can read them without loading the demo parser.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from itertools import groupby

from .planner import PlanOptions

BEFORE, AFTER = 5.0, 3.0      # seconds kept before and after a kill, unless a pace says otherwise
PACES = {"tight": (2.0, 0.8), "normal": None, "long": (6.0, 2.5)}   # None = BEFORE and AFTER (or the settings file)

# Keep each run continuous unless another weapon interrupts it or the user skips quiet gaps.
# A duel, which changes between two players, has a shot per fight.
# The user can choose otherwise (effects "skip_quiet", off by default, not for duels and clutches):
# then what lies between two events more than QUIET_GAP seconds apart is left out, but for
# QUIET_AFTER seconds after the first and QUIET_BEFORE seconds before the second.
QUIET_GAP = 10.0
QUIET_AFTER, QUIET_BEFORE = 3.0, 5.0

# Kill POV (kill_events). The shots are put in their final order first; then:
KILL_TAIL = 2.0               # a shot is cut this long after its last kill ...
DEATH_AFTER_CUT = 2.0         # ... unless the player dies before that cut or within this long after it:
DEATH_TAIL = 0.5              # then it stays until this long after the death, while their own view lasts
LAST_TAIL = 8.0               # the last shot of the whole video stays this long after its last kill

# Every reel (owner, 2026-12-10): each round opens at least ROUND_LEAD seconds before its first
# kill or death, at a start lead_in.choose_start picks up to LEAD_SEARCH seconds earlier
# (the round's start, just after a death, or a calm moment). The pace sets only the rest.
ROUND_LEAD = 10.0
LEAD_SEARCH = 3.0

# A native POV kill notice can still be fading eight seconds after the
# event. Wait it out when this leaves an approach to the next selected kill.
WEAPON_FEED_HOLD = 8.4
WEAPON_APPROACH = 2.0

HIGHLIGHT_KILLS = 3           # a round with this many kills is a highlight


def is_highlight(kills: int, clutch: int) -> bool:
    """What the highlight reel picks by default: 3+ kills, or a won clutch (1v1 counts)."""
    return kills >= HIGHLIGHT_KILLS or clutch >= 1


def weapon_opening(first: int, round_start: int, rate: float) -> int:
    """A deterministic opening for a filtered shot, also used by the timing preview."""
    lead = round(ROUND_LEAD * rate)
    if first - lead - round(LEAD_SEARCH * rate) <= round_start:
        return round_start
    return first - lead


def separable(events, excluded):
    """A single source frame cannot display one of two simultaneous kills in isolation."""
    blocked = set(excluded)
    events = list(events)
    conflicts = {event.tick for event in events if event.tick in blocked}
    if conflicts:
        print(f"有 {len(conflicts)} 个时刻同时出现了选中和排除的击杀，已略过。 "
              "Skipped simultaneous kills that cannot be separated.", flush=True)
    return [event for event in events if event.tick not in blocked]


def weapon_groups(events, excluded: list[int]):
    """Split the selected events (in time order) at every excluded kill."""
    stops = sorted(set(excluded))
    for _, group in groupby(separable(events, stops), key=lambda d: bisect_right(stops, d.tick)):
        yield list(group)


def weapon_bounds(first: int, last: int, excluded: list[int], rate: float) -> tuple[int | None, int | None]:
    """Bounds for one group, on the Demo clock. Prefer to let an old HUD
    notice clear, sharing tight gaps at their midpoint. The end is exclusive.
    Kills on the very same tick cannot be separated by cutting the picture.
    """
    prev = max((t for t in excluded if t < first), default=None)
    following = min((t for t in excluded if t > last), default=None)
    gap = max(1, round(rate))
    left = prev + min(gap, (first - prev + 1) // 2) if prev is not None else None
    if prev is not None:
        cleared = prev + math.ceil(WEAPON_FEED_HOLD * rate)
        if cleared + math.ceil(WEAPON_APPROACH * rate) <= first:
            left = cleared
    right = None
    if following is not None:
        # At the lowest supported capture rate the next visible frame can
        # arrive several ticks late. Spend the guard first, never the kill.
        right = min(following, max(last + math.ceil(rate / 24),
                                   following - min(gap, (following - last) // 2)))
    return left, right


def without_quiet(start, end, events, rate: float = 1.0) -> list[tuple]:
    """The parts (start, end) of a round's shot that stay when its quiet stretches are skipped.
    ``events``: when its kills are, and the player's death where the reel shows it. Everything
    is in units of 1/``rate`` seconds: seconds as they are, or ticks with their tickrate."""
    parts, times = [], sorted(events)
    for last, following in zip(times, times[1:]):
        if following - last > (QUIET_GAP + 1e-6) * rate:
            parts.append((start, last + QUIET_AFTER * rate))
            start = following - QUIET_BEFORE * rate
    return [*parts, (start, end)]


def for_page() -> dict:
    """The same numbers for the app's page (cutRules in app.js starts from a copy of them)."""
    return {"paces": {name: list(pace or (BEFORE, AFTER)) for name, pace in PACES.items()},
            "kill_tail": KILL_TAIL, "death_after_cut": DEATH_AFTER_CUT, "death_tail": DEATH_TAIL,
            "round_lead": ROUND_LEAD, "lead_search": LEAD_SEARCH, "last_tail": LAST_TAIL,
            "weapon_feed_hold": WEAPON_FEED_HOLD, "weapon_approach": WEAPON_APPROACH,
            "post_death": PlanOptions.post_death_seconds,
            "quiet_gap": QUIET_GAP, "quiet_after": QUIET_AFTER, "quiet_before": QUIET_BEFORE,
            "highlight_kills": HIGHLIGHT_KILLS}
