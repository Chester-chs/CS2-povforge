"""Converting demos from older CS2 versions (demo_upgrade) without the real converter."""

import json
import os
from pathlib import Path

import pytest

from povforge import cli, demo, demo_upgrade, tools


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))


def _demo(tmp_path, name="old.dem", data=b"old demo bytes"):
    path = tmp_path / "demos" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _fake_converter(monkeypatch, patch=14030, calls=None):
    monkeypatch.setattr(demo_upgrade, "patch_number", lambda path: patch)
    exe = demo_upgrade.upgrader_exe()
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"exe")

    def run(exe_path, source, target, progress):
        if calls is not None:
            calls.append(source)
        target.write_bytes(b"converted " + source.read_bytes())
        return {"patch_from": "1.40.3.0", "patch_to": "1.41.5.5", "warnings": [], "converter": "test"}

    monkeypatch.setattr(demo_upgrade, "_run", run)


@pytest.mark.parametrize("route", ["gui", "reel", "trial", "plan", "cli"])
def test_converted_demos_still_read_events_from_original(tmp_path, monkeypatch, route):
    from types import SimpleNamespace
    from povforge import pipeline, reel_events, trial
    from povforge.config import Config
    from povforge.gui import server

    source = _demo(tmp_path)
    _fake_converter(monkeypatch)
    converted = demo_upgrade.upgrade(source)
    assert demo_upgrade.check_playable(source) == converted

    class ReachedParser(Exception):
        pass

    def check(path):
        assert Path(path) == source
        raise ReachedParser

    for module in (demo, pipeline, reel_events, trial):
        monkeypatch.setattr(module, "load_demo", check)
    cfg = Config(output_dir=tmp_path / "out")
    with pytest.raises(ReachedParser):
        if route == "gui":
            server.inspect_demo(str(source), tmp_path / "work")
        elif route == "reel":
            reel_events.load_sources(cfg, [SimpleNamespace(demo=str(source))])
        elif route == "trial":
            trial.run_match(cfg, source, "test", {1})
        elif route == "plan":
            pipeline.make_plan(cfg, source, "test")
        else:
            cli.main(["inspect", str(source)])


def test_patch_label_reads_header_digits():
    assert demo_upgrade.patch_label(14030) == "1.40.3.0"
    assert demo_upgrade.patch_label(14155) == "1.41.5.5"
    assert demo_upgrade.patch_label(None) == "?"


@pytest.mark.parametrize("patch, expected", [
    (14030, "needed"), (13948, "needed"), (14141, "needed"),
    (13900, "unsupported"), (14150, "unsupported"),
    (14155, ""), (14201, ""), (None, ""),
])
def test_state_by_patch(tmp_path, monkeypatch, patch, expected):
    monkeypatch.setattr(demo_upgrade, "patch_number", lambda path: patch)
    assert demo_upgrade.state(_demo(tmp_path)) == expected


def test_upgrade_keeps_original_and_prepare_demo_uses_the_copy(tmp_path, monkeypatch):
    src = _demo(tmp_path)
    calls = []
    _fake_converter(monkeypatch, calls=calls)
    out = demo_upgrade.upgrade(src)
    assert src.read_bytes() == b"old demo bytes"
    assert out.read_bytes() == b"converted old demo bytes"
    assert demo_upgrade.cache_dir() in out.parents        # never next to the user's demos
    assert sorted(p.name for p in src.parent.iterdir()) == ["old.dem"]
    meta = json.loads(out.with_name(out.name + ".source.json").read_text(encoding="utf-8"))
    assert meta["patch_from"] == "1.40.3.0"
    assert demo.prepare_demo(src) == out
    assert demo_upgrade.state(src) == ""
    assert demo_upgrade.check_playable(src) == out
    assert demo_upgrade.upgrade(src) == out and len(calls) == 1   # reused, not converted again


def test_changed_original_is_not_matched_to_old_copy(tmp_path, monkeypatch):
    src = _demo(tmp_path)
    _fake_converter(monkeypatch)
    demo_upgrade.upgrade(src)
    src.write_bytes(b"a different demo")
    os.utime(src, ns=(src.stat().st_atime_ns, src.stat().st_mtime_ns + 10_000_000))
    assert demo_upgrade.converted_copy(src) is None
    assert demo.prepare_demo(src) == src


def test_same_size_replacement_does_not_reuse_or_overwrite_old_conversion(tmp_path, monkeypatch):
    src = _demo(tmp_path, data=b"match A")
    _fake_converter(monkeypatch)
    old = demo_upgrade.upgrade(src)
    replacement = _demo(tmp_path, "new.dem", b"match B")
    os.utime(replacement, ns=(src.stat().st_atime_ns, src.stat().st_mtime_ns))
    replacement.replace(src)
    assert demo_upgrade.converted_copy(src) is None
    assert demo_upgrade.upgrade(src).read_bytes() == b"converted match B"
    assert old.read_bytes() == b"converted match A"


def test_first_legacy_conversion_hit_binds_source_and_keeps_old_path(tmp_path):
    src = _demo(tmp_path, data=b"match A")
    st = src.stat()
    legacy = {"path": str(src.resolve()), "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    out = demo_upgrade._copy_path(src, legacy)
    out.parent.mkdir(parents=True)
    out.write_bytes(b"converted match A")
    receipt = out.with_name(out.name + ".source.json")
    receipt.write_text(json.dumps({"source": legacy, "output": [out.stat().st_size, out.stat().st_mtime_ns],
                                  "patch_from": "1.40.3.0"}), encoding="utf-8")
    assert demo_upgrade.converted_copy(src) == out
    assert demo_upgrade.converted_copy(src) == out
    assert json.loads(receipt.read_text(encoding="utf-8"))["patch_from"] == "1.40.3.0"
    replacement = _demo(tmp_path, "new.dem", b"match B")
    os.utime(replacement, ns=(st.st_atime_ns, st.st_mtime_ns))
    replacement.replace(src)
    assert demo_upgrade.converted_copy(src) is None
    assert out.read_bytes() == b"converted match A"


def test_tampered_copy_is_ignored(tmp_path, monkeypatch):
    src = _demo(tmp_path)
    _fake_converter(monkeypatch)
    out = demo_upgrade.upgrade(src)
    out.write_bytes(b"truncated")
    assert demo_upgrade.converted_copy(src) is None


def test_check_playable_explains_what_to_do(tmp_path, monkeypatch):
    src = _demo(tmp_path)
    monkeypatch.setattr(demo_upgrade, "patch_number", lambda path: 14030)
    with pytest.raises(demo_upgrade.NeedsUpgrade, match="upgrade-demo"):
        demo_upgrade.check_playable(src)
    monkeypatch.setattr(demo_upgrade, "patch_number", lambda path: 13800)
    with pytest.raises(demo_upgrade.NeedsUpgrade, match="older than"):
        demo_upgrade.check_playable(src)
    monkeypatch.setattr(demo_upgrade, "patch_number", lambda path: 14201)
    assert demo_upgrade.check_playable(src) == src


def test_new_demo_is_not_converted(tmp_path, monkeypatch):
    src = _demo(tmp_path)
    _fake_converter(monkeypatch, patch=14201)
    with pytest.raises(RuntimeError, match="doesn't need converting"):
        demo_upgrade.upgrade(src)


def test_unreadable_header_counts_as_playable(tmp_path):
    src = _demo(tmp_path, data=b"not a demo")
    assert demo_upgrade.patch_number(src) is None
    assert demo_upgrade.state(src) == ""
    assert demo.prepare_demo(src) == src


def test_install_refuses_a_download_with_the_wrong_checksum(monkeypatch):
    monkeypatch.setattr(demo_upgrade.sys, "platform", "win32")
    monkeypatch.setattr(tools, "_download", lambda url, dest, what, progress: Path(dest).write_bytes(b"zip"))
    with pytest.raises(RuntimeError, match="checksum"):
        demo_upgrade.install_upgrader()
    assert not demo_upgrade.upgrader_exe().exists()
    assert not (tools.tools_dir() / "cs2-demo-upgrade.zip").exists()


def test_install_only_from_the_pinned_release(monkeypatch):
    tag, url, digest = demo_upgrade._release()
    assert tag == demo_upgrade.KNOWN_TAG and digest == demo_upgrade.KNOWN_SHA256
    assert url.startswith(demo_upgrade.SOURCE_URL + "/releases/download/")
    monkeypatch.setattr(demo_upgrade.sys, "platform", "win32")
    monkeypatch.setattr(demo_upgrade, "_release", lambda: ("v9", "https://example.invalid/x.zip", "0" * 64))
    with pytest.raises(RuntimeError, match="unexpected address"):
        demo_upgrade.install_upgrader()


def test_offline_install_says_so(monkeypatch):
    monkeypatch.setattr(demo_upgrade.sys, "platform", "win32")

    def offline(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(tools, "_download", offline)
    with pytest.raises(RuntimeError, match="could not be downloaded: no network"):
        demo_upgrade.install_upgrader()


def test_versions_between_converter_and_cs2_are_explained(tmp_path, monkeypatch):
    src = _demo(tmp_path)
    monkeypatch.setattr(demo_upgrade, "patch_number", lambda path: 14150)
    with pytest.raises(demo_upgrade.NeedsUpgrade, match="newer than the demo converter"):
        demo_upgrade.check_playable(src)


def test_removed_copy_is_explained(tmp_path):
    gone = demo_upgrade.cache_dir() / "abc" / "old.dem"
    with pytest.raises(demo_upgrade.NeedsUpgrade, match="was removed"):
        demo_upgrade.check_playable(gone)


def test_cli_upgrade_demo(tmp_path, monkeypatch, capsys):
    src = _demo(tmp_path)
    _fake_converter(monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["upgrade-demo", str(src)]) == 0
    assert "converted from CS2 1.40.3.0" in capsys.readouterr().out
    assert cli.main(["upgrade-demo", str(src)]) == 0
    assert "already converted" in capsys.readouterr().out
