"""Highlight reel: the kills of chosen rounds, from one or several demos and
players, joined in the order the user picked.

An unfiltered round becomes one continuous piece, from before its first kill
(where lead_in picks a good start) to just after its last. A weapon selection
separates runs at excluded kills on the same source timeline. The user can have
long stretches without a kill left out of it (``skip_quiet``): the recording stays whole, the
round is then joined from several parts. The game HUD is captured with the video.
Each demo/player pair is planned and recorded on its own
(one CS2 session per demo), only around the kills of the chosen rounds; the
kill moments are then cut out and joined, with the effects chosen for the reel
(see effects.py), or plainly when none were chosen.
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

import shutil
import os
import tempfile
import re
from contextlib import contextmanager, nullcontext

from . import cut_rules, effects, camera, hlae
from .commentary.cuts import BroadcastRange
from .compose import concat_line, free_name, safe_filename
from .config import Config
from .extras import _cut, kill_windows
from .hlae import actual_starts, clip_id
from .lead_in import round_openings
from .media import frame_window, probe
from . import pipeline
from .model import KILL_TRAITS, Plan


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
        if self.mode not in {"kills", "kill_events", "kills_deaths", "duel", "coop"}:
            raise ValueError("Unknown reel content mode.")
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


def load_spec(path: Path) -> tuple[str, list[ReelItem]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = [ReelItem(str(i["demo"]), str(i["steamid"]), int(i["round"]),
                      str(i.get("mode", "kills")), str(i.get("opponent", "")), i.get('weapons',()),
                      i.get("teammate", ""), i.get("switches", ()), i.get("auto_director", False),
                      i.get("traits", ()),
                      cut_start=i.get("cut_start"), cut_end=i.get("cut_end"),
                      keep_outro=i.get("keep_outro", False), outro_seconds=i.get("outro_seconds"),
                      commentary_start=i.get("commentary_start"), commentary_end=i.get("commentary_end"),
                      end_round=i.get("end_round"))
             for i in data.get("items", [])]
    if not items:
        raise ValueError("The highlight reel has no rounds.")
    return str(data.get("title") or "Highlights"), items


def load_effects(path: Path) -> dict:
    """The effects chosen for the reel (``effects`` in the spec), all settings filled in."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    result = effects.normalize(data.get("effects"))
    if any(i.get("mode") == "coop" for i in data.get("items", [])):
        from .coop import normalize_camera
        result["camera"] = normalize_camera((data.get("effects") or {}).get("camera"),
                                            automatic=any(i.get("auto_director") is True for i in data["items"]))
    return result


def _log(msg: str) -> None:
    print(msg, flush=True)


@dataclass(frozen=True)
class _HighlightCut:
    """Absolute tick bounds, independent of where a cached recording actually began."""
    start: float
    stop: float
    kills: tuple[int, ...]

    def from_take(self, clip, segment, origin, duration, rate):
        a = max(self.start, segment.start_tick, origin)
        b = min(self.stop, segment.end_tick, origin + duration * rate)
        if not a <= self.kills[0] <= self.kills[-1] < b:
            return None
        return clip, (a - origin) / rate, (b - origin) / rate, [(t - a) / rate for t in self.kills]


def _filtered_highlights(items, sources, pace, post_death):
    """Select on fresh Demo events, never on the weapons implicit in an old kills.json."""
    from .demo import event_round_end
    from .reel_events import first_person_kills, selection_groups, select_kills, shot_bounds

    kept, plans = [], {}
    before, after = pace
    selections = (selection_groups(items) if any(it.weapons for it in items) else ([it] for it in items))
    for filters in selections:
        item = filters[0]
        if not any(f.filtered for f in filters):
            kept.append(item)
            continue
        data, sides = sources[item.demo]
        r = next((r for r in data.rounds if r.number == item.round), None)
        if r is None:
            continue
        sid, rate = item.steamid, data.tickrate
        stop = event_round_end(data, r)
        deaths = sorted((d for d in data.deaths if r.freeze_end_tick <= d.tick < stop),
                        key=lambda d: d.tick)
        side = sides.get(item.round, {})
        own = [d for d in first_person_kills(deaths, side) if d.attacker_steamid == sid]
        selected, blocked = select_kills(filters, own, deaths, side)
        if not selected and all(f.filtered for f in filters):
            continue
        kept.append(item if blocked is None else next(f for f in filters if f.weapons))
        if blocked is None:  # A type-only match still admits the entire round.
            continue
        death = next((d.tick for d in deaths if d.victim_steamid == sid), None)
        if death is not None:
            stop = min(stop, death + max(1, round(post_death * rate)))
        runs = []
        for group in cut_rules.weapon_groups(selected, blocked):
            first, last = group[0].tick, group[-1].tick
            left, right = shot_bounds(r.freeze_end_tick, stop, first, last, blocked, rate)
            opening = first - before * rate
            if not runs:
                opening = min(opening, cut_rules.weapon_opening(first, r.freeze_end_tick, rate))
            runs.append(_HighlightCut(max(left, opening), min(right, last + max(1, after * rate)),
                                      tuple(d.tick for d in group)))
        plans[item.demo, sid, item.round] = runs
    return kept, plans


def _cut_points(cfg: Config, job: Path, rounds: set[int], plan=None, clips=None,
                pace: tuple[float, float] | None = None, *, cover=None, fixed_rounds=None,
                weapon_cuts=None) -> dict[int, list]:
    """Map planned runs or a normal round to (clip, start, end, relative kills).
    All cuts, including those from old takes, use the measured recording clock."""
    h = cfg.highlights
    before, after = pace or (h.before, h.after)
    plan = plan or pipeline.load_plan(job)
    clips_from_cache = clips is None
    if clips is None:
        clips = [job / "clips" / f"clip_{i:03d}.mp4" for i in range(len(plan.segments))]
    keep, infos = [], []
    for i, seg in enumerate(plan.segments):
        if seg.round_number not in rounds or i >= len(clips) or not clips[i].is_file():
            continue
        try:
            info = probe(clips[i], cfg.compose.ffmpeg)
        except (OSError, subprocess.SubprocessError, ValueError, IndexError, KeyError):
            if not clips_from_cache or seg.round_number not in (weapon_cuts or {}):
                raise
            _log(f"Round {seg.round_number}: skipped an unreadable cached take.")
            continue
        keep.append(i)
        infos.append(info)
    if not keep:
        return {}
    sub = Plan(plan.demo_path, plan.map_name, plan.tickrate, plan.player, [plan.segments[i] for i in keep])
    sub_clips = [clips[i] for i in keep]
    kf = job / "kills.json"
    legacy = any(s.round_number not in (weapon_cuts or {}) for s in sub.segments)
    if legacy:
        pipeline.refresh_frag_index(job, plan)
    kills = [(int(t), bool(hs)) for t, hs in json.loads(kf.read_text())] if legacy and kf.exists() else []
    durations = [v.frames / v.fps if seg.round_number in (weapon_cuts or {}) and getattr(v, 'fps', 0)
                 else v.duration for seg, v in zip(sub.segments, infos)]
    starts = actual_starts(job)
    found = kill_windows(sub, starts, kills, durations, before, after, float("inf"))
    opening = round_openings(job, plan) if found else None
    out: dict[int, list] = {}
    for i, a, b in found:
        seg = sub.segments[i]
        if seg.round_number in (weapon_cuts or {}):
            continue
        t0 = starts.get(clip_id(seg), float(seg.start_tick))
        first = min((t for t, _ in kills if seg.start_tick <= t < seg.end_tick), default=None)
        if first is not None:       # one piece per round (no gap splits it): it opens the round
            a = max(0.0, min(a, (opening(seg, first) - t0) / plan.tickrate))
        times = sorted((t - t0) / plan.tickrate - a for t, _ in kills if seg.start_tick <= t < seg.end_tick)
        out.setdefault(seg.round_number, []).append((sub_clips[i], a, b, [x for x in times if 0 <= x <= b - a]))
    from .video_index import source_markers
    for seg, clip, dur, info in zip(sub.segments, sub_clips, durations, infos):
        if weapon_cuts and seg.round_number in weapon_cuts:
            origin = starts.get(clip_id(seg), float(seg.start_tick))
            pieces = [cut.from_take(clip, seg, origin, dur, plan.tickrate)
                      for cut in weapon_cuts[seg.round_number]]
            if pieces and all(p is not None for p in pieces):
                if getattr(info, "fps", 0):
                    try:
                        for _, a, b, times in pieces:
                            frame_window(info, a, b, times)
                    except ValueError:
                        if clips_from_cache:
                            continue
                        raise
                out[seg.round_number] = pieces
            elif not clips_from_cache:
                raise ValueError(f"Round {seg.round_number}: the recording does not cover the selected kills.")
            continue
        if cover and seg.round_number in cover:
            from .commentary.cuts import covers
            first = starts.get(clip_id(seg), float(seg.start_tick))
            if not covers(cover[seg.round_number], first, dur, plan.tickrate):
                out.pop(seg.round_number, None)
                if clips_from_cache:
                    continue
                raise ValueError(f"第 {seg.round_number} 回合录制未覆盖手动选段，请重录。 "
                                 "The recording does not cover the selected range.")
        # An old whole-match clip may predate the expanded recording bounds.
        # Accept it only if its continuous span contains all live kills.
        events = source_markers(job, plan, seg.round_number)
        death = min((e["tick"] for e in events if e.get("kind") == "death"), default=float("inf"))
        live = [e["at"] for e in events if e.get("kind") == "kill" and e["tick"] <= death]
        if live and seg.round_number not in (fixed_rounds or ()) and not any(a <= min(live) and max(live) < b
                            for _, a, b, _ in out.get(seg.round_number, ())):
            out.pop(seg.round_number, None)
            if clips_from_cache:
                continue
            raise ValueError(f"Round {seg.round_number}: the recording does not cover all kills. Record it again.")
        # a chosen round without kills (a clutch won on the bomb): its last seconds
        out.setdefault(seg.round_number, [(clip, max(0.0, dur - 8.0), dur, [])])
    return out


def _without_quiet(span: tuple) -> list[tuple]:
    """A round's (clip, start, end, kills) in the parts that stay when its quiet stretches are skipped."""
    clip, a, b, kills = span
    return [(clip, start, end, [a + k - start for k in kills if start <= a + k < end])
            for start, end in cut_rules.without_quiet(a, b, [a + k for k in kills])]


def log_skipped(stretches: int) -> None:
    if stretches:
        _log(f"Skipping {stretches} stretch{'es' if stretches > 1 else ''} of more than "
             f"{cut_rules.QUIET_GAP:g} s without a kill.")


def run(cfg: Config, title: str, items: list[ReelItem], placeholder: bool = False,
        fx: dict | None = None, commentary: str = "", commentary_subtitles: str = "auto",
        commentary_style: dict | None = None) -> Path:
    cfg.record.limit_output()
    if not commentary and (commentary_style is not None or any(it.custom_cut for it in items)):
        raise ValueError("请先添加赛事解说。 Choose a commentary source first.")
    if commentary:
        if len({it.demo for it in items}) != 1 or any(it.mode != "kills" for it in items):
            raise ValueError("解说与字幕每次仅支持一场 Demo。 Choose one demo for commentary.")
        if effects.normalize(fx) != effects.normalize({}):
            raise ValueError("使用解说时请恢复默认剪辑设置。 Commentary requires the default reel settings.")
        from .commentary import ranges, service
        groups = ranges.group_rounds(items)
        alignment = service.prepare_reel(cfg, groups, commentary, _log, subtitles=commentary_subtitles,
                                         style=commentary_style)
        order, starts, limits = ranges.record_order(cfg, groups, alignment, placeholder)
        try:
            return _plain_join(cfg, title, order, alignment=alignment, commentary_starts=starts,
                               commentary_limits=limits)
        finally:
            work = pipeline.work_root(cfg) / "reel pieces" / safe_filename(title)
            if work.is_dir():
                shutil.rmtree(work)
    if any(it.mode == "coop" for it in items):
        if any(it.mode != "coop" for it in items):
            raise ValueError("Use one content mode per reel.")
        from .coop_render import run_coop
        return run_coop(cfg, title, items, placeholder, fx)
    effects.check_music(fx)
    if any(it.mode != "kills" for it in items):
        from .reel_events import run_events
        return run_events(cfg, title, items, placeholder, fx)
    h = cfg.highlights
    fx = effects.normalize(fx)
    pace = effects.pace_seconds(fx, h.before, h.after)
    demo_sources, weapon_cuts = None, {}
    if any(it.filtered for it in items):
        from .reel_events import load_sources
        demo_sources = load_sources(cfg, items)
        items, weapon_cuts = _filtered_highlights(items, demo_sources, pace, cfg.plan.post_death_seconds)
        if not items:
            raise ValueError('没有符合条件的击杀。 No kills match the selected weapon and kill type filter.')
    # record with at least the usual room around the kills, so earlier recordings still fit,
    # and enough before the first kill for where lead_in may open the round
    room = (max(pace[0], h.before, cut_rules.ROUND_LEAD + cut_rules.LEAD_SEARCH), max(pace[1], h.after))
    # one source per demo + player, in the order they first appear
    sources: dict[tuple[str, str], set[int]] = {}
    for it in items:
        sources.setdefault((it.demo, it.steamid), set()).add(it.round)

    windows: dict[tuple[str, str, int], list[tuple[Path, float, float, list[float]]]] = {}
    contexts: dict[tuple[str, str, int], tuple[Path, Plan]] = {}
    for n, ((demo, steamid), rounds) in enumerate(sources.items(), 1):
        _log(f"Reel source {n}/{len(sources)}: {Path(demo).name}")
        selected = {r: weapon_cuts[demo, steamid, r] for r in rounds if (demo, steamid, r) in weapon_cuts}
        options = {"weapon_cuts": selected} if selected else {}

        def use_cached(job, wanted):
            """Prefer a complete take, keeping a shorter usable edit as a fallback."""
            plan = pipeline.load_plan(job)
            got = _cut_points(cfg, job, wanted, plan=plan, pace=pace, **options)
            complete = set()
            for r, spans in got.items():
                source = demo, steamid, r
                length = sum(b - a for _, a, b, _ in spans)
                if source in windows and length <= sum(b - a for _, a, b, _ in windows[source]):
                    continue
                windows[source], contexts[source] = spans, (job, plan)
                desired = sum(run.stop - run.start for run in selected.get(r, ())) / plan.tickrate
                if length + 2 / cfg.record.fps >= desired:
                    complete.add(r)
            return complete

        full = pipeline.whole_match_job(cfg, demo, steamid)
        if full is not None:
            got = use_cached(full, rounds)
            if got:
                _log(f"Using the whole-match recording for round(s) {', '.join(map(str, sorted(got)))}")
                rounds = rounds - got
        # A previous highlights task may have used a different selection of
        # rounds. Recut any complete takes before requesting another capture.
        if rounds & selected.keys() and not placeholder:
            for cached in pipeline.recording_jobs(cfg, demo, steamid, suffix="reel"):
                rounds = rounds - use_cached(cached, rounds & selected.keys())
                if not rounds & selected.keys():
                    break
        rounds = {r for r in rounds if (demo, steamid, r) not in windows}
        if not rounds:
            continue
        plan, job = pipeline.make_plan(cfg, demo, steamid, rounds, job_suffix="reel", trim_to_kills=room)
        clips = pipeline.make_recording(cfg, job, placeholder)
        for r, spans in _cut_points(cfg, job, rounds, plan, clips, pace=pace, **options).items():
            windows[(demo, steamid, r)] = spans
            contexts[(demo, steamid, r)] = (job, plan)

    missing = [it for it in items if (it.demo, it.steamid, it.round) not in windows]
    if any((it.demo, it.steamid, it.round) in weapon_cuts for it in missing):
        raise RuntimeError("录制未覆盖所有选定击杀。 Some selected kills are missing from the recordings.")
    for it in missing:
        _log(f"Note: round {it.round} of {Path(it.demo).name} was skipped (the player wasn't in it).")
    if not windows:
        raise RuntimeError("None of the chosen rounds could be used.")
    if fx["skip_quiet"]:
        whole = sum(map(len, windows.values()))
        windows = {source: [part for span in spans for part in _without_quiet(span)] for source, spans in windows.items()}
        log_skipped(sum(map(len, windows.values())) - whole)
    camera_work = pipeline.work_root(cfg) / "camera pieces" / safe_filename(title)
    try:
        options = {"demo_sources": demo_sources} if weapon_cuts else {}
        order = _camera_order(cfg, title, items, windows, contexts, fx, placeholder, **options)
        if not effects.is_plain(fx):
            return _with_effects(cfg, title, order, fx)
        return _plain_join(cfg, title, order)
    finally:
        # Failed renders must also release temporary pieces; reusable takes stay.
        reel_work = pipeline.work_root(cfg) / "reel pieces" / safe_filename(title)
        for temporary in (camera_work, reel_work):
            if temporary.is_dir():
                shutil.rmtree(temporary)


def _selected_spans(items: list[ReelItem], windows: dict) -> list:
    """Preserve the selection order and repeated rounds, skipping absent takes."""
    result = []
    for item in items:
        source = (item.demo, item.steamid, item.round)
        result.extend((source, span) for span in windows.get(source, ()))
    return result


def _commentary_spans(cfg, items, windows, contexts, clocks):
    """Keep repeated rounds independent, including their individual ending choices."""
    from .commentary.cuts import select
    result, limits, durations = [], [], {}
    for item in items:
        source = item.demo, item.steamid, item.round
        for span in windows.get(source, ()):
            clip = span[0]
            if clip not in durations:
                durations[clip] = probe(clip, cfg.compose.ffmpeg).duration
            clock = clocks[item.steamid, item.round]
            job, plan = contexts[source]
            seg = next(s for s in plan.segments if s.round_number == item.round)
            first = actual_starts(job).get(clip_id(seg), float(seg.start_tick))
            available = min(durations[clip], (clock.stop - first) / plan.tickrate)
            span = select(item, clock, span, first, available)
            if item.custom_cut:
                times = [(first + t * plan.tickrate - clock.freeze) / plan.tickrate for t in span[1:3]]
                _log(f"R{item.round} · {plan.player.name} · 手动选段 / custom cut {times[0]:.2f}–{times[1]:.2f}s")
            result.append((source, span))
            limits.append(None if item.cut_end is not None else available)
    return result, limits


def _commentary_starts(spans: list, contexts: dict) -> list[tuple[int, float]]:
    """Translate each selected cut from recording seconds to absolute demo ticks."""
    starts, result = {}, []
    for source, (_, a, _, _) in spans:
        job, plan = contexts[source]
        if job not in starts:
            starts[job] = actual_starts(job)
        number = source[2]
        take = plan.segments[0] if plan.continuous_rounds else next(
            s for s in plan.segments if s.round_number == number)
        first = starts[job].get(clip_id(take), float(take.start_tick))
        result.append((number, first + a * plan.tickrate))
    return result


def _camera_order(cfg: Config, title: str, items: list[ReelItem], windows: dict,
                  contexts: dict, fx: dict, placeholder: bool = False, *, ordered_spans=None,
                  demo_sources=None, trial_replay_tick=None) -> list:
    """Plan around selected kills and batch independent victim POVs per demo."""
    from .video_index import index_order

    def indexed(spans):
        output = index_order(spans, windows, contexts, in_parts,
                             demo_sources=demo_sources if filtered else None)
        output.weapon_filtered = filtered
        if cfg.overlay.reel_keyboard:
            from .overlay.reel_keys import sources as key_sources
            output.key_sources = key_sources(windows, contexts)
        return output

    sources = ordered_spans if ordered_spans is not None else _selected_spans(items, windows)
    order = [span for _, span in sources]
    filtered = any(item.weapons for item in items)
    in_parts = filtered or (fx.get("skip_quiet") is True and items[0].mode != "duel")
    choice = camera.normalize_camera(fx.get("camera"))
    if not choice["victim"]:
        return indexed(order)
    if placeholder:
        _log("Camera shots skipped in placeholder mode (no CS2).")
        return indexed(order)

    requests, groups = [], {}
    context_cache = {}
    round_cache = {}
    for source, span in sources:
        demo, steamid, round_number = source
        job, plan = contexts[source]
        data = demo_sources[demo][0] if demo_sources is not None else None
        if job not in context_cache:
            # A reused recording may have stale or missing victim IDs.
            victims = (None if filtered and data is not None else pipeline.load_victims(job, data))
            context_cache[job] = (actual_starts(job), victims)
        starts, victims = context_cache[job]
        seg = next(sg for sg in plan.segments if sg.round_number == round_number)
        actual = starts.get(clip_id(seg), float(seg.start_tick))
        demo_key = str(Path(plan.demo_path).resolve()).casefold()
        clip, a, b, kills = span
        start_tick = actual + a * plan.tickrate
        shots = []
        if kills and (victims or victims is None):
            if demo_key not in round_cache:
                round_cache[demo_key] = (pipeline.victim_limits(data) if victims is None
                                         else pipeline.victim_rounds(job, plan, data))
            limits = round_cache[demo_key][str(round_number)]
            focus = [round(start_tick + k * plan.tickrate) for k in kills]
            bounds = limits["start"], limits["end"]
            if victims is None:
                from .reel_events import shot_bounds
                selected_ticks = {round(actual + (x + k) * plan.tickrate)
                                  for _, x, _, times in windows[source] for k in times}
                sides = demo_sources[demo][1].get(round_number, {})
                victims = [(d.tick, d.victim_steamid) for d in data.deaths
                           if d.attacker_steamid == steamid and d.is_frag(sides)
                           and bounds[0] <= d.tick < bounds[1]]
                excluded = [tick for tick, _ in victims if tick not in selected_ticks]
                bounds = shot_bounds(*bounds, min(focus), max(focus), excluded, plan.tickrate)
            shots = camera.plan_shots(
                start_tick=start_tick, end_tick=actual + b * plan.tickrate,
                kill_ticks=focus,
                victims=[(tick, sid) for tick, sid in victims if limits["deaths"].get(sid) == tick],
                round_bounds=bounds, steamid=steamid, tickrate=plan.tickrate,
                camera=choice, key=f"{demo_key}:{steamid}:{round_number}", index=len(requests))
            if trial_replay_tick is not None:
                shots = [s for s in shots if s["focus"] == trial_replay_tick][:1]
        round_kills = sum(len(part[3]) for part in windows.get(source, ()))
        requests.append((span, shots, demo_key, plan.tickrate, actual, round_kills))
        if shots:
            group = groups.setdefault(demo_key, {"job": job, "plan": plan, "shots": {}})
            for shot in shots:
                group["shots"][shot["id"]] = shot

    for n, group in enumerate(groups.values(), 1):
        shots = list(group["shots"].values())
        _log(f"Camera recording {n}/{len(groups)}: {len(shots)} extra shots "
             "(one CS2 session for this demo; existing shots are reused).")
        paths = hlae.record(group["plan"], group["job"], cfg.record, cfg.compose.ffmpeg,
                            extra_shots=shots, shots_only=True)
        group["paths"] = {shot["id"]: path for shot, path in zip(shots, paths)}
        group["starts"] = actual_starts(group["job"])
        group["cuts"] = hlae.shot_cuts(group["job"])

    work = pipeline.work_root(cfg) / "camera pieces" / safe_filename(title)
    result, replays = [], []
    for i, (span, shots, demo_key, tickrate, actual, round_kills) in enumerate(requests):
        if not shots:
            result.append(span)
            continue
        group = groups[demo_key]
        clip, a, b, kills = span
        _log(f"Camera editing {i + 1}/{len(requests)}")
        insertions = []
        for j, shot in enumerate(s for s in shots if s["kind"] == "victim"):
            cut = group["cuts"].get(shot["id"])
            replay = camera.render_replay(
                clip=clip, start=a, end=b, shot={**shot, "strict": filtered, **({} if cut is None else {"cut": cut})},
                shot_paths=group["paths"], actual_starts=group["starts"], tickrate=tickrate,
                out=work / f"replay_{i:03d}_{j:03d}.mp4", size=(cfg.record.width, cfg.record.height),
                fps=cfg.record.fps, compose=cfg.compose,
            )
            if replay is not None:
                if choice["placement"] == "end":
                    replays.append(replay)
                else:
                    at = (shot["focus"] - actual) / tickrate + 1 / cfg.record.fps
                    # Never split a round's shot, or a part of it, with a victim replay.
                    # A single-kill highlight keeps its inline cut.
                    mode = items[0].mode
                    if mode in ("kill_events", "kills_deaths") or (mode == "kills" and round_kills > 1):
                        at = b
                    elif filtered and b - at < 2 / cfg.record.fps:
                        # Rounding the insertion up to the next output frame could
                        # leave a sub-frame tail with no source picture at all.
                        at = b
                    insertions.append((at, replay))
        result.extend(camera.interleave_replays(span, insertions, cfg.record.fps))
    return indexed(result + replays)


@contextmanager
def _reel_destination(final: Path, work: Path):
    # Stage beside the destination: atomic publication also works across drives.
    fd, name = tempfile.mkstemp(dir=final.parent, prefix=".reel-", suffix=".tmp.mp4")
    os.close(fd)
    staged = Path(name)
    try:
        yield staged
        staged.replace(final)
        from .video_index import relocate
        relocate(staged, final, work)
    finally:
        staged.unlink(missing_ok=True)
        from .video_index import sidecar
        sidecar(staged).unlink(missing_ok=True)


def _extend_picture(order, i, end):
    """Include any death in the new footage in the index and the key layer."""
    clip, a, b, kills = order[i]
    events = getattr(order, "marker_sources", {}).get(str(clip), ())
    for event in events:
        if b <= event["at"] < end:
            order.markers[i].append({**event, "at": event["at"] - a})
    order[i] = (clip, a, end, kills)


def _plain_join(cfg: Config, title: str, order: list, *, alignment=None,
                commentary_starts: list[tuple[int, float]] | None = None,
                commentary_limits: list[float | None | BroadcastRange] | None = None) -> Path:
    """Keep the original quick join path when there are no visual/audio effects."""
    cfg.record.limit_output()
    if alignment is not None and (commentary_starts is None or len(commentary_starts) != len(order)):
        raise ValueError("Commentary timing does not match the reel cuts.")
    if commentary_limits is not None and len(commentary_limits) != len(order):
        raise ValueError("Missing POV bounds for a commentary cut.")
    out_dir = pipeline.work_root(cfg) / "reel pieces" / safe_filename(title)
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in out_dir.glob("piece_*.mp4"):
        f.unlink()
    pieces = []
    mixed = False
    seconds = 0.
    captioned = False
    size = (cfg.record.width, cfg.record.height)
    for n, (clip, a, b, _) in enumerate(order, 1):
        _log(f"Cutting the reel {n}/{len(order)}")
        piece = out_dir / f"piece_{n:03d}.mp4"
        options, track = {}, None
        if getattr(order, "weapon_filtered", False):
            options["selected_kills"] = order[n - 1][3]
        with (tempfile.TemporaryDirectory(dir=out_dir) if alignment is not None else nullcontext()) as tmp:
            if alignment is not None:
                from .commentary import pauses
                from .commentary.audio import mix_voice
                options["align_start"] = True
                number, tick = commentary_starts[n - 1]
                limit = (commentary_limits[n - 1] if commentary_limits is not None
                         else probe(clip, cfg.compose.ffmpeg).duration)
                if isinstance(limit, BroadcastRange):
                    # This take already covers the full selected interval. Trim the
                    # picture and keys together with the speech, never freeze it.
                    track = alignment.for_cut(number, tick, b - a, Path(tmp), size, broadcast=limit)
                    if track is None:
                        raise ValueError(f"第 {number} 回合未能提取所选解说。 "
                                         f"Missing selected commentary for round {number}.")
                    b += track.extra
                    order[n - 1] = (clip, a, b, [k for k in order[n - 1][3] if k < b - a])
                    order.markers[n - 1] = [e for e in order.markers[n - 1] if e["at"] < b - a]
                else:
                    tail = 0. if limit is None else min(pauses.LOOKAHEAD, max(0., limit - b) + pauses.MAX_HOLD)
                    track = alignment.for_cut(number, tick, b - a, Path(tmp), size, tail=tail)
                if track and track.extra > 0 and isinstance(limit, (int, float)):
                    end = b + track.extra
                    if limit > b:
                        b = min(end, limit)
                        _extend_picture(order, n - 1, b)
                    if end > b:
                        options["hold"] = end - b
                if track and track.subtitle_filter:
                    options["captions"] = track.subtitle_filter
                    captioned = True
                if not track:
                    _log(f"第 {number} 回合未匹配到解说，保留游戏原声。 Round {number} kept its game audio.")
            if getattr(order, "key_sources", None):
                from .overlay.reel_keys import render_cut
                options["keyboard"] = render_cut(cfg, order, n - 1, piece.with_suffix(".keys.mov"))
            _cut(clip, a, b, piece, cfg.compose, size, cfg.record.fps, **options)
            seconds += b - a + options.get("hold", 0.)
            if track:
                mix_voice(piece, track.audio, cfg.compose.ffmpeg)
                mixed = True
        pieces.append(piece)
    if alignment is not None and not mixed:
        raise ValueError("所有片段均未匹配到解说，未生成集锦。 No reel cuts matched the commentary.")
    if alignment is not None and alignment.subtitles != "off" and not captioned:
        raise ValueError("所选片段未识别到解说字幕，请核对语言或关闭字幕。 No captions found. Check the language or turn off subtitles.")
    listing = out_dir / "list.txt"
    listing.write_text("".join(concat_line(p) for p in pieces), encoding="utf-8")
    pipeline.videos_dir(cfg).mkdir(parents=True, exist_ok=True)
    final = free_name(pipeline.videos_dir(cfg), safe_filename(title))
    _log("Joining the reel ...")
    with _reel_destination(final, pipeline.work_root(cfg)) as staged:
        subprocess.run([cfg.compose.ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                        "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(staged)], check=True)
        if hasattr(order, 'markers') or all(p.is_file() for p in pieces):
            from . import cut_review, video_index
            markers = getattr(order, 'markers', [])
            durations = [probe(p, cfg.compose.ffmpeg).duration for p in pieces]
            # An unprocessed source tail would lose the keyboard or the aligned voice.
            cuts = (cut_review.joins(durations, markers) if alignment is not None or getattr(order, "key_sources", None) else
                    cut_review.reel_cuts(order, durations, markers, pipeline.work_root(cfg), cfg.compose.ffmpeg, fade=True))
            video_index.write(staged, video_index.flatten(markers, durations), cuts=cuts)
    shutil.rmtree(out_dir, ignore_errors=True)       # the pieces are cut again from the recordings if needed
    try:
        out_dir.parent.rmdir()                       # gone too when no other reel is being cut
    except OSError:
        pass
    _log(f"Reel: {len(order)} moments, {seconds:.0f} s")
    _log(f"Done: {final.resolve()}")
    return final


def _game_look(job: Path, previous: effects.Moment | None) -> tuple[tuple[int, int] | None, str]:
    """Use the window recorded for this player, including on an inserted victim replay."""
    try:
        data = json.loads((job / "record-quality.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        if job.name == "camera pieces" and previous is not None:
            return previous.game, previous.fit
        return None, "pad"
    except (OSError, ValueError, RecursionError):
        return None, "pad"
    look = data.get("look") if isinstance(data, dict) else None
    if isinstance(look, dict):
        game, fit = look.get("game"), look.get("fit")
        if (isinstance(game, list) and len(game) == 2 and fit in ("pad", "stretch")
                and all(type(n) is int and 2 <= n <= 8192 for n in game)):
            return (game[0], game[1]), fit
    return None, "pad"


def _with_effects(cfg: Config, title: str, order: list, fx: dict) -> Path:
    """Put the reel together with its effects (effects.py)."""
    from .style import colour_stats

    cfg.record.limit_output()

    _log("Effects: " + (", ".join(effects.describe(fx)) or "none"))
    markers = getattr(order, 'markers', [[] for _ in order])
    moments = []
    for i, (clip, a, b, kills) in enumerate(order):
        game, fit = _game_look(clip.parent.parent, moments[-1] if moments else None)
        moments.append(effects.Moment(clip, a, b, kills, events=markers[i], game=game, fit=fit,
                                      strict=getattr(order, "weapon_filtered", False)))
    stats = None
    if fx["grade"] == "match":
        _log("Effects: measuring the colours ...")
        stats = colour_stats([(m.clip, m.start, m.length) for m in moments], cfg.compose.ffmpeg)
    work = pipeline.work_root(cfg) / "reel pieces" / safe_filename(title)
    shutil.rmtree(work, ignore_errors=True)
    if getattr(order, "key_sources", None):
        from .overlay.reel_keys import render_cut
        work.mkdir(parents=True, exist_ok=True)
        for i, moment in enumerate(moments):
            moment.keyboard = render_cut(cfg, order, i, work / f"keys_{i:03d}.mov")
    pipeline.videos_dir(cfg).mkdir(parents=True, exist_ok=True)
    final = free_name(pipeline.videos_dir(cfg), safe_filename(title))
    _log("Joining the reel ...")
    with _reel_destination(final, pipeline.work_root(cfg)) as staged:
        effects.build(moments, fx, staged, work, (cfg.record.width, cfg.record.height), cfg.record.fps,
                      cfg.compose, title=title, source_stats=stats, source_root=pipeline.work_root(cfg),
                      source_events=getattr(order, 'source_events', {}))
    shutil.rmtree(work, ignore_errors=True)
    try:
        work.parent.rmdir()
    except OSError:
        pass
    seconds = probe(final, cfg.compose.ffmpeg).duration
    _log(f"Reel: {len(moments)} moments, {seconds:.0f} s")
    _log(f"Done: {final.resolve()}")
    return final
