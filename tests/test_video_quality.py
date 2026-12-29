import json
import os
import subprocess
import threading

import pytest


def test_metadata_rejects_missing_video_and_marks_missing_audio():
    from povforge import video_quality as quality
    with pytest.raises(ValueError): quality.metadata({'streams':[{'codec_type':'audio'}]})
    info=quality.metadata({'format':{'duration':'30'},'streams':[{'codec_type':'video','width':1920,
        'height':1080,'avg_frame_rate':'60/1'}]})
    assert info['duration']==30 and info['fps']==60 and not info['audio']


def test_detection_offsets_and_merges_duplicate_sample_findings():
    from povforge import video_quality as quality
    text='black_start:1 black_end:4 black_duration:3\nfreeze_start: 5\nfreeze_end: 9 | freeze_duration: 4'
    issues=quality.detections(text,20,15)
    assert [(r['kind'],r['at'],r['end']) for r in issues]==[('black',21,24),('freeze',25,29)]
    assert quality.sample_windows(10)==[(0,10)]
    windows=quality.sample_windows(600)
    assert len(windows)==3 and sum(span for _,span in windows)==45


def test_cached_reports_expire_when_video_changes(tmp_path):
    from povforge import video_quality as quality
    video=tmp_path/'clip.mp4';video.write_bytes(b'original')
    report={'state':'warning','issues':[{'kind':'black','at':1,'end':4}],'sampled':True}
    quality.save(tmp_path,video,report)
    assert quality.read(tmp_path,video)['issues'][0]['at']==1
    legacy = quality._load(tmp_path)
    row = legacy[quality._key(video)]
    del row['device'], row['inode']
    assert quality.read(tmp_path, video, data=legacy) == report
    video.write_bytes(b'changed')
    assert quality.read(tmp_path,video) is None
    assert quality.read(tmp_path, video, data=legacy) is None


def test_manager_serializes_checks_and_notifies_queue(tmp_path,monkeypatch):
    from povforge import video_quality as quality
    entered=threading.Event();release=threading.Event();finished=threading.Event()
    video=tmp_path/'clip.mp4';video.write_bytes(b'x')
    def check(*args,**kw):
        entered.set();assert release.wait(3)
        return {'state':'ok','issues':[]}
    monkeypatch.setattr(quality,'check',check)
    manager=quality.Manager(tmp_path,on_idle=finished.set)
    try:
        assert manager.submit(video)
        assert entered.wait(3) and manager.busy
        assert not manager.submit(video)
        release.set();assert finished.wait(3)
        assert not manager.busy and quality.read(tmp_path,video)['state']=='ok'
    finally:
        release.set();manager.close()


def test_deeply_nested_quality_cache_is_ignored_and_can_be_rebuilt(tmp_path):
    from povforge import video_quality as quality
    movie = tmp_path / "movie.mp4"
    movie.write_bytes(b"movie")
    (tmp_path / "quality.json").write_text("[" * 4000 + "]" * 4000)
    assert quality._load(tmp_path) == {}
    assert quality.read(tmp_path, movie) is None
    quality.save(tmp_path, movie, {"state": "ok"})
    assert quality.read(tmp_path, movie) == {"state": "ok"}


def test_failed_report_does_not_block_next_movie_or_duplicate_idle_callback(tmp_path, monkeypatch):
    from povforge import video_quality as quality
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    for movie in (a, b):
        movie.write_bytes(b"movie")
    idle = []
    manager = quality.Manager(tmp_path, on_idle=lambda: idle.append(manager.busy))
    manager.pending.extend([quality._key(a), quality._key(b)])
    manager.worker = threading.current_thread()
    save = quality.save

    def fail_once(root, path, report, **kwargs):
        if path == quality._key(a):
            raise RecursionError("bad first report")
        save(root, path, report, **kwargs)

    monkeypatch.setattr(quality, "check", lambda *a, **kw: {"state": "ok"})
    monkeypatch.setattr(quality, "save", fail_once)
    manager._work()
    assert quality.read(tmp_path, a) is None
    assert quality.read(tmp_path, b) == {"state": "ok"}
    assert idle == [False] and manager.worker is None and not manager.busy


def test_cancelled_check_does_not_replace_a_completed_report(tmp_path, monkeypatch):
    from povforge import video_quality as quality
    path = tmp_path / 'movie.mp4'
    path.write_bytes(b'first')
    quality.save(tmp_path, path, {'state':'ok'})
    manager = quality.Manager(tmp_path)

    def cancel(*args, owner):
        with owner.lock:
            owner.closed = True
        return {'state':'error', 'reason':'decode_failed'}

    monkeypatch.setattr(quality, 'check', cancel)
    manager.pending.append(str(path))
    manager._work()
    assert quality.read(tmp_path, path) == {'state':'ok'}
    other = tmp_path / 'new.mp4'
    other.write_bytes(b'other')
    stamp = path.stat().st_mtime_ns
    os.utime(other, ns=(stamp, stamp))
    other.replace(path)
    assert quality.read(tmp_path, path) is None


def test_quality_ignores_album_art_and_uses_only_local_video_inputs(tmp_path, monkeypatch):
    from povforge import video_quality as quality
    from povforge.media import LOCAL_INPUT
    commands = []

    def run(args, *unused):
        commands.append(args)
        return json.dumps({'streams':[
            {'codec_type':'video', 'width':20, 'height':20, 'duration':'1', 'disposition':{'attached_pic':1}},
            {'codec_type':'video', 'width':320, 'height':180, 'duration':'5'}]}), ''

    monkeypatch.setattr(quality, '_run', run)
    assert quality.check(tmp_path/'movie.mp4', ffmpeg='ffmpeg')['duration'] == 5
    assert '0:V:0' in commands[1]
    for cmd in commands:
        start = cmd.index('-protocol_whitelist')
        assert tuple(cmd[start:start + len(LOCAL_INPUT)]) == LOCAL_INPUT


def test_real_ffmpeg_sample_finds_black_and_freeze_without_game(tmp_path):
    from povforge import video_quality as quality
    from povforge.tools import find_ffmpeg
    ffmpeg=find_ffmpeg()
    if not ffmpeg: pytest.skip('FFmpeg required')
    video=tmp_path/'black.mp4'
    subprocess.run([ffmpeg,'-nostdin','-v','error','-f','lavfi','-i','color=c=black:s=160x90:r=10:d=5',
                    '-c:v','libx264','-pix_fmt','yuv420p',str(video)],check=True,capture_output=True,timeout=20)
    report=quality.check(video,ffmpeg=ffmpeg)
    assert report['state']=='warning' and report['duration']>=4.9
    assert {'black','freeze','no_audio'} <= {r['kind'] for r in report['issues']}


def test_oversized_report_keeps_previous_cache(tmp_path):
    from povforge import video_quality as quality
    video=tmp_path/'clip.mp4';video.write_bytes(b'x')
    quality.save(tmp_path,video,{'state':'ok','issues':[]})
    original=(tmp_path/'quality.json').read_bytes()
    with pytest.raises(ValueError): quality.save(tmp_path,video,{'payload':'x'*(quality.MAX_BYTES+1)})
    assert (tmp_path/'quality.json').read_bytes()==original


def test_decode_errors_cannot_be_reported_as_clean_samples(tmp_path,monkeypatch):
    from povforge import video_quality as quality
    commands=[]
    def run(args,*a):
        commands.append(args)
        if 'ffprobe' in args[0]:
            return json.dumps({'format':{'duration':'10'},'streams':[{'codec_type':'video',
                'width':1920,'height':1080,'avg_frame_rate':'60/1'}]}),''
        assert '-xerror' in args
        raise ValueError('Video could not be decoded.')
    monkeypatch.setattr(quality,'_run',run)
    assert quality.check(tmp_path/'broken.mp4',ffmpeg='ffmpeg')['state']=='error'


def test_thread_start_failure_does_not_keep_checker_busy(tmp_path,monkeypatch):
    from povforge import video_quality as quality
    monkeypatch.setattr(quality.threading.Thread,'start',lambda self:(_ for _ in ()).throw(RuntimeError('Thread unavailable')))
    manager=quality.Manager(tmp_path)
    assert manager.submit(tmp_path/'clip.mp4') is False
    assert not manager.busy


def test_subprocess_timeout_reaps_only_owned_decoder():
    import sys
    from types import SimpleNamespace
    from povforge import video_quality as quality
    owner=SimpleNamespace(lock=threading.Lock(),closed=False,proc=None)
    with pytest.raises(subprocess.TimeoutExpired):
        quality._run([sys.executable,'-c','import time;time.sleep(20)'],.05,owner)
    assert owner.proc is None
