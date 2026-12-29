import json
from pathlib import Path
import re
from types import SimpleNamespace

import pandas as pd

from povforge import demo, utility_events
from povforge.model import Player, Round


def _throw(tick, weapon, sid="11"):
    return dict(tick=tick, weapon=weapon, user_steamid=sid, user_name="Same name", user_team_num=2)


def _position(tick, x, sid="11", team=2, place="Banana"):
    return dict(tick=tick, steamid=sid, team_num=team, X=x, Y=2, Z=3, is_alive=True,
                last_place_name=place)


def _flight(entity, kind, start, stop, sid="11"):
    return [dict(tick=tick, grenade_entity_id=entity, grenade_type=kind, steamid=sid)
            for tick in range(start, stop)]


def _effect(tick, entity, x, sid="11"):
    return dict(tick=tick, entityid=entity, user_steamid=sid, x=x, y=8, z=9,
                user_last_place_name="Where the thrower went")


def _match(monkeypatch, events, positions=(), projectiles=()):
    def parse_ticks(fields, *, ticks):
        return pd.DataFrame([p for p in positions if p["tick"] in ticks])

    parser = SimpleNamespace(
        parse_events=lambda names, **kw: [(key, pd.DataFrame(val)) for key, val in events.items()
                                           if key in names],
        parse_ticks=parse_ticks, parse_grenades=lambda: pd.DataFrame(projectiles))
    monkeypatch.setattr(demo, "_parser", lambda path: parser)
    return demo.DemoData(Path("game.dem"), "de_inferno", 10, 600, [Player("11", "Later name")],
                         [Round(1, 100, 250), Round(2, 350, 550)], [], round_starts=[70, 300])


def test_only_played_round_throws_use_actual_spawn_tick_and_swapped_sides(monkeypatch):
    events = {
        "grenade_thrown": [_throw(120, "decoy"), _throw(50, "flashbang"), _throw(101, "weapon_hegrenade"),
                           _throw(245, "flashbang"), _throw(280, "smokegrenade"), _throw(325, "molotov"),
                           _throw(350, "incgrenade"), _throw(570, "flashbang"), _throw(130, "unknown")],
        # The spawn event may contain the player's stale, previous-round position.
        "player_spawn": [dict(tick=300, user_steamid="11", user_X=999, user_Y=2, user_Z=3)],
        "flashbang_detonate": [_effect(255, 1, 6)],
        "hegrenade_detonate": [_effect(115, 2, 7), _effect(125, 3, 11)],
        "inferno_startburn": [_effect(357, 4, 8)],
    }
    positions = [_position(99, 10), _position(101, 12), _position(245, 13), _position(300, 20, team=3),
                 _position(349, 22, team=3), _position(350, 23, team=3)]
    # Extra HE projectile at tick 110 has no grenade_thrown (dropped on death).
    paths = (_flight(2, "CHEGrenadeProjectile", 101, 145) + _flight(3, "CHEGrenadeProjectile", 110, 143)
             + _flight(1, "CFlashbangProjectile", 245, 255)
             + _flight(11, "CMolotovProjectile", 350, 357))
    data = _match(monkeypatch, events, positions, paths)
    rows = utility_events.analyze(data)
    assert [(r["round"], r["kind"], r["tick"], r["end_tick"], r["team"]) for r in rows] == [
        (1, "he", 101, 115, "T"), (1, "flash", 245, 255, "T"), (2, "fire", 350, 357, "CT")]
    assert rows[0]["time"] == 0.1 and rows[2]["time"] == 0
    assert rows[0]["spawn"] == [10, 2, 3] and rows[2]["spawn"] == [20, 2, 3]
    assert rows[0]["origin"] == [12, 2, 3] and rows[0]["target"] == [7, 8, 9]
    assert rows[0]["player"] == "Same name" and rows[0]["steamid"] == "11"
    assert rows[0]["place"] == "Banana" and rows[0]["target_place"] == ""
    assert len({r["id"] for r in rows}) == len(rows)
    assert all(re.fullmatch(r"[0-9a-zA-Z_.:-]{1,100}", r["id"]) for r in rows)
    assert rows == utility_events.analyze(data)
    json.dumps(rows, allow_nan=False)


def test_overlapping_smokes_by_same_player_can_explode_in_reverse_order(monkeypatch):
    events = {
        "grenade_thrown": [_throw(120, "smokegrenade"), _throw(115, "smokegrenade", "22"),
                           _throw(115, "smokegrenade"), _throw(360, "smokegrenade")],
        "smokegrenade_detonate": [_effect(130, 6, 60), _effect(134, 7, 70, "22"),
                                  _effect(140, 5, 50), _effect(380, 5, 55)],
    }
    positions = [_position(115, 1), _position(115, 2, "22", 3), _position(120, 3), _position(360, 4)]
    kind = "CSmokeGrenadeProjectile"
    paths = (_flight(5, kind, 115, 210) + _flight(6, kind, 120, 226)
             + _flight(7, kind, 115, 201, "22") + _flight(5, kind, 360, 420))
    data = _match(monkeypatch, events, positions, paths[::-1])
    rows = utility_events.analyze(data)
    assert [(r["steamid"], r["tick"], r["end_tick"], r["target"][0]) for r in rows] == [
        ("11", 115, 140, 50), ("22", 115, 134, 70), ("11", 120, 130, 60), ("11", 360, 380, 55)]
    assert all(r["spawn"] is None for r in rows)


def test_extinguished_fire_and_nan_coordinates_remain_unknown(monkeypatch):
    events = {
        "grenade_thrown": [_throw(110, "molotov"), _throw(170, "molotov"), _throw(185, "flashbang")],
        "inferno_startburn": [_effect(181, 35, 11)],
        "flashbang_detonate": [_effect(195, 41, float("nan"))],
    }
    positions = [_position(110, float("nan"), place=None), _position(170, 2), _position(185, 3)]
    paths = (_flight(20, "CMolotovProjectile", 110, 125)
             + _flight(21, "CMolotovProjectile", 170, 181)
             + _flight(41, "CFlashbangProjectile", 185, 195))
    first, second, flash = utility_events.analyze(_match(monkeypatch, events, positions, paths))
    assert first["end_tick"] is first["origin"] is first["target"] is first["spawn"] is None
    assert first["place"] == ""
    assert second["end_tick"] == 181 and second["target"] == [11, 8, 9]
    assert flash["end_tick"] == 195 and flash["target"] is None
    json.dumps([first, second, flash], allow_nan=False)


def test_without_projectiles_reject_ambiguous_and_cross_round_effects(monkeypatch):
    events = {
        "grenade_thrown": [_throw(190, "flashbang"), _throw(195, "flashbang"), _throw(240, "hegrenade"),
                           _throw(365, "hegrenade")],
        "flashbang_detonate": [_effect(211, 5, 1)],
        "hegrenade_detonate": [_effect(385, 9, 2)],
    }
    rows = utility_events.analyze(_match(monkeypatch, events, [_position(t, 1) for t in [190, 195, 240, 365]]))
    assert [r["end_tick"] for r in rows] == [None, None, None, 385]


def test_split_recording_recovers_spawn_and_last_tick_effect_without_borrowing_warmup(monkeypatch):
    events = {
        "grenade_thrown": [_throw(170, "flashbang"), _throw(540, "smokegrenade")],
        "player_spawn": [dict(tick=40, user_steamid="11"), dict(tick=315, user_steamid="11")],
        "smokegrenade_detonate": [_effect(550, 3, 80)],
    }
    data = _match(monkeypatch, events, [_position(40, 999), _position(100, 11),
                                       _position(315, 45), _position(349, 55)])
    data.round_starts = []
    data.last_tick = 550
    first, second = utility_events.analyze(data)
    assert first["spawn"] == [11, 2, 3] and first["origin"] is None
    assert second["spawn"] == [45, 2, 3] and second["end_tick"] == 550


def test_missing_position_samples_do_not_erase_an_identified_throw(monkeypatch):
    data = _match(monkeypatch, {"grenade_thrown": [_throw(130, "flashbang")]})
    row, = utility_events.analyze(data)
    assert row["team"] == "T" and row["origin"] is row["spawn"] is row["target"] is None


def test_missing_effect_entity_never_claims_a_projectile_match(monkeypatch):
    effect = _effect(134, 5, 22)
    del effect["entityid"]
    events = {"grenade_thrown": [_throw(115, "smokegrenade")], "smokegrenade_detonate": [effect]}
    path = _flight(5, "CSmokeGrenadeProjectile", 115, 210)
    row, = utility_events.analyze(_match(monkeypatch, events, projectiles=path))
    assert row["end_tick"] is row["target"] is None


def test_partial_events_keep_valid_launch_and_use_roster_name(monkeypatch):
    throw = _throw(120, "flashbang")
    del throw["user_name"]
    events = {
        "grenade_thrown": [throw, dict(throw, tick=float("nan")), dict(throw, user_steamid="unknown")],
        "flashbang_detonate": [_effect(pd.NA, 5, 0), _effect(132, 4, 42)],
        "player_spawn": [dict(tick=99)],
    }
    data = _match(monkeypatch, events)
    demo._parser(data.path).parse_ticks = lambda *a, **k: None
    row, = utility_events.analyze(data)
    assert row["player"] == "Later name" and row["team"] == "T"
    assert row["tick"] == 120 and row["end_tick"] == 132
    assert row["origin"] is row["spawn"] is None
    assert row["target"] == [42, 8, 9]


def test_no_supported_launches(monkeypatch):
    data = _match(monkeypatch, {"grenade_thrown": [_throw(100, "decoy")]})
    assert utility_events.analyze(data) == []
    data.rounds.clear()
    assert utility_events.analyze(data) == []
