"""Fit a separate, verified broadcast clock to each requested round."""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from .model import DemoRound, Observation
from .scan import BOARD, FEED


@dataclass(frozen=True)
class Match:
    offset: float
    clocks: int
    pairs: tuple[tuple[str, str], ...]
    transitions: int = 0


def candidates(r: DemoRound, board: list[Observation]):
    """A live timer decreases one second per second. Replays, buy time, timeouts
    and the bomb timer normally fall outside the main cluster."""
    votes = []
    for o in board:
        if o.replay or not o.clock or not 0 < o.clock <= 115:
            continue
        if o.number is not None:
            if o.number != r.number:
                continue
            if o.score and r.score and sum(o.score) == r.number - 1 and tuple(sorted(o.score)) != r.score:
                continue  # a consistent scoreboard from a different map
        elif not o.score or sum(o.score) != r.number - 1:
            continue
        score_ok = o.score and (not r.score or tuple(sorted(o.score)) == r.score)
        if o.number is None and not score_ok:
            continue
        # The on-screen clock counts down in whole seconds. Refine this
        # estimate with the first frame of each matching kill notification.
        offset = o.at + o.clock - 115.5
        if o.at - offset <= r.duration + 1:
            votes.append((offset, o.at, bool(score_ok)))
    groups = []
    for vote in sorted(votes):
        if not groups or vote[0] - groups[-1][0][0] > 1.35:
            groups.append([])
        groups[-1].append(vote)
    result = []
    for group in groups:
        times = [v[1] for v in group]
        if max(times) - min(times) < 3:
            continue
        result.append((median(v[0] for v in group), len(group), sum(v[2] for v in group)))
    return sorted(result, key=lambda x: x[1] + x[2], reverse=True)[:4]


def _edge(reader, pair, estimate, duration):
    """Find a new kill, not an old entry still on screen. Return its bracket midpoint."""
    start = max(0.0, estimate - 1.15)
    span = min(2.7, duration - start)
    if span < 0.5:
        return None
    frames = reader.frames(FEED, start, span, 0.18)
    if len(frames) < 3:
        return None

    def seen(index):
        obs = reader.observe(*frames[index], FEED)
        return not obs.replay and pair in obs.kills

    lo, hi = 0, len(frames) - 1
    if not seen(hi):
        hi = (len(frames) * 2) // 3
        if not seen(hi):
            return None
    if seen(lo):
        return None
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if seen(mid):
            hi = mid
        else:
            lo = mid
    return (frames[lo][0] + frames[hi][0]) / 2


def _countdown_edge(reader, observation, duration):
    """Bracket a one-second clock change independently of kill-feed animation and caster reaction."""
    start = max(0.0, observation.at - .12)
    span = min(1.5, duration - start)
    if span < 1.2:
        return None
    frames = reader.frames(BOARD, start, span, .089)
    before = observation.clock
    after = before - 1
    lo, hi = 0, len(frames) - 1
    readings = {}

    def timer(i):
        if i not in readings:
            obs = reader.observe(*frames[i], BOARD)
            readings[i] = None if obs.replay else obs.clock
        return readings[i]

    while hi - lo > 1:
        mid = (hi + lo) // 2
        value = timer(mid)
        if value not in (before, after):
            return None
        if value == before:
            lo = mid
        else:
            hi = mid
    if hi <= lo or timer(lo) != before or timer(hi) != after or frames[hi][0] - frames[lo][0] > .16:
        return None
    return (frames[lo][0] + frames[hi][0]) / 2 + after - 115


def _refine(r, board, reader, duration, hit):
    # A name may become readable late behind a watermark. Sample separate
    # seconds of mid-round play, avoiding freeze, bomb and near-zero clocks.
    usable = [o for o in board if not o.replay and o.clock and 15 <= o.clock <= 108
              and (o.number == r.number or (o.number is None and o.score and sum(o.score) == r.number - 1))
              and abs(o.at + o.clock - 115.5 - hit.offset) <= 1.15]
    edges = []
    if usable:
        for o in dict.fromkeys((usable[0], usable[-1], usable[len(usable) // 2])):
            value = _countdown_edge(reader, o, duration)
            if value is not None and abs(value - hit.offset) <= .75:
                edges.append(value)
                if len(edges) >= 2 and max(edges) - min(edges) <= .24:
                    break
    if not edges:
        return hit
    centre = median(edges)
    reliable = [e for e in edges if abs(e - centre) <= .16]
    if len(edges) >= 2 and len(reliable) < 2:
        return None  # Discontinuous game clock: don't move a clip across a cut.
    return Match(median(reliable), hit.clocks, hit.pairs, len(reliable))


def match_round(r: DemoRound, board, reader, duration: float) -> Match | None:
    verified = []
    # Checking the beginning and end first catches cuts in the middle of a round.
    kills = list(r.kills)
    if len(kills) > 2:
        kills.insert(1, kills.pop())
    for offset, count, scores in candidates(r, board):
        hits = {}
        for k in kills:
            pair = (k.attacker, k.victim)
            if pair in hits or not 0 <= offset + k.at < duration:
                continue
            edge = _edge(reader, pair, offset + k.at, duration)
            if edge is None or abs(edge - k.at - offset) > 1.05:
                continue
            hits[pair] = edge - k.at
            if len(hits) >= 2 and max(hits.values()) - min(hits.values()) < 0.45:
                break
        if not hits:
            continue
        centre = median(hits.values())
        agreed = {pair: t for pair, t in hits.items() if abs(t - centre) <= 0.32}
        if len(agreed) < 2 and not (len(agreed) == len(hits) == 1 and scores >= 2 and count >= 4):
            continue
        if max(agreed.values()) - min(agreed.values()) > 0.45:
            continue
        verified.append(Match(median(agreed.values()), count, tuple(agreed)))
    # Multiple valid live copies of a round (e.g. a replay) are ambiguous.
    return _refine(r, board, reader, duration, verified[0]) if len(verified) == 1 else None
