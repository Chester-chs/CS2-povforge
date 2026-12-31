"""Find a clean speech boundary on the isolated speaker, independent of ASR language."""
from __future__ import annotations

from collections.abc import Callable
import math
from pathlib import Path
import stat
import tempfile
import wave

import numpy as np

from .voice import RATE


LOOKAHEAD = 6.0       # seconds of extra real POV to request after the normal cut
MAX_HOLD = 2.5        # never freeze the result screen through a long monologue
_STEP = RATE // 100   # 10 ms
_BATCH = 8 * RATE     # a whole number of analysis frames
_Audio = np.ndarray | wave.Wave_read


def _length(audio: _Audio) -> int:
    return len(audio) if isinstance(audio, np.ndarray) else audio.getnframes()


def _read(stream: wave.Wave_read, count: int) -> bytes:
    data = stream.readframes(count)
    if len(data) != count * 2:
        raise ValueError("The isolated audio does not cover the requested cut.")
    return data


def _rms(audio: _Audio, start: int, frames: int) -> np.ndarray:
    """Keep one level per 10 ms. Seek to the original analysis grid, even for a fractional cut."""
    levels = np.empty(frames, dtype=np.float32)
    if not isinstance(audio, np.ndarray):
        audio.setpos(start)
    batch = _BATCH // _STEP
    for index in range(0, frames, batch):
        count = min(frames - index, batch)
        if isinstance(audio, np.ndarray):
            pos = start + index * _STEP
            raw = audio[pos:pos + count * _STEP]
        else:
            raw = np.frombuffer(_read(audio, count * _STEP), "<i2")
        pcm = raw.astype(np.float32).reshape(count, _STEP)
        np.square(pcm, out=pcm)
        levels[index:index + count] = np.sqrt(np.mean(pcm, axis=1))
    return levels


def boundary(samples: _Audio, target: int, limit: int) -> int:
    """Return a sample index. An earlier pause closes only speech, never gameplay.

    Ignore the tiny gaps between syllables on the first pass. In particular, a
    shout ending in a soft consonant needs room before the mixer's final fade.
    """
    length = _length(samples)
    limit = min(limit, length)
    start = max(0, target - 5 * RATE)
    frames = (length - start) // _STEP
    if frames < 12:
        return target
    rms = _rms(samples, start, frames)
    # Adapt to quiet broadcasts while retaining breath and word endings.
    level = np.percentile(rms, 90)
    threshold = max(24., min(700., level * .045))
    quiet = rms <= threshold
    # Permit a click in the middle of a breath, but not a whole syllable.
    quiet = np.convolve(quiet.astype(int), np.ones(5, dtype=int), 'same') >= 3
    edges = np.flatnonzero(np.diff(np.r_[0, quiet.astype(int), 0])).reshape(-1, 2)
    gaps = [(int(a), int(b)) for a, b in start + edges * _STEP if b - a >= .12 * RATE]
    upcoming = []
    recent = []
    for a, b in gaps:
        # End inside the gap, leaving a little air after the last word.
        point = min(a + round(.16 * RATE), (a + b) // 2)
        if a <= target <= b:
            return min(limit, max(target, point)) if a else target
        if b < target and point >= .25 * RATE and target - point <= 4 * RATE:
            recent.append((point, b - a, b))
        if a > target and point <= limit:
            upcoming.append((point, b - a))

    # Do not keep the first fraction of an unrelated new sentence.
    if recent and target - recent[-1][2] < .18 * RATE and recent[-1][1] >= .30 * RATE:
        return recent[-1][0]
    for seconds in (.30, .18, .12):
        for point, width in upcoming:
            if width >= seconds * RATE:
                return point
        for point, width, _ in reversed(recent):
            if width >= seconds * RATE:
                return point

    # Rapid continuous commentary: pick a local lull, not the loud centre of
    # a word. Never extend a constant tone by the entire lookahead.
    smooth = np.convolve(rms, np.ones(12) / 12, 'valid')
    times = start + (np.arange(len(smooth)) + 6) * _STEP
    options = np.flatnonzero((times >= max(.25 * RATE, target - 1.25 * RATE))
                             & (times <= min(limit, target + 3 * RATE)))
    if len(options):
        best = options[np.argmin(smooth[options])]
        if smooth[best] < level * .32:
            return int(times[best])
    return target


def _stamp(path: Path) -> tuple[int, int, int, int]:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Expected a regular voice file with no links.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _write_cut(src: wave.Wave_read, dst: wave.Wave_write, stop: int, count: int, fade: bool) -> None:
    """Copy untouched samples verbatim. Only the final 50 ms may need a gain change."""
    dst.setparams((1, 2, RATE, count, "NONE", "NONE"))
    src.rewind()
    ramp = min(stop, RATE // 20) if fade else 0
    for pos in range(0, stop - ramp, _BATCH):
        dst.writeframesraw(_read(src, min(_BATCH, stop - ramp - pos)))
    if ramp:
        samples = np.frombuffer(_read(src, ramp), "<i2")
        dst.writeframesraw((samples * np.linspace(1., 0., ramp)).astype("<i2"))
    for pos in range(stop, count, _BATCH):
        dst.writeframesraw(bytes(2 * min(_BATCH, count - pos)))


def _edit(path: Path, minimum: int,
          choose: Callable[[wave.Wave_read], tuple[int, int, bool]]) -> tuple[int, int]:
    """Choose speech end, picture end and fade. Publish a new WAV only when an edit is needed."""
    path = Path(path)
    original = _stamp(path)
    staged = None
    try:
        with wave.open(str(path), "rb") as src:
            if (src.getframerate(), src.getsampwidth(), src.getnchannels()) != (RATE, 2, 1):
                raise ValueError("Expected isolated 16 kHz mono commentary.")
            frames = src.getnframes()
            if frames < minimum:
                raise ValueError("The isolated audio does not cover the requested cut.")
            if frames:  # A header alone cannot certify the last partial analysis frame.
                src.setpos(frames - 1)
                _read(src, 1)
            stop, count, fade = choose(src)
            if not 0 <= stop <= count <= frames:
                raise ValueError("Invalid commentary interval.")
            if count == frames and not fade:
                return stop, count
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".wav", delete=False) as tmp:
                staged = Path(tmp.name)
                with wave.open(tmp, "wb") as dst:
                    _write_cut(src, dst, stop, count, fade)
        # Windows requires both files to be closed before the swap.
        if _stamp(path) != original:
            raise ValueError("The isolated audio changed during the edit.")
        staged.replace(path)
        staged = None
        return stop, count
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def finish(path: Path, length: float, extra: float) -> tuple[float, float]:
    """Trim the context before transcription. Silence-pad early exits to the exact picture length."""
    target = round(length * RATE)

    def choose(src):
        stop = boundary(src, target, round((length + extra) * RATE))
        return stop, max(target, stop), stop < target

    stop, count = _edit(path, target, choose)
    # Sample rounding alone must not add a hold or shift the requested frame.
    return (length if count == target else count / RATE), stop / RATE


def _envelope(pcm: _Audio, first: int, limit: int):
    """The guard may confirm a pause but cannot set the current speaker's level."""
    frames = (limit - first) // _STEP
    end = min(_length(pcm), limit + round(.4 * RATE))
    count = (end - first) // _STEP
    rms = _rms(pcm, first, count)
    level = np.percentile(rms[:frames], 90)
    threshold = max(24., min(700., level * .045))
    quiet = np.convolve((rms <= threshold).astype(int), np.ones(5, dtype=int), "same") >= 3
    gaps = np.flatnonzero(np.diff(np.r_[0, quiet.astype(int), 0])).reshape(-1, 2)
    return rms[:frames], level, first + gaps * _STEP


def _outro_stop(pcm: _Audio, first: int, limit: int) -> int:
    """Keep the buy-time discussion, dropping only a new phrase just before play resumes."""
    if limit - first < 35 * _STEP:
        return limit
    _, _, gaps = _envelope(pcm, first, limit)
    # A pause followed by several seconds of speech belongs to an earlier
    # sentence. Keep that speech even if it runs right up to the hard limit.
    max_restart = min(2 * RATE, (limit - first) // 3)
    for a, b in reversed(gaps):
        if a >= limit:
            continue
        if a == first or b < limit - max_restart:
            break
        if b - a >= .35 * RATE:
            return min(limit, int(a + min(.3 * RATE, (b - a) // 2)))
        # A short but already quiet ending beats rewinding past the last sentence.
        if a <= limit - .12 * RATE and b >= limit - _STEP:
            break
    return limit


def _round_stop(pcm: _Audio, first: int, limit: int) -> int:
    """Find the last breath between the final event feedback and the next spawn."""
    if limit - first < 16 * _STEP:
        return limit
    # A breath can already be in progress when the final kill feed clears.
    start = max(0, first - 80 * _STEP)
    rms, level, gaps = _envelope(pcm, start, limit)
    if level <= 24:
        return limit
    # If the entire analysis window begins in silence, a later first
    # utterance is not a restart. Never choose its leading silence as a cut.
    onset = start + int(np.argmax(rms >= level * .28)) * _STEP
    for a, b in reversed(gaps):
        if a >= limit or b <= first or a <= onset:
            continue
        if b - a >= 25 * _STEP:
            return max(first, min(limit, int(a + 20 * _STEP), int((a + b) // 2)))
        if b >= limit - _STEP and limit - a >= 12 * _STEP:
            return limit
    # Residual crowd noise may keep an otherwise clear breath above the
    # silence threshold. Ignore syllable gaps and prefer a later equal lull.
    smooth = np.convolve(rms, np.ones(16) / 16, "valid")
    centers = start + (np.arange(len(smooth)) + 8) * _STEP
    options = np.flatnonzero((centers >= first) & (centers > onset))[::-1]
    if len(options):
        best = options[np.argmin(smooth[options])]
        if smooth[best] < level * .28:
            return int(centers[best])
    return limit


def _finish_limited(path: Path, length: float, earliest: float, *, full_round: bool) -> tuple[float, float]:
    if not (math.isfinite(length) and 0 <= earliest <= length and length >= 1 / RATE):
        raise ValueError("Invalid commentary outro interval.")
    limit = math.floor(length * RATE)
    first = math.ceil(earliest * RATE)

    def choose(src):
        stop = _round_stop(src, first, limit) if full_round else _outro_stop(src, first, limit)
        # A continuous call can reach the next spawn. Fade it inside the available samples.
        return stop, stop, full_round

    stop, _ = _edit(path, limit, choose)
    duration = length if stop == limit else stop / RATE
    return duration, duration


def finish_outro(path: Path, length: float, *, earliest: float) -> tuple[float, float]:
    """End both picture and captions at a late pause, never after the next freeze end."""
    return _finish_limited(path, length, earliest, full_round=False)


def finish_round(path: Path, length: float, *, earliest: float) -> tuple[float, float]:
    """Join whole-round groups only after the result and last kill feedback have cleared."""
    return _finish_limited(path, length, earliest, full_round=True)
