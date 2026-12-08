"""Vertical 9:16 copies of finished videos, for short-video apps.

The whole game picture, HUD and radar included, sits in the middle of a
1080x1920 frame. Above and below it, the same picture, blurred and darkened,
fills the frame. A title sits above the picture and timed lyrics below it,
above the area where phone apps put their own captions. The crosshair of a
first-person recording is always at the centre, so nothing needs to be
tracked or cropped: the picture is only scaled down, never up.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .compose import ComposeSettings
from .lyrics import Line, _clock, _draw, filter_for
from .media import probe

SIZE = (1080, 1920)
ASPECTS = ("landscape", "portrait", "both")
TITLE_MAX = 60
SUB_MAX = 80
TEXT_WIDTH = 1000          # the widest line of text, in frame pixels
_BLUR = (270, 480)         # the background is blurred at a quarter size, then scaled up


def clean_text(value, limit: int) -> str:
    """One line of plain text: no control characters or line breaks, at most ``limit`` characters."""
    if not isinstance(value, str):
        return ""
    text = "".join(c if c.isprintable() else " " for c in value)
    return " ".join(text.split())[:limit]


def suffix(lang: str) -> str:
    """Added to the file name of a vertical copy."""
    return " 竖屏" if lang == "zh" else " (vertical)"


def band(source: tuple[int, int]) -> tuple[int, int, int, int]:
    """Width, height, x and y of the source picture inside the frame. Sizes are even."""
    w, h = source
    if w < 1 or h < 1:
        raise ValueError("Invalid video size.")
    frame_w, frame_h = SIZE
    if w * frame_h >= h * frame_w:
        bw, bh = frame_w, max(2, round(frame_w * h / w / 2) * 2)
    else:
        bw, bh = max(2, round(frame_h * w / h / 2) * 2), frame_h
    return bw, bh, (frame_w - bw) // 2, (frame_h - bh) // 2


def graph(source: tuple[int, int], *, subtitle: str = "", inp: str = "[0:v]", out: str = "[vertical]") -> str:
    """A filter graph from the source picture ``inp`` to the vertical frame ``out``."""
    bw, bh, x, y = band(source)
    frame_w, frame_h = SIZE
    small_w, small_h = _BLUR
    background = (f"[vback]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,"
                  f"crop={small_w}:{small_h},gblur=sigma=9,eq=brightness=-0.16:saturation=0.85,"
                  f"scale={frame_w}:{frame_h}:flags=bicubic,setsar=1[vbg]")
    finish = f"[vbg][vfg]overlay={x}:{y}:format=auto,format=yuv420p" + (f",{subtitle}" if subtitle else "")
    return ";".join([f"{inp}setsar=1,split=2[vback][vfront]", background,
                     f"[vfront]scale={bw}:{bh}:flags=lanczos,setsar=1[vfg]", finish + out])


def _fitted(text: str, y: int, size: int, smallest: int) -> str:
    """A centred line that fits the frame: a smaller font first, then narrower letters."""
    from .overlay import font
    natural = font(size, cjk=True).getlength(text)
    if natural > TEXT_WIDTH:
        size = max(smallest, int(size * TEXT_WIDTH / natural))
    return _draw(text, SIZE[0] // 2, y, size, width=TEXT_WIDTH)


def subtitles(folder: Path, source: tuple[int, int], duration: float, *, title: str = "", sub: str = "",
              lines: list[Line] | tuple = ()) -> str:
    """Write the title and lyrics for the frame; returns the ass filter, or "" when there is no text."""
    title, sub = clean_text(title, TITLE_MAX), clean_text(sub, SUB_MAX)
    if not title and not sub and not lines:
        return ""
    _, bh, _, top = band(source)
    bottom = top + bh
    rows = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {SIZE[0]}", f"PlayResY: {SIZE[1]}",
        "ScaledBorderAndShadow: yes", "WrapStyle: 2", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Title,Microsoft YaHei,68,&H00FFFFFF,&H00FFFFFF,&H28101218,&H70000000,"
        "-1,0,0,0,100,100,0,0,1,3,1.6,5,0,0,0,1",
        "Style: Sub,Microsoft YaHei,40,&H00E6E6E6,&H00E6E6E6,&H28101218,&H70000000,"
        "0,0,0,0,100,100,0,0,1,2.4,1.2,5,0,0,0,1",
        "Style: Lyric,Microsoft YaHei,46,&H00FFFFFF,&H00FFFFFF,&H24101218,&H70000000,"
        "-1,0,0,0,100,100,0,0,1,2.4,1.2,5,0,0,0,1", "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    end = _clock(max(duration, 0.01))
    # Above the picture when there is room; otherwise over its top, clear of the phone's status bar.
    anchor = top if top >= 300 else 330
    if title:
        rows.append(f"Dialogue: 1,0:00:00.00,{end},Title,,0,0,0,,"
                    + _fitted(title, anchor - (132 if sub else 100), 68, 44))
    if sub:
        rows.append(f"Dialogue: 1,0:00:00.00,{end},Sub,,0,0,0,," + _fitted(sub, anchor - (62 if title else 100), 40, 30))
    # Below the picture, above the captions and buttons apps draw over the bottom of the frame.
    low = bottom if bottom <= 1560 else 1440
    for line in lines:
        begin, finish = _clock(line.start), _clock(line.end)
        if begin == finish:
            continue
        cue = line.cue
        prefix = f"Dialogue: 0,{begin},{finish},Lyric,,0,0,0,,"
        rows.append(prefix + _fitted(cue.original, low + (84 if cue.translation else 100), 46, 32))
        if cue.translation:
            rows.append(prefix + _fitted(cue.translation, low + 142, 40, 28))
    file = Path(folder) / "vertical.ass"
    file.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return filter_for(file)


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        tail = "\n".join((r.stderr or "").strip().splitlines()[-6:])
        raise RuntimeError(f"FFmpeg failed while making the vertical video: {tail}")


def _video_args(s: ComposeSettings) -> list[str]:
    return ["-c:v", "libx264", "-crf", str(s.crf), "-preset", s.preset, "-pix_fmt", "yuv420p"]


def encode(picture: Path, sound: Path, out: Path, work: Path, source: tuple[int, int], duration: float,
           s: ComposeSettings, *, title: str = "", sub: str = "", lines=()) -> None:
    """The vertical video from a reel's joined picture and its finished sound."""
    with tempfile.TemporaryDirectory(dir=work, prefix="vertical-") as folder:
        text = subtitles(Path(folder), source, duration, title=title, sub=sub, lines=lines)
        _run([s.ffmpeg, "-y", "-loglevel", "error", "-i", str(picture), "-i", str(sound),
              "-filter_complex", graph(source, subtitle=text), "-map", "[vertical]", "-map", "1:a",
              *_video_args(s), "-c:a", "copy", "-movflags", "+faststart", str(out)])


def convert(video: Path, out: Path, work: Path, s: ComposeSettings, *, title: str = "", sub: str = "") -> None:
    """A vertical copy of a finished video, with the same sound and the same markers.

    The copy keeps the video's events and cut points, without the links to the
    original recordings: those hold landscape pictures that would not fit the frame.
    """
    from . import video_index
    info = probe(video, s.ffmpeg)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, prefix="vertical-") as folder:
        text = subtitles(Path(folder), (info.width, info.height), info.duration, title=title, sub=sub)
        _run([s.ffmpeg, "-y", "-loglevel", "error", "-i", str(video),
              "-filter_complex", graph((info.width, info.height), subtitle=text), "-map", "[vertical]",
              "-map", "0:a?", *_video_args(s), "-c:a", "copy", "-movflags", "+faststart", str(out)])
    data = video_index.read_data(video, work)
    if data:
        video_index.write(out, data.get("events", []), cuts=landscape_free(data.get("cuts")))


def landscape_free(cuts):
    """Cut points without links back to the landscape recordings."""
    if not isinstance(cuts, list):
        return None
    return [{k: v for k, v in cut.items() if k != "tail"} for cut in cuts if isinstance(cut, dict)]
