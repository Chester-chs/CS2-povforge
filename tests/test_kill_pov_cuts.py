"""Kill POV: how the whole video opens, closes and cuts between its shots.

Every round is one shot. It opens 10 s before its first kill (lead_in: here, with no movement
data and no death nearby, exactly 10 s, or the round's start when that is within 13 s), the
video's last shot stays 8 s after its last kill, and a shot whose player dies before its cut
or within 2 s after it stays until they have fallen. The recording side (reel_events.select_views) and the page's estimate
(reelShots in app.js) are given the same matches here and have to plan the same shots.
"""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import pipeline, reel
from povforge.config import Config
from povforge.demo import event_round_end
from povforge.model import Death, Plan, Player, Round, Segment
from povforge.reel_events import select_views

RATE = 10       # ticks per second: a tick is a tenth of a second


def match(rounds, deaths, last_tick):
    """rounds: (number, freeze end, round end); deaths: (tick, victim, attacker, weapon)."""
    return SimpleNamespace(tickrate=RATE, players=[Player(p, p.upper()) for p in 'abcd'], last_tick=last_tick,
                           rounds=[Round(*r) for r in rounds], deaths=[Death(*d) for d in deaths])


def shots(views):
    return [(v.demo, v.round, v.start_tick, v.end_tick) for v in views]


# name -> (matches, the rounds picked in order, weapon filter, the shots expected)
CASES = {
    # Joined from two matches: each round opens early and plays through 20 s without a kill,
    # and only the very last shot stays long.
    'across matches': (
        {'one.dem': match([(1, 0, 600)], [(200, 'b', 'a', 'ak47'), (400, 'c', 'a', 'ak47')], 700),
         'two.dem': match([(1, 0, 600)], [(300, 'b', 'a', 'ak47'), (500, 'c', 'a', 'ak47')], 700)},
        [('one.dem', 1), ('two.dem', 1)], (),
        [('one.dem', 1, 100, 420), ('two.dem', 1, 200, 580)]),
    # The matches play in the order they were added, not by name.
    'across matches, second added first': (
        {'one.dem': match([(1, 0, 600)], [(200, 'b', 'a', 'ak47')], 700),
         'two.dem': match([(1, 0, 600)], [(300, 'b', 'a', 'ak47')], 700)},
        [('two.dem', 1), ('one.dem', 1)], (),
        [('two.dem', 1, 200, 320), ('one.dem', 1, 100, 280)]),
    # One shot is the first and the last: 10 s before, 8 s after.
    'one shot': (
        {'one.dem': match([(1, 0, 600)], [(300, 'b', 'a', 'ak47')], 700)},
        [('one.dem', 1)], (),
        [('one.dem', 1, 200, 380)]),
    # Kill at 40 s, cut planned at 42 s, the player dies at 43 s: stay until 43.5 s.
    'dies just after the cut': (
        {'one.dem': match([(1, 0, 500), (2, 520, 1000)],
                          [(400, 'b', 'a', 'ak47'), (430, 'a', 'c', 'ak47'), (700, 'b', 'a', 'ak47')], 1100)},
        [('one.dem', 1), ('one.dem', 2)], (),
        [('one.dem', 1, 300, 435), ('one.dem', 2, 600, 780)]),
    'dies before the cut': (
        {'one.dem': match([(1, 0, 500), (2, 520, 1000)],
                          [(400, 'b', 'a', 'ak47'), (410, 'a', 'c', 'ak47'), (700, 'b', 'a', 'ak47')], 1100)},
        [('one.dem', 1), ('one.dem', 2)], (),
        [('one.dem', 1, 300, 415), ('one.dem', 2, 600, 780)]),
    'dies exactly 2 s after the cut': (
        {'one.dem': match([(1, 0, 500), (2, 520, 1000)],
                          [(400, 'b', 'a', 'ak47'), (440, 'a', 'c', 'ak47'), (700, 'b', 'a', 'ak47')], 1100)},
        [('one.dem', 1), ('one.dem', 2)], (),
        [('one.dem', 1, 300, 445), ('one.dem', 2, 600, 780)]),
    'dies later than 2 s after the cut': (
        {'one.dem': match([(1, 0, 500), (2, 520, 1000)],
                          [(400, 'b', 'a', 'ak47'), (441, 'a', 'c', 'ak47'), (700, 'b', 'a', 'ak47')], 1100)},
        [('one.dem', 1), ('one.dem', 2)], (),
        [('one.dem', 1, 300, 420), ('one.dem', 2, 600, 780)]),
    # The last shot: dying inside its 8 s ends the video once the player has fallen.
    'dies during the last shot': (
        {'one.dem': match([(1, 0, 600)], [(300, 'b', 'a', 'ak47'), (360, 'a', 'c', 'ak47')], 700)},
        [('one.dem', 1)], (),
        [('one.dem', 1, 200, 365)]),
    # The first kill comes 3 s into the round and the last one 5 s before the demo ends:
    # both shots take what the round has and no more.
    'not enough footage at the round edges': (
        {'one.dem': match([(1, 50, 300), (2, 330, 620)], [(80, 'b', 'a', 'ak47'), (600, 'c', 'a', 'ak47')], 650)},
        [('one.dem', 1), ('one.dem', 2)], (),
        [('one.dem', 1, 50, 100), ('one.dem', 2, 500, 650)]),
    # The round's start is within 13 s of its first kill: the shot opens with the round.
    'opens with the round': (
        {'one.dem': match([(1, 0, 600)], [(120, 'b', 'a', 'ak47')], 700)},
        [('one.dem', 1)], (),
        [('one.dem', 1, 0, 200)]),
    # A filter picks rounds and never cuts inside one: the AWP kill at 10 s keeps the AK kill at
    # 30 s, and the death right after it ends the video.
    'weapon filter': (
        {'one.dem': match([(1, 0, 500)],
                          [(100, 'b', 'a', 'awp'), (300, 'c', 'a', 'ak47'), (310, 'a', 'd', 'ak47')], 600)},
        [('one.dem', 1)], ('awp',),
        [('one.dem', 1, 0, 315)]),
    # The round without an AWP kill is left out, so the one before it closes the video.
    'weapon filter leaves out the last round': (
        {'one.dem': match([(1, 0, 500), (2, 520, 1000)], [(200, 'b', 'a', 'awp'), (700, 'c', 'a', 'ak47')], 1100)},
        [('one.dem', 1), ('one.dem', 2)], ('awp',),
        [('one.dem', 1, 100, 280)]),
    'filtered three kills followed by two': (
        {'one.dem': match([(1, 0, 700), (2, 740, 1300)],
                          [(200, 'b', 'a', 'ak47'), (400, 'c', 'a', 'awp'), (600, 'd', 'a', 'ak47'),
                           (900, 'b', 'a', 'awp'), (1100, 'c', 'a', 'ak47')], 1400)},
        [('one.dem', 1), ('one.dem', 2)], ('awp',),
        [('one.dem', 1, 100, 620), ('one.dem', 2, 800, 1180)]),
    # Three rounds: each opens 10 s early; the middle one ends with the usual cut.
    'every round opens early': (
        {'one.dem': match([(1, 0, 400), (2, 420, 800), (3, 820, 1200)],
                          [(200, 'b', 'a', 'ak47'), (600, 'b', 'a', 'ak47'), (1000, 'b', 'a', 'ak47')], 1300)},
        [('one.dem', 1), ('one.dem', 2), ('one.dem', 3)], (),
        [('one.dem', 1, 100, 220), ('one.dem', 2, 500, 620), ('one.dem', 3, 900, 1080)]),
}


def planned(name):
    matches, picked, weapons, _ = CASES[name]
    items = [reel.ReelItem(demo, 'a', number, 'kill_events', weapons=list(weapons)) for demo, number in picked]
    return select_views(items, {demo: (data, {}) for demo, data in matches.items()}, 5, 3)


@pytest.mark.parametrize('name', CASES)
def test_the_video_opens_early_closes_late_and_follows_a_death_near_the_cut(name):
    assert shots(planned(name)) == CASES[name][3]


def test_a_round_does_not_open_just_before_someone_else_dies():
    # Teammates trade 9.5 s before the player's first kill: opening at the 10 s mark would show
    # half a second of nothing and then a stranger's frag, so it opens 1.5 s before that death.
    data = match([(1, 0, 600)], [(205, 'c', 'b', 'ak47'), (300, 'b', 'a', 'ak47')], 700)
    view, = select_views([reel.ReelItem('one.dem', 'a', 1, 'kill_events')], {'one.dem': (data, {})}, 5, 3)
    assert (view.start_tick, view.end_tick) == (190, 380)


def test_a_duel_round_opens_early_on_the_first_view_only():
    # One fight seen from both players: the round opens with A's view 10 s before the frag,
    # then B's view of the same moment keeps the pace (5 s before, 3 s after).
    data = match([(1, 0, 600)], [(300, 'b', 'a', 'ak47')], 700)
    sides = {1: {'a': 2, 'b': 3}}
    a, b = select_views([reel.ReelItem('one.dem', 'a', 1, 'duel', 'b')], {'one.dem': (data, sides)}, 5, 3)
    assert (a.steamid, a.start_tick, a.end_tick) == ('a', 200, 330)
    assert (b.steamid, b.start_tick, b.end_tick) == ('b', 250, 330)


def test_a_death_that_is_shown_has_to_be_in_the_recording_and_other_modes_keep_their_pace():
    held, _ = planned('dies just after the cut')
    assert held.event_ticks == (400, 430) and held.kill_ticks == (400,)
    cut, _ = planned('dies later than 2 s after the cut')
    assert cut.event_ticks == (400,)
    # Kills and deaths opens each round 10 s early too, but ends by the pace: nothing stays late.
    matches = CASES['one shot'][0]
    view, = select_views([reel.ReelItem('one.dem', 'a', 1, 'kills_deaths')], {'one.dem': (matches['one.dem'], {})}, 5, 3)
    assert (view.start_tick, view.end_tick) == (200, 330)


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
@pytest.mark.parametrize('name', CASES)
def test_the_page_estimates_the_same_shots_as_the_recording_side_plans(name):
    matches, picked, weapons, _ = CASES[name]
    sources = []
    for demo, data in matches.items():
        rounds = {r.number: r for r in data.rounds}
        events = [{'round': r.number, 'tick': d.tick, 'time': (d.tick - r.freeze_end_tick) / RATE, 'attacker': d.attacker_steamid,
                   'victim': d.victim_steamid, 'weapon': d.weapon, 'pov': True}
                  for d in data.deaths for r in data.rounds if r.freeze_end_tick <= d.tick < event_round_end(data, r)]
        sources.append({'path': demo, 'steamid': 'a', 'info': {'recording_details': {
            'seconds': {}, 'events': events,
            'rounds': [{'number': n, 'start': 0, 'end': (event_round_end(data, r) - r.freeze_end_tick) / RATE}
                       for n, r in rounds.items()]}}})
    # The same shots in seconds from the moment each round's freeze time ends, as the page counts.
    freeze = {(demo, r.number): r.freeze_end_tick for demo, data in matches.items() for r in data.rounds}
    expected = [[v.demo, v.round, (v.start_tick - freeze[v.demo, v.round]) / RATE, (v.end_tick - freeze[v.demo, v.round]) / RATE]
                for v in planned(name)]
    script = r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path'); let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(path.dirname(process.argv[2]),f),'utf8')).join(';'),{
 document:{addEventListener:(_,fn)=>fn()},Alpine:{data:(_,fn)=>factory=fn},setTimeout,clearTimeout});
const given=JSON.parse(process.argv[3]), app=factory(); app.lang='en';
app.reel.content='kill_events'; app.reel.sources=given.sources; app.reel.weapons=given.weapons;
app.reel.items=given.picked.map(([demo,round],i)=>({path:demo,steamid:'a',round,key:'k'+i}));
const shots=app.reelShots.map(s=>[s.item.path,s.item.round,s.start,s.end]);
assert.strictEqual(JSON.stringify(shots),JSON.stringify(given.expected));
const seconds=given.expected.reduce((n,s)=>n+s[3]-s[2],0);
assert.ok(Math.abs(app.reelEstimate.seconds-seconds)<1e-9); assert.strictEqual(app.reelEstimate.segments,given.expected.length);
'''
    app = Path(__file__).parents[1] / 'povforge' / 'gui' / 'static' / 'app.js'
    given = json.dumps({'sources': sources, 'picked': picked, 'weapons': list(weapons), 'expected': expected})
    result = subprocess.run(['node', '-', str(app), given], input=script, capture_output=True, text=True, encoding='utf-8', timeout=20)
    assert result.returncode == 0, result.stderr


def test_a_new_recording_reaches_as_far_as_the_first_and_last_shot(tmp_path, monkeypatch):
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    data = match([(1, 0, 220), (2, 260, 400)], [(150, 'b', 'a', 'ak47')], 500)
    data.round_starts, data.map_name = [0, 250], 'de_test'
    monkeypatch.setattr(pipeline, 'load_demo', lambda _: data)
    monkeypatch.setattr(pipeline, 'plan_segments', lambda *a, **kw: [Segment(1, 0, 220, 'round_end')])
    demo = tmp_path / 'match.dem'
    demo.write_bytes(b'demo')
    cfg = Config(output_dir=tmp_path / 'out')
    usual, usual_job = pipeline.make_plan(cfg, demo, 'a', {1}, 'events', (5, 3), event_ticks=[150])
    assert (usual.segments[0].start_tick, usual.segments[0].end_tick) == (90, 190)       # the pace plus a second each side
    # The shot runs from 5 s to 23 s; the round's footage ends at 25 s.
    wide, wide_job = pipeline.make_plan(cfg, demo, 'a', {1}, 'events', (5, 3), event_ticks=[150], cover={1: (50, 230)})
    assert (wide.segments[0].start_tick, wide.segments[0].end_tick) == (40, 240)
    assert wide_job != usual_job, 'clips recorded for the shorter cut must not be taken for these'
    # Never beyond what the round has.
    edge, _ = pipeline.make_plan(cfg, demo, 'a', {1}, 'events', (5, 3), event_ticks=[150], cover={1: (-40, 400)})
    assert (edge.segments[0].start_tick, edge.segments[0].end_tick) == (0, 250)


def test_a_minute_without_a_kill_stays_in_the_recording_and_in_the_video(tmp_path, monkeypatch):
    from povforge import reel_events
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    data = match([(1, 0, 1000)], [(200, 'b', 'a', 'ak47'), (800, 'c', 'a', 'awp')], 1100)
    data.round_starts, data.map_name = [0], 'de_test'
    monkeypatch.setattr(pipeline, 'load_demo', lambda _: data)
    monkeypatch.setattr(pipeline, 'plan_segments', lambda *a, **kw: [Segment(1, 0, 1000, 'round_end')])
    monkeypatch.setattr(reel_events, 'load_sources', lambda *a: {str(demo): (data, {})})
    monkeypatch.setattr(reel_events, 'probe', lambda *a: SimpleNamespace(duration=100, frames=6000, fps=60))
    monkeypatch.setattr(reel, '_plain_join', lambda cfg, title, order: order)
    demo = tmp_path / 'match.dem'
    demo.write_bytes(b'demo')
    recorded = []

    def record(cfg_, job, *a):
        recorded.extend((s.start_tick, s.end_tick) for s in pipeline.load_plan(job).segments)
        clip = job / 'clips' / 'clip_000.mp4'
        clip.parent.mkdir(exist_ok=True)
        clip.write_bytes(b'fixture')
        return [clip]
    monkeypatch.setattr(pipeline, 'make_recording', record)
    (_, start, end, kills), = reel.run(Config(output_dir=tmp_path / 'out'), 'Whole round',
                                       [reel.ReelItem(str(demo), 'a', 1, 'kill_events', weapons=['awp'])])
    assert len(recorded) == 1 and recorded[0][0] <= 100 and recorded[0][1] >= 880, 'one clip holds the whole shot'
    assert end - start == pytest.approx(78) and kills == pytest.approx([10, 70])


@pytest.mark.parametrize('recorded_until, recorded_again', [(200, True), (240, False)])
def test_a_whole_match_recording_too_short_for_the_last_shot_is_recorded_again(tmp_path, monkeypatch, recorded_until, recorded_again):
    from povforge import reel_events
    demo = tmp_path / 'test.dem'
    demo.write_bytes(b'demo')
    cfg = Config(output_dir=tmp_path / 'output')
    data = match([(1, 0, 180)], [(150, 'b', 'a', 'ak47')], 300)     # the only shot: 5 s to 23 s

    def job(name, segment):
        folder = pipeline.work_root(cfg) / name
        (folder / 'clips').mkdir(parents=True)
        plan = Plan(str(demo), 'de_test', RATE, Player('a', 'A'), [segment])
        (folder / 'plan.json').write_text(json.dumps(plan.to_dict()))
        (folder / 'clips' / 'clip_000.mp4').write_bytes(b'fixture')
        return folder, plan
    whole, _ = job('whole', Segment(1, 0, recorded_until, 'round_end'))
    monkeypatch.setattr(reel_events, 'load_sources', lambda *a: {str(demo): (data, {})})
    monkeypatch.setattr(pipeline, 'whole_match_job', lambda *a: whole)
    monkeypatch.setattr(pipeline, 'recording_jobs', lambda *a, **kw: iter(()))
    monkeypatch.setattr(reel_events, 'probe', lambda *a: SimpleNamespace(duration=30, frames=1800, fps=60))
    asked = []

    def make(cfg_, demo_, sid, rounds, **kw):
        asked.append((rounds, kw['cover']))
        return job('again', Segment(1, 40, 240, 'round_end'))[::-1]
    monkeypatch.setattr(pipeline, 'make_plan', make)
    monkeypatch.setattr(pipeline, 'make_recording', lambda *a: [pipeline.work_root(cfg) / 'again' / 'clips' / 'clip_000.mp4'])
    monkeypatch.setattr(reel, '_plain_join', lambda cfg, title, order: order)
    (clip, start, end, kills), = reel.run(cfg, 'Last shot', [reel.ReelItem(str(demo), 'a', 1, 'kill_events')])
    if recorded_again:
        assert asked == [({1}, {1: (50, 230)})]
        assert clip.parent.parent.name == 'again' and (start, end, kills) == (1.0, 19.0, [10.0])
    else:
        assert asked == []
        assert clip.parent.parent == whole and (start, end, kills) == (5.0, 23.0, [10.0])
