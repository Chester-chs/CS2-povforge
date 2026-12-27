from copy import deepcopy

import pytest

from povforge import execute_locations as locations
from povforge import utility, utility_locations


def _named(kind, target, origin=None, name="de_mirage"):
    row = {"kind": kind, "target": target, "origin": origin, "motion": {},
           "place": "TSpawn", "target_place": ""}
    single, = utility_locations.enrich(name, [row], tutorial=True)
    return utility.describe(single, map_name=name)


def test_mirage_attack_keeps_eight_throws_but_not_the_late_ct_smoke():
    # Rounded destinations from a single T-side round. Timing and player
    # identity are intentionally absent from these geographical decisions.
    rows = [
        _named("smoke", [-714, -1621, -170]),
        _named("smoke", [-483, -1573, -38]),
        _named("flash", [60, -1719, 267], [816, -1362, -109]),
        _named("fire", [99, -2025, -36]),
        _named("flash", [72, -1507, 212], [843, -1038, -252]),
        _named("flash", [65, -1900, 890], [669, -1329, -218]),
        _named("flash", [-784, -1544, -46]),
        _named("flash", [-585, -1516, -10]),
        _named("smoke", [-1521, -2116, -253]),
    ]
    rows[0].update(instruction="左键 · 站投", instruction_en="LMB · Standing throw")
    before = deepcopy(rows)
    result = locations.enrich("de_mirage", rows)
    assert [locations.destination("de_mirage", r) for r in rows] == ["A"] * 8 + [""]
    assert [r["utility_name"] for r in result] == [
        "过点烟", "跳台烟", "A点高闪", "二楼木架火", "灯柱闪",
        "A点高闪", "A包点闪光", "A包点闪光", "烟雾弹",
    ]
    assert result[0]["utility_name_en"] == "Jungle / Connector smoke"
    assert result[4]["utility_name_en"] == "Ramp lamp flash"
    assert result[5]["utility_name_en"] == "High A flash"
    assert rows == before and rows[0]["utility_name"] == "A包点烟"
    for old, new in zip(rows, result, strict=True):
        assert old is not new
        for key in ("motion", "instruction", "instruction_en", "origin", "target", "place"):
            assert old[key] == new[key]
    assert locations.enrich("de_mirage", result) == result


@pytest.mark.parametrize("kind,target,zh,en", [
    ("smoke", [-881, -2456, -109], "警家烟", "CT spawn smoke"),
    ("smoke", [-1017, -1427, -165], "丛林烟", "Jungle smoke"),
    ("smoke", [-657, -1374, -166], "拱门烟", "Connector smoke"),
    ("fire", [112, -1933, -166], "二楼下火", "Under palace fire"),
    ("fire", [112, -1933, -36], "二楼木架火", "Palace balcony fire"),
    ("flash", [72, -1507, 212], "A包点闪光", "A site flash"),
])
def test_only_name_proven_landing_areas(kind, target, zh, en):
    row, = locations.enrich("de_mirage", [_named(kind, target)])
    assert (row["site"], row["utility_name"], row["utility_name_en"]) == ("A", zh, en)


@pytest.mark.parametrize("name,kind,target,site", [
    ("de_mirage", "flash", [65, -1900, 1300], ""),
    ("de_mirage", "fire", [65, -1900, 890], ""),
    ("de_mirage", "smoke", [-627, -887, -246], ""),
    ("de_mirage", "smoke", [-1191, -620, -166], ""),
    ("de_mirage", "flash", [-20, -750, -125], ""),
    ("de_mirage", "smoke", [-2048, 256, -159], "B"),
    ("de_mirage", "flash", [-2048, 256, 890], ""),
    ("de_nuke", "flash", [680, -720, -414], "A"),
    ("de_nuke", "flash", [680, -720, -480], ""),
    ("de_nuke", "flash", [680, -720, -766], "B"),
    ("de_inferno", "flash", [840, 2700, 570], "B"),
    ("de_inferno", "flash", [2490, -98, 108], "A"),
    ("workshop/123/de_mirage", "smoke", [-714, -1621, -170], ""),
])
def test_preserve_map_specific_footprints_and_vertical_limits(name, kind, target, site):
    assert locations.destination(name, {"target": target, "kind": kind}) == site


@pytest.mark.parametrize("point", [None, [], [1, 2], [65, -1900, "890"],
                                  [float("nan"), -1900, 890], [True, -1900, 890]])
def test_no_guess_from_the_thrower_or_a_bad_target(point):
    row = _named("flash", point, [839, -1036, -252])
    assert locations.destination("de_mirage", row) == ""
    assert locations.enrich("de_mirage", [row]) == [row]


def test_existing_other_map_labels_survive_enrichment():
    row = _named("smoke", [546, 3127, 211], name="de_inferno")
    assert row["utility_name"] == "棺材烟"
    assert locations.enrich("de_inferno", [row]) == [row]
