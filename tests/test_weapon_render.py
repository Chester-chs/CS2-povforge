"""Exercise cached media through the actual FFmpeg cuts. No game or network access."""
import json
import shutil
import subprocess

import numpy as np
import pytest

from povforge import cut_rules, effects, hlae, pipeline, reel, reel_events, trial, video_index
from povforge.config import Config
from povforge.demo import DemoData
from povforge.media import VideoInfo, frame_window
from povforge.model import Death, Plan, Player, Round, Segment


def test_no_frame_after_last_kill_before_exclusion():
    info = VideoInfo(320, 180, 11, 660, 60)
    # At 60 fps the first frame of tick 655 is already tick 656. Even a
    # ten-second lead-in cannot turn that into an independently visible kill.
    with pytest.raises(ValueError, match="separable frame"):
        frame_window(info, 0, 656 / 64, [655 / 64])
    assert cut_rules.weapon_bounds(655, 655, [657], 64)[1] == 657
    assert "end_frame=616" in frame_window(info, 0, 657 / 64, [655 / 64])[1]


@pytest.mark.parametrize("mode", ["kills", "kill_events", "kills_deaths"])
def test_reuse_second_cache_when_first_has_no_frame_for_target(tmp_path, monkeypatch, mode):
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 60
    player = Player("11", "A")
    data = DemoData(tmp_path / "cache.dem", "de_test", 64, 704, [player], [Round(1, 0, 700)],
                    [Death(655, "21", "11", "awp"), Death(656, "22", "11", "inferno")])
    name = str(data.path)
    plan = Plan(name, data.map_name, 64, player, [Segment(1, 0, 704, "round_end")])
    full, alternate = tmp_path / "full", tmp_path / "alternate"
    for job, start in ((full, 0), (alternate, .5)):
        (job / "clips").mkdir(parents=True)
        (job / "clips" / "clip_000.mp4").write_bytes(b"fixture")
        (job / "recorded.json").write_text(json.dumps({hlae.clip_id(plan.segments[0]): start}))
    monkeypatch.setattr(reel_events, "load_sources", lambda *a, **kw: {name: (data, {})})
    monkeypatch.setattr(pipeline, "load_plan", lambda *_: plan)
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *_: full)
    monkeypatch.setattr(pipeline, "recording_jobs", lambda *a, **kw: [alternate])
    monkeypatch.setattr(pipeline, "make_plan", lambda *a, **kw: pytest.fail("a second cache fits"))
    for mod in (reel, reel_events):
        monkeypatch.setattr(mod, "probe", lambda *a: VideoInfo(320, 180, 11, 660, 60))
    monkeypatch.setattr(reel, "_plain_join", lambda cfg, title, order: order)
    order = reel.run(cfg, "Cache", [reel.ReelItem(name, "11", 1, mode, weapons=["awp"])])
    assert len(order) == 1 and order[0][0].parent.parent == alternate
    assert order[0][3] == pytest.approx([(655 - .5) / 64])
    assert [m.get("weapon") for m in order.markers[0] if m["kind"] == "kill"] == ["awp"]


@pytest.mark.parametrize("mode", ["kills", "kill_events", "kills_deaths"])
def test_corrupt_or_short_recording_does_not_hide_a_complete_take(tmp_path, monkeypatch, mode):
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 60
    player = Player("11", "A")
    data = DemoData(tmp_path / "mixed.dem", "de_test", 64, 1536, [player], [Round(1, 0, 1500)],
                    [Death(900, "21", "11", "awp"), Death(1450, "22", "11", "ak47")])
    plan = Plan(str(data.path), data.map_name, 64, player, [Segment(1, 0, 1536, "round_end")])
    broken, short, complete = (tmp_path / n for n in ("broken", "short", "complete"))
    for job in (broken, short, complete):
        (job / "clips").mkdir(parents=True)
        (job / "clips" / "clip_000.mp4").write_bytes(b"fixture")
    def inspect(clip, *args):
        job = clip.parent.parent
        if job == broken:
            raise subprocess.CalledProcessError(1, "ffprobe")
        frames = 845 if job == short else 1440
        return VideoInfo(320, 180, frames / 60, frames, 60)
    monkeypatch.setattr(reel_events, "load_sources", lambda *a, **kw: {str(data.path): (data, {})})
    monkeypatch.setattr(pipeline, "load_plan", lambda *_: plan)
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *_: broken)
    monkeypatch.setattr(pipeline, "recording_jobs", lambda *a, **kw: [short, complete])
    monkeypatch.setattr(pipeline, "make_plan", lambda *a, **kw: pytest.fail("complete cache was missed"))
    monkeypatch.setattr(reel_events, "probe", inspect)
    monkeypatch.setattr(reel, "probe", inspect)
    monkeypatch.setattr(reel, "_plain_join", lambda cfg, title, order: order)
    item = reel.ReelItem(str(data.path), "11", 1, mode, weapons=["awp"])
    (clip, a, b, kills), = reel.run(cfg, "Cache", [item])
    assert clip.parent.parent == complete and kills == [10.]
    # The final 8 s tail still stops one second before the excluded AK.
    assert b == pytest.approx((1450 - 64) / 64 if mode == "kill_events" else 900 / 64 + 3)


def test_trial_preroll_protects_first_frame_without_restoring_neighbour(tmp_path, monkeypatch):
    player = Player("11", "A")
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 60
    item = reel.ReelItem("close.dem", "11", 1, "kill_events", weapons=["awp"])
    data = DemoData(tmp_path / item.demo, "de_test", 64, 1700, [player], [Round(1, 0, 1610)],
                    [Death(654, "21", "11", "inferno"), Death(655, "22", "11", "awp")])
    sources = {item.demo: (data, {})}
    views, _ = trial.reel_views([item], sources)
    assert views[0].start_tick == 655
    job = tmp_path / "trial"
    job.mkdir()
    clip = job / "fixture.mp4"
    clip.write_bytes(b"fixture")
    def make_plan(*args, capture_bounds, **kwargs):
        start, stop = capture_bounds
        assert start < 655 < stop and stop > views[0].end_tick
        plan = Plan(item.demo, data.map_name, 64, player, [Segment(1, start, stop, "round_end")])
        (job / "recorded.json").write_text(json.dumps({hlae.clip_id(plan.segments[0]): start + .25}))
        return plan, job
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *_: None)
    monkeypatch.setattr(pipeline, "recording_jobs", lambda *a, **kw: [])
    monkeypatch.setattr(pipeline, "make_plan", make_plan)
    monkeypatch.setattr(pipeline, "make_recording", lambda *_: [clip])
    monkeypatch.setattr(reel_events, "probe", lambda *a: VideoInfo(320, 180, 11, 660, 60))
    monkeypatch.setattr(reel, "_plain_join", lambda cfg, title, order: order)
    order = reel_events.run_events(cfg, "Trial", [item], trial_views=(sources, views))
    (_, a, b, kills), = order
    assert a > 0 and 0 < b - a <= 10 and kills == [0]
    assert [m["weapon"] for m in order.markers[0] if m["kind"] == "kill"] == ["awp"]


def make_take(path, fps, frames, allowed):
    rgb = np.zeros((frames, 12, 16, 3), dtype=np.uint8)
    rgb[:, :, :, 0] = 255
    for a, b in allowed:
        rgb[a:b] = (0, 0, 255)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "16x12", "-r", str(fps), "-i", "pipe:0", "-f", "lavfi", "-i",
                    f"anullsrc=r=48000:cl=stereo:d={frames / fps}", "-vf", "scale=320:180",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", str(path)], input=rgb.tobytes(), check=True)


def check_picture(path):
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-an",
                                   "-vf", "crop=32:32:144:74,scale=2:2,format=rgb24",
                                   "-fps_mode", "passthrough", "-f", "rawvideo", "-"])
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 4, 3)
    assert frames.size and frames[:, :, 0].max() < 20 and frames[:, :, 2].max() > 180
    return len(frames)


@pytest.fixture
def media(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and ffprobe required")
    for module, name in [(hlae, "record"), (pipeline, "make_recording"), (pipeline, "make_plan")]:
        monkeypatch.setattr(module, name, lambda *a, **kw: pytest.fail("unexpected new capture"))
    cfg = Config(output_dir=tmp_path / "out")
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 30
    cfg.compose.ffmpeg, cfg.compose.preset, cfg.compose.crf = shutil.which("ffmpeg"), "ultrafast", 10
    return cfg


@pytest.fixture
def mixed(tmp_path, media, monkeypatch):
    demo = tmp_path / "match.dem"
    demo.write_bytes(b"demo")
    player = Player("11", "A")
    data = DemoData(demo, "de_test", 64, 384, [player], [Round(1, 0, 378)],
                    [Death(i * 64, str(i + 20), "11", "awp" if i % 2 else "ak47") for i in range(1, 6)])
    monkeypatch.setattr(reel_events, "load_sources", lambda *a, **kw: {str(demo): (data, {})})
    job = pipeline.work_root(media) / "match__A"
    hlae.prepare_quality_cache(job, media.record)
    clip = job / "clips" / "clip_000.mp4"
    clip.parent.mkdir()
    # Every frame outside the three planned windows is red, including each
    # exclusive endpoint. The entire finished video must be free of red.
    make_take(clip, 30, 180, [(0, 45), (75, 105), (135, 180)])
    plan = Plan(str(demo), data.map_name, data.tickrate, player, [Segment(1, 0, 384, "round_end")])
    (job / "plan.json").write_text(json.dumps(plan.to_dict()), encoding="utf-8")
    # Simulate an existing completed recording with obsolete metadata.
    (job / pipeline.FRAG_INDEX_VERSION).touch()
    (job / "kills.json").write_text("[[128, false]]")
    (job / "event-index.json").write_text('[{"kind":"kill","weapon":"ak47","tick":128,"round":1}]')
    (job / "victims.json").write_text('[[128,"22"]]')
    return media, demo, job


@pytest.mark.parametrize("mode,fx", [
    ("kills", {}), ("kill_events", {"skip_quiet": True}), ("kills_deaths", {}),
    ("kills", {"kill_counter": True, "kill_slowmo": True, "slowmo_speed": .5, "skip_quiet": True}),
])
def test_real_mixed_take_never_shows_excluded_frames(mixed, mode, fx):
    cfg, demo, job = mixed
    items = [reel.ReelItem(str(demo), "11", 1, mode, weapons=["awp"])]
    out = reel.run(cfg, "Filtered", items, fx=fx)
    frames = check_picture(out)
    index = video_index.read_data(out)
    events = index["events"]
    assert [e["kind"] for e in events] == ["round", "kill", "kill", "kill"]
    assert [e["weapon"] for e in events[1:]] == ["awp"] * 3
    assert [e["victim"] for e in events[1:]] == ["21", "23", "25"]
    assert len(index["cuts"]) == 2
    lengths = [1.5, 1., 1.5]
    cursor, expected = 0., []
    for length, k in zip(lengths, [1., .5, .5]):
        parts = effects.time_map(length, [k], .5 if fx.get("kill_slowmo") else None)
        expected.append(cursor + effects.mapped(k, parts))
        cursor += effects.mapped_length(parts)
    assert frames / 30 == pytest.approx(cursor, abs=.1)
    assert [e["at"] for e in events[1:]] == pytest.approx(expected, abs=.06)
    assert (job / "kills.json").read_text() == "[[128, false]]"


def test_replay_requests_do_not_cross_another_weapon(mixed, monkeypatch):
    cfg, demo, _ = mixed
    requested = []
    def mock_record(*args, **kwargs):
        requested.extend(kwargs["extra_shots"])
        return []
    monkeypatch.setattr(hlae, "record", mock_record)
    monkeypatch.setattr(reel, "_with_effects", lambda cfg, title, order, fx: order)
    items = [reel.ReelItem(str(demo), "11", 1, weapons=["awp"])]
    order = reel.run(cfg, "Replays", items, fx={"camera": {"victim": True}})
    assert [s["focus"] for s in requested] == [64, 192, 320]
    assert [s["steamid"] for s in requested] == ["21", "23", "25"]
    assert all(not s["start"] <= blocked < s["end"] for s in requested for blocked in (128, 256))
    assert [span[3] for span in order] == [[1.], [.5], [.5]]


@pytest.mark.parametrize("slow", [False, True])
def test_just_one_safe_frame_between_two_excluded_frames(media, tmp_path, slow):
    media.record.fps = 60
    take = tmp_path / "one.mp4"
    make_take(take, 60, 90, [(61, 62)])
    order = video_index.IndexedOrder([(take, 1 + 1 / 120, 62 / 60, [1 / 120])])
    order.weapon_filtered = True
    order.markers = [[{"at": 1 / 120, "kind": "kill", "weapon": "awp"}]]
    if slow:
        fx = effects.normalize({"kill_slowmo": True, "kill_counter": True})
        out = reel._with_effects(media, "Slow", order, fx)
    else:
        out = reel._plain_join(media, "Plain", order)
    assert check_picture(out) in ((3, 4) if slow else (1, 2))
    assert [e["weapon"] for e in video_index.read(out)] == ["awp"]
