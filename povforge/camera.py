"""Plan, render and place optional first-person victim replays."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path

from .compose import ComposeSettings, encode_args
from .media import ffprobe_for, probe


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _number(value, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value) if math.isfinite(value) else default


# A victim replay shows the last seconds before death and the body going down
# after it, from the victim's own view (owner request; fixed, not a setting).
VICTIM_BEFORE = 5.0   # seconds before the death
VICTIM_AFTER = 3.0    # seconds after the death
# When CS2 moves the camera off the dead victim, the director notices on the
# next frame. Footage this close to that moment may already show another
# player, so it is never used.
VICTIM_SWITCH_MARGIN = 0.3


def normalize_camera(raw) -> dict:
    """Migrate legacy camera preferences to first-person-only recording.

    Victim replays are one switch: on replays every kill in the reel. A legacy
    per-kill ``selected`` list is dropped (an empty one used to mean "none")."""
    raw = raw if isinstance(raw, dict) else {}
    return {"mode": "pov", "victim": raw.get("victim") is True,
            "placement": "end" if raw.get("placement") == "end" else "after_kill",
            "durations": {"before": VICTIM_BEFORE, "after": VICTIM_AFTER}}


def interleave_replays(span: tuple, insertions: list, fps: float) -> list:
    """Split the main clip on output-frame boundaries; retain each frame once."""
    if not insertions:
        return [span]
    clip, start, end, kills = span
    result, cursor = [], start

    def main(a, b):
        return clip, a, b, [start + k - a for k in kills if a <= start + k < b]

    for at, replay in sorted(insertions, key=lambda entry: entry[0]):
        boundary = min(end, max(cursor, start + math.ceil((at - start) * fps - 1e-8) / fps))
        if boundary > cursor + 1e-8:
            result.append(main(cursor, boundary))
        result.append(replay)
        cursor = boundary
    if cursor < end - 1e-8:
        result.append(main(cursor, end))
    return result


def _victim_map(victims) -> dict[float, list[str]]:
    rows = victims.items() if isinstance(victims, dict) else victims or []
    out = {}
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            continue
        tick, sid = row
        # JSON object keys may be strings, unlike the preferred pair list.
        try:
            t = float(tick)
        except (TypeError, ValueError):
            continue
        if math.isfinite(t) and isinstance(sid, (str, int)) and not isinstance(sid, bool):
            sid = str(sid).strip()
            if sid.isascii() and sid.isdecimal() and 1 <= len(sid) <= 20 and int(sid) > 0:
                group = out.setdefault(t, [])
                if sid not in group:
                    group.append(sid)
    return out


def victim_window(death: int, rate: float, round_bounds: tuple[int, int]) -> tuple[int, int]:
    start, end = round_bounds
    return max(start, death - round(VICTIM_BEFORE * rate)), min(end, death + round(VICTIM_AFTER * rate))


def plan_shots(*, start_tick: float, end_tick: float, kill_ticks, victims,
               steamid: str, tickrate: float, camera, key: str, index: int = 0,
               round_bounds: tuple[int, int] | None = None) -> list[dict]:
    """Plan one first-person replay per known victim, in kill order.

    Placement is decided during assembly. Legacy third-person flags are ignored.
    """
    cfg = normalize_camera(camera)
    rate = _number(tickrate, 0)
    begin, finish = _number(start_tick, 0), _number(end_tick, 0)
    if not cfg["victim"] or rate <= 0 or finish <= begin:
        return []
    kills = sorted({int(t) for t in kill_ticks
                    if not isinstance(t, bool) and isinstance(t, (int, float))
                    and math.isfinite(t) and int(t) == t and begin <= t < finish})
    bounds = round_bounds if round_bounds is not None else (math.ceil(begin), math.floor(finish))
    length = (finish - begin) / rate
    known, shots = _victim_map(victims), []
    for focus in kills:
        # The main edit chooses the kills. Each independent capture uses the round's clock.
        start, end = victim_window(focus, rate, bounds)
        if start >= focus or end < focus:
            continue
        for sid in known.get(focus, []):
            if sid == str(steamid):
                continue
            identity = [str(key), str(steamid), sid, "victim", start, end, focus]
            digest = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()[:20]
            shots.append({"id": f"shot_victim_{digest}", "start": start, "end": end,
                          "steamid": sid, "cam": "pov", "focus": focus, "death": focus, "kind": "victim",
                          "at": length, "until": length, "insert": True,
                          "audio_at": (start - begin) / rate})
    return shots


def _has_audio(path: Path, ffmpeg: str) -> bool:
    result = subprocess.run(
        [ffprobe_for(ffmpeg), "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True, creationflags=_NO_WINDOW)
    return bool(result.stdout.strip())


def victim_hold_frames(live_frames: int, seconds_to_death: float, fps: float) -> int:
    """Fill at most one second of an unavailable death view with its last verified frame."""
    target = round((seconds_to_death + VICTIM_AFTER) * fps)
    return min(math.floor(fps), max(0, target - live_frames))


def _prepare_shots(*, start: float, end: float, shots: list[dict], shot_paths: dict,
                   actual_starts: dict, tickrate: float, fps: float,
                   compose: ComposeSettings) -> list[dict]:
    """Align real recorded frames and sound to the source demo timeline."""
    if tickrate <= 0 or fps <= 0 or end <= start:
        raise ValueError("Camera rendering needs a valid time range, tick rate and frame rate.")
    frame = 1 / fps
    usable = []

    def fallback(shot, reason):
        print(f"Victim replay {shot['id']}: {reason}; skipping replay.", flush=True)

    for shot in shots:
        if shot.get("kind") != "victim" or shot.get("cam") != "pov":
            raise ValueError("Only first-person victim replays can be appended.")
        sid = shot["id"]
        path = shot_paths.get(sid)
        if path is None or not Path(path).is_file():
            fallback(shot, "recording is missing")
            continue
        actual = _number(actual_starts.get(sid), float("nan"))
        if not math.isfinite(actual):
            fallback(shot, "its actual recording start is unknown")
            continue
        offset = (shot["start"] - actual) / tickrate
        try:
            info = probe(Path(path), compose.ffmpeg)
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
            fallback(shot, "the recording could not be read")
            continue
        source_fps = info.fps or fps
        first_frame = round(offset * source_fps)
        end_tick = shot["end"]
        death = _number(shot.get("death"), float("nan"))
        cut = _number(shot.get("cut"), float("nan"))
        available = info.frames
        if math.isfinite(cut):
            # The handoff is confirmed only after death. Frame rounding must
            # never include the next observed player, even for one frame.
            safe_end = cut - tickrate * VICTIM_SWITCH_MARGIN
            if math.isfinite(death) and cut >= death:
                safe_end = max(death, safe_end)
            end_tick = min(end_tick, safe_end)
            # The handoff is detected on a rendered frame. If the encoder
            # armed a frame late, that final physical frame is already unsafe.
            available -= 1
        last_frame = math.floor((end_tick - actual) / tickrate * source_fps + 1e-8)
        last_frame = min(available, last_frame)
        # Tick and video clocks can differ by one or two frames at each edge.
        # A short native death view is fine; losing the approach to death is not.
        edge = max(2 * frame, 1 / tickrate) + 1e-8
        required_end = min(shot["end"], death) if math.isfinite(death) else shot["end"]
        if (first_frame / source_fps < -edge
                or last_frame / source_fps + edge < (required_end - actual) / tickrate):
            fallback(shot, "the recording does not cover the requested time")
            continue
        first_frame = max(0, first_frame)
        live_frames = math.floor((last_frame - first_frame) / source_fps * fps + 1e-8)
        if live_frames < 1:
            fallback(shot, "the recording has no complete output frame")
            continue
        offset = first_frame / source_fps
        hold = (victim_hold_frames(live_frames, (death - actual) / tickrate - offset, fps)
                if math.isfinite(death) else 0)
        usable.append({"path": Path(path), "offset": offset, "first": first_frame, "last": last_frame,
                       "live_frames": live_frames, "hold": hold})
    return usable


def render_replay(*, clip: Path, start: float, end: float, shot: dict,
                  shot_paths: dict, actual_starts: dict, tickrate: float,
                  out: Path, size: tuple[int, int], fps: float,
                  compose: ComposeSettings) -> tuple[Path, float, float, list[float]] | None:
    """Render verified victim footage with its own audio, including outside the main clip."""
    usable = _prepare_shots(start=start, end=end, shots=[shot], shot_paths=shot_paths,
                           actual_starts=actual_starts, tickrate=tickrate, fps=fps, compose=compose)
    if not usable:
        return None
    view = usable[0]
    frames = view["live_frames"] + view["hold"]
    duration = frames / fps
    live_duration = view["live_frames"] / fps
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [compose.ffmpeg, "-y", "-v", "error", "-filter_complex_threads", "1",
           "-i", str(view["path"])]
    audio_input = 0
    if not _has_audio(view["path"], compose.ffmpeg):
        audio_input = 1
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    width, height = size
    filters = [
        f"[0:v]trim=start_frame={view['first']}:end_frame={view['last']},setpts=PTS-STARTPTS,"
        f"scale={width}:{height}:flags=lanczos,setsar=1,fps={fps},trim=end_frame={view['live_frames']},"
        f"tpad=stop={view['hold']}:stop_mode=clone,format=yuv420p[vout]",
        f"[{audio_input}:a]atrim=start={view['offset']:.9f}:duration={live_duration:.9f},asetpts=PTS-STARTPTS,"
        f"aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={duration:.9f},"
        f"atrim=duration={duration:.9f}[aout]",
    ]
    cmd += ["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", "[aout]"]
    cmd += encode_args(compose) + ["-t", f"{duration:.9f}", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, creationflags=_NO_WINDOW)
    if probe(out, compose.ffmpeg).frames != frames:
        raise RuntimeError("Victim replay export did not match the planned video frame count.")
    return out, 0.0, duration, []
