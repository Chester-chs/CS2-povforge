"""One uninterrupted video, with chapters and events on the actual capture clock."""

import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from povforge import compose, hlae, pipeline, planner, recording_details, video_index
from povforge.config import Config, load_config
from povforge.model import Death, MatchRound, Plan, Player, Round, Segment


def match():
    return SimpleNamespace(
        tickrate=64, last_tick=512, round_starts=[8, 64, 256],
        rounds=[Round(1, 96, 180), Round(2, 352, 480)],
        players=[Player("111", "Viewer"), Player("222", "Other")],
        deaths=[Death(45, "111", "222", ""), Death(128, "111", "222", ""),
                Death(384, "222", "111", ""), Death(496, "111", "222", "")],
    )


def test_coverage_includes_first_buy_pauses_deaths_and_tail(tmp_path):
    demo = match()
    segments, rounds = planner.continuous_match(demo, "111")
    assert segments == [Segment(1, 64, 512, "continuous")]
    assert rounds == [MatchRound(1, 64, 96, 180, 128), MatchRound(2, 256, 352, 480, 496)]
    plan = Plan("match.dem", "de_test", 64, demo.players[0], segments, rounds)
    assert Plan.from_dict(plan.to_dict()) == plan
    assert plan.total_seconds() == recording_details.build(demo)["continuous_seconds"] == 7
    # Distinct chapter starts, with a single actual start and an intro.
    assert compose.chapters(plan, [7], 2, actual_start=65) == [
        (0, 2, "Intro"), (2, 5 - 1/64, "Round 1"), (5 - 1/64, 9, "Round 2")]
    cfg = tmp_path / "test.toml"
    cfg.write_text("[record]\ncontinuous_match = true\n")
    assert load_config(cfg).record.continuous_match is True
    assert hlae.quality_key(hlae.RecordSettings(), match=plan) != hlae.quality_key(hlae.RecordSettings())
    with pytest.raises(ValueError, match="round index"):
        Plan.from_dict({**plan.to_dict(), "continuous_rounds": []})


def test_missing_round_start_does_not_guess_warmup_or_reuse_a_previous_round():
    demo = match()
    demo.round_starts = [64]
    assert planner.match_round_starts(demo) == [64, 352]
    demo.round_starts = []
    assert planner.match_round_starts(demo) == [96, 352]
    assert recording_details.build(demo)["continuous_seconds"] == (512 - 96) / 64
    demo.match_start = 66
    assert planner.match_round_starts(demo) == [66, 352]
    demo.rounds = []
    assert recording_details.build(demo)["continuous_seconds"] == 0
    with pytest.raises(ValueError, match="No playable"):
        planner.continuous_match(demo, "111")


def test_native_observer_is_not_covered_by_the_dead_players_inputs_or_stats(tmp_path, monkeypatch):
    from povforge.overlay import render

    demo = match()
    plan = Plan("match.dem", "de_test", 64, demo.players[0], *planner.continuous_match(demo, "111"))
    layers = {}

    class Sink:
        def __init__(self, path, *_):
            self.path = path
            layers[path.stem] = []

        def write(self, data):
            layers[self.path.stem].append(data)

        def close(self):
            pass

    class Bar(render.PlayerBarRenderer):
        def __init__(self):
            self.size = (1, 1)

        def render(self, state, team, kills):
            return ("kills", len(kills))

    monkeypatch.setattr(render, "_Sink", Sink)
    keyboard = SimpleNamespace(size=(1, 1), render=lambda t: t)
    track = SimpleNamespace(hud=lambda _: SimpleNamespace(alive=True, scoped=False),
                            players=lambda _: [], keys=lambda t: t)
    render.render_segment(plan, plan.segments[0], track, tmp_path, 1, keyboard=keyboard,
                          hud=Bar(), kills=[(64, True), (384, True)], frames=7)
    assert layers["r01_keyboard"] == [64, bytes(4), bytes(4), 256, 320, 384, 448]
    assert layers["r01_hud"][:4] == [("kills", 1), bytes(4), bytes(4), ("kills", 0)]
    assert layers["r01_hud"][-1] == ("kills", 1)
    # A manual key-sync adjustment must not shift the native spectator switch.
    render.render_segment(plan, plan.segments[0], track, tmp_path, 1, keyboard=keyboard,
                          hud=Bar(), offset_frames=-.5, frames=7)
    assert layers["r01_keyboard"] == [32, bytes(4), bytes(4), 224, 288, 352, 416]
    assert layers["r01_hud"][1] == bytes(4)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_continuous_export_has_real_mp4_chapters_without_extra_cuts(tmp_path):
    demo, cfg = match(), Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = 160, 90, 30
    cfg.record.continuous_match = True
    plan = Plan("match.dem", "de_test", 64, demo.players[0], *planner.continuous_match(demo, "111"))
    (tmp_path / "plan.json").write_text(json.dumps(plan.to_dict()))
    video_index.record_events(tmp_path, demo, "111")
    clips = pipeline.make_recording(cfg, tmp_path, placeholder=True)
    assert len(clips) == 1
    (tmp_path / "recorded.json").write_text('{"r01": 65}')
    final = compose.compose(plan, tmp_path, clips, [{}], 30, cfg.compose, size=(160, 90))
    info = subprocess.check_output(["ffprobe", "-v", "error", "-of", "json", "-show_chapters", str(final)])
    chapters = json.loads(info)["chapters"]
    assert [ch["tags"]["title"] for ch in chapters] == ["Round 1", "Round 2"]
    assert float(chapters[1]["start_time"]) == pytest.approx(3 - 1/64, abs=.002)
    assert video_index.read_data(final)["cuts"] == []
    events = video_index.read(final)
    assert [(e["round"], e["kind"]) for e in events] == [
        (1, "round"), (1, "death"), (2, "round"), (2, "kill"), (2, "death")]
    assert [e["at"] for e in events] == [0, 63/64, 191/64, 319/64, 431/64]
