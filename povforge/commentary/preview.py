"""Seekable, audio-only playback on the same local broadcast clock as voice._decode."""
from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import tempfile
import threading

from .. import media
from . import audio, inputs
from .service import _identity


# The GUI's HTTP server handles requests on separate threads. Never publish a
# partial file, even if a second app instance prepares the same broadcast.
_LOCK = threading.Lock()


def _inspect(path: Path, ffmpeg: str) -> dict:
    command = [media.ffprobe_for(ffmpeg), "-v", "error", *media.LOCAL_INPUT,
               "-show_entries", "stream=codec_type,codec_name,profile,sample_rate,channels,"
               "start_time,duration,nb_frames,bit_rate:stream_disposition=attached_pic,default:"
               "format=start_time,duration,format_name", "-of", "json", str(path)]
    return json.loads(audio._run(command, 30))


def _broadcast(source: Path, ffmpeg: str) -> tuple[float, bool]:
    info = _inspect(source, ffmpeg)
    tracks, container = info["streams"], info["format"]
    video = audio._video(tracks)
    sound = audio._audio(tracks)
    if not sound or not sound.get("channels") or not int(sound.get("sample_rate") or 0):
        raise ValueError("解说录像缺少可用音轨。 No playable broadcast audio track.")
    start = float(container.get("start_time") or 0)
    duration = audio.playback_duration(container, video, sound)

    # Copy only an unshifted AAC-LC track with a full continuous packet
    # budget. Each packet carries 1024 samples, including priming and padding.
    rate = int(sound["sample_rate"])
    seconds = float(sound.get("duration") or 0)
    surplus = int(sound.get("nb_frames") or 0) * 1024 - round(seconds * rate)
    direct = (start == 0 and float(sound.get("start_time", -1)) == 0
              and sum(t["codec_type"] == "audio" for t in tracks) == 1
              and sound.get("codec_name") == "aac" and sound.get("profile") == "LC"
              and rate in (44100, 48000) and sound["channels"] in (1, 2)
              and 0 < int(sound.get("bit_rate") or 0) <= 320000
              and abs(seconds - duration) <= .025 and 0 <= surplus <= 2048)
    return duration, direct


def _check_output(path: Path) -> None:
    inputs._check_cache_path(path)
    if path.exists() and path.stat().st_nlink != 1:
        raise ValueError("请使用普通试听缓存文件。 Unsafe audio preview cache.")


def _source_key(source: Path) -> str:
    if not source.is_file() or not 0 < source.stat().st_size <= inputs._LIMIT + inputs._RESERVE:
        raise ValueError("录播文件不存在或过大。 Missing or oversized broadcast.")
    inputs._check_cache_path(source)
    return _identity(source)


def _playable(path: Path, ffmpeg: str, duration: float) -> bool:
    _check_output(path)
    if not path.exists() or not inputs._complete_mp4(path):
        return False
    try:
        track, = _inspect(path, ffmpeg)["streams"]
        return (track["codec_type"] == "audio" and track["codec_name"] == "aac"
                and track["profile"] == "LC" and track["channels"] in (1, 2)
                and int(track["sample_rate"]) in (44100, 48000)
                and float(track["start_time"]) == 0 and int(track["nb_frames"]) > 0
                and abs(float(track["duration"]) - duration) <= .025)
    except (KeyError, TypeError, ValueError, RuntimeError):
        return False


def _render(source: Path, output: Path, ffmpeg: str, duration: float, direct: bool) -> None:
    # As in voice._decode, let FFmpeg select the preferred audio stream.
    # Do not seek before a stream copy: AAC priming uses a negative packet.
    if direct:
        codec = ["-c:a", "copy"]
    else:
        codec = ["-af", "aresample=48000:async=1:first_pts=0,apad", "-t", f"{duration:.6f}",
                 "-ac", "1", "-c:a", "aac", "-b:a", "96k"]
    budget = math.ceil(duration * (48000 if direct else 20000)) + 2**20
    if shutil.disk_usage(output.parent).free < inputs._RESERVE + budget:
        raise RuntimeError("试听缓存磁盘空间不足。 Not enough space for the audio preview.")
    command = [ffmpeg, "-nostdin", "-v", "error", "-n", "-xerror", *media.LOCAL_INPUT,
               *([] if direct else ["-ss", "0.000"]), "-i", str(source), "-vn", "-sn", "-dn",
               "-map_metadata", "-1", "-map_chapters", "-1", *codec,
               "-fs", str(budget), "-movflags", "+faststart", str(output)]
    audio._run(command, min(1800, 60 + math.ceil(duration / 25)))


def prepare_audio(source: Path, cache: Path, ffmpeg: str) -> tuple[Path, float]:
    """Return a validated local M4A and its source duration, in seconds from playback zero."""
    if (source.suffix.lower() not in inputs.SUFFIXES or ".." in source.parts
            or str(source).replace("\\", "/").startswith("//") or ":" in str(source)[2:]):
        raise ValueError("请选择本地解说录像。 Select a local broadcast video.")
    source, cache = source.absolute(), cache.absolute()
    try:
        with _LOCK:
            identity = _source_key(source)
            target = cache / f"{identity}.m4a"
            _check_output(target)
            duration, direct = _broadcast(source, ffmpeg)
            if _playable(target, ffmpeg, duration):
                if _source_key(source) != identity:
                    raise ValueError("录播已更改，请重试。 The broadcast changed. Please retry.")
                return target, duration
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                staged = Path(tmp) / "preview.m4a"
                _render(source, staged, ffmpeg, duration, direct)
                if not _playable(staged, ffmpeg, duration):
                    raise RuntimeError("录播试听音轨不完整。 Incomplete audio preview.")
                if _source_key(source) != identity:
                    raise ValueError("录播已更改，请重试。 The broadcast changed. Please retry.")
                if not _playable(target, ffmpeg, duration):
                    staged.replace(target)
            return target, duration
    except (OSError, KeyError, TypeError, OverflowError, json.JSONDecodeError):
        raise RuntimeError("无法准备试听，请检查录像、磁盘和 FFmpeg。 Could not prepare audio preview.") from None
