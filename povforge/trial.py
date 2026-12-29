"""A representative, bounded recording made with the user's current capture settings."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import replace
from pathlib import Path

from . import cut_rules, effects, hlae, pipeline, reel_events, video_index
from .compose import encode_args
from .demo import event_round_end, find_player, load_demo, unpack_demo, round_sides
from .media import probe
from .reel_events import View


SECONDS = 10
FOLDER = "试录"


def _window(first, stop, focus, rate, seconds=SECONDS):
    length = min(stop - first, round(seconds * rate))
    start = max(first, min(focus - round(seconds * .6 * rate), stop - length))
    return start, start + length


def _round_events(data, round_):
    stop = event_round_end(data, round_)
    events = sorted((d for d in data.deaths if round_.freeze_end_tick <= d.tick < stop),
                    key=lambda d: d.tick)
    return events, stop


def _view(data, path, round_, sid, focus, *, seconds=SECONDS, sides=None, bounds=None):
    events, stop = _round_events(data, round_)
    first, stop = bounds or (round_.freeze_end_tick, stop)
    death = next((d.tick for d in events if d.victim_steamid == sid), None)
    if death is not None:
        stop = min(stop, death + max(1, round(.5 * data.tickrate)))
    start, end = _window(first, stop, focus, data.tickrate, seconds)
    kills = tuple(d.tick for d in reel_events.first_person_kills(events, sides)
                  if d.attacker_steamid == sid and start <= d.tick < end)
    return View(path, sid, round_.number, start, end, (focus,), kills)


def match_view(data, sid, rounds, sides=None):
    """Prefer an actual POV frag, then a death, then gameplay in a selected round."""
    fallback = None
    death_view = None
    for r in data.rounds:
        if rounds and r.number not in rounds:
            continue
        side = sides.get(r.number) if sides is not None else None
        if side is not None and sid not in side:
            continue
        events, stop = _round_events(data, r)
        if stop <= r.freeze_end_tick:
            continue
        hit = next((d for d in reel_events.first_person_kills(events, side) if d.attacker_steamid == sid), None)
        if hit:
            return _view(data, str(data.path), r, sid, hit.tick, sides=side), 'kill'
        death = next((d for d in events if d.victim_steamid == sid), None)
        if death and death_view is None:
            death_view = _view(data, str(data.path), r, sid, death.tick, sides=side)
        if fallback is None:
            fallback = _view(data, str(data.path), r, sid, r.freeze_end_tick, sides=side)
    if death_view:
        return death_view, 'death'
    if fallback and fallback.end_tick > fallback.start_tick:
        return fallback, 'round'
    raise ValueError('所选回合没有可试录的选手视角。 No playable round was selected.')


def reel_views(items, sources, *, load=None, seconds=SECONDS):
    """Choose one qualifying action; a duel keeps both POVs in encounter order."""
    seconds = min(seconds, SECONDS)
    fallback = None
    for filters in reel_events.selection_groups(items):
        item = filters[0]
        if item.demo not in sources and load:
            sources.update(load(item))
        data, sides = sources[item.demo]
        r = next((r for r in data.rounds if r.number == item.round), None)
        if r is None:
            raise ValueError('The selected round is absent from this demo.')
        events, stop = _round_events(data, r)
        if stop <= r.freeze_end_tick or (r.number in sides and item.steamid not in sides[r.number]):
            continue
        side = sides.get(r.number, {})
        own = reel_events.first_person_kills(events, side)
        if item.mode == 'duel':
            valid_sides = side.get(item.steamid) in (2, 3) and side.get(item.opponent) in (2, 3)
            own = [d for d in own if valid_sides and side[item.steamid] != side[item.opponent] and
                   {d.attacker_steamid, d.victim_steamid} == {item.steamid, item.opponent}]
        else:
            own = [d for d in own if d.attacker_steamid == item.steamid]
        selected, excluded = reel_events.select_kills(filters, own, events, side)
        if selected:
            hit = selected[0]
            targets = [item.steamid, item.opponent] if item.mode == 'duel' else [item.steamid]
            bounds = None
            if excluded:
                # Measure the margin from the end of the uninterrupted run. Measuring it
                # from the first kill alone can cut a second matching kill out of the sample.
                run = next(cut_rules.weapon_groups(selected, excluded))
                bounds = reel_events.shot_bounds(r.freeze_end_tick, stop, hit.tick, run[-1].tick,
                                                 excluded, data.tickrate)
            return ([_view(data, item.demo, r, sid, hit.tick, seconds=seconds / len(targets),
                           sides=side, bounds=bounds)
                     for sid in targets], hit.tick)
        if fallback is None and any(not f.filtered for f in filters) and item.mode in ('kills', 'kills_deaths'):
            death = next((d for d in events if d.victim_steamid == item.steamid), None)
            if death or item.mode == 'kills':
                focus = death.tick if death else r.freeze_end_tick
                fallback = [_view(data, item.demo, r, item.steamid, focus, seconds=seconds, sides=side)], focus
    if fallback:
        return fallback
    raise ValueError('所选回合、武器和击杀类型没有可试录的事件。 No matching event for the trial.')


def clutch_pieces(pieces, sources, fps):
    """Crop the rendered director's sequence on its output-frame clock before capture."""
    selected = next((p for p in pieces if any(m['kind'] == 'kill' for m in p.markers)), pieces[0])
    pieces = [p for p in pieces if (p.demo, p.round) == (selected.demo, selected.round)]
    cursor = 0
    focus = None
    for piece in pieces:
        for mark in piece.markers:
            if focus is None and mark['kind'] == 'kill':
                focus = cursor + round(mark['at'] * fps)
        cursor += round(piece.duration * fps)
    start, stop = _window(0, cursor, focus or 0, fps)
    result = []
    cursor = 0
    for piece in pieces:
        frames = round(piece.duration * fps)
        first, end = max(0, start - cursor), min(frames, stop - cursor)
        cursor += frames
        if end <= first:
            continue
        rate = sources[piece.demo][0].tickrate
        a = piece.start + round(first / fps * rate)
        b = piece.end if end == frames else min(piece.end, piece.start + round(end / fps * rate))
        marks = [{**m, 'at': m['at'] - first / fps} for m in piece.markers
                 if first <= round(m['at'] * fps) < end]
        result.append(replace(piece, start=a, end=max(a + 1, b), duration=(end-first)/fps, markers=marks,
                              frame_offset=piece.frame_offset + first / fps - (a-piece.start)/rate,
                              death=piece.death if piece.death is not None and a <= piece.death < b else None,
                              result_from=max(a, piece.result_from)
                              if piece.result_from is not None and piece.result_from < b else None))
    return result


def announce(map_name, number, player, kind):
    print('Trial sample: ' + json.dumps({'map':map_name, 'round':number, 'player':player, 'reason':kind},
                                        ensure_ascii=False), flush=True)


def _config(cfg):
    folder = pipeline.work_root(cfg) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    private = Path(tempfile.mkdtemp(prefix='sample-', dir=folder))
    return replace(cfg, video_dir=private, intro=replace(cfg.intro, enabled=False),
                   highlights=replace(cfg.highlights, enabled=False), upload=replace(cfg.upload, enabled=False))


def _finish(cfg, movie):
    """Bound slow-motion or additional replays on the actual rendered video clock."""
    work = pipeline.work_root(cfg)
    info = probe(movie, cfg.compose.ffmpeg)
    if info.duration > SECONDS + 1 / cfg.record.fps:
        events = video_index.read(movie, work)
        focus = next((e['at'] for e in events if e['kind'] == 'kill'), 0)
        start = max(0, min(focus - 5, info.duration - SECONDS))
        with tempfile.TemporaryDirectory(dir=movie.parent) as tmp:
            cut = Path(tmp) / 'sample.mp4'
            subprocess.run([cfg.compose.ffmpeg, '-y','-v','error','-ss',str(start),'-i',str(movie),
                            '-t',str(SECONDS),'-map','0:v:0','-map','0:a?',*encode_args(cfg.compose),
                            '-movflags','+faststart',str(cut)], check=True)
            cut.replace(movie)
        video_index.write(movie,[{**e,'at':e['at']-start} for e in events if start<=e['at']<start+SECONDS])
        video_index.relocate(movie,movie,work)
    print(f'Done: {movie.resolve()}', flush=True)
    return movie


def _reuse_match(cfg, source, view, plan, render):
    full = pipeline.whole_match_job(cfg, source, view.steamid)
    if not full:
        return None
    donor = pipeline.load_plan(full)
    for index, seg in enumerate(donor.segments):
        if seg.round_number != view.round:
            continue
        clip = full / 'clips' / f'clip_{index:03d}.mp4'
        if not clip.is_file():
            continue
        start = hlae.cached_round_start(full, seg, hlae.actual_starts(full))
        if start is None:
            continue
        a = (plan.segments[0].start_tick - start) / plan.tickrate
        length = plan.segments[0].duration_seconds(plan.tickrate)
        try:
            info = probe(clip, cfg.compose.ffmpeg)
        except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
            continue
        if info.fps <= 0 or a < 0 or a + length > info.frames / info.fps + .5 / info.fps:
            continue
        # Keep the normal job layout so the input layer knows where the game
        # picture starts within any black bars. The crop has its own clock.
        out = render / 'clips' / 'clip_000.mp4'
        out.parent.mkdir()
        quality = full / 'record-quality.json'
        if quality.is_file():
            shutil.copy2(quality, render / quality.name)
        subprocess.run([cfg.compose.ffmpeg,'-y','-v','error','-ss',str(a),'-i',str(clip),'-t',str(length),
                        '-map','0:v:0','-map','0:a?',*encode_args(cfg.compose),str(out)],check=True)
        return out
    return None


def run_match(cfg, source, player_query, rounds, placeholder=False):
    cfg = _config(cfg)
    data = load_demo(unpack_demo(source, pipeline.work_root(cfg) / 'demos'))
    player = find_player(data.players, player_query)
    selected = [r for r in data.rounds if not rounds or r.number in rounds]
    view, reason = match_view(data, player.steamid, rounds, round_sides(data.path, selected))
    announce(data.map_name, view.round, player.name, reason)
    suffix = 'match-trial-test' if placeholder else 'match-trial'
    plan, job = pipeline.make_plan(cfg, source, player.steamid, {view.round}, job_suffix=suffix,
                                   event_ticks=list(view.event_ticks), capture_bounds=(view.start_tick, view.end_tick))
    if not plan.segments:
        raise ValueError('No playable source footage for the selected sample.')
    # A previously requested trial may have a measured tick offset of its own.
    # Only seed a fresh job, whose overlays still use the planned starting tick.
    with tempfile.TemporaryDirectory(dir=cfg.video_dir, prefix='compose-') as temporary:
        render = Path(temporary)
        cached = None if placeholder or hlae.actual_starts(job) else _reuse_match(cfg, source, view, plan, render)
        clips = [cached] if cached else pipeline.make_recording(cfg, job, placeholder)
        # Composed parts and overlays depend on every current display toggle. Reuse
        # immutable analysis and compatible raw footage, then freshly compose this sample.
        names = ('plan.json', 'positions.pkl', 'keys.pkl', 'hud.pkl', 'utility.pkl', 'kills.json',
                 'highlights.json', 'victims.json', 'event-index.json', pipeline.FRAG_INDEX_VERSION)
        if not cached:
            names += ('recorded.json', 'record-quality.json')
        for name in names:
            old = job / name
            if old.is_file():
                try:
                    os.link(old, render / name)
                except OSError:
                    shutil.copy2(old, render / name)
        return _finish(cfg, pipeline.make_video(cfg, render, clips))


def run_reel(cfg, title, items, fx, placeholder=False):
    from . import coop_render
    if not items or len({i.mode for i in items}) != 1:
        raise ValueError('Choose one content mode for the trial.')
    cfg = _config(cfg)
    mode = items[0].mode
    if mode == 'coop':
        return _finish(cfg, coop_render.run_coop(cfg, title, items, placeholder, fx, trial=True))
    # Title cards are outside the gameplay being sampled.
    settings = effects.normalize(fx) if mode == 'kills' else effects.for_event_reel(fx)
    settings.update(intro='none', outro='none')
    effects.check_music(settings)
    sources = {}
    # A quick sample only needs later demos when earlier selections have no qualifying action.
    seconds = SECONDS / 2 if settings['camera']['victim'] and mode != 'duel' else SECONDS
    views, focus = reel_views(items, sources, load=lambda item: reel_events.load_sources(cfg, [item], include_sides=True),
                              seconds=seconds)
    first = views[0]
    data = sources[first.demo][0]
    name = next((p.name for p in data.players if p.steamid == first.steamid), first.steamid)
    reason = ('duel' if mode == 'duel' else 'kill' if focus in first.kill_ticks else
              'death' if any(d.tick == focus and d.victim_steamid == first.steamid for d in data.deaths) else 'round')
    announce(data.map_name, first.round, name, reason)
    chosen = [item for item in items if item.demo == first.demo and item.round == first.round and
              item.steamid == first.steamid and (mode != 'duel' or item.opponent == views[1].steamid)]
    movie = reel_events.run_events(cfg, title, chosen, placeholder, settings, trial_views=(sources, views))
    return _finish(cfg, movie)
