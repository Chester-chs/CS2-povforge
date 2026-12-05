import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import hlae, pipeline, reel, reel_events
from povforge.config import Config
from povforge.model import Death, Plan, Player, Round, Segment


@pytest.mark.parametrize("mode", ["kill_events", "kills_deaths"])
@pytest.mark.parametrize("old_switch", [False, True])
def test_event_and_victim_reels_recapture_legacy_footage_regardless_of_old_switch(
        tmp_path, monkeypatch, mode, old_switch):
    cfg = Config(output_dir=tmp_path / "output")
    cfg.overlay.minimap = old_switch
    demo = tmp_path / "game.dem"
    demo.touch()
    player = Player("111", "Player")
    plan = Plan(str(demo), "de_test", 10, player, [Segment(1, 0, 200, "round_end")])
    data = SimpleNamespace(players=[player], tickrate=10, rounds=[Round(1, 0, 200)],
                           deaths=[Death(110, "222", "111", "awp")])
    old = pipeline.work_root(cfg) / "legacy"
    (old / "clips").mkdir(parents=True)
    (old / "plan.json").write_text(json.dumps(plan.to_dict()))
    if old_switch:
        (old / "record-quality.json").write_text(json.dumps({
            "width": 1920, "height": 1080, "fps": 60, "native_radar": True}))
    clip = Path("clips/clip_000.mp4")
    (old / clip).write_bytes(b"old hidden radar")
    new = pipeline.work_root(cfg) / "new"
    (new / "clips").mkdir(parents=True)
    monkeypatch.setattr(reel_events, "load_sources", lambda *a: {str(demo): (data, {})})
    monkeypatch.setattr(reel_events, "probe", lambda *a: SimpleNamespace(fps=60, frames=1200))
    def make_plan(cfg, source, sid, rounds, *, job_suffix, **kw):
        assert job_suffix == "events-native"
        (new / "plan.json").write_text(json.dumps(plan.to_dict()))
        (new / "source.json").write_text(json.dumps({
            "demo": source, "suffix": job_suffix, "size": demo.stat().st_size, "mtime": demo.stat().st_mtime}))
        return plan, new
    monkeypatch.setattr(pipeline, "make_plan", make_plan)
    captured = []

    def record(cfg, job, placeholder):
        built = hlae.build_job(plan, plan.segments, job / "raw", hlae.for_player(cfg.record, "111"))
        captured.append(built["setup"])
        hlae.prepare_quality_cache(job, cfg.record)
        (job / clip).parent.mkdir(exist_ok=True)
        (job / clip).write_bytes(b"native take")
        return [job / clip]

    def inspect_camera(cfg, title, items, windows, contexts, fx, *args, **kwargs):
        setup = hlae.build_job(plan, [], new / "raw", cfg.record, extra_shots=[
            {"id": "victim1", "start": 70, "end": 119, "steamid": "222", "death": 110}])["setup"]
        assert "cl_drawhud_force_radar 1" in setup
        assert "cl_drawhud_force_radar -1" not in setup
        return [s for spans in windows.values() for s in spans]

    monkeypatch.setattr(pipeline, "make_recording", record)
    monkeypatch.setattr(reel, "_camera_order", inspect_camera)
    monkeypatch.setattr(reel, "_plain_join", lambda cfg, title, order: order)
    items = [reel.ReelItem(str(demo), "111", 1, mode)]
    out = reel.run(cfg, "Kills", items)
    assert [s[0] for s in out] == [new / clip]
    assert "cl_drawhud_force_radar 1" in captured[0]
    assert hlae.quality_matches(new, cfg.record)
    repeated = reel.run(cfg, "Again", items)
    assert [s[0] for s in repeated] == [new / clip] and len(captured) == 1
    assert (old / clip).read_bytes() == b"old hidden radar"


def test_placeholder_is_never_a_real_radar_donor(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path)
    demo = tmp_path / "game.dem"
    demo.touch()
    plan = Plan(str(demo), "de_test", 10, Player("111", "Player"), [Segment(1, 0, 200, "round_end")])
    job = pipeline.work_root(cfg) / "test"
    job.mkdir(parents=True)
    (job / "plan.json").write_text(json.dumps(plan.to_dict()))
    monkeypatch.setattr(pipeline, "make_placeholder_clips", lambda *args: [])
    pipeline.make_recording(cfg, job, placeholder=True)
    assert pipeline.whole_match_job(cfg, demo, "111") is None
    assert not hlae.quality_matches(job, cfg.record)


def test_highlight_reel_records_again_if_the_full_match_donor_has_no_radar(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path / "out")
    cfg.overlay.minimap = cfg.record.native_radar = False
    demo = tmp_path / "game.dem"
    demo.touch()
    plan = Plan(str(demo), "de_test", 10, Player("111", "Player"), [Segment(1, 0, 200, "round_end")])
    root = pipeline.work_root(cfg)

    def job(name):
        path = root / name
        (path / "clips").mkdir(parents=True)
        (path / "plan.json").write_text(json.dumps(plan.to_dict()))
        (path / "kills.json").write_text("[[110, false]]")
        (path / pipeline.FRAG_INDEX_VERSION).touch()
        return path

    old, current = job("whole-match"), job("highlight")
    clip = Path("clips/clip_000.mp4")
    (old / clip).write_bytes(b"old hidden radar")
    monkeypatch.setattr(pipeline, "make_plan", lambda *a, **kw: (plan, current))
    monkeypatch.setattr(reel, "probe", lambda *a: SimpleNamespace(duration=20))
    monkeypatch.setattr(reel, "_plain_join", lambda cfg, title, order: order)

    def record(plan, path, settings, ffmpeg):
        assert path == current
        assert "cl_drawhud_force_radar 1" in hlae.build_job(plan, plan.segments, path / "raw", settings)["setup"]
        (path / clip).write_bytes(b"new native take")
        return [path / clip]

    monkeypatch.setattr(hlae, "record", record)
    out = reel.run(cfg, "Highlights", [reel.ReelItem(str(demo), "111", 1, "kills")])
    assert [span[0] for span in out] == [current / clip]
    assert (old / clip).read_bytes() == b"old hidden radar"


def test_trial_can_reuse_native_footage_from_a_highlight_reel(tmp_path):
    cfg = Config(output_dir=tmp_path)
    demo = tmp_path / "game.dem"
    demo.touch()
    plan = Plan(str(demo), "de_test", 64, Player("111", "Player"), [])
    job = pipeline.job_dir_for(cfg, demo, "Player", "reel")
    hlae.prepare_quality_cache(job, cfg.record)
    (job / "plan.json").write_text(json.dumps(plan.to_dict()))
    (job / "source.json").write_text(json.dumps({
        "demo": str(demo), "suffix": "reel", "size": 0, "mtime": demo.stat().st_mtime}))
    assert list(pipeline.recording_jobs(cfg, demo, "111", suffix="reel")) == [job]
    assert pipeline.whole_match_job(cfg, demo, "111") is None


def test_scoped_real_footage_keeps_the_native_radar_area_visible(tmp_path):
    from PIL import Image

    cfg = Config(output_dir=tmp_path)
    cfg.record.game_hud = "killfeed"
    cfg.record.width, cfg.record.height = 640, 360
    imgs = pipeline.static_images(cfg, tmp_path)
    with Image.open(imgs["scope"]) as scope:
        alpha = scope.getchannel("A")
        assert alpha.crop((1, 1, 95, 90)).getextrema() == (0, 0)
        assert alpha.getpixel((320, 180)) > 0


def test_cached_overlay_files_cannot_cover_a_real_radar(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path)
    cfg.record.native_radar = False  # Legacy TOML value.
    cfg.overlay.keyboard = False
    plan = Plan("game.dem", "de_test", 10, Player("111", "Player"), [Segment(1, 0, 200, "round_end")])
    monkeypatch.setattr(pipeline, "load_plan", lambda _: plan)
    monkeypatch.setattr(pipeline, "load_track", lambda _: None)
    monkeypatch.setattr(pipeline, "get_map", lambda *_: pytest.fail("A real CS2 take has its own radar"))
    out = tmp_path / "overlays"
    out.mkdir()
    (out / "r01_minimap.mov").write_bytes(b"legacy overlay")
    def render(plan, seg, track, out_dir, fps, minimap, *a, **kw):
        assert minimap is None
        return {"static": out_dir / "r01_static.json"}
    monkeypatch.setattr(pipeline, "render_segment", render)
    for _ in range(2):
        assert "minimap" not in pipeline.make_overlays(cfg, tmp_path)[0]
