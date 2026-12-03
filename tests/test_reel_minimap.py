import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import hlae, pipeline, reel, reel_events
from povforge.config import Config
from povforge.model import Death, Plan, Player, Round, Segment


@pytest.mark.parametrize("mode", ["kill_events", "kills_deaths"])
@pytest.mark.parametrize("enabled,preview", [(True, False), (False, False), (True, True)])
def test_native_radar_is_recorded_by_cs2_and_legacy_footage_is_only_reused_when_hidden(
        tmp_path, monkeypatch, mode, enabled, preview):
    cfg = Config(output_dir=tmp_path / "output")
    cfg.overlay.minimap = enabled
    demo = tmp_path / "game.dem"
    demo.touch()
    player = Player("111", "Player")
    plan = Plan(str(demo), "de_test", 10, player, [Segment(1, 0, 200, "round_end")])
    data = SimpleNamespace(players=[player], tickrate=10, rounds=[Round(1, 0, 200)],
                           deaths=[Death(110, "222", "111", "awp")])
    old = pipeline.work_root(cfg) / "legacy"
    (old / "clips").mkdir(parents=True)
    (old / "plan.json").write_text(json.dumps(plan.to_dict()))
    clip = Path("clips/clip_000.mp4")
    (old / clip).write_bytes(b"old hidden radar")
    new = pipeline.work_root(cfg) / "new"
    (new / "clips").mkdir(parents=True)
    monkeypatch.setattr(reel_events, "load_sources", lambda *a: {str(demo): (data, {})})
    monkeypatch.setattr(reel_events, "probe", lambda *a: SimpleNamespace(fps=60, frames=1200))
    def make_plan(cfg, source, sid, rounds, *, job_suffix, **kw):
        assert job_suffix == ("events-native-preview" if preview else "events-native")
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
        assert [c for c in setup if c.startswith("cl_drawhud_force_radar ")] == [
            f"cl_drawhud_force_radar {1 if enabled else -1}"]
        return [s for spans in windows.values() for s in spans]

    monkeypatch.setattr(pipeline, "make_recording", record)
    monkeypatch.setattr(reel, "_camera_order", inspect_camera)
    monkeypatch.setattr(reel, "_plain_join", lambda cfg, title, order: order)
    out = reel.run(cfg, "Kills", [reel.ReelItem(str(demo), "111", 1, mode)], placeholder=preview)
    assert [s[0] for s in out] == [(new if enabled else old) / clip]
    assert len(captured) == int(enabled)
    if enabled:
        assert "cl_drawhud_force_radar 1" in captured[0]
        assert hlae.quality_matches(new, hlae.RecordSettings(native_radar=True))
        assert not hlae.quality_matches(new, cfg.record)
        repeated = reel.run(cfg, "Again", [reel.ReelItem(str(demo), "111", 1, mode)], placeholder=preview)
        assert [s[0] for s in repeated] == [new / clip] and len(captured) == 1
    assert (old / clip).read_bytes() == b"old hidden radar"
    assert "cl_drawhud_force_radar -1" in hlae.setup_commands(cfg.record)


def test_native_radar_switch_is_available_in_the_reel_editor():
    static = Path(__file__).parents[1] / "povforge/gui/static"
    source = (static / "index.html").read_text(encoding="utf-8")
    assert 'id="reel-minimap"' in source and 'x-model="prefs.minimap"' in source
    assert "游戏原版雷达" in (static / "app.js").read_text(encoding="utf-8")
