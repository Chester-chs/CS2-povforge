"""Verified captures keep their original demo clock across upgrades and retries."""

from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import demo_upgrade, execute_landings, hlae, media, pipeline, reel, reel_events, trial, video_index
from povforge.config import Config
from povforge.model import Segment
from test_audit_plan_identity import fake_parser
from test_camera_recording import fake_game, plan_at, shot
from test_execute_landings import scene


GUI_ENCODER = "-c:v libx264 -pix_fmt yuv420p -preset veryfast -crf 12"


def test_fractional_start_just_before_the_integer_tick_is_reused(tmp_path, monkeypatch):
    plan = plan_at(tmp_path)
    state, *_ = fake_game(tmp_path, monkeypatch)
    launch = hlae.subprocess.Popen
    job, camera = tmp_path / "job", dict(shot(), death=1060)
    monkeypatch.setattr(demo_upgrade, "check_playable", lambda path: path)

    def fractional_start(*args, **kwargs):
        result = launch(*args, **kwargs)
        log = tmp_path / "game/csgo/console.log"
        # The director tests the integer demo tick but records getDemoTime().
        log.write_text(log.read_text().replace("tick=1020.5", "tick=1019.75"))
        return result

    monkeypatch.setattr(hlae.subprocess, "Popen", fractional_start)

    def capture():
        return hlae.record(plan, job, hlae.RecordSettings(), extra_shots=[camera], shots_only=True)

    paths = capture()
    assert hlae.actual_starts(job)[camera["id"]] == 1019.75
    monkeypatch.setattr(hlae, "_check_recording_processes", lambda: pytest.fail("unnecessary recapture"))
    assert capture() == paths and state["launched"] == 1


def test_verified_v141_landing_survives_both_cache_checks(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path)
    cfg.record.video_options = GUI_ENCODER
    data, plan, row = scene()
    data.path = Path(plan_at(tmp_path).demo_path)
    (_, camera), = execute_landings.landing_shots(data, plan, [row])
    cid = camera["id"]
    key = "a" * 24
    job = execute_landings.capture_root(cfg, key, 64)
    (job / "shots").mkdir(parents=True)
    clip = job / "shots" / f"{cid}.mp4"
    clip.write_bytes(b"verified v1.4.1 landing")
    # Build the old receipt independently of the current signature code.
    driver = Path(execute_landings.__file__).with_name("landing_director.js").read_bytes()
    old_hash = ("5691338746529b882e52e5c35ea86684b0dc357a0acfa31fe77382d28a14bd33" if b"\r\n" in driver
                else "482876e72964fc2f6598282223fc336d487f95d5960a6ca3008b3c3ec008cc98")
    settings = asdict(replace(cfg.record, fps=64, preroll_seconds=2.75))
    settings.pop("continuous_match")
    st = data.path.stat()
    identity = dict(demo=str(data.path.resolve()), size=st.st_size, mtime=st.st_mtime_ns, tickrate=data.tickrate,
                    settings=settings, mux_version=2, director=old_hash)
    signature = hashlib.sha256(json.dumps([identity, camera], sort_keys=True).encode()).hexdigest()
    start, end = camera["start"] + .25, camera["end"] + .25
    receipt = dict(signature=signature, complete=True, stop=dict(tick=end, reason="end_tick"))
    (job / "shots" / "manifest.json").write_text(json.dumps({cid: receipt}))
    (job / "recorded.json").write_text(json.dumps({cid: start}))
    (job / "record-quality.json").write_text(json.dumps(dict(width=1920, height=1080, fps=64, native_radar=2)))
    monkeypatch.setattr(demo_upgrade, "check_playable", lambda path: path)
    monkeypatch.setattr(hlae, "_check_recording_processes", lambda: pytest.fail("legacy landing was discarded"))
    info = media.VideoInfo(1920, 1080, (end - start) / 64, int(end - start), 64)
    monkeypatch.setattr(execute_landings, "probe", lambda *a, **kw: info)
    result = execute_landings.capture_landings(cfg, data, plan, [row], tmp_path, key, placeholder=False)
    assert result[row["id"]] == (clip, start, "native", None)
    assert clip.read_bytes() == b"verified v1.4.1 landing"


@pytest.fixture
def ordinary(tmp_path, monkeypatch):
    plan = plan_at(tmp_path)
    job = tmp_path / "job"
    hlae.prepare_quality_cache(job, hlae.RecordSettings(), demo=plan.demo_path)
    (job / "plan.json").write_text(json.dumps(plan.to_dict()))
    (job / "clips").mkdir()
    clip = job / "clips/clip_000.mp4"
    clip.write_bytes(b"ordinary per-round take")
    monkeypatch.setattr(demo_upgrade, "check_playable", lambda path: path)
    monkeypatch.setattr(hlae, "_check_recording_processes", lambda: pytest.fail("unexpected recapture"))
    monkeypatch.setattr(media, "probe", lambda *a, **kw: media.VideoInfo(1920, 1080, 136 / 64, 128, 60))
    return plan, job, clip


@pytest.mark.parametrize("broken", ['{"r01":1064', 'null', '{"r01":false}'])
def test_corrupt_round_clock_recovers_the_actual_event_time_from_log(ordinary, broken):
    plan, job, clip = ordinary
    (job / "recorded.json").write_text(broken)
    (job / "cs2_console.log").write_text(
        "[povforge] START r01 tick=1064.0\n[povforge] END r01 tick=1200.0 why=end_tick\n")
    assert hlae.record(plan, job, hlae.RecordSettings()) == [clip]
    assert hlae.actual_starts(job)["r01"] == 1064
    marker, = video_index.source_markers(job, plan, 1, [dict(round=1, tick=1128, kind="kill")])
    assert marker["at"] == 1.0  # Using the scheduled start of 1000 would report two seconds.


def test_legacy_round_with_no_clock_file_keeps_its_planned_start(ordinary):
    plan, job, clip = ordinary
    assert hlae.record(plan, job, hlae.RecordSettings()) == [clip]
    marker, = video_index.source_markers(job, plan, 1, [dict(round=1, tick=1128, kind="kill")])
    assert marker["at"] == 2.0


@pytest.mark.parametrize("log", ["", "[povforge] START r01 tick=1064.0\n",
                                 "[povforge] START r02 tick=1064.0\n[povforge] END r02 tick=1200.0 why=end_tick\n"])
def test_corrupt_clock_without_matching_completion_cannot_silently_reuse_the_round(ordinary, monkeypatch, log):
    plan, job, _ = ordinary
    (job / "recorded.json").write_text("{")
    if log:
        (job / "cs2_console.log").write_text(log)

    def needs_capture():
        raise RuntimeError("New recording required")

    monkeypatch.setattr(hlae, "_check_recording_processes", needs_capture)
    with pytest.raises((ValueError, RuntimeError)):
        hlae.record(plan, job, hlae.RecordSettings())


@pytest.mark.parametrize("broken", ['{"r01":1064', 'null', '{"r01":false}', '{"r01":2400}'])
def test_trial_borrows_only_the_verified_round_clock(ordinary, tmp_path, monkeypatch, broken):
    donor, job, clip = ordinary
    cfg = Config(output_dir=tmp_path)
    sample = replace(donor, segments=[Segment(1, 1128, 1192, "round_end")])
    view = SimpleNamespace(steamid=donor.player.steamid, round=1)
    (job / "recorded.json").write_text(broken)
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *_: job)
    monkeypatch.setattr(trial, "probe", lambda *_: media.VideoInfo(1920, 1080, 4, 240, 60))
    seeks = []
    monkeypatch.setattr(trial.subprocess, "run", lambda cmd, **kw: seeks.append(float(cmd[cmd.index("-ss") + 1])))
    assert trial._reuse_match(cfg, donor.demo_path, view, sample, tmp_path) is None
    assert not seeks
    (job / "cs2_console.log").write_text(
        "[povforge] START r01 tick=1064.0\n[povforge] END r01 tick=1200.0 why=end_tick\n")
    assert trial._reuse_match(cfg, donor.demo_path, view, sample, tmp_path)
    assert seeks == [1.0]
    assert hlae.actual_starts(job)["r01"] == 1064
    assert clip.read_bytes() == b"ordinary per-round take"


@pytest.mark.parametrize("mode", ["kills", "kill_events"])
def test_reels_skip_a_donor_with_a_damaged_clock(ordinary, tmp_path, monkeypatch, mode):
    plan, job, clip = ordinary
    cfg = Config(output_dir=tmp_path)
    (job / "recorded.json").write_text('{"r02": 1000}')
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *_: job)
    monkeypatch.setattr(pipeline, "recording_jobs", lambda *a, **kw: [])
    monkeypatch.setattr(reel, "probe", lambda *_: pytest.fail("wrong round clock"))
    monkeypatch.setattr(reel_events, "probe", lambda *_: pytest.fail("wrong round clock"))
    if mode == "kills":
        assert reel._cut_points(cfg, job, {1}, plan=plan) == {}
    else:
        item = reel.ReelItem(plan.demo_path, plan.player.steamid, 1, mode)
        view = reel_events.View(item.demo, item.steamid, 1, 1080, 1180, (1128,), (1128,))
        def need_recording(*args, **kwargs):
            raise RuntimeError("expected new recording")
        monkeypatch.setattr(pipeline, "make_plan", need_recording)
        with pytest.raises(RuntimeError, match="expected new recording"):
            reel_events.run_events(cfg, "sample", [item], trial_views=({}, [view]))
    assert clip.read_bytes() == b"ordinary per-round take"


def test_adding_a_second_round_keeps_the_legacy_clock_for_the_first(tmp_path, monkeypatch):
    plan = plan_at(tmp_path)
    plan.segments.append(Segment(2, 1300, 1500, "round_end"))
    job = tmp_path / "job"
    hlae.prepare_quality_cache(job, hlae.RecordSettings(), demo=plan.demo_path)
    (job / "clips").mkdir()
    clip = job / "clips/clip_000.mp4"
    clip.write_bytes(b"old")
    (job / "victim-rounds.json").write_text("{}")
    monkeypatch.setattr(demo_upgrade, "check_playable", lambda path: path)
    state, *_ = fake_game(tmp_path, monkeypatch)
    assert hlae.record(plan, job, hlae.RecordSettings())[0] == clip
    assert clip.read_bytes() == b"old"
    assert [item["id"] for item in state["job"]["clips"]] == ["r02"]
    assert hlae.actual_starts(job) == {"r01": 1000, "r02": 1300.5}


@pytest.mark.parametrize("route", ["exact", "borrow", "rounds"])
def test_legacy_recording_is_bound_to_the_first_confirmed_source(tmp_path, monkeypatch, route):
    fake_parser(monkeypatch)
    monkeypatch.setattr(pipeline, "plan_segments", lambda *a, **kw:
                        [Segment(1, 10, 90, "round_end"), Segment(2, 100, 190, "round_end")])
    cfg = Config(output_dir=tmp_path / "out")
    source = tmp_path / "match.dem"
    source.write_bytes(b"demo")
    _, job = pipeline.make_plan(cfg, source, "111")
    hlae.prepare_quality_cache(job, cfg.record)
    (job / "clips").mkdir()
    clip = job / "clips/clip_000.mp4"
    clip.write_bytes(b"first round")
    second = job / "clips/clip_001.mp4"
    second.write_bytes(b"second round")
    receipt = job / "source.json"
    old = json.loads(receipt.read_text(encoding="utf-8"))
    del old["revision"]
    receipt.write_text(json.dumps(old), encoding="utf-8")
    rounds = {1} if route == "rounds" else None
    if route == "borrow":
        assert pipeline.whole_match_job(cfg, source, "111") == job
    else:
        assert pipeline.make_plan(cfg, source, "111", rounds)[1] == job
    st = source.stat()
    other = tmp_path / "other.dem"
    other.write_bytes(b"next")
    os.utime(other, ns=(st.st_atime_ns, st.st_mtime_ns))
    other.replace(source)
    assert pipeline.whole_match_job(cfg, source, "111") is None
    assert pipeline.make_plan(cfg, source, "111", rounds)[1] != job
    assert clip.read_bytes() == b"first round"
    assert [p.read_bytes() for p in job.rglob(second.name)] == [b"second round"]
