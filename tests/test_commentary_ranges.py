"""The commentary workspace follows complete rounds or the caller's exact broadcast marks."""
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from povforge import demo, hlae, pipeline, recording_details, reel
from povforge.commentary import ranges, service
from povforge.config import Config
from povforge.model import Death, Player, Round


def game(tmp_path):
    path = tmp_path / "match-m3-inferno.dem"
    path.write_bytes(b"fixture")
    entries = [100 + i * 160 for i in range(12)]
    rounds = [Round(n, t + 30, t + 140) for n, t in enumerate(entries, 1)]
    return demo.DemoData(path, "de_inferno", 10., 4200, [Player("1", "NiKo"), Player("2", "B")], rounds,
                         [Death(entries[7] + 85, "2", "1", "ak47"),
                          Death(entries[7] + 96, "1", "2", "ak47"),
                          Death(entries[9] + 71, "2", "1", "ak47")],
                         round_starts=entries)


def row(n=8, sid="1", **kw):
    return reel.ReelItem("cast.dem", sid, n, **kw)


def groups(items):
    return [(r.round, r.last_round) for r in ranges.group_rounds(items)]


def test_adjacent_selection_preserves_presentation_order_and_manual_boundaries():
    assert groups([row(n) for n in (8, 9, 10)]) == [(8, 10)]
    assert groups([row(n) for n in (1, 5, 7)]) == [(1, 1), (5, 5), (7, 7)]
    assert groups([row(n) for n in (1, 5, 6, 7, 10, 8, 9)]) == [(1, 1), (5, 7), (10, 10), (8, 9)]
    assert groups([row(8), row(9, "2"), row(10), row(10)]) == [(8, 8), (9, 9), (10, 10), (10, 10)]
    assert groups([row(8, cut_end=9), row(9, cut_start=3), row(10)]) == [(8, 8), (9, 10)]
    assert groups([row(8, commentary_start=120, commentary_end=142), row(9)]) == [(8, 8), (9, 9)]
    group, = ranges.group_rounds([row(8, cut_start=7.), row(9), row(10, cut_end=1.)])
    assert (group.round, group.last_round, group.cut_start, group.cut_end) == (8, 10, 7., 1.)


@pytest.mark.parametrize("fields", [
    {"commentary_start": 0}, {"commentary_end": 8},
    {"commentary_start": False, "commentary_end": 3},
    {"commentary_start": 3, "commentary_end": float("nan")},
    {"commentary_start": "18:35", "commentary_end": 1200},
    {"commentary_start": 1, "commentary_end": 1.24},
    {"commentary_start": 1, "commentary_end": 12, "cut_start": 3},
    {"commentary_start": 1, "commentary_end": 12, "keep_outro": True},
    {"keep_outro": True, "cut_end": 3}, {"outro_seconds": 2},
    {"keep_outro": 1}, {"keep_outro": True, "outro_seconds": -1},
    {"keep_outro": True, "outro_seconds": True}, {"end_round": 7},
    {"end_round": 1000000}, {"end_round": "9"}, {"mode": "kill_events", "end_round": 10},
])
def test_reject_bad_or_conflicting_marks(fields):
    with pytest.raises(ValueError):
        row(**fields)


def test_full_run_includes_all_buys_deaths_and_no_kill_round(tmp_path):
    data, cfg = game(tmp_path), Config()
    player = row(8, end_round=10)
    window = ranges.game_window(data, player, cfg)
    assert window.first == data.round_starts[7]
    assert data.rounds[9].end_tick < window.feedback <= window.last < data.round_starts[10]
    assert window.respawn is None
    selected = ranges.plan_selection(data, player, window, 300., 1000.)
    assert selected.audio.start == 297.
    assert selected.audio.duration == pytest.approx(47.8)
    assert selected.audio.result_at == pytest.approx(46.5)
    plan = selected.plan
    assert len(plan.segments) == 1
    assert plan.segments[0].end_tick == data.round_starts[10]
    chapters = plan.continuous_rounds
    assert [c.round_number for c in chapters] == [8, 9, 10]
    assert chapters[0].death_tick == 1316 and chapters[1].death_tick is None
    job = hlae.build_job(plan, plan.segments, tmp_path / "raw", cfg.record)
    assert len(job["clips"]) == 1
    assert job["clips"][0]["rounds"][1]["start_tick"] == data.round_starts[8]
    direct = row(8, end_round=10, cut_start=7., cut_end=1.)
    interval = ranges.game_window(data, direct, cfg)
    assert interval.first == data.rounds[7].freeze_end_tick + 70
    assert interval.last == data.rounds[9].freeze_end_tick + 10
    assert interval.feedback is None


def test_exact_broadcast_can_cross_the_buy_and_next_live_round(tmp_path):
    data = game(tmp_path)
    item = row(8, commentary_start=301.25, commentary_end=326.91)
    sel = ranges.plan_selection(data, item, None, 300., 340.)
    assert sel.tick == data.rounds[7].freeze_end_tick + 12.5
    assert sel.audio.start == 301.25 and sel.audio.end == 326.91
    assert sel.audio.duration == pytest.approx(25.66)
    assert sel.audio.respawn_at is None and sel.audio.result_at is None
    assert [r.round_number for r in sel.plan.continuous_rounds] == [8, 9]
    assert sel.plan.segments[0].end_tick >= sel.tick + sel.audio.duration * 10
    with pytest.raises(ValueError, match="broadcast"):
        ranges.plan_selection(data, item, None, 300., 314.)
    with pytest.raises(ValueError, match="outside"):
        ranges.plan_selection(data, row(1, commentary_start=0., commentary_end=1.), None, 20., 300.)


def test_camera_tolerance_on_a_late_automatic_start_preserves_absolute_endpoints(tmp_path):
    data = game(tmp_path)
    data.tickrate = 64.
    item = row(8, keep_outro=True)
    win = ranges.game_window(data, item, Config())
    span = ranges.plan_selection(data, item, win, 300., 1000.)
    assert span.tick == span.plan.segments[0].start_tick
    actual = span.from_recorded_start(span.tick + 2, 60.)
    assert actual.tick == span.tick + 2
    assert actual.audio.start == pytest.approx(span.audio.start + 2/64)
    assert actual.audio.respawn_at == pytest.approx(span.audio.respawn_at - 2/64)
    assert actual.audio.end == span.audio.end
    # HLAE rounds the two-frame tolerance up to a whole tick (3 at 64 Hz/60 fps).
    assert span.from_recorded_start(span.tick + 3, 60.).tick == span.tick + 3
    with pytest.raises(ValueError, match="missed"):
        span.from_recorded_start(span.tick + 4, 60.)


def test_outro_uses_last_round_buy_and_exact_manual_end(tmp_path):
    data, cfg = game(tmp_path), Config()
    item = row(8, end_round=10, cut_start=5., keep_outro=True)
    win = ranges.game_window(data, item, cfg)
    assert win.respawn == data.round_starts[10] and win.last == data.rounds[10].freeze_end_tick
    sel = ranges.plan_selection(data, item, win, 300., 1000.)
    assert sel.audio.start == 305. and sel.audio.respawn_at == 40.
    assert sel.audio.end == 348.
    exact = row(8, keep_outro=True, outro_seconds=1.25)
    fixed = ranges.game_window(data, exact, cfg)
    assert fixed.last == data.round_starts[8] + 12.5 and fixed.respawn is None
    assert ranges.plan_selection(data, exact, fixed, 300., 1000.).audio.end == 314.25
    for invalid in (row(12, keep_outro=True), row(8, keep_outro=True, outro_seconds=3.01)):
        with pytest.raises(ValueError):
            ranges.game_window(data, invalid, cfg)
    data.round_starts = []
    assert recording_details.build(data)["rounds"][7]["buy_seconds"] == 0
    with pytest.raises(ValueError):
        ranges.game_window(data, item, cfg)


def test_round_metadata_and_last_round_ignore_post_match_trailer(tmp_path):
    data = game(tmp_path)
    rows = recording_details.build(data)["rounds"]
    assert rows[7]["buy_before"] == 3 and rows[7]["buy_seconds"] == 3 and rows[7]["result"] == 11
    assert rows[9]["offset"] - rows[7]["offset"] == 32.
    assert rows[11]["buy_seconds"] == 0
    assert ranges.game_window(data, row(12), Config()).last == data.rounds[-1].end_tick + 20
    with pytest.raises(ValueError):
        ranges.game_window(data, row(12, cut_end=100), Config())


def fake_match(monkeypatch, data, drift=0):
    monkeypatch.setattr(service, "_read", lambda *args, **kwargs: (SimpleNamespace(tickrate=data.tickrate, players=("NiKo",)), data))
    monkeypatch.setattr(service, "resolve_video", lambda *a: data.path)
    def match(cfg, timeline, requested, path, cache, log):
        return {n: SimpleNamespace(offset=300. + (n - 8) * 16 + (drift if n == 9 else 0))
                for n in requested}, 1000.
    monkeypatch.setattr(service, "_locate", match)


@pytest.mark.parametrize("selection", [row(8, end_round=10), row(8, commentary_start=320, commentary_end=325),
                                        row(8, keep_outro=True)])
def test_clock_jump_fails_before_game_launch(tmp_path, monkeypatch, selection):
    data = game(tmp_path)
    fake_match(monkeypatch, data, drift=20)
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("capture before clock validation"))
    with pytest.raises(ValueError, match="clock jumps"):
        reel.run(Config(output_dir=tmp_path), "Test", [selection], commentary="match.mp4", commentary_subtitles="off")


def test_non_consecutive_recording_order_and_short_death_interval(tmp_path, monkeypatch):
    data = game(tmp_path)
    fake_match(monkeypatch, data)
    cfg = Config(output_dir=tmp_path / "output")
    calls = []
    def capture(cfg, job, placeholder):
        assert placeholder
        plan = pipeline.load_plan(job)
        seg = plan.segments[0]
        calls.append([r.round_number for r in plan.continuous_rounds])
        path = job / "test.mp4"
        path.touch()
        (job / "recorded.json").write_text(json.dumps({hlae.clip_id(seg): seg.start_tick}))
        return [path]
    monkeypatch.setattr(pipeline, "make_recording", capture)
    monkeypatch.setattr(ranges, "probe", lambda *a: SimpleNamespace(duration=500, fps=30, frames=15000))
    def joined(cfg, title, order, **kw):
        assert len(order) == len(kw["commentary_limits"]) == 3
        assert [n for n,tick in kw["commentary_starts"]] == [1, 5, 8]
        assert [e["round"] for e in order.markers[2] if e["kind"] == "round"] == [8,9,10]
        assert order[2][3] == [8.5, 39.1]
        assert [e["at"] for e in order.markers[2] if e["kind"] == "death"] == [9.6]
        return tmp_path / "result.mp4"
    monkeypatch.setattr(reel, "_plain_join", joined)
    reel.run(cfg, "Grouped", [row(i) for i in (1,5,8,9,10)], placeholder=True, commentary="vod.mp4",
             commentary_subtitles="off")
    assert calls == [[1], [5], [8, 9, 10]]


def test_keys_return_when_the_player_respawns(tmp_path, monkeypatch):
    from povforge.overlay import reel_keys
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 10
    seen = []
    class Sink:
        def __init__(self, *args): pass
        def write(self, frame): seen.append(bool(np.frombuffer(frame, dtype="u1").any()))
        def close(self): pass
    monkeypatch.setattr(reel_keys, "_Sink", Sink)
    track = reel_keys.KeyTrack(SimpleNamespace(keys=lambda _: {"FORWARD": True}), 10)
    track.layer(cfg, tmp_path/"keys.mov", 100., 8, hidden=[(102, 106)])
    assert seen == [True,True,False,False,False,False,True,True]


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg")
def test_real_mux_has_only_one_join_between_two_runs_and_continuous_internal_buys(tmp_path, monkeypatch):
    """Render a short match through the real editor without launching CS2."""
    from povforge import video_index
    data = game(tmp_path)
    data.tickrate = 64
    cfg = Config(output_dir=tmp_path / "render")
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 30
    cfg.compose.preset = "ultrafast"
    fake_match(monkeypatch, data)
    def locate(cfg, timeline, requested, *a):
        return {n: SimpleNamespace(offset=100 + data.rounds[n-1].freeze_end_tick / 64)
                for n in requested}, 1000.
    monkeypatch.setattr(service, "_locate", locate)
    calls = []
    class Voice:
        def __init__(self, *args):
            pass
        def extract(self, source, start, duration, out):
            calls.append(start)
            pcm = (np.sin(np.arange(round(duration * 16000)) * .11) * 8000).astype('<i2')
            with wave.open(str(out), 'wb') as w:
                w.setparams((1, 2, 16000, 0, 'NONE', 'NONE'))
                w.writeframes(pcm.tobytes())
    monkeypatch.setattr(service, "VoiceExtractor", Voice)
    monkeypatch.setattr(hlae, "record", lambda *a, **k: pytest.fail("no game permitted"))
    movie = reel.run(cfg, "Groups", [row(n) for n in (1, 5, 6, 7)], placeholder=True,
                     commentary="local.mp4", commentary_subtitles="off")
    assert calls == [100 + data.round_starts[n - 1] / 64 for n in (1, 5)]
    events = video_index.read(movie, pipeline.work_root(cfg))
    chapters = [m for m in events if m["kind"] == "round"]
    assert [m["round"] for m in chapters] == [1, 5, 6, 7]
    assert chapters[2]["at"] - chapters[1]["at"] == pytest.approx(2.5, abs=1/30)
    assert chapters[3]["at"] - chapters[2]["at"] == pytest.approx(2.5, abs=1/30)
    raw = subprocess.check_output(["ffmpeg","-nostdin","-v","error","-i",str(movie),"-an","-vf",
                                   "scale=2:2,format=gray","-f","rawvideo","-"])
    light = np.frombuffer(raw, dtype=np.uint8).reshape(-1,4).mean(axis=1)
    # Only the gap between round 1 and 5 may fade. Rounds 6 and 7 must not restart.
    for chapter in chapters[2:]:
        tick = round(chapter["at"] * 30)
        assert light[tick-3:tick+3].min() > 35
    assert light[round(chapters[1]["at"]*30)-2:round(chapters[1]["at"]*30)+3].min() < 20
