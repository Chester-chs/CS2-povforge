"""Vertical 9:16 copies of finished videos, for short-video apps.

Two layouts share the 1080x1920 frame. "full" puts the whole game picture, HUD
and radar included, in the middle and only scales it down. "zoom" puts the
square around the crosshair in the middle at full size, and moves the CS2 radar
and the kill feed into the space above it. In both, the same picture, blurred
and darkened, fills the rest, a title sits at the top and timed lyrics below
the picture, above the area where phone apps put their own captions. The
crosshair of a first-person recording is always at the centre, so nothing needs
to be tracked.
"""
from __future__ import annotations

import functools
import os
import subprocess
import tempfile
from pathlib import Path

from .compose import ComposeSettings
from .lyrics import Line, _clock, _draw, filter_for
from .media import probe

SIZE = (1080, 1920)
ASPECTS = ("landscape", "portrait", "both")
LAYOUTS = ("full", "zoom")
TITLE_MAX = 60
SUB_MAX = 80
TEXT_WIDTH = 1000          # the widest line of text, in frame pixels
_BLUR = (270, 480)         # the background is blurred at a quarter size, then scaled up
ZOOM_TOP = (SIZE[1] - SIZE[0]) // 2     # where the zoomed square starts: 420
_HUD_Y, _HUD_H, _HUD_MARGIN = 180, 224, 30   # the row with the radar and the kill feed above it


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


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def zoom_parts(source: tuple[int, int], radar: tuple[int, int, int, int] | None) -> dict:
    """Crops of the source and where they go in the zoomed frame: (x, y, w, h) -> (x, y, w, h).

    The square around the crosshair fills the middle at 1080x1080. In the row above
    it the radar, when the recording has one, sits on the left, and the kill feed
    (right-aligned in CS2, below the team bar) takes the room left on the right.
    """
    w, h = source
    side = min(w, h)
    parts = {"square": ((w - side) // 2, (h - side) // 2, side, side), "square_at": (0, ZOOM_TOP, SIZE[0], SIZE[0])}
    kx, ky = round(w * 0.745), round(h * 0.062)
    kill = (kx, ky, w - round(w * 0.004) - kx, round(h * 0.25) - ky)
    room = SIZE[0] - 2 * _HUD_MARGIN
    if radar:
        scale = _HUD_H / radar[3]
        rw, rh = _even(radar[2] * scale), _even(radar[3] * scale)
        parts["radar"], parts["radar_at"] = radar, (_HUD_MARGIN, _HUD_Y, rw, rh)
        room -= rw + _HUD_MARGIN
    scale = min(_HUD_H / kill[3], room / kill[2])
    kw, kh = _even(kill[2] * scale), _even(kill[3] * scale)
    x = SIZE[0] - _HUD_MARGIN - kw if radar else (SIZE[0] - kw) // 2
    parts["kill"], parts["kill_at"] = kill, (x, _HUD_Y + (_HUD_H - kh) // 2, kw, kh)
    return parts


def graph(source: tuple[int, int], *, subtitle: str = "", inp: str = "[0:v]", out: str = "[vertical]",
          layout: str = "full", radar: tuple[int, int, int, int] | None = None) -> str:
    """A filter graph from the source picture ``inp`` to the vertical frame ``out``."""
    frame_w, frame_h = SIZE
    small_w, small_h = _BLUR
    background = (f"[vback]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,"
                  f"crop={small_w}:{small_h},gblur=sigma=9,eq=brightness=-0.16:saturation=0.85,"
                  f"scale={frame_w}:{frame_h}:flags=bicubic,setsar=1[vbg]")
    text = f",{subtitle}" if subtitle else ""
    if layout != "zoom":
        bw, bh, x, y = band(source)
        return ";".join([f"{inp}setsar=1,split=2[vback][vfront]", background,
                         f"[vfront]scale={bw}:{bh}:flags=lanczos,setsar=1[vfg]",
                         f"[vbg][vfg]overlay={x}:{y}:format=auto,format=yuv420p{text}{out}"])
    parts = zoom_parts(source, radar)
    names = ["square", "kill"] + (["radar"] if radar else [])
    chains = [f"{inp}setsar=1,split={len(names) + 1}[vback]" + "".join(f"[v{n}in]" for n in names), background]
    for n in names:
        cx, cy, cw, ch = parts[n]
        _, _, ow, oh = parts[n + "_at"]
        # The kill feed has no panel of its own in CS2: a thin frame shows where its crop ends.
        frame = ",drawbox=x=0:y=0:w=iw:h=ih:color=0x9aa0b0:t=2" if n == "kill" else ""
        chains.append(f"[v{n}in]crop={cw}:{ch}:{cx}:{cy},scale={ow}:{oh}:flags=lanczos{frame},setsar=1[v{n}]")
    below = "[vbg]"
    for i, n in enumerate(names):
        x, y, _, _ = parts[n + "_at"]
        last = i == len(names) - 1
        chains.append(f"{below}[v{n}]overlay={x}:{y}:format=auto"
                      + (f",format=yuv420p{text}{out}" if last else f"[vstep{i}]"))
        below = f"[vstep{i}]"
    return ";".join(chains)


def _starts_near(mask, length: int, near: int):
    """For each row of ``mask``: does a run of ``length`` set items start within ``near`` of its start?"""
    import numpy as np
    n = mask.shape[1]
    if length > n:
        return np.zeros(mask.shape[0], bool)
    sums = np.zeros((mask.shape[0], n + 1), np.int32)
    np.cumsum(mask, axis=1, out=sums[:, 1:])
    starts = np.arange(0, min(near, n - length) + 1)
    return ((sums[:, starts + length] - sums[:, starts]) == length).any(axis=1)


def find_radar(video: Path, ffmpeg: str, source: tuple[int, int], duration: float,
               samples: int = 10) -> tuple[int, int, int, int] | None:
    """The CS2 radar's box (x, y, w, h) in a recording, or None when it has none.

    The radar sits in the top-left corner and its size follows each player's HUD
    settings. Its frame lines stay put while the picture behind and inside it moves,
    so they are the long straight edges found in the same place on many frames. Its
    right edge is told from the team bar by the radar's shape, about 4:3.
    """
    import numpy as np
    w, h = source
    cw, ch = min(w, round(w / 3)), min(h, round(h * 0.45))
    if duration <= 0 or cw < 64 or ch < 64:
        return None
    rows, cols, downs = np.zeros(ch - 1), np.zeros(cw - 1), []
    for k in range(samples):
        at = duration * (0.04 + 0.92 * k / max(1, samples - 1))
        r = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1",
                            "-vf", f"crop={cw}:{ch}:0:0,format=gray", "-f", "rawvideo", "pipe:1"],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode or len(r.stdout) != cw * ch:
            continue
        g = np.frombuffer(r.stdout, np.uint8).reshape(ch, cw).astype(np.int16)
        across, down = np.abs(np.diff(g, axis=0)) > 10, np.abs(np.diff(g, axis=1)) > 10
        rows += _starts_near(across, round(w * 0.06), round(w * 0.015))
        cols += _starts_near(down.T, round(h * 0.08), round(h * 0.03))
        downs.append(down)
    if len(downs) < 2:
        return None
    top, left = int(np.argmax(rows[:max(2, round(h * 0.04))])), int(np.argmax(cols[:max(2, round(w * 0.02))]))
    low = top + round(h * 0.15)
    if rows[top] < 2 or cols[left] < 2 or low >= len(rows):
        return None
    bottom = low + int(np.argmax(rows[low:]))
    tall = bottom - top
    best, right = 0, None
    for c in range(left + int(tall * 1.2), min(len(cols), left + int(tall * 1.5) + 1)):
        hits = sum(bool(d[top + 3:bottom - 2, c].mean() >= 0.75) for d in downs)
        if hits > best:
            best, right = hits, c
    if rows[bottom] < 2 or right is None or best < 2:
        return None
    x0, y0 = max(0, left - 1), max(0, top - 1)
    return x0, y0, min(w, right + 3) - x0, min(h, bottom + 3) - y0


@functools.lru_cache(maxsize=16)
def _radar_cached(path: str, size: int, mtime: int, ffmpeg: str, source: tuple[int, int], duration: float):
    return find_radar(Path(path), ffmpeg, source, duration)


def radar_of(video: Path, ffmpeg: str, source: tuple[int, int], duration: float):
    """find_radar, remembered per file version: the cut editor asks again for every preview."""
    try:
        st = os.stat(video)
    except OSError:
        return None
    return _radar_cached(str(Path(video).resolve()), st.st_size, st.st_mtime_ns, ffmpeg, tuple(source), duration)


def _fitted(text: str, y: int, size: int, smallest: int) -> str:
    """A centred line that fits the frame: a smaller font first, then narrower letters."""
    from .overlay import font
    natural = font(size, cjk=True).getlength(text)
    if natural > TEXT_WIDTH:
        size = max(smallest, int(size * TEXT_WIDTH / natural))
    return _draw(text, SIZE[0] // 2, y, size, width=TEXT_WIDTH)


def subtitles(folder: Path, source: tuple[int, int], duration: float, *, title: str = "", sub: str = "",
              lines: list[Line] | tuple = (), layout: str = "full") -> str:
    """Write the title and lyrics for the frame; returns the ass filter, or "" when there is no text."""
    title, sub = clean_text(title, TITLE_MAX), clean_text(sub, SUB_MAX)
    if not title and not sub and not lines:
        return ""
    if layout == "zoom":     # the title stays above the radar row, the lyrics go below the square
        anchor, bottom = _HUD_Y + 30, ZOOM_TOP + SIZE[0]
    else:
        _, bh, _, top = band(source)
        bottom = top + bh
        # Above the picture when there is room; otherwise over its top, clear of the phone's status bar.
        anchor = top if top >= 300 else 330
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
    if title:
        rows.append(f"Dialogue: 1,0:00:00.00,{end},Title,,0,0,0,,"
                    + _fitted(title, anchor - (132 if sub else 100), 68, 44))
    if sub:
        rows.append(f"Dialogue: 1,0:00:00.00,{end},Sub,,0,0,0,," + _fitted(sub, anchor - (62 if title else 100), 40, 30))
    # Below the picture, above the captions and buttons apps draw over the bottom of the frame.
    low = bottom - (14 if layout == "zoom" else 0) if bottom <= 1560 else 1440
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
           s: ComposeSettings, *, title: str = "", sub: str = "", lines=(), layout: str = "full") -> None:
    """The vertical video from a reel's joined picture and its finished sound."""
    radar = find_radar(picture, s.ffmpeg, source, duration) if layout == "zoom" else None
    with tempfile.TemporaryDirectory(dir=work, prefix="vertical-") as folder:
        text = subtitles(Path(folder), source, duration, title=title, sub=sub, lines=lines, layout=layout)
        _run([s.ffmpeg, "-y", "-loglevel", "error", "-i", str(picture), "-i", str(sound),
              "-filter_complex", graph(source, subtitle=text, layout=layout, radar=radar), "-map", "[vertical]",
              "-map", "1:a",
              *_video_args(s), "-c:a", "copy", "-movflags", "+faststart", str(out)])


def convert(video: Path, out: Path, work: Path, s: ComposeSettings, *, title: str = "", sub: str = "",
            layout: str = "full") -> None:
    """A vertical copy of a finished video, with the same sound and the same markers.

    The copy keeps the video's events and cut points, without the links to the
    original recordings: those hold landscape pictures that would not fit the frame.
    """
    from . import video_index
    info = probe(video, s.ffmpeg)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    source = (info.width, info.height)
    radar = find_radar(video, s.ffmpeg, source, info.duration) if layout == "zoom" else None
    with tempfile.TemporaryDirectory(dir=work, prefix="vertical-") as folder:
        text = subtitles(Path(folder), source, info.duration, title=title, sub=sub, layout=layout)
        _run([s.ffmpeg, "-y", "-loglevel", "error", "-i", str(video),
              "-filter_complex", graph(source, subtitle=text, layout=layout, radar=radar), "-map", "[vertical]",
              "-map", "0:a?", *_video_args(s), "-c:a", "copy", "-movflags", "+faststart", str(out)])
    data = video_index.read_data(video, work)
    if data:
        video_index.write(out, data.get("events", []), cuts=landscape_free(data.get("cuts")))


def landscape_free(cuts):
    """Cut points without links back to the landscape recordings."""
    if not isinstance(cuts, list):
        return None
    return [{k: v for k, v in cut.items() if k != "tail"} for cut in cuts if isinstance(cut, dict)]
