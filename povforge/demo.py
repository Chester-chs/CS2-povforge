"""Read a CS2 demo with demoparser2 (https://github.com/LaihoE/demoparser).

This is the only module that talks to demoparser2; everything else works on
the plain data it returns, which keeps the rest of the code testable without
a demo file.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
import gzip
import bz2
import hashlib
from itertools import count
import json
import math
import re
import tempfile

import numpy as np
import pandas as pd

from .demo_upgrade import _signature as _archive_signature, is_unpacked_copy as is_unpacked_copy, matches_demo_copy
from .model import KILL_TRAITS, LONG_RANGE, Death, Player, Round
from .planner import build_rounds, match_start_tick

DEFAULT_TICKRATE = 64.0

# Per-player fields needed for the minimap.
POSITION_FIELDS = ["X", "Y", "Z", "yaw", "is_alive", "team_num"]

# Keyboard overlay keys and their bits in CS2's input button mask
# (IN_ATTACK = 1 << 0, IN_JUMP = 1 << 1, ...).
BUTTON_BITS = {
    "FORWARD": 1 << 3, "BACK": 1 << 4, "LEFT": 1 << 9, "RIGHT": 1 << 10,  # W S A D
    "JUMP": 1 << 1, "DUCK": 1 << 2, "WALK": 1 << 16,                     # Space Ctrl Shift
    "FIRE": 1 << 0, "RIGHTCLICK": 1 << 11,                                # mouse
    "RELOAD": 1 << 13, "USE": 1 << 5,                                     # R E
}
BUTTON_FIELDS = list(BUTTON_BITS)

# Where the button mask can come from, best first:
#  * usercmd_buttonstate_1: the player's real input commands, recorded in
#    newer CS2 demos (FACEIT demos have them);
#  * buttons: the server-side copy of the button mask (one tick behind).
_MASK_SOURCES = ["usercmd_buttonstate_1", "buttons"]


@dataclass
class DemoData:
    path: Path
    map_name: str
    tickrate: float
    last_tick: int
    players: list[Player]
    rounds: list[Round]
    deaths: list[Death]
    winners: dict[int, int] = field(default_factory=dict)  # round_end tick -> 2 (T) / 3 (CT)
    round_starts: list[int] = field(default_factory=list)
    match_start: int = 0  # known announcement/restart when a replay lacks round_start
    scoreboard_tick: int | None = None  # before a final restart that resets the score


def event_round_end(demo, round_: Round) -> int:
    """Exclusive event boundary: exit frags belong to the round just played."""
    next_freeze = min((r.freeze_end_tick for r in demo.rounds if r.freeze_end_tick > round_.freeze_end_tick), default=None)
    starts = [t for t in getattr(demo, "round_starts", [])
              if t > round_.freeze_end_tick and (next_freeze is None or t <= next_freeze)]
    if starts:
        return min(starts)
    if next_freeze is None:
        return getattr(demo, "last_tick", round_.end_tick + 1)
    # In old/malformed demos without round_start, retain the normal two-second tail.
    return min(next_freeze, round_.end_tick + max(1, round(2 * demo.tickrate)))


def next_buy_end(demo, round_: Round, respawn: int) -> int | None:
    """Exclusive end of a verified, uninterrupted buy phase after this round.

    event_round_end() also has a fallback for a missing round_start. That
    fallback, a restart or the end of a broadcast is not proof of a respawn.
    """
    following = next((r for r in demo.rounds if r.number == round_.number + 1), None)
    if following is None or not round_.end_tick <= respawn < following.freeze_end_tick <= demo.last_tick:
        return None
    starts = {t for t in getattr(demo, "round_starts", ())
              if round_.freeze_end_tick < t <= following.freeze_end_tick}
    if starts != {respawn}:
        return None
    return following.freeze_end_tick


def _sid(v) -> str | None:
    """Normalise a steamid from demoparser2 (int, float or str) to a string."""
    if v is None or v is pd.NA or v is pd.NaT or (
            isinstance(v, (float, np.floating)) and not math.isfinite(v)):
        return None
    s = str(v).split(".")[0].strip()
    return s if s and s not in ("0", "nan", "None") else None


def _steamids(ids: pd.Series) -> pd.Series:
    """Normalize each integer ID once, preserving full precision and the legacy fallback."""
    if not ids.empty and isinstance(ids.dtype, np.dtype) and ids.dtype.kind in "iu":
        return ids.map({raw: _sid(raw) for raw in ids.unique()})
    return ids.map(_sid)


def _int(v) -> int:
    """A demo number as int; missing values (None/NaN, e.g. a disconnected player) are 0."""
    try:
        return 0 if v is None or pd.isna(v) else int(v)
    except (TypeError, ValueError, OverflowError):
        return 0


def _float(v) -> float:
    try:
        value = float(v)
        return value if math.isfinite(value) else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _flag(v) -> bool:
    """A demo boolean; missing values (None/NaN) are False, never truthy NaN."""
    try:
        return False if v is None or pd.isna(v) else bool(v)
    except (TypeError, ValueError):
        return False


MAX_UNPACKED_BYTES = 8 * 1024**3     # as match_archives.MAX_DEMO_BYTES: far above any real demo


class DemoTooLarge(RuntimeError):
    """A compressed demo that would unpack past MAX_UNPACKED_BYTES."""


def _archive_chunks(src, suffix):
    if suffix != ".zst":
        with (gzip.open if suffix == ".gz" else bz2.open)(src) as stream:
            while block := stream.read(1 << 20):
                yield block
        return
    import zstandard
    # stream_reader accepts EOF inside a frame. Check the end of *each*
    # frame explicitly, including the last frame of a multi-frame demo.
    decoder = None
    try:
        # Bound one decompression step even on a highly compressed stream.
        while block := src.read(1024):
            while block:
                if decoder is None:
                    decoder = zstandard.ZstdDecompressor().decompressobj()
                yield decoder.decompress(block)
                if not decoder.eof:
                    break
                block = decoder.unused_data
                decoder = None
    except zstandard.ZstdError as exc:
        raise RuntimeError("Invalid or incomplete Zstandard demo.") from exc
    if decoder is not None:
        raise RuntimeError("The Zstandard demo is incomplete. Finish downloading it before opening.")


def _unpack_archive(path: Path, target: Path) -> None:
    """Unpack one compressed demo, stopping at MAX_UNPACKED_BYTES: a small file
    that expands without end must not fill the disk."""
    limit, written = MAX_UNPACKED_BYTES, 0
    with path.open("rb") as src, target.open("wb") as dst:
        for chunk in _archive_chunks(src, path.suffix.lower()):
            written += len(chunk)
            if written > limit:
                raise DemoTooLarge(f"{path.name} unpacks to a file larger than {limit / 1024**3:g} GB, "
                                   "so it is not a CS2 demo. It was not unpacked.")
            if chunk:
                dst.write(chunk)
        if not written:
            raise RuntimeError("The compressed demo is empty or incomplete.")


def prepare_demo(path: str | Path, work_dir: Path | None = None) -> Path:
    """Get a demo for playback. Use unpack_demo for original match data."""
    from .demo_upgrade import playable
    return playable(unpack_demo(path, work_dir))


def demo_patch_version(path: Path) -> str:
    """The CS2 patch in the demo header, e.g. '14030' for 1.40.3.0 ('' if missing)."""
    return str((_parser(Path(path)).parse_header() or {}).get("patch_version") or "")


def use_server_view(path: Path) -> bool:
    """Avoid TrueView on arena recordings with unreliable client prediction."""
    # Some 5E downloads have the generic server name "Counter-Strike 2".
    # Keep the match-id fallback narrow so casual filenames don't opt in.
    if re.match(r"^(?:5eplay[-_])?g[0-9]+[-_](?:n[-_])?[0-9]{14,}(?![a-z0-9])", path.name, re.I):
        return True
    try:
        stat = path.stat()
        if stat.st_size < 16:
            return False
        return _arena_header(path.resolve(), stat.st_size, stat.st_mtime_ns)
    except OSError:
        return False


@lru_cache(maxsize=64)
def _arena_header(path: Path, size: int, mtime_ns: int) -> bool:
    # The cache also covers repeated clip and donor lookups for the same file.
    try:
        name = str((_parser(path).parse_header() or {}).get("server_name") or "")
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:  # demoparser2 can raise a PyO3 PanicException on bad headers.
        return False
    return bool(re.search(r"完美世界|(?<![a-z0-9])(?:perfect[ _.-]*world|wmpvp|5e(?:play|arena)?)(?![a-z0-9])",
                          name, re.IGNORECASE))


def unpack_demo(path: str | Path, work_dir: Path | None = None) -> Path:
    """Return the original demo for analysis, even after a playback conversion."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".zst", ".gz", ".bz2"):
        return path
    name = path.name[: -len(suffix)]
    if not name.lower().endswith(".dem"):
        name += ".dem"
    source = _archive_signature(path)
    for legacy in (path.with_name(name), Path(work_dir) / name if work_dir else None):
        if legacy is not None and matches_demo_copy(legacy, source):
            return legacy
    # Keep the old cache layout. matches_demo_copy decides whether a sibling
    # slot is needed when a different file replaces one with identical times.
    key_data = {k: v for k, v in source.items() if k != "file_id"}
    key = hashlib.sha256(json.dumps(key_data, sort_keys=True).encode()).hexdigest()[:24]
    local = path.parent / ".povforge-demos"
    roots = (Path(work_dir), local) if work_dir else (local,)
    failure: OSError | None = None
    for root in roots:
        try:
            root.mkdir(parents=True, exist_ok=True)
            for n in count():
                folder = root / (key if not n else f"{key}-{n}")
                out = folder / name
                if folder.exists() or folder.is_symlink():
                    if matches_demo_copy(out, source):
                        return out
                    continue
                with tempfile.TemporaryDirectory(dir=root) as temp:
                    stage = Path(temp) / "unpacked"
                    stage.mkdir()
                    extracted = stage / name
                    _unpack_archive(path, extracted)
                    if _archive_signature(path) != source:
                        raise RuntimeError(f"The archive changed during extraction: {path.name}")
                    stat = extracted.stat()
                    (stage / (name + ".source.json")).write_text(json.dumps({
                        "source": source, "output": [stat.st_size, stat.st_mtime_ns]}), encoding="utf-8")
                    try:
                        stage.rename(folder)
                    except OSError:
                        if matches_demo_copy(out, source):  # Another reader finished first.
                            return out
                        if folder.exists():
                            continue
                        raise
                    return out
        except OSError as e:
            failure = e
            continue
    raise RuntimeError(f"Could not unpack {path}" + (f": {failure}" if failure else "")) from failure


def _parser(path: Path):
    try:
        from demoparser2 import DemoParser
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise SystemExit(
            "demoparser2 is not installed. Run: pip install demoparser2"
        ) from e
    return DemoParser(str(path))


def _events(parser, names: list[str]) -> dict[str, pd.DataFrame | None]:
    """Read related events in one pass, retrying unsupported or missing entries individually."""
    try:
        frames = dict(parser.parse_events(names))
    except Exception:
        frames = {}
    for name in names:
        if isinstance(frames.get(name), pd.DataFrame):
            continue
        try:
            frames[name] = parser.parse_event(name)
        except Exception:
            frames[name] = None
    return frames


def _event_ticks(events, name: str) -> list[int]:
    df = events[name]
    if df is None or len(df) == 0 or "tick" not in df:
        return []
    return [int(t) for t in df["tick"].tolist()]


_ROUND_EVENTS = ["round_freeze_end", "round_end", "round_announce_match_start", "begin_new_match"]


def _round_ticks(events):
    freezes = _event_ticks(events, "round_freeze_end")
    ends = _event_ticks(events, "round_end")
    starts = _event_ticks(events, "round_announce_match_start") + _event_ticks(events, "begin_new_match")
    return freezes, ends, starts


def _scoreboard_tick(last: int, freezes: list[int], ends: list[int], starts: list[int]) -> int:
    # A restart after the final round (e.g. a match split into parts) clears the scores.
    last_end, last_freeze = max(ends, default=None), max(freezes, default=None)
    after = [t for t in starts if last_end is not None and t > last_end and (last_freeze is None or t > last_freeze)]
    return min(last, min(after) - 1) if after else last


def kill_traits(row: dict) -> tuple[str, ...]:
    """The KILL_TRAITS of one player_death row; missing fields count as no."""
    found = {"smoke": _flag(row.get("thrusmoke")), "noscope": _flag(row.get("noscope")),
             "wallbang": _int(row.get("penetrated")) > 0, "blind": _flag(row.get("attackerblind")),
             "air": _flag(row.get("attackerinair")), "long": _float(row.get("distance")) >= LONG_RANGE}
    return tuple(t for t in KILL_TRAITS if found[t])


def _read_deaths(parser) -> list[Death]:
    try:
        frame = parser.parse_event("player_death", player=["team_num"])
    except Exception:
        try:
            frame = parser.parse_event("player_death")
        except Exception:
            return []
    deaths = []
    if frame is None:
        return deaths
    for row in frame.to_dict("records"):
        victim = _sid(row.get("user_steamid"))
        if victim:
            attacker = _sid(row.get("attacker_steamid"))
            a, b = _int(row.get("attacker_team_num")), _int(row.get("user_team_num"))
            friendly = (a == b and attacker != victim) if a in (2, 3) and b in (2, 3) else None
            deaths.append(Death(int(row["tick"]), victim, attacker,
                                row.get("weapon") if isinstance(row.get("weapon"), str) else None,
                                _flag(row.get("headshot")), teamkill=friendly, traits=kill_traits(row)))

    ambiguous = [i for i, death in enumerate(deaths) if death.weapon_filter is None]
    if not ambiguous:
        return deaths
    try:
        evidence = dict(parser.parse_events(["player_hurt", "grenade_thrown", "hegrenade_detonate", "decoy_detonate"]))
    except Exception:
        return deaths  # All weapons still includes deaths with missing supporting events.
    throws, blasts = defaultdict(list), defaultdict(list)
    lethal = set()
    required = {"player_hurt": {"health", "weapon", "attacker_steamid"}, "grenade_thrown": {"weapon"}}
    for event, rows in evidence.items():
        if rows is None or not ({"tick", "user_steamid"} | required.get(event, set())).issubset(rows.columns):
            continue
        for row in rows.itertuples(index=False):
            tick, owner = _int(row.tick), _sid(row.user_steamid)
            if not owner:
                continue
            if event == "player_hurt":
                if pd.notna(row.health) and row.health == 0:
                    family = str(row.weapon).lower().removeprefix("weapon_").removesuffix("_projectile")
                    lethal.add((tick, _sid(row.attacker_steamid), owner, family))
            elif event == "grenade_thrown":
                throws[owner, str(row.weapon).lower().removeprefix("weapon_")].append(tick)
            else:
                blasts[owner, event.removesuffix("_detonate")].append(tick)
    for times in (*throws.values(), *blasts.values()):
        times.sort()
    for i in ambiguous:
        death = deaths[i]
        family = death.weapon_key.removesuffix("_projectile")
        key = (death.attacker_steamid, family)
        explosions, launches, tick = blasts[key], throws[key], death.tick
        next_blast = bisect_left(explosions, tick)
        next_throw = bisect_right(launches, tick)
        if next_blast == len(explosions):
            continue
        if explosions[next_blast] == tick:
            deaths[i] = replace(death, utility_kind="utility_damage")
            continue
        if not next_throw or (tick, death.attacker_steamid, death.victim_steamid, family) not in lethal:
            continue
        # Pair the flight with its own later explosion. One HP of damage alone
        # cannot distinguish impact from a distant blast.
        previous_throw = launches[next_throw - 1]
        still_in_flight = next_blast == 0 or explosions[next_blast - 1] < previous_throw
        no_intervening_throw = next_throw == len(launches) or explosions[next_blast] < launches[next_throw]
        if still_in_flight and no_intervening_throw:
            deaths[i] = replace(death, utility_kind="utility_impact")
    return deaths


def _alive_players(ticks: pd.DataFrame) -> list[Player]:
    """Everyone alive at some tick, in the order they first appear, each with the last
    name seen. Coaches and casters are never alive, so they are not included."""
    if not len(ticks) or not {"steamid", "name", "is_alive"} <= set(ticks.columns):
        return []
    # The full name column can be much larger than the IDs. Only gather one
    # name per player, using positions so non-unique table indexes also work.
    alive = np.flatnonzero(ticks["is_alive"].eq(True).to_numpy(dtype=bool, na_value=False))
    ids = pd.Series(ticks["steamid"].array.take(alive), copy=False)
    last = ~ids.duplicated(keep="last").to_numpy()
    names = pd.Series(ticks["name"].array.take(alive[last]), index=ids[last])
    players = []
    for raw in ids.drop_duplicates():
        sid = _sid(raw)
        if sid:
            name = names.get(raw)
            players.append(Player(steamid=sid, name=name if isinstance(name, str) else ""))
    return players


def load_demo(path: str | Path, tickrate: float = DEFAULT_TICKRATE) -> DemoData:
    path = Path(path)
    parser = _parser(path)

    header = parser.parse_header() or {}
    map_name = str(header.get("map_name", "unknown"))

    info = parser.parse_player_info()
    players = []
    seen = set()
    for _, row in info.iterrows():
        sid = _sid(row.get("steamid"))
        if sid and sid not in seen:
            seen.add(sid)
            players.append(Player(steamid=sid, name=str(row.get("name", ""))))

    # Last tick: cheap query of a single field over the whole demo.
    t = parser.parse_ticks(["is_alive"])
    last_tick = int(t["tick"].max()) if len(t) else 0
    # Some demos have an empty player table (a match split into parts, some FACEIT
    # demos); whoever was alive at some tick played all the same.
    for p in _alive_players(t):
        if p.steamid not in seen:
            seen.add(p.steamid)
            players.append(p)
    del t  # Millions of per-player rows need not overlap with the next parser pass.

    events = _events(parser, [*_ROUND_EVENTS, "round_start"])
    freezes, ends, starts = _round_ticks(events)
    match_start = match_start_tick(starts, freezes, ends)
    rounds = build_rounds(freezes, ends, match_start, last_tick, restart_ticks=starts)

    deaths = _read_deaths(parser)

    winners: dict[int, int] = {}
    try:
        re_ = events["round_end"]
        for _, row in re_.iterrows():
            w = str(row.get("winner") or "").upper()
            if w in ("T", "CT", "2", "3"):
                winners[int(row["tick"])] = 2 if w in ("T", "2") else 3
    except Exception:
        pass

    demo = DemoData(path, map_name, tickrate, last_tick, players, rounds, deaths, winners,
                    _event_ticks(events, "round_start"), match_start, _scoreboard_tick(last_tick, freezes, ends, starts))
    if any(d.teamkill is None and d.is_frag() for d in deaths):
        try:
            sides = round_sides(path, rounds)
        except Exception:
            sides = {}
        for r in rounds:
            roster = sides.get(r.number, {})
            if not roster:
                continue
            stop = event_round_end(demo, r)
            for i, death in enumerate(deaths):
                if (death.teamkill is None and r.freeze_end_tick <= death.tick < stop
                        and death.attacker_steamid in roster and death.victim_steamid in roster):
                    deaths[i] = replace(death, teamkill=death.attacker_steamid != death.victim_steamid
                                       and roster[death.attacker_steamid] == roster[death.victim_steamid])
    return demo


MIN_PRESS_TICKS = 4  # show even the shortest tap for ~60 ms so it's visible


def _mask(col: pd.Series) -> np.ndarray:
    return pd.to_numeric(col, errors="coerce").fillna(0).astype("uint64").to_numpy()


def _stretch(on: np.ndarray, n: int) -> np.ndarray:
    """Keep every press visible for at least ``n`` consecutive rows."""
    out = on.copy()
    starts = np.flatnonzero(on & ~np.concatenate([[False], on[:-1]]))
    for s in starts:
        out[s:s + n] = True
    return out


def decode_buttons(held: np.ndarray, changed: np.ndarray | None = None,
                   min_ticks: int = MIN_PRESS_TICKS) -> dict[str, np.ndarray]:
    """Turn button masks into one boolean array per overlay key.

    ``held`` is the mask of buttons down at the end of each tick. ``changed``
    (when the demo has it) marks buttons that changed during the tick; a
    button that changed but is neither down now nor was down before was
    tapped within a single tick (sub-tick input), which ``held`` alone misses.
    """
    held = held.astype("uint64")
    shown = held
    if changed is not None:
        prev = np.concatenate([[0], held[:-1]]).astype("uint64")
        shown = held | (changed.astype("uint64") & ~held & ~prev)
    return {k: _stretch((shown & np.uint64(bit)) != 0, min_ticks) for k, bit in BUTTON_BITS.items()}


def load_ticks(path: str | Path, target_steamid: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (positions of all players, key states of the target player).

    The key table is empty when the demo carries no input data.
    """
    parser = _parser(Path(path))
    pos = parser.parse_ticks(POSITION_FIELDS)
    pos["steamid"] = _steamids(pos["steamid"])
    return pos, _load_keys(parser, target_steamid)


def load_motion(path: str | Path, target_steamid: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(tick, steamid, yaw) of one player and their key states: what lead_in needs to find a
    calm moment, lighter than load_ticks (which reads every player's position)."""
    parser = _parser(Path(path))
    yaw = parser.parse_ticks(["yaw"], players=[int(target_steamid)])
    yaw["steamid"] = _steamids(yaw["steamid"])
    return yaw[yaw["steamid"] == target_steamid], _load_keys(parser, target_steamid)


def _button_trace(raw, source):
    raw = raw.sort_values("tick")
    changed = _mask(raw["usercmd_buttonstate_2"]) if "usercmd_buttonstate_2" in raw else None
    cols = decode_buttons(_mask(raw[source]), changed)
    keys = pd.DataFrame({"tick": raw["tick"].to_numpy(), **cols})
    keys.attrs["source"] = source
    return keys


def _button_samples(parser, source, players, **selection):
    """Older parsers can expose the command mask without its change mask."""
    choices = [[source]]
    if source.startswith("usercmd"):
        choices.insert(0, [source, "usercmd_buttonstate_2"])
    for fields in choices:
        try:
            raw = parser.parse_ticks(fields, players=sorted(map(int, players)), **selection)
        except Exception:
            continue
        if raw is None or raw.empty or not {source, "steamid", "tick"} <= set(raw):
            return None
        return raw
    return None


def _load_keys(parser, target_steamid: str) -> pd.DataFrame:
    """The target player's key states per tick; empty when the demo carries no input data."""
    keys = pd.DataFrame(columns=["tick", *BUTTON_FIELDS])
    for source in _MASK_SOURCES:
        raw = _button_samples(parser, source, [target_steamid])
        if raw is None:
            continue
        player = raw[_steamids(raw["steamid"]) == target_steamid]
        if player[source].isna().all():
            continue
        keys = _button_trace(player, source)
        break
    return keys


def load_key_window(path, steamids, start, stop):
    """Read simultaneous POVs in one pass. Decode tap edges separately per player."""
    parser = _parser(Path(path))
    pending = set(steamids)
    # A prior key change can still be visible at the beginning of the shot.
    ticks = list(range(max(0, start - MIN_PRESS_TICKS - 1), stop + 1))
    traces = {}
    for source in _MASK_SOURCES:
        if not pending:
            break
        raw = _button_samples(parser, source, pending, ticks=ticks)
        if raw is None:
            continue
        for sid, frame in raw.groupby("steamid", sort=False):
            player = _sid(sid)
            if player in pending and frame[source].notna().any():
                traces[player] = _button_trace(frame, source)
                pending.remove(player)
    return traces


# What the player's own HUD shows, sampled every tick for the followed player.
HUD_FIELDS = ["health", "armor_value", "has_helmet", "balance", "active_weapon_name",
              "active_weapon_ammo", "total_ammo_left", "is_alive", "is_scoped", "last_place_name"]


def load_hud(path: str | Path, target_steamid: str) -> pd.DataFrame:
    parser = _parser(Path(path))
    try:
        df = parser.parse_ticks(HUD_FIELDS, players=[int(target_steamid)])
    except Exception:
        return pd.DataFrame(columns=["tick", *HUD_FIELDS])
    df = df[_steamids(df["steamid"]) == target_steamid]
    keep = ["tick"] + [c for c in HUD_FIELDS if c in df]
    return df[keep].sort_values("tick").reset_index(drop=True)


# Thrown grenades, for the minimap.
PROJECTILE_KIND = {
    "CSmokeGrenadeProjectile": "smoke", "CFlashbangProjectile": "flash",
    "CHEGrenadeProjectile": "he", "CMolotovProjectile": "fire",
    "CIncendiaryGrenadeProjectile": "fire", "CDecoyProjectile": "decoy",
}


def load_utility(path: str | Path) -> dict[str, pd.DataFrame]:
    """Grenade flight paths and what they leave behind (smokes, fires, bursts).

    Returns DataFrames: 'paths' (entity, kind, tick, x, y, steamid),
    'smokes' / 'fires' (start, end, x, y, steamid), 'bursts' (tick, x, y, kind).
    """
    parser = _parser(Path(path))
    out: dict[str, pd.DataFrame] = {}
    try:
        g = parser.parse_grenades()
        g = g[g["grenade_type"].isin(PROJECTILE_KIND)].dropna(subset=["x", "y"])
        out["paths"] = pd.DataFrame({
            "entity": g["grenade_entity_id"].astype(int), "kind": g["grenade_type"].map(PROJECTILE_KIND),
            "tick": g["tick"].astype(int), "x": g["x"].astype(float), "y": g["y"].astype(float),
            "steamid": _steamids(g["steamid"]),
        }).sort_values(["entity", "tick"]).reset_index(drop=True)
    except Exception:
        out["paths"] = pd.DataFrame(columns=["entity", "kind", "tick", "x", "y", "steamid"])

    frames = _events(parser, ["smokegrenade_detonate", "smokegrenade_expired", "inferno_startburn",
                              "inferno_expire", "flashbang_detonate", "hegrenade_detonate"])

    def events(name: str) -> pd.DataFrame:
        d = frames[name]
        return d if isinstance(d, pd.DataFrame) and len(d) else \
            pd.DataFrame(columns=["entityid", "tick", "x", "y", "user_steamid"])

    def spans(start_ev: str, end_ev: str, default_len: int) -> pd.DataFrame:
        a, b = events(start_ev), events(end_ev)
        ends = {}
        for _, r in b.sort_values("tick").iterrows():
            ends.setdefault(int(r["entityid"]), []).append(int(r["tick"]))
        rows = []
        for _, r in a.sort_values("tick").iterrows():
            t0 = int(r["tick"])
            later = [t for t in ends.get(int(r["entityid"]), []) if t > t0]
            rows.append({"start": t0, "end": later[0] if later else t0 + default_len,
                         "x": float(r["x"]), "y": float(r["y"]), "steamid": _sid(r.get("user_steamid"))})
        return pd.DataFrame(rows, columns=["start", "end", "x", "y", "steamid"])

    out["smokes"] = spans("smokegrenade_detonate", "smokegrenade_expired", 20 * 64)
    out["fires"] = spans("inferno_startburn", "inferno_expire", 7 * 64)
    bursts = []
    for ev, kind in (("flashbang_detonate", "flash"), ("hegrenade_detonate", "he")):
        for _, r in events(ev).iterrows():
            bursts.append({"tick": int(r["tick"]), "x": float(r["x"]), "y": float(r["y"]), "kind": kind})
    out["bursts"] = pd.DataFrame(bursts, columns=["tick", "x", "y", "kind"])
    return out


@dataclass
class PlayerStats:
    steamid: str
    name: str
    kills: int
    deaths: int
    assists: int
    adr: float
    hs_pct: float
    mvps: int


@dataclass
class TeamStats:
    name: str
    score: int
    players: list[PlayerStats]


SCOREBOARD_FIELDS = ["team_num", "team_rounds_total", "team_clan_name", "kills_total", "deaths_total",
                     "assists_total", "damage_total", "headshot_kills_total", "mvps"]


def load_scoreboard(path: str | Path, rounds_played: int, scoreboard_tick: int | None = None) -> list[TeamStats]:
    """Final scoreboard. Reuse the tick from load_demo when reading the same match."""
    parser = _parser(Path(path))
    last = scoreboard_tick
    if last is None:
        last_tick = int(parser.parse_ticks(["is_alive"])["tick"].max())
        last = _scoreboard_tick(last_tick, *_round_ticks(_events(parser, _ROUND_EVENTS)))
    df = None
    for t in range(last, max(0, last - 640), -64):  # some demos end with empty ticks
        d = parser.parse_ticks(SCOREBOARD_FIELDS, ticks=[t])
        if len(d) and d["team_num"].isin([2, 3]).any():
            df = d
            break
    if df is None:
        return []
    rounds = max(1, rounds_played)
    teams: list[TeamStats] = []
    for team_num in (2, 3):
        rows = df[df["team_num"] == team_num]
        if not len(rows):
            continue
        players = []
        for _, r in rows.iterrows():
            kills = _int(r.get("kills_total"))
            players.append(PlayerStats(
                steamid=_sid(r["steamid"]) or "", name=str(r["name"]),
                kills=kills, deaths=_int(r.get("deaths_total")),
                assists=_int(r.get("assists_total")),
                adr=_float(r.get("damage_total")) / rounds,
                hs_pct=100.0 * _int(r.get("headshot_kills_total")) / kills if kills else 0.0,
                mvps=_int(r.get("mvps")),
            ))
        players.sort(key=lambda p: (-p.kills, p.deaths))
        name = str(rows["team_clan_name"].iloc[0] or "") if "team_clan_name" in rows else ""
        teams.append(TeamStats(name or ("T" if team_num == 2 else "CT"),
                               _int(rows["team_rounds_total"].iloc[0]), players))
    return teams


def round_sides(path: str | Path, rounds: list[Round]) -> dict[int, dict[str, int]]:
    """For each round: {steamid: team (2 = T, 3 = CT)} of the players alive when
    freeze time ends. Reads only those few ticks, so it's quick."""
    if not rounds:
        return {}
    parser = _parser(Path(path))
    ticks = [r.freeze_end_tick + 1 for r in rounds]
    df = parser.parse_ticks(["team_num", "is_alive"], ticks=ticks)
    by_tick: dict[int, dict[str, int]] = {}
    for _, row in df.iterrows():
        sid = _sid(row.get("steamid"))
        # A disconnected player has no team (NaN) and must not break the whole match.
        team = _int(row.get("team_num"))
        if sid and team in (2, 3) and _flag(row.get("is_alive")):
            by_tick.setdefault(int(row["tick"]), {})[sid] = team
    return {r.number: by_tick.get(t, {}) for r, t in zip(rounds, ticks)}


def find_player(players: list[Player], query: str) -> Player:
    """Match by steamid, exact name, or a unique case-insensitive substring."""
    q = query.strip()
    for p in players:
        if p.steamid == q:
            return p
    exact = [p for p in players if p.name.lower() == q.lower()]
    if len(exact) == 1:
        return exact[0]
    partial = [p for p in players if q.lower() in p.name.lower()]
    if len(partial) == 1:
        return partial[0]
    names = ", ".join(f"{p.name} ({p.steamid})" for p in players)
    if not partial:
        raise ValueError(f"No player matches '{query}'. Players in this demo: {names}")
    raise ValueError(
        f"'{query}' matches several players: "
        + ", ".join(p.name for p in partial)
        + ". Use the full name or steamid."
    )


CROSSHAIR_CODE = __import__("re").compile(r"CSGO(?:-[A-Za-z0-9]{5}){5}")


def player_crosshair(path: str | Path, steamid: str) -> str:
    """The crosshair share code a player used in this demo ('' when the demo has none).
    The most common value is used, in case it changed during the match."""
    parser = _parser(Path(path))
    df = parser.parse_ticks(["crosshair_code"], players=[int(steamid)])
    if "crosshair_code" not in df:
        return ""
    if "steamid" in df:
        df = df[_steamids(df["steamid"]) == str(steamid)]
    codes = [c for c in df["crosshair_code"].dropna().astype(str) if CROSSHAIR_CODE.fullmatch(c)]
    if not codes:
        return ""
    return max(set(codes), key=codes.count)
