"""Keep each isolated cut once. Proofreading and the final mix then use the very same samples."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import tempfile
import time
import wave

from .inputs import _check_cache_path


_RULES = 1               # raise when the pause search or the isolation changes its result
KEEP_DAYS = 45
KEEP_BYTES = 2 * 1024**3
_CACHE_ERRORS = (OSError, ValueError, RuntimeError, OverflowError, EOFError, struct.error, wave.Error)


def key(identity: str, at: float, length: float, look: float, tail, broadcast) -> str:
    """Everything that decides the samples and where the cut ends, to the exact sample."""
    from .voice import RATE, _REVISION      # the voice model loads NumPy: only once a cut is named
    limits = None
    if broadcast is not None:
        limits = [None if v is None else round(v * RATE) for v in (broadcast.respawn_at, broadcast.result_at)]
    fields = [_RULES, _REVISION, identity, round(at * RATE), round(length * RATE), round(look * RATE),
              None if tail is None else round(tail * RATE), limits]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()[:40]


def path(folder: Path, name: str) -> Path:
    if not isinstance(name, str) or len(name) != 40 or any(c not in "0123456789abcdef" for c in name):
        raise ValueError("Invalid voice cache key.")
    return folder / f"{name}.wav"


def _valid_ends(final, spoken) -> bool:
    return (type(final) in (int, float) and type(spoken) in (int, float)
            and math.isfinite(final) and math.isfinite(spoken) and final > 0 and 0 <= spoken <= final + 1e-6)


def _ends(file: Path) -> tuple[float, float, str | None] | None:
    try:
        _check_cache_path(file, existing=True)
        with file.open("rb") as stream:
            body = stream.read(4097)
        if len(body) > 4096:
            return None
        row = json.loads(body.decode("utf-8"))
        final, spoken = row["final"], row["spoken_end"]
        if not _valid_ends(final, spoken):
            return None
        # Older caches have only times. New entries also bind the WAV bytes to
        # those times, so swapping two equally long cuts is a cache miss.
        if "sha256" in row and not isinstance(row["sha256"], str):
            return None
        return float(final), float(spoken), row.get("sha256")
    except (*_CACHE_ERRORS, TypeError, KeyError):
        return None


def _playable(file: Path, final: float | None = None, sha256: str | None = None) -> bool:
    from .voice import RATE
    try:
        _check_cache_path(file, existing=True)
        with file.open("rb") as raw, wave.open(raw, "rb") as stream:
            frames = stream.getnframes()
            # Pause trimming can floor a fractional sample. A different duration cannot describe this cut.
            if ((stream.getframerate(), stream.getsampwidth(), stream.getnchannels()) != (RATE, 2, 1)
                    or not frames or (final is not None and abs(frames - final * RATE) > 1.000001)):
                return False
            # getnframes() trusts the header even if the PCM payload was truncated or is missing entirely.
            stream.setpos(frames - 1)
            if len(stream.readframes(1)) != 2:
                return False
            if sha256 is None:
                return True
            raw.seek(0)
            return hashlib.file_digest(raw, "sha256").hexdigest() == sha256
    except _CACHE_ERRORS:
        return False


def find(folder: Path, name: str) -> tuple[Path, float, float] | None:
    """The stored cut, where its picture ends and where its speech ends."""
    file = path(folder, name)
    ends = _ends(file.with_suffix(".json"))
    if ends is None or not _playable(file, ends[0], ends[2]):
        return None
    return file, ends[0], ends[1]


@contextmanager
def _copy_target(source: Path, output: Path):
    """Write through a new file so even a failed copy leaves both original files intact."""
    _check_cache_path(source, existing=True)
    _check_cache_path(output)
    if output.exists() and source.samefile(output):
        raise ValueError("Voice input and output must be separate.")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "voice.wav"
        yield staged
        _check_cache_path(output)
        staged.replace(output)


def trim_start(source: Path, output: Path, seconds: float) -> bool:
    """Drop the speech before a late first frame, retaining the original PCM samples and format."""
    try:
        if type(seconds) not in (float, int) or not math.isfinite(seconds) or seconds < 0:
            return False
        with _copy_target(source, output) as staged, wave.open(str(source), "rb") as src:
            first = round(seconds * src.getframerate())
            remaining = src.getnframes() - first
            if remaining <= 0:
                raise ValueError("No remaining samples.")
            frame_size = src.getnchannels() * src.getsampwidth()
            src.setpos(first)
            with wave.open(str(staged), "wb") as dest:
                dest.setparams(src.getparams())
                dest.setnframes(remaining)
                while remaining:
                    count = min(remaining, max(1, 1024 * 1024 // frame_size))
                    samples = src.readframes(count)
                    if len(samples) != count * frame_size:
                        raise ValueError("Incomplete voice track.")
                    dest.writeframesraw(samples)
                    remaining -= count
        return True
    except _CACHE_ERRORS:
        return False


def fetch(folder: Path, name: str, output: Path) -> tuple[float, float] | None:
    """Copy a stored cut to ``output``. A later edit of that copy never reaches the cache."""
    file = path(folder, name)
    ends = _ends(file.with_suffix(".json"))
    if ends is None or not _playable(file, ends[0]):
        return None
    try:
        with _copy_target(file, output) as staged:
            shutil.copyfile(file, staged)
            # A cache entry can be replaced between inspecting and copying it.
            if not _playable(staged, ends[0], ends[2]):
                raise ValueError("The cached voice changed during the copy.")
    except _CACHE_ERRORS:
        return None
    try:
        _check_cache_path(file, existing=True)
        if file.lstat().st_nlink == 1:
            os.utime(file)                # recently used cuts are pruned last
    except _CACHE_ERRORS:
        pass                              # a failed timestamp update does not spoil a successful copy
    return ends[0], ends[1]


def store(folder: Path, name: str, voice: Path, final: float, spoken_end: float) -> None:
    """Publish the finished cut and its end times together. A cache that cannot be written is skipped."""
    try:
        if not _valid_ends(final, spoken_end):
            return
        file = path(folder, name)
        metadata = file.with_suffix(".json")
        _check_cache_path(voice, existing=True)
        _check_cache_path(file)
        _check_cache_path(metadata)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staged = Path(tmp) / "voice.wav"
            shutil.copyfile(voice, staged)
            if not _playable(staged, final):
                return
            with staged.open("rb") as stream:
                sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
            note = Path(tmp) / "voice.json"
            note.write_text(json.dumps({"final": final, "spoken_end": spoken_end, "sha256": sha256}, allow_nan=False),
                            encoding="utf-8")
            # The times last: a reader that finds them also finds their samples.
            _check_cache_path(file)
            _check_cache_path(metadata)
            metadata.unlink(missing_ok=True)
            staged.replace(file)
            note.replace(metadata)
    except _CACHE_ERRORS:
        pass


def prune(folder: Path, keep=frozenset()) -> None:
    """Drop cuts nobody used for weeks, and the oldest ones past the size budget.
    ``keep`` names the cuts in use right now: they stay, and still count towards the budget."""
    files = []
    try:
        _check_cache_path(folder, existing=True, directory=True)
        for file in folder.glob("*.wav"):
            try:
                # A matching suffix alone is never proof of ownership. Require a complete keyed pair.
                if path(folder, file.stem).name != file.name:
                    continue
                # Only playback and export need to hash a cut, not a sweep of the entire cache.
                ends = _ends(file.with_suffix(".json"))
                if ends is None or not _playable(file, ends[0]):
                    continue
                info = file.lstat()
                files.append((info.st_mtime, info.st_size, file))
            except _CACHE_ERRORS:
                continue
    except _CACHE_ERRORS:
        return
    total, now = sum(size for _, size, _ in files), time.time()
    for modified, size, file in sorted(files):
        if now - modified <= KEEP_DAYS * 86400 and total <= KEEP_BYTES:
            break
        if file.stem in keep:
            continue
        try:
            metadata = file.with_suffix(".json")
            _check_cache_path(file, existing=True)
            _check_cache_path(metadata, existing=True)
            metadata.unlink()
            file.unlink()
            total -= size
        except _CACHE_ERRORS:
            pass
