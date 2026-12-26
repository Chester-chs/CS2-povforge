"""CLI dispatch and archive selection only. No playback, web access or CS2."""
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from povforge import archive_library, cli, pipeline, reel, tools, trial
from povforge.config import Config


LINK = "https://www.bilibili.com/video/BV1234567890/"


@pytest.mark.parametrize("source", [None, "", "   ", "C:/Videos/解说.mp4", LINK + "?p=3"])
def test_reel_only_forwards_nonempty_commentary(tmp_path, monkeypatch, source):
    spec = tmp_path / "spec.json"
    data = {"items": [{"demo": "test.dem", "steamid": "a", "round": 3}]}
    if source is not None:
        data["commentary"] = source
    spec.write_text(json.dumps(data), encoding="utf-8")
    full, sample = Mock(), Mock()
    monkeypatch.setattr(reel, "run", full)
    monkeypatch.setattr(trial, "run_reel", sample)
    args = cli.build_parser().parse_args(["reel", str(spec), "--placeholder"])
    args.func(args, Config())
    assert full.call_args.kwargs["placeholder"]
    args.trial = True
    if source and source.strip():
        assert full.call_args.kwargs["commentary"] == source
        assert full.call_args.kwargs["commentary_subtitles"] == "auto"
        with pytest.raises(ValueError, match="--trial"):
            args.func(args, Config())
        sample.assert_not_called()
    else:
        assert "commentary" not in full.call_args.kwargs
        assert "commentary_subtitles" not in full.call_args.kwargs
        args.func(args, Config())
        sample.assert_called_once()


@pytest.fixture
def calls(tmp_path, monkeypatch):
    seen = []

    def analyze(cfg, demo, source, *, player, rounds, log):
        seen.append((demo, source, player, rounds))
        log("Analyzing")
        return {"index": len(seen), "highlights": [{"time": 10.25, "evidence": "比分"}]}

    monkeypatch.setitem(sys.modules, "povforge.commentary.service", SimpleNamespace(analyze=analyze))
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    monkeypatch.setattr(cli, "load_config", lambda _: Config())
    monkeypatch.setattr(tools, "find_ffmpeg", lambda _: None)
    monkeypatch.setattr(cli, "_restore_leftover_settings", lambda: pytest.fail("read-only command"))
    return seen


def pack(tmp_path, names=("game-m3-inferno.dem", "game-m1-mirage.dem", "game-m2-anubis.dem")):
    archive = tmp_path / "match.zip"
    with ZipFile(archive, "w") as z:
        for name in names:
            z.writestr(name, b"PBDEMS2\x00test")
    return str(archive)


def test_archive_in_series_order_with_clean_json(tmp_path, calls, capsys):
    assert cli.main(["match-commentary", pack(tmp_path), LINK + "?share_source=test",
                     "--player", "NiKo", "--rounds", "1,4-7"]) == 0
    assert [d.name for d, *_ in calls] == ["game-m1-mirage.dem", "game-m2-anubis.dem", "game-m3-inferno.dem"]
    for demo, source, player, rounds in calls:
        assert demo.is_relative_to(tmp_path / "povforge" / "match-archives")
        assert (source, player, rounds) == (LINK, "NiKo", {1, 4, 5, 6, 7})
    output = capsys.readouterr()
    assert output.err.splitlines() == ["Analyzing"] * 3
    assert [m["index"] for m in json.loads(output.out)["maps"]] == [1, 2, 3]
    assert LINK not in output.out and str(tmp_path) not in output.out


@pytest.mark.parametrize("flags, expected", [([], 2), (["--map", "3"], 3)])
def test_explicit_video_part_or_map_selects_one_demo(tmp_path, calls, capsys, flags, expected):
    out = tmp_path / "report.json"
    args = ["match-commentary", pack(tmp_path), LINK + "?p=2", *flags, "--out", str(out)]
    assert cli.main(args) == 0
    assert len(calls) == 1 and f"-m{expected}-" in calls[0][0].name
    assert calls[0][1:] == (LINK + "?p=2", None, None)
    assert not capsys.readouterr().out
    original = out.read_bytes()
    assert json.loads(original) == {"index": 1, "highlights": [{"time": 10.25, "evidence": "比分"}]}
    assert cli.main(args) == 1
    assert len(calls) == 1 and out.read_bytes() == original


def test_local_video_with_archive_needs_explicit_map(tmp_path, calls, capsys):
    video = tmp_path / "vod.mkv"
    video.touch()
    args = ["match-commentary", pack(tmp_path), str(video)]
    assert cli.main(args) == 1
    assert "--map" in capsys.readouterr().err and not calls
    assert cli.main([*args, "--map", "3"]) == 0
    assert calls[0][0].name == "game-m3-inferno.dem"
    assert calls[0][1] == str(video.resolve())


@pytest.mark.parametrize("names", [[], ["a.dem", "b.dem"], ["a-m1.dem", "b-m1.dem"]])
def test_ambiguous_archives_are_not_guessed(tmp_path, calls, names):
    assert cli.main(["match-commentary", pack(tmp_path, names), LINK]) == 1
    assert not calls


@pytest.mark.parametrize("ext", [".dem", ".dem.gz", ".rar"])
def test_single_map_and_rar_dispatch(tmp_path, monkeypatch, calls, ext):
    path = tmp_path / ("test" + ext)
    path.touch()
    unpack = Mock(return_value=[tmp_path / "game-m1.dem"])
    monkeypatch.setattr(archive_library, "archive_demos", unpack)
    assert cli.main(["match-commentary", str(path), LINK]) == 0
    if ext == ".rar":
        unpack.assert_called_once_with(path, tmp_path / "povforge" / "match-archives", extract=True)
        assert calls[0][0].name == "game-m1.dem"
    else:
        unpack.assert_not_called()
        assert calls[0][0] == path


@pytest.mark.parametrize("bad", ["0", "5-2", "1-999999999999", "1,-2", "4,,7", "2," * 3000])
def test_bad_rounds_never_expand(tmp_path, monkeypatch, calls, bad):
    monkeypatch.setattr(pipeline, "parse_rounds", lambda _: pytest.fail("range must be checked first"))
    assert cli.main(["match-commentary", pack(tmp_path), LINK, "--rounds", bad]) == 1
    assert not calls
