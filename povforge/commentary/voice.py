"""Separate the dominant speaker locally before mixing with the player's own audio."""

from __future__ import annotations

from contextlib import closing
from copy import copy
import hashlib
import math
from pathlib import Path
import subprocess
import tempfile
import wave

import numpy as np

from .. import media, tools


RATE = 16_000
_REFERENCE = 3 * RATE
_BLOCK = 5 * RATE
_CROSSFADE = RATE // 4

# VoxLock 1.4.0's official int8 model pair (Apache-2.0). Never pass audio or
# credentials to the Hub client, or load an unverified ONNX graph.
_REVISION = "2413b292bc2c337bfc19a9802aaf3e011e68e9c4"
_BASE = f"https://huggingface.co/arbazsiddiqui/voxlock/resolve/{_REVISION}/onnx/v2/"
_WEIGHTS = (
    ("enroll.onnx", 21_023_799, "81f305c9b7a32f13d1401f53bb4c6301826a607c9e807e60912f36ef1b9fae29"),
    ("chunk_int8.onnx", 56_560_589, "c50ffdc8d723fd4f91cb08889f3d0143491f95967b705f35c444a0b4afe88172"),
)


def _model_chunks(name: str, size: int):
    """Keep response failures distinct from a full or unwritable local disk."""
    try:
        with tools._get(_BASE + name) as response:
            left = size + 1
            while left > 0:
                chunk = response.read(min(1024 * 1024, left))
                if not chunk:
                    return
                left -= len(chunk)
                yield chunk
    except Exception:
        raise RuntimeError("解说人声分离模型下载失败。 Could not download VoxLock.") from None


def _models(cache: Path, log) -> Path:
    folder = cache / "voxlock-v2"
    if folder.is_symlink() or folder.resolve() != cache.resolve() / folder.name:
        raise ValueError("Expected a local VoxLock model directory.")
    folder.mkdir(parents=True, exist_ok=True)
    for name, size, sha in _WEIGHTS:
        path = folder / name
        if path.is_symlink():
            raise ValueError("Expected local VoxLock model files.")
        if path.is_file() and path.stat().st_size == size:
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == sha:
                    continue
        log(f"Downloading VoxLock {name} ({size / 2**20:.1f} MiB). Audio stays on this computer.")
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staged = Path(tmp) / name
            digest = hashlib.sha256()
            received = 0
            with staged.open("wb") as dest, closing(_model_chunks(name, size)) as chunks:
                for chunk in chunks:
                    received += len(chunk)
                    digest.update(chunk)
                    dest.write(chunk)
            if received != size or digest.hexdigest() != sha:
                raise RuntimeError("VoxLock 模型校验失败。 The downloaded model failed its SHA-256 check.")
            staged.replace(path)
    return folder


def _decode(ffmpeg: str, source: Path, start: int, count: int) -> np.ndarray:
    """Seek on the broadcast clock. Preserve gaps and any initial audio delay."""
    if not source.is_file():
        raise ValueError("Select a local broadcast video.")
    # Matroska commonly stores timestamps in milliseconds. Seeking a fractional
    # millisecond can move the cut by several samples, so trim that part here.
    milliseconds, skip = divmod(start, RATE // 1000)
    command = [ffmpeg, "-nostdin", "-v", "error", "-xerror", *media.LOCAL_INPUT,
               "-ss", f"{milliseconds / 1000:.3f}", "-i", str(source), "-vn", "-sn", "-dn",
               "-t", f"{(skip + count) / RATE:.9f}", "-af", f"aresample={RATE}:async=1:first_pts=0",
               "-ac", "1", "-f", "f32le", "pipe:1"]
    try:
        raw = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, check=True, timeout=120,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("无法解码解说音轨。 Could not decode the broadcast audio.") from None
    return np.frombuffer(raw, "<f4")[skip:skip + count]


def _isolate(model, audio: np.ndarray, lead: int, count: int) -> np.ndarray:
    """Reset recurrent state at short intervals, keeping the same speaker reference."""
    # VoxLock selects three loud seconds from the sample. Never re-select the
    # speaker from a later block, which might be crowd noise or another caster.
    reference = audio[lead:lead + min(count, 15 * RATE)] if count >= _REFERENCE else audio
    # VoxLock 1.4.0's isolate() enrols the speaker on every call. For a long cut,
    # keep a pristine stream and copy it before each push. The stream replaces
    # its buffers and recurrent states on push. Reusing a flushed stream instead
    # would carry LSTM memory into the next block and change the samples.
    initial = model.stream(reference) if count > _BLOCK + _CROSSFADE and hasattr(model, "stream") else None
    cut = np.empty(count, dtype=np.float32)
    for offset in range(0, count, _BLOCK):
        start = lead + offset
        stop = min(count, offset + _BLOCK + _CROSSFADE)
        # Warm each new state on two seconds of preceding audio. Supply at
        # least three seconds even for a very short first or last block.
        left = max(0, min(start - 2 * RATE, len(audio) - _REFERENCE))
        window = audio[left:max(left + _REFERENCE, lead + stop + RATE // 2)]
        if initial is None:
            speech = model.isolate(window, sample=reference)
        else:
            stream = copy(initial)
            speech = np.concatenate([stream.push(window, frames_per_run=100), stream.flush()])[:len(window)]
        if not isinstance(speech, np.ndarray) or speech.shape != window.shape or not np.isfinite(speech).all():
            raise RuntimeError("解说人声分离失败。 Invalid isolated voice track.")
        block = speech[start - left:lead + stop - left]
        original = audio[start:lead + stop]
        if np.array_equal(block, original) and np.any(original):
            raise RuntimeError("解说人声分离失败。 The original broadcast audio was returned.")
        # Both predictions describe exactly the same samples in the overlap.
        # Complementary weights leave their level and timestamps unchanged.
        fade = min(_CROSSFADE, stop - offset) if offset else 0
        if fade:
            weight = np.linspace(0, 1, fade, dtype=np.float32)
            cut[offset:offset + fade] *= 1 - weight
            cut[offset:offset + fade] += block[:fade] * weight
        cut[offset + fade:stop] = block[fade:]
        if stop == count:
            break
    return cut


class IncompleteAudio(ValueError):
    """A missing or broken stream can be retried. It is not evidence of silence."""


class VoiceExtractor:
    """Reuse the local model across cuts, without carrying a speaker between recordings."""

    def __init__(self, ffmpeg: str, cache: Path, log):
        self.ffmpeg, self.cache, self.log = ffmpeg, cache, log
        self._model = None

    def _engine(self):
        if self._model is None:
            try:
                from voxlock import VoxLock
            except ImportError:
                raise RuntimeError("Install POVForge's VoxLock and ONNX Runtime dependencies.") from None
            folder = _models(self.cache, self.log)
            self._model = VoxLock(model_dir=folder, precision="int8", threads=1)
        return self._model

    def extract(self, source: Path, at: float, duration: float, output: Path) -> None:
        """Write exactly the requested interval as 16 kHz mono PCM, or fail closed."""
        if not math.isfinite(at) or at < 0 or not math.isfinite(duration) or duration < 1 / RATE:
            raise ValueError("Invalid commentary interval.")
        if any(str(p).startswith(("//", "\\\\")) for p in (source, output)):
            raise ValueError("Select local commentary files.")
        source = source.resolve()
        if any(str(p).startswith(("//", "\\\\")) for p in (source, output.resolve())):
            raise ValueError("Select local commentary files.")
        if output.is_symlink() or (output.exists() and source.is_file() and output.samefile(source)):
            raise ValueError("The voice output must be separate from the source.")
        first, count = round(at * RATE), round(duration * RATE)
        # The official file API passes clips under three seconds through unchanged.
        # Borrow context from the same broadcast and trim it off after isolation.
        lead = min(first, _REFERENCE)
        audio = _decode(self.ffmpeg, source, first - lead, max(_REFERENCE, lead + count + RATE // 2))
        if len(audio) < max(_REFERENCE, lead + count) or not np.isfinite(audio).all():
            raise IncompleteAudio("录播音轨不完整。 Insufficient broadcast audio for voice isolation.")
        model = self._engine()
        self.log(f"Isolating commentary at {at:.2f}s ({duration:.2f}s, local CPU) ...")
        cut = _isolate(model, audio, lead, count)
        del audio
        if np.std(cut) < 1e-4:
            raise ValueError("未提取到解说人声。 No audible commentary was isolated.")
        # Float downmixes and excited shouts can exceed full scale. Use one
        # gain for the entire cut to preserve dynamics without hard clipping.
        peak = max(abs(float(cut.min())), abs(float(cut.max())))
        if peak > 0.9:
            cut *= 0.9 / peak
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
            path = Path(tmp) / "voice.wav"
            with wave.open(str(path), "wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(RATE)
                stream.setnframes(count)
                for offset in range(0, count, _BLOCK):
                    samples = cut[offset:offset + _BLOCK]
                    samples *= 32768
                    np.rint(samples, out=samples)
                    stream.writeframesraw(samples.astype("<i2"))
            path.replace(output)
