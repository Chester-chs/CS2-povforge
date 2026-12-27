"""Attach keyboard and mouse layers to the original POV clock before editing a reel."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .. import demo, hlae
from ..compose import keyboard_xy
from ..timeline import Track, frame_to_tick
from .keyboard import KeyboardRenderer, KeycapsRenderer
from .render import _Sink


@dataclass
class KeyTrack:
    track: Track
    rate: float

    @classmethod
    def _read(cls, keys, rate):
        if keys.empty or not any(field in keys for field in KeyboardRenderer.FIELDS):
            print("No input data for this POV. 已略过没有动作数据的按键层。", flush=True)
            return None
        return cls(Track(pd.DataFrame(columns=["steamid"]), keys), rate)

    @classmethod
    def from_demo(cls, path, player, rate):
        return cls._read(demo._load_keys(demo._parser(Path(path)), player), rate)

    @classmethod
    def empty(cls, rate):
        """Use confirmed events alone when an old take has no saved button trace."""
        return cls(Track(pd.DataFrame(columns=["steamid"])), rate)

    def layer(self, cfg, output_path: Path, start_tick: float, frames: int, *, death_tick=None,
              hidden=(), presses=(), mouse=True, freezes=None, mouse_intervals=()) -> Path:
        fps, overlay = cfg.record.fps, cfg.overlay
        renderer_type = KeyboardRenderer if mouse else KeycapsRenderer
        renderer = renderer_type(scale=overlay.keyboard_scale * cfg.record.height / 1080,
                                 bindings=overlay.key_bindings)
        sink = _Sink(output_path, renderer.size, fps, cfg.compose.ffmpeg)
        blank = bytes(renderer.size[0] * renderer.size[1] * 4)

        def timeline():
            for i in range(frames):
                if freezes and i in freezes:
                    yield freezes[i]
                yield frame_to_tick(i, start_tick, self.rate, fps), 1

        try:
            for visible_tick, repeats in timeline():
                tick = visible_tick + overlay.sync_offset_frames * self.rate / fps
                inactive = (death_tick is not None and visible_tick >= death_tick)
                if hidden and any(begin <= visible_tick < end for begin, end in hidden):
                    inactive = True
                state = self.track.keys(tick)
                # Saved keyboard traces stretch taps. During a verified grenade
                # hold the original mouse edges take priority, including key-up.
                if mouse and any(a <= tick < b for a, b in mouse_intervals):
                    state["FIRE"] = state["RIGHTCLICK"] = False
                for start, end, action in presses:
                    if start <= tick < end:
                        state[action] = True
                frame = blank if inactive else renderer.render(state)
                for _ in range(repeats):
                    sink.write(frame)
        finally:
            sink.close()
        return output_path


def overlay_filter(settings, height, *, clip=None, game=None):
    x, y = keyboard_xy(settings, height, clip=clip, game=game)
    return f"overlay=x={x}:y={y}:eof_action=pass"


def cut_args(settings, height: int, path: Path, base: str, *, clip=None, game=None) -> list[str]:
    overlay = overlay_filter(settings, height, clip=clip, game=game)
    graph = f"[0:v]{base}[pov];[pov][1:v]{overlay}[keyboard_video]"
    return ["-i", str(path), "-filter_complex", graph, "-map", "[keyboard_video]", "-map", "0:a?"]


def sources(windows, contexts):
    """One input table per recording job, keyed by *its* source clips.

    An inserted replay has no entry and must never display the attacker's input.
    """
    jobs, layers = {}, {}
    for source, spans in windows.items():
        job, plan = contexts[source]
        if job not in jobs:
            table = job / "keys.pkl"
            keys = (KeyTrack._read(pd.read_pickle(table), plan.tickrate) if table.is_file()
                    else KeyTrack.from_demo(plan.demo_path, plan.player.steamid, plan.tickrate))
            jobs[job] = keys, hlae.actual_starts(job)
        keys, starts = jobs[job]
        if keys is None:
            continue
        seg = next(s for s in plan.segments if s.round_number == source[2])
        first = starts.get(hlae.clip_id(seg), seg.start_tick)
        for clip, *_ in spans:
            layers[clip] = (keys, first)
    return layers


def render_cut(cfg, order, index, output):
    clip, start, end, _ = order[index]
    data = getattr(order, "key_sources", {}).get(clip)
    if data is None:
        return None
    keys, first = data
    origin = first + start * keys.rate
    if index in getattr(order, "hidden_keys", {}):
        # A selected broadcast may span a death and a subsequent respawn.
        return keys.layer(cfg, output, origin, math.ceil((end - start) * cfg.record.fps),
                          hidden=order.hidden_keys[index])
    death = next((origin + e["at"] * keys.rate for e in order.markers[index] if e["kind"] == "death"), None)
    return keys.layer(cfg, output, origin, math.ceil((end - start) * cfg.record.fps), death_tick=death)
