import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import demo, hlae, pipeline
from povforge.config import Config
from povforge.gui.demos import scan_demos
from povforge.model import Plan, Player, Segment


def setup_header(monkeypatch, server):
    def parser(path):
        return SimpleNamespace(parse_header=lambda: {"server_name": server})
    monkeypatch.setattr(demo, "_parser", parser)


@pytest.mark.parametrize("server, filename, expected", [
    ("完美世界竞技平台", "game.dem", 0),
    ("Perfect World Arena", "game.dem", 0),
    ("5EPlay", "renamed.dem", 0),
    ("[5E] 比赛", "renamed.dem", 0),
    ("Counter-Strike 2", "g123-20261219102544321099887.dem", 0),
    ("Counter-Strike 2", "G161-n-20261219102544321099887.dem", 0),
    ("Counter-Strike 2", "5eplay_g123_20261219102544321099887_map.dem", 0),
    ("FACEIT", "g123-final.dem", 1),
    ("Valve", "match730_123.dem", 1),
    ("team5example", "5e-demo.dem", 1),
])
def test_arena_download_to_director(tmp_path, monkeypatch, server, filename, expected):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    setup_header(monkeypatch, server)
    pack = tmp_path / "比赛.zip"
    with zipfile.ZipFile(pack, "w") as z:
        z.writestr("map/" + filename, b"PBDEMS2\0" + bytes(32))
    library = scan_demos([], files=[pack], extract=True, selected=[pack])
    assert not library["issues"]
    path, = library["paths"]
    plan = Plan(path, "de_test", 64, Player("1", "Test"), [Segment(1, 100, 740, "round_end")])
    cfg = hlae.RecordSettings()
    job = hlae.build_job(plan, plan.segments, tmp_path / "raw", cfg)
    assert [c for c in job["setup"] if c.startswith("cl_demo_predict")] == [f"cl_demo_predict {expected}"]
    assert hlae.quality_key(cfg, demo=path).get("demo_predict", 1) == expected
    assert hlae.quality_key(cfg, match=plan).get("demo_predict", 1) == expected


def test_prediction_cache_and_donors_follow_demo_revision(tmp_path, monkeypatch):
    path = tmp_path / "match.dem"
    path.write_bytes(bytes(40))
    cfg = Config(output_dir=tmp_path / "out")
    plan = Plan(str(path), "de_test", 64, Player("1", "Test"), [Segment(1, 100, 740, "round_end")])
    job = pipeline.work_root(cfg) / "test"
    setup_header(monkeypatch, "Valve")
    hlae.prepare_quality_cache(job, cfg.record, demo=path)
    pipeline._write_json(job / "plan.json", plan.to_dict())
    assert pipeline.whole_match_job(cfg, path, "1") == job
    (job / "clips").mkdir()
    (job / "clips" / "clip_000.mp4").write_bytes(b"old")
    setup_header(monkeypatch, "完美世界")
    path.write_bytes(bytes(48))
    assert pipeline.whole_match_job(cfg, path, "1") is None
    hlae.prepare_quality_cache(job, cfg.record, demo=path)
    assert not (job / "clips").exists()
    assert next((job / "previous-quality").rglob("clip_000.mp4")).read_bytes() == b"old"
    assert pipeline.whole_match_job(cfg, path, "1") == job
    manual = replace(cfg.record, extra_setup="cl_demo_predict 1")
    assert not hlae.quality_matches(job, manual, demo=path)


def test_loader_handles_unicode_profile_and_game_paths(tmp_path, monkeypatch):
    source = tmp_path / "导播.js"
    source.write_text("中文", encoding="utf-8")
    monkeypatch.setattr(hlae.tempfile, "gettempdir", lambda: str(tmp_path / "用户"))
    hlae_exe = tmp_path / "工具" / "HLAE.exe"
    root = hlae_exe.parent / "resources" / "AfxHookSource2" / "snippets"
    root.mkdir(parents=True)
    with hlae._loader_script(source, tmp_path / "游戏", hlae_exe) as argument:
        assert argument.isascii() and not Path(argument).is_absolute()
        assert (root / argument).read_bytes() == source.read_bytes()
    assert not list(root.iterdir())
    with pytest.raises(RuntimeError, match="HLAE"):
        with hlae._loader_script(source, tmp_path / "游戏", tmp_path / "missing" / "HLAE.exe"):
            pytest.fail("must not start CS2 with an unsafe script path")
