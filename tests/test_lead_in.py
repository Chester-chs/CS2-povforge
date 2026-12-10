"""Where a reel round opens (lead_in.choose_start): at least 10 s before its first event, at a
moment that starts well. Ticks at 64 a second, as in CS2 demos."""

import numpy as np
import pytest

from povforge import cut_rules, lead_in
from povforge.lead_in import Motion, choose_start

RATE = 64
S = RATE                      # one second in ticks
KILL = 100_000                # the round's first kill
ROUND = KILL - 60 * S         # the round started a minute earlier


def steady(start=KILL - 20 * S, end=KILL, turning=(), shooting=()):
    """A player looking one way, except while `turning` (ticks, 360°/s) or `shooting` (ticks)."""
    ticks = np.arange(start, end)
    rate = np.zeros(len(ticks))
    for a, b in turning:
        rate[(ticks >= a) & (ticks < b)] = 360.0 / RATE
    busy = np.zeros(len(ticks), dtype=bool)
    for a, b in shooting:
        busy[(ticks >= a) & (ticks < b)] = True
    return Motion.build(ticks, np.cumsum(rate) % 360 - 180, ticks, busy)


def test_numbers_are_the_owners_rule():
    assert cut_rules.ROUND_LEAD == 10.0 and cut_rules.LEAD_SEARCH == 3.0
    assert {"round_lead": 10.0, "lead_search": 3.0}.items() <= cut_rules.for_page().items()


def test_calm_round_opens_exactly_ten_seconds_before():
    assert choose_start(KILL, ROUND, RATE) == KILL - 10 * S
    assert choose_start(KILL, ROUND, RATE, motion=steady()) == KILL - 10 * S


@pytest.mark.parametrize("round_start", [KILL - 13 * S, KILL - 11 * S, KILL - 10 * S])
def test_the_round_start_within_reach_opens_the_piece(round_start):
    assert choose_start(KILL, round_start, RATE) == round_start


def test_never_before_the_round_nor_after_the_event():
    assert choose_start(KILL, KILL - 4 * S, RATE) == KILL - 4 * S      # the round is younger than 10 s
    assert choose_start(KILL, KILL + 5, RATE) == KILL                  # bad data: not after the event


@pytest.mark.parametrize("seed", range(20))
def test_always_between_ten_and_thirteen_seconds_before(seed):
    rng = np.random.default_rng(seed)
    deaths = sorted(int(t) for t in rng.integers(KILL - 15 * S, KILL, size=4))
    turning = [(int(a), int(a) + S // 2) for a in rng.integers(KILL - 15 * S, KILL, size=3)]
    start = choose_start(KILL, ROUND, RATE, deaths, steady(turning=turning, shooting=turning[:1]))
    assert KILL - 13 * S <= start <= KILL - 10 * S


def test_does_not_open_right_before_someone_dies():
    death = KILL - 10 * S + S // 2                 # a frag half a second after the 10 s mark
    start = choose_start(KILL, ROUND, RATE, [death])
    assert not 0 < (death - start) / RATE < 1.5


def test_opens_on_the_beat_just_after_a_death():
    death = KILL - 12 * S                          # a teammate falls 12 s before the kill
    start = choose_start(KILL, ROUND, RATE, [death])
    assert 0.3 <= (start - death) / RATE <= 2.0


def test_avoids_a_swinging_view_and_shooting():
    # Flicking from 10.5 s to 9.5 s before the kill, and spraying from 11 s to 10 s before.
    motion = steady(turning=[(KILL - 10 * S - S // 2, KILL - 9 * S - S // 2)],
                    shooting=[(KILL - 11 * S, KILL - 10 * S)])
    start = choose_start(KILL, ROUND, RATE, motion=motion)
    assert start <= KILL - 11 * S - S // 4
    assert motion.cost(start, RATE) < 0.1


def test_a_gap_in_the_movement_data_is_not_taken_for_calm():
    # Movement known only up to 11 s before the kill (a calm player there); the 10-11 s left
    # unknown must not win over the known calm moments.
    motion = steady(start=KILL - 20 * S, end=KILL - 11 * S)
    start = choose_start(KILL, ROUND, RATE, motion=motion)
    assert motion.cost(start, RATE) < lead_in.UNKNOWN_COST       # opens where the movement is known
    assert start <= KILL - 10.5 * S
    assert motion.cost(KILL - 10 * S, RATE) == lead_in.UNKNOWN_COST


def test_a_damaged_movement_cache_is_skipped(tmp_path):
    (tmp_path / "positions.pkl").write_bytes(b"not a pickle")
    assert lead_in.motion_from_job(tmp_path, "a") is None
    assert lead_in.motion_from_job(tmp_path / "missing", "a") is None


def test_motion_from_frames_follows_buttons_and_wraps_the_view():
    import pandas as pd
    ticks = np.arange(0, 64)
    pos = pd.DataFrame({"tick": ticks, "steamid": "a", "yaw": (ticks * 10 + 170) % 360 - 180})
    keys = pd.DataFrame({"tick": ticks, "FIRE": ticks >= 32, "RELOAD": False})
    m = lead_in.motion_from_frames(pos, keys, "a")
    assert m.busy[:32].sum() == 0 and m.busy[32:].all()
    assert np.allclose(np.diff(m.yaw), 10)          # across the ±180° seam, no jump
    assert lead_in.motion_from_frames(pos, keys, "someone else") is None


def test_round_openings_without_round_data_use_the_recorded_segment(tmp_path):
    from povforge.model import Plan, Player, Segment
    plan = Plan(str(tmp_path / "gone.dem"), "de_x", RATE, Player("a", "A"), [Segment(3, KILL - 30 * S, KILL + S, "death")])
    opening = lead_in.round_openings(tmp_path, plan)
    assert opening(plan.segments[0], KILL) == KILL - 10 * S
