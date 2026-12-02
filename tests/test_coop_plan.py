from types import SimpleNamespace

import pytest

from povforge.coop import CoopView, clutch_rounds, plan_round
from povforge.model import Death, Round


def demo(deaths, rounds=None, winners=None, last_tick=4100):
    return SimpleNamespace(rounds=rounds or [Round(1, 100, 4000)], deaths=deaths,
                           last_tick=last_tick, winners=winners or {})


@pytest.fixture
def long_clutch():
    sides = {1: {"A": 2, "B": 2, "C": 2, "X": 3, "Y": 3, "Z": 3}}
    events = [Death(130, "Z", "B", "ak47"), Death(200, "C", "X", "awp"),
              Death(1800, "X", "A", "awp", True), Death(1900, "A", "Y", "ak47"),
              Death(3800, "Y", "B", "m4a1"), Death(4001, "B", None, "world")]
    rows = clutch_rounds(demo(events[::-1], winners={4000: 2}), sides)
    return next(row for row in rows if row["players"] == ["A", "B"])


def test_long_wait_and_round_objective_survive_and_kills_are_scoped(long_clutch):
    assert long_clutch == {
        "round": 1, "players": ["A", "B"], "start_tick": 200, "end_tick": 4001,
        "round_end_tick": 4000, "opponents": 2, "deaths": {"A": 1900}, "won": True,
        "kills": [{"tick": 1800, "attacker": "A", "victim": "X", "weapon": "awp", "headshot": True},
                  {"tick": 3800, "attacker": "B", "victim": "Y", "weapon": "m4a1", "headshot": False}],
    }
    assert plan_round(long_clutch, "A", "B") == [
        CoopView("A", 200, 1900), CoopView("B", 1900, 4001),
    ]


def test_manual_switches_preserve_time_and_return_to_live_player(long_clutch):
    assert plan_round(long_clutch, "A", "B", [(1600, "A"), (700, "B"), (800, "B")]) == [
        CoopView("A", 200, 700), CoopView("B", 700, 1600),
        CoopView("A", 1600, 1900), CoopView("B", 1900, 4001),
    ]
    assert plan_round(long_clutch, "B", "A") == [CoopView("B", 200, 4001)]


def test_per_round_sides_and_simultaneous_deaths_no_imaginary_pair():
    # A and B are unrelated enemies in one round, then allies after the next team setup.
    a = {"A": 2, "C": 2, "D": 2, "X": 3, "B": 3, "Y": 3}
    b = {"A": 3, "B": 3, "X": 2, "Y": 2}
    events = [Death(100, "D", "X", ""), Death(100, "C", "Y", ""),
              Death(400, "X", "B", "awp"), Death(401, "A", "B", "awp")]
    data = demo(events, [Round(1, 20, 200), Round(2, 300, 400)], {400: 2})
    rows = clutch_rounds(data, {1: a, 2: b})
    assert not any(r["round"] == 1 for r in rows)
    ab = next(r for r in rows if r["players"] == ["A", "B"])
    assert (ab["round"], ab["start_tick"], ab["end_tick"], ab["won"]) == (2, 300, 401, False)
    assert [k["tick"] for k in ab["kills"]] == [400]


def test_lost_clutch_has_result_tail_only_after_final_death():
    rows = clutch_rounds(demo([Death(600, "A", "C", ""), Death(603, "B", "C", "")]),
                         {1: {"A": 3, "B": 3, "C": 2}})
    assert plan_round(rows[0], "A", "B") == [
        CoopView("A", 100, 600), CoopView("B", 600, 603), CoopView("", 603, 4001),
    ]
    assert rows[0]["kills"] == []


def test_missing_teams_or_no_opponents_give_no_round_and_demo_end_is_respected():
    assert clutch_rounds(demo([]), {}) == []
    assert clutch_rounds(demo([]), {1: {"A": 2, "B": 2, "S": 1}}) == []
    rows = clutch_rounds(demo([], last_tick=4000), {1: {"A": 2, "B": 2, "C": 3}})
    assert rows[0]["end_tick"] == 4000


@pytest.mark.parametrize("players,switches", [
    (("A", "A"), []), (("A", "X"), []), (("A", "B"), [(199, "A")]),
    (("A", "B"), [(4001, "B")]), (("A", "B"), [(2000, "A")]),
    (("A", "B"), [(700, "X")]), (("A", "B"), [(700, "A"), (700, "B")]),
    (("A", "B"), [(700.5, "B")]),
])
def test_invalid_pair_or_switch_rejected_before_recording(long_clutch, players, switches):
    with pytest.raises(ValueError):
        plan_round(long_clutch, *players, switches)
