"""Chronological first-person event reels, validated before recording starts."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import shutil

from . import cut_rules, pipeline, effects
from .demo import load_demo, prepare_demo, round_sides, event_round_end
from .hlae import actual_starts, clip_id
from .media import probe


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


def _close_kill_view(view, cut, death, round_stop, rate):
    """End a kill shot at `cut`. When the player dies after its last kill and before that
    cut, or shortly after it, the shot stays until they have fallen instead."""
    last = view.kill_ticks[-1]
    if death is not None and last <= death <= cut + round(cut_rules.DEATH_AFTER_CUT * rate):
        # Include the death as a required recording anchor, including for old caches.
        return replace(view, end_tick=min(round_stop, death + max(1, round(cut_rules.DEATH_TAIL * rate))),
                       event_ticks=tuple(sorted(set((*view.event_ticks, death)))))
    return replace(view, end_tick=min(round_stop, cut))


def _finish_kill_views(views, death, round_stop, rate):
    """Trim only after merging kills so the middle of a multikill stays continuous.
    Only the last shot of a round can run into the player's death."""
    for i, view in enumerate(views):
        cut = min(view.end_tick, view.kill_ticks[-1] + max(1, round(cut_rules.KILL_TAIL * rate)))
        views[i] = _close_kill_view(view, cut, death if i == len(views) - 1 else None, round_stop, rate)


def _open_round(view, round_start, rate, deaths, motion):
    """A round's first shot opens at least ROUND_LEAD seconds before its first event, at the
    start lead_in picks (never later than the pace would have started it)."""
    from .lead_in import choose_start
    start = choose_start(view.event_ticks[0], round_start, rate, deaths, motion)
    return replace(view, start_tick=max(round_start, min(view.start_tick, start)))


def _open_and_close(views, rounds) -> None:
    """Let the last shot of the whole video play out (each round's opening is set where the
    round is planned). `rounds`: (demo, player, round) -> (first usable tick, round stop, the
    player's death or None, tickrate)."""
    last = views[-1]
    _, stop, death, rate = rounds[last.demo, last.steamid, last.round]
    cut = last.kill_ticks[-1] + max(1, round(cut_rules.LAST_TAIL * rate))
    views[-1] = _close_kill_view(last, cut, death, stop, rate)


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
        path = prepare_demo(item.demo, pipeline.work_root(cfg) / "demos")
        data = load_demo(path)
        needs_sides = include_sides or any(i.demo == item.demo and i.mode in ("duel", "coop") for i in items)
        sides = round_sides(path, data.rounds) if needs_sides else {}
        sources[item.demo] = data, sides
    return sources


def select_views(items, sources: dict, before: float, after: float, motion=None) -> list[View]:
    """The shots of an event reel in their final order. ``motion(demo, steamid)`` gives the
    player's lead_in.Motion (or None) to choose where each round opens; without it only the
    round's start and the deaths are used."""
    if not items or len({i.mode for i in items}) != 1:
        raise ValueError("Use one content mode per reel.")
    demo_order = {name: i for i, name in enumerate(dict.fromkeys(it.demo for it in items))}
    ordered = sorted(dict.fromkeys(items), key=lambda i: (demo_order[i.demo], i.round))
    views, rounds = [], {}
    for item in ordered:
        data, sides = sources[item.demo]
        ids = {p.steamid for p in data.players}
        r = next((r for r in data.rounds if r.number == item.round), None)
        if r is None or item.steamid not in ids:
            raise ValueError("The selected player or round is absent from this demo.")
        round_stop = event_round_end(data, r)
        ds = sorted((d for d in data.deaths if r.freeze_end_tick <= d.tick < round_stop), key=lambda d: d.tick)
        round_deaths = [d.tick for d in ds]
        first_of_round = len(views)
        death = next((d.tick for d in ds if d.victim_steamid == item.steamid), None)
        side = sides.get(item.round, {})
        own_kills = first_person_kills(ds, side)
        # A saved queue from an older version may include a round solely for a team kill.
        friendly_only = any(d.attacker_steamid == item.steamid and d.victim_steamid != item.steamid
                            and not d.is_frag(side) for d in ds)
        if item.mode == "duel":
            if (item.opponent not in ids or item.opponent == item.steamid
                    or side.get(item.steamid) not in (2, 3) or side.get(item.opponent) not in (2, 3)
                    or side[item.steamid] == side[item.opponent]):
                raise ValueError("Duel players must be on confirmed opposing teams in each selected round.")
            ds = [d for d in ds if {d.attacker_steamid, d.victim_steamid} == {item.steamid, item.opponent}]
            supported = [d for d in ds if d in own_kills]
        else:
            ds = [d for d in ds if (item.mode == "kills_deaths" and d.victim_steamid == item.steamid)
                  or (d.attacker_steamid == item.steamid and d.is_frag(side))]
            supported = [d for d in ds if d.victim_steamid == item.steamid or d in own_kills]
        if len(supported) != len(ds):
            from .reel import _log
            _log(f"Round {item.round}: skipped {len(ds) - len(supported)} posthumous kills; "
                 "the attacker's own first-person view is unavailable.")
        ds = supported
        if not ds:
            if friendly_only and item.mode in ("kill_events", "kills_deaths"):
                continue
            raise ValueError(f"Round {item.round} has no first-person events for the selected content mode.")
        # Filter complete groups, not individual kills inside the group.
        player_kills = [d for d in ds if d.attacker_steamid == item.steamid and d.victim_steamid != item.steamid]
        event_mode = item.mode in ("kill_events", "kills_deaths")
        gap_ticks = max(1, int(cut_rules.EVENT_GAP * data.tickrate))
        # Reserve up to one second for the previous group's final kill, even
        # when a custom lead alone would fill the entire eight-second budget.
        reserve = max(1, round(min(1.0, after) * data.tickrate))
        lead_ticks = min(round(before * data.tickrate), max(0, gap_ticks - reserve))
        solo = []
        for d in ds:
            if item.mode=='duel' and item.filtered and not item.matches(d):
                continue
            players = [item.steamid, item.opponent] if item.mode == "duel" else [item.steamid]
            for sid in players:
                a = max(r.freeze_end_tick, d.tick - lead_ticks if event_mode else int(d.tick - before * data.tickrate))
                b = min(round_stop, max(d.tick + 1, int(d.tick + after * data.tickrate)))
                kills = (d.tick,) if d.attacker_steamid == sid and d.victim_steamid != sid else ()
                view = View(item.demo, sid, item.round, a, b, (d.tick,), kills)
                if item.mode == "duel":
                    views.append(view)
                elif solo and (item.mode == "kills" or d.tick - solo[-1].event_ticks[-1] <= gap_ticks):
                    prev = solo[-1]
                    solo[-1] = replace(prev, end_tick=max(b, prev.end_tick),
                                       event_ticks=tuple(sorted(set(prev.event_ticks + view.event_ticks))),
                                       kill_ticks=prev.kill_ticks + kills)
                else:
                    solo.append(view)
        first_allowed = r.freeze_end_tick
        if item.filtered and solo:
            matching = {d.tick for d in player_kills if item.matches(d)}
            all_groups = solo
            solo = [v for v in solo if matching.intersection(v.kill_ticks)]
            if solo and solo[0] != all_groups[0]:
                # The extended opening must not reintroduce a filtered-out kill.
                previous = all_groups[all_groups.index(solo[0]) - 1]
                first_allowed = previous.event_ticks[-1] + reserve
        if event_mode:
            # Even if custom padding exceeds eight seconds, leave a cut between
            # distinct groups. The next shot keeps its lead and never repeats frames.
            for i, group in enumerate(solo[:-1]):
                stop = group.event_ticks[-1] + gap_ticks - lead_ticks
                if group.end_tick > stop:
                    solo[i] = replace(group, end_tick=stop)
        if item.mode == "kill_events":
            # After the weapon filter: the cuts belong to the shots that reach the video.
            _finish_kill_views(solo, death, round_stop, data.tickrate)
            rounds[item.demo, item.steamid, item.round] = r.freeze_end_tick, round_stop, death, data.tickrate
        views.extend(solo)
        if len(views) > first_of_round:
            opener = views[first_of_round]
            views[first_of_round] = _open_round(opener, first_allowed, data.tickrate, round_deaths,
                                                motion(item.demo, opener.steamid) if motion else None)
    if views and ordered[0].mode == "kill_events":
        _open_and_close(views, rounds)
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
    fx = effects.normalize(fx) if trial_views and items[0].mode == "kills" else effects.for_event_reel(fx)
    effects.check_music(fx)
    if items and items[0].mode == "duel":
        fx["camera"]["victim"] = False
    pace = effects.pace_seconds(fx, cfg.highlights.before, cfg.highlights.after)
    if trial_views is None:
        sources = load_sources(cfg, items)
        # Validate every source before launching CS2.
        views = select_views(items, sources, *pace, motion=_motion_loader(sources))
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
        reel._log(f"Reel source {n}/{len(grouped)}: {Path(demo).name}")
        remaining = {v.round for v in wanted}

        def collect(job, plan, clips, *, cached_events=False, whole_match=False):
            starts = actual_starts(job)
            for i, seg in enumerate(plan.segments):
                if seg.round_number not in remaining or i >= len(clips) or not clips[i].exists():
                    continue
                actual = starts.get(clip_id(seg), float(seg.start_tick))
                info = probe(clips[i], cfg.compose.ffmpeg)
                duration = info.frames / info.fps if getattr(info, 'fps', 0) else info.duration
                group = [v for v in wanted if v.round == seg.round_number]
                edge = 2 * plan.tickrate / cfg.record.fps
                first = max(seg.start_tick, actual)
                stop = min(seg.end_tick, actual + duration * plan.tickrate)

                def late(v):
                    return first > v.start_tick + edge

                def short(v):       # a shorter death hold is allowed, if the death itself is on screen
                    return v.event_ticks[-1] in v.kill_ticks and stop < v.end_tick - edge
                if cached_events:
                    # Other event selections may start late or end mid-action.
                    if any(late(v) or short(v) for v in group):
                        continue
                elif whole_match and any(late(v) or (v == closed and short(v)) for v in group):
                    # A whole-match recording stops soon after the round: record this round again
                    # when the video's last shot needs more than it holds, or a round's opening
                    # starts before it.
                    continue
                try:
                    cuts = {v: cut_view(v, plan, clips[i], actual, duration) for v in group}
                except ValueError:
                    continue
                # Accept a complete round from a single tick clock, including on retry.
                pipeline.refresh_frag_index(job, plan, sources[demo][0])
                spans.update(cuts)
                contexts[(demo, sid, seg.round_number)] = job, plan
                remaining.remove(seg.round_number)

        full = pipeline.whole_match_job(cfg, demo, sid)
        if full is not None:
            plan = pipeline.load_plan(full)
            collect(full, plan, [full / 'clips' / f'clip_{i:03d}.mp4' for i in range(len(plan.segments))],
                    whole_match=True)
        if remaining and (trial_views or items[0].mode in ("kill_events", "kills_deaths")):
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
                plan, job = pipeline.make_plan(cfg, demo, sid, remaining.copy(), job_suffix=job_suffix+"-trial",
                                               event_ticks=ticks, capture_bounds=(start, stop))
            else:
                cover = {}
                for v in wanted:        # every shot, each round's longer opening included
                    if v.round in remaining:
                        a, b = cover.get(v.round, (v.start_tick, v.end_tick))
                        cover[v.round] = min(a, v.start_tick), max(b, v.end_tick)
                plan, job = pipeline.make_plan(cfg, demo, sid, remaining.copy(), job_suffix=job_suffix,
                                               trim_to_kills=pace, event_ticks=ticks, cover=cover or None)
            collect(job, plan, pipeline.make_recording(cfg, job, placeholder))
    if any(v not in spans for v in views):
        raise RuntimeError("Some selected events are missing from the recordings; no incomplete reel was published.")
    windows = {}
    for v in views:
        windows.setdefault((v.demo, v.steamid, v.round), []).append(spans[v])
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
