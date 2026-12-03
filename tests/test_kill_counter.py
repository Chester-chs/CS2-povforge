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
