"""The numbers that decide what a cut contains, in one place.

The recording side uses them, and the app's page gets the same ones with /api/state
to estimate what a reel will hold before anything is recorded. Nothing heavy is
imported here, so the app can read them without loading the demo parser.
"""

from __future__ import annotations

BEFORE, AFTER = 5.0, 3.0      # seconds kept before and after a kill, unless a pace says otherwise
PACES = {"tight": (2.0, 0.8), "normal": None, "long": (6.0, 2.5)}   # None = BEFORE and AFTER (or the settings file)

KILL_TAIL = 2.0               # a kill-POV segment ends this long after its last kill ...
DEATH_WITHIN = 5.0            # ... unless the player dies within this long after it:
DEATH_TAIL = 0.5              # then it runs until this long after the death

HIGHLIGHT_KILLS = 3           # a round with this many kills is a highlight


def is_highlight(kills: int, clutch: int) -> bool:
    """What the highlight reel picks by default: 3+ kills, or a won clutch (1v1 counts)."""
    return kills >= HIGHLIGHT_KILLS or clutch >= 1


def for_page() -> dict:
    """The same numbers for the app's page (cutRules in app.js starts from a copy of them)."""
    return {"paces": {name: list(pace or (BEFORE, AFTER)) for name, pace in PACES.items()},
            "kill_tail": KILL_TAIL, "death_within": DEATH_WITHIN, "death_tail": DEATH_TAIL,
            "highlight_kills": HIGHLIGHT_KILLS}
