"""Translate the editor's round clock to Demo ticks and measured POV time."""
from __future__ import annotations

from dataclasses import dataclass
import math

from .. import demo, lead_in
from ..planner import pov_stop, round_picture_stop


@dataclass(frozen=True)
class BroadcastRange:
    """Audio on the broadcast clock. Only an automatic outro may end at an earlier pause."""
    start: float
    end: float
    respawn_at: float | None = None  # seconds on the chosen clip, not the source
    result_at: float | None = None

    @property
    def duration(self):
        return self.end - self.start


@dataclass(frozen=True)
class RoundClock:
    freeze: int
    stop: int
    rate: float
    default_start: int
    default_end: int
    next_live: int | None = None

    def bounds(self, item) -> tuple[float, float]:
        """Only user-specified endpoints override the normal edit decisions."""
        a = self.default_start if item.cut_start is None else self.freeze + item.cut_start * self.rate
        b = self.default_end if item.cut_end is None else self.freeze + item.cut_end * self.rate
        if item.keep_outro:
            if self.next_live is None:
                raise ValueError(f"第 {item.round} 回合没有可连续录制的下一回合买枪画面。 "
                                 f"Round {item.round}: no continuous POV through the next buy phase.")
            b = self.next_live if item.outro_seconds is None else self.stop + item.outro_seconds * self.rate
            if b > self.next_live + 1e-6:
                available = (self.next_live - self.stop) / self.rate
                raise ValueError(f"第 {item.round} 回合复活后最多可再保留 {available:g} 秒。 "
                                 f"Round {item.round}: the next buy phase lasts {available:g} seconds.")
            b = min(self.next_live, b)
        if (a < self.freeze or a > self.stop + 1e-6 or b - a < .25 * self.rate - 1e-6
                or (not item.keep_outro and b > self.stop + 1e-6)):
            raise ValueError(
                f"第 {item.round} 回合的选段超出可用视角，或与默认起止时间冲突。"
                f"请在 0–{(self.stop - self.freeze) / self.rate:.2f} 秒内指定起止时间。 "
                f"Round {item.round}: choose both endpoints within the player's POV (minimum 0.25 s).")
        return a, b


def clocks_for(data, items, cfg) -> dict[tuple[str, int], RoundClock]:
    """Check edits against the actual Demo before downloading a VOD or starting CS2."""
    result = {}
    by_number = {r.number: r for r in data.rounds}
    players = {p.steamid for p in data.players}
    for item in items:
        sid, n = item.steamid, item.round
        if n not in by_number or sid not in players:
            raise ValueError(f"找不到第 {n} 回合或对应选手。 Missing player or round {n}.")
        key = sid, n
        if key not in result:
            r = by_number[n]
            first, stop, rate = r.freeze_end_tick, demo.event_round_end(data, r), data.tickrate
            respawn = stop
            deaths = [d for d in data.deaths if first <= d.tick < stop]
            death = min((d.tick for d in deaths if d.victim_steamid == sid), default=None)
            stop = round_picture_stop(r, stop, deaths, rate, final=r == data.rounds[-1],
                                      post_round=cfg.plan.post_round_seconds)
            stop = pov_stop(stop, death, rate, cfg.plan.post_death_seconds)
            kills = [d.tick for d in deaths if d.attacker_steamid == sid and d.is_frag() and d.tick < stop]
            if kills:
                start = lead_in.choose_start(min(kills), first, rate, [d.tick for d in deaths])
                end = min(stop, max(kills) + max(1, round(cfg.highlights.after * rate)))
            else:
                end = min(stop, r.end_tick + round(cfg.plan.post_round_seconds * rate))
                start = max(first, end - round(8 * rate))
            live = demo.next_buy_end(data, r, respawn) if stop == respawn else None
            result[key] = RoundClock(first, stop, rate, start, end, live)
        if item.custom_cut and not item.broadcast_cut:
            result[key].bounds(item)
    return result


def coverage(items, clocks, steamid: str) -> dict[int, tuple[int, int]]:
    """Force recording to cover even a custom lead-in with no kills."""
    result = {}
    for item in items:
        if item.steamid != steamid or not item.custom_cut:
            continue
        clock = clocks[steamid, item.round]
        a, b = clock.bounds(item)
        left, right = result.get(item.round, (a, b))
        # Round outwards: a cached take accepted here must also cover the
        # original centisecond selection when select() checks fractional ticks.
        result[item.round] = (math.floor(min(left, a)), math.ceil(max(right, b)))
    return result


def fixed_rounds(items, steamid: str) -> set[int]:
    """Only bound capture if every use of that POV has two explicit endpoints."""
    selected = [item for item in items if item.steamid == steamid]
    return {item.round for item in selected} - {
        item.round for item in selected if item.cut_start is None or (item.cut_end is None and not item.keep_outro)}


def covers(bounds: tuple[int, int], first: float, duration: float, rate: float) -> bool:
    # HLAE reports fractional ticks. A muxed last frame can be short by one tick.
    return first <= bounds[0] + 1 and first + duration * rate >= bounds[1] - 1


def select(item, clock: RoundClock, span: tuple, first: float, duration: float):
    """Cut from the measured recording origin, keeping kill times relative to the new start."""
    clip, a, b, kills = span
    # A first kill right after freeze end can pull the normal kill window
    # into recording pre-roll. That time is unavailable on the round clock.
    left = max(a, (clock.freeze - first) / clock.rate)
    right = min(b, (clock.stop - first) / clock.rate)
    if not kills:
        # A longer recording for another use of this round must not move
        # the automatic last-eight-seconds window into the post-round tail.
        right = min(right, (clock.default_end - first) / clock.rate)
        left = max(0., (clock.freeze - first) / clock.rate, right - 8.)
    if item.custom_cut:
        start, end = clock.bounds(item)
        if item.cut_start is not None:
            left = (start - first) / clock.rate
        if item.cut_end is not None or item.keep_outro:
            right = (end - first) / clock.rate
    if (left < -1 / clock.rate or right > duration + 1 / clock.rate
            or right <= left or (item.custom_cut and right - left < .25 - 1e-6)):
        raise ValueError(f"第 {item.round} 回合录制未覆盖选段，请重录。 "
                         f"Round {item.round}: recording does not cover the selected range.")
    left, right = max(0., left), min(right, duration)
    return clip, left, right, [a + t - left for t in kills if left <= a + t < right]
