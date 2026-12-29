import json
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import pipeline, trial, video_index
from povforge.config import Config
from povforge.coop_render import Piece
from povforge.demo import DemoData
from povforge.model import Death, Player, Round
from povforge.reel import ReelItem
from test_gui_security import http_app, session_token


def source():
    players = [Player('a', 'Alpha'), Player('b', 'Bravo'), Player('c', 'Charlie')]
    rounds = [Round(1, 0, 900), Round(2, 1000, 4000)]
    return DemoData(Path('match.dem'), 'de_mirage', 64, 4300, players, rounds,
                    [Death(250, 'a', 'c', 'awp'), Death(1200, 'c', 'a', 'ak47'),
                     Death(2400, 'b', 'a', 'awp'), Death(2500, 'c', 'a', 'ak47')])


@pytest.mark.parametrize('mode', ['kills', 'kill_events', 'kills_deaths'])
def test_trial_uses_a_selected_weapon_and_does_not_record_the_full_round(mode):
    data = source()
    items = [ReelItem('match.dem', 'a', 2, mode, weapons=('awp',))]
    views, focus = trial.reel_views(items, {'match.dem': (data, {})})
    assert focus == 2400
    assert len(views) == 1
    shot = views[0]
    assert shot.start_tick <= focus < shot.end_tick
    assert shot.end_tick - shot.start_tick <= 10 * data.tickrate
    assert 1200 < shot.start_tick and shot.end_tick <= 2500
    assert shot.kill_ticks == (2400,)


def test_duel_trial_shows_both_povs_of_the_same_encounter_in_ten_seconds():
    data = source()
    item = ReelItem('match.dem', 'a', 2, 'duel', 'b')
    sides = {2: {'a': 2, 'b': 3, 'c': 3}}
    views, tick = trial.reel_views([item], {'match.dem': (data, sides)})
    assert [(v.steamid, v.event_ticks) for v in views] == [('a', (tick,)), ('b', (tick,))]
    assert sum(v.end_tick-v.start_tick for v in views) <= 10 * data.tickrate


def test_trial_skips_loading_later_demos_once_a_qualifying_action_is_found():
    data = source()
    calls = []
    def load(item):
        calls.append(item.demo)
        return {item.demo:(data,{})}
    items = [ReelItem('first.dem','a',2,'kills'),ReelItem('second.dem','a',2,'kills')]
    trial.reel_views(items,{},load=load)
    assert calls == ['first.dem']


def test_trial_prefers_a_live_kill_and_falls_back_to_a_selected_playable_round():
    data = source()
    view, reason = trial.match_view(data, 'a', {1})
    assert view.round == 1 and reason == 'death' and 250 in view.event_ticks
    view, reason = trial.match_view(data, 'a', {1, 2})
    assert view.round == 2 and reason == 'kill' and 1200 in view.kill_ticks
    view, reason = trial.match_view(data, 'b', {1})
    assert view.round == 1 and reason == 'round'


def test_match_sample_retains_donor_picture_geometry_for_key_alignment(tmp_path, monkeypatch):
    from povforge.compose import keyboard_xy
    from povforge.media import VideoInfo
    from povforge.model import Plan, Segment
    cfg = Config(output_dir=tmp_path / "out")
    data = source()
    donor, job = tmp_path / "full", tmp_path / "trial"
    (donor / "clips").mkdir(parents=True)
    job.mkdir()
    clip = donor / "clips/clip_000.mp4"
    clip.write_bytes(b"source")
    (donor / "record-quality.json").write_text('{"look":{"game":[1280,960],"fit":"pad"}}')
    whole = Plan("match.dem", data.map_name, 64, data.players[0], [Segment(2, 960, 4000, "round_end")])
    sample = Plan("match.dem", data.map_name, 64, data.players[0], [Segment(2, 1000, 1640, "round_end")])
    monkeypatch.setattr(trial, "unpack_demo", lambda *_: data.path)
    monkeypatch.setattr(trial, "load_demo", lambda *_: data)
    monkeypatch.setattr(trial, "round_sides", lambda *_: {2: {"a": 2, "c": 3}})
    monkeypatch.setattr(pipeline, "make_plan", lambda *a, **kw: (sample, job))
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *_: donor)
    monkeypatch.setattr(pipeline, "load_plan", lambda *_: whole)
    monkeypatch.setattr(pipeline, "make_recording", lambda *_: pytest.fail("unexpected new capture"))
    monkeypatch.setattr(trial, "probe", lambda *_: VideoInfo(1920, 1080, 40, 2400, 60))
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: Path(cmd[-1]).write_bytes(b"crop"))
    monkeypatch.setattr(trial, "_finish", lambda _, result: result)

    def compose(cfg, render, clips):
        assert clips[0].read_bytes() == b"crop"
        assert keyboard_xy(cfg.compose, 1080, clip=clips[0]) == keyboard_xy(cfg.compose, 1080, game=(1280, 960))
        return clips[0]

    monkeypatch.setattr(pipeline, "make_video", compose)
    cropped = trial.run_match(cfg, "match.dem", "a", {2})
    assert not cropped.exists()
    assert clip.read_bytes() == b"source"


def test_quiet_trial_skips_a_substitutes_absent_round_and_honours_its_time_budget():
    data = source()
    data.deaths = []
    sides = {1: {'a': 3}, 2: {'a': 3, 'b': 2}}
    view, reason = trial.match_view(data, 'b', {1, 2}, sides)
    assert reason == 'round' and view.round == 2
    items = [ReelItem('match.dem', 'b', i, 'kills') for i in (1, 2)]
    views, _ = trial.reel_views(items, {'match.dem': (data, sides)}, seconds=5)
    assert len(views) == 1 and views[0].round == 2
    assert views[0].end_tick - views[0].start_tick == data.tickrate * 5
    with pytest.raises(ValueError, match='No playable round'):
        trial.match_view(data, 'b', {1}, sides)
    with pytest.raises(ValueError, match='No matching event'):
        trial.reel_views(items[:1], {'match.dem': (data, sides)})


def test_trial_only_records_one_victim_but_keeps_all_main_pov_kills(tmp_path, monkeypatch):
    from povforge import camera, hlae, reel
    from test_reel_cameras import _sources
    cfg, items, windows, contexts = _sources(tmp_path)
    item = items[0]
    key = item.demo, item.steamid, item.round
    job, _ = contexts[key]
    clip = windows[key][0][0]
    # Two of three kills occurred on the same tick (e.g. a grenade).
    windows[key] = [(clip, 1., 8., [1.5, 2.5, 2.5])]
    (job / 'victims.json').write_text('[[1192,"22"],[1256,"33"],[1256,"44"]]')
    (job / 'victim-rounds.json').write_text('{"1":{"start":640,"end":2048,"deaths":{"22":1192,"33":1256,"44":1256}}}')
    captured = []
    def record(*args, extra_shots, **kwargs):
        captured.extend(extra_shots)
        return [job / shot['id'] for shot in extra_shots]
    monkeypatch.setattr(hlae, 'record', record)
    monkeypatch.setattr(camera, 'render_replay', lambda **kw: (kw['out'], 0., 1., []))
    order = reel._camera_order(cfg, 'Sample', [item], windows, contexts, {'camera': {'victim': True}},
                               trial_replay_tick=1256)
    assert [s['focus'] for s in captured] == [1256]
    assert sum(len(span[3]) for span in order if span[0] == clip) == 3


def test_clutch_trial_preserves_directed_camera_changes_and_trims_recording_bounds():
    data = source()
    moves = [Piece('match.dem','a',1000,1640,10,[],2,True),
             Piece('match.dem','b',1640,2280,10,[{'at':1.0,'kind':'kill'}],2,True)]
    small = trial.clutch_pieces(moves, {'match.dem':(data,{})}, 60)
    assert [p.player for p in small] == ['a','b']
    assert sum(p.duration for p in small) == pytest.approx(10)
    assert small[0].start > moves[0].start and small[-1].end < moves[-1].end
    assert small[1].markers[0]['at'] == 1


def test_queue_preserves_trial_on_retry_and_omits_trial_from_video_library(tmp_path, monkeypatch):
    from povforge.gui import server
    from povforge import queue_store
    job = server.Job()
    monkeypatch.setattr(job, 'start', lambda item,prefs: None)
    queue = server.Queue(job, {'output':str(tmp_path)}, store=tmp_path/'tasks.json')
    item = queue.add('match.dem','a','Alpha',[2],'Mirage',trial=True)
    assert server.videos_folder(queue.prefs,item) == tmp_path/'工作文件'/'试录'
    assert queue_store.load(queue.store)[0][0]['trial'] is True
    item.update(state='error')
    queue.retry(item['id'])
    assert item['trial'] is True
    job.item = item['id']
    job.result = str(tmp_path/'preview.mp4')
    Path(job.result).write_bytes(b'movie')
    job.state = 'done'
    monkeypatch.setattr('povforge.recordings.remember', lambda *a: pytest.fail('preview entered library'))
    queue._finished()
    assert item['state'] == 'done'
    queue.prefs['record_fps'] = 144
    request = queue.record_trial_selection(item['id'])
    assert not request.get('trial') and request['id'] != item['id']
    assert request['settings'] == item['settings'] and request['rounds'] == [2]


def test_finished_trial_plays_through_the_private_sample_handle(http_app):
    from types import SimpleNamespace
    app, output, authority, request = http_app
    sample = output/'工作文件'/'试录'/'sample-1'/'预览.mp4'
    sample.parent.mkdir(parents=True)
    sample.write_bytes(b'sample footage')
    item = {'id':3,'kind':'match','state':'done','name':'Sample','trial':True,'result':str(sample)}
    app.queue = SimpleNamespace(snapshot=lambda:{'items':[item]})
    headers = {'X-Povforge-Token':session_token(request),'Origin':'http://'+authority}
    status, reply = request('/api/trial/play','POST',headers,json.dumps({'id':3}))
    assert status == 200
    assert request(json.loads(reply)['src'])[1] == b'sample footage'
    sample.unlink()
    assert request('/api/trial/play','POST',headers,json.dumps({'id':3}))[0] == 404


@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='FFmpeg required')
def test_trial_reuses_real_footage_and_applies_radar_audio_and_counter(tmp_path, monkeypatch):
    from povforge import reel_events
    from povforge.media import probe
    from povforge.model import Plan, Segment
    cfg = Config(output_dir=tmp_path/'output')
    cfg.record.width,cfg.record.height,cfg.record.fps = 160,90,24
    cfg.compose.preset = 'ultrafast'
    data = source()
    plan = Plan('match.dem','de_mirage',64,data.players[0],[Segment(2,1000,3000,'round_end')])
    job = tmp_path/'cache'
    clips = job/'clips'
    clips.mkdir(parents=True)
    (job/'plan.json').write_text(json.dumps(plan.to_dict()))
    video_index.record_events(job,data,'a')
    clip = clips/'clip_000.mp4'
    subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','color=red:s=160x90:r=24',
                    '-f','lavfi','-i','sine=frequency=200:sample_rate=48000','-t','32',
                    '-c:v','libx264','-preset','ultrafast','-c:a','aac',str(clip)],check=True)
    music=tmp_path/'music.wav'
    subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','sine=frequency=1200:duration=12',str(music)],check=True)
    monkeypatch.setattr(reel_events,'load_sources',lambda *_, **kw:{'match.dem':(data,{})})
    def compatible(settings,*_):
        assert settings.record.native_radar is True
        return job
    monkeypatch.setattr(pipeline,'whole_match_job',compatible)
    monkeypatch.setattr(pipeline,'make_recording',lambda *_:pytest.fail('must reuse the compatible film'))
    movie=trial.run_reel(cfg,'AWP 样片',[ReelItem('match.dem','a',2,'kill_events',weapons=('awp',))],
                         {'kill_counter':True,'music':str(music),'game_audio':'keep'})
    assert movie.is_relative_to(pipeline.work_root(cfg)/trial.FOLDER)
    assert not list(cfg.output_dir.glob('*.mp4'))
    assert probe(movie).duration == pytest.approx(10,abs=.08)
    assert sum(e['kind']=='kill' for e in video_index.read(movie,pipeline.work_root(cfg))) == 1
    stat = subprocess.run(['ffmpeg','-v','error','-ss','4','-i',str(movie),'-frames:v','1','-f','rawvideo',
                           '-pix_fmt','rgb24','-'],capture_output=True,check=True).stdout
    assert stat[0] > 200
    import numpy as np
    audio = subprocess.run(['ffmpeg','-v','error','-ss','3','-i',str(movie),'-t','1','-vn','-ar','48000',
                            '-ac','1','-f','f32le','-'],capture_output=True,check=True).stdout
    spectrum=abs(np.fft.rfft(np.frombuffer(audio,dtype='<f4'),n=48000))
    assert min(spectrum[200],spectrum[1200]) > 10
