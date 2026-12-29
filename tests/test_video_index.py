import json
import os
import shutil
from types import SimpleNamespace

import pytest


def test_index_is_bound_to_video_and_rejects_stale_or_malformed_data(tmp_path):
    from povforge import video_index as vi
    video=tmp_path/'clip.mp4';video.write_bytes(b'video')
    vi.write(video,[{'at':2,'kind':'kill','round':1,'player':'A','weapon':'awp'},
                    {'at':float('nan'),'kind':'kill'},{'at':-2,'kind':'round'}])
    assert vi.read(video)==[{'at':2.0,'kind':'kill','round':1,'player':'A','weapon':'awp'}]
    video.write_bytes(b'changed video');assert vi.read(video)==[]
    vi.sidecar(video).write_text('{broken');assert vi.read(video)==[]


def test_same_size_replacement_cannot_inherit_or_archive_an_old_sidecar(tmp_path):
    from povforge import video_index as vi
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"old")
    assert vi.write(video, [{"at": 1, "kind": "kill"}])
    other = tmp_path / "other.mp4"
    other.write_bytes(b"new")
    os.utime(other, ns=(video.stat().st_atime_ns, video.stat().st_mtime_ns))
    other.replace(video)
    assert vi.read(video, tmp_path / "work") == []
    assert not vi.relocate(video, video, tmp_path / "work")
    assert vi.sidecar(video).exists()


@pytest.mark.parametrize("legacy", [False, True])
def test_index_follows_a_verified_copy_with_rounded_timestamp_and_a_rename(tmp_path, legacy):
    from povforge import video_index as vi
    video = tmp_path / "staged.mp4"
    video.write_bytes(b"movie")
    events = [{"at": 1, "kind": "kill"}]
    st = video.stat()
    if legacy:
        vi.sidecar(video).write_text(json.dumps({"version": 1, "size": st.st_size,
                                                "mtime_ns": st.st_mtime_ns, "events": events}))
    else:
        assert vi.write(video, events)
    assert vi.read(video) == events
    target = tmp_path / "published.mp4"
    shutil.copy2(video, target)
    os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    assert vi.relocate(video, target, tmp_path / "work", copied=True)
    renamed = target.rename(tmp_path / "final.mp4")
    assert vi.read(renamed, tmp_path / "work") == events


def test_index_rejects_deeply_nested_and_out_of_range_metadata(tmp_path):
    from povforge import video_index as vi
    video = tmp_path / 'clip.mp4'
    video.write_bytes(b'video')
    vi.sidecar(video).write_text('[' * 4000 + ']' * 4000)
    assert vi.read(video) == []
    assert vi.clean([{'at': 10**400, 'kind': 'kill'}]) == []


def test_source_mapping_handles_actual_seek_and_inline_replays(tmp_path):
    from povforge import video_index as vi
    from povforge.model import Player,Plan,Segment
    job=tmp_path/'job';job.mkdir();clip=job/'clips'/'clip_000.mp4'
    plan=Plan('x.dem','de_test',10,Player('a','Alice'),[Segment(1,100,300,'round_end')])
    (job/'recorded.json').write_text('{"r01":90}')
    (job/'event-index.json').write_text(json.dumps([{'tick':150,'kind':'kill','round':1,'weapon':'awp','player':'Alice'},
                                                 {'tick':200,'kind':'death','round':1,'player':'Alice'}]))
    windows={('x.dem','a',1):[(clip,2,15,[4])]};contexts={('x.dem','a',1):(job,plan)}
    order=vi.index_order([(clip,2,7,[4]),(tmp_path/'replay.mp4',0,1,[]),(clip,7,15,[])],windows,contexts)
    events=vi.flatten(order.markers,[5,1,8])
    assert next(e['at'] for e in events if e['kind']=='kill')==4
    assert next(e['at'] for e in events if e['kind']=='death')==10
    assert any(e['kind']=='replay' and e['at']==5 for e in events)


def test_effect_timeline_accounts_for_card_slow_motion_and_overlap(tmp_path):
    from povforge import video_index as vi
    from povforge import effects
    from povforge.effects import Moment
    moments=[Moment(tmp_path/'a.mp4',0,5,[2],events=[{'at':2,'kind':'kill','round':1}]),
             Moment(tmp_path/'b.mp4',0,4,[],events=[{'at':1,'kind':'death','round':2}])]
    fx=effects.normalize({'intro':'title','kill_slowmo':True,'slowmo_speed':.5})
    events=vi.effect_events(moments,[[2],[]],fx,[('card',None),('moment',0),('moment',1)],[2.5,6,4],[.4,.3])
    mapped=effects.mapped(2,effects.time_map(5,[2],.5))
    assert events[0]['at']==pytest.approx(2.5-.4+mapped)
    assert events[1]['at']==pytest.approx(2.5-.4+6-.3+1)


def test_recorded_event_metadata_and_publish_keep_index(tmp_path):
    from povforge import video_index as vi
    from povforge.model import Player,Round,Death
    from povforge import pipeline
    from povforge.config import Config
    data=SimpleNamespace(rounds=[Round(1,0,100)],players=[Player('a','A'),Player('b','B')],
        deaths=[Death(20,'b','a','awp',True),Death(40,'a','b','ak47')],tickrate=10,last_tick=100)
    job=tmp_path/'job';job.mkdir();vi.record_events(job,data,'a')
    rows=json.loads((job/'event-index.json').read_text())
    assert [e['kind'] for e in rows]==['kill','death'] and rows[0]['weapon']=='awp'
    video=job/'a.mp4';video.write_bytes(b'video');vi.write(video,[{'at':2,'kind':'kill'}])
    result=pipeline.publish(Config(output_dir=tmp_path/'out'),job,video)
    assert vi.read(result)==[{'at':2.0,'kind':'kill'}]
    assert [p.name for p in result.parent.iterdir() if p.is_file()] == [result.name]
    assert list(pipeline.work_root(Config(output_dir=result.parent)).rglob('*.json'))


def test_legacy_index_moves_to_work_and_follows_the_video_across_renames(tmp_path):
    from povforge import video_index as vi
    player = tmp_path / 'player'
    player.mkdir()
    work = tmp_path / 'separate' / '工作文件'
    video = player / 'match.mp4'
    video.write_bytes(b'video')
    events = [{'at':3.0, 'kind':'kill'}]
    vi.write(video, events)
    assert vi.relocate(video, video, work)
    assert list(player.iterdir()) == [video]
    renamed = video.rename(player / 'new title.mp4')
    assert vi.read(renamed, work) == events
    renamed.write_bytes(b'replaced video')
    assert vi.read(renamed, work) == []


def test_upload_materials_stay_in_the_job_folder(tmp_path, monkeypatch):
    from povforge import extras, pipeline
    from povforge.config import Config
    cfg = Config(output_dir=tmp_path / 'output')
    cfg.intro.date = '2026-01-01'
    job = pipeline.work_root(cfg) / 'match'
    job.mkdir(parents=True)
    video = cfg.output_dir / 'match.mp4'
    video.write_bytes(b'mp4')
    cover, desc = job / 'cover.jpg', job / 'description.txt'
    cover.write_bytes(b'jpg')
    desc.write_text('upload description')
    monkeypatch.setattr(extras, 'make_upload_kit', lambda *a: (cover, desc))
    pipeline.make_extras(cfg, job, None, [], video, None)
    assert [p for p in cfg.output_dir.iterdir() if p.is_file()] == [video]
    assert cover.is_file() and desc.is_file()
