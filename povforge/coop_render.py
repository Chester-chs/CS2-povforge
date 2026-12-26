"""Record and assemble each clutch with its own first-person replays."""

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
from .demo import event_round_end
from .media import probe
from .model import Plan
from .overlay import font
from .overlay.reel_keys import KeyTrack, cut_args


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
    death: int | None = None  # A victim's own death view can end early on observer handoff.
    result_from: int | None = None

    def shot(self, data):
        # Give the director time to lock before the first frame we actually use.
        start = max(0, self.start - math.ceil(data.tickrate / 2))
        shot = {"id": f"coop_{self.player}_{start}_{self.end}", "cam": "pov",
                "steamid": self.player, "start": start, "end": self.end}
        if self.death is not None:
            shot.update(id=f"{shot['id']}_death{self.death}", death=self.death)
        elif self.result_from is not None:
            shot.update(id=f"{shot['id']}_result{self.result_from}", resultFrom=self.result_from)
        return shot


def _layout(items, sources, choice, fps):
    candidates = {}
    for demo, automatic in {(item.demo, item.auto_director) for item in items}:
        data, sides = sources[demo]
        candidates[demo, automatic] = {(row["round"], frozenset(row["players"])): row
                                       for row in coop.clutch_rounds(data, sides, automatic=automatic)}
    pieces = []
    seen = set()
    selected = None if choice.get("selected") is None else set(choice["selected"])
    demo_order = {demo: n for n, demo in enumerate(sources)}
    for item in sorted(items, key=lambda i: (demo_order[i.demo], i.round)):
        key = (item.demo, item.round)
        if key in seen:
            raise ValueError("Select each co-op round once.")
        seen.add(key)
        pair = frozenset(sid for sid in (item.steamid, item.teammate) if sid)
        row = candidates[item.demo, item.auto_director].get((item.round, pair))
        if row is None:
            raise ValueError(f"Round {item.round} has no clutch with the selected players.")
        data, _ = sources[item.demo]
        names = {p.steamid: p.name for p in data.players}
        meta = {"round": item.round, "map": data.map_name, "source": Path(item.demo).name}
        if item.auto_director:
            views = [coop.CoopView(**view) for view in row["auto_views"]]
            origin = row["body_start_tick"]
            primary = row["primary"]
        else:
            views = coop.plan_round(row, item.steamid, item.teammate, item.switches)
            origin = row["start_tick"]
            primary = item.steamid

        def frame(tick):
            return round((tick - origin) * fps / data.tickrate)

        kills = sorted(row["kills"], key=lambda e: e["tick"])
        round_frames = frame(row["end_tick"])
        # Index on the same quantized clock as the video. A death or trade in a
        # sub-frame POV interval still belongs to a visible output frame.
        marks = [(0, {**meta, "kind": "round", "player": names.get(primary, primary)})]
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
            markers = ([{**meta, "at": 0, "kind": "replay", "player": names.get(view.steamid, view.steamid)}]
                       if view.teammate_replay else
                       [{**mark, "at": (at - first) / fps} for at, mark in marks if first <= at < stop])
            offset = first / fps - (view.start_tick - origin) / data.tickrate
            pieces.append(Piece(item.demo, view.steamid, view.start_tick, view.end_tick, duration, markers,
                                item.round, row["won"], offset, result_from=view.result_from))
        if choice["victim"]:
            round_info = next(r for r in data.rounds if r.number == item.round)
            freeze = round_info.freeze_end_tick
            limit = min(event_round_end(data, round_info), data.last_tick)
            for kill in kills:
                sid, victim, tick = kill["attacker"], kill["victim"], kill["tick"]
                if selected is not None and coop.event_key(item.demo, sid, tick, victim) not in selected:
                    continue
                # A kill can open the clutch. Its enemy POV may start before the pair was left alone.
                start, end = camera.victim_window(tick, data.tickrate, (freeze, limit))
                frames = round((end - start) * fps / data.tickrate)
                if frames <= 0 or start >= tick:
                    continue
                marker = {**meta, "kind": "replay", "at": 0, "player": names.get(victim, victim),
                          "victim": names.get(victim, victim), "weapon": kill["weapon"], "headshot": kill["headshot"]}
                pieces.append(Piece(item.demo, victim, start, end, frames / fps, [marker], item.round,
                                    row["won"], replay=True, death=tick))
    if not pieces:
        raise ValueError("Select a co-op round with at least one frame of footage.")
    return pieces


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


def _write_part(cfg, path, inputs, frames, samples, scaling="native", *, pad_rounding=False,
                keyboard: Path | None = None):
    """Emit an exact number of video frames and PCM samples, without AAC priming at cuts."""
    width, height, fps = cfg.record.width, cfg.record.height, cfg.record.fps
    geometry = f"scale={width}:{height}"
    if scaling != "stretched":
        geometry += f":force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
    # A main POV interval may round its end up by one frame. A victim replay
    # already ends on a verified whole frame and must cut there immediately.
    rounding = ",tpad=stop=1:stop_mode=clone" if pad_rounding else ""
    video = f"{geometry},setsar=1,fps={fps}{rounding},trim=end_frame={frames},setpts=PTS-STARTPTS"
    audio = f"aresample={AUDIO_RATE},apad,atrim=end_sample={samples},asetpts=PTS-STARTPTS"
    video_args = ["-vf", video]
    if keyboard is not None:
        game = None
        if scaling == "black_bars":
            info = probe(Path(inputs[-1]), cfg.compose.ffmpeg)
            game = (info.width, info.height)
        video_args = cut_args(cfg.compose, height, keyboard, video, game=game)
    subprocess.run([cfg.compose.ffmpeg, "-y", "-v", "error", *inputs, *video_args, "-af", audio,
                    "-c:v", "libx264", "-preset", cfg.compose.preset, "-crf", str(cfg.compose.crf),
                    "-pix_fmt", "yuv420p", "-video_track_timescale", "90000", "-c:a", "pcm_s16le",
                    "-ar", str(AUDIO_RATE), "-ac", "2", str(path)], check=True)
    if probe(path, cfg.compose.ffmpeg).frames != frames:
        raise RuntimeError("Co-op export did not match the planned video frame count.")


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
    with reel._reel_destination(final, pipeline.work_root(cfg)) as staged:
        subprocess.run([cfg.compose.ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(staged)],
                       check=True)
        from . import cut_review
        markers, durations = [p.markers for p in pieces], [p.duration for p in pieces]
        video_index.write(staged, video_index.flatten(markers, durations), cuts=cut_review.joins(durations, markers))
    reel._log(f"Done: {final.resolve()}")
    return final


def run_coop(cfg, title, items, placeholder, fx, *, trial=False):
    sources = reel_events.load_sources(cfg, items)
    choice = coop.normalize_camera((fx or {}).get("camera"), automatic=any(i.auto_director for i in items))
    pieces = _layout(items, sources, choice, cfg.record.fps)
    if trial:
        from .trial import announce, clutch_pieces
        pieces = clutch_pieces(pieces, sources, cfg.record.fps)
        shot = next((p for p in pieces if any(m['kind'] == 'kill' for m in p.markers)), pieces[0])
        data = sources[shot.demo][0]
        player = next((p.name for p in data.players if p.steamid == shot.player), shot.player)
        announce(data.map_name, shot.round, player, 'clutch')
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
            # Keep the body and opponent takes in separate namespaces, including
            # the rare case in which two intervals share a player and tick range.
            job = work / ("coop replay takes" if replay else "coop takes") / group
            if placeholder:
                for shot in shots.values():
                    path = Path(tmp) / f"{group}_{'replay' if replay else 'body'}_{shot['id']}.mp4"
                    _placeholder(cfg, path, (shot["end"] - shot["start"]) / data.tickrate)
                    takes[demo, replay, shot["id"]] = path, shot["start"], "native", None
            else:
                from . import coop_capture
                capture_order = sorted(shots.values(), key=lambda shot: (shot["end"], shot["start"]))
                reel._log(f"Recording co-op: {Path(demo).name}, {len(shots)} POV intervals.")
                recorded = coop_capture.record_shots(plan, job, cfg.record, cfg.compose.ffmpeg, capture_order)
                for shot in capture_order:
                    takes[demo, replay, shot["id"]] = recorded[shot["id"]]

        frame_cursor = 0
        parts = []
        tracks: dict[tuple[Path, str], KeyTrack | None] = {}
        for i, piece in enumerate(pieces):
            reel._log(f"Cutting the reel {i + 1}/{len(pieces)}")
            scaling = "native"
            if piece.player:
                data = sources[piece.demo][0]
                path, actual, scaling, safe_end = takes[piece.demo, piece.replay, piece.shot(data)["id"]]
                info = probe(path, cfg.compose.ffmpeg)
                if info.fps <= 0 or info.frames <= 0:
                    raise RuntimeError("The recorded POV has no playable frames.")
                requested = (piece.start - actual) / data.tickrate + piece.frame_offset
                start = round(requested * info.fps) / info.fps
                available = info.frames / info.fps
                tolerance = 1 / cfg.record.fps + 1e-6
                required = piece.duration
                if piece.death is not None:
                    until_death = (piece.death - actual) / data.tickrate - max(0, start)
                    required = min(required, until_death)
                if start < -tolerance or start + required > available + tolerance:
                    # The director reached this POV too late or the encoder lost footage.
                    # Removing just this take makes HLAE retry it on the next attempt.
                    path.unlink(missing_ok=True)
                    raise RuntimeError("The recorded POV does not cover the full co-op interval; retry the recording.")
                if piece.death is not None:
                    safe_stop = available
                    if safe_end is not None:
                        safe_stop = min((info.frames - 1) / info.fps, (safe_end - actual) / data.tickrate)
                    verified = math.floor((safe_stop - max(0, start)) * cfg.record.fps + 1e-8)
                    live = min(round(piece.duration * cfg.record.fps), verified)
                    if live <= 0:
                        raise RuntimeError("No verified victim POV frames remain before the camera switch.")
                    piece.duration = live / cfg.record.fps
                # FFmpeg seeks at microsecond precision; land immediately before
                # the intended frame timestamp even at fractional frame times.
                inputs = ["-ss", f"{max(0, start - .000002):.9f}", "-i", str(path)]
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
            keyboard = None
            if piece.player and cfg.overlay.reel_keyboard:
                # Replays can rewind time or follow an opponent. Only the demo
                # and current POV identify a track, never the output cursor.
                key = (data.path, piece.player)
                if key not in tracks:
                    tracks[key] = KeyTrack.from_demo(data.path, piece.player, data.tickrate)
                track = tracks[key]
                if track is not None:
                    first = piece.start + piece.frame_offset * data.tickrate
                    handoff = piece.death if piece.death is not None else piece.result_from
                    keyboard = track.layer(cfg, Path(tmp) / f"keys_{i:04d}.mov", first, frames,
                                           death_tick=handoff)
            _write_part(cfg, part, inputs, frames, samples, scaling, keyboard=keyboard,
                        pad_rounding=piece.player is not None and piece.death is None)
            parts.append(part)
        return _publish(cfg, title, pieces, parts, Path(tmp))
