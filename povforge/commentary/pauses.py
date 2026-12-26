"""Find a clean speech boundary on the isolated speaker, independent of ASR language."""
from __future__ import annotations

import math
from pathlib import Path
import wave

import numpy as np

from .voice import RATE


LOOKAHEAD = 6.0       # seconds of extra real POV to request after the normal cut
MAX_HOLD = 2.5        # never freeze the result screen through a long monologue
_STEP = RATE // 100   # 10 ms


def boundary(samples: np.ndarray, target: int, limit: int) -> int:
    """Return a sample index. An earlier pause closes only speech, never gameplay.

    Ignore the tiny gaps between syllables on the first pass. In particular, a
    shout ending in a soft consonant needs room before the mixer's final fade.
    """
    limit = min(limit, len(samples))
    start = max(0, target - 5 * RATE)
    frames = (len(samples) - start) // _STEP
    if frames < 12:
        return target
    pcm = samples[start:start + frames * _STEP].astype(np.float32).reshape(-1, _STEP)
    rms = np.sqrt(np.mean(pcm * pcm, axis=1))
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


def finish(path: Path, length: float, extra: float) -> tuple[float, float]:
    """Trim the context before transcription. Silence-pad early exits to the exact picture length."""
    with wave.open(str(path), "rb") as stream:
        if (stream.getframerate(), stream.getsampwidth(), stream.getnchannels()) != (RATE, 2, 1):
            raise ValueError("Expected isolated 16 kHz mono commentary.")
        pcm = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
    target = round(length * RATE)
    if len(pcm) < target:
        raise ValueError("The isolated audio does not cover the requested cut.")
    stop = boundary(pcm, target, round((length + extra) * RATE))
    count = max(target, stop)
    if count != len(pcm) or stop < target:
        out = np.zeros(count, dtype="<i2")
        out[:stop] = pcm[:stop]
        if stop < target:
            fade = min(stop, RATE // 20)
            out[stop - fade:stop] = out[stop - fade:stop] * np.linspace(1, 0, fade)
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            stream.writeframes(out.tobytes())
    # Sample rounding alone must not add a hold or shift the requested frame.
    return (length if count == target else count / RATE), stop / RATE


def _envelope(pcm: np.ndarray, first: int, limit: int):
    """The guard may confirm a pause but cannot set the current speaker's level."""
    frames = (limit - first) // _STEP
    end = min(len(pcm), limit + round(.4 * RATE))
    count = (end - first) // _STEP
    samples = pcm[first:first + count * _STEP].astype(np.float32).reshape(-1, _STEP)
    rms = np.sqrt(np.mean(samples * samples, axis=1))
    level = np.percentile(rms[:frames], 90)
    threshold = max(24., min(700., level * .045))
    quiet = np.convolve((rms <= threshold).astype(int), np.ones(5, dtype=int), "same") >= 3
    gaps = np.flatnonzero(np.diff(np.r_[0, quiet.astype(int), 0])).reshape(-1, 2)
    return rms[:frames], level, first + gaps * _STEP


def _outro_stop(pcm: np.ndarray, first: int, limit: int) -> int:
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


def _round_stop(pcm: np.ndarray, first: int, limit: int) -> int:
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
    with wave.open(str(path), "rb") as stream:
        if (stream.getframerate(), stream.getsampwidth(), stream.getnchannels()) != (RATE, 2, 1):
            raise ValueError("Expected isolated 16 kHz mono commentary.")
        pcm = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
    limit = math.floor(length * RATE)
    if len(pcm) < limit:
        raise ValueError("The isolated audio does not cover the requested cut.")
    first = math.ceil(earliest * RATE)
    stop = _round_stop(pcm, first, limit) if full_round else _outro_stop(pcm, first, limit)
    out = pcm[:stop]
    if full_round:
        # A continuous call can run all the way to the next spawn. Never
        # borrow its audio or extend the picture just to finish a word.
        fade = min(stop, RATE // 20)
        out = out.copy()
        out[-fade:] = out[-fade:] * np.linspace(1., 0., fade)
    if full_round or stop < len(pcm):
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            stream.writeframes(out.tobytes())
    duration = length if stop == limit else stop / RATE
    return duration, duration


def finish_outro(path: Path, length: float, *, earliest: float) -> tuple[float, float]:
    """End both picture and captions at a late pause, never after the next freeze end."""
    return _finish_limited(path, length, earliest, full_round=False)


def finish_round(path: Path, length: float, *, earliest: float) -> tuple[float, float]:
    """Join whole-round groups only after the result and last kill feedback have cleared."""
    return _finish_limited(path, length, earliest, full_round=True)
