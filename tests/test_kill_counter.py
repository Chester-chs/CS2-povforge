import shutil
import subprocess

import numpy as np
import pytest

from povforge import effects
from povforge.compose import ComposeSettings


def test_counter_is_opt_in_and_survives_event_presets():
    assert effects.is_plain({})
    assert effects.for_event_reel({})['kill_counter'] is False
    assert effects.for_event_reel({'kill_counter': True})['kill_counter'] is True
    assert not effects.is_plain({'kill_counter': True})


def test_counter_position_tracks_the_game_window_and_preserves_standard_filters(tmp_path):
    clip = tmp_path / 'game.mp4'
    plain = effects.Moment(clip, 0, 1)
    legacy = effects._counter_filters(3, [.5], 60, 1080)
    assert 'x=w*0.112-text_w/2:y=h*0.34' in legacy[0]
    assert plain.counter_position((2560, 1080)) == pytest.approx((215.04, 367.2, 1080))
    assert plain.counter_position((1280, 960)) == pytest.approx((191.14667, 326.4, 960))
    native = effects.Moment(clip, 0, 1, game=(1280, 800), fit='stretch')
    assert native.counter_position((1280, 800)) == pytest.approx((159.28889, 272, 800))
    for game, fit in [(None, 'pad'), ((1280, 720), 'pad'), ((1280, 960), 'stretch')]:
        m = effects.Moment(clip, 0, 1, game=game, fit=fit)
        assert effects._counter_filters(3, [.5], 60, 1080, m.counter_position((1920, 1080))) == legacy

    wide = effects.Moment(clip, 0, 1, game=(2560, 1080), fit='pad')
    pos = wide.counter_position((1920, 1080))
    assert pos == pytest.approx((161.28, 410.4, 810))
    drawn = effects._counter_filters(1, [], 60, 1080, pos)[0]
    assert 'fontsize=67:' in drawn and 'x=161.28-text_w/2:y=410.4:' in drawn


def test_reel_counter_reads_each_job_and_inherits_only_for_camera_pieces(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from povforge import reel
    from povforge.config import Config
    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height = 1920, 1080
    work = reel.pipeline.work_root(cfg)
    order, seen = [], []

    def add(job, metadata=None):
        folder = work / job / ('reel' if job == 'camera pieces' else 'clips')
        folder.mkdir(parents=True, exist_ok=True)
        if metadata is not None:
            (folder.parent / 'record-quality.json').write_text(metadata, encoding='utf-8')
        order.append((folder / 'clip.mp4', 0, 1, []))

    add('first', '{"look":{"game":[1280,960],"fit":"pad"}}')
    add('camera pieces')
    add('second', '{"look":{"game":[1280,800],"fit":"pad"}}')
    add('camera pieces')
    add('missing')
    add('broken', '{')
    add('incomplete', '{"look":{"fit":"pad"}}')
    add('invalid', '{"look":{"game":[false,0],"fit":"pad"}}')
    add('legacy', '{}')
    add('stretched', '{"look":{"game":[1280,960],"fit":"stretch"}}')
    monkeypatch.setattr(effects, 'build', lambda moments, *a, **kw: seen.extend(moments))
    monkeypatch.setattr(reel, 'probe', lambda *a: SimpleNamespace(duration=10))
    reel._with_effects(cfg, 'reel', order, effects.normalize({'kill_counter': True}))
    positions = [m.counter_position((1920, 1080)) for m in seen]
    assert positions[0] == positions[1] == pytest.approx((455.04, 367.2, 1080))
    assert positions[2] == positions[3] == pytest.approx((311.04, 367.2, 1080))
    assert positions[4:] == [None] * 6


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='FFmpeg required')
def test_export_counts_each_kill_on_its_frame_across_replays_and_maps(tmp_path):
    size, fps = (320,180), 20
    clip = tmp_path/'game.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=320x180:r=20:d=1',
                    '-c:v','libx264',str(clip)],check=True)
    moments = [effects.Moment(clip,0,1,[.225,.70]), effects.Moment(clip,0,.5,[]),
               effects.Moment(clip,0,1,[.425,.425])]
    settings = ComposeSettings(crf=10,preset='ultrafast')

    def render(enabled):
        out = tmp_path/f'{enabled}.mp4'
        effects.build(moments,{'kill_counter':enabled,'kill_scope':'final'},out,tmp_path/str(enabled),
                      size,fps,settings)
        raw = subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-vf','crop=80:36:0:54',
                                      '-pix_fmt','gray','-f','rawvideo','-'])
        return np.frombuffer(raw,np.uint8).reshape(-1,36,80) > 120

    frames = render(True)
    assert len(frames) == 50 and not frames[:5].any()
    one, two, four = frames[5], frames[14], frames[39]
    assert all(mask.any() for mask in (one,two,four))
    assert not np.array_equal(one,two) and not np.array_equal(two,four)
    for idx, end, expected in [(5,14,one),(14,39,two),(39,50,four)]:
        assert (np.count_nonzero(frames[idx:end] != expected,axis=(1,2)) <= 4).all()
    assert not render(False).any()
