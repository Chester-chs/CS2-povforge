"""Cache identity when a demo was refreshed without changing its timestamp."""
import json
import os
from types import SimpleNamespace

import pytest

from povforge.gui import server
from test_part_demos import part_demo  # noqa: F401


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    monkeypatch.setattr(server, "_inspect_cache", {})
    path = tmp_path / "current.dem"
    path.write_bytes(b"demo")
    return path


def replace_demo(path, data=b"next"):
    stamp = path.stat()
    updated = path.with_name("download.dem")
    updated.write_bytes(data)
    os.utime(updated, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    updated.replace(path)


@pytest.mark.parametrize("data", [b"next", b"much larger"])
def test_process_cache_distinguishes_replacements(part_demo, source, tmp_path, monkeypatch, data):  # noqa: F811
    from povforge import demo
    old = server.inspect_demo(str(source), tmp_path)
    assert old["map"] == "de_mirage"
    replace_demo(source, data)
    parse = demo.load_demo

    def new_match(*args):
        stats = parse(*args)
        stats.map_name = "de_inferno"
        return stats

    monkeypatch.setattr(demo, "load_demo", new_match)
    assert server.inspect_demo(str(source), tmp_path)["map"] == "de_inferno"


def test_do_not_remember_a_replaced_file_as_the_previous_map(part_demo, source, tmp_path, monkeypatch):  # noqa: F811
    from povforge import demo
    parse = demo.load_demo

    def changed(*args):
        result = parse(*args)
        replace_demo(source)
        return result

    monkeypatch.setattr(demo, "load_demo", changed)
    with pytest.raises(RuntimeError, match="changed"):
        server.inspect_demo(str(source), tmp_path)
    assert not server._known_demos() and not server._inspect_cache


def test_isolated_disk_result_is_bound_to_the_original_file(source, tmp_path, monkeypatch):
    def inspect(*args, **kwargs):
        return SimpleNamespace(returncode=0, stdout=json.dumps({"map": source.read_text()}), stderr="")

    monkeypatch.setattr(server.subprocess, "run", inspect)
    assert server.inspect_isolated(str(source), tmp_path) == {"map": "demo"}
    server._inspect_cache.clear()
    replace_demo(source)
    assert server.inspect_isolated(str(source), tmp_path) == {"map": "next"}


def test_reusing_legacy_summary_once_also_binds_the_file_revision(source, tmp_path, monkeypatch):
    summary = server._inspection_file(server._inspection_key(source))
    summary.parent.mkdir(parents=True)
    summary.write_text('{"map":"old"}', encoding="utf-8")
    calls = []

    def inspect(*args, **kwargs):
        calls.append("read")
        return SimpleNamespace(returncode=0, stdout='{"map":"new"}', stderr="")

    monkeypatch.setattr(server.subprocess, "run", inspect)
    assert server.inspect_isolated(str(source), tmp_path) == {"map": "old"}
    assert not calls
    server._inspect_cache.clear()
    replace_demo(source)
    assert server.inspect_isolated(str(source), tmp_path) == {"map": "new"}
    assert calls == ["read"]


def test_replacement_during_isolated_read_is_never_published(source, tmp_path, monkeypatch):
    def inspect(*args, **kwargs):
        replace_demo(source)
        return SimpleNamespace(returncode=0, stdout='{"map":"de_dust2"}', stderr="")

    monkeypatch.setattr(server.subprocess, "run", inspect)
    with pytest.raises(RuntimeError, match="changed"):
        server.inspect_isolated(str(source), tmp_path)
    assert not server._inspect_cache
    assert not list((server.app_dir() / "demo-info").glob("*.json"))
