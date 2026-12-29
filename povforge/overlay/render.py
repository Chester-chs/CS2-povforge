"""Render overlay layers for each clip.

Changing layers (minimap, keyboard, HUD) are written as QuickTime Animation
(qtrle) .mov files with alpha, frame-for-frame aligned with the recorded clip.
Fixed images (crosshair, sniper scope) are drawn once as PNG; for those we
only store *when* they are visible, and ffmpeg switches them on and off.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..model import Plan, Segment
from ..timeline import Track, frame_count, frame_to_tick
from .hud import HudRenderer, intervals
from .keyboard import KeyboardRenderer
from .minimap import MinimapRenderer
from .playerbar import PlayerBarRenderer


class _Sink:
    """Pipe raw RGBA frames into an ffmpeg process."""

    def __init__(self, path: Path, size: tuple[int, int], fps: float, ffmpeg: str = "ffmpeg"):
        self.path = path
        self.proc = subprocess.Popen(
            [ffmpeg, "-y", "-loglevel", "error",
             "-f", "rawvideo", "-pix_fmt", "rgba",
             "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-",
             "-c:v", "qtrle", "-pix_fmt", "argb", str(path)],
            stdin=subprocess.PIPE,
        )

    def write(self, data: bytes) -> None:
        self.proc.stdin.write(data)

    def close(self) -> None:
        self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed writing {self.path}")


def render_segment(
    plan: Plan,
    seg: Segment,
    track: Track,
    out_dir: Path,
    fps: float,
    minimap: MinimapRenderer | None = None,
    keyboard: KeyboardRenderer | None = None,
    offset_frames: float = 0.0,
    ffmpeg: str = "ffmpeg",
    start_tick: float | None = None,
    frames: int | None = None,
    hud: HudRenderer | PlayerBarRenderer | None = None,
    kills: list[tuple[int, bool]] | None = None,
) -> dict[str, Path]:
    """Render overlay layers for one clip; returns {layer name: file}.

    ``start_tick`` is the demo tick of the clip's first frame (the recorder
    reports the exact value); ``frames`` is the clip's real frame count.
    Both default to the planned values. ``kills`` are the player's kills as
    (tick, headshot), for the skulls on the player bar. Visibility of the fixed crosshair and
    scope images is saved to ``<round>_static.json``.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    start = seg.start_tick if start_tick is None else start_tick
    n = frames or frame_count(seg.start_tick, seg.end_tick, plan.tickrate, fps)
    me_id = plan.player.steamid
    stem = f"r{seg.round_number:02d}"

    sinks: dict[str, _Sink] = {}
    if minimap is not None:
        sinks["minimap"] = _Sink(out_dir / f"{stem}_minimap.mov", minimap.layer_size, fps, ffmpeg)
    if keyboard is not None:
        sinks["keyboard"] = _Sink(out_dir / f"{stem}_keyboard.mov", keyboard.size, fps, ffmpeg)
    if hud is not None:
        sinks["hud"] = _Sink(out_dir / f"{stem}_hud.mov", hud.size, fps, ffmpeg)

    crosshair, scope = [], []
    my_kills = sorted(kills or [])
    start_round = seg.start_tick  # the clip starts in freeze time, so no kill comes before
    rounds = plan.continuous_rounds
    current = 0
    empty = {}
    if rounds:
        if keyboard is not None:
            empty["keyboard"] = bytes(keyboard.size[0] * keyboard.size[1] * 4)
        if hud is not None:
            empty["hud"] = bytes(hud.size[0] * hud.size[1] * 4)
    try:
        for i in range(n):
            tick = frame_to_tick(i, start, plan.tickrate, fps, offset_frames)
            native = False
            if rounds:
                # Sync offsets shift input samples, never the camera handoff.
                visible = frame_to_tick(i, start, plan.tickrate, fps)
                while current + 1 < len(rounds) and visible >= rounds[current + 1].start_tick:
                    current += 1
                r = rounds[current]
                start_round = r.start_tick
                native = ((r.death_tick is not None and visible >= r.death_tick)
                          or (current == len(rounds) - 1 and visible >= r.end_tick))
            st = track.hud(tick)
            crosshair.append(not native and st.alive and not st.scoped)
            scope.append(not native and st.alive and st.scoped)
            if minimap is not None or isinstance(hud, PlayerBarRenderer):
                players = track.players(tick)
                me = next((p for p in players if p.steamid == me_id), None)
            if minimap is not None:
                util = track.utility_at(tick) if minimap.show_utility else None
                sinks["minimap"].write(minimap.render(me, players, st.place if st.alive else "", util))
            if native:
                # A teammate's native view must never carry our player's inputs or stats.
                for name, blank in empty.items():
                    sinks[name].write(blank)
                continue
            if keyboard is not None:
                sinks["keyboard"].write(keyboard.render(track.keys(tick)))
            if isinstance(hud, PlayerBarRenderer):
                round_kills = tuple(hs for t, hs in my_kills if start_round <= t <= tick)
                sinks["hud"].write(hud.render(st, me.team if me else 0, round_kills))
            elif hud is not None:
                sinks["hud"].write(hud.render(st))
    finally:
        for s in sinks.values():
            s.close()

    static = {"crosshair": intervals(crosshair, fps), "scope": intervals(scope, fps)}
    static_file = out_dir / f"{stem}_static.json"
    static_file.write_text(json.dumps(static))
    out = {k: s.path for k, s in sinks.items()}
    out["static"] = static_file
    return out
