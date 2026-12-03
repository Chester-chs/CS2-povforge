import errno
import gzip
import json
import os
from pathlib import Path

import pytest

from povforge import pipeline, video_index
from povforge.config import Config
from povforge.demo import DemoData, prepare_demo
from povforge.gui import server
from povforge.highlights import round_table
from povforge.model import Death, Player, Round
from povforge.recording_details import build
from povforge.reel import ReelItem
from povforge.reel_events import select_views


def test_independent_raw_demo_survives_inspection_and_both_sources_are_selectable(tmp_path):
    source = tmp_path / 'library'
    source.mkdir()
    raw = source / 'match.dem'
    raw.write_bytes(b'original match')
    archive = source / 'match.dem.gz'
    archive.write_bytes(gzip.compress(b'another match'))
    unpacked = prepare_demo(archive, tmp_path / 'work')
    assert raw.read_bytes() == b'original match'
    assert unpacked.read_bytes() == b'another match'
    assert prepare_demo(archive, tmp_path / 'work') == unpacked
    assert {r['name'] for r in server.find_demos([str(source)])} == {raw.name, archive.name}


def test_publication_only_replaces_the_jobs_own_unchanged_destination(tmp_path):
    cfg = Config(output_dir=tmp_path / 'output', video_dir=tmp_path / 'first')
    job = pipeline.work_root(cfg) / 'match'
    job.mkdir(parents=True)
    made = job / 'Player.mp4'
    def publish(content):
        made.write_bytes(content)
        return pipeline.publish(cfg, job, made)

    first = publish(b'original')
    assert publish(b'updated') == first
    cfg.video_dir = tmp_path / 'second'
    cfg.video_dir.mkdir()
    other = cfg.video_dir / first.name
    other.write_bytes(b'unrelated video')
    new = publish(b'new export')
    assert new != other and other.read_bytes() == b'unrelated video'
    new.write_bytes(b'a user replaced this file')
    assert publish(b'next export') != new
    assert new.read_bytes() == b'a user replaced this file'
    (job / 'published.json').write_text(json.dumps({'video': other.name}))
    assert publish(b'legacy job') != other and other.read_bytes() == b'unrelated video'


def test_full_match_can_publish_across_volumes_with_its_index(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path / 'work-disk', video_dir=tmp_path / 'video-disk')
    job = pipeline.work_root(cfg) / 'job'
    job.mkdir(parents=True)
    source = job / 'Player.mp4'
    source.write_bytes(b'finished MP4')
    events = [{'at': 1.0, 'kind': 'kill'}]
    video_index.write(source, events)
    def volumes(fn):
        def guarded(src, dst, *args, **kw):
            if Path(src).is_relative_to(cfg.output_dir) and Path(dst).is_relative_to(cfg.video_dir):
                raise OSError(errno.EXDEV, 'different drives')
            return fn(src, dst, *args, **kw)
        return guarded
    for name in ('replace', 'rename', 'link'):
        monkeypatch.setattr(os, name, volumes(getattr(os, name)))
    result = pipeline.publish(cfg, job, source)
    assert result.read_bytes() == b'finished MP4' and not source.exists()
    assert video_index.read(result, pipeline.work_root(cfg)) == events
    assert list(cfg.video_dir.iterdir()) == [result]


def test_cleaning_preserves_exported_video_navigation(tmp_path):
    cfg = Config(output_dir=tmp_path / 'output')
    job = pipeline.work_root(cfg) / 'recording'
    job.mkdir(parents=True)
    source = job / 'Player.mp4'
    source.write_bytes(b'movie')
    events = [{'at': 0.0, 'kind': 'round'}, {'at': 3.0, 'kind': 'kill'}]
    video_index.write(source, events)
    final = pipeline.publish(cfg, job, source)
    prefs = {'output': str(cfg.output_dir)}
    assert server.clean_work(prefs) > 0 and not job.exists()
    assert final.is_file() and video_index.read(final) == events
    assert server.clean_work(prefs) == 0


def test_interrupted_cross_drive_copy_keeps_the_previous_export_and_source(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path / 'work', video_dir=tmp_path / 'videos')
    job = pipeline.work_root(cfg) / 'job'
    job.mkdir(parents=True)
    source = job / 'Player.mp4'
    source.write_bytes(b'previous export')
    previous = pipeline.publish(cfg, job, source)
    manifest = (job / 'published.json').read_bytes()
    source.write_bytes(b'new recording')

    def different_drive(src, dst):
        raise OSError(errno.EXDEV, 'different drives')

    def interrupted(src, dst):
        dst.write_bytes(b'incomplete')
        raise OSError(errno.ENOSPC, 'out of space')

    monkeypatch.setattr(os, 'link', different_drive)
    monkeypatch.setattr(pipeline.shutil, 'copy2', interrupted)
    with pytest.raises(OSError, match='out of space'):
        pipeline.publish(cfg, job, source)
    assert source.read_bytes() == b'new recording'
    assert previous.read_bytes() == b'previous export'
    assert (job / 'published.json').read_bytes() == manifest
    assert list(cfg.video_dir.iterdir()) == [previous]


def test_exit_frags_count_without_changing_a_decided_clutch():
    r = Round(1, 100, 1000)
    deaths = [Death(500, 'b', 'a', 'awp'), Death(1020, 'mate', 'enemy', 'ak47'),
              Death(1174, 'enemy', 'a', 'awp', True), Death(1200, 'late', 'a', 'awp')]
    sides = {1: {'a': 2, 'mate': 2, 'b': 3, 'enemy': 3, 'late': 3}}
    row = round_table([r], deaths, {1000: 2}, sides, event_ends={1:1200})['a'][0]
    assert (row.kills, row.headshots, row.clutch, row.won) == (2, 1, 0, True)


def test_friendly_utility_is_a_death_but_never_a_frag_or_counter_marker(tmp_path):
    sides = {1: {'me': 2, 'mate': 2, 'foe': 3}}
    data = DemoData(Path('test.dem'), 'de_test', 64, 1500,
        [Player(s,s) for s in sides[1]], [Round(1,1,1350)],
        [Death(200,'mate','me','hegrenade',utility_kind='utility_damage',teamkill=True),
         Death(950,'foe','me','ak47')])
    def views(sid, mode, weapons=()):
        item = ReelItem('test.dem',sid,1,mode,weapons=weapons)
        return select_views([item],{'test.dem':(data,sides)},5,3)
    assert [t for v in views('me','kill_events') for t in v.kill_ticks] == [950]
    assert views('me','kill_events',['utility_damage']) == []
    assert [t for v in views('mate','kills_deaths') for t in v.event_ticks] == [200]
    friendly, enemy = build(data)['events']
    assert friendly['teamkill'] and not friendly['pov'] and not friendly['posthumous']
    assert enemy['pov']
    video_index.record_events(tmp_path,data,'me')
    assert [e['tick'] for e in json.loads((tmp_path/'event-index.json').read_text())] == [950]


def test_saved_friendly_only_round_is_skipped_with_other_valid_rounds():
    sides = {'me': 2, 'mate': 2, 'foe': 3}
    data = DemoData(Path('test.dem'),'de_test',64,1600,[Player(s,s) for s in sides],
                    [Round(1,1,600),Round(2,800,1400)],
                    [Death(200,'mate','me','hegrenade'), Death(1000,'foe','me','awp')])
    items = [ReelItem('test.dem','me',r,'kill_events') for r in (1,2)]
    views = select_views(items,{'test.dem':(data,{1:sides,2:sides})},5,3)
    assert [(v.round,v.kill_ticks) for v in views] == [(2,(1000,))]


def test_old_working_index_is_corrected_once_without_changing_recordings(tmp_path):
    from povforge.model import Plan
    from povforge.demo import _read_deaths
    import pandas as pd
    class Parser:
        def parse_event(self, event, *, player):
            assert event == 'player_death' and player == ['team_num']
            return pd.DataFrame([{'tick':t, 'user_steamid':victim, 'attacker_steamid':'me',
                'attacker_team_num':2, 'user_team_num':team, 'weapon':'ak47'}
                for t,victim,team in [(20,'mate',2),(80,'foe',3)]])
    data = DemoData(Path('source.dem'),'de_test',10,150,[Player('me','Me')],[Round(1,1,100)],_read_deaths(Parser()))
    plan = Plan('source.dem','de_test',10,data.players[0],[])
    (tmp_path/'kills.json').write_text('[[20,false],[80,false]]')
    (tmp_path/'highlights.json').write_text('[{"number":1,"kills":2,"headshots":0,"clutch":0}]')
    clip = tmp_path/'clip_000.mp4'
    clip.write_bytes(b'previously recorded footage')
    pipeline.refresh_frag_index(tmp_path,plan,data)
    assert json.loads((tmp_path/'kills.json').read_text()) == [[80,False]]
    assert json.loads((tmp_path/'victims.json').read_text()) == [[80,'foe']]
    assert json.loads((tmp_path/'highlights.json').read_text())[0]['kills'] == 1
    assert len(json.loads((tmp_path/'event-index.json').read_text())) == 1
    pipeline.refresh_frag_index(tmp_path,plan)
    assert clip.read_bytes() == b'previously recorded footage'


@pytest.mark.parametrize('mode', ['kill_events','kills_deaths'])
def test_auto_queue_keeps_the_saved_kill_counter(tmp_path,mode):
    from test_auto_mm import make, write
    watcher, folder, queue, _, _, clock = make(tmp_path,prefs={'lang':'zh','reel_fx':{'kill_counter':True}})
    watcher.configure({'enabled':True,'mode':mode})
    clock.t += 60
    write(folder/'example.dem',at=clock.t-10)
    watcher.tick()
    watcher.tick()
    assert queue.reels[0]['fx']['kill_counter'] is True
