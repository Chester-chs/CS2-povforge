import copy

import pytest

from povforge.utility_locations import bombsite, enrich


@pytest.mark.parametrize("name,a,b", [
    ("de_ancient", [-1392, 844, 56], [845, 62, 128]),
    ("de_inferno", [1976, 450, 160], [352, 2768, 160]),
    ("de_mirage", [-440, -2150, -180], [-2048, 256, -159]),
    ("de_dust2", [1120, 2496, 96], [-1536, 2680, 32]),
    ("de_nuke", [680, -720, -414], [680, -720, -766]),
    ("de_anubis", [1238, 1954, -180], [-1040, 694, 0]),
    ("de_overpass", [-2288, 640, 488], [-1104, 64, 84]),
    ("de_vertigo", [-277, -621, 11776], [-2248, 797, 11760]),
    ("de_train", [392, -108, -218], [-40, -1292, -352]),
    ("de_cache", [-220, 1754, 1686], [-48, -1323, 1661]),
])
def test_known_sites_are_map_and_height_specific(name, a, b):
    assert bombsite(name, a) == "A"
    assert bombsite(name, b) == "B"
    result = enrich(name, [{"target": a}, {"target": b}])
    assert [(r["location"], r["site"]) for r in result] == [("A包点", "A"), ("B包点", "B")]
    assert bombsite("workshop/123/" + name, a) == ""


def test_ancient_elbow_is_a_destination_not_a_spawn_or_thrower_label():
    spawn = [-512, 1696, 26.8]
    row = {"round": 3, "team": "CT", "kind": "smoke", "origin": spawn, "spawn": spawn,
           "place": "CTSpawn", "target": [-1080, -871.2, 66.3], "target_place": "Middle"}
    rows = [row, dict(row, target=[-600, -400, 100]),
            dict(row, target=None, target_place="")]
    original = copy.deepcopy(rows)
    result = enrich("de_ancient", rows)
    assert [r["location"] for r in result] == ["匪口", "中路", ""]
    assert result[0] == dict(row, location="匪口", site="")
    assert rows == original
    assert result[0] is not row
    assert enrich("de_inferno", [row])[0]["location"] != "匪口"


@pytest.mark.parametrize("name,point,expected", [
    ("de_ancient", [-889.85, -190.78, 82.74], "甜甜圈口"),
    ("de_inferno", [545.8, 3127.0, 210.5], "棺材"),
    ("de_inferno", [368.5, 1786.8, 130.1], "香蕉道"),
    ("de_inferno", [761, 2206.9, 138], "B入口"),
    ("de_mirage", [-1161.2, -644, -166], "中路窗口"),
    ("de_dust2", [-1208, 2279, 6.35], "B门"),
    ("de_nuke", [1370, -1930, -413], "车库"),
    ("de_anubis", [1019, 2266, -38], "A二楼"),
    ("de_overpass", [-1278, -231, 108], "桥"),
    ("de_cache", [435, -840, 1611], "B厅"),
    ("de_train", [-760, 508, -180], "匪口"),
    ("de_vertigo", [-730, -750, 11600], "A坡"),
])
def test_specific_landing_zones(name, point, expected):
    assert enrich(name, [{"target": point}])[0]["location"] == expected


def test_only_known_destination_names_are_translated():
    rows = [{"target_place": place} for place in ("Elbow", "BombsiteA", "ct_spawn", "<unknown>")]
    assert [r["location"] for r in enrich("de_ancient", rows)] == ["匪口", "A包点", "警家", ""]
    assert enrich("de_inferno", [rows[0]])[0]["location"] == ""
    assert enrich("de_inferno", []) == []


@pytest.mark.parametrize("target", [None, [], [680, -720], [680, -720, None],
                                    [680, -720, float("nan")], [680, -720, -480],
                                    [680, -720, float("inf")], ["680", -720, -414]])
def test_no_guess_for_bad_coordinates_or_between_floors(target):
    assert bombsite("de_nuke", target) == ""
    assert enrich("de_nuke", [{"target": target, "place": "BombsiteA"}])[0]["location"] == ""
