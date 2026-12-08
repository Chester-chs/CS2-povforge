"""Plain data types shared across the pipeline.

Everything here is JSON-serialisable so a job (plan, segments) can be saved to
disk and resumed later, e.g. render overlays today and record tomorrow.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


# How a kill was made, as the demo records it: through smoke, without the scope, through
# a wall, while the attacker was blinded, while the attacker was in the air, and from at
# least LONG_RANGE metres. Over 755 kills of five pro demos, 8% were that far.
KILL_TRAITS = ("smoke", "noscope", "wallbang", "blind", "air", "long")
LONG_RANGE = 35.0


@dataclass(frozen=True)
class Player:
    steamid: str
    name: str


@dataclass(frozen=True)
class Round:
    number: int            # 1-based, counted from the live match start
    freeze_end_tick: int   # players can move from here
    end_tick: int          # round_end event (winner decided)


@dataclass(frozen=True)
class Death:
    tick: int
    victim_steamid: str
    attacker_steamid: str | None
    weapon: str | None
    headshot: bool = False
    utility_kind: str | None = None
    teamkill: bool | None = None
    traits: tuple[str, ...] = ()      # from KILL_TRAITS, in that order

    def is_frag(self, sides: dict[str, int] | None = None) -> bool:
        if not self.attacker_steamid or self.attacker_steamid == self.victim_steamid:
            return False
        if self.teamkill is not None:
            return not self.teamkill
        if sides:
            attacker = sides.get(self.attacker_steamid)
            if attacker in (2, 3) and attacker == sides.get(self.victim_steamid):
                return False
        return True

    @property
    def weapon_key(self) -> str:
        return (self.weapon or "").lower().removeprefix("weapon_")

    @property
    def weapon_filter(self) -> str | None:
        family = self.weapon_key.removesuffix("_projectile")
        if family in ("hegrenade", "decoy"):
            return self.utility_kind  # These can kill on contact or on detonation.
        if family == "inferno":
            return "utility_damage"
        if family in ("flashbang", "smokegrenade", "molotov", "incgrenade"):
            return "utility_impact"  # Fire damage is credited to inferno in CS2.
        return self.weapon_key

    def matches_weapons(self, selected) -> bool:
        # Preserve existing exact-weapon presets, including HE-only and fire-only jobs.
        return self.weapon_key in selected or self.weapon_filter in selected


@dataclass(frozen=True)
class Segment:
    """One recorded clip: a single round from the target player's eyes."""

    round_number: int
    start_tick: int
    end_tick: int
    ends_by: str           # "death" | "round_end" | "demo_end"

    def duration_seconds(self, tickrate: float) -> float:
        return (self.end_tick - self.start_tick) / tickrate


@dataclass
class Plan:
    demo_path: str
    map_name: str
    tickrate: float
    player: Player
    segments: list[Segment] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Plan":
        return cls(
            demo_path=d["demo_path"],
            map_name=d["map_name"],
            tickrate=d["tickrate"],
            player=Player(**d["player"]),
            segments=[Segment(**s) for s in d["segments"]],
        )

    def total_seconds(self) -> float:
        return sum(s.duration_seconds(self.tickrate) for s in self.segments)
