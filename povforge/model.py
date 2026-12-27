"""Plain data types shared across the pipeline.

Everything here is JSON-serialisable so a job (plan, segments) can be saved to
disk and resumed later, e.g. render overlays today and record tomorrow.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
import re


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
    """One recorded take, normally a round or the entire uninterrupted match."""

    round_number: int
    start_tick: int
    end_tick: int
    ends_by: str           # "death" | "round_end" | "demo_end" | "continuous"

    def duration_seconds(self, tickrate: float) -> float:
        return (self.end_tick - self.start_tick) / tickrate


@dataclass(frozen=True)
class MatchRound:
    """Chapter and camera boundaries inside a single uninterrupted take."""

    round_number: int
    start_tick: int
    freeze_end_tick: int
    end_tick: int
    death_tick: int | None = None


@dataclass
class Plan:
    demo_path: str
    map_name: str
    tickrate: float
    player: Player
    segments: list[Segment] = field(default_factory=list)
    continuous_rounds: list[MatchRound] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.continuous_rounds and not any(s.ends_by == "continuous" for s in self.segments):
            return
        if (len(self.segments) != 1 or not self.continuous_rounds
                or self.segments[0].ends_by != "continuous" or self.tickrate <= 0):
            raise ValueError("A continuous recording needs one take and a round index.")
        seg = self.segments[0]
        first = self.continuous_rounds[0]
        if first.start_tick != seg.start_tick or first.round_number != seg.round_number:
            raise ValueError("The recording must begin at the first round.")
        stop = seg.end_tick
        for r in reversed(self.continuous_rounds):
            if (not 0 <= r.start_tick <= r.freeze_end_tick < stop
                    or not r.freeze_end_tick <= r.end_tick <= stop
                    or (r.death_tick is not None and not r.start_tick <= r.death_tick < stop)):
                raise ValueError(f"Invalid match timing for round {r.round_number}.")
            stop = r.start_tick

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
            continuous_rounds=[MatchRound(**r) for r in d.get("continuous_rounds", [])],
        )

    def total_seconds(self) -> float:
        return sum(s.duration_seconds(self.tickrate) for s in self.segments)


@dataclass(frozen=True)
class ReelItem:
    demo: str
    steamid: str
    round: int
    mode: str = "kills"
    opponent: str = ""
    weapons: tuple[str, ...] = ()
    teammate: str = ""
    switches: tuple[tuple[int, str], ...] = ()
    auto_director: bool = False
    traits: tuple[str, ...] = ()      # kill types to keep (model.KILL_TRAITS); none = every kill
    cut_start: float | None = None  # seconds from freeze end, not from the recorded clip
    cut_end: float | None = None
    keep_outro: bool = False
    outro_seconds: float | None = None  # optional exact stop relative to the next respawn
    commentary_start: float | None = None  # exact source times measured from the broadcast's start
    commentary_end: float | None = None
    end_round: int | None = None  # inclusive, for one uninterrupted commentary segment
    throw_id: str = field(default="", kw_only=True)
    revision: str = field(default="", kw_only=True)
    execute_id: str = field(default="", kw_only=True)
    entry: str = field(default="", kw_only=True)
    edit: dict | None = field(default=None, kw_only=True, hash=False)

    def __post_init__(self):
        if self.end_round is not None and (self.mode != "kills" or type(self.end_round) is not int
                                            or not self.round <= self.end_round <= 1000):
            raise ValueError("请选择有效的连续回合。 Invalid commentary round range.")
        if self.broadcast_cut:
            if (self.cut_start is not None or self.cut_end is not None or self.keep_outro
                    or self.outro_seconds is not None
                    or any(type(v) not in (int, float) or not 0 <= v <= 86400
                           for v in (self.commentary_start, self.commentary_end))
                    or self.commentary_end - self.commentary_start < .25 - 1e-8):
                raise ValueError("请单独填写解说的开始和结束时间，至少相隔 0.25 秒。 "
                                 "Choose both broadcast times, at least 0.25 seconds apart.")
        if type(self.keep_outro) is not bool or (self.keep_outro and self.cut_end is not None):
            raise ValueError("请选择结束时间或保留回合后的解说。 Choose one commentary ending.")
        if self.outro_seconds is not None and (not self.keep_outro
                or type(self.outro_seconds) not in (float, int) or not .01 <= self.outro_seconds <= 86400):
            raise ValueError("请填写复活后要保留的秒数。 Invalid commentary duration after respawn.")
        if self.custom_cut:
            for value in (self.cut_start, self.cut_end):
                if value is not None and (type(value) not in (int, float)
                                          or not 0 <= value <= 86400 or not math.isfinite(value)):
                    raise ValueError("请输入有效的回合时间。 Invalid round time.")
            if self.mode != "kills":
                raise ValueError("请在「解说与字幕」中手动选段。 Choose times in Commentary & subtitles.")
            # An automatic start can include buy time before freeze end.
            # game_window checks the actual duration against the selected demo.
            if (self.cut_end is not None and self.cut_start is not None and self.last_round == self.round
                    and self.cut_end - self.cut_start < .25 - 1e-8):
                raise ValueError("结束时间须比开始时间至少晚 0.25 秒。 Select at least 0.25 seconds.")
        if not isinstance(self.weapons,(list,tuple)) or len(self.weapons)>100:
            raise ValueError('Invalid weapon filter.')
        values=[]
        for weapon in self.weapons:
            if not isinstance(weapon,str): raise ValueError('Invalid weapon filter.')
            weapon=weapon.lower().removeprefix('weapon_')
            if not re.fullmatch(r'[a-z0-9_]{1,48}',weapon): raise ValueError('Invalid weapon filter.')
            values.append(weapon)
        object.__setattr__(self,'weapons',tuple(sorted(set(values))))
        if (not isinstance(self.traits, (list, tuple)) or len(self.traits) > 100
                or any(t not in KILL_TRAITS for t in self.traits)):
            raise ValueError('Invalid kill type filter.')
        object.__setattr__(self, 'traits', tuple(t for t in KILL_TRAITS if t in self.traits))
        if self.mode not in {"kills", "kill_events", "kills_deaths", "duel", "coop", "utility", "execute"}:
            raise ValueError("Unknown reel content mode.")
        if self.mode in ("utility", "execute"):
            selection = self.throw_id if self.mode == "utility" else self.execute_id
            if (not isinstance(selection, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", selection)
                    or not isinstance(self.revision, str) or not re.fullmatch(r"[a-f0-9]{64}", self.revision)):
                raise ValueError("Invalid utility selection.")
            if self.mode == "execute" and (not isinstance(self.entry, str) or not re.fullmatch(r"[0-9]{1,20}", self.entry)):
                raise ValueError("Choose a valid entry player.")
        elif self.throw_id or self.revision:
            raise ValueError("Unexpected utility selection.")
        if self.mode == "execute" and self.throw_id:
            raise ValueError("Unexpected utility selection.")
        if self.mode != "execute" and (self.entry or self.execute_id or self.edit is not None):
            raise ValueError("Unexpected execute selection.")
        if self.edit is not None:
            from .execute_edit import validate
            object.__setattr__(self, "edit", validate(self.edit))
        if self.round < 1 or not self.steamid or not self.demo:
            raise ValueError("Choose a demo, player and valid round.")
        if self.mode == "duel" and (not self.opponent or self.opponent == self.steamid):
            raise ValueError("Choose two different opposing players for a duel.")
        if type(self.auto_director) is not bool or (self.auto_director and (self.mode != "coop" or self.switches)):
            raise ValueError("Automatic direction is available for clutch rounds without manual cuts.")
        if self.mode == "coop" and (not isinstance(self.teammate, str)
                                    or (not self.teammate.strip() and not self.auto_director)
                                    or self.teammate == self.steamid):
            raise ValueError("Choose a different player as the teammate.")
        if not isinstance(self.switches, (list, tuple)) or len(self.switches) > 2048:
            raise ValueError("Invalid camera switches.")
        cuts = []
        for cut in self.switches:
            if (self.mode != "coop" or not isinstance(cut, (list, tuple)) or len(cut) != 2
                    or type(cut[0]) is not int or cut[0] < 0 or not isinstance(cut[1], str)
                    or cut[1] not in (self.steamid, self.teammate)):
                raise ValueError("Invalid camera switch.")
            cuts.append(tuple(cut))
        object.__setattr__(self, "switches", tuple(cuts))

    @property
    def last_round(self) -> int:
        return self.end_round if self.end_round is not None else self.round

    @property
    def broadcast_cut(self) -> bool:
        return self.commentary_start is not None or self.commentary_end is not None

    @property
    def custom_cut(self) -> bool:
        return (self.end_round is not None or self.broadcast_cut or self.keep_outro
                or self.cut_start is not None or self.cut_end is not None)

    @property
    def filtered(self) -> bool:
        return bool(self.weapons or self.traits)

    def matches(self, death) -> bool:
        """A kill passes when it uses a chosen weapon and has one of the chosen kill types."""
        return ((not self.weapons or death.matches_weapons(self.weapons))
                and (not self.traits or any(t in death.traits for t in self.traits)))
