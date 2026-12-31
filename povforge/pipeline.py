"""End-to-end job: plan -> record -> overlays -> compose.

Every step writes into one job folder and skips work that's already done, so
a job can be stopped and resumed, or run step by step.
"""

from __future__ import annotations

import json
import hashlib
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

from .compose import compose, free_name, safe_filename
from .config import Config
from . import faceit, highlights, hlae
import datetime
from dataclasses import asdict

import pickle

from .demo import (PlayerStats, TeamStats, find_player, load_demo, load_hud, load_scoreboard,
                   load_ticks, load_utility, unpack_demo)
from .intro import IntroInfo, make_intro, pretty_map
from .overlay.hud import HudRenderer, crosshair_png, scope_png
from .maps import get_map
from .media import probe
from .model import Plan, Segment
from .overlay.keyboard import KeyboardRenderer
from .overlay.minimap import MinimapRenderer
from .overlay.playerbar import PlayerBarRenderer
from .overlay.render import render_segment
from .planner import continuous_match, plan_segments
from .timeline import Track, frame_count


def work_root(cfg: Config) -> Path:
    """Where recordings and other intermediate files live (a subfolder of the output folder)."""
    return cfg.output_dir / cfg.work_dir_name


def videos_dir(cfg: Config) -> Path:
    """Where finished videos go (the output folder, or the player's folder in it)."""
    return cfg.video_dir or cfg.output_dir


def job_dir_for(cfg: Config, demo: Path, player_name: str, suffix: str = "") -> Path:
    return work_root(cfg) / f"{demo.stem}__{safe_filename(player_name)}{'__' + suffix if suffix else ''}"


def _write_json(path: Path, value) -> None:
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def publish(cfg: Config, job: Path, made: Path) -> Path:
    """Publish a completed movie, replacing only a verified export of this job."""
    from . import video_index
    folder = videos_dir(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    rec = job / "published.json"
    try:
        previous = json.loads(rec.read_text(encoding="utf-8"))
        previous = previous if isinstance(previous, dict) else {}
    except (OSError, ValueError):
        previous = {}
    # Stage on the destination's volume. Keep the source available throughout a failed copy.
    with tempfile.TemporaryDirectory(dir=folder, prefix=".povforge-") as temp:
        staged = Path(temp) / made.name
        try:
            os.link(made, staged)
        except OSError:
            shutil.copy2(made, staged)
        name = previous.get("video")
        owned = False
        if isinstance(name, str) and Path(name).name == name and Path(name).suffix.lower() == ".mp4":
            dest = folder / name
            if not dest.is_symlink() and str(dest.resolve()) == previous.get("path"):
                try:
                    stamp = dest.stat()
                    owned = (previous.get("inode") == stamp.st_ino
                             and previous.get("key") == video_index.file_key(dest, stamp))
                except OSError:
                    pass
        if owned:
            staged.replace(dest)
        else:
            while True:
                dest = free_name(folder, made.stem)
                try:
                    if os.name == "nt":
                        staged.rename(dest)  # Windows rename fails if another export won this name.
                    else:
                        os.link(staged, dest)
                    break
                except FileExistsError:
                    continue
    video_index.relocate(made, dest, work_root(cfg), copied=True)
    stamp = dest.stat()
    publication = {"video": dest.name, "path": str(dest.resolve()), "inode": stamp.st_ino,
                   "key": video_index.file_key(dest, stamp)}
    _write_json(rec, publication)
    made.unlink()
    return dest


def _log(msg: str) -> None:
    print(msg, flush=True)


# --- plan ---------------------------------------------------------------------

PLAN_VERSION = 1      # bump when make_plan's output changes, so saved plans are made again
FRAG_INDEX_VERSION = "frag-index-v2"


def _write_frag_index(job, demo, steamid, highlight_rows=None):
    """Rebuild event metadata independently of the reusable game recordings."""
    from .video_index import record_events
    frags = [death for death in demo.deaths if death.attacker_steamid == steamid and death.is_frag()]
    _write_json(job / "kills.json", [(d.tick, d.headshot) for d in frags])
    _write_json(job / "victims.json", [(d.tick, d.victim_steamid) for d in frags])
    events = record_events(job, demo, steamid)
    if highlight_rows is None:
        highlight_rows = list(highlights.load(job / "highlights.json").values())
        for row in highlight_rows:
            kills = [e for e in events if e["round"] == row.number and e["kind"] == "kill"]
            row.kills = len(kills)
            row.headshots = sum(e["headshot"] for e in kills)
    _write_json(job / "highlights.json", [asdict(row) for row in highlight_rows])
    (job / FRAG_INDEX_VERSION).touch()
    return [d.tick for d in frags]


def refresh_frag_index(job: Path, plan: Plan, demo=None) -> None:
    if (job / FRAG_INDEX_VERSION).is_file():
        return
    if demo is None:
        if not Path(plan.demo_path).is_file():
            return  # Offline composition can still use its saved markers.
        demo = load_demo(plan.demo_path)
    _write_frag_index(job, demo, plan.player.steamid)


def demo_stem(path: str | Path) -> str:
    """'match.dem.zst' -> 'match' (the name the unpacked demo and its jobs use)."""
    name = Path(path).name
    for suffix in (".zst", ".gz", ".bz2"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
    return name[:-4] if name.lower().endswith(".dem") else Path(name).stem


def _source_record(cfg: Config, source: Path, player_query: str, rounds, suffix: str, trim) -> dict:
    st = source.stat()
    return {"demo": str(source.resolve()), "mtime": st.st_mtime, "size": st.st_size, "player": player_query,
            "revision": [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns],
            "rounds": sorted(rounds) if rounds else None, "suffix": suffix,
            "trim": list(trim) if trim else None, "plan_options": asdict(cfg.plan), "v": PLAN_VERSION}


def job_roots(cfg: Config) -> list[Path]:
    """Where jobs live: the work folder, and the output folder itself (older versions)."""
    return [work_root(cfg), cfg.output_dir]


def _bind_legacy_source(path: Path, saved: dict, revision: list[int]) -> None:
    """After the first legacy hit, distinguish replacements even if size and time are preserved."""
    if "revision" not in saved:
        try:
            _write_json(path, {**saved, "revision": revision})
        except OSError:
            pass  # A read-only cache can still supply its original takes.


def saved_plan(cfg: Config, record: dict) -> Path | None:
    """A job whose plan was made from exactly this demo, player and choice of rounds."""
    root = work_root(cfg)
    if not root.is_dir():
        return None
    legacy = {k: v for k, v in record.items() if k != "revision"}
    for f in root.glob("*/source.json"):
        try:
            saved = json.loads(f.read_text(encoding="utf-8"))
            if saved in (record, legacy):
                job = f.parent
                if all((job / n).exists() for n in ("plan.json", "kills.json", "positions.pkl", "keys.pkl")):
                    if "revision" in record:
                        _bind_legacy_source(f, saved, record["revision"])
                    return job
        except Exception:
            continue
    return None


def _cache_job(cfg: Config, demo: Path, player, suffix: str, record: dict, *, in_use=()) -> Path:
    """A familiar folder name is reusable only for the same recording source.

    Round selection can renumber matching clips. A different match, player,
    source revision or timeline policy must have separate intermediate files.
    """
    job = job_dir_for(cfg, demo, player.name, suffix)
    if not job.exists():
        return job
    identity = {k: v for k, v in record.items() if k not in ("rounds", "player")}
    try:
        previous = json.loads((job / "source.json").read_text(encoding="utf-8"))
        previous = {k: v for k, v in previous.items() if k not in ("rounds", "player")}
        legacy = {k: v for k, v in identity.items() if k != "revision"}
        if (job not in in_use and previous in (identity, legacy)
                and load_plan(job).player.steamid == player.steamid):
            return job
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    identity["steamid"] = player.steamid
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    candidate = job_dir_for(cfg, demo, f"{player.name}__{digest}", suffix)
    if candidate in in_use:
        # A reel can have pending cuts in both the original job and a later
        # batch. Renumbering either one would silently change its clip paths.
        identity["rounds"] = record["rounds"]
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
        candidate = job_dir_for(cfg, demo, f"{player.name}__{digest}", suffix)
    return candidate


def _refresh_archive_path(cfg: Config, job: Path, plan: Plan, source: Path) -> None:
    from .demo_upgrade import cache_dir
    # Plans saved by older builds can point directly to the playback copy.
    if source.suffix.lower() in (".bz2", ".gz", ".zst") or Path(plan.demo_path).parent.parent == cache_dir():
        current = str(unpack_demo(source, work_root(cfg) / "demos").resolve())
        if current != plan.demo_path:
            plan.demo_path = current
            _write_json(job / "plan.json", plan.to_dict())


def recording_jobs(cfg: Config, demo: str | Path, steamid: str, suffix: str):
    """Recordings of the same source revision, POV, recording mode and picture settings."""
    source = Path(demo).resolve()
    settings = None
    for root in job_roots(cfg):
        if not root.is_dir():
            continue
        for f in root.glob("*/plan.json"):
            if not suffix and f.parent.name.endswith("__reel"):
                continue
            try:
                plan = load_plan(f.parent)
            except Exception:
                continue
            # The event and trial editors expect one *physical* take per round.
            if plan.continuous_rounds or plan.player.steamid != steamid:
                continue
            source_file = f.parent / "source.json"
            record = None
            if source_file.exists():
                try:
                    record = json.loads(source_file.read_text(encoding="utf-8"))
                    stat = source.stat()
                    revision = [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]
                    matches = (isinstance(record, dict) and (record.get("suffix") or "") == suffix
                               and Path(record["demo"]).resolve() == source
                               and record.get("revision", revision) == revision
                               and record["size"] == stat.st_size and record["mtime"] == stat.st_mtime)
                except (OSError, ValueError, KeyError, TypeError, RecursionError):
                    matches = False
            else:
                # Older plans have no fingerprint: never match by filename alone.
                matches = not suffix and Path(plan.demo_path).resolve() == source
            if matches:
                _refresh_archive_path(cfg, f.parent, plan, source)
                if settings is None:
                    code = hlae.demo_crosshair(plan.demo_path, steamid) if cfg.record.player_look else ""
                    settings = hlae.for_player(cfg.record, steamid, code)
                if hlae.quality_matches(f.parent, settings, demo=plan.demo_path):
                    if record is not None:
                        _bind_legacy_source(source_file, record, revision)
                    yield f.parent


def whole_match_job(cfg: Config, demo: str | Path, steamid: str) -> Path | None:
    """The whole-match job (not a reel) of this demo and player, if one was planned."""
    return next(recording_jobs(cfg, demo, steamid, suffix=""), None)


def parse_rounds(spec: str | None) -> set[int] | None:
    """'1,3,5-7' -> {1, 3, 5, 6, 7}"""
    if not spec:
        return None
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return out


def make_plan(cfg: Config, demo_path: str | Path, player_query: str,
              rounds: set[int] | None = None, job_suffix: str = "",
              trim_to_kills: tuple[float, float] | None = None, *,
              event_ticks: list[int] | None = None, capture_bounds: tuple[int, int] | None = None,
              cover: dict[int, tuple[int, int]] | None = None,
              fixed_rounds: set[int] | None = None, in_use=()) -> tuple[Plan, Path]:
    """Work out the clips to record. ``job_suffix`` keeps a separate job folder
    (the highlight reel uses its own); ``trim_to_kills`` = (seconds before the
    first kill, seconds after the last) records only that part of each round.
    ``cover`` = round -> (first tick, last tick) that round's clip must contain where
    the demo has it: a cut that reaches further than ``trim_to_kills`` allows.
    For ``fixed_rounds``, record only the requested window plus seek padding.
    Do not renumber jobs ``in_use`` by the current edit while adding missing rounds."""
    if fixed_rounds and (not cover or not trim_to_kills or not fixed_rounds <= cover.keys()):
        raise ValueError("A fixed round needs two capture bounds.")
    source = Path(demo_path)
    uninterrupted = (cfg.record.continuous_match is True and rounds is None and not job_suffix
                     and trim_to_kills is None and event_ticks is None and capture_bounds is None
                     and cover is None)
    if uninterrupted:
        job_suffix = "continuous"
    record = _source_record(cfg, source, player_query, rounds, job_suffix, trim_to_kills)
    if uninterrupted:
        record["continuous_match"] = 1
    if job_suffix == "reel" and trim_to_kills and event_ticks is None:
        record["full_highlight_span"] = 1  # Older plans could stop before a late kill.
    if event_ticks is not None:
        record["event_ticks"] = sorted(set(event_ticks))
    if cover:
        record["cover"] = [[n, *cover[n]] for n in sorted(cover)]
    if fixed_rounds:
        record["fixed_rounds"] = sorted(fixed_rounds)
    if capture_bounds is not None:
        record["capture_bounds"] = list(capture_bounds)
    known = saved_plan(cfg, record)
    if known is not None:                      # read before: skip reading the demo again
        plan = load_plan(known)
        if bool(plan.continuous_rounds) != uninterrupted:
            raise ValueError("Saved recording mode does not match the requested match.")
        _refresh_archive_path(cfg, known, plan, source)
        refresh_frag_index(known, plan)
        _log(f"Using the earlier reading of {source.name} ({len(plan.segments)} clips)")
        return plan, known
    demo_path = unpack_demo(demo_path, work_root(cfg) / "demos")
    _log(f"Reading {demo_path.name} ...")
    demo = load_demo(demo_path)
    player = find_player(demo.players, player_query)
    job = _cache_job(cfg, demo_path, player, job_suffix, record, in_use=in_use)
    job.mkdir(parents=True, exist_ok=True)

    _log(f"Parsing positions and inputs for {player.name} ...")
    # The grenade parser briefly holds a large native buffer. Finish that pass
    # before materializing all players' positions, but keep the cache write order.
    utility = load_utility(demo_path)
    pos, keys = load_ticks(demo_path, player.steamid)
    pos.to_pickle(job / "positions.pkl")
    keys.to_pickle(job / "keys.pkl")
    load_hud(demo_path, player.steamid).to_pickle(job / "hud.pkl")
    with open(job / "utility.pkl", "wb") as f:
        pickle.dump(utility, f)
    del utility
    track = Track(pos, keys)
    del pos, keys
    kills = _write_frag_index(job, demo, player.steamid, highlights.analyse(demo, player.steamid, track))
    try:
        teams = load_scoreboard(demo_path, len(demo.rounds), getattr(demo, "scoreboard_tick", None))
    except Exception as e:  # scoreboard is only for the intro card
        _log(f"Note: no scoreboard for the intro ({e})")
        teams = []
    date = datetime.date.fromtimestamp(source.stat().st_mtime).isoformat()
    meta = {"date": date, "faceit_match": faceit.match_id(source.name),
            "teams": [asdict(t) for t in teams]}
    (job / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    chapters = []
    if uninterrupted:
        segments, chapters = continuous_match(demo, player.steamid)
    else:
        segments = plan_segments(
            demo.rounds, demo.deaths, player.steamid, demo.tickrate, demo.last_tick,
            cfg.plan, alive_at=lambda t: track.alive_at(player.steamid, t),
        )
    if rounds:
        segments = [sg for sg in segments if sg.round_number in rounds]
    if record.get("full_highlight_span"):
        # Use the same event-round boundaries as the picker, including late
        # frags after the round decision while the player still has a POV.
        event_ticks = kills
    if event_ticks is not None:
        from dataclasses import replace
        from .demo import event_round_end
        by_round = {r.number: r for r in demo.rounds}
        expanded = []
        for seg in segments:
            r = by_round.get(seg.round_number)
            if r is None:
                expanded.append(seg)
                continue
            stop = event_round_end(demo, r)
            ticks = [t for t in event_ticks if r.freeze_end_tick <= t < stop]
            if ticks or (cover and seg.round_number in cover):
                tail = max(1, round(((trim_to_kills or (0, 0))[1] + 1) * demo.tickrate))
                wanted_end = max(ticks) + tail if ticks else seg.end_tick
                if cover and seg.round_number in cover:
                    wanted_end = max(wanted_end, cover[seg.round_number][1] + round(demo.tickrate))
                end = min(stop, max(seg.end_tick, wanted_end))
                death = min((d.tick for d in demo.deaths if d.victim_steamid == player.steamid
                             and r.freeze_end_tick <= d.tick < stop), default=None)
                if death is not None:
                    end = min(end, death + max(1, round(cfg.plan.post_death_seconds * demo.tickrate)))
                seg = replace(seg, end_tick=end)
            expanded.append(seg)
        segments = expanded
    if trim_to_kills:
        whole = {s.round_number: s for s in segments}       # what there is of each round
        segments = trim_segments(segments, event_ticks if event_ticks is not None else kills,
                                 demo.tickrate, *trim_to_kills)
        if cover:
            from dataclasses import replace
            pad = round(demo.tickrate)
            for i, seg in enumerate(segments):
                n = seg.round_number
                if n not in cover:
                    continue
                left, right = cover[n][0] - pad, cover[n][1] + pad
                if not fixed_rounds or n not in fixed_rounds:
                    left, right = min(seg.start_tick, left), max(seg.end_tick, right)
                segments[i] = replace(seg, start_tick=max(whole[n].start_tick, left),
                                      end_tick=min(whole[n].end_tick, right))
    if capture_bounds is not None:
        from dataclasses import replace
        first, stop = capture_bounds
        segments = [replace(s, start_tick=max(first, s.start_tick), end_tick=min(stop, s.end_tick))
                    for s in segments if max(first, s.start_tick) < min(stop, s.end_tick)]
    plan = Plan(str(demo_path.resolve()), demo.map_name, demo.tickrate, player, segments, chapters)
    victim_rounds(job, plan, demo)
    plan_file = job / "plan.json"
    if plan_file.exists() and load_plan(job).segments != plan.segments:
        renumber_clips(job, load_plan(job).segments, plan.segments)
    plan_file.write_text(json.dumps(plan.to_dict(), indent=2), encoding="utf-8")
    (job / "source.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    mins = plan.total_seconds() / 60
    summary = "one continuous take" if chapters else f"{player.name} played {len(segments)}"
    _log(f"{demo.map_name}: {len(demo.rounds)} rounds, {summary}; "
         f"video length about {mins:.1f} min")
    if not track.has_keys:
        _log("Note: this demo has no input data, the keyboard overlay will stay blank.")
    return plan, job


def trim_segments(segments: list[Segment], kill_ticks: list[int], tickrate: float,
                  before: float, after: float, pad: float = 1.0) -> list[Segment]:
    """Shorten each round to its kills (plus a little room); rounds without
    kills (a clutch won on the bomb) are kept whole."""
    out = []
    for sg in segments:
        ks = sorted(t for t in kill_ticks if sg.start_tick <= t <= sg.end_tick)
        if ks:
            a = max(sg.start_tick, ks[0] - round((before + pad) * tickrate))
            b = min(sg.end_tick, ks[-1] + round((after + pad) * tickrate))
            sg = Segment(sg.round_number, a, b, sg.ends_by)
        out.append(sg)
    return out


def renumber_clips(job: Path, old: list[Segment], new: list[Segment]) -> None:
    """The clip list changed (other rounds chosen). Clips are numbered by
    position, so move every recorded clip whose round is still wanted, unchanged,
    to its new number; set the others aside. Composed parts are made again (overlays
    are kept: they're named by round)."""
    clips = job / "clips"
    keep = {}
    for i, seg in enumerate(old):
        f = clips / f"clip_{i:03d}.mp4"
        if f.exists() and seg in new:
            tmp = clips / f"keep_{seg.round_number:03d}_{i:03d}.mp4"
            f.replace(tmp)
            keep[seg] = tmp
    # A shorter selection must not delete earlier takes, including clips set
    # aside after an interrupted capture. Keep them outside the active slots.
    previous = None
    for f in clips.glob("clip_*.mp4"):
        if previous is None:
            previous = Path(tempfile.mkdtemp(prefix="previous-rounds-", dir=job))
        f.rename(previous / f.name)
    for i, seg in enumerate(new):
        if seg in keep:
            keep.pop(seg).replace(clips / f"clip_{i:03d}.mp4")
    for f in keep.values():
        f.unlink()
    for f in (job / "parts").glob("*.mp4"):
        f.unlink()


def load_plan(job: Path) -> Plan:
    plan = Plan.from_dict(json.loads((job / "plan.json").read_text(encoding="utf-8")))
    if not Path(plan.demo_path).exists():
        # the work folder was moved (e.g. when videos were sorted by player): the
        # unpacked demo is in the "demos" folder next to this job
        old = Path(plan.demo_path)
        relative = Path(old.parent.name) / old.name if old.parent.parent.name == "demos" else Path(old.name)
        moved = job.parent / "demos" / relative
        if moved.exists():
            plan.demo_path = str(moved.resolve())
    return plan


def load_victims(job: Path, demo=None) -> list[tuple[int, str]]:
    """Kill tick and victim ID, loading old jobs from the demo once when needed."""
    path = job / "victims.json"
    if path.exists():
        return [(int(tick), str(steamid)) for tick, steamid in json.loads(path.read_text(encoding="utf-8"))]
    plan = load_plan(job)
    if demo is None:
        demo = load_demo(plan.demo_path)
    victim_rounds(job, plan, demo)
    victims = [(d.tick, d.victim_steamid) for d in demo.deaths
               if d.attacker_steamid == plan.player.steamid and d.is_frag()]
    path.write_text(json.dumps(victims), encoding="utf-8")
    return victims


def victim_limits(demo) -> dict:
    """Playable rounds and first deaths, independent of the selected weapons."""
    from .demo import event_round_end
    rounds = {}
    for r in demo.rounds:
        end = min(demo.last_tick, event_round_end(demo, r))
        deaths = {}
        for d in demo.deaths:
            if r.freeze_end_tick <= d.tick < end:
                deaths[d.victim_steamid] = min(deaths.get(d.victim_steamid, d.tick), d.tick)
        rounds[str(r.number)] = {"start": r.freeze_end_tick, "end": end, "deaths": deaths}
    return rounds


def victim_rounds(job: Path, plan: Plan, demo=None) -> dict:
    """Cache the playable round and each opponent's first death independently of the main edit."""
    path = job / "victim-rounds.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if demo is None:
        # Jobs created before this index existed.
        demo = load_demo(plan.demo_path)
    rounds = victim_limits(demo)
    temp = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        temp.write_text(json.dumps(rounds), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return rounds


def load_track(job: Path) -> Track:
    hud = pd.read_pickle(job / "hud.pkl") if (job / "hud.pkl").exists() else None
    utility = None
    if (job / "utility.pkl").exists():
        with open(job / "utility.pkl", "rb") as f:
            utility = pickle.load(f)
    return Track(pd.read_pickle(job / "positions.pkl"), pd.read_pickle(job / "keys.pkl"), hud, utility)


def load_meta(job: Path) -> dict:
    f = job / "meta.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


# --- overlays -----------------------------------------------------------------

def _renderers(cfg: Config, plan: Plan, *, placeholder: bool):
    scale = cfg.record.height / 1080
    o = cfg.overlay
    minimap = keyboard = hud = None
    if placeholder and o.minimap:
        try:
            assets = get_map(plan.map_name)
            minimap = MinimapRenderer(assets.info, assets.radar, assets.radar_lower,
                                      size=int(o.minimap_size * scale), show_enemies=o.show_enemies,
                                      place_label=o.place_label, show_utility=o.utility)
        except RuntimeError as e:
            _log(f"Minimap disabled: {e}")
    if o.keyboard:
        keyboard = KeyboardRenderer(scale=o.keyboard_scale * scale, bindings=o.key_bindings)
    if o.hud and cfg.record.game_hud == "killfeed":
        hud = HudRenderer(cfg.record.width, scale)
    elif o.player_bar and cfg.record.game_hud == "full":
        hud = PlayerBarRenderer(scale)
    return minimap, keyboard, hud


def static_images(cfg: Config, job: Path) -> dict[str, Path]:
    """Crosshair and scope PNGs, drawn once per job."""
    out_dir = job / "overlays"
    out_dir.mkdir(parents=True, exist_ok=True)
    scale = cfg.record.height / 1080
    imgs = {}
    if cfg.record.game_hud != "killfeed":
        return imgs  # the game draws its own crosshair and scope
    if cfg.overlay.crosshair:
        imgs["crosshair"] = crosshair_png(out_dir / "crosshair.png", scale)
    if cfg.overlay.scope:
        imgs["scope"] = scope_png(out_dir / "scope.png", cfg.record.width, cfg.record.height,
                                  opaque_surround=hlae.quality_matches(job, cfg.record, placeholder=True))
    return imgs


def make_overlays(cfg: Config, job: Path, clips: list[Path] | None = None) -> list[dict[str, Path]]:
    """Render overlays for each clip, matched to the recorded clip's real
    start tick and length when a recording exists."""
    plan, track = load_plan(job), load_track(job)
    placeholder = hlae.quality_matches(job, cfg.record, placeholder=True)
    minimap, keyboard, hud = _renderers(cfg, plan, placeholder=placeholder)
    if keyboard is not None and not track.has_keys:
        keyboard = None
        _log("No input data for this POV. 已略过没有动作数据的按键层。")
    kf = job / "kills.json"
    kills = [(int(t), bool(hs)) for t, hs in json.loads(kf.read_text())] if kf.exists() else []
    starts = hlae.actual_starts(job)
    out_dir = job / "overlays"
    results = []
    for i, seg in enumerate(plan.segments):
        cid = hlae.clip_id(seg)
        start = starts.get(cid, float(seg.start_tick))
        frames = None
        if clips is not None and clips[i].exists():
            frames = probe(clips[i], cfg.compose.ffmpeg).frames
        done = out_dir / f"{cid}.done"
        stem = out_dir / cid
        stamp = (f"{start}+{frames}@{cfg.record.fps}/{cfg.record.width}x{cfg.record.height} {cfg.overlay} "
                 f"{cfg.record.game_hud} {placeholder} {keyboard is not None} v6")
        if keyboard is not None:
            # Rebuild layers that predate the walk key. The recorded POV is still valid.
            stamp += " keyboard-mouse-v2"
        renderers = {"minimap": minimap, "keyboard": keyboard, "hud": hud}
        layers = {k: Path(f"{stem}_{k}.mov") for k, renderer in renderers.items() if renderer is not None}
        if cfg.record.game_hud == "killfeed" and (cfg.overlay.crosshair or cfg.overlay.scope):
            layers["static"] = Path(f"{stem}_static.json")
        if not (done.exists() and done.read_text() == stamp and all(p.is_file() for p in layers.values())):
            _log(f"Overlays {i + 1}/{len(plan.segments)} (round {seg.round_number})")
            # A failed rewrite must not leave the previous settings marked complete.
            done.unlink(missing_ok=True)
            layers = render_segment(plan, seg, track, out_dir, cfg.record.fps, minimap, keyboard,
                                    cfg.overlay.sync_offset_frames, cfg.compose.ffmpeg,
                                    start_tick=start, frames=frames, hud=hud, kills=kills)
            done.write_text(stamp)
        else:
            layers["static"] = Path(f"{stem}_static.json")
        results.append(layers)
    return results


# --- record -------------------------------------------------------------------

def make_placeholder_clips(cfg: Config, job: Path) -> list[Path]:
    """Grey test clips of the exact recorded length, for checking overlays
    and the whole pipeline on a machine without CS2."""
    plan = load_plan(job)
    clips_dir = job / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    fps, w, h = cfg.record.fps, cfg.record.width, cfg.record.height
    out = []
    for i, seg in enumerate(plan.segments):
        p = clips_dir / f"clip_{i:03d}.mp4"
        if not p.exists():
            _log(f"Test clip {i + 1}/{len(plan.segments)}")
            n = frame_count(seg.start_tick, seg.end_tick, plan.tickrate, fps)
            subprocess.run([
                cfg.compose.ffmpeg, "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", f"color=c=0x3a3f47:s={w}x{h}:r={fps}",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-frames:v", str(n), "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", str(p)], check=True)
        out.append(p)
    return out


def make_intro_clip(cfg: Config, job: Path, clips: list[Path]) -> Path | None:
    c = cfg.intro
    if not c.enabled:
        return None
    plan, meta = load_plan(job), load_meta(job)
    teams = [TeamStats(t["name"], t["score"], [PlayerStats(**p) for p in t["players"]])
             for t in meta.get("teams", [])]
    fields = {"player": plan.player.name, "map": pretty_map(plan.map_name),
              "date": c.date or meta.get("date", ""), "width": cfg.record.width,
              "height": cfg.record.height}
    out = job / "parts" / "intro.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    if c.image.strip().lower() == "auto":
        image = faceit_screenshot(cfg, job, meta.get("faceit_match") or faceit.match_id(plan.demo_path))
    else:
        image = resolve_intro_image(c.image)
    fields["date"] = c.date or intro_date(cfg, job, meta)
    info = IntroInfo(c.title.format(**fields), c.subtitle.format(**fields), plan.player.steamid, teams)
    _log("Making intro" + (f" from {image.name}" if image else "") + " ...")
    return make_intro(info, out, (cfg.record.width, cfg.record.height), cfg.record.fps, c.seconds,
                      cfg.compose, clips[0] if clips else None, screenshot=image)


_DATE_DIRECTIVE = re.compile(r"%[-#]?[A-Za-z%]")


def format_date(when: datetime.datetime, pattern: str) -> str:
    """strftime that keeps the text between the directives as written. Python 3.11 on
    Windows cannot pass characters outside the system code page through strftime, so
    "%Y年" failed on an English system."""
    return _DATE_DIRECTIVE.sub(lambda found: when.strftime(found.group()), pattern)


def intro_date(cfg: Config, job: Path, meta: dict) -> str:
    """FACEIT match start in local time if known, else the demo file's date."""
    f = job / "faceit_match.json"
    if f.exists():
        try:
            t = faceit.match_time(json.loads(f.read_text(encoding="utf-8")), cfg.intro.timezone)
            if t is not None:
                return format_date(t, cfg.intro.date_format)
        except Exception as e:
            _log(f"Note: could not read the match time ({e})")
    return meta.get("date", "")


def faceit_screenshot(cfg: Config, job: Path, mid: str | None) -> Path | None:
    """Screenshot of the FACEIT match room (kept for later runs); None if not possible."""
    if not mid:
        return None
    shot, info = job / "faceit_room.png", job / "faceit_match.json"
    if shot.exists() and info.exists():
        return shot
    _log(f"Taking a screenshot of the FACEIT match room {mid} ...")
    try:
        return faceit.screenshot_room(mid, shot, (cfg.record.width, cfg.record.height),
                                      headless=not cfg.intro.show_browser, info_out=info)
    except Exception as e:
        _log(f"Note: FACEIT screenshot failed, using the scoreboard card instead ({e})")
        return None


IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def resolve_intro_image(spec: str) -> Path | None:
    """'' = none; 'latest' = newest image in Pictures\\Screenshots; otherwise a file path."""
    if not spec:
        return None
    if spec.lower() == "latest":
        folders = [Path.home() / "Pictures" / "Screenshots", Path.home() / "OneDrive" / "Pictures" / "Screenshots",
                   Path.home() / "Pictures" / "屏幕截图"]
        found = [f for d in folders if d.is_dir() for f in d.iterdir() if f.suffix.lower() in IMAGE_TYPES]
        if not found:
            raise RuntimeError("No screenshot found in Pictures\\Screenshots. Give the image path instead.")
        return max(found, key=lambda f: f.stat().st_mtime)
    p = Path(spec).expanduser()
    if not p.is_file():
        raise RuntimeError(f"Intro image not found: {p}")
    return p


def make_video(cfg: Config, job: Path, clips: list[Path]) -> Path:
    cfg.record.limit_output()
    plan = load_plan(job)
    if plan.continuous_rounds:
        if len(clips) != 1:
            raise ValueError("Missing continuous match recording.")
        if not hlae.quality_matches(job, cfg.record, placeholder=True):
            hlae.check_match_clip(job, plan, clips[0], cfg.compose.ffmpeg, cfg.record.fps)
    refresh_frag_index(job, plan)
    layers = make_overlays(cfg, job, clips)
    intro = make_intro_clip(cfg, job, clips)
    hl = highlights.load(job / "highlights.json")
    titles = {sg.round_number: highlights.chapter_title(sg.round_number, hl.get(sg.round_number),
                                                         cfg.compose.chapter_lang)
              for sg in (plan.continuous_rounds or plan.segments)}
    final = compose(plan, job, clips, layers, cfg.record.fps, cfg.compose,
                    size=(cfg.record.width, cfg.record.height), intro=intro,
                    static_images=static_images(cfg, job), titles=titles)
    final = publish(cfg, job, final)
    make_extras(cfg, job, plan, clips, final, intro)
    return final


def make_extras(cfg: Config, job: Path, plan: Plan, clips: list[Path], final: Path,
                intro: Path | None) -> None:
    """Highlight cut and upload kit; a failure here never loses the main video."""
    from . import extras
    if cfg.highlights.enabled:
        try:
            _log("Cutting the highlights ...")
            parts = [job / "parts" / f"part_{i:03d}.mp4" for i in range(len(plan.segments))]
            hv = extras.make_highlight_video(cfg, job, plan, parts, intro)
            if hv:
                _log(f"Highlights: {hv.resolve()}")
            else:
                _log("Note: no kills in the recorded rounds, so no highlight video.")
        except Exception as e:
            _log(f"Note: highlight video failed ({e})")
    if cfg.upload.enabled:
        try:
            _log("Making the cover and description ...")
            cover, desc = extras.make_upload_kit(cfg, job, plan, clips, final,
                                                 cfg.intro.date or intro_date(cfg, job, load_meta(job)))
            _log(f"Cover: {cover.resolve()}")
            _log(f"Description: {desc.resolve()}")
        except Exception as e:
            _log(f"Note: cover/description failed ({e})")


def make_recording(cfg: Config, job: Path, placeholder: bool = False) -> list[Path]:
    cfg.record.limit_output()
    if placeholder:
        hlae.prepare_quality_cache(job, cfg.record, placeholder=True)
        return make_placeholder_clips(cfg, job)
    return hlae.record(load_plan(job), job, cfg.record, cfg.compose.ffmpeg)


# --- all ----------------------------------------------------------------------

def run(cfg: Config, demo: str | Path, player: str, placeholder: bool = False,
        rounds: set[int] | None = None) -> Path:
    _, job = make_plan(cfg, demo, player, rounds)
    clips = make_recording(cfg, job, placeholder)
    final = make_video(cfg, job, clips)
    _log(f"Done: {final.resolve()}")
    return final
