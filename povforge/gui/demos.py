"""Finding demos: the folders and match archives the library shows, and what is known about each."""

from __future__ import annotations

import json
import os
import re
import stat
from itertools import chain
from pathlib import Path

from ..fsutil import atomic_write_text
from .prefs import WORK_DIR_NAME, app_dir


DEMO_SUFFIXES = (".dem", ".dem.zst", ".dem.gz", ".dem.bz2")
MATCH_PACK_SUFFIXES = (".rar", ".zip")


def is_demo(p: Path) -> bool:
    return p.is_file() and p.name.lower().endswith(DEMO_SUFFIXES)


def demo_source(path: Path) -> Path:
    """Use the archive for a verified adjacent extraction of that exact revision."""
    if path.suffix.lower() == ".dem":
        from ..demo_upgrade import is_unpacked_copy
        for suffix in (".zst", ".gz", ".bz2"):
            archive = path.with_name(path.name + suffix)
            if is_unpacked_copy(path, archive):
                return archive
    return path


def _folder_demos(folders: list[str], pack_cache: Path):
    """Follow explicitly selected roots, then skip nested directory links and caches."""
    pending = []
    for folder in folders:
        try:
            pending.append(Path(folder).expanduser().resolve(strict=True))
        except (OSError, RuntimeError):  # Missing root, inaccessible target or link cycle.
            continue
    visited = set()
    while pending:
        directory = pending.pop()
        if (directory in visited or directory == pack_cache or pack_cache in directory.parents
                or directory.name.casefold() in {'.povforge-demos', WORK_DIR_NAME}):
            continue
        visited.add(directory)
        try:
            info = directory.lstat()
            if (stat.S_ISLNK(info.st_mode)
                    or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
                        elif entry.name.lower().endswith(DEMO_SUFFIXES + MATCH_PACK_SUFFIXES):
                            yield Path(entry.path)
                    except OSError:  # An entry may move or become inaccessible during a refresh.
                        continue
        except OSError:
            continue


def find_demos(folders: list[str], limit: int | None = None, *, files=()) -> list[dict]:
    return scan_demos(folders, limit, files=files)["demos"]


def _library_demo_aliases(paths, cache: Path) -> dict[Path, Path]:
    paths = dict.fromkeys(paths)
    if not any(p.is_relative_to(cache) for p in paths):
        # Only extracted pack members can be merged with other paths. Avoid
        # statting every loose demo just to build an unused size index.
        return {path: path for path in paths}
    from ..archive_library import canonical_demo_paths
    from ..demo_upgrade import is_unpacked_copy
    original_archives = {}
    for source in paths:
        if source.suffix.lower() != ".dem":
            raw = source.with_suffix("")
            if is_unpacked_copy(raw, source):
                original_archives[raw] = source
    # Compare verified raw bytes with pack members, but keep using the original
    # compressed demo as the selectable path, including for already-open drafts.
    aliases = canonical_demo_paths(chain(paths, original_archives), cache)
    for raw, source in original_archives.items():
        aliases[source] = aliases[raw]
    return {p: original_archives.get(canonical, canonical) for p, canonical in aliases.items()}


_MAP_NUMBER = re.compile(
    r"(?<![a-z0-9])(?:map|m)[ _.\-]*0?([1-9])(?![a-z0-9])"
    r"|(?:地图|图)\s*0?([1-9一二三四五六七八九])(?![\d十])"
    r"|第\s*0?([1-9一二三四五六七八九])\s*(?:张)?(?:地图|图)", re.IGNORECASE)
_PACK_NUMBER = re.compile(r"^0?([1-9])(?=[ _.\-)]|$)")


def _map_in_series(name: str, *, packed: bool = False) -> tuple[str, int | None]:
    stem = name.casefold().rsplit(".dem", 1)[0]
    marker = _MAP_NUMBER.search(stem)
    if marker is None and packed:
        marker = _PACK_NUMBER.match(stem)
    if marker is None:
        return "", None
    digit = next(group for group in marker.groups() if group)
    number = int(digit) if digit.isascii() else "一二三四五六七八九".index(digit) + 1
    return stem[:marker.start()].rstrip(" ._-"), number


def scan_demos(folders: list[str], limit: int | None = None, *, files=(), extract=False, selected=()) -> dict:
    cache = (app_dir() / "match-archives").resolve()
    imports = dict.fromkeys(Path(p) for p in files)
    sources = dict.fromkeys(chain(imports, _folder_demos(folders, cache)))
    # A scanned folder already tells us which demos have compressed siblings.
    # An explicitly opened file may be outside the watched folders.
    adjacent = {p.with_suffix("") for p in sources if p.suffix.lower() in (".gz", ".bz2", ".zst")}
    members = {}
    issues = []
    for source in sources:
        try:
            if source.suffix.lower() in MATCH_PACK_SUFFIXES:
                if source.is_file():
                    from ..archive_library import archive_demos
                    members[source] = archive_demos(source, cache, extract=extract)
            elif is_demo(source):
                original = demo_source(source) if source in imports or source in adjacent else source
                members[source] = [original.resolve()]
        except (ValueError, OSError) as exc:
            if source.suffix.lower() in MATCH_PACK_SUFFIXES:
                issues.append({"archive": source.name, "error": str(exc)})
    aliases = _library_demo_aliases(chain.from_iterable(members.values()), cache)
    alternate_paths = {}
    for member, canonical in aliases.items():
        if member != canonical:
            alternate_paths.setdefault(canonical, []).append(str(member))

    def paths_from(sources):
        return list(dict.fromkeys(aliases[p] for source in sources for p in members.get(source, ())))

    pack_names = {}
    pack_order = {}
    for source in sorted(p for p in members if p.suffix.lower() in MATCH_PACK_SUFFIXES):
        for position, member in enumerate(members[source]):
            canonical = aliases[member]
            pack_names.setdefault(canonical, set()).add(source.name)
            # Keep the original member's map number even when a renamed loose copy
            # becomes the selectable path. Multiple archives can reference that copy.
            _, number = _map_in_series(member.name, packed=True)
            if canonical not in pack_order or (pack_order[canonical][1] is None and number is not None):
                pack_order[canonical] = (source, number, position)

    known = _known_demos()
    series_order = {}
    out = []
    for p in dict.fromkeys(aliases.values()):
        try:
            st = p.stat()
            cached = _inspection_file(_inspection_key(p)).is_file()
        except OSError:  # A download may move or disappear during a refresh.
            continue
        row = {"path": str(p), "name": p.name, "size": st.st_size, "mtime": st.st_mtime,
               "cached": cached, "faceit": bool(re.search(r"1-[0-9a-f]{8}-", p.name, re.I))}
        if p in pack_order:
            row["archives"] = sorted(pack_names[p])
            group, number, position = pack_order[p]
        else:
            prefix, number = _map_in_series(p.name)
            group = (p.parent, prefix) if number is not None else p
            position = 0
        if number is not None:
            row["map_number"] = number
        series_order[row["path"]] = (group, number or 10, position)
        if p in alternate_paths:
            row["aliases"] = sorted(alternate_paths[p])
        k = known.get(row["path"])
        if k and (k.get("revision") == _revision(st) or ("revision" not in k and cached)):
            row["map"], row["score"] = k.get("map", ""), k.get("score", "")
        elif k and "revision" in k:
            row["cached"] = False
        out.append(row)
    out.sort(key=lambda d: (-d["mtime"], d["path"]))
    # The newest map establishes its series' position in the library. The pack's
    # own entry order breaks ties, including among unnumbered bonus recordings.
    groups = {}
    for row in out:
        groups.setdefault(series_order[row["path"]][0], []).append(row)
    out = []
    for group in groups.values():
        out.extend(sorted(group, key=lambda row: series_order[row["path"]][1:]))
    picked = set(paths_from(selected))
    picked_paths = [row["path"] for row in out if Path(row["path"]) in picked]
    if limit is not None:
        imported = set(paths_from(imports))
        out = [row for index, row in enumerate(out) if index < limit or Path(row["path"]) in imported]
    return {"demos": out, "issues": issues, "paths": picked_paths}


def _known_demos() -> dict:
    f = app_dir() / "demos.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return {path: row for path, row in data.items() if isinstance(row, dict)}
    except (OSError, ValueError, RecursionError):
        return {}


def _revision(st: os.stat_result) -> list[int]:
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def _demo_revision(src: Path) -> list[int]:
    return _revision(src.stat())


def _remember_demo(path: str, map_pretty: str, score: str, *, revision: list[int] | None = None) -> None:
    known = _known_demos()
    known[path] = {"map": map_pretty, "score": score}
    try:
        known[path]["revision"] = _demo_revision(Path(path)) if revision is None else revision
    except OSError:
        pass
    try:
        atomic_write_text(app_dir() / "demos.json", json.dumps(known, ensure_ascii=False))
    except (OSError, UnicodeError):
        pass  # The library's labels are optional. The match itself was parsed successfully.


INSPECT_VERSION = 6       # v6 keeps players missing from the player table and rounds before
                          # a final restart (v5 found no rounds for them); v5 read teams
                          # when a player disconnected (v4 lost all duels)


def _inspection_key(src: Path) -> str:
    st = src.stat()
    # Keep the existing disk key so an app update does not discard valid results.
    return f"{src.resolve()}|{st.st_mtime}|{st.st_size}|v{INSPECT_VERSION}"


def _inspection_file(key: str) -> Path:
    import hashlib
    return app_dir() / "demo-info" / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")
