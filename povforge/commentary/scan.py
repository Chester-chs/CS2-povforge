"""Read the broadcast clock sparsely, then check the kill feed near predicted events."""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np

from ..fsutil import atomic_write_text
from ..media import LOCAL_INPUT
from .hud import parse_hud
from .model import Box, Observation

# Source rectangles and output size independent of native resolution. Avoid both
# the broadcaster watermark at the very top and the lower player panels.
BOARD = (0.385, 0.042, 0.615, 0.139, 442, 106)
FEED = (0.62, 0.06, 1.0, 0.33, 730, 292)


class Reader:
    def __init__(self, path: Path, ffmpeg: str, players: tuple[str, ...]):
        self.path = path
        self.ffmpeg = ffmpeg
        self.players = players
        try:
            from rapidocr import RapidOCR
        except ImportError as exc:
            raise RuntimeError("Install POVForge's RapidOCR and ONNX Runtime dependencies.") from exc
        self.engine = RapidOCR(params={
            "Global.use_cls": False, "Global.log_level": "error",
            "EngineConfig.onnxruntime.intra_op_num_threads": 4,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            "EngineConfig.onnxruntime.enable_cpu_mem_arena": True,
            "Det.limit_type": "max", "Det.limit_side_len": 576,
        })

    def observe(self, at, frame, region):
        x, y, right, bottom, w, h = region
        result = self.engine(frame, use_cls=False)
        boxes = []
        if result.boxes is not None:
            for quad, text, confidence in zip(result.boxes, result.txts, result.scores):
                left, top = quad.min(axis=0)
                end, low = quad.max(axis=0)
                boxes.append(Box(text, float(confidence), x + float(left) * (right-x)/w,
                                 y + float(top) * (bottom-y)/h, x + float(end) * (right-x)/w,
                                 y + float(low) * (bottom-y)/h))
        return parse_hud(at, boxes, self.players)

    def frames(self, region, start: float, seconds: float, step: float, *, keys=False):
        """Read one bounded batch with actual PTS even on variable frame rate video."""
        x, y, right, bottom, w, h = region
        vf = (f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{step})',"
              f"crop=iw*{right-x}:ih*{bottom-y}:iw*{x}:ih*{y},scale={w}:{h},showinfo=checksum=0")
        # Limit the input before showinfo, so decoded and logged frames agree.
        command = [self.ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
                   *LOCAL_INPUT, "-ss", str(start), "-t", str(seconds), "-threads", "4"]
        if keys:
            command.extend(["-discard", "nokey"])
        limit = math.ceil(seconds / step) + 2
        command += ["-i", str(self.path), "-map", "0:V:0", "-an", "-vf", vf,
                    "-fps_mode", "passthrough", "-frames:v", str(limit), "-pix_fmt", "bgr24",
                    "-f", "rawvideo", "pipe:1"]
        try:
            result = subprocess.run(command, capture_output=True, check=True, timeout=150,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError("无法解码解说录像。 Failed to read broadcast frames.") from None
        stamps = re.findall(rb"\[Parsed_showinfo_\d+ [^\]]*\]\s+n:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([0-9.eE+-]+)",
                            result.stderr)
        frames = np.frombuffer(result.stdout, np.uint8).reshape(-1, h, w, 3)
        if len(stamps) < len(frames):
            raise RuntimeError("Incomplete broadcast frame timestamps.")
        return [(start + float(t), image) for t, image in zip(stamps, frames)]

    def scoreboard(self, duration: float, cache: Path, log) -> list[Observation]:
        if cache.is_file() and cache.stat().st_size < 8_000_000:
            try:
                rows = json.loads(cache.read_text(encoding="utf-8"))
                if not isinstance(rows, list) or not rows:
                    raise ValueError
                cached = []
                for t, s, c, n in rows:
                    if not (type(t) in (int, float) and 0 <= t < duration and (n or s)
                            and type(c) is int and 0 < c <= 115
                            and (n is None or type(n) is int and 1 <= n <= 99)
                            and (s is None or isinstance(s, list) and len(s) == 2
                                 and all(type(v) is int and 0 <= v <= 99 for v in s))):
                        raise ValueError
                    cached.append(Observation(t, tuple(s) if s else None, c, number=n))
                return cached
            except (ValueError, OSError, TypeError, RecursionError):
                pass
        rows = []
        for start in range(0, math.ceil(duration), 240):
            seconds = min(240, duration-start)
            # Most 1080p recordings have a keyframe every 2-10 seconds.
            frames = self.frames(BOARD, start, seconds, 9, keys=True)
            if len(frames) < seconds / 20:
                frames = self.frames(BOARD, start, seconds, 6)
            for at, frame in frames:
                obs = self.observe(at, frame, BOARD)
                if not obs.replay and (obs.score or obs.number) and obs.clock:
                    rows.append(obs)
            log(f"Broadcast clock {min(100, round((start+seconds)*100/duration))}% ({len(rows)})")
        if rows:
            atomic_write_text(cache, json.dumps([(r.at, r.score, r.clock, r.number) for r in rows]))
        return rows
