import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import reel, pipeline
from povforge.config import Config
from povforge.model import Death, Player, Round, Plan, Segment


def sample():
    return SimpleNamespace(tickrate=10, players=[Player('a', 'A'), Player('b', 'B'), Player('c', 'C')],
        rounds=[Round(1, 0, 200), Round(2, 210, 400)],
        deaths=[Death(300, 'a', 'b', 'ak47'), Death(80, 'c', 'a', 'ak47'),
                Death(100, 'b', 'a', 'ak47'), Death(150, 'a', 'c', 'ak47')])


def test_solo_events_keep_selected_first_person_merge_across_short_padding_and_sort():
    from povforge.reel_events import select_views
    items = [reel.ReelItem('test.dem', 'a', 2, 'kills_deaths'),
             reel.ReelItem('test.dem', 'a', 1, 'kills_deaths')]
    views = select_views(items, {'test.dem': (sample(), {})}, 3, 1)
    # Each round's first shot opens with the round (its start is within 13 s of the first event).
    assert [(v.round, v.steamid, v.start_tick, v.end_tick, v.kill_ticks) for v in views] == [
        (1, 'a', 0, 160, (80, 100)), (2, 'a', 210, 310, ())]
    assert views[0].event_ticks == (80,100,150)
    kills = select_views([reel.ReelItem('test.dem', 'a', 1, 'kill_events')], {'test.dem': (sample(), {})}, 3, 1)
    assert [(v.steamid, v.event_ticks, v.kill_ticks) for v in kills] == [('a', (80, 100, 150), (80, 100))]


def test_deaths_only_mode_is_no_longer_accepted():
    with pytest.raises(ValueError, match='mode'):
        reel.ReelItem('test.dem', 'a', 1, 'deaths')


@pytest.mark.parametrize('mode', ['kill_events', 'kills_deaths', 'duel'])
def test_posthumous_kills_do_not_request_an_unavailable_pov(mode, monkeypatch, capsys):
    from povforge import reel_events
    data = sample()
    data.deaths = [Death(50, 'b', 'a', 'ak47'), Death(80, 'a', 'c', 'ak47'),
                   Death(150, 'b', 'a', 'inferno')]
    sides = {1: {'a': 2, 'b': 3, 'c': 3}}
    views = reel_events.select_views([reel.ReelItem('test.dem', 'a', 1, mode, 'b')],
                                    {'test.dem': (data, sides)}, 3, 1)
    assert all(150 not in v.event_ticks for v in views)
    assert 'posthumous' in capsys.readouterr().out
    assert [e['tick'] for e in reel_events.duel_events(data, sides)] == [50, 80]


@pytest.mark.parametrize("mode", ["kill_events", "kills_deaths"])
def test_unfiltered_event_index_omits_a_posthumous_kill_in_the_death_tail(tmp_path, mode):
    from povforge import video_index
    data = sample()
    data.deaths = [Death(50, "b", "a", "ak47"), Death(55, "a", "c", "ak47"),
                   Death(57, "c", "a", "inferno")]
    plan = Plan("test.dem", "de_test", 10, data.players[0], [Segment(1, 0, 60, "death")])
    video_index.record_events(tmp_path, data, "a")
    key = ("test.dem", "a", 1)
    spans = [(tmp_path / "clip.mp4", 0., 6., [5.])]
    order = reel._camera_order(Config(), "POV", [reel.ReelItem(*key, mode)], {key: spans},
                               {key: (tmp_path, plan)}, {}, demo_sources={"test.dem": (data, {})})
    assert [(m["kind"], m["at"]) for m in order.markers[0]] == [
        ("round", 0), ("kill", 5.), ("death", 5.5)]


def test_only_posthumous_kills_fail_before_recording(monkeypatch):
    from povforge import reel_events
    data = sample()
    data.deaths = [Death(80, 'a', 'c', 'ak47'), Death(150, 'b', 'a', 'hegrenade')]
    monkeypatch.setattr(reel_events, 'load_sources', lambda *a: {'test.dem': (data, {})})
    monkeypatch.setattr(pipeline, 'make_recording', lambda *a: pytest.fail('must fail before CS2'))
    with pytest.raises(ValueError, match='first-person'):
        reel.run(Config(), 'Kills', [reel.ReelItem('test.dem', 'a', 1, 'kill_events')])


def test_old_inspection_cache_is_rebuilt_for_first_person_event_filter(tmp_path, monkeypatch):
    import hashlib
    from povforge.gui import server
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    monkeypatch.setattr(server, '_inspect_cache', {})
    demo = tmp_path / 'match.dem'
    demo.write_bytes(b'demo')
    st = demo.stat()
    old_key = f'{demo.resolve()}|{st.st_mtime}|{st.st_size}|v3'
    saved = server.app_dir() / 'demo-info' / (hashlib.sha1(old_key.encode()).hexdigest() + '.json')
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps({'rounds_event_k': [1], 'duels': [{'tick': 150}]}))
    fresh = {'rounds_event_k': [0], 'duels': []}
    calls = []
    def parse(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=json.dumps(fresh), stderr='')
    monkeypatch.setattr(server.subprocess, 'run', parse)
    assert server.inspect_isolated(str(demo), tmp_path) == fresh
    assert len(calls) == 1
    server._inspect_cache.clear()
    assert server.inspect_isolated(str(demo), tmp_path) == fresh
    assert len(calls) == 1, 'new inspection should persist for the next app session'


def test_duel_only_mutual_enemy_kills_each_a_then_b_and_halftime_swap():
    from povforge.reel_events import select_views, duel_events
    sides = {1: {'a': 2, 'b': 3, 'c': 2}, 2: {'a': 3, 'b': 2, 'c': 3}}
    assert [(e['round'], e['tick']) for e in duel_events(sample(), sides)] == [(1, 100), (2, 300)]
    items = [reel.ReelItem('test.dem', 'a', r, 'duel', 'b') for r in [2, 1]]
    views = select_views(items, {'test.dem': (sample(), sides)}, 3, 1)
    assert [(v.round, v.steamid, v.event_ticks, v.kill_ticks) for v in views] == [
        (1, 'a', (100,), (100,)), (1, 'b', (100,), ()),
        (2, 'a', (300,), ()), (2, 'b', (300,), (300,))]
    swapped = select_views([reel.ReelItem('test.dem', 'b', 1, 'duel', 'a')], {'test.dem': (sample(), sides)}, 3, 1)
    assert [v.steamid for v in swapped] == ['b', 'a']


@pytest.mark.parametrize('opponent,sides', [('a', {1: {'a': 2}}), ('b', {1: {'a': 2, 'b': 2}}), ('b', {})])
def test_duel_invalid_or_unknown_team_never_records(opponent, sides, monkeypatch):
    from povforge import reel_events
    monkeypatch.setattr(reel_events, 'load_sources', lambda *args: {'test.dem': (sample(), sides)})
    monkeypatch.setattr(pipeline, 'make_recording', lambda *args: pytest.fail('must validate before recording'))
    with pytest.raises(ValueError):
        reel.run(Config(), 'Duel', [reel.ReelItem('test.dem', 'a', 1, 'duel', opponent)])


def test_event_spec_roundtrip_and_queue_preserves_modes(tmp_path, monkeypatch):
    from povforge.gui.server import Queue
    item = {'demo': 'test.dem', 'steamid': 'a', 'round': 1, 'mode': 'duel', 'opponent': 'b'}
    path = tmp_path / 'spec.json'
    path.write_text(json.dumps({'items': [item]}))
    assert reel.load_spec(path)[1][0] == reel.ReelItem(**item)
    queue = object.__new__(Queue)
    monkeypatch.setattr(queue, '_add', lambda data, **_: data)
    queued = queue.add_reel('Duel', [item])
    assert queued['reel'][0]['mode'] == 'duel'
    assert queued['reel'][0]['opponent'] == 'b'


def test_event_cut_respects_actual_start_duration_and_kill_anchors(tmp_path):
    from povforge.reel_events import View, cut_view
    view = View('test.dem', 'a', 1, 50, 110, (80, 100), (80, 100))
    plan = Plan('test.dem', 'de_test', 10, Player('a', 'A'), [Segment(1, 40, 120, 'round_end')])
    span = cut_view(view, plan, tmp_path / 'clip.mp4', 45, 8)
    assert span[1:] == (0.5, 6.5, [3, 5])
    with pytest.raises(ValueError, match='event'):
        cut_view(view, plan, tmp_path / 'clip.mp4', 90, 1)


def test_weapon_cuts_record_only_selected_anchors_and_count_quiet_gaps_separately(tmp_path, monkeypatch):
    from povforge import reel_events
    data = sample()
    data.rounds = [Round(1, 0, 800)]
    data.deaths = [Death(200, 'b', 'a', 'awp'), Death(400, 'c', 'a', 'awp'),
                   Death(420, 'd', 'a', 'ak47'), Death(500, 'e', 'a', 'awp')]
    sources = {'test.dem': (data, {})}
    monkeypatch.setattr(reel_events, 'load_sources', lambda *_: sources)
    monkeypatch.setattr(pipeline, 'whole_match_job', lambda *_: None)
    monkeypatch.setattr(pipeline, 'recording_jobs', lambda *a, **kw: [])
    clip = tmp_path / 'clip.mp4'
    clip.touch()
    plan = Plan('test.dem', 'de_test', 10, data.players[0], [Segment(1, 100, 580, 'round_end')])

    def planned(cfg, demo, sid, rounds, **kwargs):
        assert rounds == {1} and kwargs['event_ticks'] == [200, 400, 500]
        assert kwargs['cover'] == {1: (100, 580)}
        return plan, tmp_path

    def camera(*args, demo_sources, ordered_spans):
        assert demo_sources is sources
        return [span for _, span in ordered_spans]

    monkeypatch.setattr(pipeline, 'make_plan', planned)
    monkeypatch.setattr(pipeline, 'make_recording', lambda *_: [clip])
    monkeypatch.setattr(pipeline, 'refresh_frag_index', lambda *_: None)
    monkeypatch.setattr(reel_events, 'probe', lambda *_: SimpleNamespace(duration=48))
    monkeypatch.setattr(reel, '_camera_order', camera)
    monkeypatch.setattr(reel, '_plain_join', lambda cfg, title, order: order)
    skipped = []
    monkeypatch.setattr(reel, 'log_skipped', skipped.append)
    item = reel.ReelItem('test.dem', 'a', 1, 'kill_events', weapons=['awp'])
    spans = reel_events.run_events(Config(output_dir=tmp_path), 'AWP', [item], fx={'skip_quiet': True})
    assert skipped == [1]
    assert spans == [(clip, 0, 13, [10]), (clip, 25, 31, [5]), (clip, 35, 48, [5])]


def test_exit_deaths_belong_to_original_round_and_end_event_is_inside_clip(tmp_path):
    from povforge.demo import event_round_end
    from povforge.reel_events import select_views, cut_view
    data = sample()
    data.last_tick = 450
    data.round_starts = [0, 205]
    data.deaths = [Death(200, 'b', 'a', 'ak47'), Death(202, 'a', 'c', 'ak47')]
    assert event_round_end(data, data.rounds[0]) == 205
    views = select_views([reel.ReelItem('test.dem','a',1,'kills_deaths')], {'test.dem':(data,{})}, 3, 1)
    assert views[0].event_ticks == (200,202)
    assert views[0].end_tick == 205
    plan = Plan('test.dem','de_test',10,Player('a','A'),[Segment(1,0,205,'death')])
    assert cut_view(views[0],plan,tmp_path/'clip.mp4',0,20.5)[2] == 20.5
    with pytest.raises(ValueError,match='event'):
        cut_view(views[0],plan,tmp_path/'clip.mp4',0,20.2)


def test_event_planning_keeps_exit_event_after_normal_round_tail(tmp_path,monkeypatch):
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    data=sample();data.last_tick=500;data.round_starts=[0,250]
    data.rounds[1] = Round(2,260,400)
    data.deaths=[Death(240,'a','b','ak47')]
    data.map_name='de_test'
    monkeypatch.setattr(pipeline,'load_demo',lambda _:data)
    monkeypatch.setattr(pipeline,'plan_segments',lambda *a,**kw:[Segment(1,0,220,'round_end')])
    demo=tmp_path/'match.dem';demo.write_bytes(b'demo')
    plan,_=pipeline.make_plan(Config(output_dir=tmp_path/'out'),demo,'a',{1},'events',(3,1),event_ticks=[240])
    assert plan.segments[0].end_tick == 250
    data.deaths = [Death(80,'b','a','ak47'), Death(240,'c','a','ak47')]
    plan,_=pipeline.make_plan(Config(output_dir=tmp_path/'out'),demo,'a',{1},'reel',(3,1))
    assert plan.segments[0].start_tick <= 80 < 240 < plan.segments[0].end_tick <= 250


def test_event_selection_is_part_of_plan_cache_identity(tmp_path, monkeypatch):
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    cfg = Config(output_dir=tmp_path / 'output')
    demo = tmp_path / 'test.dem'
    demo.write_bytes(b'demo')
    first, job1 = pipeline.make_plan(cfg, demo, '111', {1}, 'events', (0.1, 0.1), event_ticks=[80])
    second, job2 = pipeline.make_plan(cfg, demo, '111', {1}, 'events', (0.1, 0.1), event_ticks=[170])
    assert job1 != job2
    assert first.segments != second.segments
    assert pipeline.make_plan(cfg, demo, '111', {1}, 'events', (0.1, 0.1), event_ticks=[80])[1] == job1


def test_reused_and_new_recordings_render_each_encounter_a_then_b(tmp_path, monkeypatch):
    """Render actual distinct-colour POV clips and inspect the joined pixels."""
    import shutil
    import subprocess
    from povforge import reel_events
    if not shutil.which('ffmpeg'):
        pytest.skip('FFmpeg required')
    cfg = Config(output_dir=tmp_path / 'output')
    cfg.record.width, cfg.record.height, cfg.record.fps = 160, 90, 30
    cfg.compose.preset = 'ultrafast'
    cfg.highlights.before = cfg.highlights.after = 0.5
    data = sample()
    sides = {1: {'a': 2, 'b': 3}, 2: {'a': 3, 'b': 2}}
    jobs = {}
    for sid, colour in [('a','red'),('b','blue')]:
        job = tmp_path / sid
        (job/'clips').mkdir(parents=True)
        plan = Plan('test.dem','de_test',10,Player(sid,sid),[Segment(1,0,200,'round_end'),Segment(2,210,400,'round_end')])
        (job/'plan.json').write_text(json.dumps(plan.to_dict()))
        for i in range(2):
            subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i',f'color={colour}:s=160x90:r=30:d=20',
                            '-c:v','libx264','-preset','ultrafast',str(job/'clips'/f'clip_{i:03d}.mp4')],check=True)
        jobs[sid] = job
    monkeypatch.setattr(reel_events,'load_sources',lambda *args:{'test.dem':(data,sides)})
    monkeypatch.setattr(pipeline,'whole_match_job',lambda cfg,demo,sid:jobs[sid] if sid=='a' else None)
    plans = []
    def make_plan(cfg,demo,sid,rounds,**kw):
        plans.append((sid,rounds,kw['event_ticks']))
        return pipeline.load_plan(jobs[sid]),jobs[sid]
    monkeypatch.setattr(pipeline,'make_plan',make_plan)
    monkeypatch.setattr(pipeline,'make_recording',lambda cfg,job,placeholder:[job/'clips'/f'clip_{i:03d}.mp4' for i in range(2)])
    out = reel.run(cfg,'Duel',[reel.ReelItem('test.dem','a',r,'duel','b') for r in [2,1]])
    assert plans == [('b',{1,2},[100,300])]
    assert out.exists()
    # Each encounter: A's view opens the round (round 1 from 0 to 10.5 s, round 2 from 21 to
    # 30.5 s of round time), then B's 1 s view: red 0-10.5, blue 10.5-11.5, red 11.5-21, blue 21-22.
    for sec, expected in [(5.0,'red'),(11.0,'blue'),(16.0,'red'),(21.5,'blue')]:
        pixels = subprocess.run(['ffmpeg','-v','error','-ss',str(sec),'-i',str(out),'-frames:v','1',
                                 '-vf','scale=1:1','-f','rawvideo','-pix_fmt','rgb24','-'],check=True,capture_output=True).stdout
        red,_,blue = pixels[:3]
        assert (red > blue) == (expected=='red')
    assert not (pipeline.work_root(cfg)/'reel pieces'/'Duel').exists()


def test_fallback_cannot_mix_old_clip_with_new_tick_context(tmp_path, monkeypatch):
    from povforge import reel_events
    cfg=Config(output_dir=tmp_path/'out')
    cfg.highlights.before=cfg.highlights.after=0.5
    full,new=tmp_path/'full',tmp_path/'new'
    for job in (full,new):
        (job/'clips').mkdir(parents=True)
        (job/'clips/clip_000.mp4').write_bytes(b'clip')
    plan=Plan('test.dem','de_test',10,Player('a','A'),[Segment(1,0,200,'death')])
    monkeypatch.setattr(reel_events,'load_sources',lambda *a:{'test.dem':(sample(),{})})
    monkeypatch.setattr(pipeline,'whole_match_job',lambda *a:full)
    monkeypatch.setattr(pipeline,'load_plan',lambda *a:plan)
    monkeypatch.setattr(pipeline,'make_plan',lambda *a,**kw:(plan,new))
    monkeypatch.setattr(pipeline,'make_recording',lambda *a:[new/'clips/clip_000.mp4'])
    monkeypatch.setattr(reel_events,'actual_starts',lambda job:{reel_events.clip_id(plan.segments[0]):0 if job==full else 100})
    monkeypatch.setattr(reel_events,'probe',lambda path,*a:SimpleNamespace(duration=12 if path.parent.parent==full else 10))
    monkeypatch.setattr(reel,'_camera_order',lambda *a:pytest.fail('mixed tick contexts must not reach replay planning'))
    with pytest.raises(RuntimeError,match='missing'):
        reel.run(cfg,'Test',[reel.ReelItem('test.dem','a',1,'kills_deaths')],fx={'camera':{'victim':True}})


def test_old_kill_pov_clips_only_recapture_round_missing_death(tmp_path, monkeypatch):
    from dataclasses import asdict
    from povforge import reel_events
    demo=tmp_path/'test.dem'
    demo.write_bytes(b'demo')
    cfg=Config(output_dir=tmp_path/'output')
    data=sample()
    # Round 1: a kill at 7 s, then the player dies at 10.8 s, inside 2 s of the planned cut at 9 s.
    data.deaths=[Death(70,'b','a','awp'),Death(108,'a','c','ak47'),Death(300,'b','a','awp')]
    def job(name,segments):
        path=pipeline.work_root(cfg)/name
        pipeline.hlae.prepare_quality_cache(path, cfg.record)
        (path/'clips').mkdir(parents=True)
        plan=Plan(str(demo),'de_test',10,Player('a','A'),segments)
        (path/'plan.json').write_text(json.dumps(plan.to_dict()))
        for i in range(len(segments)):
            (path/'clips'/f'clip_{i:03d}.mp4').write_bytes(b'fixture')
        return path,plan
    # The old clips stop before that death, but hold the 8 s the video's last shot stays after 30 s.
    old,_=job('old',[Segment(1,0,105,'death'),Segment(2,210,395,'round_end')])
    stat=demo.stat()
    (old/'source.json').write_text(json.dumps(dict(demo=str(demo),size=stat.st_size,mtime=stat.st_mtime,
        player='a',suffix='events-native',plan_options=asdict(cfg.plan))))
    new=pipeline.work_root(cfg)/'new'
    monkeypatch.setattr(reel_events,'load_sources',lambda *a:{str(demo):(data,{})})
    monkeypatch.setattr(reel_events,'probe',lambda *a:SimpleNamespace(duration=20,frames=1200,fps=60))
    calls=[]
    def make(cfg_,demo_,sid,rounds,**kw):
        calls.append((rounds,kw['event_ticks'],kw['cover']))
        path,plan=job('new',[Segment(1,0,140,'death')])
        return plan,path
    monkeypatch.setattr(pipeline,'make_plan',make)
    monkeypatch.setattr(pipeline,'make_recording',lambda *a:[new/'clips/clip_000.mp4'])
    monkeypatch.setattr(reel,'_plain_join',lambda cfg,title,order:order)
    out=reel.run(cfg,'Retry',[reel.ReelItem(str(demo),'a',r,'kill_events') for r in (1,2)])
    # Round 1 opens the video: the new recording has to reach back to the round start.
    assert calls == [({1},[70,108],{1:(0,113)})]
    assert [span[0].parent.parent for span in out] == [new,old]
