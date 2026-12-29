"""Edit reviewed throws on the recorded POV clock, with one hold per throw."""
from __future__ import annotations

import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import cut_review, demo, effects, hlae, pipeline, video_index
from .compose import AUDIO_RATE, concat_line, free_name, safe_filename
from .media import frame_window, probe
from .overlay import reel_keys
from .overlay.utility_card import render_card
from .utility import HOLD_SECONDS


@dataclass(frozen=True)
class Cue:
    row: dict
    start: int  # first frame of this throw's caption, before inserting holds
    aim: int    # last usable lineup frame, also before inserting holds
    source_aim: int | None  # native frame, or None if alignment fell between two frames


def plan_cues(rows, origin, rate, fps, frames, source_fps=None):
    """Keep the setup continuous across fast successive throws, including repeated smokes."""
    result = []
    previous = -1
    source_fps = source_fps or fps

    def first_native(tick):
        return math.ceil((tick - origin) * source_fps / rate - 1e-7)

    def output_frame(native):
        return math.ceil(native * fps / source_fps - 1e-7)

    for row in rows:
        motion = row["motion"]
        release = motion["release_tick"]
        launch = row["tick"]
        # Keep the final correction, even if it occurs on a native frame
        # that normal downsampling would skip. Never rewind past alignment.
        aligned = first_native(motion.get("aligned_tick", motion["aim_tick"]))
        before = first_native(min(release, motion.get("jump_tick") or release)) - 1
        desired = math.floor((motion["aim_tick"] - origin) * source_fps / rate + 1e-7)
        native = max(0, aligned, min(desired, before))
        aim = output_frame(native)
        at = output_frame(first_native(launch))
        verified = motion["known"] and motion.get("aim_verified", True)
        if not verified:
            # Missing angles or an estimated release can time a caption,
            # but cannot identify a frame to teach as the correct aim.
            aim = min(at, max(previous + 1, aim))
        if (aim >= frames or at >= frames or aim > at or aim <= previous
                or (verified and (before < 0 or native >= first_native(launch)))):
            raise ValueError("缺少出手前的瞄准画面，请检查录像。 Missing a pre-release lineup frame.")
        if not verified or aligned > before:
            # At 24/30 FPS the entire final adjustment may fall between
            # recorded frames. Keep the live throw, never teach a wrong aim.
            native = None
        start = 0
        if result:
            # Keep the previous name during its follow-through. Switch before
            # the next aim, not when the first grenade happens to detonate.
            approach = round((motion["start_tick"] - origin) * fps / rate)
            start = min(aim, max(previous + round(.65 * fps), approach))
        result.append(Cue(row, start, aim, native))
        previous = at
    return result


def zoom_area(size, game=None, fit="pad"):
    """A 2.5× detail from the centre of the actual game window. Fit even 4:3 captures."""
    w, h = size
    area_w, area_h = w, h
    if game and fit == "pad":
        gw, gh = game
        area_w, area_h = min(w, h * gw / gh), min(h, w * gh / gw)
    # Align the crop and the enlarged patch to the chroma grid.
    wide = max(1, round(min(.4 * area_w, .72 * area_h) / 20))
    high = max(1, round(min(.43 * area_h, .27 * area_w) / 20))
    return 8 * wide, 8 * high, 20 * wide, 20 * high


def _magnify(filters, cmd, folder, index, size, area, cues, hold):
    """Sample the paused frame itself. No substitute reticle or graphics over the aim point."""
    w, h = size
    cw, ch, zw, zh = area
    x, y = (w - zw) // 2, (h - zh) // 2
    enabled = "+".join(f"between(n,{c.aim + i * hold},{c.aim + (i + 1) * hold - 1})"
                       for i, c in enumerate(cues))
    # A soft drop shadow separates the two scales without drawing a border.
    pad = max(2, 2 * round(h / 60))
    shadow = Image.new("RGBA", (zw + 2 * pad, zh + 2 * pad))
    ImageDraw.Draw(shadow).rectangle((pad, pad, pad + zw - 1, pad + zh - 1), fill=(0, 0, 0, 152))
    path = folder / "shadow.png"
    shadow.filter(ImageFilter.GaussianBlur(pad / 3)).save(path)
    cmd.extend(["-i", str(path)])
    filters.extend([
        "[paused]split=2[base][detail]",
        f"[detail]crop={cw}:{ch}:exact=1,scale={zw}:{zh}:flags=lanczos,setsar=1[zoom]",
        f"[base][{index}:v]overlay=x={x - pad}:y={y - pad}:enable='{enabled}'[shaded]",
        f"[shaded][zoom]overlay=x={x}:y={y}:enable='{enabled}'[focused]",
    ])


def _audio(filters, source, trim, cues, frames, fps):
    """Insert silence on the same frame boundaries. Never loop a footstep or gunshot."""
    def count(n):
        return round(n * AUDIO_RATE / fps)

    total = count(frames)
    base = (f"[{source}]{trim}aresample={AUDIO_RATE},aformat=channel_layouts=stereo,"
            f"apad=whole_len={total},atrim=end_sample={total},asetpts=PTS-STARTPTS")
    points = [c.aim for c in cues] + [frames]
    ranges = [(count(a), count(b)) for a, b in zip([0] + points, points) if b > a]
    if len(ranges) > 1:
        filters.append(base + f",asplit={len(ranges)}" + "".join(f"[s{i}]" for i in range(len(ranges))))
    else:
        filters.append(base + "[s0]")
    for i, (a, b) in enumerate(ranges):
        fade = min(round(AUDIO_RATE * .008), (b - a) // 3)
        chain = f"[s{i}]atrim=start_sample={a}:end_sample={b},asetpts=PTS-STARTPTS"
        if fade:
            chain += f",afade=t=in:ss=0:ns={fade},afade=t=out:ss={b - a - fade}:ns={fade}"
        if i or not points[0]:
            chain += f",adelay={HOLD_SECONDS * AUDIO_RATE}S:all=1"
        filters.append(chain + f"[a{i}]")
    filters.append("".join(f"[a{i}]" for i in range(len(ranges))) + f"concat=n={len(ranges)}:v=0:a=1[aout]")


def input_corrections(rows):
    """Verified release edges take precedence over stretched taps in the key trace."""
    presses, intervals = [], []
    for row in rows:
        motion = row.get("motion") or {}
        presses.extend(motion.get("presses", ()))
        buttons = motion.get("mouse_presses", ())
        if buttons:
            presses.extend(buttons)
            intervals.append((min(a for a, _, _ in buttons),
                              min(row["tick"], motion["release_tick"] + demo.MIN_PRESS_TICKS)))
    return presses, intervals


def _piece(cfg, folder, clip, start, stop, origin, rate, rows, keys, *, capture_fit=None, hold_aim=True,
           choose_zoom=None):
    """Render one uninterrupted source interval with a static overlay per throw."""
    from .reel import _game_look

    s, fps = cfg.compose, cfg.record.fps
    w, h = cfg.record.width, cfg.record.height
    info = probe(clip, s.ffmpeg)
    if not math.isfinite(info.fps) or info.fps <= 0:
        raise ValueError("无法读取录制帧率。 Missing recording frame rate.")
    first = math.ceil(start * info.fps - 1e-7)
    limit = min(info.frames, math.ceil(stop * info.fps - 1e-7))
    # Share a single *physical* frame origin across audio, keycaps and video.
    seek, trim, atrim = frame_window(info, first / info.fps, limit / info.fps)
    first_tick = origin + first * rate / info.fps
    frames = math.ceil((limit - first) * fps / info.fps - 1e-7)
    if hold_aim:
        captions = plan_cues(rows, first_tick, rate, fps, frames, info.fps)
    else:
        # A single unconfirmed execute throw is still watchable at normal speed.
        row, = rows
        captions = [Cue(row, 0, 0, None)]
    cues = [c for c in captions if c.source_aim is not None]
    if len(captions) != len(cues):
        print("原录像没有独立的瞄准帧，保留投掷原速。 "
              f"{len(captions) - len(cues)} throws without a separate aim frame kept at normal speed.", flush=True)
    hold = round(HOLD_SECONDS * fps)
    total = frames + len(cues) * hold
    if capture_fit is None:
        game, fit = _game_look(clip.parent.parent, None)
    else:
        game = (info.width, info.height)
        fit = "stretch" if capture_fit == "stretched" else "pad"
    cmd = [s.ffmpeg, "-nostdin", "-y", "-v", "error", "-filter_complex_threads", "1",
           "-ss", str(seek), "-t", f"{stop - seek + .25:.9f}", "-i", str(clip)]
    delay = "+".join(f"gt(N,{c.source_aim})" for c in cues) or "0"
    # Add time immediately after the selected source frame. FPS duplicates
    # that exact picture, rather than the previous or following output frame.
    resize = (f"scale={w}:{h}" if capture_fit == "stretched" else
              f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
    filters = [(f"[0:v]{trim},tpad=stop=2:stop_mode=clone,"
                f"setpts='PTS+({delay})*{HOLD_SECONDS}/TB',fps={fps}:round=up:start_time=0,"
                f"trim=end_frame={total},settb=1/{fps},setpts=N,"
                f"{resize},setsar=1[game]")]
    picture, next_input = "game", 1
    if cfg.overlay.utility_keyboard:
        presses, mouse_intervals = input_corrections(rows)
        if keys is None and presses:
            keys = reel_keys.KeyTrack.empty(rate)
    if cfg.overlay.utility_keyboard and keys:
        freezes = {c.aim: (first_tick + c.source_aim * rate / info.fps, hold) for c in cues}
        layer = keys.layer(cfg, folder / "keys.mov", first_tick, frames, presses=presses,
                           mouse=True, freezes=freezes, mouse_intervals=mouse_intervals)
        cmd.extend(["-i", str(layer)])
        where = ({"clip": clip} if capture_fit is None else {"game": game if fit == "pad" else None})
        filters.append("[game][1:v]" + reel_keys.overlay_filter(s, h, **where) + "[keyed]")
        picture, next_input = "keyed", 2

    if cues:
        area = zoom_area((w, h), game, fit)
        if choose_zoom is not None:
            cue, = cues  # Execute lessons each show one reviewed throw.
            area = choose_zoom(first + cue.source_aim, area)
        filters.append(f"[{picture}]null[paused]")
        _magnify(filters, cmd, folder, next_input, (w, h), area, cues, hold)
        next_input += 1
        picture = "focused"
    starts = [c.start + hold * sum(p.aim < c.start for p in cues) for c in captions] + [total]
    for cue, begin, end in zip(captions, starts, starts[1:]):
        card = render_card((w, h), cue.row, english=s.chapter_lang == "en", game=game, fit=fit)
        box = card.getbbox()
        path = folder / f"label_{next_input}.png"
        patch = card.crop(box)
        if choose_zoom is not None and cues:
            # Long custom names in a pillarboxed lesson must clear the inset.
            available = (w - area[2]) // 2 - box[0] - max(2, round(.01 * w))
            if 0 < available < patch.width:
                patch = patch.resize((available, max(1, round(patch.height * available / patch.width))),
                                     Image.Resampling.LANCZOS)
        patch.save(path)
        cmd.extend(["-i", str(path)])
        tag = f"label{next_input}"
        filters.append(f"[{picture}][{next_input}:v]overlay=x={box[0]}:y={box[1]}:"
                       f"enable='between(n,{begin},{end - 1})'[{tag}]")
        picture, next_input = tag, next_input + 1
    if effects.has_audio(clip, s.ffmpeg):
        _audio(filters, "0:a", atrim + ",", cues, frames, fps)
    else:
        samples = round(total * AUDIO_RATE / fps)
        filters.append(f"anullsrc=r={AUDIO_RATE}:cl=stereo,atrim=end_sample={samples}[aout]")
    # Keep PCM between cuts. Only the final join encodes AAC, avoiding a
    # priming delay for every throw in a long player's reel.
    out = folder / "clip.mov"
    cmd.extend(["-filter_complex", ";".join(filters), "-map", f"[{picture}]", "-map", "[aout]",
                *effects.video_args(s), "-video_track_timescale", "90000", "-c:a", "pcm_s16le", str(out)])
    subprocess.run(cmd, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if probe(out, s.ffmpeg).frames != total:
        raise RuntimeError("道具定格帧数与剪辑计划不符。 Wrong number of frames in the utility edit.")
    return out, total / fps, first_tick, cues


def render(cfg, title, views, lessons, spans, windows, contexts, source):
    from .reel import _log, _reel_destination

    data, sides = source
    fps, rate = cfg.record.fps, data.tickrate
    root, output = pipeline.work_root(cfg), pipeline.videos_dir(cfg)
    output.mkdir(parents=True, exist_ok=True)
    final = free_name(output, safe_filename(title))
    tracks = reel_keys.sources(windows, contexts) if cfg.overlay.utility_keyboard else {}
    markers, durations, parts = [], [], []
    events, seen = {}, set()
    with tempfile.TemporaryDirectory(dir=output, prefix=".utility-") as temp:
        work = Path(temp)
        for i, view in enumerate(views):
            _log(f"对局道具 / Utility {i + 1}/{len(views)} · R{view.round}")
            key = (view.demo, view.steamid, view.round)
            job, plan = contexts[key]
            seg = next(s for s in plan.segments if s.round_number == view.round)
            origin = hlae.actual_starts(job).get(hlae.clip_id(seg), seg.start_tick)
            clip, a, b, _ = spans[view]
            folder = work / str(i)
            folder.mkdir()
            piece, length, first, cues = _piece(cfg, folder, clip, a, b, origin, rate,
                                                lessons[view], tracks.get(clip, (None,))[0])
            parts.append(concat_line(piece) + f"duration {length:.9f}\n")
            durations.append(length)
            if view.steamid not in events:
                events[view.steamid] = video_index.event_rows(data, view.steamid, sides)
            meta = {"round": view.round, "map": data.map_name, "source": Path(view.demo).name,
                    "player": plan.player.name}
            group = [{**meta, "kind": "round", "at": 0, "again": key in seen}]
            seen.add(key)
            for e in events[view.steamid]:
                if e["round"] == view.round and first <= e["tick"] < origin + b * rate:
                    at = (e["tick"] - first) / rate
                    delay = HOLD_SECONDS * sum(c.aim <= at * fps for c in cues)
                    group.append({**meta, **e, "at": at + delay})
            markers.append(group)
        listing = work / "join.txt"
        listing.write_text("".join(parts), encoding="utf-8")
        with _reel_destination(final, root) as staged:
            subprocess.run([cfg.compose.ffmpeg, "-nostdin", "-y", "-v", "error", "-f", "concat",
                            "-safe", "0", "-i", str(listing), "-c:v", "copy", "-c:a", "aac",
                            "-b:a", "192k", "-movflags", "+faststart", str(staged)],
                           check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if probe(staged, cfg.compose.ffmpeg).frames != round(sum(durations) * fps):
                raise RuntimeError("Incomplete utility reel.")
            video_index.write(staged, video_index.flatten(markers, durations),
                              cuts=cut_review.joins(durations, markers))
    _log(f"Done: {final.resolve()}")
    return final
