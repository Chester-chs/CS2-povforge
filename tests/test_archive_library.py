from concurrent.futures import ThreadPoolExecutor
from shutil import copyfile
import zipfile

import pytest

from povforge import archive_library as library


def test_pack_repair_preserves_unaffected_and_replaced_maps(tmp_path):
    cache, source = tmp_path / "cache", tmp_path / "series.zip"
    originals = [b"PBDEMS2\0" + bytes([i]) for i in range(3)]
    with zipfile.ZipFile(source, "w") as pack:
        for i, data in enumerate(originals):
            pack.writestr(f"stage-{i}/same.dem", data)
    first, second, third = library.archive_demos(source, cache, extract=True)
    before = first.stat()
    second.unlink()
    third.write_bytes(b"separate replacement")
    recovered = library.archive_demos(source, cache, extract=True)
    assert [p.read_bytes() for p in recovered] == originals
    assert recovered[:2] == [first, second]
    assert first.stat().st_ino == before.st_ino and first.stat().st_mtime_ns == before.st_mtime_ns
    assert third.read_bytes() == b"separate replacement"
    assert recovered[2] != third and recovered[2].name == third.name
    assert library.archive_demos(source, cache, extract=False) == recovered


def test_cold_refresh_cached_read_and_identical_archive_in_second_folder(tmp_path, monkeypatch):
    source = tmp_path / "series.rar"
    source.write_bytes(b"first")
    copy = tmp_path / "another name.rar"
    copyfile(source, copy)
    cache = tmp_path / "cache"
    calls = []

    def unpack(archive, directory):
        calls.append(archive)
        dest = directory / "map.dem"
        dest.write_bytes(archive.read_bytes())
        return [dest]

    monkeypatch.setattr(library, "extract_match_archive", unpack)
    assert library.archive_demos(source, cache, extract=False) == []
    assert not cache.exists()
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda p: library.archive_demos(p, cache, extract=True), [source, copy]))
    assert len(calls) == 1
    assert rows[0] == rows[1]
    member, = rows[0]
    assert member.read_bytes() == b"first"
    assert library.archive_demos(copy, cache, extract=False) == [member]
    assert library.archive_demos(source, cache, extract=True) == [member]
    member.unlink()
    assert library.archive_demos(source, cache, extract=False) == []
    assert library.archive_demos(source, cache, extract=True) == [member]
    assert member.read_bytes() == b"first"
    source.write_bytes(b"new revision")
    assert library.archive_demos(source, cache, extract=False) == []
    updated, = library.archive_demos(source, cache, extract=True)
    assert updated != member and updated.read_bytes() == b"new revision"
    assert member.read_bytes() == b"first"  # An existing draft can still use its original map.


def test_failed_extraction_can_retry_and_non_match_archive_is_remembered(tmp_path, monkeypatch):
    archive = tmp_path / "downloads.zip"
    archive.write_bytes(b"archive")
    cache = tmp_path / "cache"
    calls = []

    def unpack(path, stage):
        calls.append(path)
        if len(calls) == 1:
            (stage / "incomplete.dem").write_bytes(b"part")
            raise ValueError("unfinished download")
        return []

    monkeypatch.setattr(library, "extract_match_archive", unpack)
    with pytest.raises(ValueError, match="unfinished download"):
        library.archive_demos(archive, cache, extract=True)
    assert not list(cache.rglob("*.dem"))
    assert library.archive_demos(archive, cache, extract=True) == []
    assert library.archive_demos(archive, cache, extract=True) == []
    assert len(calls) == 2


def test_dedup_prefers_actual_loose_demo_and_keeps_distinct_maps(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    a, b, c = (cache / name for name in ("m1.dem", "m2.dem", "m3.dem"))
    loose, second_loose = tmp_path / "renamed.dem", tmp_path / "second.dem"
    for path, contents in [(a, b"same"), (b, b"same"), (c, b"diff"), (loose, b"same"), (second_loose, b"else")]:
        path.write_bytes(contents)
    result = library.canonical_demo_paths([a, c, b, loose, second_loose], cache)
    assert result == {a: loose, b: loose, c: c, loose: loose, second_loose: second_loose}
