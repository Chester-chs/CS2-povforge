"""Small helpers around ffprobe."""

from __future__ import annotations

import json
import subprocess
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
    import math
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("Frame rate must be positive and finite.")
    return min(fps, 240)


def ffprobe_for(ffmpeg: str) -> str:
    """ffprobe next to the configured ffmpeg ("ffmpeg" -> "ffprobe")."""
    p = Path(ffmpeg)
    if p.parent == Path("."):
        return "ffprobe"
    return str(p.with_name(p.name.lower().replace("ffmpeg", "ffprobe")))


@dataclass
class VideoInfo:
    width: int
    height: int
    duration: float
    frames: int
    fps: float = 0.0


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
