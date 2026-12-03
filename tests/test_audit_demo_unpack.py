import gzip
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from povforge.demo import prepare_demo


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
