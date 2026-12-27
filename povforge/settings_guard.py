"""Keep the player's CS2 settings exactly as they were.

Recording needs some console settings (no demo bar, player HUD, ...). CS2
saves console settings to the player's own config files when it closes, so
without care they would carry over into normal games. Before CS2 starts we
copy the settings; after CS2 has closed we restore and verify those originals.
We cannot tell game writes from a concurrent edit or a Steam Cloud sync. Keep
new files in place and save displaced versions in bounded local storage.

If recording is interrupted, the copy is kept with a "pending" mark, and the
next povforge command restores it first (``povforge restore-settings`` does
it on demand).

Files covered:
- Steam/userdata/<account>/730/local/cfg/*  (convars, key binds, video settings)
- Steam/userdata/<account>/730/remote/cfg/* (Steam Cloud copy, if any)
- <CS2>/game/csgo/cfg/*.vcfg
- <CS2>/game/csgo/cfg/povforge_job.cfg (including recovery after a forced stop)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
import tempfile
import time
from pathlib import Path

from .fsutil import atomic_write_text

_MAX_CONFLICTS = 1024
_MAX_CONFLICT_BYTES = 64 * 1024 * 1024
_JOB = "povforge_job.cfg"


def guard_dir() -> Path:
    base = os.environ.get("POVFORGE_STATE") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "povforge" / "cs2_settings_backup"


def _manifest() -> Path:
    return guard_dir() / "manifest.json"


def conflict_dir() -> Path:
    """Private state, separate from the pending snapshot and job output."""
    return guard_dir().with_name("cs2_settings_conflicts")


def _regular(path: Path) -> bool:
    """Missing is different from locked, a directory, or a redirected file."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError(f"Expected a regular file: {path}")
    return True


def _check_directory(folder: Path) -> None:
    # Do not write through a symlink or a junction swapped in since backup.
    if folder.resolve() != folder.absolute():
        raise OSError(f"Settings folder was redirected: {folder}")


def _digest(path: Path) -> str | None:
    if not _regular(path):
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _stage(folder: Path, source: Path | bytes) -> Path:
    """An exclusive, private file on the destination volume, ready to publish."""
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".povforge-", delete=False) as output:
        temporary = Path(output.name)
        try:
            if isinstance(source, bytes):
                output.write(source)
            else:
                with source.open("rb") as stream:
                    shutil.copyfileobj(stream, output)
            output.flush()
            os.fsync(output.fileno())
        except BaseException:
            output.close()
            temporary.unlink(missing_ok=True)
            raise
    return temporary


def _move_new(source: Path, target: Path) -> None:
    if os.name == "nt":
        source.rename(target)  # fails if target exists on Windows
    else:
        os.link(source, target)
        source.unlink()


def _publish(staged: Path, target: Path, expected: str | None) -> None:
    """Publish only into a vacant name, including when replacing a known version."""
    if expected is None:
        _move_new(staged, target)
        return
    if _digest(target) != expected:
        raise OSError(f"Settings changed during recovery: {target}")
    if not target.stat().st_mode & 0o222:
        raise PermissionError(f"Cannot replace read-only CS2 settings: {target}")
    # An editor can swap the target between the last check and replace(). Take
    # it aside first and verify the actual displaced bytes. They are already
    # backed up, archived, or an identified session file before this call.
    data = _read_manifest()
    token = secrets.token_hex(16)
    data.setdefault("swaps", {})[str(target.absolute())] = [token, expected]
    atomic_write_text(_manifest(), json.dumps(data, indent=2), sync=True)
    displaced = target.with_name(f".povforge-{token}.swap")
    _move_new(target, displaced)
    try:
        if _digest(displaced) != expected:
            raise OSError(f"Settings changed during recovery: {target}")
        _move_new(staged, target)
    except BaseException:
        try:
            _move_new(displaced, target)
        except FileExistsError as exc:
            raise OSError(f"Concurrent changes to {target}. Both files kept; check {displaced}.") from exc
        raise
    displaced.unlink()


def _resume_swap(data: dict, path: Path) -> None:
    """A hard stop can occur on either side of installing the new file."""
    swap = data.get("swaps", {}).get(str(path))
    if not swap:
        return
    token, expected = swap
    displaced = path.with_name(f".povforge-{token}.swap")
    current = _digest(displaced)
    if current is None:
        return
    if not _regular(path):
        _move_new(displaced, path)
    elif current == expected:
        displaced.unlink()  # already preserved before the first move
    else:
        raise OSError(f"Concurrent changes to {path}. Both files kept; check {displaced}.")


def _preserve(path: Path, digest: str) -> None:
    """Deduplicate by source and content; never evict a player's only copy."""
    folder = conflict_dir()
    _check_directory(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    source = hashlib.sha256(os.fsencode(path)).hexdigest()[:12]
    scope = "csgo"
    if len(path.parents) > 3 and path.parents[1].name in ("local", "remote"):
        scope = f"{path.parents[3].name}-{path.parents[1].name}"
    kept = folder / f"{scope}-{path.name[:48]}.{source}.{digest[:16]}.bak"
    if _digest(kept) == digest:
        return
    entries = list(folder.iterdir())
    if (len(entries) >= _MAX_CONFLICTS
            or sum(p.lstat().st_size for p in entries) + path.stat().st_size > _MAX_CONFLICT_BYTES):
        raise OSError(f"CS2 settings conflict storage is full. Move saved copies out of {folder} "
                      "and run: povforge restore-settings")
    staged = _stage(folder, path)
    try:
        if _digest(staged) != digest:
            raise OSError(f"Settings changed while preserving a copy: {path}")
        _publish(staged, kept, None)
    finally:
        staged.unlink(missing_ok=True)


def settings_folders(steam: Path | None, csgo: Path | None) -> list[tuple[Path, str]]:
    """(folder, file pattern) pairs holding CS2 settings."""
    out = []
    if steam is not None:
        for account in sorted((steam / "userdata").glob("*")):
            if account.name.isdecimal() and account.is_dir():
                out.extend((account / "730" / part / "cfg", "*") for part in ("local", "remote"))
    if csgo is not None and (csgo / "cfg").is_dir():
        out.append((csgo / "cfg", "*.vcfg"))
        out.append((csgo / "cfg", _JOB))
    return out


def _files(folders: list[tuple[Path, str]]) -> list[Path]:
    files = []
    for folder, pattern in folders:
        _check_directory(folder)
        if folder.exists():
            for path in folder.iterdir():
                if path.match(pattern) and not path.is_dir() and _regular(path):
                    files.append(path)
    return sorted(files)


def pending() -> bool:
    return _manifest().exists()


def original(path: Path) -> Path:
    """Where the player's own version of a settings file is right now: its copy while a
    recording has the game's files, otherwise the file itself."""
    if pending():
        try:
            for entry in _read_manifest()["files"]:
                copy = guard_dir() / "files" / entry["backup"]
                if Path(entry["path"]) == Path(path).absolute() and _regular(copy):
                    return copy
        except (RuntimeError, OSError):
            pass
    return Path(path)


def owned_by(pid: int) -> bool:
    """Only a matching recording child may force-close CS2 for this backup."""
    if type(pid) is not int or pid <= 0:
        return False
    try:
        data = json.loads(_manifest().read_text(encoding="utf-8"))
        return type(data.get("owner_pid")) is int and data["owner_pid"] == pid
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def backup(steam: Path | None, csgo: Path | None) -> int:
    """Copy all settings files away. Restores an unfinished earlier backup first,
    so a backup is never taken of already-changed settings."""
    if pending():
        restore()
        if pending():
            raise RuntimeError("Your CS2 settings from an earlier recording could not be restored yet "
                               "(is CS2 running?). Close CS2 and run: povforge restore-settings")
    folders = [(d.absolute(), pattern) for d, pattern in settings_folders(steam, csgo)]
    root = guard_dir() / "files"
    _check_directory(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    entries = []
    try:
        for path in _files(folders):
            copy = _stage(root, path)
            entry = {"path": str(path), "backup": copy.name}
            entries.append(entry)
            entry["sha256"] = _digest(copy)
            if entry["sha256"] != _digest(path):
                raise OSError(f"Settings changed during backup: {path}")
        data = {"time": time.time(), "owner_pid": os.getpid(),
                "folders": [[str(d), pat] for d, pat in folders], "files": entries}
        # The list is the "pending" mark: it appears complete or not at all.
        atomic_write_text(_manifest(), json.dumps(data, indent=2), sync=True)
    except BaseException:
        if not pending():
            for entry in entries:
                (root / entry["backup"]).unlink(missing_ok=True)
        raise
    return len(entries)


def _read_manifest() -> dict:
    """The backup list, checked before any game file is touched. A damaged list
    is reported and the copies stay where they are: nothing is guessed or deleted."""
    try:
        _check_directory(guard_dir() / "files")
        _regular(_manifest())
        data = json.loads(_manifest().read_text(encoding="utf-8"))
        ok = (isinstance(data, dict) and type(data.get("time")) in (int, float)
              and isinstance(data.get("files"), list) and isinstance(data.get("folders"), list)
              and all(isinstance(e, dict) and isinstance(e.get("path"), str) and isinstance(e.get("backup"), str)
                      and Path(e["backup"]).name == e["backup"] for e in data["files"])
              and all(isinstance(f, list) and len(f) == 2 and all(isinstance(s, str) for s in f)
                      for f in data["folders"]))
        if not ok:
            raise ValueError("unexpected content")
        folders = [(Path(d), pat) for d, pat in data["folders"]]
        paths, names = set(), set()
        for folder, pattern in folders:
            if (not folder.is_absolute() or ".." in folder.parts or folder.name.lower() != "cfg"
                    or pattern not in {"*", "*.vcfg", _JOB}):
                raise ValueError("invalid settings folder")
        for i, entry in enumerate(data["files"]):
            path, name = Path(entry["path"]), entry["backup"]
            # Legacy snapshots used an index and the original filename. Never
            # accept arbitrary filenames as targets for copy or cleanup.
            legacy = name == f"{i:04d}_{path.name}"
            if (path in paths or name in names or not any(path.parent == d and path.match(pat) for d, pat in folders)
                    or not legacy and not (re.fullmatch(r"\.povforge-[a-z0-9_]+", name)
                                           and re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256"))))):
                raise ValueError("invalid settings entry")
            paths.add(path)
            names.add(name)
        for key in ("job_sha256", "console_sha256", "saved_sha256"):
            if key in data and not re.fullmatch(r"[a-f0-9]{64}", str(data[key])):
                raise ValueError(f"invalid {key}")
        if "console_id" in data or "console_sha256" in data or "saved_sha256" in data:
            if (not re.fullmatch(r"[a-f0-9]{32}", str(data.get("console_id")))
                    or ("console_sha256" not in data and data.get("parking_console") is not True)):
                raise ValueError("invalid console backup")
        swaps = data.get("swaps", {})
        if not isinstance(swaps, dict) or not all(
            isinstance(s, list) and len(s) == 2 and re.fullmatch(r"[a-f0-9]{32}", str(s[0]))
            and re.fullmatch(r"[a-f0-9]{64}", str(s[1])) for s in swaps.values()
        ):
            raise ValueError("invalid interrupted settings replacement")
    except (OSError, ValueError) as e:
        raise RuntimeError(
            f"The list of your backed-up CS2 settings can't be read ({_manifest()}: {e}). "
            f"No game file was changed and nothing was deleted; the copies are still in {guard_dir() / 'files'}. "
            "Check your settings in CS2, then move that backup folder away to record again.") from e
    return data


def _job_path(data: dict) -> Path:
    folders = [Path(d) for d, pattern in data["folders"] if pattern == _JOB]
    if len(folders) != 1:
        raise RuntimeError("Missing or ambiguous CS2 recording folder.")
    _check_directory(folders[0])
    return folders[0] / _JOB


def install_job_cfg(path: Path, script: str) -> None:
    """Journal the exact, session-specific file before publishing it to CS2."""
    data = _read_manifest()
    if path.absolute() != _job_path(data) or data.get("owner_pid") != os.getpid() or "job_sha256" in data:
        raise RuntimeError("This recording does not own the CS2 settings backup.")
    expected = next((e["sha256"] for e in data["files"] if Path(e["path"]) == path.absolute()), None)
    content = f'mirv_script_load "{script}"\n// povforge {secrets.token_hex(16)}\n'.encode()
    data["job_sha256"] = hashlib.sha256(content).hexdigest()
    atomic_write_text(_manifest(), json.dumps(data, indent=2), sync=True)
    staged = _stage(path.parent, content)
    try:
        _publish(staged, path, expected)
    finally:
        staged.unlink(missing_ok=True)


def _remove_job_cfg(path: Path, expected: str) -> int:
    """A writer can race the initial digest. Re-check the file we actually moved."""
    parked = path.with_name(f".povforge-{expected[:32]}.cfg.tmp")
    if not _regular(parked):
        if _digest(path) != expected:
            return 0
        _publish(path, parked, None)
    if _digest(parked) != expected:
        _publish(parked, path, None)  # never clobber another late arrival
        return 0
    parked.unlink()
    return 1


def _console_paths(data: dict) -> tuple[Path, Path]:
    folder = _job_path(data).parent.parent
    return folder / "console.log", folder / f".povforge-{data['console_id']}.log"


def prepare_console_log() -> None:
    """Park an existing log beside itself, without copying it into a job."""
    data = _read_manifest()
    if data.get("owner_pid") != os.getpid() or "console_id" in data:
        raise RuntimeError("Cannot park the CS2 console log for this recording.")
    data["console_id"] = secrets.token_hex(16)
    live, parked = _console_paths(data)
    if not _regular(live):
        return
    # An open writer can append a last line before the rename. Journal the move
    # first, then take the digest of the actual file that left the live path.
    data["parking_console"] = True
    atomic_write_text(_manifest(), json.dumps(data, indent=2), sync=True)
    _publish(live, parked, None)
    original = _digest(parked)
    if original is None:
        raise OSError("The original CS2 console log is no longer parked.")
    del data["parking_console"]
    data["console_sha256"] = original
    atomic_write_text(_manifest(), json.dumps(data, indent=2), sync=True)


def save_console_log(destination: Path) -> None:
    """Save the recording's log after CS2 closes, before restoring the old log."""
    data = _read_manifest()
    if data.get("owner_pid") != os.getpid():
        raise RuntimeError("Cannot save a different recording's console log.")
    live = _job_path(data).parent.parent / "console.log"
    if not _regular(live):
        return
    if "console_sha256" in data and not _regular(_console_paths(data)[1]):
        raise OSError("The original CS2 console log is no longer parked.")
    staged = _stage(destination.parent, live)
    try:
        _publish(staged, destination, None)
    finally:
        staged.unlink(missing_ok=True)
    if "console_sha256" in data:
        # Only the exact archived bytes can be displaced without a conflict
        # copy. A crash before this mark leaves the new log protected too.
        digest = _digest(destination)
        if digest is None:
            raise OSError("The saved recording log disappeared during export.")
        data["saved_sha256"] = digest
        atomic_write_text(_manifest(), json.dumps(data, indent=2), sync=True)


def _restore_console(data: dict) -> None:
    live, parked = _console_paths(data)
    _resume_swap(data, live)
    current, previous = _digest(live), _digest(parked)
    # A pending move with no parked copy never displaced the live file.
    expected = data.get("console_sha256")
    if previous is None and current is not None and (expected is None or current == expected):
        return
    if previous is None or (expected is not None and previous != expected):
        raise OSError("The parked CS2 console log is missing or changed.")
    if current is not None and current != data.get("saved_sha256"):
        _preserve(live, current)
    _publish(parked, live, current)
    if _digest(live) != previous:
        raise OSError("The CS2 console log changed during recovery.")


def restore() -> int:
    """Restore only snapshotted paths. No directory scan or timestamp implies ownership."""
    if not pending():
        return 0
    data = _read_manifest()
    root = guard_dir() / "files"
    copies = {}
    for entry in data["files"]:
        path, copy = Path(entry["path"]), root / entry["backup"]
        digest = _digest(copy)
        if digest is None or digest != entry.get("sha256", digest):
            raise OSError(f"Missing or damaged CS2 settings backup: {copy}")
        copies[path] = (copy, digest)
    job = _job_path(data) if "job_sha256" in data else None
    changed = 0
    errors = []
    for path, (copy, digest) in copies.items():
        try:
            _check_directory(path.parent)
            _resume_swap(data, path)
            current = _digest(path)
            if current == digest:
                continue
            if current is not None and not (path == job and current == data["job_sha256"]):
                _preserve(path, current)
            path.parent.mkdir(parents=True, exist_ok=True)
            staged = _stage(path.parent, copy)
            try:
                if _digest(staged) != digest:
                    raise OSError(f"Damaged CS2 settings backup: {copy}")
                _publish(staged, path, current)
            finally:
                staged.unlink(missing_ok=True)
            changed += 1
        except OSError as exc:
            errors.append(exc)
    if job is not None and job not in copies:
        try:
            changed += _remove_job_cfg(job, data["job_sha256"])
        except OSError as exc:
            errors.append(exc)
    if "console_id" in data:
        _restore_console(data)
        # Another cfg may still be locked. Do not try to restore the log a
        # second time after the user has already started writing to it again.
        # _publish may have journaled new swaps, so read the current manifest.
        latest = _read_manifest()
        live, _ = _console_paths(latest)
        latest.get("swaps", {}).pop(str(live), None)
        for key in ("console_id", "console_sha256", "saved_sha256", "parking_console"):
            latest.pop(key, None)
        atomic_write_text(_manifest(), json.dumps(latest, indent=2), sync=True)
    if errors:
        raise errors[0]
    if any(_digest(path) != digest for path, (_, digest) in copies.items()):
        raise OSError("CS2 settings changed during recovery. Run: povforge restore-settings")
    _manifest().unlink()
    for copy, _ in copies.values():
        try:
            copy.unlink(missing_ok=True)
        except OSError:
            # The restored settings have passed verification and are live.
            logging.getLogger(__name__).warning("CS2 settings restored. An unused backup could not be removed.")
    return changed
