"""Recording caches must belong to their exact demo and player."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from povforge import pipeline
from povforge.config import Config
from povforge.model import Plan, Player, Segment


def fake_parser(monkeypatch):
    def demo(path):
        return SimpleNamespace(map_name="de_test", tickrate=64, last_tick=200,
                               players=[Player("111", "Same Name"), Player("222", "Same Name")],
                               deaths=[], rounds=[])
    monkeypatch.setattr(pipeline, "load_demo", demo)
    monkeypatch.setattr(pipeline, "load_ticks", lambda *_: (pd.DataFrame(columns=["steamid"]), pd.DataFrame()))
    monkeypatch.setattr(pipeline, "load_hud", lambda *_: pd.DataFrame())
    monkeypatch.setattr(pipeline, "load_utility", lambda *_: {})
    monkeypatch.setattr(pipeline, "load_scoreboard", lambda *_: [])
    monkeypatch.setattr(pipeline.highlights, "analyse", lambda *_: [])
    monkeypatch.setattr(pipeline, "plan_segments", lambda *_args, **_kwargs: [Segment(1, 64, 192, "round_end")])


def test_whole_match_is_opt_in_and_separate_from_round_jobs(tmp_path, monkeypatch):
    from povforge.model import Round

    fake_parser(monkeypatch)
    cfg = Config(output_dir=tmp_path / "output")
    source = tmp_path / "match.dem"
    source.write_bytes(b"demo")
    demo = pipeline.load_demo(source)
    demo.rounds = [Round(1, 64, 140)]
    demo.round_starts = [1, 16]
    monkeypatch.setattr(pipeline, "load_demo", lambda _: demo)
    old, old_job = pipeline.make_plan(cfg, source, "111")
    assert not cfg.record.continuous_match and not old.continuous_rounds
    cfg.record.continuous_match = True
    plan, job = pipeline.make_plan(cfg, source, "111")
    assert old_job != job and plan.segments == [Segment(1, 16, 200, "continuous")]
    assert pipeline.make_plan(cfg, source, "111") == (plan, job)
    assert pipeline.load_plan(old_job) == old
    pipeline.hlae.prepare_quality_cache(job, cfg.record)
    (job / "source.json").unlink()
    assert pipeline.whole_match_job(cfg, source, "111") is None
    for opts in ({"rounds": {1}}, {"job_suffix": "trial"}, {"event_ticks": [80]},
                 {"capture_bounds": (80, 120)}, {"trim_to_kills": (2, 2)}):
        partial, partial_job = pipeline.make_plan(cfg, source, "111", **opts)
        assert not partial.continuous_rounds and partial_job != job


@pytest.mark.parametrize("changed", ["directory", "player", "demo-revision", "replacement", "plan-options"])
def test_different_source_cannot_reuse_previous_job_or_clips(tmp_path, monkeypatch, changed):
    fake_parser(monkeypatch)
    cfg = Config(output_dir=tmp_path / "output")
    demo = tmp_path / "match.dem"
    demo.write_bytes(b"first demo")
    _, first = pipeline.make_plan(cfg, demo, "111")
    pipeline.hlae.prepare_quality_cache(first, cfg.record)
    (first / "clips").mkdir()
    original = first / "clips" / "clip_000.mp4"
    original.write_bytes(b"old player or match")
    player = "111"
    if changed == "directory":
        demo = tmp_path / "other" / "match.dem"
        demo.parent.mkdir()
        demo.write_bytes(b"different demo")
    elif changed == "player":
        player = "222"
    elif changed == "demo-revision":
        demo.write_bytes(b"new match with the same filename")
    elif changed == "replacement":
        assert pipeline.whole_match_job(cfg, demo, "111") == first
        other = tmp_path / "replacement.dem"
        other.write_bytes(b"other demo")
        os.utime(other, ns=(demo.stat().st_atime_ns, demo.stat().st_mtime_ns))
        other.replace(demo)
        assert pipeline.whole_match_job(cfg, demo, "111") is None
    else:
        cfg.plan.post_death_seconds += 1
    _, second = pipeline.make_plan(cfg, demo, player)
    assert second != first
    assert not (second / "clips" / "clip_000.mp4").exists()
    assert original.read_bytes() == b"old player or match"
    assert pipeline.make_plan(cfg, demo, player)[1] == second


def test_old_recordings_still_match_by_legacy_metadata(tmp_path, monkeypatch):
    fake_parser(monkeypatch)
    cfg = Config(output_dir=tmp_path / "output")
    demo = tmp_path / "match.dem"
    demo.write_bytes(b"first demo")
    plan, job = pipeline.make_plan(cfg, demo, "111")
    pipeline.hlae.prepare_quality_cache(job, cfg.record)
    source = job / "source.json"
    old = json.loads(source.read_text(encoding="utf-8"))
    old.pop("revision", None)
    source.write_text(json.dumps(old), encoding="utf-8")
    assert pipeline.whole_match_job(cfg, demo, "111") == job
    monkeypatch.setattr(pipeline, "load_demo", lambda *_: pytest.fail("unnecessary reparse"))
    assert pipeline.make_plan(cfg, demo, "111") == (plan, job)


def test_whole_match_lookup_rejects_same_filename_from_another_folder(tmp_path):
    cfg = Config(output_dir=tmp_path / "output")
    one, two = tmp_path / "one" / "match.dem", tmp_path / "two" / "match.dem"
    for demo in (one, two):
        demo.parent.mkdir()
        demo.write_bytes(b"demo")
    job = pipeline.job_dir_for(cfg, one, "Player")
    job.mkdir(parents=True)
    plan = Plan(str(one), "de_test", 64, Player("111", "Player"), [])
    (job / "plan.json").write_text(json.dumps(plan.to_dict()), encoding="utf-8")
    pipeline.hlae.prepare_quality_cache(job, cfg.record)
    assert pipeline.whole_match_job(cfg, two, "111") is None
    assert pipeline.whole_match_job(cfg, one, "111") == job
    cfg.record.fps = 120
    assert pipeline.whole_match_job(cfg, one, "111") is None


def test_malformed_source_metadata_cannot_block_recording_lookup(tmp_path):
    cfg = Config(output_dir=tmp_path)
    demo = tmp_path / "match.dem"
    demo.write_bytes(b"demo")
    plan = Plan(str(demo), "de_test", 64, Player("111", "Player"), [])
    broken = pipeline.work_root(cfg) / "broken"
    broken.mkdir(parents=True)
    (broken / "plan.json").write_text(json.dumps(plan.to_dict()))
    (broken / "source.json").write_text("null")
    assert pipeline.whole_match_job(cfg, demo, "111") is None


def test_adding_weapon_rounds_does_not_overwrite_already_selected_clips(tmp_path, monkeypatch):
    from povforge import reel, reel_events
    from povforge.media import VideoInfo
    from povforge.model import Death, Round

    fake_parser(monkeypatch)
    cfg = Config(output_dir=tmp_path / "output")
    demo = tmp_path / "game.dem"
    demo.write_bytes(b"demo")
    data = pipeline.load_demo(demo)
    data.rounds = [Round(1, 0, 900), Round(2, 1000, 1900)]
    data.last_tick = 2000
    data.deaths = [Death(400, "222", "111", "awp"), Death(1400, "222", "111", "awp")]
    monkeypatch.setattr(pipeline, "load_demo", lambda _: data)
    monkeypatch.setattr(reel_events, "load_sources", lambda *_: {str(demo): (data, {})})
    monkeypatch.setattr(pipeline, "plan_segments", lambda *args, **kw:
                        [Segment(1, 0, 900, "round_end"), Segment(2, 1000, 1900, "round_end")])
    captured = []

    def record(cfg, job, placeholder):
        pipeline.hlae.prepare_quality_cache(job, cfg.record)
        (job / "clips").mkdir(exist_ok=True)
        clips = []
        for i, seg in enumerate(pipeline.load_plan(job).segments):
            path = job / "clips" / f"clip_{i:03d}.mp4"
            if not path.exists():
                captured.append(seg.round_number)
                path.write_text(str(seg.round_number))
            clips.append(path)
        return clips

    monkeypatch.setattr(pipeline, "make_recording", record)
    monkeypatch.setattr(reel, "probe", lambda *a: VideoInfo(320, 180, 11, 660, 60))
    monkeypatch.setattr(reel, "_plain_join", lambda cfg, title, order: order)
    items = [reel.ReelItem(str(demo), "111", n, weapons=["awp"]) for n in (1, 2)]
    reel.run(cfg, "One", items[:1])
    order = reel.run(cfg, "Both", items)
    assert [part[0].read_text() for part in order] == ["1", "2"]
    assert [part[0]["round"] for part in order.markers] == [1, 2]
    assert captured == [1, 2]
    reel.run(cfg, "Again", items)
    assert captured == [1, 2]
