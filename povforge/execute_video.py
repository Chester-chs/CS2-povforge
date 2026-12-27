"""One movie: individual lineups, synchronized live POVs, then the entry."""
from __future__ import annotations

import math
import subprocess
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image

from . import effects, execute_panels, utility_video
from .camera import _has_audio
from .compose import AUDIO_RATE, concat_line, encode_args
from .media import LOCAL_INPUT, probe
from .overlay import reel_keys
from .utility import HOLD_SECONDS


@dataclass(frozen=True)
class _Cut:
    path: Path
    first: int                     # native frame
    stop: int                      # first unsafe or unneeded native frame
    live: int                      # frames on the final video clock before any freeze
    origin: float                  # actual demo tick of the first frame
    source_fps: float
    stretch: bool
    game: tuple[int, int]


def _cut(take, start, stop, count, fps, rate, ffmpeg, *, entry=False):
    path, actual, fit, safe = take
    path = Path(path).resolve()
    info = probe(path, ffmpeg, local_only=True)
    if not math.isfinite(actual) or not math.isfinite(info.fps) or info.fps <= 0:
        raise RuntimeError("Cannot synchronize the recorded POV clock.")
    first = round((start - actual) * info.fps / rate)
    # Never sample beyond a requested death. Use the take's own FPS for all
    # frame offsets, including re-exports of a 120 FPS take at 60 FPS.
    last = first + math.ceil(count * info.fps / fps - 1e-7)
    if safe is not None:
        if not math.isfinite(safe) or (entry and safe < stop):
            raise RuntimeError("The entry POV ends before the selected interval.")
        last = min(last, math.floor((safe - actual) * info.fps / rate + 1e-8))
    if first < 0 or last > info.frames:
        raise RuntimeError("Missing recorded frames for the selected execute.")
    if safe is not None:
        # The last encoded frame of a death take can already be an observer.
        last = min(last, info.frames - 1)
    if last <= first:
        raise RuntimeError("No verified POV frames before the observer switch.")
    live = min(count, math.ceil((last - first) * fps / info.fps - 1e-7))
    return _Cut(path, first, last, live, actual + first * rate / info.fps, info.fps,
                fit == "stretched", (info.width, info.height))


def _video(i, cut, frames, size, canvas, fps):
    """Fit the chosen native game aspect first. Crop symmetrically about the real crosshair."""
    w, h = size
    width, height = canvas
    if cut.stretch:
        # Honour the player's configured stretch, but never stretch into a tall tile.
        resize = f"scale={width}:{height}:flags=lanczos,crop={w}:{h}:exact=1"
        if size != canvas:
            factor = max(w / width, h / height)
            wide, high = 2 * math.ceil(width * factor / 2), 2 * math.ceil(height * factor / 2)
            resize = f"scale={wide}:{high}:flags=lanczos,crop={w}:{h}:exact=1"
    elif size == canvas or cut.game[0] / cut.game[1] < w / h - .01:
        resize = (f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
                  f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
    else:
        resize = (f"scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,"
                  f"crop={w}:{h}:exact=1")
    hold = f",tpad=stop_mode=clone:stop={frames - cut.live}" if frames > cut.live else ""
    return (f"[{i}:v:0]trim=start_frame={cut.first}:end_frame={cut.stop},setpts=PTS-STARTPTS,"
            f"fps={fps}:start_time=0:round=up,tpad=stop_mode=clone:stop=1,trim=end_frame={cut.live},"
            f"settb=1/{fps},setpts=N,{resize},setsar=1,format=yuv420p{hold}[game{i}]")


def _audio(i, cut, samples, fps, has_audio):
    first = round(cut.first * AUDIO_RATE / cut.source_fps)
    last = first + min(samples, round(cut.live * AUDIO_RATE / fps))
    if has_audio:
        source = (f"[{i}:a:0]aresample={AUDIO_RATE},aformat=channel_layouts=stereo,"
                  f"atrim=start_sample={first}:end_sample={last},asetpts=PTS-STARTPTS,apad")
    else:
        source = f"anullsrc=r={AUDIO_RATE}:cl=stereo"
    return f"{source},atrim=end_sample={samples},asetpts=N/SR/TB[a{i}]"


def _keys(cfg, folder, i, sid, view, size, count, rate, throws, tracks, cmd, filters):
    """Each panel has its own command stream. Hide it before a spectator handoff."""
    if not cfg.overlay.execute_keyboard:
        return f"game{i}"
    src = tracks.get(sid)
    presses, intervals = utility_video.input_corrections([r for r in throws if r["steamid"] == sid])
    if src is None and presses:
        src = reel_keys.KeyTrack.empty(rate)
    if src is None:
        return f"game{i}"
    w, h = size
    height = min(h, round(w * .82))
    settings = replace(cfg, record=replace(cfg.record, height=height))
    stop = view.origin + view.live * rate / cfg.record.fps
    layer = src.layer(settings, folder / f"keys_{i}.mov", view.origin, count, death_tick=stop,
                      presses=presses, mouse=True, mouse_intervals=intervals)
    input_id = cmd.count("-i")
    cmd.extend([*LOCAL_INPUT, "-i", str(layer)])
    if size == (cfg.record.width, cfg.record.height):
        game = None if view.stretch else view.game
        where = reel_keys.overlay_filter(cfg.compose, h, game=game)
    else:
        # Stay on the active portion of a 4:3 view, above its money counter.
        inset = max(0, (w - h * view.game[0] / view.game[1]) / 2) if not view.stretch else 0
        where = f"overlay=x={round(inset + .025 * w)}:y=H-h-{round(.092 * h)}:eof_action=pass"
    filters.append(f"[game{i}][{input_id}:v]{where}[keyed{i}]")
    return f"keyed{i}"


def _detail(cfg, piece, cue, game, fit):
    """Take the inset from the verified paused picture, never from a later moving frame."""
    w, h, fps = cfg.record.width, cfg.record.height, cfg.record.fps
    _, _, zw, zh = utility_video.zoom_area((w, h), game, fit)
    midpoint = cue.aim / fps + HOLD_SECONDS / 2
    pixels = subprocess.check_output(
        [cfg.compose.ffmpeg, "-nostdin", "-v", "error", "-ss", str(midpoint), *LOCAL_INPUT, "-i", str(piece),
         "-vf", f"crop={zw}:{zh}:(iw-ow)/2:(ih-oh)/2:exact=1,format=rgb24", "-frames:v", "1",
         "-f", "rawvideo", "-"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if len(pixels) != zw * zh * 3:
        raise RuntimeError("Missing verified aim detail.")
    return Image.frombytes("RGB", (zw, zh), pixels)


def _tutorials(cfg, folder, plan, throws, takes, rate, tracks):
    """Use the same native-frame zoom, buttons and silent holds as individual utility videos."""
    from .reel import _log

    pieces, stages, details = [], [], {}
    enabled = cfg.overlay.execute_keyboard
    cfg = replace(cfg, overlay=replace(cfg.overlay, utility_keyboard=enabled))
    fps = cfg.record.fps
    lessons = plan.get("tutorials", ())
    if lessons and [part["throw_id"] for part in lessons] != [r["id"] for r in throws]:
        raise ValueError("The reviewed throws do not match this execute.")
    for i, (lesson, row) in enumerate(zip(lessons, throws), 1):
        sid = row["steamid"]
        path, origin, fit, safe = takes[sid]
        info = probe(path, cfg.compose.ffmpeg, local_only=True)
        first, last = lesson["start_tick"], lesson["end_tick"]
        if safe is not None:
            last = min(last, safe, origin + (info.frames - 1) * rate / info.fps)
        start, stop = (first - origin) / rate, (last - origin) / rate
        if (sid != lesson["steamid"] or not first <= row["tick"] < last or start < 0
                or stop * info.fps > info.frames + 1e-6):
            raise RuntimeError("缺少投掷教学画面。 Missing recorded frames for a throw.")
        _log(f"逐颗全屏 / Lineup {i}/{len(lessons)} · {row['player']} · {row['utility_name']}")
        d = folder / f"throw_{i}"
        d.mkdir()
        labelled = dict(row)
        for key in ("utility_name", "utility_name_en"):
            labelled[key] = f"{i:02}  {row['player']} · {row[key]}"
        piece, seconds, first_tick, cues = utility_video._piece(
            cfg, d, path, start, stop, origin, rate, [labelled], tracks.get(sid),
            capture_fit=fit, hold_aim=bool(lesson["hold_seconds"]))
        pieces.append(piece)
        stages.append(dict(kind="tutorial", player=row["player"], frames=round(seconds * fps), throw_id=row["id"]))
        if cues:
            cue, = cues
            tick = first_tick + cue.source_aim * rate / info.fps
            picture = _detail(cfg, piece, cue, (info.width, info.height), "stretch" if fit == "stretched" else "pad")
            details[row["id"]] = (tick, picture)
    return pieces, stages, details


def _synchronized(cfg, out, folder, plan, throws, takes, rate, tracks, details, *, intermediate):
    from .reel import _log

    w, h, fps = cfg.record.width, cfg.record.height, cfg.record.fps
    ffmpeg = cfg.compose.ffmpeg
    first, switch, cut, end = (plan[k] for k in ("start_tick", "split_tick", "entry_tick", "end_tick"))
    split, full = round((switch - first) * fps / rate), round((end - cut) * fps / rate)
    if min(split, full) <= 0:
        raise ValueError("Both execute intervals must contain visible frames.")
    players = execute_panels.panel_players(throws, plan["entry"])
    tiles = execute_panels.layout(w, h, len(players))
    cuts = [_cut(takes[sid], first, switch, split, fps, rate, ffmpeg) for sid in players]
    entry = _cut(takes[plan["entry"]], cut, end, full, fps, rate, ffmpeg, entry=True)
    total = split + entry.live
    n = len(cuts)
    _log(f"同步分屏 / Synchronized POVs: {n} · {plan['entry_name']}")
    cmd = [ffmpeg, "-nostdin", "-y" if out.exists() else "-n", "-v", "error", "-xerror",
           "-filter_complex_threads", "2"]
    for view in (*cuts, entry):
        cmd += [*LOCAL_INPUT, "-i", str(view.path)]
    filters, streams = [], []
    for i, (sid, view, tile) in enumerate(zip(players, cuts, tiles, strict=True)):
        filters.append(_video(i, view, split, tile[2:], (w, h), fps))
        name = _keys(cfg, folder, i, sid, view, tile[2:], split, rate, throws, tracks, cmd, filters)
        streams.append(f"[{name}]")
    positions = "|".join(f"{x}_{y}" for x, y, *_ in tiles)
    filters.append(f"{''.join(streams)}xstack=inputs={n}:layout={positions}:shortest=1:fill=black,setsar=1[grid]")
    filters.append(_video(n, entry, entry.live, (w, h), (w, h), fps))
    name = _keys(cfg, folder, n, plan["entry"], entry, (w, h), entry.live, rate, throws, tracks, cmd, filters)
    filters.append(f"[grid][{name}]concat=n=2:v=1:a=0,settb=1/{fps},setpts=N[base]")
    listing = execute_panels.captions(folder, (w, h), tiles, plan, throws, players, cuts,
                                      split, total, fps, rate, details, cfg.compose.chapter_lang == "en")
    hud = cmd.count("-i")
    cmd.extend(["-f", "concat", "-safe", "0", "-i", str(listing)])
    filters.append(f"[base][{hud}:v]overlay=eof_action=repeat:format=yuv420[outv]")
    # One continuous source of game audio in the mosaic, then the entry's own sound.
    # A silent first take must not mute a panel that has usable game audio.
    candidates = sorted(range(n), key=lambda i: -cuts[i].live)
    lead = next((i for i in candidates if _has_audio(cuts[i].path, ffmpeg)), None)
    audio_index = lead if lead is not None else candidates[0]
    samples = round(split * AUDIO_RATE / fps)
    filters.extend([
        _audio(audio_index, cuts[audio_index], samples, fps, lead is not None),
        _audio(n, entry, round(total * AUDIO_RATE / fps) - samples, fps, _has_audio(entry.path, ffmpeg)),
        f"[a{audio_index}][a{n}]concat=n=2:v=0:a=1,asetpts=N/SR/TB[outa]",
    ])
    codec = ([*effects.video_args(cfg.compose), "-video_track_timescale", "90000", "-c:a", "pcm_s16le"]
             if intermediate else encode_args(cfg.compose))
    cmd += ["-filter_complex", ";".join(filters), "-map", "[outv]", "-map", "[outa]",
            "-enc_time_base:v", f"1:{fps}", "-fps_mode", "passthrough", *codec, "-movflags", "+faststart",
            str(out.resolve())]
    subprocess.run(cmd, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    info = probe(out, ffmpeg, local_only=True)
    if info.frames != total or not math.isclose(info.fps, fps, abs_tol=.01):
        raise RuntimeError("Execute export did not match the planned frame count.")
    return [dict(kind="split", frames=split), dict(kind="entry", player=plan["entry_name"], frames=entry.live)]


def render(cfg, out: Path, work: Path, plan: dict, throws: list[dict], takes: dict, rate: float, *, tracks=None):
    """Build a single MP4. Keep PCM across joins so each pause and throw stays on the video clock."""
    w, h, fps = cfg.record.width, cfg.record.height, cfg.record.fps
    throws = sorted(throws, key=lambda r: (r["tick"], r.get("id", "")))
    players = set(row["steamid"] for row in throws)
    if (not 2 <= len(players) <= 5 or not 0 < rate <= 1024 or type(fps) is not int or fps <= 0
            or not players.union({plan["entry"]}).issubset(takes)
            or not all(type(v) is int and v >= 32 and v % 2 == 0 for v in (w, h))
            or any(not plan["start_tick"] <= row["tick"] < plan["split_tick"] for row in throws)):
        raise ValueError("Invalid execute layout or clock.")
    if out.exists():
        if any(out.samefile(t[0]) for t in takes.values()):
            raise ValueError("The output cannot be an original take.")
        if out.stat().st_size:
            raise FileExistsError("The destination already exists.")
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="execute-layout-", dir=work) as tmp:
        folder = Path(tmp)
        pieces, stages, details = _tutorials(cfg, folder, plan, throws, takes, rate, tracks or {})
        sync = folder / "synced.mov" if pieces else out
        last = _synchronized(cfg, sync, folder, plan, throws, takes, rate, tracks or {}, details,
                             intermediate=bool(pieces))
        if pieces:
            # The split and the entry are two indexed chapters of one encoded part.
            lengths = [p["frames"] / fps for p in stages] + [sum(p["frames"] for p in last) / fps]
            listing = folder / "join.txt"
            listing.write_text("".join(concat_line(path) + f"duration {seconds:.9f}\n"
                                       for path, seconds in zip([*pieces, sync], lengths, strict=True)), encoding="utf-8")
            subprocess.run([cfg.compose.ffmpeg, "-nostdin", "-y" if out.exists() else "-n", "-v", "error",
                            "-f", "concat", "-safe", "0", "-i", str(listing), "-c:v", "copy", "-c:a", "aac",
                            "-b:a", "192k", "-movflags", "+faststart", str(out.resolve())],
                           check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        stages.extend(last)
        result = probe(out, cfg.compose.ffmpeg, local_only=True)
        if result.frames != sum(p["frames"] for p in stages) or not math.isclose(result.fps, fps, abs_tol=.01):
            raise RuntimeError("Incomplete team execute movie.")
        return stages
