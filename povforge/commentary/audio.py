"""Mix isolated commentary over the game audio of a temporary reel cut."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

from ..compose import AUDIO_RATE
from ..media import LOCAL_INPUT, ffprobe_for


def _run(command: list[str], timeout: int) -> bytes:
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=True, timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except subprocess.TimeoutExpired:
        raise RuntimeError("Timed out processing broadcast audio.") from None
    except subprocess.CalledProcessError:
        raise RuntimeError("Could not read or encode the local broadcast audio.") from None


def _probe(path: Path, ffmpeg: str) -> dict:
    data = _run([ffprobe_for(ffmpeg), "-v", "error", *LOCAL_INPUT, "-show_entries",
                 "stream=index,codec_type,start_time,duration,nb_frames,channels,sample_rate:"
                 "stream_disposition=default,attached_pic:format=start_time,format_name",
                 "-of", "json", str(path)], 30)
    return json.loads(data)


def _video(tracks: list[dict]) -> dict:
    for track in tracks:
        if track["codec_type"] == "video" and not track.get("disposition", {}).get("attached_pic"):
            return track
    raise ValueError("没有可播放的视频轨道。 No playable video track.")


def _audio(tracks: list[dict]) -> dict | None:
    audio = [t for t in tracks if t["codec_type"] == "audio"]
    if not audio:
        return None
    return next((t for t in audio if t.get("disposition", {}).get("default")), audio[0])


def validate_broadcast(source: Path, ffmpeg: str) -> None:
    """Check the locally resolved VOD before starting expensive processing."""
    if str(source).startswith(("\\\\", "//")) or not source.is_file():
        raise ValueError("请选择本地解说录像。 Select a local broadcast video.")
    tracks = _probe(source.resolve(), ffmpeg).get("streams", [])
    _video(tracks)
    audio = _audio(tracks)
    if not audio or not audio.get("channels") or not int(audio.get("sample_rate") or 0):
        raise ValueError("解说录像缺少可用音轨。 No playable broadcast audio track.")


def _mix_filter(voice: dict, game: dict | None, duration: float) -> str:
    samples = round(duration * AUDIO_RATE)
    available = round(float(voice.get("duration") or 0) * AUDIO_RATE)
    # A frame boundary or resampling can change the duration slightly. Never
    # fill a substantial gap with the game or silently drop a long voice tail.
    pad = min(AUDIO_RATE // 20, samples // 20)
    if not available or abs(available - samples) > pad:
        raise ValueError("解说人声与片段时长不符。 Voice duration does not match the cut.")
    end = min(available, samples)
    fade = min(AUDIO_RATE // 20, end // 4)
    filters = (f"[1:{voice['index']}]aresample={AUDIO_RATE},pan=stereo|c0=c0|c1=c0,"
               f"asetpts=N/SR/TB,afade=t=in:ns={fade},afade=t=out:ss={end - fade}:ns={fade},"
               f"apad=pad_len={pad},atrim=end_sample={samples}")
    if game:
        # Keep the same reduced game level as the reel editor. The voice is
        # first so the game cannot mask a truncated voice file at verification.
        filters += (f"[voice];[0:{game['index']}]aresample={AUDIO_RATE}:first_pts=0,"
                    "aformat=channel_layouts=stereo,volume=0.35[game];"
                    "[voice][game]amix=inputs=2:duration=first:normalize=0")
    return filters + ",alimiter=limit=0.90:level=0:latency=1[mix]"


def mix_voice(piece: Path, voice: Path, ffmpeg: str) -> None:
    """Mix a time-aligned mono WAV into the app-generated cut, never the VOD."""
    if piece.is_symlink() or not piece.is_file() or not voice.is_file() or piece.samefile(voice):
        raise ValueError("The cut and voice must be separate local files.")
    piece, voice = piece.resolve(), voice.resolve()
    cut = _probe(piece, ffmpeg)
    video = _video(cut.get("streams", []))
    duration = float(video.get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("The cut needs a known video duration.")
    # A cut starting between frames can leave the picture a frame behind
    # the original audio. Remove this gap before concatenating the new cuts.
    start = float(cut.get("format", {}).get("start_time") or 0)
    shift = start - float(video.get("start_time") or start)
    speech = _probe(voice, ffmpeg)
    track = _audio(speech.get("streams", []))
    if speech.get("format", {}).get("format_name") != "wav" or not track or track.get("channels") != 1:
        raise ValueError("需要已分离的单声道人声。 Expected an isolated mono WAV.")
    filters = _mix_filter(track, _audio(cut["streams"]), duration)

    fd, name = tempfile.mkstemp(dir=piece.parent, prefix=".commentary-", suffix=".mp4")
    os.close(fd)
    staged = Path(name)
    try:
        _run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-y",
              *LOCAL_INPUT, "-itsoffset", f"{shift:.9f}", "-i", str(piece),
              *LOCAL_INPUT, "-i", str(voice), "-filter_complex", filters,
              "-map", f"0:{video['index']}", "-map", "[mix]",
              "-map_metadata", "-1", "-map_chapters", "-1",
              "-c:v", "copy", "-video_track_timescale", "90000",
              "-c:a", "aac", "-b:a", "192k", "-ar", str(AUDIO_RATE), "-ac", "2",
              str(staged)], 180)
        tracks = _probe(staged, ffmpeg).get("streams", [])
        if _video(tracks).get("nb_frames") != video.get("nb_frames"):
            raise RuntimeError("The broadcast audio pass changed the video frame count.")
        actual = float((_audio(tracks) or {}).get("duration") or 0)
        if not math.isclose(actual, duration, abs_tol=0.001):
            raise ValueError("The mixed audio does not cover the full cut.")
        staged.replace(piece)
    finally:
        staged.unlink(missing_ok=True)
