"""From an exact throw selection to a frame- and sample-aligned teaching reel."""
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from povforge import (demo, hlae, media, pipeline, queue_store, reel, reel_events,
                      utility, utility_locations, utility_motion, utility_video, video_index)
from povforge.config import Config, load_config
from povforge.gui import server, utility_library
from povforge.key_bindings import DEFAULT_BINDINGS
from povforge.model import Death, Plan, Player, Round, Segment
from povforge.overlay import reel_keys
from test_gui import FakeJob
from test_utility_workflow import sample


@pytest.mark.parametrize("keys,step,how", [
    ([], False, "站投"),
    (["JUMP"], False, "原地跳投"),
    (["JUMP", "DUCK"], False, "蹲跳投"),
    (["FORWARD", "JUMP"], False, "W 前跳投"),
    (["FORWARD", "JUMP"], True, "按 W 走一步跳投"),
    (["LEFT", "JUMP"], False, "A 左跳投"),
    (["LEFT", "JUMP"], True, "按 A 走一步跳投"),
    (["FORWARD", "RIGHT", "JUMP"], False, "W + D 跳投"),
])
def test_short_two_line_caption_uses_destination_and_action(keys, step, how):
    row = dict(kind="smoke", location="警家", player="Alice", place="Middle",
               spawn=[1, 2, 3], motion=dict(known=True, actions=keys, one_step=step))
    described = utility.describe(row)
    assert (described["utility_name"], described["instruction"]) == ("警家烟", how)
    assert described["utility_name_en"] == "CT spawn smoke"
    assert "Middle" not in described["instruction_en"]
    assert utility.describe(dict(row, kind="flash", location="大坑"))["utility_name"] == "大坑闪光"
    assert utility.describe(dict(row, kind="he", location=""))["utility_name"] == "高爆手雷"


def test_labels_respect_custom_keys_and_unknown_inputs():
    keys = dict(DEFAULT_BINDINGS, FORWARD="E", LEFT="Q")
    assert utility.instruction(dict(known=True, actions=["FORWARD", "JUMP"], one_step=True), keys)[0] == "按 E 走一步跳投"
    assert utility.instruction(dict(known=True, actions=["LEFT", "JUMP"]), keys)[0] == "Q 左跳投"
    assert utility.instruction({"known": False}) == ("动作未确认", "Input unknown")


@pytest.mark.parametrize("mouse,actions,one_step,expected", [
    ("left", ["FORWARD"], True, "左键 · W 走一步投掷"),
    ("left", ["FORWARD"], False, "左键 · W 向前跑投"),
    ("right", ["DUCK", "JUMP"], False, "右键 · 蹲跳投"),
    ("both", ["LEFT", "JUMP"], False, "双键 · A 左跳投"),
    ("both", ["FORWARD", "JUMP"], True, "双键 · 按 W 走一步跳投"),
])
def test_caption_includes_mouse_and_does_not_call_a_run_one_step(mouse, actions, one_step, expected):
    motion = dict(known=True, mouse=mouse, actions=actions, one_step=one_step)
    zh, en = utility.instruction(motion)
    assert zh == expected and "移动投掷" not in zh
    assert en.startswith({"left": "LMB · ", "right": "RMB · ", "both": "LMB + RMB · "}[mouse])
    assert ("one-step" in en) == one_step


@pytest.mark.parametrize("fps", [24, 30, 60, 120, 144, 240])
def test_final_adjustment_is_not_rounded_backwards(fps):
    # The final alignment at 200459 lasts just one tick. Freezing the prior
    # output frame would show the wrong aim when converting a 120 FPS take.
    cue = dict(tick=200467, motion=dict(start_tick=200147, aligned_tick=200459,
                                      aim_tick=200459, release_tick=200460, known=True))
    first = 200147.042333333
    result, = utility_video.plan_cues([cue], first, 64, fps, fps * 10, 120)
    assert 200459 <= first + result.source_aim * 64 / 120 < 200460
    assert result.aim / fps >= result.source_aim / 120
    assert utility.HOLD_SECONDS == 3


def test_only_smokes_can_take_a_unique_nearby_doorway_name():
    point = [2634.3, 1071.66, 162]
    rows = [dict(target=point, kind=k) for k in ("smoke", "flash", "he")]
    assert [r["location"] for r in utility_locations.enrich("de_inferno", rows, tutorial=True)] == ["书房", "", ""]
    assert not utility_locations.enrich("de_inferno", rows)[0]["location"]
    boxes = [("left", 1, 1, 0, 4, 5, 1), ("right", 6, 1, 0, 10, 5, 1)]
    assert utility_locations._smoke_edge(boxes, [5, 3, 0]) == ""
    assert utility_locations._smoke_edge(boxes, [3, 2, 20]) == ""


def test_anubis_labels_refer_to_landing_side_and_floor_only():
    rows = [dict(target=[1654, 1956, -67]), dict(target=[1270, 853, -144]),
            dict(target=[1270, 853, 80]), dict(target=[505, 2767, 39])]
    result = utility_locations.enrich("de_anubis", rows, tutorial=True)
    assert [row["location"] for row in result] == ["A点喷泉", "A门水下", "", ""]
    assert all(not row["location"] for row in utility_locations.enrich("de_anubis", rows))


@pytest.mark.parametrize("order", [[True, False, True], [False, True, False]])
def test_preview_switching_does_not_drop_instructions(tmp_path, monkeypatch, order):
    path = tmp_path / "game.dem"
    path.touch()
    library = utility_library.Library()
    seen = []
    def read(path, work, *, executes):
        seen.append(executes)
        value = sample(path)
        if executes:
            value["executes"] = []
        else:
            value["throws"][0]["instruction"] = "原地跳投"
        return value
    monkeypatch.setattr(utility_library, "_read", read)
    for execute in order:
        data = library.read(path, tmp_path, executes=execute)
        assert ("executes" in data) == execute
        assert ("instruction" in data["throws"][0]) != execute
    assert len(seen) == 2
    selection = dict(ids=["two", "one"], revision=utility.revision(path))
    assert [r["throw_id"] for r in library.selection(path, selection)[1]] == ["one", "two"]


def test_revision_rechecked_after_waiting_for_an_inspection(tmp_path):
    path = tmp_path / "game.dem"
    path.touch()
    library = utility_library.Library()
    info = sample(path)
    library.results[(info["revision"], False)] = info

    class BusyInspection:
        def __enter__(self):
            path.write_bytes(b"updated while awaiting inspection")

        def __exit__(self, *args):
            pass

    library.lock = BusyInspection()
    with pytest.raises(ValueError, match="Review this demo"):
        library.selection(path, dict(ids=["one"], revision=info["revision"]))


@pytest.mark.parametrize('enabled', [True, False, None])
def test_queue_uses_utility_keys_and_language_independently(tmp_path, monkeypatch, enabled):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "prefs"))
    path = tmp_path / "game.dem"
    path.touch()
    item = dict(demo=str(path), steamid="1", round=1, mode="utility", throw_id="one",
                revision=utility.revision(path))
    settings = dict(output=str(tmp_path), lang="en", intro=False, reel_keyboard=False,
                    key_bindings=dict(DEFAULT_BINDINGS, LEFT="Q"))
    if enabled is not None:
        settings.update(utility_keyboard=enabled, reel_keyboard=not enabled)
    store = tmp_path / "queue.json"
    queue = server.Queue(FakeJob(), settings, store=store)
    queue.add_reel("test", [item], reviewed=True, hold=True)
    items, error = queue_store.load(store)
    assert not error and items[0]["settings"]["utility_keyboard"] is (enabled is not False)
    settings.update(lang="zh", utility_keyboard=enabled is False)
    captured = []
    job = FakeJob()
    job.start = lambda item, prefs: captured.append(prefs)
    restored = server.Queue(job, settings, store=store)
    restored.resume()
    prefs, = captured
    cfg = load_config(server.write_job_config(prefs))
    assert cfg.overlay.utility_keyboard is (enabled is not False)
    assert cfg.overlay.key_bindings["LEFT"] == "Q" and cfg.compose.chapter_lang == "en"
    assert settings['reel_keyboard'] is (enabled is False)


def test_reject_inseparable_late_lineup():
    cue = dict(tick=150, motion=dict(start_tick=80, aim_tick=140, release_tick=142, known=True))
    with pytest.raises(ValueError, match="lineup"):
        utility_video.plan_cues([cue], 143.1, 64, 60, 100)


@pytest.mark.parametrize("known", [True, False])
def test_unverified_lineup_keeps_the_live_throw_without_a_guessed_hold(known):
    motion = dict(utility_motion._fallback(320, 0, 64), known=known)
    row = dict(tick=320, motion=motion)
    cue, = utility_video.plan_cues([row], 0, 64, 30, 180)
    assert cue.row is row and cue.source_aim is None


@pytest.mark.parametrize("fps,aligned", [(24, 100), (30, 101), (60, 111)])
def test_no_freeze_of_an_already_released_throw_if_the_aim_is_between_frames(fps, aligned):
    row = dict(tick=aligned + 8, motion=dict(start_tick=0, aligned_tick=aligned, aim_tick=aligned,
                                            release_tick=aligned + 1, known=True))
    cue, = utility_video.plan_cues([row], 0, 64, fps, fps * 3)
    assert cue.row == row and cue.source_aim is None


def test_partial_mouse_release_is_not_held_for_the_whole_zoom(monkeypatch, tmp_path):
    from povforge.overlay.utility_keys import UtilityKeyboardRenderer

    # The previously recorded keyboard extended the short second click to
    # four ticks. Only the left button really remained at the lineup frame.
    track = reel_keys.KeyTrack._read(pd.DataFrame({
        "tick": [0, 1189, 1193], "JUMP": [False] * 3,
        "FIRE": [False, True, False], "RIGHTCLICK": [False, True, False]}), 64)
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 60
    samples = []
    class Sink:
        def __init__(self, *a):
            pass
        def write(self, value):
            samples.append(value)
        def close(self):
            pass

    monkeypatch.setattr(reel_keys, "_Sink", Sink)
    monkeypatch.setattr(UtilityKeyboardRenderer, "render", lambda self, s: (s["FIRE"], s["RIGHTCLICK"]))
    track.layer(cfg, tmp_path / "keys.mov", 1189, 15, mouse=True,
                presses=[(1040, 1193, "FIRE"), (1189, 1190, "RIGHTCLICK")],
                mouse_intervals=[(1040, 1197)], freezes={2: (1190.93, 180)})
    assert samples[0] == (True, True)
    assert samples[2:182] == [(True, False)] * 180
    assert samples[-1] == (False, False)
    assert track.track.keys(1191)["RIGHTCLICK"]  # The cached trace itself stays untouched.


def test_key_layer_shows_confirmed_scroll_jump_and_does_not_stick(tmp_path, monkeypatch):
    keys = reel_keys.KeyTrack._read(pd.DataFrame({"tick": [0, 9], "JUMP": [False, False]}), 64)
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 64
    shown = []
    class Sink:
        def __init__(self, *args):
            pass
        def write(self, frame):
            pass
        def close(self):
            pass
    monkeypatch.setattr(reel_keys, "_Sink", Sink)
    monkeypatch.setattr(reel_keys.KeyboardRenderer, "render", lambda self, state: shown.append(state))
    keys.layer(cfg, tmp_path / "keys.mov", 0, 10, presses=[(2, 6, "JUMP"), (1, 4, "LEFT")])
    assert [i for i, k in enumerate(shown) if k["JUMP"]] == list(range(2, 6))
    assert [i for i, k in enumerate(shown) if k["LEFT"]] == list(range(1, 4))
    assert not keys.track.keys(3)["JUMP"]


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg required")
def test_zoom_uses_the_final_native_frame_for_exactly_three_seconds(tmp_path):
    # Only source frame 61 has the final green aim. A simple 60 -> 30 FPS
    # downsample would discard it. Leave a reference patch outside the zoom.
    w, h = 480, 270
    image = np.zeros((h, w, 3), dtype=np.uint8)
    image[40:50, 390:400] = [240, 0, 0]
    aligned = image.copy()
    aligned[131:139, 236:244] = [0, 255, 0]
    clip = tmp_path / "adjust.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-r", "60",
                    "-s", f"{w}x{h}", "-i", "pipe:0", "-c:v", "libx264", "-preset", "ultrafast",
                    "-crf", "10", str(clip)], input=image.tobytes() * 61 + aligned.tobytes() + image.tobytes() * 58,
                   check=True)
    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = w, h, 30
    cfg.compose.preset = "ultrafast"
    row = utility.describe(dict(kind="flash", tick=70, location="大坑", motion=dict(
        known=True, mouse="both", actions=["JUMP"], start_tick=0, aim_tick=61, aligned_tick=61,
        release_tick=62, mouse_presses=[(10, 62, "FIRE"), (30, 62, "RIGHTCLICK")])))
    track = reel_keys.KeyTrack._read(pd.DataFrame({"tick": [0, 119], "JUMP": [False, False]}), 60)
    output, seconds, _, (cue,) = utility_video._piece(cfg, tmp_path, clip, 0, 2, 0, 60, [row], track)
    assert seconds == 5 and cue.aim == 31
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(output), "-an",
                                    "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    rgb = np.frombuffer(data, dtype=np.uint8).reshape(-1, h, w, 3)
    assert len(rgb) == 150
    green = (rgb[:, 110:160, 215:265, 1] > 150).sum(axis=(1, 2))
    assert np.flatnonzero(green > 200).tolist() == list(range(31, 121))
    # Neither aiming nor release should add an artificial circle.
    assert rgb[:, 95:110, 210:270, :].max() < 40
    assert (rgb[:, 45, 395, 0] > 180).all()
    # Both physical mouse halves stay lit during the held snapshot,
    # even though the first live frame after the zoom has released both.
    from povforge.overlay.utility_keys import UtilityKeyboardRenderer
    keys = UtilityKeyboardRenderer(scale=h / 1080)
    width, height = keys.size
    mx, my = round(48 * h / 1080) + width, h - round(96 * h / 1080) - height
    for offset in (round(height * .43), round(height * .14)):
        button = rgb[:, my + round(height * .25), mx - offset, 1]
        assert min(button[31:121]) > 130 and max(button[122:]) < 120


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg required")
@pytest.mark.parametrize("keyboard", [True, False])
def test_cached_two_throws_one_film_freezes_aim_audio_and_keys(tmp_path, monkeypatch, keyboard):
    cfg = Config(output_dir=tmp_path / "output")
    cfg.record.width, cfg.record.height, cfg.record.fps = 480, 270, 30
    cfg.compose.preset, cfg.compose.crf = "ultrafast", 12
    cfg.overlay.utility_keyboard, cfg.overlay.reel_keyboard = keyboard, not keyboard
    path = tmp_path / "game.dem"
    path.touch()
    player = Player("1", "A")
    data = demo.DemoData(path, "de_inferno", 64, 704, [player], [Round(1, 0, 690)],
                         [Death(160, "2", "1", "ak47"), Death(400, "3", "1", "ak47")])
    job = tmp_path / "existing"
    clip = job / "clips" / "clip_000.mp4"
    clip.parent.mkdir(parents=True)
    plan = Plan(str(path), data.map_name, 64, player, [Segment(1, 0, 704, "round_end")])
    (job / "plan.json").write_text(json.dumps(plan.to_dict()))
    (job / "recorded.json").write_text(json.dumps({"r01": .25}))
    # The test signal has no music. The moving test pattern exposes dropped,
    # repeated or incorrectly timed frames at both aim points.
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=480x270:r=60:d=11",
                    "-f", "lavfi", "-i", "sine=frequency=73:duration=11", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", str(clip)], check=True)
    rows = [dict(steamid="1", round=1, id=str(i), kind=kind, tick=t, end_tick=t + 64,
                 target=[2300, 840, 170], motion=dict(known=True, actions=["JUMP"], start_tick=max(t - 320, 0),
                                                      aim_tick=t - 16, release_tick=t - 8))
            for i, (t, kind) in enumerate([(192, "smoke"), (384, "flash")])]
    monkeypatch.setattr(utility, "events", lambda d: rows)
    monkeypatch.setattr(utility_motion, "enrich", lambda d, selected: selected)
    monkeypatch.setattr(reel_events, "load_sources", lambda *a: {str(path): (data, {})})
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *a: job)
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("No new capture"))
    monkeypatch.setattr(hlae, "record", lambda *a, **k: pytest.fail("No CS2"))
    key_table = pd.DataFrame({"tick": [0, 180, 200, 372, 396], "JUMP": [False, True, False, True, False]})
    track = reel_keys.KeyTrack._read(key_table, 64)
    if keyboard:
        monkeypatch.setattr(reel_keys, "sources", lambda *a: {clip: (track, .25)})
    else:
        monkeypatch.setattr(reel_keys, "sources", lambda *a: pytest.fail("keyboard disabled"))
    items = [reel.ReelItem(str(path), "1", 1, "utility", throw_id=r["id"], revision=utility.revision(path))
             for r in reversed(rows)]
    movie = reel.run(cfg, "Selected throws", items)
    assert list(Path(movie.parent).glob("*.mp4")) == [movie]
    info = media.probe(movie)
    assert info.frames == 450 and info.duration == pytest.approx(15., abs=.03)
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie),
                                   "-an", "-vf", "scale=160:90,format=gray", "-f", "rawvideo", "-"])
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 90, 160).astype(float)
    audio = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie),
                                     "-vn", "-ar", "12000", "-ac", "1", "-f", "s16le", "-"])
    samples = np.frombuffer(audio, "<i2").astype(float)
    for hold in [83, 263]:
        assert np.abs(frames[hold + 1] - frames[hold + 88]).mean() < 1
        assert np.abs(frames[hold - 8] - frames[hold + 98]).mean() > 2
        start = hold * 400
        assert np.max(np.abs(samples[start + 1200:start + 34800])) < 5
        assert samples[start - 4000:start - 1000].std() > 100
        assert samples[start + 37000:start + 40000].std() > 100
    index = video_index.read_data(movie, pipeline.work_root(cfg))
    assert [e["kind"] for e in index["events"]] == ["round", "kill", "kill"]
    assert [e["at"] for e in index["events"][1:]] == pytest.approx([2.5, 12.25], abs=.01)
    assert not list(movie.parent.glob(".utility-*"))
