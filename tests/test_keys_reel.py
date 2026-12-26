"""The display follows source time, not the order of shots in a montage."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from povforge import compose, effects, pipeline, reel
from povforge.config import Config
from povforge.media import probe
from povforge.model import Plan, Player, Segment
from povforge.overlay import reel_keys


def fixture(tmp_path):
    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = 640, 360, 30
    cfg.compose.preset = "ultrafast"
    cfg.overlay.reel_keyboard = True
    job = tmp_path / "take"
    job.mkdir()
    clip = job / "clip.mp4"
    plan = Plan("game.dem", "de_test", 30, Player("1", "N"), [Segment(1, 0, 90, "round_end")])
    (job / "recorded.json").write_text('{"r01": 3.5}')
    pd.DataFrame({"tick": [0, 18, 38], "FORWARD": [False, True, False]}).to_pickle(job / "keys.pkl")
    item = reel.ReelItem(plan.demo_path, "1", 1)
    key = (plan.demo_path, "1", 1)
    spans = [(clip, 0.5, 1.5, [0.5]), (clip, 0, 0.5, [])]
    order = reel._camera_order(cfg, "N", [item], {key: spans}, {key: (job, plan)}, effects.normalize({}))
    return cfg, plan, clip, order


def test_split_source_actual_start_death_and_unknown_replay(tmp_path, monkeypatch):
    cfg, _, _, order = fixture(tmp_path)
    order.markers[0].append({"kind": "death", "at": 0.5})
    order.append((Path("replay.mp4"), 0, 1, []))
    calls = []
    monkeypatch.setattr(reel_keys.KeyTrack, "layer", lambda self, cfg, p, t, f, **kw:
                        calls.append((t, f, kw["death_tick"])))
    for i in range(len(order)):
        reel_keys.render_cut(cfg, order, i, tmp_path / "key.mov")
    assert calls == [(18.5, 30, 33.5), (3.5, 15, None)]


def test_hidden_at_death_even_with_negative_input_offset(tmp_path, monkeypatch):
    cfg, _, clip, order = fixture(tmp_path)
    cfg.overlay.sync_offset_frames = -2
    frames = []
    class Sink:
        def __init__(self, *args):
            pass

        def write(self, frame):
            frames.append(any(frame))

        def close(self):
            pass
    monkeypatch.setattr(reel_keys, "_Sink", Sink)
    track, _ = order.key_sources[clip]
    track.layer(cfg, tmp_path / "keys.mov", 17, 5, death_tick=20)
    assert frames == [True, True, True, False, False]
    assert reel_keys.KeyTrack._read(pd.DataFrame(), 64) is None


def pixels(path, second):
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(second), "-i", str(path),
                                    "-frames:v", "1", "-vf", "crop=120:64:0:264",
                                    "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    return np.frombuffer(data, np.uint8).reshape(-1, 3).astype(int)


def green(path, second):
    p = pixels(path, second)
    return np.count_nonzero(p[:, 1] - p[:, 0] > 45) > 15


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_rendered_keys_on_plain_effects_and_toggled_match_cache(tmp_path):
    cfg, plan, clip, order = fixture(tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=2",
                    "-f", "lavfi", "-i", "anullsrc=d=2", "-c:v", "libx264", "-c:a", "aac", str(clip)], check=True)
    plain = reel._plain_join(cfg, "plain", order)
    assert probe(plain).frames == 45
    assert green(plain, 0.25) and not green(plain, 1.25)
    # A 4:3 picture padded to 640x360 has 80 pixels of black on each side.
    layer = reel_keys.render_cut(cfg, order, 0, tmp_path / "test-keys.mov")
    args = reel_keys.cut_args(cfg.compose, 360, layer, "null", game=(4, 3))
    frame = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(clip), *args,
                                     "-an", "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    image = np.frombuffer(frame, np.uint8).reshape(360, 640, 3)
    y, x = np.where(image[:, :, 1] > 120)
    assert 96 <= x.min() < 110 and 314 < y.max() <= 328
    fx = effects.normalize({"kill_slowmo": True, "slowmo_speed": 0.5})
    slow = reel._with_effects(cfg, "slow", order, fx)
    assert probe(slow).frames > 45
    assert green(slow, 0.25) and not green(slow, probe(slow).duration - 0.25)

    # Same raw source and frame dimensions for all three exports.
    job = clip.parent
    (job / "plan.json").write_text(json.dumps(plan.to_dict()))
    pd.DataFrame(columns=["steamid"]).to_pickle(job / "positions.pkl")

    def match():
        layers = pipeline.make_overlays(cfg, job, [clip])
        return compose.compose(plan, job, [clip], layers, 30, cfg.compose, size=(640, 360))

    initial = pixels(match(), 0.7)
    assert initial.max() > 200
    cfg.overlay.key_bindings["FORWARD"] = "UP"
    assert not np.array_equal(initial, pixels(match(), 0.7))
    cfg.overlay.keyboard = False
    assert pixels(match(), 0.7).max() < 20
