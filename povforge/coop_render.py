"""Record both teammates on one round clock, then append the chosen enemy POVs."""

from __future__ import annotations

import hashlib
import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from . import camera, coop, hlae, pipeline, reel, reel_events, video_index
from .compose import AUDIO_RATE, concat_line, free_name, safe_filename
from .media import probe
from .model import Plan
from .overlay import font


@dataclass
class Piece:
    demo: str
    player: str  # Empty for the interval after the second teammate dies.
    start: int
    end: int
    duration: float  # Shared output-frame clock for adjacent body cuts.
    markers: list
    round: int
    won: bool | None
    frame_offset: float = 0.0  # Align this POV's source audio and first frame to the shared cut.
    replay: bool = False

    def shot(self, data):
        # Give the director time to lock before the first frame we actually use.
        start = max(0, self.start - math.ceil(data.tickrate / 2))
        return {"id": f"coop_{self.player}_{start}_{self.end}", "cam": "pov",
                "steamid": self.player, "start": start, "end": self.end}


def _layout(items, sources, choice, fps):
    candidates = {}
    for demo, (data, sides) in sources.items():
        candidates[demo] = {(row["round"], frozenset(row["players"])): row
                            for row in coop.clutch_rounds(data, sides)}
    body, replays = [], []
    seen = set()
    selected = None if choice["selected"] is None else set(choice["selected"])
    demo_order = {demo: n for n, demo in enumerate(sources)}
    for item in sorted(items, key=lambda i: (demo_order[i.demo], i.round)):
        key = (item.demo, item.round)
        if key in seen:
            raise ValueError("Select each co-op round once.")
        seen.add(key)
        pair = frozenset((item.steamid, item.teammate))
        row = candidates[item.demo].get((item.round, pair))
        if row is None:
            raise ValueError(f"Round {item.round} has no clutch with these two teammates.")
        data, _ = sources[item.demo]
        names = {p.steamid: p.name for p in data.players}
        meta = {"round": item.round, "map": data.map_name, "source": Path(item.demo).name}
        views = coop.plan_round(row, item.steamid, item.teammate, item.switches)

        def frame(tick):
            return round((tick - row["start_tick"]) * fps / data.tickrate)

        kills = sorted(row["kills"], key=lambda e: e["tick"])
        round_frames = frame(row["end_tick"])
        # Index on the same quantized clock as the video. A death or trade in a
        # sub-frame POV interval still belongs to a visible output frame.
        marks = [(0, {**meta, "kind": "round", "player": names[item.steamid]})]
        for kill in kills:
            marks.append((min(frame(kill["tick"]), round_frames - 1),
                          {**meta, "kind": "kill", "player": names.get(kill["attacker"], kill["attacker"]),
                           "victim": names.get(kill["victim"], kill["victim"]), "weapon": kill["weapon"],
                           "headshot": kill["headshot"]}))
        for sid, tick in row["deaths"].items():
            marks.append((min(frame(tick), round_frames - 1),
                          {**meta, "kind": "death", "player": names.get(sid, sid), "victim": names.get(sid, sid)}))
        for view in views:
            first, stop = frame(view.start_tick), frame(view.end_tick)
            duration = (stop - first) / fps
            if duration <= 0:
                continue  # No frame of the final movie falls in this interval.
            markers = [{**mark, "at": (at - first) / fps} for at, mark in marks if first <= at < stop]
            offset = first / fps - (view.start_tick - row["start_tick"]) / data.tickrate
            body.append(Piece(item.demo, view.steamid, view.start_tick, view.end_tick, duration, markers,
                              item.round, row["won"], offset))
        if choice["victim"]:
            freeze = next(r.freeze_end_tick for r in data.rounds if r.number == item.round)
            for kill in kills:
                sid, victim, tick = kill["attacker"], kill["victim"], kill["tick"]
                if selected is not None and camera.event_key(item.demo, sid, tick, victim) not in selected:
                    continue
                # A kill can open the clutch. Its enemy POV may start before the pair was left alone.
                end = tick - 1
                start = max(freeze, end - round(choice["durations"]["victim"] * data.tickrate))
                frames = round((end - start) * fps / data.tickrate)
                if frames <= 0:
                    raise ValueError(f"Round {item.round}: no first-person frames precede this opponent's death.")
                marker = {**meta, "kind": "replay", "at": 0, "player": names.get(victim, victim),
                          "victim": names.get(victim, victim), "weapon": kill["weapon"], "headshot": kill["headshot"]}
                replays.append(Piece(item.demo, victim, start, end, frames / fps, [marker], item.round,
                                     row["won"], replay=True))
    if not body:
        raise ValueError("Select a co-op round with at least one frame of footage.")
    return body + replays


def _card(cfg, path, piece):
    width, height = cfg.record.width, cfg.record.height
    still = Image.new("RGB", (width, height), (26, 29, 34))
    draw = ImageDraw.Draw(still)
    zh = cfg.compose.chapter_lang == "zh"
    heading = f"第 {piece.round} 回合" if zh else f"ROUND {piece.round}"
    draw.text((width / 2, height * .40), heading, font=font(height * .045, cjk=zh),
              fill="white", anchor="mm")
    message = "两名选手均已阵亡" if zh else "Both players eliminated"
    draw.text((width / 2, height * .51), message, font=font(height * .049, cjk=zh),
              fill="white", anchor="mm")
    result = ({True: "本回合胜利", False: "本回合失利", None: "等待回合结束"} if zh else
              {True: "Round won", False: "Round lost", None: "Waiting for round end"})
    draw.text((width / 2, height * .60), result[piece.won], font=font(height * .036, cjk=zh),
              fill="white", anchor="mm")
    still.save(path)


def _placeholder(cfg, path, duration):
    subprocess.run([cfg.compose.ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"color=0x3a3f47:s={cfg.record.width}x{cfg.record.height}:r={cfg.record.fps}",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(duration),
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)], check=True)


def _write_part(cfg, path, inputs, frames, samples):
    """Emit an exact number of video frames and PCM samples, without AAC priming at cuts."""
    width, height, fps = cfg.record.width, cfg.record.height, cfg.record.fps
    # The capture is checked against the demo clock before encoding. Up to one
    # repeated boundary frame handles HLAE rounding from demo ticks to frames.
    video = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},"
             f"tpad=stop=1:stop_mode=clone,trim=end_frame={frames},setpts=PTS-STARTPTS")
    audio = f"aresample={AUDIO_RATE},apad,atrim=end_sample={samples},asetpts=PTS-STARTPTS"
    subprocess.run([cfg.compose.ffmpeg, "-y", "-v", "error", *inputs, "-vf", video, "-af", audio,
                    "-c:v", "libx264", "-preset", cfg.compose.preset, "-crf", str(cfg.compose.crf),
                    "-pix_fmt", "yuv420p", "-video_track_timescale", "90000", "-c:a", "pcm_s16le",
                    "-ar", str(AUDIO_RATE), "-ac", "2", str(path)], check=True)


def _publish(cfg, title, pieces, parts, work):
    listing = work / "list.txt"
    # The concat demuxer reads durations in integer microseconds. Quantize the
    # accumulated clock, not individual cuts, to avoid drift at e.g. 144 FPS.
    lines = []
    frames = previous_us = 0
    for path, piece in zip(parts, pieces, strict=True):
        frames += round(piece.duration * cfg.record.fps)
        end_us = round(frames * 1_000_000 / cfg.record.fps)
        lines.append(concat_line(path) + f"duration {(end_us - previous_us) / 1_000_000:.6f}\n")
        previous_us = end_us
    listing.write_text("".join(lines), encoding="utf-8")
    destination = pipeline.videos_dir(cfg)
    destination.mkdir(parents=True, exist_ok=True)
    final = free_name(destination, safe_filename(title))
    with reel._reel_destination(final) as staged:
        subprocess.run([cfg.compose.ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(staged)],
                       check=True)
        video_index.write(staged, video_index.flatten([p.markers for p in pieces], [p.duration for p in pieces]))
    reel._log(f"Done: {final.resolve()}")
    return final


def run_coop(cfg, title, items, placeholder, fx):
    sources = reel_events.load_sources(cfg, items)
    choice = camera.normalize_camera((fx or {}).get("camera"))
    pieces = _layout(items, sources, choice, cfg.record.fps)
    # Validate every range, side and target before touching the recording process.
    batches = {}
    for piece in pieces:
        if piece.player:
            data = sources[piece.demo][0]
            shot = piece.shot(data)
            shot["player"] = next((p.name for p in data.players if p.steamid == piece.player), piece.player)
            batches.setdefault((piece.demo, piece.replay), {})[shot["id"]] = shot
    for shots in batches.values():
        hlae._validated_shots(list(shots.values()))
    work = pipeline.work_root(cfg)
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="coop-edit-", dir=work) as tmp:
        takes = {}
        for (demo, replay), shots in batches.items():
            data = sources[demo][0]
            primary = next(item.steamid for item in items if item.demo == demo)
            plan = Plan(str(data.path.resolve()), data.map_name, data.tickrate,
                        next(p for p in data.players if p.steamid == primary))
            group = hashlib.sha256(str(data.path.resolve()).casefold().encode()).hexdigest()[:20]
            # Start enemy POVs in a fresh CS2 session: rewinding after round_end
            # can leave the result banner on screen. Old body takes remain reusable.
            job = work / ("coop replay takes" if replay else "coop takes") / group
            if placeholder:
                for shot in shots.values():
                    path = Path(tmp) / f"{group}_{'replay' if replay else 'body'}_{shot['id']}.mp4"
                    _placeholder(cfg, path, (shot["end"] - shot["start"]) / data.tickrate)
                    takes[demo, replay, shot["id"]] = path, shot["start"]
            else:
                # Finish all earlier moments before CS2 displays the round result.
                # The final edit below still follows the body, then the chosen replays.
                capture_order = sorted(shots.values(), key=lambda shot: (shot["end"], shot["start"]))
                reel._log(f"Recording co-op: {Path(demo).name}, {len(shots)} POV intervals.")
                paths = hlae.record(plan, job, cfg.record, cfg.compose.ffmpeg,
                                    extra_shots=capture_order, shots_only=True)
                starts = hlae.actual_starts(job)
                for shot, path in zip(capture_order, paths, strict=True):
                    shot_id = shot["id"]
                    if shot_id not in starts:
                        raise RuntimeError("Missing POV recording timestamp; retry the recording.")
                    takes[demo, replay, shot_id] = path, starts[shot_id]

        frame_cursor = 0
        parts = []
        for i, piece in enumerate(pieces):
            reel._log(f"Cutting the reel {i + 1}/{len(pieces)}")
            if piece.player:
                data = sources[piece.demo][0]
                path, actual = takes[piece.demo, piece.replay, piece.shot(data)["id"]]
                start = (piece.start - actual) / data.tickrate + piece.frame_offset
                info = probe(path, cfg.compose.ffmpeg)
                if info.fps <= 0 or info.frames <= 0:
                    raise RuntimeError("The recorded POV has no playable frames.")
                available = info.frames / info.fps
                tolerance = 1 / cfg.record.fps + 1e-6
                if start < -tolerance or start + piece.duration > available + tolerance:
                    # The director reached this POV too late or the encoder lost footage.
                    # Removing just this take makes HLAE retry it on the next attempt.
                    path.unlink(missing_ok=True)
                    raise RuntimeError("The recorded POV does not cover the full co-op interval; retry the recording.")
                inputs = ["-ss", f"{max(0, start):.9f}", "-i", str(path)]
            else:
                path = Path(tmp) / f"round_status_{i}.png"
                _card(cfg, path, piece)
                inputs = ["-loop", "1", "-framerate", str(cfg.record.fps), "-i", str(path),
                          "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            frames = round(piece.duration * cfg.record.fps)
            start_sample = round(frame_cursor * AUDIO_RATE / cfg.record.fps)
            frame_cursor += frames
            samples = round(frame_cursor * AUDIO_RATE / cfg.record.fps) - start_sample
            part = Path(tmp) / f"piece_{i:04d}.mov"
            _write_part(cfg, part, inputs, frames, samples)
            parts.append(part)
        return _publish(cfg, title, pieces, parts, Path(tmp))
