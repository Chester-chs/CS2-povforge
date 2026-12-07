"""The numbers that decide what a cut contains, in one place.

The recording side uses them, and the app's page gets the same ones with /api/state
to estimate what a reel will hold before anything is recorded. Nothing heavy is
imported here, so the app can read them without loading the demo parser.
"""

from __future__ import annotations

BEFORE, AFTER = 5.0, 3.0      # seconds kept before and after a kill, unless a pace says otherwise
PACES = {"tight": (2.0, 0.8), "normal": None, "long": (6.0, 2.5)}   # None = BEFORE and AFTER (or the settings file)

# Kill POV (kill_events). The shots are put in their final order first; then:
KILL_TAIL = 2.0               # a shot is cut this long after its last kill ...
DEATH_AFTER_CUT = 2.0         # ... unless the player dies before that cut or within this long after it:
DEATH_TAIL = 0.5              # then it stays until this long after the death, while their own view lasts
FIRST_LEAD = 10.0             # the first shot of the whole video opens this long before its first kill
LAST_TAIL = 8.0               # and the last shot stays this long after its last kill

HIGHLIGHT_KILLS = 3           # a round with this many kills is a highlight


def is_highlight(kills: int, clutch: int) -> bool:
    """What the highlight reel picks by default: 3+ kills, or a won clutch (1v1 counts)."""
    return kills >= HIGHLIGHT_KILLS or clutch >= 1


def for_page() -> dict:
    """The same numbers for the app's page (cutRules in app.js starts from a copy of them)."""
    return {"paces": {name: list(pace or (BEFORE, AFTER)) for name, pace in PACES.items()},
            "kill_tail": KILL_TAIL, "death_after_cut": DEATH_AFTER_CUT, "death_tail": DEATH_TAIL,
            "first_lead": FIRST_LEAD, "last_tail": LAST_TAIL,
            "highlight_kills": HIGHLIGHT_KILLS}
