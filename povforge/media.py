"""Small helpers around local media decoding and ffprobe."""

from __future__ import annotations

import json
import math
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path


# A selected movie or song must use a local media demuxer, including during inspection.
# Generated concat lists and lavfi sources are configured separately by their owning renderers.
LOCAL_INPUT = ('-protocol_whitelist', 'file', '-format_whitelist',
               'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mp3,wav,w64,aac,flac,ogg,opus,aiff,ac3,eac3,ape,asf')


def bounded_size(width: int, height: int) -> tuple[int, int]:
    """Fit within 4K without stretching; H.264 requires even dimensions."""
    if width < 2 or height < 2:
        raise ValueError("Video dimensions must be at least 2 pixels.")
    scale = min(1.0, 3840 / width, 2160 / height)
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)


def bounded_fps(fps: float) -> float:
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("Frame rate must be positive and finite.")
    return min(fps, 240)


def ffprobe_for(ffmpeg: str) -> str:
    """ffprobe next to the configured ffmpeg ("ffmpeg" -> "ffprobe")."""
    p = Path(ffmpeg)
    if p.parent == Path("."):
        return "ffprobe"
    return str(p.with_name(p.name.lower().replace("ffmpeg", "ffprobe")))


def rms_blocks(read, step: int, dtype: str):
    """One RMS value per complete window and the exact decoded sample count.

    Retain only a small block of PCM and any incomplete window between reads.
    A final fractional window still contributes to the track's duration.
    """
    import numpy as np

    sample_size = np.dtype(dtype).itemsize
    width = step * sample_size
    blocks = []
    tail = b""
    total = 0
    while data := read(width * 1024):
        total += len(data)
        data = tail + data
        count = len(data) // width
        tail = data[count * width:]
        if count:
            values = np.frombuffer(data, dtype, count * step)
            power = np.square(values, dtype=np.float32)
            mean = power.reshape(count, step).mean(1)
            # Integer lyric alignment uses a small noise floor. Music
            # scoring works with normalised floating-point PCM, including zero.
            if dtype == "<i2":
                mean += 1.0
            blocks.append(np.sqrt(mean))
    levels = np.concatenate(blocks) if blocks else np.zeros(0, np.float32)
    return levels, total // sample_size


def decode_rms(command, step: int, dtype: str, *, timeout: float, creationflags: int = 0):
    """Bound memory even for a long video. A stalled pipe read also has a deadline."""
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=creationflags) as proc:
        deadline = time.monotonic() + timeout
        expired = threading.Event()
        finished = threading.Event()
        try:
            fd = proc.stdout.fileno()
        except OSError:  # in-memory stream
            fd = None

        def read(size):
            if expired.is_set() or time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(command, timeout)
            if os.name != "nt" and fd is not None:
                import select
                if not select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]:
                    raise subprocess.TimeoutExpired(command, timeout)
                return proc.stdout.read1(size)
            return proc.stdout.read(size)

        def stop():
            # An external FFmpeg launcher can exit while a child still holds
            # stdout. Never report its partial output as a complete track.
            expired.set()
            if proc.poll() is None:
                proc.kill()
            if os.name == "nt" and fd is not None:
                import ctypes
                import msvcrt
                handle = ctypes.c_void_p(msvcrt.get_osfhandle(fd))
                while not finished.is_set():
                    ctypes.windll.kernel32.CancelIoEx(handle, None)
                    finished.wait(.05)

        timer = threading.Timer(timeout, stop)
        timer.daemon = True
        try:
            timer.start()
            result = rms_blocks(read, step, dtype)
            code = proc.wait()
        except OSError:
            if expired.is_set():
                raise subprocess.TimeoutExpired(command, timeout) from None
            raise
        finally:
            finished.set()
            timer.cancel()
            if timer.is_alive():
                timer.join()  # finish cancellation before the pipe handle can be reused
            if proc.poll() is None:
                proc.kill()
        if expired.is_set():
            raise subprocess.TimeoutExpired(command, timeout)
        if code:
            raise subprocess.CalledProcessError(code, command)
        return result


@dataclass
class VideoInfo:
    width: int
    height: int
    duration: float
    frames: int
    fps: float = 0.0


def frame_window(info: VideoInfo, start: float, end: float, kills=()) -> tuple[int, str, str]:
    """FFmpeg seek and filters for the half-open interval [start, end) of a CFR take.

    Seeking or limiting after fps conversion can round an excluded frame into
    the edit. Seek to a complete second on the recording's frame grid, then
    trim by source frame number before any retiming, blending or overlays.
    """
    fps = info.fps
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("无法读取录制帧率。 Missing recording frame rate.")
    seek = math.floor(start) if float(fps).is_integer() else 0
    first = max(0, math.ceil(start * fps - 1e-7))
    stop = min(info.frames, math.ceil(end * fps - 1e-7))
    # A whole lead-in may be available even when there is no frame *after*
    # the last selected kill and before its excluded neighbour.
    if stop <= first or any(not first <= math.ceil((start + k) * fps - 1e-7) < stop for k in kills):
        raise ValueError("两次击杀之间没有可单独保留的画面，请提高录制帧率或调整筛选。 "
                         "No separable frame between kills. Increase the recording FPS or adjust the filter.")
    base = int(seek * fps)
    video = f"trim=start_frame={first - base}:end_frame={stop - base},setpts=PTS-STARTPTS"
    audio = f"atrim=start={start - seek:.9f}:end={end - seek:.9f},asetpts=PTS-STARTPTS"
    return seek, video, audio


def probe(path: Path, ffmpeg: str = "ffmpeg", *, local_only: bool = False) -> VideoInfo:
    out = subprocess.run(
        [ffprobe_for(ffmpeg), "-v", "error", *(LOCAL_INPUT if local_only else ()),
         "-select_streams", "V:0" if local_only else "v:0",
         "-show_entries", "stream=width,height,nb_frames,avg_frame_rate,duration:stream_side_data=rotation:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    d = json.loads(out)
    if local_only and not d.get("streams"):
        raise ValueError("文件里没有可播放的视频轨道。 No playable video stream.")
    st = d["streams"][0]
    duration = float(d.get("format", {}).get("duration") or 0)
    num, den = (st.get("avg_frame_rate") or "0/1").split("/")
    rate = float(num) / float(den) if float(den) else 0
    frames = st.get("nb_frames")
    if frames in (None, "N/A"):
        frames = round(float(st.get("duration") or duration) * rate)
    width, height = int(st["width"]), int(st["height"])
    if local_only:
        # The editor decodes with FFmpeg autorotation. Imported portrait footage can contain a display matrix.
        rotation = next((s.get('rotation', 0) for s in st.get('side_data_list', []) if 'rotation' in s), 0)
        if abs(float(rotation)) % 180 == 90:
            width, height = height, width
    return VideoInfo(width, height, duration, int(frames), rate)
