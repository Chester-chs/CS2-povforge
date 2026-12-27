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


def test_default_reel_layer_accepts_mouse_only_and_hides_it_on_observer_frames(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path)
    cfg.record.height, cfg.record.fps = 1080, 64
    track = reel_keys.KeyTrack._read(pd.DataFrame({
        "tick": [10, 11, 12, 13, 14, 15, 16],
        "FIRE": [False, True, False, True, True, False, True],
        "RIGHTCLICK": [False, False, True, True, True, True, True],
    }), 64)
    frames = []

    class Sink:
        def __init__(self, path, size, fps, ffmpeg):
            self.write = frames.append

        def close(self):
            pass

    monkeypatch.setattr(reel_keys, "_Sink", Sink)
    track.layer(cfg, tmp_path / "keys.mov", 10, 7, hidden=[(14, 15)], death_tick=16)
    kb = reel_keys.KeyboardRenderer()
    assert frames[:4] == [kb.render({"FIRE": left, "RIGHTCLICK": right})
                          for left, right in [(False, False), (True, False), (False, True), (True, True)]]
    assert len(set(frames[:4])) == 4
    assert not any(frames[4]) and frames[5] == frames[2] and not any(frames[6])


@pytest.mark.parametrize("old_format", ["", " keyboard-mouse-v1"])
def test_match_rebuilds_a_pre_walk_layer_once_without_recording(tmp_path, monkeypatch, old_format):
    cfg, plan, clip, _ = fixture(tmp_path)
    cfg.overlay.keyboard = True
    job = clip.parent
    (job / "plan.json").write_text(json.dumps(plan.to_dict()))
    pd.DataFrame(columns=["steamid"]).to_pickle(job / "positions.pkl")
    saved = pd.DataFrame({"tick": [0, 3, 5, 7], "FIRE": [False, True, False, False],
                          "WALK": [False, True, True, False]})
    saved.to_pickle(job / "keys.pkl")
    overlays = job / "overlays"
    overlays.mkdir()
    marker = overlays / "r01.done"
    marker.write_text(f"3.5+None@{cfg.record.fps}/{cfg.record.height} {cfg.overlay} "
                      f"{cfg.record.game_hud} False True v5{old_format}")
    old = overlays / "r01_keyboard.mov"
    old.write_bytes(b"old six keys only")
    calls = []

    def render(plan, seg, track, folder, fps, minimap, keyboard, *args, **kwargs):
        calls.append(kwargs["start_tick"])
        assert keyboard.render(track.keys(3.5)) != keyboard.render(track.keys(5.5))
        assert keyboard.render(track.keys(5.5)) != keyboard.render(track.keys(7.5))
        old.write_bytes(b"with mouse")
        return {"keyboard": old}

    monkeypatch.setattr(pipeline, "render_segment", render)
    monkeypatch.setattr(pipeline.hlae, "quality_matches", lambda *a, **kw: False)
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("Unexpected recording"))
    for _ in range(2):
        layer, = pipeline.make_overlays(cfg, job)
        assert layer["keyboard"].read_bytes() == b"with mouse"
    assert calls == [3.5]
    pd.testing.assert_frame_equal(pd.read_pickle(job / "keys.pkl"), saved)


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
