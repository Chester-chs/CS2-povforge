import gzip
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from povforge.demo import prepare_demo


def test_replacement_with_original_timestamp_and_size_is_not_the_same_archive(tmp_path):
    archive = tmp_path / "match.dem.gz"
    archive.write_bytes(gzip.compress(b"game 1", mtime=0))
    original = archive.stat()
    first = prepare_demo(archive)
    other = tmp_path / "other.dem.gz"
    other.write_bytes(gzip.compress(b"game 2", mtime=0))
    assert other.stat().st_size == original.st_size
    os.utime(other, ns=(original.st_atime_ns, original.st_mtime_ns))
    other.replace(archive)
    second = prepare_demo(archive)
    assert second.read_bytes() == b"game 2"
    assert first.read_bytes() == b"game 1"


def test_first_legacy_extraction_hit_binds_the_original_archive(tmp_path):
    archive = tmp_path / "match.dem.gz"
    archive.write_bytes(gzip.compress(b"game 1", mtime=0))
    first = prepare_demo(archive)
    receipt = first.with_name(first.name + ".source.json")
    legacy = json.loads(receipt.read_text(encoding="utf-8"))
    del legacy["source"]["file_id"]
    receipt.write_text(json.dumps(legacy), encoding="utf-8")
    assert prepare_demo(archive) == first
    assert prepare_demo(archive) == first
    replacement = tmp_path / "other.dem.gz"
    replacement.write_bytes(gzip.compress(b"game 2", mtime=0))
    assert replacement.stat().st_size == archive.stat().st_size
    os.utime(replacement, ns=(archive.stat().st_atime_ns, archive.stat().st_mtime_ns))
    replacement.replace(archive)
    assert prepare_demo(archive).read_bytes() == b"game 2"
    assert first.read_bytes() == b"game 1"


@pytest.mark.parametrize("missing", [1, 5])
def test_partial_zstd_frame_never_publishes_an_extracted_demo(tmp_path, missing):
    import zstandard
    archive = tmp_path / "match.dem.zst"
    pack = zstandard.ZstdCompressor(write_checksum=True).compress
    archive.write_bytes(pack(b"frame one") + pack(b"frame two" * 65536)[:-missing])
    with pytest.raises(RuntimeError, match="incomplete"):
        prepare_demo(archive, tmp_path / "work")
    assert not list(tmp_path.rglob("*.dem"))


def test_simultaneous_readers_share_one_complete_extraction(tmp_path):
    archive = tmp_path / "match.dem.gz"
    archive.write_bytes(gzip.compress(b"match data" * 10000))
    work = tmp_path / "work"
    with ThreadPoolExecutor(max_workers=3) as readers:
        copies = list(readers.map(lambda _: prepare_demo(archive, work), range(3)))
    assert len(set(copies)) == 1
    assert copies[0].read_bytes() == b"match data" * 10000
    assert list(work.iterdir()) == [copies[0].parent]


def test_replaced_compressed_demo_is_unpacked_again(tmp_path):
    archive = tmp_path / "match.dem.gz"
    archive.write_bytes(gzip.compress(b"first demo"))
    out = prepare_demo(archive)
    archive.write_bytes(gzip.compress(b"replacement match with different data"))
    replacement = prepare_demo(archive)
    assert replacement.read_bytes() == b"replacement match with different data"
    assert out.read_bytes() == b"first demo"
    before = replacement.stat().st_mtime_ns
    assert prepare_demo(archive) == replacement
    assert replacement.stat().st_mtime_ns == before


def test_same_named_archives_do_not_share_unpacked_fallback(tmp_path, monkeypatch):
    archives = []
    for name in ("one", "two"):
        directory = tmp_path / name
        directory.mkdir()
        archive = directory / "match.dem.gz"
        archive.write_bytes(gzip.compress(name.encode()))
        archives.append(archive)
    mkdir = Path.mkdir

    def read_only(directory, *args, **kwargs):
        if directory in [a.parent for a in archives]:
            raise PermissionError("read-only source folder")
        return mkdir(directory, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", read_only)
    work = tmp_path / "work"
    assert prepare_demo(archives[0], work).read_bytes() == b"one"
    assert prepare_demo(archives[1], work).read_bytes() == b"two"
