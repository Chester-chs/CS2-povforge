"""Chronological first-person event reels, validated before recording starts."""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import subprocess
from pathlib import Path
import shutil

from . import cut_rules, pipeline, effects
from .demo import load_demo, unpack_demo, round_sides, event_round_end
from .hlae import actual_starts, cached_round_start, clip_id
from .media import frame_window, probe


@dataclass(frozen=True)
class View:
    demo: str
    steamid: str
    round: int
    start_tick: int
    end_tick: int
    event_ticks: tuple[int, ...]
    kill_ticks: tuple[int, ...]


def first_person_kills(deaths, sides=None) -> list:
    """Kills in one round for which the attacker still has their own POV."""
    died = {}
    for d in deaths:
        died[d.victim_steamid] = min(d.tick, died.get(d.victim_steamid, d.tick))
    return [d for d in deaths if d.is_frag(sides)
            and d.tick <= died.get(d.attacker_steamid, float('inf'))]


def selection_groups(items):
    """Combine predicates for the same POV or ordered duel, preserving selection order."""
    groups = {}
    for item in dict.fromkeys(items):
        key = item.demo, item.steamid, item.round, item.opponent if item.mode == "duel" else ""
        groups.setdefault(key, []).append(item)
    return groups.values()


def select_kills(filters, candidates, deaths, side):
    """Return matching POV kills and the ticks a weapon cut must avoid.

    A successful selection without weapons still admits the whole round (None).
    Keep each weapon/trait pair intact when taking the union of multiple selections.
    """
    selected = [d for d in candidates if any(f.matches(d) for f in filters)]
    unrestricted = [f for f in filters if not f.weapons]
    if len(unrestricted) == len(filters) or any(
            not f.filtered or any(f.matches(d) for d in selected) for f in unrestricted):
        return selected, None
    item = filters[0]
    players = (item.steamid, item.opponent) if item.mode == "duel" else (item.steamid,)
    # Include posthumous frags and, in a duel, other fights by either participant.
    excluded = [d.tick for d in deaths if d.attacker_steamid in players and d.is_frag(side) and d not in selected]
    return cut_rules.separable(selected, excluded), excluded


def shot_bounds(start, stop, first, last, excluded, rate):
    """Intersect the round or trial limits with the nearest excluded kills."""
    if excluded:
        left, right = cut_rules.weapon_bounds(first, last, excluded, rate)
        if left is not None:
            start = max(start, left)
        if right is not None:
            stop = min(stop, right)
    return start, stop


def _close_kill_view(view, cut, death, round_stop, rate):
    """End a kill shot at `cut`. When the player dies after its last kill and before that
    cut, or shortly after it, the shot stays until they have fallen instead."""
    last = view.kill_ticks[-1]
    if death is not None and last <= death < round_stop and death <= cut + round(cut_rules.DEATH_AFTER_CUT * rate):
        # Include the death as a required recording anchor, including for old caches.
        return replace(view, end_tick=min(round_stop, death + max(1, round(cut_rules.DEATH_TAIL * rate))),
                       event_ticks=tuple(sorted(set((*view.event_ticks, death)))))
    return replace(view, end_tick=min(round_stop, cut))


def _open_round(view, round_start, rate, deaths, motion):
    """A round's first shot opens at least ROUND_LEAD seconds before its first event, at the
    start lead_in picks (never later than the pace would have started it)."""
    from .lead_in import choose_start
    start = choose_start(view.event_ticks[0], round_start, rate, deaths, motion)
    return replace(view, start_tick=max(round_start, min(view.start_tick, start)))


def _open_and_close(views, rounds) -> None:
    """Let the last shot of the whole video play out (each round's opening is set where the
    round is planned). `rounds`: (demo, player, round) -> (last shot's exclusive limit,
    the player's death or None, tickrate)."""
    last = views[-1]
    stop, death, rate = rounds[last.demo, last.steamid, last.round]
    cut = last.kill_ticks[-1] + max(1, round(cut_rules.LAST_TAIL * rate))
    views[-1] = _close_kill_view(last, cut, death, stop, rate)


def _without_quiet(view, rate, mode) -> list[View]:
    """The shot in the parts that stay when its quiet stretches are skipped. A death that only
    ends a kill shot is no event of its own; in kills and deaths it is one."""
    parts = cut_rules.without_quiet(view.start_tick, view.end_tick,
                                    view.kill_ticks if mode == "kill_events" else view.event_ticks, rate)
    if len(parts) == 1:
        return [view]
    out = []
    for start, end in parts:
        start, end = round(start), round(end)
        out.append(replace(view, start_tick=start, end_tick=end,
                           event_ticks=tuple(t for t in view.event_ticks if start <= t < end),
                           kill_ticks=tuple(t for t in view.kill_ticks if start <= t < end)))
    return out


def _skip_quiet(views, sources, mode):
    return [part for v in views for part in _without_quiet(v, sources[v.demo][0].tickrate, mode)]


def duel_events(demo, sides: dict) -> list[dict]:
    """Only opposing-team kills; halftime CT/T changes are resolved per round."""
    out = []
    for r in demo.rounds:
        side = sides.get(r.number, {})
        deaths = [d for d in demo.deaths if r.freeze_end_tick <= d.tick < event_round_end(demo, r)]
        for d in sorted(first_person_kills(deaths), key=lambda x: x.tick):
            if (r.freeze_end_tick <= d.tick < event_round_end(demo, r)
                    and side.get(d.attacker_steamid) in (2, 3)
                    and side.get(d.victim_steamid) in (2, 3)
                    and side[d.attacker_steamid] != side[d.victim_steamid]):
                out.append({"round": r.number, "tick": d.tick,
                            "attacker": d.attacker_steamid, "victim": d.victim_steamid})
    return out


def load_sources(cfg, items, *, include_sides=False) -> dict:
    sources = {}
    for item in items:
        if item.demo in sources:
            continue
        path = unpack_demo(item.demo, pipeline.work_root(cfg) / "demos")
        data = load_demo(path)
        needs_sides = include_sides or any(i.demo == item.demo and i.mode in ("duel", "coop") for i in items)
        sides = round_sides(path, data.rounds) if needs_sides else {}
        sources[item.demo] = data, sides
    return sources


def select_views(items, sources: dict, before: float, after: float, motion=None,
                 skip_quiet: bool = False) -> list[View]:
    """The shots of an event reel in their final order. ``motion(demo, steamid)`` gives the
    player's lead_in.Motion (or None) to choose where each round opens. A weapon selection
    uses a fixed opening and splits at every excluded frag. With ``skip_quiet`` a shot comes in parts,
    without its long stretches between two events (a duel's shots have one event each)."""
    if not items or len({i.mode for i in items}) != 1:
        raise ValueError("Use one content mode per reel.")
    demo_order = {name: i for i, name in enumerate(dict.fromkeys(it.demo for it in items))}
    mode = items[0].mode
    ordered = sorted(items, key=lambda i: (demo_order[i.demo], i.round))
    views, rounds = [], {}
    for filters in selection_groups(ordered):
        item = filters[0]
        data, sides = sources[item.demo]
        ids = {p.steamid for p in data.players}
        r = next((r for r in data.rounds if r.number == item.round), None)
        if r is None or item.steamid not in ids:
            raise ValueError("The selected player or round is absent from this demo.")
        round_stop = event_round_end(data, r)
        deaths = sorted((d for d in data.deaths if r.freeze_end_tick <= d.tick < round_stop), key=lambda d: d.tick)
        first_of_round = len(views)
        death = next((d.tick for d in deaths if d.victim_steamid == item.steamid), None)
        side = sides.get(item.round, {})
        own_kills = first_person_kills(deaths, side)
        # A saved queue from an older version may include a round solely for a team kill.
        friendly_only = any(d.attacker_steamid == item.steamid and d.victim_steamid != item.steamid
                            and not d.is_frag(side) for d in deaths)
        if mode == "duel":
            if (item.opponent not in ids or item.opponent == item.steamid
                    or side.get(item.steamid) not in (2, 3) or side.get(item.opponent) not in (2, 3)
                    or side[item.steamid] == side[item.opponent]):
                raise ValueError("Duel players must be on confirmed opposing teams in each selected round.")
            ds = [d for d in deaths if {d.attacker_steamid, d.victim_steamid} == {item.steamid, item.opponent}]
            supported = [d for d in ds if d in own_kills]
        else:
            ds = [d for d in deaths if (mode == "kills_deaths" and d.victim_steamid == item.steamid)
                  or (d.attacker_steamid == item.steamid and d.is_frag(side))]
            supported = [d for d in ds if d.victim_steamid == item.steamid or d in own_kills]
        if len(supported) != len(ds):
            from .reel import _log
            _log(f"Round {item.round}: skipped {len(ds) - len(supported)} posthumous kills; "
                 "the attacker's own first-person view is unavailable.")
        if not supported:
            if any(f.weapons for f in filters) or (friendly_only and mode in ("kill_events", "kills_deaths")):
                continue
            raise ValueError(f"Round {item.round} has no first-person events for the selected content mode.")

        kills = supported if mode == "duel" else [d for d in supported if d.victim_steamid != item.steamid]
        selected, excluded = select_kills(filters, kills, deaths, side)
        if not selected and all(f.filtered for f in filters):
            continue
        if mode == "duel":
            groups = [[d] for d in selected]
        elif excluded is None:
            groups = [supported]
        else:
            # A death is kept on its own side of an intervening excluded kill. It cannot
            # qualify a round by itself or extend a shot across that kill.
            kept = [d for d in supported if d in selected
                    or (d.victim_steamid == item.steamid and d.tick not in excluded)]
            groups = cut_rules.weapon_groups(kept, excluded)

        players = (item.steamid, item.opponent) if mode == "duel" else (item.steamid,)
        rate = data.tickrate
        for events in groups:
            first, last = events[0].tick, events[-1].tick
            left, right = shot_bounds(r.freeze_end_tick, round_stop, first, last, excluded, rate)
            for sid in players:
                view = View(item.demo, sid, item.round,
                            max(left, int(first - before * rate)),
                            min(right, max(last + 1, int(last + after * rate))),
                            tuple(sorted({d.tick for d in events})),
                            tuple(d.tick for d in events if d.attacker_steamid == sid and d.victim_steamid != sid))
                if len(views) == first_of_round:
                    if excluded is None:
                        view = _open_round(view, left, rate, [d.tick for d in deaths],
                                           motion(item.demo, sid) if motion else None)
                    else:
                        start = cut_rules.weapon_opening(first, r.freeze_end_tick, rate)
                        view = replace(view, start_tick=max(left, min(view.start_tick, start)))
                if mode == "kill_events":
                    cut = min(view.end_tick, last + max(1, round(cut_rules.KILL_TAIL * rate)))
                    view = _close_kill_view(view, cut, death, right, rate)
                    rounds[item.demo, sid, item.round] = right, death, rate
                views.append(view)
    if views and mode == "kill_events":
        _open_and_close(views, rounds)
    if skip_quiet and mode != "duel":
        views = _skip_quiet(views, sources, mode)
    return views


def _motion_loader(sources: dict):
    """motion(demo, steamid) for select_views: the player's view and buttons, read from the
    demo once per player; None when the demo can't give them (the opening then uses only the
    round's start and the deaths)."""
    from .lead_in import motion_from_demo
    found = {}

    def motion(demo, steamid):
        if (demo, steamid) not in found:
            path = getattr(sources[demo][0], "path", None)
            if not path or not Path(path).is_file():
                found[demo, steamid] = None
                return None
            from .reel import _log
            _log(f"Reading view data of {Path(path).name} to choose where rounds open ...")
            try:
                found[demo, steamid] = motion_from_demo(path, steamid)
            except (KeyboardInterrupt, SystemExit):
                raise
            except BaseException as e:   # a reel must not fail on a nicer opening (demoparser2 panics)
                from .reel import _log
                _log(f"Note: choosing where rounds open without view data ({type(e).__name__}).")
                found[demo, steamid] = None
        return found[demo, steamid]
    return motion


def cut_view(view: View, plan, clip: Path, actual: float, duration: float) -> tuple:
    seg = next((s for s in plan.segments if s.round_number == view.round), None)
    if seg is None:
        raise ValueError("No recorded segment covers the selected event.")
    a = max(0.0, (max(view.start_tick, seg.start_tick) - actual) / plan.tickrate)
    b = min(duration, (min(view.end_tick, seg.end_tick) - actual) / plan.tickrate)
    times = [(t - actual) / plan.tickrate for t in view.event_ticks]
    if b <= a or any(t < a or t >= b for t in times):
        raise ValueError("The recording does not contain the selected event; record it again.")
    kills = [(t - actual) / plan.tickrate - a for t in view.kill_ticks]
    return clip, a, b, [k for k in kills if 0 <= k <= b - a]


def run_events(cfg, title, items, placeholder=False, fx=None, *, trial_views=None):
    from . import reel
    job_suffix = "events-native-preview" if placeholder else "events-native"
    filtered = any(item.weapons for item in items)
    lessons = None
    fx = effects.normalize(fx) if trial_views and items[0].mode == "kills" else effects.for_event_reel(fx)
    effects.check_music(fx)
    if items and items[0].mode == "duel":
        fx["camera"]["victim"] = False
    pace = effects.pace_seconds(fx, cfg.highlights.before, cfg.highlights.after)
    if trial_views is None:
        sources = load_sources(cfg, items)
        # Validate every source before launching CS2.
        if any(item.mode == "utility" for item in items):
            from . import utility
            views, lessons = utility.plan_throws(items, sources, cfg.overlay.key_bindings)
            fx = effects.normalize({})
        else:
            views = select_views(items, sources, *pace, motion=_motion_loader(sources))
        if fx["skip_quiet"] and items[0].mode != "duel":
            whole = len(views)
            views = _skip_quiet(views, sources, items[0].mode)
            reel.log_skipped(len(views) - whole)
    else:
        sources, views = trial_views
    if not views:
        raise ValueError('No first-person events match the selected weapon and kill type filter.')
    # The shot a kill-POV video closes with reaches further than the pace allows; so does
    # each round's opening (lead_in), which every recording below is made to cover.
    closed = views[-1] if trial_views is None and items[0].mode == "kill_events" else None
    grouped = {}
    for view in views:
        grouped.setdefault((view.demo, view.steamid), []).append(view)
    spans, contexts = {}, {}
    for n, ((demo, sid), wanted) in enumerate(grouped.items(), 1):
        if items[0].mode == "utility":
            from .utility import verify_source
            verify_source(items[0])
        reel._log(f"Reel source {n}/{len(grouped)}: {Path(demo).name}")
        remaining = {v.round for v in wanted}

        def collect(job, plan, clips, *, cached_events=False, whole_match=False):
            starts = actual_starts(job)
            for i, seg in enumerate(plan.segments):
                if seg.round_number not in remaining or i >= len(clips) or not clips[i].exists():
                    continue
                if cached_events or whole_match:
                    actual = cached_round_start(job, seg, starts)
                    if actual is None:
                        continue
                else:
                    actual = starts.get(clip_id(seg), float(seg.start_tick))
                try:
                    info = probe(clips[i], cfg.compose.ffmpeg)
                except (OSError, subprocess.SubprocessError, ValueError, IndexError, KeyError):
                    if not (filtered or lessons) or not (whole_match or cached_events):
                        raise
                    reel._log(f"Round {seg.round_number}: skipped an unreadable cached take.")
                    continue
                duration = info.frames / info.fps if getattr(info, 'fps', 0) else info.duration
                group = [v for v in wanted if v.round == seg.round_number]
                edge = 2 * plan.tickrate / cfg.record.fps
                first = max(seg.start_tick, actual)
                stop = min(seg.end_tick, actual + duration * plan.tickrate)

                def late(v):
                    return first > v.start_tick + edge

                def short(v):       # a shorter death hold is allowed, if the death itself is on screen
                    return (lessons is not None or v.event_ticks[-1] in v.kill_ticks) and stop < v.end_tick - edge
                if cached_events:
                    # Other event selections may start late or end mid-action.
                    if any(late(v) or short(v) for v in group):
                        continue
                elif whole_match and any(late(v) or ((filtered or lessons is not None or v == closed) and short(v))
                                         for v in group):
                    # A whole-match recording stops soon after the round: record this round again
                    # when the video's last shot needs more than it holds, or a round's opening
                    # starts before it.
                    continue
                try:
                    cuts = {v: cut_view(v, plan, clips[i], actual, duration) for v in group}
                except ValueError:
                    continue
                if lessons is not None:
                    # The last crosshair adjustment can precede projectile creation
                    # by several ticks. A take with only the projectile isn't enough.
                    if any(first > row["motion"]["aim_tick"] + edge or short(v)
                           for v in group for row in lessons[v]):
                        if whole_match or cached_events:
                            continue
                        raise ValueError("原录像未覆盖完整投掷，请补录。 Recording misses the lineup or effect.")
                if filtered and getattr(info, "fps", 0):
                    try:
                        for v, (_, a, b, _) in cuts.items():
                            required = [(t - actual) / plan.tickrate - a for t in v.event_ticks]
                            frame_window(info, a, b, required)
                    except ValueError:
                        if cached_events or whole_match:
                            continue  # Another recording can have a different frame origin.
                        raise
                # Accept a complete round from a single tick clock, including on retry.
                if not filtered and lessons is None:
                    pipeline.refresh_frag_index(job, plan, sources[demo][0])
                spans.update(cuts)
                contexts[(demo, sid, seg.round_number)] = job, plan
                remaining.remove(seg.round_number)

        full = pipeline.whole_match_job(cfg, demo, sid)
        if full is not None:
            plan = pipeline.load_plan(full)
            collect(full, plan, [full / 'clips' / f'clip_{i:03d}.mp4' for i in range(len(plan.segments))],
                    whole_match=True)
        if remaining and (trial_views or items[0].mode in ("kill_events", "kills_deaths", "utility")):
            cache_suffix = "reel" if items[0].mode == "kills" else job_suffix
            for job in pipeline.recording_jobs(cfg, demo, sid, suffix=cache_suffix):
                plan = pipeline.load_plan(job)
                collect(job, plan, [job / 'clips' / f'clip_{i:03d}.mp4' for i in range(len(plan.segments))],
                        cached_events=True)
                if not remaining:
                    break
        if remaining:
            ticks = sorted({t for v in wanted if v.round in remaining for t in v.event_ticks})
            if trial_views:
                start = min(v.start_tick for v in wanted)
                stop = max(v.end_tick for v in wanted)
                if filtered:
                    # The recorder starts on a rendered frame, potentially a
                    # fractional tick late. These handles never enter cut_view.
                    pad = max(1, math.ceil(2 * sources[demo][0].tickrate / cfg.record.fps))
                    start, stop = max(0, start - pad), stop + pad
                plan, job = pipeline.make_plan(cfg, demo, sid, remaining.copy(), job_suffix=job_suffix+"-trial",
                                               event_ticks=ticks, capture_bounds=(start, stop))
            else:
                cover = {}
                for v in wanted:        # every shot, each round's longer opening included
                    if v.round in remaining:
                        a, b = cover.get(v.round, (v.start_tick, v.end_tick))
                        cover[v.round] = min(a, v.start_tick), max(b, v.end_tick)
                options = {"fixed_rounds": set(cover)} if lessons is not None else {}
                plan, job = pipeline.make_plan(cfg, demo, sid, remaining.copy(), job_suffix=job_suffix,
                                               trim_to_kills=pace, event_ticks=ticks, cover=cover or None, **options)
            if items[0].mode == "utility":
                verify_source(items[0])
            collect(job, plan, pipeline.make_recording(cfg, job, placeholder))
    if any(v not in spans for v in views):
        raise RuntimeError("Some selected events are missing from the recordings; no incomplete reel was published.")
    windows = {}
    for v in views:
        windows.setdefault((v.demo, v.steamid, v.round), []).append(spans[v])
    if lessons is not None:
        from .utility_video import render
        verify_source(items[0])
        return render(cfg, title, views, lessons, spans, windows, contexts, sources[items[0].demo])
    work = pipeline.work_root(cfg)
    from .compose import safe_filename
    try:
        # Preserve encounter A/B order even when recording sessions group players.
        trial_camera = {"trial_replay_tick": views[0].event_ticks[0]} if trial_views else {}
        order = reel._camera_order(cfg, title, items, windows, contexts, fx, placeholder, demo_sources=sources,
                                   ordered_spans=[((v.demo, v.steamid, v.round), spans[v]) for v in views],
                                   **trial_camera)
        return (reel._plain_join(cfg, title, order) if effects.is_plain(fx)
                else reel._with_effects(cfg, title, order, fx))
    finally:
        for folder in ('camera pieces', 'reel pieces'):
            shutil.rmtree(work / folder / safe_filename(title), ignore_errors=True)
