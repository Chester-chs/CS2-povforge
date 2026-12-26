import pytest

from povforge.commentary.hud import parse_hud
from povforge.commentary.model import Box, Observation


PLAYERS = ("donk", "m0NESY", "b1t", "ZywOo", "jL", "huNter-", "iM", "s1mple")


def box(text, x, y=0.04, width=0.04, confidence=0.96):
    return Box(text, confidence, x - width / 2, y - 0.01, x + width / 2, y + 0.01)


def test_frame_reads_sorted_rows_ignores_rosters_and_repeated_kills():
    boxes = [
        box("m0NESY", 0.94, 0.101), box("SPIRIT donk", 0.73, 0.104, 0.13),
        box("h☠#", 0.84, 0.103), box("[NAVI] b1t ❂ Vitality.ZywOo", 0.85, 0.14, 0.26),
        box("donk AK47 G2.m0NESY", 0.85, 0.18, 0.26),
        box("1:07", 0.50), box("7", 0.56), box("11", 0.44, 0.045),
        box("ROUND", 0.47, 0.084), box("19 / 24", 0.535, 0.086),
        box("jL", 0.06, 0.28), box("huNter-", 0.94, 0.28),
        box("s1mple 100 iM", 0.88, 0.51, 0.19),
    ]
    expected = Observation(16.75, (11, 7), 67, (("donk", "m0NESY"), ("b1t", "ZywOo")))
    assert parse_hud(16.75, boxes[::-1], PLAYERS) == expected


@pytest.mark.parametrize("text, score, clock", [
    ("９ ０：０５ １１", (9, 11), 5),
    ("16 01:55 15", (16, 15), 115),
    ("0 0:00 0", (0, 0), 0),
    ("12 - 13", (12, 13), None),
    ("10 0:69 7", (10, 7), None),
    ("1:59", None, None),
    ("ROUND 12/24", None, None),
    ("9 ROUND 10", None, None),
    ("MAP 2 4", None, None),
    ("回合 11 2", None, None),
    ("11 0:36", None, 36),
])
def test_merged_board_does_not_count_timer_or_round_numbers(text, score, clock):
    assert parse_hud(1, [box(text, 0.5, width=0.2)], ()) == Observation(1, score, clock)


def test_split_timer_and_round_counter():
    boxes = [box("3", 0.41), box("O", 0.47), box(":", 0.50), box("49", 0.53),
             box("5", 0.59), box("R", 0.45, 0.09), box("9", 0.54, 0.09)]
    assert parse_hud(2, boxes, ()) == Observation(2, (3, 5), 49)


def test_conflicting_or_off_centre_values_are_not_guessed():
    boxes = [box("3 1:03 7", 0.5, width=0.18), box("4 0:49 7", 0.5, 0.09, 0.18)]
    assert parse_hud(0, boxes, ()) == Observation(0)
    assert parse_hud(0, [box("1:20", 0.36), box("7", 0.38), box("6", 0.44)], ()) == Observation(0)


@pytest.mark.parametrize("text, expected", [
    ("G2 huNter- + m0NESY ☠ [NAVI] jL", (("huNter-", "jL"),)),
    ("monesy + hunter ak47 Zyw00", (("m0NESY", "ZywOo"),)),
    ("G2.m0 NE SY [#] SPIRIT-donk", (("m0NESY", "donk"),)),
    ("s1mple ✶ iM", (("s1mple", "iM"),)),
    ("missing + s1mple ☠ iM", ()),
    ("donk + b1t ❂ missing", ()),
    ("donkey ☠ b1t", ()),
    ("donk ☠ donk", ()),
    ("donk iM ☠ ZywOo b1t", ()),
])
def test_merged_feed_uses_roster_and_excludes_incomplete_assists(text, expected):
    assert parse_hud(42, [box(text, 0.83, 0.13, 0.30)], PLAYERS).kills == expected


def test_duplicate_or_confusable_player_names_never_pick_the_first_player():
    for players in (("donk", "donk", "NiKo"), ("d0nk", "donk", "NiKo"), ("DONK-", "donk", "NiKo")):
        assert parse_hud(0, [box("donk ☠ NiKo", 0.88, 0.12, 0.19)], players).kills == ()


@pytest.mark.parametrize("label", ["REPLAY", "Instant Replay", "精彩回放", "重播"])
def test_replay_badge_is_independent_of_the_current_kill_feed(label):
    boxes = [box(label, 0.12), box("donk ☠ b1t", 0.87, 0.22, 0.20)]
    assert parse_hud(5, boxes, PLAYERS) == Observation(5, kills=(("donk", "b1t"),), replay=True)


def test_blank_offscreen_and_unreliable_readings_produce_no_evidence():
    boxes = [box("   ", 0.5), box("1:39", 0.5, confidence=0.1), box("preplay", 0.95),
             box("回放", 0.1, confidence=0.1), box("donk b1t", 1.12, 0.08),
             box("donk b1t", 0.72, 0.2, 0.14), box("donk b1t", 0.90, 0.25, confidence=0.2)]
    assert parse_hud(23.4, boxes, PLAYERS) == Observation(23.4)
