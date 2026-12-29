"""Effects for highlight reels: an opening, transitions between the moments,
kill moments (slow motion, punch zoom, flash, shake), a colour look, cinema
bars, an ending and background music. All chosen before recording, applied
when the reel is put together.

The reel is put together in three steps. Only optional timed lyrics need
another picture encode after the final music start has been chosen.

1. each moment is cut from its recording with its effects; its picture goes
   into up to three files (the head and the tail that take part in a
   transition, and the body in between), its sound into a WAV file;
2. each transition is made from the tail of one moment and the head of the next;
3. the picture files are joined without re-encoding, the sound is joined (with
   cross-fades where the pictures cross) and mixed with the music in one go,
   and both are put together.

Only FFmpeg filters are used (xfade, zoompan, eq, colorbalance, tpad, ...).
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .compose import AUDIO_RATE, ComposeSettings, concat_line
from .media import LOCAL_INPUT, ffprobe_for, frame_window, probe
from .camera import normalize_camera
from .cut_rules import PACES     # pace name -> seconds (before, after); None = the settings

# --- the choices ----------------------------------------------------------------

# name in the app -> FFmpeg xfade transition
TRANSITIONS = {
    "cut": None,            # straight cut
    "flash": "fadewhite",   # flash to white
    "black": "fadeblack",   # dip to black
    "dissolve": "fade",     # cross-dissolve
    "slide": "slideleft",   # push
    "wipe": "wipeleft",
    "zoom": "zoomin",
    "blur": "hblur",
    "pixel": "pixelize",
}

# Only fast filters here (LUT based): colorbalance would slow the reel down several times.
GRADES = {
    "none": "",
    "vivid": "eq=contrast=1.08:saturation=1.35",
    "cinematic": ("eq=contrast=1.1:saturation=0.85,"
                  "curves=r='0/0 0.5/0.52 1/1':g='0/0 0.5/0.5 1/0.98':b='0/0.06 0.5/0.48 1/0.92',vignette=PI/5"),
    "cool": "eq=saturation=1.08,lutyuv=u='clip(val+6,0,255)':v='clip(val-4,0,255)'",
    "warm": "eq=saturation=1.08,lutyuv=u='clip(val-5,0,255)':v='clip(val+5,0,255)'",
    "bw": "hue=s=0,eq=contrast=1.2",
    "match": None,          # matched to a reference video, see grade_filter()
}

INTROS = ("none", "fade", "title")
OUTROS = ("none", "fade", "freeze", "card")
KILL_SCOPES = ("all", "last", "final")
GAME_AUDIO = ("keep", "low", "mute")

DEFAULTS: dict = {
    "intro": "none", "intro_text": "", "intro_sub": "", "intro_seconds": 2.5,
    "transition": "cut", "transition_seconds": 0.4, "transitions": {},
    "kill_slowmo": False, "slowmo_speed": 0.5, "kill_zoom": False, "kill_flash": False,
    "kill_shake": False, "kill_scope": "all",
    "kill_counter": False,
    "skip_quiet": False,      # leave out long stretches without a kill (cut_rules.without_quiet)
    "grade": "none", "grade_match": None, "letterbox": False,
    "outro": "none", "outro_text": "", "outro_seconds": 2.0,
    "music": "", "music_volume": 0.8, "music_start": 0.0, "music_sync": False, "game_audio": "keep",
    "lyrics": "",
    "pace": "normal",
    "camera": normalize_camera(None),
}

# Looks are not made up here: the app only offers "no effects" and the styles the
# user copied from finished videos (style.py), kept in their settings.
PRESETS: dict[str, dict] = {"plain": {}}


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(x) else min(hi, max(lo, x))


def normalize(fx: dict | None) -> dict:
    """The effects with every setting present and in range (unknown keys dropped)."""
    fx = dict(fx or {})
    out = dict(DEFAULTS)
    for k in DEFAULTS:
        if k in fx and fx[k] is not None:
            out[k] = fx[k]
    pick = lambda k, ok: out[k] if out[k] in ok else DEFAULTS[k]  # noqa: E731
    out["intro"], out["outro"] = pick("intro", INTROS), pick("outro", OUTROS)
    out["transition"] = pick("transition", TRANSITIONS)
    out["grade"] = pick("grade", GRADES)
    out["kill_scope"], out["game_audio"] = pick("kill_scope", KILL_SCOPES), pick("game_audio", GAME_AUDIO)
    out["pace"] = pick("pace", PACES)
    out["camera"] = normalize_camera(out["camera"])
    out["transitions"] = {str(int(k)): v for k, v in dict(out["transitions"] or {}).items()
                          if str(k).lstrip("-").isdigit() and v in TRANSITIONS}
    for k in ("kill_slowmo", "kill_zoom", "kill_flash", "kill_shake", "letterbox", "music_sync"):
        out[k] = bool(out[k])
    for k in ("kill_counter", "skip_quiet"):
        out[k] = out[k] is True
    out["intro_seconds"] = _num(out["intro_seconds"], 1.0, 6.0, 2.5)
    out["outro_seconds"] = _num(out["outro_seconds"], 1.0, 6.0, 2.0)
    out["transition_seconds"] = _num(out["transition_seconds"], 0.1, 1.5, 0.4)
    out["slowmo_speed"] = _num(out["slowmo_speed"], 0.2, 0.8, 0.5)
    out["music_volume"] = _num(out["music_volume"], 0.0, 1.5, 0.8)
    out["music_start"] = _num(out["music_start"], 0.0, 3600.0, 0.0)
    for k in ("intro_text", "intro_sub", "outro_text", "music"):
        out[k] = str(out[k] or "")
    if not out["music"] or not isinstance(out["lyrics"], str):
        out["lyrics"] = ""
    gm = out["grade_match"]
    out["grade_match"] = ({k: float(gm[k]) for k in ("sat", "luma", "spread", "u", "v") if k in gm}
                          if isinstance(gm, dict) else None)
    if out["grade"] == "match" and not out["grade_match"]:
        out["grade"] = "none"
    return out


def for_event_reel(fx: dict | None) -> dict:
    """Event modes expose audio and victim replays, without hidden highlight styles."""
    source = normalize(fx)
    return normalize({k: source[k] for k in (
        "camera", "music", "music_volume", "music_start", "music_sync", "lyrics", "game_audio", "kill_counter",
        "skip_quiet")})


class MissingMusic(ValueError, FileNotFoundError):
    """The chosen background track is gone."""


def check_music(fx: dict | None) -> None:
    """Stop before recording when the chosen background music is gone, instead of
    quietly publishing a reel without it."""
    options = normalize(fx)
    music = options["music"]
    if music and not Path(music).is_file():
        # ValueError: the CLI reports it as a readable "Error: ..." line for the app.
        raise MissingMusic(
            f"找不到背景音乐文件（可能已移动、改名或删除）：{music}。请重新选择音乐或去掉音乐后再录制。 "
            f"Background music not found (moved, renamed or deleted?): {music}. "
            "Choose the music again, or remove it, then record again.")
    if options["lyrics"]:
        from .lyrics import parse
        parse(options["lyrics"])


def is_plain(fx: dict | None) -> bool:
    """Nothing chosen (what is cut out aside): the reel is joined the quick way, as before."""
    fx = normalize(fx)
    fx["pace"], fx["skip_quiet"] = DEFAULTS["pace"], False
    if not fx["music"]:
        fx["music_sync"] = False
    camera = fx["camera"]
    if not camera["victim"]:
        fx["camera"] = normalize_camera(None)
    return fx == normalize({})


def pace_seconds(fx: dict, before: float, after: float) -> tuple[float, float]:
    """Seconds kept before the first kill and after the last of each moment."""
    return PACES.get(normalize(fx)["pace"]) or (before, after)


# --- a moment and its timing -------------------------------------------------------

@dataclass
class Moment:
    clip: Path
    start: float                      # seconds into the clip
    end: float
    kills: list[float] = field(default_factory=list)   # seconds from ``start``
    events: list[dict] = field(default_factory=list)
    game: tuple[int, int] | None = None      # recorded CS2 window, or the whole output frame
    fit: str = "pad"
    keyboard: Path | None = None
    strict: bool = False             # enforce the selected source frames before any effect

    def counter_position(self, size: tuple[int, int]) -> tuple[float, float, float] | None:
        """Radar-relative x, y and game height in output pixels. None keeps the original drawtext."""
        w, h = size
        gw, gh = self.game or size
        if self.fit == "stretch" and (gw, gh) != size:
            return None
        if w * 9 == h * 16 and gw * h == gh * w:
            return None
        # The native HUD scales with height and starts at the left edge of the game picture.
        width, height = min(w, h * gw / gh), min(h, w * gh / gw)
        return (w - width) / 2 + 0.112 * 16 / 9 * height, (h - height) / 2 + 0.34 * height, height

    @property
    def length(self) -> float:
        return self.end - self.start


def chosen_kills(moments: list[Moment], scope: str) -> list[list[float]]:
    """The kills each moment's kill effects are applied to."""
    out = [sorted(k for k in m.kills if 0 <= k <= m.length) for m in moments]
    if scope == "final":
        final = next((i for i in range(len(out) - 1, -1, -1) if out[i]), -1)
        return [ks[-1:] if i == final else [] for i, ks in enumerate(out)]
    if scope == "last":
        return [ks[-1:] for ks in out]
    return out


SLOW_BEFORE, SLOW_AFTER = 0.30, 0.25


def time_map(length: float, kills: list[float], speed: float | None) -> list[tuple[float, float, float]]:
    """(from, to, speed) pieces covering the moment: slowed around each kill."""
    if not speed or not kills:
        return [(0.0, length, 1.0)]
    slow: list[list[float]] = []
    for k in sorted(kills):
        a, b = max(0.0, k - SLOW_BEFORE), min(length, k + SLOW_AFTER)
        if b <= a:
            continue
        if slow and a <= slow[-1][1]:
            slow[-1][1] = max(slow[-1][1], b)
        else:
            slow.append([a, b])
    out, t = [], 0.0
    for a, b in slow:
        if a > t + 1e-3:
            out.append((t, a, 1.0))
        out.append((a, b, speed))
        t = b
    if length > t + 1e-3:
        out.append((t, length, 1.0))
    return out


def mapped(t: float, parts: list[tuple[float, float, float]]) -> float:
    """Where a moment's time ``t`` ends up after the slow motion."""
    off = 0.0
    for a, b, s in parts:
        if t <= b:
            return off + (max(t, a) - a) / s
        off += (b - a) / s
    return off


def mapped_length(parts) -> float:
    return sum((b - a) / s for a, b, s in parts)


# --- filters -------------------------------------------------------------------------

def _f(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".") or "0"


def setpts_expr(parts) -> str:
    """Piecewise time stretch for setpts (T = input seconds)."""
    if len(parts) == 1 and parts[0][2] == 1.0:
        return "PTS-STARTPTS"
    expr, off = "", 0.0
    pieces = []
    for a, b, s in parts:
        pieces.append((b, f"{_f(off)}+(T-{_f(a)})/{_f(s)}"))
        off += (b - a) / s
    expr = pieces[-1][1]
    for b, e in reversed(pieces[:-1]):
        expr = f"if(lt(T,{_f(b)}),{e},{expr})"
    return f"({expr})/TB"


def atempo_chain(speed: float) -> str:
    """atempo takes 0.5..2 per step; chain steps for slower speeds."""
    steps = []
    while speed < 0.5 - 1e-9:
        steps.append(0.5)
        speed /= 0.5
    steps.append(speed)
    return ",".join(f"atempo={_f(s)}" for s in steps if abs(s - 1.0) > 1e-9) or "anull"


def _pulse_sum(kills: list[float], var: str, rise: float, fall: float) -> str:
    """Sum of quick-rise, slow-fall pulses at the kills (peak 1 at each kill)."""
    terms = [f"if(lt({var},{_f(k)}),exp(-pow(({var}-{_f(k)})/{_f(rise)},2)),exp(-({var}-{_f(k)})/{_f(fall)}))"
             for k in kills]
    return "+".join(terms) or "0"


def _after_sum(kills: list[float], var: str, fall: float) -> str:
    terms = [f"gte({var},{_f(k)})*exp(-({var}-{_f(k)})/{_f(fall)})" for k in kills]
    return "+".join(terms) or "0"


ZOOM_AMOUNT, SHAKE_AMOUNT, FLASH_AMOUNT = 0.12, 0.016, 0.32


def zoom_shake_filter(kills: list[float], zoom: bool, shake: bool, size: tuple[int, int], fps: int) -> str:
    if not kills or not (zoom or shake):
        return ""
    z_terms = []
    if zoom:
        z_terms.append(f"{ZOOM_AMOUNT}*min(1,{_pulse_sum(kills, 'it', 0.06, 0.22)})")
    env = f"min(1,{_after_sum(kills, 'it', 0.14)})"
    if shake:
        # Oscillate the scale to jolt the gameplay around the fixed HUD corner.
        z_terms.append(f"{2.6 * SHAKE_AMOUNT:.4f}*{env}*(1+0.35*sin(2*PI*23*it))")
    z = "1+" + "+".join(z_terms)
    w, h = size
    return f"zoompan=z='{z}':x=0:y=0:d=1:s={w}x{h}:fps={fps}"


def flash_filter(kills: list[float]) -> str:
    if not kills:
        return ""
    return f"eq=brightness='min(0.5,{FLASH_AMOUNT}*({_after_sum(kills, 't', 0.08)}))':eval=frame"


def grade_filter(fx: dict, source_stats: dict | None = None) -> str:
    """The colour look. ``match`` scales saturation and contrast, and shifts
    brightness and tint, so the moments' averages come out like the reference's."""
    g = fx["grade"]
    if g != "match":
        return GRADES.get(g, "")
    ref, src = fx.get("grade_match") or {}, source_stats or {}
    if not ref or not src:
        return ""
    sat = min(2.0, max(0.3, ref["sat"] / max(src["sat"], 1.0)))
    con = min(1.6, max(0.6, ref["spread"] / max(src["spread"], 1.0)))
    luma_after = (src["luma"] - 128) * con + 128
    bri = min(0.3, max(-0.3, (ref["luma"] - luma_after) / 255))
    du = ref["u"] - ((src["u"] - 128) * sat + 128)
    dv = ref["v"] - ((src["v"] - 128) * sat + 128)
    out = f"eq=contrast={_f(con)}:brightness={_f(bri)}:saturation={_f(sat)}"
    if abs(du) >= 1 or abs(dv) >= 1:
        out += f",lutyuv=u='clip(val+{_f(du)},0,255)':v='clip(val+{_f(dv)},0,255)'"
    return out


def letterbox_filter(size: tuple[int, int], *, gameplay: bool = True) -> str:
    w, h = size
    bar = int(round(h * (1 - (w / h) / 2.35) / 2 / 2)) * 2      # 2.35:1, even number of rows
    if bar <= 0:
        return ""
    if gameplay:
        # Fit the complete game frame inside the matte so it also contains the HUD.
        return f"scale=-2:{h - 2 * bar},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    return (f"drawbox=x=0:y=0:w=iw:h={bar}:color=black:t=fill,"
            f"drawbox=x=0:y=ih-{bar}:w=iw:h={bar}:color=black:t=fill")


# --- running FFmpeg ----------------------------------------------------------------

def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        tail = "\n".join((r.stderr or "").strip().splitlines()[-6:])
        raise RuntimeError(f"FFmpeg failed: {tail}")


def has_audio(path: Path, ffmpeg: str) -> bool:
    r = subprocess.run([ffprobe_for(ffmpeg), "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return bool(r.stdout.strip())


def video_args(s: ComposeSettings) -> list[str]:
    return ["-c:v", "libx264", "-crf", str(s.crf), "-preset", s.preset, "-pix_fmt", "yuv420p"]


@dataclass
class Rendered:
    head: Path | None
    body: Path
    tail: Path | None
    wav: Path
    head_s: float = 0.0
    body_s: float = 0.0
    tail_s: float = 0.0

    @property
    def seconds(self) -> float:
        return self.head_s + self.body_s + self.tail_s


def _write_video(cmd_in: list[str], fc: str, outs_audio: list[str], base: Path, head: float, tail: float,
                 total: float, fps: int, s: ComposeSettings) -> tuple[Path | None, Path, Path | None]:
    """Run FFmpeg once: picture into head/body/tail files (split on frames), sound per ``outs_audio``."""
    cuts = []
    if head > 0:
        cuts.append(head)
    if tail > 0:
        cuts.append(total - tail)
    # split half a frame early: the split lands exactly on the frame at that time
    times = ",".join(f"{max(0.0, c - 0.5 / fps):.6f}" for c in cuts)
    for f in base.parent.glob(base.name + "_*.mp4"):
        f.unlink()
    cmd = cmd_in + ["-filter_complex", fc, "-map", "[v]", *video_args(s)]
    if cuts:
        cmd += ["-force_key_frames", times, "-f", "segment", "-segment_times", times, "-reset_timestamps", "1",
                "-segment_format", "mp4", "-segment_format_options", "video_track_timescale=90000",
                str(base.parent / (base.name + "_%d.mp4"))]
    else:
        cmd += ["-video_track_timescale", "90000", str(base.parent / (base.name + "_0.mp4"))]
    cmd += outs_audio
    _run(cmd)
    files = sorted(base.parent.glob(base.name + "_*.mp4"), key=lambda p: int(p.stem.rsplit("_", 1)[1]))
    if len(files) != len(cuts) + 1:
        raise RuntimeError(f"expected {len(cuts) + 1} parts of {base.name}, got {len(files)}")
    h = files.pop(0) if head > 0 else None
    t = files.pop() if tail > 0 else None
    return h, files[0], t


def _seconds(path: Path | None, fps: int, ffmpeg: str) -> float:
    return probe(path, ffmpeg).frames / fps if path else 0.0


def _counter_filters(initial: int, times: list[float], fps: float, height: float,
                     position: tuple[float, float, float] | None = None) -> list[str]:
    """Show the new total on the first output frame at or after each kill."""
    states = {0: initial}
    for count, at in enumerate(sorted(times), start=initial + 1):
        states[math.ceil(at * fps - 1e-8)] = count
    if not any(states.values()):
        return []
    from .overlay import font
    anchor = "x=w*0.112-text_w/2:y=h*0.34"
    if position is not None:
        x, y, height = position
        anchor = f"x={_f(x)}-text_w/2:y={_f(y)}"
    size = max(10, round(height * 0.083))
    path = Path("C:/Windows/Fonts/arialbd.ttf")
    font_path = path if path.is_file() else getattr(font(size), "path", None)
    face = "font='Sans Bold'"
    if font_path:
        escaped = Path(font_path).as_posix().replace(":", r"\:")
        face = f"fontfile='{escaped}'"
    shadow = max(1, round(height / 480))
    style = (f"drawtext={face}:fontsize={size}:fontcolor=white@0.96:"
             f"borderw={max(1, round(height/900))}:bordercolor=black@0.45:"
             f"shadowx={shadow}:shadowy={shadow}:shadowcolor=black@0.55:{anchor}")
    filters = []
    frames = list(states)
    for i, start in enumerate(frames):
        if states[start]:
            enable = f"gte(n,{start})"
            if i + 1 < len(frames):
                enable += f"*lt(n,{frames[i + 1]})"
            filters.append(f"{style}:text='{states[start]}K':enable='{enable}'")
    return filters


def render_moment(m: Moment, kills: list[float], fx: dict, out: Path, size: tuple[int, int], fps: int,
                  s: ComposeSettings, head: float, tail: float, first: bool, last: bool,
                  grade: str, initial_kills: int = 0) -> Rendered:
    """One moment with its effects; ``head``/``tail`` = seconds taking part in transitions."""
    parts = time_map(m.length, kills, fx["slowmo_speed"] if fx["kill_slowmo"] else None)
    length = mapped_length(parts)
    kt = [mapped(k, parts) for k in kills]
    freeze = fx["outro_seconds"] if (last and fx["outro"] == "freeze") else 0.0
    total = length + freeze
    w, h = size
    vf = ["setpts=PTS-STARTPTS",
          f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"]
    seek, input_length, atrim = f"{m.start:.3f}", f"{m.length:.3f}", ""
    # A short shot can consist entirely of one slow-motion interval.
    stretch = any(speed != 1 for _, _, speed in parts)
    if m.strict:
        offset, vf[0], atrim = frame_window(probe(m.clip, s.ffmpeg), m.start, m.end, m.kills)
        seek, input_length = str(offset), f"{m.end - offset + .1:.9f}"
    if stretch:
        vf.append(f"setpts='{setpts_expr(parts)}'")
    vf.append(f"fps={fps}")
    if m.strict or (stretch and len(parts) == 1):
        # A cut can be shorter than a whole slow-motion window, even one frame.
        # Keep its last safe frame for the mapped duration without reading past it.
        frames = max(1, math.ceil(length * fps - 1e-7))
        vf.extend([f"tpad=stop_mode=clone:stop_duration={_f(length + .1)}", f"trim=end_frame={frames}"])
    for f in (zoom_shake_filter(kt, fx["kill_zoom"], fx["kill_shake"], size, fps),
              flash_filter(kt if fx["kill_flash"] else []), grade):
        if f:
            vf.append(f)
    if freeze:
        vf.append(f"tpad=stop_mode=clone:stop_duration={_f(freeze)}")
    if fx["kill_counter"]:
        times = [mapped(k, parts) for k in m.kills if 0 <= k < m.length]
        if m.strict:
            # A fractional source start can put ceil(t * fps) just beyond
            # the end even though the last retained frame contains the kill.
            times = [min(t, (frames - 1) / fps) for t in times]
        vf.extend(_counter_filters(initial_kills, times, fps, h, m.counter_position(size)))
    # The overlay moves with the HUD when the picture is placed inside a matte.
    keyboard_at = len(vf)
    matte = letterbox_filter(size) if fx["letterbox"] else ""
    if matte:
        vf.append(matte)
    visible_kills = [mapped(k, parts) for k in m.kills] if m.strict else []
    fade_in = first and fx["intro"] == "fade" and min(visible_kills, default=1.) >= .6
    fade_out = (last and fx["outro"] in ("fade", "freeze")
                and (not visible_kills or total - max(visible_kills) >= min(1.2, total / 3) + 1 / fps))
    if fade_in:
        vf.append("fade=t=in:st=0:d=0.6")
    if fade_out:
        d = min(1.0, total / 3)
        vf.append(f"fade=t=out:st={_f(total - d)}:d={_f(d)}")
    vf.append("format=yuv420p")

    audio_in = "0:a" if has_audio(m.clip, s.ffmpeg) else "1:a"
    cmd = [s.ffmpeg, "-y", "-loglevel", "error", "-ss", seek, "-t", input_length, "-i", str(m.clip),
           "-f", "lavfi", "-t", f"{m.length:.3f}", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
    a_pre = f"aresample={AUDIO_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS"
    if atrim and audio_in == "0:a":
        a_pre = f"{atrim},{a_pre}"
    if stretch:
        names = [f"s{i}" for i in range(len(parts))]
        af = f"[{audio_in}]{a_pre},asplit={len(parts)}" + "".join(f"[{n}]" for n in names) + ";"
        for n, (a, b, sp) in zip(names, parts):
            af += f"[{n}]atrim=start={_f(a)}:end={_f(b)},asetpts=PTS-STARTPTS,{atempo_chain(sp)}[{n}o];"
        af += "".join(f"[{n}o]" for n in names) + f"concat=n={len(parts)}:v=0:a=1"
    else:
        af = f"[{audio_in}]{a_pre}"
    if freeze:
        af += f",apad=pad_dur={_f(freeze)}"
    if fade_in:
        af += ",afade=t=in:st=0:d=0.4"
    if fade_out:
        d = min(1.2, total / 3)
        af += f",afade=t=out:st={_f(total - d)}:d={_f(d)}"
    fc = f"[0:v]{','.join(vf)}[v];{af}[a]"
    if m.keyboard:
        from .overlay.reel_keys import overlay_filter
        cmd += ["-i", str(m.keyboard)]
        # Apply the same source-to-movie time map without shaking or grading the keycaps.
        timing = setpts_expr(parts) if stretch else "PTS-STARTPTS"
        overlay = overlay_filter(s, h, game=m.game if m.fit == "pad" else None)
        fc = (f"[0:v]{','.join(vf[:keyboard_at])}[pov];[2:v]setpts='{timing}',fps={fps}[keys];"
              f"[pov][keys]{overlay},{','.join(vf[keyboard_at:])}[v];{af}[a]")
    wav = out.parent / (out.name + ".wav")
    hd, body, tl = _write_video(cmd, fc, ["-map", "[a]", "-c:a", "pcm_s16le", "-ar", str(AUDIO_RATE), "-ac", "2",
                                          str(wav)], out, head, tail, total, fps, s)
    return Rendered(hd, body, tl, wav, _seconds(hd, fps, s.ffmpeg), _seconds(body, fps, s.ffmpeg),
                    _seconds(tl, fps, s.ffmpeg))


def render_card(image: Path, seconds: float, out: Path, size: tuple[int, int], fps: int, s: ComposeSettings,
                head: float, tail: float, fade_in: bool, fade_out: bool, letterbox: bool) -> Rendered:
    w, h = size
    vf = [f"scale={w}:{h},setsar=1,fps={fps}"]
    matte = letterbox_filter(size, gameplay=False) if letterbox else ""
    if matte:
        vf.append(matte)
    if fade_in:
        vf.append("fade=t=in:st=0:d=0.5")
    if fade_out:
        vf.append(f"fade=t=out:st={_f(seconds - 0.7)}:d=0.7")
    vf.append("format=yuv420p")
    cmd = [s.ffmpeg, "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(fps), "-t", _f(seconds),
           "-i", str(image), "-f", "lavfi", "-t", _f(seconds), "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
    fc = f"[0:v]{','.join(vf)}[v];[1:a]anull[a]"
    wav = out.parent / (out.name + ".wav")
    hd, body, tl = _write_video(cmd, fc, ["-map", "[a]", "-c:a", "pcm_s16le", "-ar", str(AUDIO_RATE), "-ac", "2",
                                          str(wav)], out, head, tail, seconds, fps, s)
    return Rendered(hd, body, tl, wav, _seconds(hd, fps, s.ffmpeg), _seconds(body, fps, s.ffmpeg),
                    _seconds(tl, fps, s.ffmpeg))


def render_transition(a: Path, b: Path, kind: str, seconds: float, offset: float, out: Path,
                      s: ComposeSettings) -> None:
    """``a`` crossing into ``b`` over ``seconds``, starting ``offset`` into ``a``: as long as both minus the crossing."""
    _run([s.ffmpeg, "-y", "-loglevel", "error", "-i", str(a), "-i", str(b), "-filter_complex",
          f"[0:v][1:v]xfade=transition={TRANSITIONS[kind]}:duration={seconds:.6f}:offset={offset:.6f},"
          "format=yuv420p[v]",
          "-map", "[v]", *video_args(s), "-video_track_timescale", "90000", str(out)])


# --- cards ----------------------------------------------------------------------------

def grab_frame(clip: Path, at: float, out: Path, size: tuple[int, int], ffmpeg: str, *, window=None) -> Path | None:
    w, h = size
    seek, video = f"{max(0.0, at):.3f}", f"scale={w}:{h}"
    if window is not None:
        start, end = window
        info = probe(clip, ffmpeg)
        offset, trim, _ = frame_window(info, start, end)
        seek = str(offset)
        video = f"{trim},trim=start={max(0., at - start):.9f},{video}"
    r = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-ss", seek, "-i", str(clip),
                        "-frames:v", "1", "-vf", video, str(out)], capture_output=True)
    return out if r.returncode == 0 and out.exists() else None


def make_card(title: str, subtitle: str, background: Path | None, out: Path, size: tuple[int, int]) -> Path:
    """A title card: the blurred, darkened picture behind large centred text."""
    from PIL import Image, ImageDraw, ImageFilter

    from .overlay import font

    w, h = size
    if background and background.exists():
        bg = Image.open(background).convert("RGB").resize((w, h))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=max(8, w // 70)))
        bg = Image.blend(bg, Image.new("RGB", (w, h), (0, 0, 0)), 0.55)
    else:
        bg = Image.new("RGB", (w, h), (12, 12, 14))
    d = ImageDraw.Draw(bg)
    size_t = int(h * 0.10)
    ft = font(size_t, cjk=True)
    while size_t > 24 and d.textlength(title, font=ft) > w * 0.84:
        size_t = int(size_t * 0.9)
        ft = font(size_t, cjk=True)
    size_s = int(h * 0.042)
    fs = font(size_s, cjk=True)
    y = h * 0.5 - (size_t * 0.75 if subtitle else size_t * 0.55)
    tw = d.textlength(title, font=ft)
    d.text(((w - tw) / 2 + 2, y + 3), title, font=ft, fill=(0, 0, 0))
    d.text(((w - tw) / 2, y), title, font=ft, fill=(255, 255, 255))
    if subtitle:
        sw = d.textlength(subtitle, font=fs)
        d.text(((w - sw) / 2, y + size_t * 1.5), subtitle, font=fs, fill=(214, 214, 220))
    out.parent.mkdir(parents=True, exist_ok=True)
    bg.save(out)
    return out


# --- the whole reel -------------------------------------------------------------------

def _log(msg: str) -> None:
    print(msg, flush=True)


def boundary_kind(fx: dict, index: int) -> str:
    """Transition into moment ``index`` (1 = between the first and second)."""
    return fx["transitions"].get(str(index), fx["transition"])


def build(moments: list[Moment], fx: dict, out: Path, work: Path, size: tuple[int, int], fps: int,
          s: ComposeSettings, title: str = "", source_stats: dict | None = None, source_root: Path | None = None,
          source_events: dict | None = None) -> Path:
    """Put the reel together with its effects into ``out``."""
    from .media import bounded_size, bounded_fps
    size, fps = bounded_size(*size), bounded_fps(fps)
    fx = normalize(fx)
    if not moments:
        raise ValueError("no moments")
    work.mkdir(parents=True, exist_ok=True)
    grade = grade_filter(fx, source_stats)
    kills = chosen_kills(moments, fx["kill_scope"])

    # the sequence: optional cards around the moments
    seq: list[tuple[str, object]] = []
    if fx["intro"] == "title":
        first = moments[0]
        bounds = {"window": (first.start, first.end)} if first.strict else {}
        bg = grab_frame(first.clip, first.start, work / "intro_bg.png", size, s.ffmpeg, **bounds)
        seq.append(("card", make_card(fx["intro_text"] or title, fx["intro_sub"], bg, work / "intro.png", size)))
    seq += [("moment", i) for i in range(len(moments))]
    if fx["outro"] == "card":
        last = moments[-1]
        bounds = {"window": (last.start, last.end)} if last.strict else {}
        bg = grab_frame(last.clip, last.end - 0.1, work / "outro_bg.png", size, s.ffmpeg, **bounds)
        seq.append(("card", make_card(fx["outro_text"] or title, "", bg, work / "outro.png", size)))

    # the transition at each join and its length
    joins: list[tuple[str, float]] = []
    def length_of(item) -> float:
        kind, v = item
        if kind == "card":
            return fx["intro_seconds"] if v.name == "intro.png" else fx["outro_seconds"]
        return mapped_length(time_map(moments[v].length, kills[v], fx["slowmo_speed"] if fx["kill_slowmo"] else None))
    for j in range(1, len(seq)):
        a, b = seq[j - 1], seq[j]
        if a[0] == "card" or b[0] == "card":
            kind = fx["transition"] if fx["transition"] != "cut" else "black"
            secs = max(0.4, fx["transition_seconds"])
        else:
            kind = boundary_kind(fx, b[1])
            secs = fx["transition_seconds"]
        if kind != "cut":
            secs = min(secs, 0.4 * length_of(a), 0.4 * length_of(b))
            if any(k == "moment" and moments[v].strict for k, v in (a, b)):
                # A transition must have both a complete frame and room to
                # finish before the first kill / start after the last one.
                for side, (k, v) in enumerate((a, b)):
                    if k == "moment" and moments[v].kills:
                        m = moments[v]
                        parts = time_map(m.length, kills[v], fx["slowmo_speed"] if fx["kill_slowmo"] else None)
                        room = (mapped(min(m.kills), parts) if side
                                else mapped_length(parts) - mapped(max(m.kills), parts))
                        secs = min(secs, room - 1 / fps)
                if secs * fps < 1:
                    kind = "cut"
        joins.append((kind, secs if kind != "cut" else 0.0))

    rendered: list[Rendered] = []
    kill_total = 0
    for j, (kind, v) in enumerate(seq):
        head = joins[j - 1][1] if j > 0 else 0.0
        tail = joins[j][1] if j < len(joins) else 0.0
        base = work / f"p{j:03d}"
        if kind == "card":
            _log(f"Effects: {'opening' if j == 0 else 'ending'} card")
            rendered.append(render_card(v, length_of(seq[j]), base, size, fps, s, head, tail,
                                        fade_in=j == 0, fade_out=j == len(seq) - 1, letterbox=fx["letterbox"]))
        else:
            _log(f"Effects: moment {v + 1}/{len(moments)}")
            rendered.append(render_moment(moments[v], kills[v], fx, base, size, fps, s, head, tail,
                                          first=v == 0 and j == 0, last=v == len(moments) - 1 and j == len(seq) - 1,
                                          grade=grade, initial_kills=kill_total))
            kill_total += sum(0 <= k < moments[v].length for k in moments[v].kills)

    # transitions
    files: list[Path] = []
    crossings: list[float] = []
    for j, r in enumerate(rendered):
        if j > 0 and joins[j - 1][1] > 0:
            prev = rendered[j - 1]
            d = min(prev.tail_s, r.head_s)
            t = work / f"t{j:03d}.mp4"
            render_transition(prev.tail, r.head, joins[j - 1][0], d, prev.tail_s - d, t, s)
            files.append(t)
            crossings.append(d)
        elif j > 0:
            crossings.append(0.0)
        files.append(r.body)

    _log("Effects: joining the picture ...")
    listing = work / "list.txt"
    listing.write_text("".join(concat_line(p) for p in files), encoding="utf-8")
    picture = work / "picture.mp4"
    _run([s.ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
          "-c", "copy", "-an", str(picture)])

    _log("Effects: sound and music ...")
    sound = work / "sound.m4a"
    total = sum(r.seconds for r in rendered) - sum(crossings)
    if fx["music_sync"] and fx["music"]:
        from . import music_sync
        try:
            _log("Music sync: analyzing the full track ...")
            track = music_sync.analyze(Path(fx["music"]), s.ffmpeg)
            times = music_sync.timeline_kills(moments, kills, fx, seq, [r.seconds for r in rendered], crossings)
            sync = music_sync.choose_offset(track, times, total)
            if sync["reason"]:
                _log(f"Music sync: using the selected start ({sync['reason']}).")
            else:
                fx["music_start"] = sync["start"]
                _log(f"Music sync: start {sync['start']:.2f}s; {sync['matched']}/{len(times)} kills within 80ms of a beat.")
            (work / "music-sync.json").write_text(json.dumps(sync), encoding="utf-8")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            _log(f"Music sync unavailable; using the selected start: {exc}")
    mix_sound(rendered, crossings, fx, total, sound, s)

    out.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    if fx["lyrics"] and fx["music_volume"]:
        from . import lyrics
        from .movie_edit import audio_duration
        lines = lyrics.timeline(fx["lyrics"], start=0, end=total, offset=fx["music_start"],
                                loop=audio_duration(Path(fx["music"]), s.ffmpeg))
    mux = ["-c", "copy"]
    if lines:
        subtitle = lyrics.ass_filter(lines, work, size, letterbox=fx["letterbox"])
        if subtitle:
            _log("Effects: adding timed lyrics ...")
            mux = ["-vf", subtitle, *video_args(s), "-c:a", "copy"]
    _run([s.ffmpeg, "-y", "-loglevel", "error", "-i", str(picture), "-i", str(sound), "-map", "0:v",
          "-map", "1:a", *mux, "-movflags", "+faststart", str(out)])
    from . import cut_review, video_index
    durations = [r.seconds for r in rendered]
    markers = [moments[v].events if kind == 'moment' else [] for kind, v in seq]
    cuts = cut_review.joins(durations, markers, crossings)
    # For a straight game-audio reel the raw tail can reproduce the outgoing POV, including its K counter.
    if source_root is not None and not any(m.keyboard for m in moments) and is_plain({**fx, 'camera': None, 'kill_counter': False}):
        order = [(m.clip, m.start, m.end, m.kills) for m in moments]
        running, counters = 0, []
        for m in moments:
            running += sum(0 <= at < m.length for at in m.kills)
            counters.append(running if fx['kill_counter'] else 0)
        cuts = cut_review.reel_cuts(order, durations, markers, source_root, s.ffmpeg, counters=counters,
                                    counter_positions=[m.counter_position(size) for m in moments],
                                    source_events=source_events)
    events = video_index.effect_events(moments, kills, fx, seq, durations, crossings)
    video_index.write(out, events, cuts=cuts)
    return out


def mix_sound(rendered: list[Rendered], crossings: list[float], fx: dict, total: float, out: Path,
              s: ComposeSettings) -> None:
    cmd = [s.ffmpeg, "-y", "-loglevel", "error"]
    for r in rendered:
        cmd += ["-i", str(r.wav)]
    fc = []
    for i, r in enumerate(rendered):
        fade = ""
        if i > 0 and crossings[i - 1] == 0:
            fade += ",afade=t=in:st=0:d=0.01"
        if i < len(rendered) - 1 and crossings[i] == 0:
            fade += f",afade=t=out:st={_f(r.seconds - 0.01)}:d=0.01"
        fc.append(f"[{i}:a]aformat=sample_fmts=fltp:sample_rates={AUDIO_RATE}:channel_layouts=stereo,"
                  f"apad,atrim=end={r.seconds:.6f},asetpts=PTS-STARTPTS{fade}[g{i}]")
    cur = "g0"
    for i in range(1, len(rendered)):
        nxt = f"j{i}"
        if crossings[i - 1] > 0:
            fc.append(f"[{cur}][g{i}]acrossfade=d={crossings[i - 1]:.6f}:c1=tri:c2=tri[{nxt}]")
        else:
            fc.append(f"[{cur}][g{i}]concat=n=2:v=0:a=1[{nxt}]")
        cur = nxt
    game = {"keep": 1.0, "low": 0.35, "mute": 0.0}[fx["game_audio"]]
    music = Path(fx["music"]) if fx["music"] else None
    if music is not None and not music.is_file():
        check_music(fx)  # raises: never drop the chosen music silently
    if music is not None:
        from .movie_edit import GAME_AUDIO_HANDLER
        fc.append(f"[{cur}]asplit=2[gamebus][gamestem]")
        cur = 'gamebus'
        cmd += [*LOCAL_INPUT, "-stream_loop", "-1", "-ss", _f(fx["music_start"]), "-i", str(music)]
        m = len(rendered)
        fade_out = min(2.5, total / 4)
        fc.append(f"[{m}:a]aformat=sample_fmts=fltp:sample_rates={AUDIO_RATE}:channel_layouts=stereo,"
                  f"atrim=duration={total:.6f},asetpts=PTS-STARTPTS,volume={_f(fx['music_volume'])},"
                  f"afade=t=in:st=0:d=0.8,afade=t=out:st={_f(total - fade_out)}:d={_f(fade_out)}[mus]")
        if game > 0:
            fc.append(f"[{cur}]volume={_f(game)}[gm]")
            fc.append("[gm][mus]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:latency=1[out]")
        else:
            fc.append(f"[{cur}]volume=0[gm]")
            fc.append("[gm][mus]amix=inputs=2:duration=first:normalize=0[out]")
    else:
        fc.append(f"[{cur}]anull[out]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[out]"]
    if music is not None:
        cmd += ["-map", "[gamestem]", "-disposition:a:0", "default", "-disposition:a:1", "0",
                "-metadata:s:a:1", f"handler_name={GAME_AUDIO_HANDLER}"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", str(AUDIO_RATE), "-ac", "2", str(out)]
    _run(cmd)


def describe(fx: dict) -> list[str]:
    """Short English summary for the log."""
    fx = normalize(fx)
    out = []
    if fx["intro"] != "none":
        out.append(f"opening {fx['intro']}")
    if fx["transition"] != "cut" or fx["transitions"]:
        out.append(f"transition {fx['transition']} {fx['transition_seconds']:.1f}s")
    ks = [k for k in ("slowmo", "zoom", "flash", "shake") if fx[f"kill_{k}"]]
    if ks:
        out.append(f"kills: {'+'.join(ks)} ({fx['kill_scope']})")
    if fx["grade"] != "none":
        out.append(f"colour {fx['grade']}")
    if fx["letterbox"]:
        out.append("cinema bars")
    if fx["kill_counter"]:
        out.append("cumulative kill counter")
    if fx["outro"] != "none":
        out.append(f"ending {fx['outro']}")
    if fx["music"]:
        out.append(f"music {Path(fx['music']).name}")
    camera = fx["camera"]
    if camera["victim"]:
        out.append("victim perspectives " + ("at the end" if fx["camera"]["placement"] == "end" else "after each kill"))
    return out


def cleanup(work: Path) -> None:
    shutil.rmtree(work, ignore_errors=True)


def dump(fx: dict) -> str:
    return json.dumps(normalize(fx), ensure_ascii=False)
