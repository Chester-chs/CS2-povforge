from pathlib import Path

import pytest

from povforge.commentary.model import Kill, Window
from povforge.commentary.source import build_timeline
from povforge.demo import DemoData
from povforge.model import Death, Player, Round


def match(*deaths):
    sides = {"a": 2, "b": 2, "x": 3, "y": 3, "z": 3, "w": 3}
    players = [Player(s, name) for s, name in zip(sides, ["Ace", "Bee", "X", "Y", "Z", "W"])]
    data = DemoData(Path("unused.dem"), "de_nuke", 10, 1360, players,
                    [Round(1, 100, 690), Round(2, 800, 1300)], list(deaths),
                    winners={690: 2, 1300: 3}, round_starts=[30, 750])
    return data, {1: sides, 2: sides}


def test_timeline_keeps_all_rounds_and_exit_frags_up_to_exclusive_round_start():
    data, sides = match(Death(741, "z", "a", "ak47"), Death(600, "y", "a", "ak47"),
                        Death(300, "x", "a", "ak47"), Death(699, "b", "w", "ak47"),
                        Death(750, "w", "a", "ak47"), Death(99, "b", "w", "ak47"))
    timeline = build_timeline(data, sides)
    assert (timeline.map_name, timeline.tickrate) == ("de_nuke", 10)
    assert timeline.players == ("Ace", "Bee", "X", "Y", "Z", "W")
    one, two = timeline.rounds
    assert (one.number, one.freeze_tick, one.duration, one.score) == (1, 100, 65, (0, 0))
    assert one.kills == (Kill(20, "Ace", "X"), Kill(50, "Ace", "Y"),
                         Kill(59.9, "W", "Bee"), Kill(64.1, "Ace", "Z"))
    assert one.windows == (Window("Ace", 10, 65),)
    assert (two.number, two.freeze_tick, two.duration, two.score) == (2, 800, 56, (0, 1))
    assert two.kills == two.windows == ()


def test_zero_kill_won_clutch_keeps_last_eight_seconds_and_result():
    data, sides = match(Death(400, "b", "x", "ak47"))
    one, _ = build_timeline(data, sides).rounds
    assert one.kills == (Kill(30, "X", "Bee"),)
    assert one.windows == (Window("Ace", 53, 61),)
    data.winners[690] = 3
    assert not build_timeline(data, sides).rounds[0].windows


def test_posthumous_kills_count_for_alignment_but_cannot_extend_the_recording():
    data, sides = match(Death(300, "x", "a", "ak47"), Death(310, "a", "y", "ak47"),
                        Death(320, "y", "a", "inferno"), Death(340, "z", "a", "inferno"))
    one, _ = build_timeline(data, sides, player="aC").rounds
    assert one.kills == (Kill(20, "Ace", "X"), Kill(21, "Y", "Ace"),
                         Kill(22, "Ace", "Y"), Kill(24, "Ace", "Z"))
    assert one.windows == (Window("Ace", 10, 23),)


def test_selection_changes_only_windows_and_filters_out_non_frags():
    data, sides = match(Death(500, "b", "z", "m4a1"), Death(950, "x", "a", "ak47"),
                        Death(970, "b", "a", "ak47"), Death(980, "y", None, "world"),
                        Death(990, "z", "z", "hegrenade"), Death(1100, "a", "w", "ak47"))
    one, two = build_timeline(data, sides, player="a", rounds={2}).rounds
    assert one.kills == (Kill(40, "Z", "Bee"),)
    assert one.windows == ()
    assert two.kills == (Kill(15, "Ace", "X"), Kill(30, "W", "Ace"))
    assert two.windows == (Window("Ace", 5, 18),)
    # lead_in opens W's cut just after the cluster of deaths at 17, 18 and 19 seconds.
    assert build_timeline(data, sides, rounds={2}).rounds[1].windows == (
        Window("Ace", 5, 18), Window("W", 19.9, 33))
    assert build_timeline(data, sides, player="Bee", rounds={2}).rounds[1].windows == (
        Window("Bee", 11, 19),)


def test_scores_follow_teams_over_regulation_and_overtime_switches():
    data, _ = match()
    data.rounds = [Round(n, n * 100, n * 100 + 60) for n in range(1, 30)]
    data.round_starts = []
    data.last_tick = 2980
    sides = {}
    for r in data.rounds:
        n = r.number
        a = 2 if n <= 12 or n >= 28 else 3
        sides[n] = {"a": a, "x": 5 - a, "b" if n <= 12 else "y": a}
        won = n <= 8 or 13 <= n <= 16 or n in (25, 27, 28)
        data.winners[r.end_tick] = a if won else 5 - a
    scores = {r.number: r.score for r in build_timeline(data, sides).rounds}
    assert scores[13] == (4, 8)
    assert scores[14] == (4, 9)
    assert scores[25] == (12, 12)
    assert scores[28] == (13, 14)
    assert scores[29] == (13, 15)


def test_unknown_winner_or_ambiguous_switch_does_not_fabricate_scores():
    data, sides = match()
    data.winners.clear()
    assert build_timeline(data, sides).rounds[1].score is None
    data.winners = {690: 2, 1300: 3}
    data.rounds.append(Round(3, 1400, 1800))
    data.last_tick = 1850
    for roster in ({}, {"a": 3, "x": 3}):
        sides[2] = roster
        assert [r.score for r in build_timeline(data, sides).rounds] == [(0, 0), (0, 1), None]


def test_invalid_inputs_are_reported():
    data, sides = match()
    with pytest.raises(ValueError, match="No player matches"):
        build_timeline(data, sides, player="missing")
    with pytest.raises(ValueError, match="absent.*9"):
        build_timeline(data, sides, rounds={1, 9})
    with pytest.raises(ValueError, match="at least one round"):
        build_timeline(data, sides, rounds=set())
    data.tickrate = float("nan")
    with pytest.raises(ValueError, match="tickrate"):
        build_timeline(data, sides)
