import json
from pathlib import Path
import re
from types import SimpleNamespace

import pandas as pd
import pytest

from povforge import demo, execute_plan, utility_locations, utility_motion
from povforge.model import Death, Player, Round


def _throw(tick, sid, kind, point=(1900, 220, 135), *, end=None, team="T", number=1):
    return {"id": f"{sid}-{tick}", "round": number, "team": team, "kind": kind,
            "steamid": sid, "player": f"P{sid}", "tick": tick,
            "end_tick": tick + 10 if end is None else end, "target": point}


def _track(sid, enter, *, alive=True, team=2, site="A", start=100, stop=380):
    rows = []
    for tick in range(start, stop):
        progress = max(-180, min(300, (tick - enter) * 15))
        x, y = (1600 + progress, 250) if site == "A" else (650, 2348 + progress)
        rows.append(dict(tick=tick, steamid=sid, name=f"P{sid}", X=x, Y=y,
                         Z=150, team_num=team, is_alive=alive))
    return rows


def _data(monkeypatch, positions, deaths=()):
    def parse_ticks(fields, *, ticks):
        wanted = set(ticks)
        assert len(wanted) < 250
        return pd.DataFrame([row for row in positions if row["tick"] in wanted])

    monkeypatch.setattr(demo, "_parser", lambda path: SimpleNamespace(parse_ticks=parse_ticks))
    return demo.DemoData(Path("game.dem"), "de_inferno", 10, 650,
                         [Player(str(i), f"P{i}") for i in range(1, 11)],
                         [Round(1, 100, 380), Round(2, 430, 620)], list(deaths))


def _find(data, rows):
    return execute_plan.find_executes(data, utility_locations.enrich(data.map_name, rows))


def test_two_phases_with_late_fire_keep_the_flash_and_actual_entry(monkeypatch):
    rows = [_throw(160, "1", "smoke"), _throw(163, "2", "he"),
            _throw(207, "3", "flash", (2490, -98, 108), end=223),
            _throw(233, "4", "fire", (2474, -163, 112), end=250)]
    positions = (_track("1", 170) + _track("2", 177) + _track("3", 220)
                 + _track("4", 247) + _track("5", 206) + _track("6", 219, team=3))
    data = _data(monkeypatch, positions, [Death(201, "1", "6", "awp"), Death(216, "2", "6", "ak47"),
                                         Death(227, "6", "5", "ak47"), Death(264, "5", "7", "m4a1")])
    full, pair, early = _find(data, rows[::-1])
    assert full["throw_ids"] == [row["id"] for row in rows]
    assert pair["throw_ids"] == ["3-207", "4-233"]
    assert early["throw_ids"] == ["1-160", "2-163"] and early["flash_tick"] is None
    assert len({p["id"] for p in (full, pair, early)}) == 3
    assert full["start_tick"] == 120 and pair["start_tick"] == 167
    for plan in (full, pair):
        assert re.fullmatch("[a-zA-Z0-9_.:-]{1,100}", plan["id"])
        assert (plan["round"], plan["team"], plan["site"]) == (1, "T", "A")
        assert plan["entry"] == "5" and plan["entry_name"] == "P5"
        assert {p["steamid"] for p in plan["players"]} == {"3", "4", "5"}
        assert plan["entry_tick"] == 219 and plan["flash_tick"] == 223
        assert 233 < plan["split_tick"] < plan["end_tick"] == 264
        switched = execute_plan.choose_entry(data, plan, "4")
        assert (switched["entry"], switched["entry_name"], switched["end_tick"]) == ("4", "P4", 283)
        assert plan["entry"] == "5" and plan["end_tick"] == 264
        with pytest.raises(ValueError):
            execute_plan.choose_entry(data, plan, "1")
    assert [full, pair, early] == _find(data, rows)
    json.dumps([full, pair, early], allow_nan=False)


def test_five_players_one_panel_each_opening_rush_and_overhead_flash(monkeypatch):
    point = (600, 2900, 150)
    rows = [_throw(100 + i, str(i), "smoke", point) for i in range(1, 6)]
    rows.extend([_throw(109, "3", "flash", (840, 2700, 570)), _throw(108, "6", "he", point, team="CT")])
    data = _data(monkeypatch, _track("1", 121, site="B") + _track("6", 118, team=3, site="B"))
    plan, = _find(data, rows)
    assert plan["site"] == "B" and plan["start_tick"] == 100
    assert plan["throw_ids"] == ["1-101", "2-102", "3-103", "4-104", "5-105", "3-109"]
    assert plan["flash_tick"] == plan["anchor_tick"] == plan["entry_tick"] == plan["split_tick"] == 119
    assert plan["entry"] == "1"


def test_nonflash_combo_near_round_end_stops_at_round_boundary(monkeypatch):
    rows = [_throw(340, "1", "smoke"), _throw(345, "2", "fire")]
    data = _data(monkeypatch, _track("3", 358), [Death(95, "3", "2", "awp"), Death(460, "3", "2", "ak47")])
    plan, = _find(data, rows)
    assert plan["flash_tick"] is None and plan["entry_tick"] == plan["split_tick"] == plan["anchor_tick"] == 355
    assert plan["end_tick"] == 380 and plan["players"][0]["end_tick"] == 380
    data.deaths.append(Death(350, "3", "2", "ak47"))
    with pytest.raises(ValueError):
        execute_plan.choose_entry(data, plan, "3")


def test_do_not_infer_an_attack_from_unrelated_throws(monkeypatch):
    data = _data(monkeypatch, _track("1", 135))
    smoke = _throw(115, "1", "smoke")
    for row in [_throw(121, "2", "flash", (740, 2750, 205)), _throw(121, "2", "flash", (100, 480, 90)),
                _throw(121, "1", "flash"), _throw(121, "2", "flash", team="CT"),
                _throw(121, "2", "decoy"), _throw(121, "2", "he", None),
                _throw(440, "2", "he", number=2), _throw(290, "2", "flash"),
                dict(_throw(121, "2", "flash"), end_tick=None), _throw(90, "2", "fire")]:
        assert _find(data, [smoke, row]) == []
    data.map_name = "de_unmapped"
    assert _find(data, [smoke, _throw(121, "2", "flash")]) == []


def test_stationary_team_remote_kill_dead_players_and_opponents_are_not_a_push(monkeypatch):
    rows = [_throw(115, "1", "smoke"), _throw(121, "2", "flash")]
    positions = (_track("1", 500) + _track("2", 130, site="B") + _track("3", 50)
                 + _track("4", 130, alive=False) + _track("5", 135, team=3))
    data = _data(monkeypatch, positions, [Death(134, "8", "3", "hegrenade")])
    assert _find(data, rows) == []


def test_absent_roster_members_cannot_be_offered_for_capture(monkeypatch):
    # A disconnected player's telemetry can survive even when no selectable
    # observer target remains in the demo's roster.
    rows = [_throw(115, "1", "smoke"), _throw(121, "2", "flash"), _throw(125, "42", "he")]
    data = _data(monkeypatch, _track("41", 130) + _track("3", 135))
    plan, = _find(data, rows)
    assert plan["candidate_ids"] == plan["throw_ids"] == ["1-115", "2-121"]
    assert [p["steamid"] for p in plan["players"]] == ["3"]
    assert all(p["steamid"] == "3" for v in plan["_review"]["options"].values() for p in v["players"])


def test_followup_throws_do_not_erase_an_earlier_flash_or_the_entry(monkeypatch):
    rows = [_throw(130, "1", "smoke"), _throw(150, "1", "flash"),
            _throw(172, "2", "fire"), _throw(201, "2", "smoke"),
            _throw(214, "4", "he"), _throw(229, "4", "flash")]
    data = _data(monkeypatch, _track("3", 160), [Death(165, "8", "3", "ak47"), Death(182, "3", "9", "m4a1")])
    group = next(g for g in _find(data, rows) if len(g["throw_ids"]) == len(rows))
    assert group["throw_ids"] == [r["id"] for r in rows]
    assert group["entry"] == "3" and group["entry_tick"] < group["flash_tick"] == 160
    assert group["end_tick"] == 182 < 229 < group["split_tick"]
    assert execute_plan.choose_entry(data, group, "3")["end_tick"] == 182


def test_simultaneous_and_long_chains_have_bounded_stable_ids():
    rows = [_throw(100000 + (i // 2) * 77, str(i % 5 + 1), "smoke") for i in range(16)]
    group = execute_plan._plan(rows, "A", Round(3, 96000, 111000), 64)
    assert sorted(group["throw_ids"]) == sorted(r["id"] for r in rows)
    assert group["id"] == execute_plan._plan(rows[::-1], "A", Round(3, 96000, 111000), 64)["id"]
    assert re.fullmatch("[a-zA-Z0-9_.:-]{1,100}", group["id"])
    other = [dict(r, id="different") if i == 0 else r for i, r in enumerate(rows)]
    assert execute_plan._plan(other, "A", Round(3, 96000, 111000), 64)["id"] != group["id"]


def test_confirmed_opening_kill_outranks_a_nonlethal_exchange(monkeypatch):
    rows = [_throw(115, "1", "smoke"), _throw(121, "2", "flash")]
    data = _data(monkeypatch, _track("3", 131) + _track("4", 125))
    parser = demo._parser(data.path)
    parser.parse_event = lambda *args, **kw: pd.DataFrame([
        dict(tick=131, attacker_team_num=2, attacker_steamid="3", user_team_num=2,
             user_steamid="1", hitgroup="head"),
        dict(tick=132, attacker_team_num=3, attacker_steamid="9", user_team_num=2,
             user_steamid="4", hitgroup="left_arm"),
    ])
    monkeypatch.setattr(demo, "_parser", lambda path: parser)
    assert _find(data, rows)[0]["entry"] == "4"
    data.deaths.append(Death(136, "9", "3", "ak47"))
    assert _find(data, rows)[0]["entry"] == "3"


def _lineup(row, aim=None, known=True):
    tick = row["tick"]
    aim = aim or tick - 3
    return dict(row, motion=dict(known=known, aim_verified=True, actions=["FORWARD"], mouse="left",
                                 aim_tick=aim, aligned_tick=aim, release_tick=tick - 1,
                                 start_tick=tick - 50, jump_tick=None))


def test_mirage_a_eight_throws_four_players_including_rapid_second_smoke(monkeypatch):
    rows = [
        _throw(180, "1", "smoke", (-714, -1621, -170)),
        _throw(195, "1", "smoke", (-483, -1573, -38)),
        _throw(214, "1", "flash", (60, -1719, 267)),
        _throw(221, "2", "fire", (99, -2025, -36)),
        dict(_throw(224, "3", "flash", (72, -1507, 212)), origin=(839, -1036, -252)),
        _throw(225, "4", "flash", (65, -1900, 890)),
        _throw(246, "1", "flash", (-784, -1544, -46)),
        _throw(276, "3", "flash", (-585, -1516, -10)),
    ]
    positions = [dict(tick=t, steamid="4", X=-300, Y=max(-2100, -1424 - (t - 287) * 24),
                      Z=-162, team_num=2, is_alive=True) for t in range(100, 380)]
    data = _data(monkeypatch, positions)
    data.map_name = "de_mirage"
    monkeypatch.setattr(utility_motion, "enrich", lambda data, rows: [_lineup(r) for r in rows])
    other = [_throw(174, "5", "smoke", (0, -340, -210)),
             _throw(220, "6", "smoke", (-714, -1621, -170), team="CT")]
    ordered, plans = execute_plan.analyze(data, [*other, *rows[::-1]])
    plan, = plans
    assert plan["entry"] == "4" and plan["flash_tick"] == 286
    assert plan["throw_ids"] == [r["id"] for r in rows]
    selected = {r["id"]: r for r in ordered}
    assert [selected[key]["utility_name"] for key in plan["throw_ids"][:6]] == [
        "过点烟", "跳台烟", "A点高闪", "二楼木架火", "灯柱闪", "A点高闪"]
    lessons = plan["tutorials"]
    assert all(part["hold_seconds"] == 3 for part in lessons)
    assert len({part["steamid"] for part in lessons}) == 4
    assert lessons[0]["end_tick"] == lessons[1]["start_tick"] < 195
    assert plan["tutorial_seconds"] == pytest.approx(sum(
        (part["end_tick"] - part["start_tick"]) / 10 + 3 for part in lessons))
    assert plan["candidate_ids"] == [other[0]["id"], *plan["throw_ids"]]
    assert execute_plan.analyze(data, [*rows, *other], identity=plan["id"])[1] == plans


def test_preview_and_recording_share_next_lineup_boundary_even_in_another_group(monkeypatch):
    data = _data(monkeypatch, [])
    rows = [_throw(170, "1", "smoke"), _throw(200, "2", "flash"),
            _throw(211, "2", "smoke"), _throw(220, "3", "fire")]
    groups = [execute_plan._plan(part, "A", data.rounds[0], 10) for part in (rows[:2], rows[2:])]
    monkeypatch.setattr(execute_plan, "find_executes", lambda *_: groups)
    monkeypatch.setattr(utility_motion, "enrich", lambda data, rows: [
        _lineup(r, 203 if r["tick"] == 211 else None, r["tick"] != 170) for r in rows])
    preview, _ = execute_plan.analyze(data, rows)[1]
    assert preview["tutorials"][0]["hold_seconds"] == 0
    assert preview["tutorials"][1]["end_tick"] == 203
    actual, = execute_plan.analyze(data, rows, identity=preview["id"])[1]
    assert actual == preview
