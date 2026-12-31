"""Convert demos from older CS2 versions so today's CS2 can play them.

CS2's animation update (1.41.5.5) changed the demo format: CS2 can no longer
play demos recorded before it ("Error processing network message
CSVCMsg_ServerInfo"). cs2-demo-upgrade
(https://github.com/ChetdeJong/cs2-demo-upgrade, GPL-3.0-or-later) rewrites
demos from 1.39.4.8 to 1.41.4.1 into the 1.41.5.5 format.

It is used as a separate program: downloaded from its official GitHub release
(checked against the release's SHA-256) only when the user converts a demo,
never bundled with POVForge, and no code of it is copied here. The converted
copy is kept in a cache folder, never next to the user's demos, and the
original is left untouched. Analysis reads the original events and HLAE
plays the verified converted copy. Tick numbers stay the same.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import tools
from .fsutil import atomic_write_text

SOURCE_URL = "https://github.com/ChetdeJong/cs2-demo-upgrade"
KNOWN_TAG = "v1.0.2"
KNOWN_SHA256 = "abd244992ea1d7512c2f337659980b4d059e20f2aa418a62e16e390442497eba"
EXE_NAME = "cs2-demo-upgrade.exe"

# CS2 demo headers give the game patch as digits, e.g. "14030" for 1.40.3.0.
FIRST_PLAYABLE = 14155            # 1.41.5.5: today's CS2 plays this and later
UPGRADABLE = range(13948, 14142)  # 1.39.4.8 .. 1.41.4.1: what the converter reads

UPGRADE_TIMEOUT = 1800            # seconds; a full match converts in well under a minute


class NeedsUpgrade(RuntimeError):
    """The demo must be converted before CS2 can play it."""


def _state_dir() -> Path:
    base = os.environ.get("POVFORGE_STATE") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "povforge"


def upgrader_exe() -> Path:
    return tools.tools_dir() / "cs2-demo-upgrade" / EXE_NAME


def cache_dir() -> Path:
    return _state_dir() / "upgraded-demos"


# --- which demos need it ----------------------------------------------------------

def patch_number(path: str | Path) -> int | None:
    """The CS2 patch a demo was recorded with (14030 = 1.40.3.0), or None if unknown."""
    from .demo import demo_patch_version
    try:
        value = demo_patch_version(Path(path))
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:       # demoparser2 panics (pyo3 PanicException) on damaged files
        return None
    try:
        return int(str(value).strip()) if value not in (None, "") else None
    except ValueError:
        return None


def patch_label(number: int | None) -> str:
    """14030 -> '1.40.3.0' (the header's digits are major, two-digit minor, build, patch)."""
    text = str(number or "")
    if len(text) != 5 or not text.isdigit():
        return text or "?"
    return f"{text[0]}.{text[1:3]}.{text[3]}.{text[4]}"


def state(path: str | Path) -> str:
    """'' playable as it is (or already converted), 'needed' convertible, 'unsupported' too old."""
    path = Path(path)
    if converted_copy(path) is not None:
        return ""
    number = patch_number(path)
    if number is None or number >= FIRST_PLAYABLE:
        return ""
    return "needed" if number in UPGRADABLE else "unsupported"


# --- the converted copy -------------------------------------------------------------

def _signature(path: Path) -> dict:
    stat = path.stat()
    return {"path": str(path.resolve()), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
            "file_id": [stat.st_dev, stat.st_ino]}


def _copy_path(source: Path, signature: dict) -> Path:
    key = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:24]
    return cache_dir() / key / source.name


def matches_demo_copy(out: Path, source: dict) -> bool:
    """Check a conversion or extraction without changing its path or timestamps."""
    try:
        receipt = out.with_name(out.name + ".source.json")
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        stat = out.stat()
        if not stat.st_size or saved["output"] != [stat.st_size, stat.st_mtime_ns]:
            return False
        if saved["source"] == source:
            return True
        legacy = {key: value for key, value in source.items() if key != "file_id"}
        if saved["source"] != legacy or receipt.is_symlink():
            return False
        # Only the first lookup may rely on the old size and timestamp.
        # Pin the current file identity before returning the existing copy.
        atomic_write_text(receipt, json.dumps({**saved, "source": source}))
        return True
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return False


def is_unpacked_copy(raw: Path, archive: Path) -> bool:
    """Only hide an adjacent raw demo when its provenance matches both files."""
    try:
        return matches_demo_copy(raw, _signature(archive))
    except OSError:
        return False


def converted_copy(path: str | Path) -> Path | None:
    """The finished conversion of exactly this file (same size and time), if any."""
    path = Path(path)
    try:
        current = _signature(path)
        # Existing converted demos use the old path/size/time identity.
        legacy = {k: v for k, v in current.items() if k != "file_id"}
        for signature in (current, legacy):
            out = _copy_path(path, signature)
            if matches_demo_copy(out, current):
                return out
        return None
    except OSError:
        return None


def playable(path: str | Path) -> Path:
    """The converted copy when there is one, otherwise the demo itself."""
    return converted_copy(path) or Path(path)


def check_playable(path: str | Path) -> Path:
    """The demo CS2 should load; raises NeedsUpgrade with what to do when it can't play it."""
    path = Path(path)
    if not path.exists() and cache_dir() in path.parents:
        # A job planned from a converted copy that has since been cleaned away.
        raise NeedsUpgrade(
            f"The converted copy {path.name} was removed. Open the original demo and convert it again. "
            f"转换后的副本已被删除，请重新打开原 demo 再转换一次。")
    copy = converted_copy(path)
    if copy is not None:
        return copy
    number = patch_number(path)
    if number is None or number >= FIRST_PLAYABLE:
        return path
    version = patch_label(number)
    if number in UPGRADABLE:
        raise NeedsUpgrade(
            f"{path.name} was recorded with CS2 {version}; today's CS2 can't play it. Convert it first "
            f"(in the app: Convert demo; or run: povforge upgrade-demo \"{path}\"). "
            f"该 demo 录于 CS2 {version}，现在的 CS2 无法播放，请先转换。")
    if number < UPGRADABLE.start:
        raise NeedsUpgrade(
            f"{path.name} was recorded with CS2 {version}, older than anything the demo converter "
            f"supports (1.39.4.8 or later), so today's CS2 can't play it. "
            f"该 demo 录于 CS2 {version}，版本太旧，无法转换。")
    raise NeedsUpgrade(
        f"{path.name} was recorded with CS2 {version}: too old for today's CS2 (1.41.5.5 or later), "
        f"and newer than the demo converter reads (up to 1.41.4.1). "
        f"该 demo 录于 CS2 {version}，现在的 CS2 播放不了，转换工具也不支持这个版本。")


# --- the converter program --------------------------------------------------------

def _release() -> tuple[str, str, str]:
    """(tag, zip url, sha256) of the pinned release. Pinned, not the newest: a digest read from
    the same API as the download only proves the file arrived whole, not that a new release is
    safe. A newer converter is taken by bumping KNOWN_TAG/KNOWN_SHA256 after checking it."""
    version = KNOWN_TAG.lstrip("v")
    return KNOWN_TAG, f"{SOURCE_URL}/releases/download/{KNOWN_TAG}/cs2-demo-upgrade-{version}.zip", KNOWN_SHA256


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def install_upgrader(progress: tools.Progress | None = None) -> Path:
    """Download the pinned converter from its official release, checking its SHA-256."""
    if sys.platform != "win32":
        raise RuntimeError("The demo converter is a Windows program.")
    tools.tools_dir().mkdir(parents=True, exist_ok=True)
    tag, url, digest = _release()
    if not url.startswith(SOURCE_URL + "/releases/download/"):
        raise RuntimeError("Refusing to download the demo converter from an unexpected address.")
    zip_path = tools.tools_dir() / "cs2-demo-upgrade.zip"
    try:
        tools._download(url, zip_path, f"cs2-demo-upgrade {tag}", progress)
        if _sha256(zip_path) != digest:
            raise RuntimeError("The downloaded demo converter doesn't match its release checksum; "
                               "it was not installed.")
        if progress:
            progress("Unpacking the demo converter", -1)
        tools._extract(zip_path, upgrader_exe().parent, strip_top=False)
    except RuntimeError:
        raise
    except Exception as e:     # offline, a damaged zip, a file held open by antivirus ...
        raise RuntimeError(f"The demo converter could not be downloaded: {e}. "
                           f"转换工具下载失败：{e}") from e
    finally:
        zip_path.unlink(missing_ok=True)
    if not upgrader_exe().is_file():
        raise RuntimeError(f"The demo converter was downloaded but {EXE_NAME} is missing.")
    return upgrader_exe()


# One conversion at a time in this process: two installs would delete each other's files.
_LOCK = threading.Lock()


def upgrade(path: str | Path, progress: tools.Progress | None = None) -> Path:
    """Convert ``path`` (an unpacked .dem) and return the converted copy."""
    with _LOCK:
        try:
            return _upgrade(Path(path), progress)
        except RuntimeError:
            raise
        except OSError as e:
            raise RuntimeError(f"Converting {Path(path).name} failed: {e}. 转换失败：{e}") from e


def _upgrade(path: Path, progress: tools.Progress | None) -> Path:
    existing = converted_copy(path)
    if existing is not None:
        return existing
    number = patch_number(path)
    if number is None or number >= FIRST_PLAYABLE:
        raise RuntimeError(f"{path.name} doesn't need converting: today's CS2 plays it as it is.")
    if number not in UPGRADABLE:
        check_playable(path)                      # raises the "too old" explanation
    exe = upgrader_exe() if upgrader_exe().is_file() else install_upgrader(progress)
    source = _signature(path)
    out = _copy_path(path, source)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent.parent) as temp:
        staged = Path(temp) / path.name
        result = _run(exe, path, staged, progress)
        if _signature(path) != source:
            raise RuntimeError(f"{path.name} changed while it was being converted. Please try again.")
        if not staged.is_file() or staged.stat().st_size == 0:
            raise RuntimeError(f"The demo converter wrote no file for {path.name}.")
        staged.replace(out)
    stat = out.stat()
    out.with_name(out.name + ".source.json").write_text(json.dumps({
        "source": source, "output": [stat.st_size, stat.st_mtime_ns],
        "converter": result.get("converter", ""), "patch_from": result.get("patch_from", ""),
        "patch_to": result.get("patch_to", ""), "warnings": result.get("warnings", [])}), encoding="utf-8")
    return out


def _run(exe: Path, source: Path, target: Path, progress: tools.Progress | None) -> dict:
    """Run the converter, passing its NDJSON progress on; the 'done' event, or raise."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    # stderr joins stdout: one pipe can't fill up unread while we wait on the other.
    proc = subprocess.Popen([str(exe), "--json", "--force", "-o", str(target), str(source)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            text=True, encoding="utf-8", errors="replace", creationflags=flags)
    done: dict = {}
    errors: list[str] = []
    other: list[str] = []
    expired = threading.Event()

    def stop() -> None:
        expired.set()
        proc.kill()

    watchdog = threading.Timer(UPGRADE_TIMEOUT, stop)   # reading stdout has no timeout
    watchdog.daemon = True
    watchdog.start()
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                if line.strip():
                    other = (other + [line.strip()])[-5:]
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("event")
            if kind == "progress" and progress:
                total = event.get("total") or 0
                try:
                    progress(f"Converting {source.name}", float(event.get("done", 0)) / float(total) if total else -1)
                except (TypeError, ValueError, ZeroDivisionError):
                    pass
            elif kind == "done":
                done = event
            elif kind in ("error", "failed"):
                errors.append(str(event.get("message") or event.get("error") or event))
        proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        proc.kill()
    finally:
        watchdog.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    if expired.is_set():
        raise RuntimeError(f"Converting {source.name} took too long and was stopped.")
    if proc.returncode != 0 or not done:
        reason = errors[-1] if errors else (other[-1] if other else f"exit code {proc.returncode}")
        raise RuntimeError(f"The demo converter could not convert {source.name}: {reason}")
    version = ""
    try:
        version = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30,
                                 creationflags=flags).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {**done, "converter": version}
