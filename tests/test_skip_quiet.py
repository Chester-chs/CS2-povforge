"""Opt-in cuts inside a round. Game capture is never started, including on a cache miss."""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from povforge import cli, cut_rules, effects, hlae, pipeline, recording_details, reel, reel_events, video_index
from povforge.agent import service
from povforge.config import Config
from povforge.gui.server import Queue
from povforge.media import probe
from povforge.model import Plan, Player, Segment
from test_gui import FakeJob
from test_kill_pov_cuts import RATE, match

MODES = ('kill_events', 'kills_deaths', 'kills')


def test_quiet_rules_for_the_page():
    assert cut_rules.for_page()['post_death'] == Config().plan.post_death_seconds == 2
    assert (cut_rules.QUIET_GAP, cut_rules.QUIET_AFTER, cut_rules.QUIET_BEFORE) == (10, 3, 5)
    assert {'quiet_gap': 10, 'quiet_after': 3, 'quiet_before': 5}.items() <= cut_rules.for_page().items()


@pytest.mark.parametrize('events,expected', [
    ([], [(2, 80)]),
    ([30], [(2, 80)]),
    ([15, 15, 25], [(2, 80)]),
    ([15, 25 + 1/64], [(2, 18), (20 + 1/64, 80)]),
    ([15, 15, 30, 40, 55, 70], [(2, 18), (25, 43), (50, 58), (65, 80)]),
])
def test_strict_gap_in_seconds_and_ticks(events, expected):
    assert cut_rules.without_quiet(2, 80, events) == expected
    ticks = [round(t * 64) for t in events]
    assert cut_rules.without_quiet(128, 5120, ticks, rate=64) == [(a*64, b*64) for a, b in expected]


def selection(mode):
    # Only rounds 1-3 contain an AWP kill. The AK at 30s bridges exactly 10s, then 10s + one
    # tick elapse. Round 2 ends in a nearby death. Round 3 has a death 15s after the last kill.
    data = match([(1, 0, 600), (2, 700, 1300), (3, 1400, 2000), (4, 2100, 2500)], [
        (200, 'b', 'a', 'hegrenade'), (200, 'c', 'a', 'hegrenade'),
        (300, 'd', 'a', 'ak47'), (401, 'e', 'a', 'awp'),
        (900, 'b', 'a', 'awp'), (1050, 'c', 'a', 'ak47'), (1080, 'a', 'd', 'ak47'),
        (1600, 'b', 'a', 'awp'), (1750, 'c', 'a', 'ak47'), (1900, 'a', 'd', 'ak47'),
        (2250, 'b', 'a', 'deagle'),
    ], 2600)
    data.players.append(Player('e', 'E'))
    order = [1, 2, 3, 4] if mode == 'kills' else [4, 3, 2, 1]
    items = [reel.ReelItem('test.dem', 'a', n, mode, weapons=['awp', 'ak47', 'hegrenade']) for n in order]
    return items, data


@pytest.mark.parametrize('mode', MODES)
def test_views_keep_round_edges_deaths_and_all_selected_kills(mode):
    items, data = selection(mode)
    args = items, {'test.dem': (data, {})}, 5, 3
    pov, deaths = mode == 'kill_events', mode == 'kills_deaths'
    ends = {'kill_events': (421, 1085, 1830), 'kills_deaths': (431, 1110, 1930),
            'kills': (431, 1080, 1780)}[mode]
    last_two = (1050, 1080) if pov or deaths else (1050,)

    def rows(views):
        return [(v.round, v.start_tick, v.end_tick, v.event_ticks, v.kill_ticks) for v in views]

    whole = reel_events.select_views(*args)
    assert whole == reel_events.select_views(*args, skip_quiet=False)
    assert rows(whole) == [
        (1, 100, ends[0], (200, 300, 401), (200, 200, 300, 401)),
        (2, 800, ends[1], (900, *last_two), (900, 1050)),
        (3, 1500, ends[2], (1600, 1750, 1900) if deaths else (1600, 1750), (1600, 1750)),
    ]
    expected = [
        (1, 100, 330, (200, 300), (200, 200, 300)),
        (1, 351, ends[0], (401,), (401,)),
        (2, 800, 930, (900,), (900,)),
        (2, 1000, ends[1], last_two, (1050,)),
        (3, 1500, 1630, (1600,), (1600,)),
        (3, 1700, 1780 if deaths else ends[2], (1750,), (1750,)),
    ]
    if deaths:
        expected.append((3, 1850, 1930, (1900,), ()))
    assert rows(reel_events.select_views(*args, skip_quiet=True)) == expected


def test_duel_keeps_both_players_and_the_paced_second_view():
    data = match([(1, 0, 600)], [(200, 'b', 'a', 'ak47')], 700)
    args = [reel.ReelItem('test.dem', 'a', 1, 'duel', 'b')], {'test.dem': (data, {1: {'a': 2, 'b': 3}})}, 5, 3
    views = reel_events.select_views(*args, skip_quiet=True)
    assert views == reel_events.select_views(*args)
    assert [(v.steamid, v.start_tick, v.end_tick) for v in views] == [('a', 100, 230), ('b', 150, 230)]


PAGE = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f => fs.readFileSync(path.join(process.argv[1], f), 'utf8')).join(';'), {
  document: {addEventListener: (_, fn) => fn()}, Alpine: {data: (_, fn) => factory = fn}, setTimeout, clearTimeout
});
const {mode, info, enabled, weapons, rounds, pace, defaults, rules} = JSON.parse(fs.readFileSync(0, 'utf8'));
const app = factory();
app.get = async () => ({
  job: app.job, prefs:{reel_fx:{skip_quiet:enabled, pace}}, effects:{defaults}, cut_rules:rules
});
app.refresh().then(async () => {
  app.reel.content = mode;
  app.reel.title = 'Test';
  app.reel.weapons = weapons;
  app.reel.sources = [{path:'test.dem', steamid:'a', info}];
  const emptyNote = app.quietNote;
  app.reel.items = rounds.map(round => ({path:'test.dem', mode, round, steamid:'a', key:'r'+round,
    opponent:'b', teammate:'c', replayKeys:[], tickrate:10, clutchRound:{start_tick:0,end_tick:600}}));
  const shots = mode === 'coop' ? [] : app.reelShots.map(s => [s.item.round, s.start, s.end]);
  const result = {shots, ...app.reelEstimate, emptyNote, note:app.quietNote, canSkip:app.canSkipQuiet,
    restored:app.fx.skip_quiet, skips:app.skipsQuiet, whole:app.wholeShots.length,
    kills:app.reelShots.map(s => s.events.filter(e => e.attacker === 'a').map(e => e.tick))};
  if (mode === 'kills') {
    result.listed = app.reel.items.map(i => app.itemEvents(i).map(e => e.tick));
    result.summary = app.reel.items.map(i => app.weaponSummary(i));
    result.music = app.musicTimeline;
  }
  app.checkRecording = async () => true;
  app.post = async (url, body) => { result.sent = body.effects.skip_quiet; return {queue:{paused:false}}; };
  await app.startReel(true);
  app.reel.weapons = [];
  app.reel.items = app.reel.items.filter(i => i.round === 4);  // one Deagle kill in selection(), no gaps
  result.noGap = app.quietNote;
  process.stdout.write(JSON.stringify(result));
});
"""


def run_page(mode, data, enabled, rounds, weapons=(), pace='normal'):
    info = {'tickrate': data.tickrate, 'recording_details': recording_details.build(data)}
    if mode == 'duel':
        info['duels'] = [dict(tick=200, attacker='a', victim='b')]
    given = dict(mode=mode, info=info, enabled=enabled, weapons=weapons, rounds=rounds, pace=pace,
                 defaults=effects.DEFAULTS, rules=cut_rules.for_page())
    static = Path(__file__).parents[1] / 'povforge' / 'gui' / 'static'
    result = subprocess.run(['node', '-e', PAGE, str(static)], input=json.dumps(given),
                            capture_output=True, text=True, encoding='utf-8', timeout=15)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('enabled', [False, True])
def test_ak_ak_usp_ak_preview_and_edit_share_the_same_64_tick_windows(enabled):
    # Anonymised timings from Inferno R3. The native USP notice is visible
    # until about 8.23 seconds after the third frag in the 120 FPS take.
    freeze = 18717
    data = match([(1, freeze, 24121)], [
        (21698, 'b', 'a', 'ak47'), (23186, 'c', 'a', 'ak47'),
        (23325, 'd', 'a', 'usp_silencer'), (23993, 'e', 'a', 'ak47'),
    ], 24400)
    data.players.append(Player('e', 'E'))
    data.tickrate = 64
    page = run_page('kills', data, enabled, [1], ['ak47'])
    item = reel.ReelItem('test.dem', 'a', 1, weapons=['ak47'])
    _, plans = reel._filtered_highlights([item], {'test.dem': (data, {})}, (5, 3), 2)
    actual = [(a, b) for cut in plans['test.dem', 'a', 1]
              for a, b in (cut_rules.without_quiet(cut.start, cut.stop, cut.kills, 64)
                           if enabled else [(cut.start, cut.stop)])]
    assert [(freeze + a * 64, freeze + b * 64) for _, a, b in page['shots']] == actual
    assert actual[-1] == (23863, 24185)
    assert not any(a <= 23325 < b for a, b in actual)
    assert [tick for shot in page['kills'] for tick in shot] == [21698, 23186, 23993]
    assert page['seconds'] == pytest.approx(sum(b - a for a, b in actual) / 64)


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
@pytest.mark.parametrize('saved', ['true', 1])
def test_bad_saved_setting_restores_an_unchecked_switch(saved):
    _, data = selection('kills')
    page = run_page('kills', data, saved, [1])
    # Alpine binds the checkbox directly to fx.skip_quiet. Checking the submitted value
    # alone would miss a truthy saved value showing a checked switch on an uncut video.
    assert page['restored'] is False
    assert page['skips'] is page['sent'] is False
    assert page['segments'] == 1 and page['note'] == ''


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
@pytest.mark.parametrize('mode', (*MODES, 'duel', 'coop'))
@pytest.mark.parametrize('enabled', [False, True])
def test_page_estimate_and_submitted_effect(mode, enabled):
    items, data = selection(mode if mode in MODES else 'kills')
    rounds = [i.round for i in items] if mode in MODES else [1]
    page = run_page(mode, data, enabled, rounds, items[0].weapons if mode in MODES else [])
    assert page['emptyNote'] == ''
    assert page['canSkip'] is (mode in MODES)
    assert page['sent'] is page['skips'] is (enabled and mode in MODES)
    if not page['skips']:
        assert page['note'] == page['noGap'] == ''
    if mode in MODES:
        views = reel_events.select_views(items, {'test.dem': (data, {})}, 5, 3, skip_quiet=enabled)
        freeze = {r.number: r.freeze_end_tick for r in data.rounds}
        assert page['segments'] == len(page['shots']) == len(views)
        for shot, v in zip(page['shots'], views):
            assert shot == pytest.approx([v.round, (v.start_tick - freeze[v.round])/RATE,
                                          (v.end_tick - freeze[v.round])/RATE])
        assert page['kills'] == [list(v.kill_ticks) for v in views]
        assert page['seconds'] == pytest.approx(sum(v.end_tick - v.start_tick for v in views)/RATE)
        whole = reel_events.select_views(items, {'test.dem': (data, {})}, 5, 3)
        assert page['whole'] == len(whole)
        if enabled:
            saved = round(sum(v.end_tick - v.start_tick for v in whole)/RATE - page['seconds'])
            assert f"{len(views) - len(whole)} 处" in page['note']
            assert f'{saved // 60}:{saved % 60:02d}' in page['note']
            assert '视频不变' in page['noGap']
    else:
        assert (page['seconds'], page['segments']) == ((21, 2) if mode == 'duel' else (60, 1))


@pytest.mark.parametrize('fx,expected', [
    ({}, False), ({'skip_quiet': None}, False), ({'skip_quiet': 1}, False),
    ({'skip_quiet': 'true'}, False), ({'skip_quiet': False}, False), ({'skip_quiet': True}, True),
])
def test_only_true_enables_skipping_in_settings_and_cli_specs(tmp_path, monkeypatch, fx, expected):
    assert effects.DEFAULTS['skip_quiet'] is False
    assert effects.normalize(fx)['skip_quiet'] is expected
    assert effects.for_event_reel(fx)['skip_quiet'] is expected
    assert effects.is_plain(fx)
    spec = tmp_path / 'reel.json'
    spec.write_text(json.dumps({'items': [dict(demo='test.dem', steamid='a', round=1)], 'effects': fx}))
    received = []
    monkeypatch.setattr(reel, 'run', lambda *args, **kwargs: received.append(kwargs['fx']))
    cli._cmd_reel(SimpleNamespace(spec=spec, title=None, placeholder=False, trial=False), Config())
    assert received[0]['skip_quiet'] is expected


@pytest.fixture
def agent_app(tmp_path, monkeypatch):
    from test_agent_service import MIRAGE
    monkeypatch.setattr(service, '_read', lambda *_: MIRAGE)
    prefs, job = {'reel_fx': {}}, FakeJob()
    return SimpleNamespace(job=job, prefs=prefs, setup=SimpleNamespace(status=dict),
                           queue=Queue(job, prefs, store=tmp_path / 'queue.json'))


@pytest.mark.parametrize('mode,saved,override,expected', [
    ('kills', True, None, True), ('kill_events', True, None, True),
    ('kills_deaths', True, False, False), ('kill_events', False, True, True),
    ('duel', True, None, False), ('duel', False, True, False),
])
def test_agent_overrides_and_recovered_queue(agent_app, mode, saved, override, expected):
    agent_app.prefs['reel_fx']['skip_quiet'] = saved
    args = dict(demos=['test.dem'], player='NiKo', mode=mode, opponent='ZywOo')
    direct = service.add_reel(agent_app, **args, skip_quiet=override)
    assert direct['queued']['skip_quiet'] is expected
    choice = {True: 'yes', False: 'no', None: 'app'}[override]
    follow_app = [{}, {'skip_quiet': None}, {'skip_quiet': ''}, {'skip_quiet': 'app'}]
    for option in (follow_app if override is None else [{'skip_quiet': choice}]):
        response = service.call(agent_app, 'add_reel', {**args, **option}, library=None)
        assert response['queued']['skip_quiet'] is expected
    assert not agent_app.job.started and agent_app.prefs['reel_fx']['skip_quiet'] is saved
    restored = Queue(FakeJob(), agent_app.prefs, store=agent_app.queue.store).snapshot()['items']
    assert len(restored) == (5 if override is None else 2)
    assert all(item['effects']['skip_quiet'] is expected for item in restored)


@pytest.mark.parametrize('invalid', [True, False, 1, 'true', 'false', 'auto'])
def test_agent_rejects_invalid_choices_before_queueing(agent_app, invalid):
    args = dict(demos=['test.dem'], player='NiKo', skip_quiet=invalid)
    with pytest.raises(service.AgentError, match='skip_quiet'):
        service.call(agent_app, 'add_reel', args, library=None)
    assert agent_app.queue.snapshot()['items'] == []


@pytest.mark.parametrize('mode', MODES)
def test_auto_mm_forwards_saved_preference(tmp_path, mode):
    from test_auto_mm import make, write
    watcher, folder, queue, _, _, clock = make(tmp_path, prefs={'reel_fx': {'skip_quiet': True}})
    watcher.configure({'enabled': True, 'mode': mode})
    clock.t += 60
    write(folder / 'match730_new.dem', at=clock.t - 10)
    watcher.tick()
    watcher.tick()
    queued, = queue.reels
    assert queued['fx']['skip_quiet'] is True
    assert {item['mode'] for item in queued['items']} == {mode}


@pytest.fixture
def no_capture(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('Expected one reusable take; game capture must never start')
    monkeypatch.setattr(hlae, 'record', unexpected)
    monkeypatch.setattr(pipeline, 'make_recording', unexpected)


@pytest.mark.parametrize('mode', MODES)
def test_new_plan_records_one_continuous_take_and_rebases_kills(tmp_path, monkeypatch, no_capture, mode):
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    demo = tmp_path / 'test.dem'
    demo.write_bytes(b'demo')
    data = match([(1, 0, 600)], [(200, 'b', 'a', 'ak47'), (500, 'c', 'a', 'awp')], 700)
    data.round_starts, data.map_name = [0], 'de_test'
    monkeypatch.setattr(pipeline, 'load_demo', lambda *_: data)
    monkeypatch.setattr(pipeline, 'plan_segments', lambda *a, **kw: [Segment(1, 0, 600, 'round_end')])
    monkeypatch.setattr(reel_events, 'load_sources', lambda *_: {str(demo): (data, {})})
    recorded = []

    def record(cfg, job, placeholder):
        seg, = pipeline.load_plan(job).segments
        recorded.append(seg)
        clip = job / 'clips' / 'clip_000.mp4'
        clip.parent.mkdir()
        clip.write_bytes(b'fixture')
        return [clip]

    monkeypatch.setattr(pipeline, 'make_recording', record)
    monkeypatch.setattr(reel, '_plain_join', lambda cfg, title, order: order)
    for module in (reel_events, reel):
        monkeypatch.setattr(module, 'probe', lambda *_: SimpleNamespace(duration=60))
    item = reel.ReelItem(str(demo), 'a', 1, mode, weapons=['awp', 'ak47'])
    first, second = reel.run(Config(output_dir=tmp_path / 'out'), 'Test', [item], fx={'skip_quiet': True})
    seg, = recorded
    stop = 580 if mode == 'kill_events' else 530
    assert seg.start_tick <= 100 and seg.end_tick >= stop
    assert first[0] == second[0]
    assert first[1:] == ((100 - seg.start_tick)/RATE, (230 - seg.start_tick)/RATE, [10])
    assert second[1:] == ((450 - seg.start_tick)/RATE, (stop - seg.start_tick)/RATE, [5])


def highlight_match():
    # Seconds after freeze time. The first round has no kill in the recording, so an
    # unfiltered selection keeps its last 8s. AWP filtering must drop that round only.
    rate = 64
    awp = (20, 'b', 'a', 'awp')
    death = (34, 'a', 'c', 'ak47')
    fire = (37, 'd', 'a', 'inferno')
    rows = [
        [death, fire],
        [awp, death, fire],                              # fire lands after the recording stopped
        [awp, death, (35, 'd', 'a', 'inferno')],       # fire lands one second after death
        [awp, (21, 'a', 'c', 'ak47')],                 # the normal 3s tail just fits
        [awp, fire],                                    # no death
        [awp, (20.5, 'a', 'c', 'ak47')],               # the normal tail must be shortened
    ]
    # Rounds 7-9 straddle the exclusive end of the recording at 36s.
    rows.extend([awp, death, (36 + tick/rate, 'd', 'a', 'inferno')] for tick in (-1, 0, 1))
    rounds = [(i + 1, i*80*rate, (i*80 + 70)*rate) for i in range(len(rows))]
    events = [(round((i*80 + sec)*rate), victim, killer, weapon)
              for i, row in enumerate(rows) for sec, victim, killer, weapon in row]
    data = match(rounds, events, len(rows)*80*rate)
    data.tickrate, data.map_name, data.round_starts = rate, 'de_test', [start for _, start, _ in rounds]
    return data


def highlight_order(tmp_path, monkeypatch, data, weapons, enabled, pace):
    """Use the real plan and highlight cuts. Only the parser, capture and encode are stand-ins."""
    from povforge import planner
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    demo = tmp_path / 'test.dem'
    demo.write_bytes(b'demo')
    monkeypatch.setattr(pipeline, 'load_demo', lambda *_: data)
    # fake_parser provides a fixed segment and no positions. Restore the planner with a
    # player present at every freeze end, so death limits and trimming both run for real.
    monkeypatch.setattr(pipeline, 'plan_segments', planner.plan_segments)
    monkeypatch.setattr(pipeline.Track, 'alive_at', lambda *_: True)
    monkeypatch.setattr(reel_events, 'load_sources', lambda *_: {str(demo): (data, {})})
    segments = {}

    def record(cfg, job, placeholder):
        clips = job / 'clips'
        clips.mkdir()
        for i, seg in enumerate(pipeline.load_plan(job).segments):
            clip = clips / f'clip_{i:03d}.mp4'
            clip.touch()
            segments[clip] = seg
        return list(segments)

    monkeypatch.setattr(pipeline, 'make_recording', record)
    monkeypatch.setattr(reel, 'probe', lambda clip, _: SimpleNamespace(
        duration=segments[clip].duration_seconds(data.tickrate)))
    monkeypatch.setattr(reel, '_plain_join', lambda cfg, title, order: order)
    items = [reel.ReelItem(str(demo), 'a', r.number, 'kills', weapons=weapons) for r in data.rounds]
    order = reel.run(Config(output_dir=tmp_path / 'out'), 'Highlights', items, fx={'skip_quiet': enabled, 'pace': pace})
    return order, segments


def check_highlight_timelines(tmp_path, monkeypatch, order, expected):
    """Feed the actual cuts to both index paths, the beat matcher and the running counter.
    Keep full tick precision here. Only the page rounds its music times to hundredths.
    """
    from unittest.mock import Mock
    from povforge import music_sync

    moments = [effects.Moment(*span, events=marks) for span, marks in zip(order, order.markers, strict=True)]
    plain = video_index.flatten(order.markers, [m.length for m in moments])
    assert [e['at'] for e in plain if e['kind'] == 'kill'] == pytest.approx(expected)

    # No encoding in this matrix: report the planned lengths back to the real compositor.
    lengths = {}

    def write_video(cmd, filters, audio, base, head, tail, total, fps, settings):
        assert head == tail == 0
        lengths[base] = total
        return None, base, None

    counter = Mock(wraps=effects._counter_filters)
    sync = Mock(return_value={'reason': 'no music in this fixture'})
    monkeypatch.setattr(effects, '_counter_filters', counter)
    monkeypatch.setattr(effects, 'has_audio', lambda *_: False)
    monkeypatch.setattr(effects, '_write_video', write_video)
    monkeypatch.setattr(effects, '_seconds', lambda path, *_: lengths.get(path, 0))
    monkeypatch.setattr(effects, '_run', lambda *_: None)
    monkeypatch.setattr(music_sync, 'analyze', lambda *_: None)
    monkeypatch.setattr(music_sync, 'choose_offset', sync)
    song, out = tmp_path / 'track.mp3', tmp_path / 'counted.mp4'
    song.touch()
    out.touch()
    fx = {'kill_counter': True, 'music': str(song), 'music_sync': True}
    effects.build(moments, fx, out, tmp_path / 'effects', (320, 180), 64, Config().compose)
    assert video_index.read(out) == plain
    assert sync.call_args.args[1] == pytest.approx(expected)
    counted, cursor = [], 0
    for call, m in zip(counter.call_args_list, moments, strict=True):
        initial, times = call.args[:2]
        assert initial == len(counted)
        counted.extend(cursor + time for time in times)
        cursor += m.length
    assert counted == pytest.approx(expected)


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
@pytest.mark.parametrize('enabled', [False, True])
@pytest.mark.parametrize('weapons', [(), ('awp',)], ids=['unfiltered', 'awp'])
@pytest.mark.parametrize('pace,tail', [('tight', .8), ('normal', 3), ('long', 2.5)])
def test_highlight_page_matches_real_cuts(tmp_path, monkeypatch, no_capture, enabled, weapons, pace, tail):
    data = highlight_match()
    order, segments = highlight_order(tmp_path, monkeypatch, data, weapons, enabled, pace)
    page = run_page('kills', data, enabled, [r.number for r in data.rounds], weapons, pace)
    rate = data.tickrate
    freeze = {r.number: r.freeze_end_tick for r in data.rounds}
    # Check the actual end of every round as well as agreement between planner and page.
    ends = {2: 20 + tail, 3: min(35 + tail, 36), 4: min(20 + tail, 23),
            5: 37 + tail, 6: min(20 + tail, 22.5), 7: 36, 8: 20 + tail, 9: 20 + tail}
    if not weapons:
        ends[1] = 36
        assert order[0][1:] == (28, 36, [])
    else:
        ends.update({r: 20 + tail for r in (3, 5, 7)})
    assert page['whole'] == len(ends)
    assert page['segments'] == len(page['shots']) == len(order) == len(ends) + (3 if enabled and not weapons else 0)
    cursor, timeline, actual_ends = 0, [], {}
    for i, (clip, start, stop, kills) in enumerate(order):
        seg = segments[clip]
        n = seg.round_number
        offset = (seg.start_tick - freeze[n])/rate
        actual_ends[n] = offset + stop
        assert page['shots'][i] == pytest.approx([n, offset + start, offset + stop])
        assert page['kills'][i] == [round(seg.start_tick + (start + k)*rate) for k in kills]
        timeline.extend(cursor + k for k in kills)
        cursor += stop - start
    assert actual_ends == pytest.approx(ends)
    assert page['seconds'] == pytest.approx(cursor)
    assert page['music']['kills'] == [round(t, 2) for t in timeline]
    assert page['music']['total'] == round(cursor, 2)
    check_highlight_timelines(tmp_path, monkeypatch, order, timeline)
    if weapons:
        assert page['kills'] == [[freeze[n] + 20 * rate] for n in range(2, 10)]
        assert page['listed'][1] == [freeze[2] + 20 * rate]
        assert '燃烧伤害' not in page['summary'][1]
        if enabled:
            assert '视频不变' in page['note']
        return
    if enabled:
        assert '3 处' in page['note'] and '0:24' in page['note']
    # Only the tick just before 36s has its own frame. The other two rounds end on the AWP tail.
    before_end = [[7, 10, 23], [7, 31 - 1/rate, 36]] if enabled else [[7, 10, 36]]
    assert [s for s in page['shots'] if s[0] >= 7] == [*before_end, [8, 10, 20 + tail], [9, 10, 20 + tail]]
    boundary = [(s[0], kills) for s, kills in zip(page['shots'], page['kills'], strict=True) if s[0] >= 7]
    first = freeze[7] + 20*rate
    fire = freeze[7] + 36*rate - 1
    kept = [(7, [first]), (7, [fire])] if enabled else [(7, [first, fire])]
    assert boundary == [*kept, (8, [freeze[8] + 20*rate]), (9, [freeze[9] + 20*rate])]
    # Round 2's late fire kill remains in the match details despite having no footage.
    assert page['listed'][1] == [freeze[2] + t*rate for t in (20, 37)]
    assert '燃烧伤害' in page['summary'][1]


def video(path, seconds, color):
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'color=c={color}:s=320x180:r=10',
                    '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', str(seconds),
                    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', str(path)], check=True)


@pytest.fixture
def media_config(tmp_path, no_capture):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('FFmpeg and ffprobe required')
    cfg = Config(output_dir=tmp_path / 'out')
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 10
    cfg.compose.ffmpeg, cfg.compose.preset, cfg.compose.crf = shutil.which('ffmpeg'), 'ultrafast', 10
    cfg.upload.enabled = False
    return cfg


def test_coop_keeps_the_whole_clutch_even_if_the_spec_requests_skipping(tmp_path, monkeypatch, media_config):
    from povforge import coop_capture
    sides = {1: {'11': 2, '12': 2, '21': 3, '22': 3}}
    data = match([(1, 0, 299)], [(100, '21', '11', 'ak47'), (250, '22', '11', 'awp')], 300)
    data.players = [Player(sid, sid) for sid in sides[1]]
    data.path, data.map_name, data.winners = tmp_path / 'test.dem', 'de_test', {299: 2}
    item = reel.ReelItem(str(data.path), '11', 1, 'coop', teammate='12')
    monkeypatch.setattr(reel_events, 'load_sources', lambda *_: {item.demo: (data, sides)})
    monkeypatch.setattr(coop_capture, 'record_shots', lambda *a, **kw: pytest.fail('No game capture'))
    out = reel.run(media_config, 'Clutch', [item], placeholder=True, fx={'skip_quiet': True})
    assert_index(out, 30, [('round', 0), ('kill', 10), ('kill', 25)], [])


@pytest.fixture
def cached_round(tmp_path, monkeypatch, media_config):
    """A real whole-match cache entry with a single physical clip and saved game events."""
    cfg = media_config
    demo = tmp_path / 'test.dem'
    demo.write_bytes(b'demo')
    job = pipeline.work_root(cfg) / 'test__A'
    hlae.prepare_quality_cache(job, cfg.record)
    clip = job / 'clips' / 'clip_000.mp4'
    clip.parent.mkdir()
    video(clip, 50, 'black')
    plan = Plan(str(demo), 'de_test', RATE, Player('a', 'A'), [Segment(1, 0, 500, 'round_end')])
    (job / 'plan.json').write_text(json.dumps(plan.to_dict()), encoding='utf-8')

    def prepare(mode, single=False):
        events = [(150, '22', 'a', 'awp')]
        if not single:
            events.append((300, '33', 'a', 'ak47'))
        if mode == 'kills_deaths':
            events.append((450, 'a', '44', 'ak47'))
        data = match([(1, 0, 490)], events, 500)
        pipeline.refresh_frag_index(job, plan, data)
        pipeline.victim_rounds(job, plan, data)
        monkeypatch.setattr(reel_events, 'load_sources', lambda *_: {str(demo): (data, {})})
        return cfg, [reel.ReelItem(str(demo), 'a', 1, mode, weapons=['awp', 'ak47'])]
    return prepare


def assert_index(output, duration, events, cuts):
    assert probe(output, 'ffmpeg').duration == pytest.approx(duration, abs=.1)
    index = video_index.read_data(output)
    assert [e['kind'] for e in index['events']] == [kind for kind, _ in events]
    assert [e['at'] for e in index['events']] == pytest.approx([t for _, t in events], abs=.05)
    assert [c['at'] for c in index['cuts']] == pytest.approx(cuts, abs=.05)
    for c in index['cuts']:
        if c['kind'] == 'cut':
            assert (c['round'], c['map'], c['player']) == (1, 'de_test', 'A')
    return index


@pytest.mark.parametrize('mode,full,short', [('kills', 28, 21), ('kill_events', 33, 26), ('kills_deaths', 43, 29)])
def test_same_recording_exports_both_edits_and_indexes_each_round_once(cached_round, mode, full, short):
    cfg, items = cached_round(mode)
    # The first 5s are trimmed even in the uncut edit: kills occur at 10s and 25s on its clock.
    whole = reel.run(cfg, 'Whole', items)
    short_edit = reel.run(cfg, 'Short', items, fx={'skip_quiet': True})
    death = mode == 'kills_deaths'
    assert_index(whole, full, [('round', 0), ('kill', 10), ('kill', 25)] + ([('death', 40)] if death else []), [])
    index = assert_index(short_edit, short, [('round', 0), ('kill', 10), ('kill', 18)] +
                         ([('death', 26)] if death else []), [13, 21] if death else [13])
    assert [c['kind'] for c in index['cuts']] == ['cut'] * (2 if death else 1)


def test_counter_survives_the_cut_and_changes_on_the_rebased_kill_frame(cached_round):
    cfg, items = cached_round('kills')
    out = reel.run(cfg, 'Counted', items, fx={'skip_quiet': True, 'kill_counter': True})
    index = assert_index(out, 21, [('round', 0), ('kill', 10), ('kill', 18)], [13])
    assert index['cuts'][0]['tail']['counter'] == 1
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(out), '-vf', 'crop=80:36:0:54',
                                   '-pix_fmt', 'gray', '-f', 'rawvideo', '-'])
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 36, 80) > 120
    assert len(frames) == 210 and not frames[:100].any()
    one, two = frames[100], frames[180]
    assert one.any() and two.any() and np.count_nonzero(one != two) > 4
    for part, mask in [(frames[100:180], one), (frames[180:], two)]:
        assert (np.count_nonzero(part != mask, axis=(1, 2)) <= 4).all()


@pytest.mark.parametrize('single', [False, True])
def test_after_kill_replays_use_the_round_kill_count(cached_round, monkeypatch, single):
    cfg, items = cached_round('kills', single=single)

    def record_victims(plan, job, settings, ffmpeg, *, extra_shots, shots_only):
        assert shots_only and [s['focus'] for s in extra_shots] == ([150] if single else [150, 300])
        blue = job / 'victim.mp4'
        video(blue, 8, 'blue')
        starts = {s['id']: s['start'] for s in extra_shots}
        (job / 'recorded.json').write_text(json.dumps(starts))
        return [blue] * len(extra_shots)

    monkeypatch.setattr(hlae, 'record', record_victims)
    fx = {'skip_quiet': True, 'camera': {'victim': True, 'placement': 'after_kill'}}
    out = reel.run(cfg, 'Replays', items, fx=fx)
    if single:
        # A single kill keeps the inline replay immediately after the kill frame.
        index = assert_index(out, 21, [('round', 0), ('kill', 10), ('replay', 10.1)], [10.1, 18.1])
        blue_ranges = [(101, 181)]
    else:
        # Each main piece has only one kill, yet both pieces must play to their end.
        index = assert_index(out, 37, [('round', 0), ('kill', 10), ('replay', 13),
                                       ('kill', 26), ('replay', 29)], [13, 21, 29])
        blue_ranges = [(130, 210), (290, 370)]
    assert [c['kind'] for c in index['cuts']] == (['replay', 'cut'] if single else ['replay', 'cut', 'replay'])
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(out), '-vf', 'scale=2:2',
                                   '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
    blue = np.frombuffer(raw, np.uint8).reshape(-1, 4, 3)[:, :, 2].mean(axis=1) > 128
    assert np.flatnonzero(blue).tolist() == [i for start, stop in blue_ranges for i in range(start, stop)]
