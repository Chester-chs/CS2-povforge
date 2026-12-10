"""Where a round opens in a reel: at least cut_rules.ROUND_LEAD seconds before its first event,
at a moment that starts well.

The owner asked for it on 2026-12-10 ("以后集锦都改成前10秒都录上，AI助手必须选一个合适的点开始录"):
pieces that start just before the shot gave no context. The start is looked for between
ROUND_LEAD and ROUND_LEAD + LEAD_SEARCH seconds before the first event:

- the round's own start (freeze time over) when it falls in that range or later: the piece
  opens with the round;
- otherwise the moment with the lowest cost: not right before someone dies (the piece would open
  on a stranger's frag), preferably just after a death (a natural beat), and with the player
  calm: not shooting or reloading, the view not swinging. Nearer to ROUND_LEAD wins a tie.

Everything here works on ticks; without movement data only the round and the deaths count.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import cut_rules

UNKNOWN_COST = 1.0      # Motion.cost where the player's movement isn't known (a gap in the data)


@dataclass(frozen=True)
class Motion:
    """The player's view direction and whether they are shooting or reloading, per tick."""
    ticks: np.ndarray      # sorted ticks
    yaw: np.ndarray        # unwrapped, degrees
    busy: np.ndarray       # bool

    @classmethod
    def build(cls, yaw_ticks, yaw, busy_ticks=None, busy=None) -> "Motion | None":
        t = np.asarray(yaw_ticks, dtype=np.int64)
        y = np.asarray(yaw, dtype=float)
        keep = np.isfinite(y)
        t, y = t[keep], y[keep]
        if len(t) < 2:
            return None
        order = np.argsort(t, kind="stable")
        t, y = t[order], np.degrees(np.unwrap(np.radians(y[order])))
        b = np.zeros(len(t), dtype=bool)
        if busy_ticks is not None and busy is not None and len(busy_ticks):
            bt = np.asarray(busy_ticks, dtype=np.int64)
            bv = np.asarray(busy, dtype=bool)
            o = np.argsort(bt, kind="stable")
            bt, bv = bt[o], bv[o]
            i = np.clip(np.searchsorted(bt, t, side="right") - 1, 0, len(bt) - 1)
            b = bv[i] & (bt[i] <= t)
        return cls(t, y, b)

    def cost(self, tick: int, rate: float) -> float:
        """How unsettled the opening frame is: view turn speed and shooting/reloading around it."""
        a, b = np.searchsorted(self.ticks, [tick - 0.25 * rate, tick + 0.5 * rate])
        if b - a < max(2, 0.5 * 0.75 * rate):
            return UNKNOWN_COST         # movement known for under half of it: never better than a known calm moment
        span = (self.ticks[b - 1] - self.ticks[a]) / rate
        turn = float(np.abs(np.diff(self.yaw[a:b])).sum()) / max(span, 1e-6)     # degrees a second
        return min(turn / 90.0, 3.0) + 3.0 * float(self.busy[a:b].mean())


def motion_from_frames(pos, keys, steamid: str) -> Motion | None:
    """From a job's positions.pkl (all players) and keys.pkl (the player's buttons)."""
    try:
        mine = pos[pos["steamid"] == str(steamid)]
        if keys is not None and len(keys) and {"FIRE", "RELOAD"} <= set(keys.columns):
            busy = keys["FIRE"].to_numpy(bool) | keys["RELOAD"].to_numpy(bool)
            return Motion.build(mine["tick"].to_numpy(), mine["yaw"].to_numpy(), keys["tick"].to_numpy(), busy)
        return Motion.build(mine["tick"].to_numpy(), mine["yaw"].to_numpy())
    except (KeyError, TypeError, ValueError):
        return None


def motion_from_job(job: Path, steamid: str) -> Motion | None:
    import pandas as pd
    try:
        pos = pd.read_pickle(job / "positions.pkl")
        keys = pd.read_pickle(job / "keys.pkl") if (job / "keys.pkl").exists() else None
    except FileNotFoundError:
        return None
    except Exception as e:      # a damaged cache must not stop the video, only the finer pick
        print(f"Note: choosing where rounds open without view data ({type(e).__name__}).", flush=True)
        return None
    return motion_from_frames(pos, keys, steamid)


def round_openings(job: Path, plan):
    """opening(segment, first kill tick) -> the tick that round's piece opens on, for footage
    already planned in ``job``. Rounds come from the job's victim-rounds.json (read from the
    demo once for older jobs), movement from its positions.pkl and keys.pkl; without the rounds
    the recorded segment's own start bounds the opening."""
    from . import pipeline
    rounds = {}
    if (job / "victim-rounds.json").exists() or Path(plan.demo_path).is_file():
        try:
            rounds = pipeline.victim_rounds(job, plan)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as e:      # a video must not fail on a nicer opening (demoparser2
            # panics with a BaseException on a damaged file)
            print(f"Note: choosing where rounds open without the round data ({type(e).__name__}).", flush=True)
    motion = motion_from_job(job, plan.player.steamid)

    def opening(seg, first_kill: int) -> int:
        info = rounds.get(str(seg.round_number)) or {}
        start = int(info.get("start", seg.start_tick))
        deaths = [int(t) for t in (info.get("deaths") or {}).values()]
        return choose_start(first_kill, start, plan.tickrate, deaths, motion)
    return opening


def motion_from_demo(path, steamid: str) -> Motion | None:
    """From the demo itself (event reels choose their shots before anything is recorded)."""
    from .demo import load_motion
    yaw, keys = load_motion(path, str(steamid))
    return motion_from_frames(yaw, keys, steamid)


def choose_start(first_event: int, round_start: int, rate: float, deaths=(),
                 motion: Motion | None = None) -> int:
    """The tick a round's piece opens on: at least ROUND_LEAD seconds before ``first_event``
    unless the round itself starts later, never before ``round_start``."""
    lead = round(cut_rules.ROUND_LEAD * rate)
    reach = round(cut_rules.LEAD_SEARCH * rate)
    latest = first_event - lead
    if latest <= round_start:
        return min(round_start, first_event)
    earliest = latest - reach
    if earliest <= round_start:
        return round_start                  # the round's own start is within reach: open with it
    step = max(1, round(rate / 16))
    candidates = np.arange(earliest, latest + 1, step)
    cost = 0.5 * (latest - candidates) / max(1, reach)     # nearer to ROUND_LEAD is better
    for death in deaths:
        later = (death - candidates) / rate                  # seconds from the opening to that death
        cost = cost + np.where((later > -0.3) & (later < 1.5), 4.0, 0.0)    # opens on someone's frag
        cost = cost - np.where((later <= -0.3) & (later > -2.0), 1.0, 0.0)  # just after a death: a beat
    if motion is not None:
        cost = cost + np.array([motion.cost(int(t), rate) for t in candidates])
    return int(candidates[int(np.argmin(cost))])
