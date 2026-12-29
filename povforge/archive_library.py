"""Keep playable tournament demos by archive revision, shared by all library roots."""
from __future__ import annotations

import filecmp
import hashlib
import json
import os
import re
import tempfile
import threading
from collections import defaultdict
from functools import lru_cache
from itertools import count
from pathlib import Path
from typing import Iterable

from .fsutil import publish_new
from .match_archives import extract_match_archive
from .selfupdate import file_hash


_locks = [threading.Lock() for _ in range(32)]


def _signature(path: Path) -> tuple[int, ...]:
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


@lru_cache(maxsize=1024)
def _content_hash(path: Path, signature: tuple[int, ...]) -> str:
    digest = file_hash(path)
    if _signature(path) != signature:
        raise ValueError(f"File changed while reading: {path.name}")
    return digest


def _atomic_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(text.encode("utf-8"))
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _members(directory: Path) -> list[Path] | None:
    """An empty list is a valid, already scanned archive with no demos."""
    try:
        records = json.loads((directory / "members.json").read_text(encoding="utf-8"))
        if not isinstance(records, list):
            return None
        result = []
        for name, size, mtime in records:
            path = directory / name
            if path.suffix.lower() != ".dem" or not path.resolve().is_relative_to(directory):
                return None
            st = path.stat()
            if st.st_size != size or st.st_mtime_ns != mtime:
                return None
            result.append(path)
        return result
    except (OSError, ValueError, TypeError, RuntimeError):
        return None


def _repair_member(staged: Path, directory: Path, name: str) -> Path:
    """Restore a missing member in place without overwriting other footage."""
    original = directory / name
    for n in count():
        target = original if not n else directory / f"{original.parent.name}-{n}" / original.name
        if not target.resolve().is_relative_to(directory):
            raise ValueError("Invalid match archive cache path")
        if target.exists() or target.is_symlink():
            # Preserve an unchanged map's timestamp and any job based on it.
            if target.is_file() and filecmp.cmp(staged, target, shallow=False):
                return target
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        publish_new(staged, target)
        return target


def _unpack(source: Path, signature: tuple[int, ...], directory: Path) -> list[Path]:
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".unpacking-", dir=directory.parent) as temp:
        stage = Path(temp)
        files = extract_match_archive(source, stage)
        if _signature(source) != signature:
            raise ValueError(f"Archive changed while extracting: {source.name}")
        records = []
        for path in files:
            relative = path.relative_to(stage)
            st = path.stat()
            records.append([relative.as_posix(), st.st_size, st.st_mtime_ns])
        manifest = json.dumps(records, ensure_ascii=False)
        (stage / "members.json").write_text(manifest, encoding="utf-8")
        try:
            stage.rename(directory)  # No half-extracted package can appear in a refresh.
        except OSError:
            if not directory.is_dir():
                raise
            existing = _members(directory)
            if existing is not None:
                return existing  # Another PovForge instance published the same revision.
            for row in records:
                target = _repair_member(stage / row[0], directory, row[0])
                row[0] = target.relative_to(directory).as_posix()
                row[2] = target.stat().st_mtime_ns
            _atomic_text(directory / "members.json", json.dumps(records, ensure_ascii=False))
        return [directory / name for name, _, _ in records]


def archive_demos(source: Path, cache_root: Path, *, extract: bool) -> list[Path]:
    source = source.resolve(strict=True)
    cache_root = cache_root.resolve()
    signature = _signature(source)
    key = hashlib.sha256(json.dumps([os.path.normcase(str(source)), signature]).encode()).hexdigest()
    index = cache_root / "sources" / key
    try:
        digest = index.read_text(encoding="ascii")
    except (OSError, UnicodeError):
        digest = ""
    indexed = re.fullmatch("[0-9a-f]{64}", digest) is not None
    if not indexed:
        if not extract:
            return []
        digest = _content_hash(source, signature)
    directory = cache_root / "packs" / digest
    if not extract:
        return _members(directory) or []
    with _locks[int(digest[:2], 16) % len(_locks)]:
        members = _members(directory)
        if members is None:
            members = _unpack(source, signature, directory)
        if not indexed:
            _atomic_text(index, digest)
        return members


def canonical_demo_paths(paths: Iterable[Path], cache_root: Path) -> dict[Path, Path]:
    """Prefer a loose copy. Only read demo bytes when an extracted file has a size collision."""
    result = {p: p for p in paths}
    by_size = defaultdict(list)
    for path in result:
        try:
            signature = _signature(path)
        except OSError:
            continue
        if signature[2]:
            by_size[signature[2]].append((path, signature))
    cache_root = cache_root.resolve()
    for group in by_size.values():
        if len(group) < 2 or not any(path.is_relative_to(cache_root) for path, _ in group):
            continue
        by_content = defaultdict(list)
        # A stable path makes an imported selection and a later folder scan agree.
        for path, signature in sorted(group, key=lambda row: (row[0].is_relative_to(cache_root), row[0])):
            try:
                digest = _content_hash(path, signature)
            except (OSError, ValueError):
                continue
            by_content[digest].append(path)
        for copies in by_content.values():
            if any(path.is_relative_to(cache_root) for path in copies):
                for path in copies:
                    result[path] = copies[0]
    return result
