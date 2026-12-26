"""Highlight reel: the kills of chosen rounds, from one or several demos and
players, joined in the order the user picked.

Each chosen round becomes one continuous piece, from at least ten seconds before
its first kill (where lead_in picks a good start) to just after its last. The user can have
long stretches without a kill left out of it (``skip_quiet``): the recording stays whole, the
round is then joined from several parts. The game HUD is captured with the video.
Each demo/player pair is planned and recorded on its own
(one CS2 session per demo), only around the kills of the chosen rounds; the
kill moments are then cut out and joined, with the effects chosen for the reel
(see effects.py), or plainly when none were chosen.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import shutil
import os
import tempfile
import re
from contextlib import contextmanager

from . import cut_rules, effects, camera, hlae
from .compose import concat_line, free_name, safe_filename
from .config import Config
from .extras import _cut, kill_windows
from .hlae import actual_starts, clip_id
from .lead_in import round_openings
from .media import probe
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

    def __post_init__(self):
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
                      i.get("traits", ()))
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


def _cut_points(cfg: Config, job: Path, rounds: set[int], plan=None, clips=None,
                pace: tuple[float, float] | None = None) -> dict[int, list]:
    """For each wanted round recorded in ``job``: the part to use, one continuous
    piece from at least ROUND_LEAD seconds before its first kill (where lead_in
    opens it) to just after its last (nothing cut out in between), as (clip,
    start, end, kill times from the start). Rounds without a recorded clip are left out."""
    h = cfg.highlights
    before, after = pace or (h.before, h.after)
    plan = plan or pipeline.load_plan(job)
    clips_from_cache = clips is None
    if clips is None:
        clips = [job / "clips" / f"clip_{i:03d}.mp4" for i in range(len(plan.segments))]
    keep = [i for i, seg in enumerate(plan.segments) if seg.round_number in rounds and clips[i].exists()]
    if not keep:
        return {}
    pipeline.refresh_frag_index(job, plan)
    sub = Plan(plan.demo_path, plan.map_name, plan.tickrate, plan.player, [plan.segments[i] for i in keep])
    sub_clips = [clips[i] for i in keep]
    kf = job / "kills.json"
    kills = [(int(t), bool(hs)) for t, hs in json.loads(kf.read_text())] if kf.exists() else []
    durations = [probe(c, cfg.compose.ffmpeg).duration for c in sub_clips]
    starts = actual_starts(job)
    found = kill_windows(sub, starts, kills, durations, before, after, float("inf"))
    opening = round_openings(job, plan)
    out: dict[int, list] = {}
    for i, a, b in found:
        seg = sub.segments[i]
        t0 = starts.get(clip_id(seg), float(seg.start_tick))
        first = min((t for t, _ in kills if seg.start_tick <= t < seg.end_tick), default=None)
        if first is not None:       # one piece per round (no gap splits it): it opens the round
            a = max(0.0, min(a, (opening(seg, first) - t0) / plan.tickrate))
        times = sorted((t - t0) / plan.tickrate - a for t, _ in kills if seg.start_tick <= t < seg.end_tick)
        out.setdefault(seg.round_number, []).append((sub_clips[i], a, b, [x for x in times if 0 <= x <= b - a]))
    from .video_index import source_markers
    for seg, clip, dur in zip(sub.segments, sub_clips, durations):
        # An old whole-match clip may predate the expanded recording bounds.
        # Accept it only if its continuous span contains all live kills.
        events = source_markers(job, plan, seg.round_number)
        death = min((e["tick"] for e in events if e.get("kind") == "death"), default=float("inf"))
        live = [e["at"] for e in events if e.get("kind") == "kill" and e["tick"] <= death]
        if live and not any(a <= min(live) and max(live) < b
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
        fx: dict | None = None, commentary: str = "", commentary_subtitles: str = "auto") -> Path:
    cfg.record.limit_output()
    if commentary:
        if len({it.demo for it in items}) != 1 or any(it.mode != "kills" for it in items):
            raise ValueError("解说集锦仅支持同一场 Demo 的高光回合。 Commentary requires kills from one demo.")
        if effects.normalize(fx) != effects.normalize({}):
            raise ValueError("使用解说时请恢复默认剪辑设置。 Commentary requires the default reel settings.")
    if any(it.mode == "coop" for it in items):
        if any(it.mode != "coop" for it in items):
            raise ValueError("Use one content mode per reel.")
        from .coop_render import run_coop
        return run_coop(cfg, title, items, placeholder, fx)
    effects.check_music(fx)
    if any(it.mode != "kills" for it in items):
        from .reel_events import run_events
        return run_events(cfg, title, items, placeholder, fx)
    if any(it.filtered for it in items):
        from .reel_events import load_sources, first_person_kills
        from .demo import event_round_end
        sources=load_sources(cfg,items)
        def matches(item):
            if not item.filtered: return True
            data,_=sources[item.demo]
            r=next((r for r in data.rounds if r.number==item.round),None)
            if r is None: return False
            deaths=[d for d in data.deaths if r.freeze_end_tick<=d.tick<event_round_end(data,r)]
            return any(d.attacker_steamid==item.steamid and item.matches(d)
                       for d in first_person_kills(deaths))
        items=[it for it in items if matches(it)]
        if not items: raise ValueError('No kills match the selected weapon and kill type filter.')
    alignment = None
    if commentary:
        # Verify the selected rounds before spending a recording session on them.
        from .commentary.service import prepare_reel
        alignment = prepare_reel(cfg, items, commentary, _log, subtitles=commentary_subtitles)
    h = cfg.highlights
    fx = effects.normalize(fx)
    pace = effects.pace_seconds(fx, h.before, h.after)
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
        # rounds already recorded for the whole-match video are cut from there:
        # no reading the demo again, no CS2
        full = pipeline.whole_match_job(cfg, demo, steamid)
        if full is not None:
            got = _cut_points(cfg, full, rounds, pace=pace)
            if got:
                _log(f"Using the whole-match recording for round(s) {', '.join(map(str, sorted(got)))}")
                for r, spans in got.items():
                    windows[(demo, steamid, r)] = spans
                    contexts[(demo, steamid, r)] = (full, pipeline.load_plan(full))
                rounds = rounds - set(got)
        if not rounds:
            continue
        plan, job = pipeline.make_plan(cfg, demo, steamid, rounds, job_suffix="reel", trim_to_kills=room)
        clips = pipeline.make_recording(cfg, job, placeholder)
        for r, spans in _cut_points(cfg, job, rounds, plan, clips, pace=pace).items():
            windows[(demo, steamid, r)] = spans
            contexts[(demo, steamid, r)] = (job, plan)

    missing = [it for it in items if (it.demo, it.steamid, it.round) not in windows]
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
        if alignment is not None:
            spans = _selected_spans(items, windows)
            order = _camera_order(cfg, title, items, windows, contexts, fx, placeholder, ordered_spans=spans)
            return _plain_join(cfg, title, order, alignment=alignment,
                               commentary_starts=_commentary_starts(spans, contexts))
        order = _camera_order(cfg, title, items, windows, contexts, fx, placeholder)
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
        output = index_order(spans, windows, contexts, in_parts)
        if cfg.overlay.reel_keyboard:
            from .overlay.reel_keys import sources as key_sources
            output.key_sources = key_sources(windows, contexts)
        return output

    sources = ordered_spans if ordered_spans is not None else _selected_spans(items, windows)
    order = [span for _, span in sources]
    in_parts = fx.get("skip_quiet") is True and items[0].mode != "duel"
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
            context_cache[job] = (actual_starts(job), pipeline.load_victims(job, data))
        starts, victims = context_cache[job]
        seg = next(sg for sg in plan.segments if sg.round_number == round_number)
        actual = starts.get(clip_id(seg), float(seg.start_tick))
        demo_key = str(Path(plan.demo_path).resolve()).casefold()
        clip, a, b, kills = span
        start_tick = actual + a * plan.tickrate
        shots = []
        if kills and victims:
            if demo_key not in round_cache:
                round_cache[demo_key] = pipeline.victim_rounds(job, plan, data)
            limits = round_cache[demo_key][str(round_number)]
            shots = camera.plan_shots(
                start_tick=start_tick, end_tick=actual + b * plan.tickrate,
                kill_ticks=[round(start_tick + k * plan.tickrate) for k in kills],
                victims=[(tick, sid) for tick, sid in victims if limits["deaths"].get(sid) == tick],
                round_bounds=(limits["start"], limits["end"]), steamid=steamid, tickrate=plan.tickrate,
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
                clip=clip, start=a, end=b, shot=shot if cut is None else {**shot, "cut": cut},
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


def _plain_join(cfg: Config, title: str, order: list, *, alignment=None,
                commentary_starts: list[tuple[int, float]] | None = None) -> Path:
    """Keep the original quick join path when there are no visual/audio effects."""
    cfg.record.limit_output()
    if alignment is not None and (commentary_starts is None or len(commentary_starts) != len(order)):
        raise ValueError("Commentary timing does not match the reel cuts.")
    out_dir = pipeline.work_root(cfg) / "reel pieces" / safe_filename(title)
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in out_dir.glob("piece_*.mp4"):
        f.unlink()
    pieces = []
    mixed = False
    captioned = False
    size = (cfg.record.width, cfg.record.height)
    for n, (clip, a, b, _) in enumerate(order, 1):
        _log(f"Cutting the reel {n}/{len(order)}")
        piece = out_dir / f"piece_{n:03d}.mp4"
        options = {}
        if getattr(order, "key_sources", None):
            from .overlay.reel_keys import render_cut
            options["keyboard"] = render_cut(cfg, order, n - 1, piece.with_suffix(".keys.mov"))
        if alignment is None:
            _cut(clip, a, b, piece, cfg.compose, size, cfg.record.fps, **options)
        else:
            from .commentary.audio import mix_voice
            number, tick = commentary_starts[n - 1]
            with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
                track = alignment.for_cut(number, tick, b - a, Path(tmp), size)
                if track and track.subtitle_filter:
                    options["captions"] = track.subtitle_filter
                    captioned = True
                _cut(clip, a, b, piece, cfg.compose, size, cfg.record.fps, **options)
                if track:
                    mix_voice(piece, track.audio, cfg.compose.ffmpeg)
                    mixed = True
                else:
                    _log(f"第 {number} 回合未匹配到解说，保留游戏原声。 Round {number} kept its game audio.")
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
    seconds = sum(w[2] - w[1] for w in order)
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
        moments.append(effects.Moment(clip, a, b, kills, events=markers[i], game=game, fit=fit))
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
