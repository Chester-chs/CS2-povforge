import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from povforge import demo, utility_motion
from povforge.model import Round


B = demo.BUTTON_BITS
ANIM = "Grenade.m_bThrowAnimating"
JUMP = "Grenade.m_bJumpThrow"
LAST_JUMP = "CCSPlayerPawn.CCSPlayer_MovementServices.m_nLastJumpTick"
CMD = "usercmd_buttonstate_1"
CHANGED = "usercmd_buttonstate_2"
STRENGTH = "Grenade.m_flThrowStrength"


def _throw(tick=1200, sid="11"):
    return dict(tick=tick, steamid=sid, round=1, kind="smoke", id=f"{sid}/{tick}", player="Same name")


def _sample(t, sid, *, release=1193, move=None, jump=None, direction="FORWARD", crouch=False):
    held = B["FIRE"] if t < release else 0
    if move is not None and t >= move:
        held |= B[direction]
    if jump is not None and t == jump:
        held |= B["JUMP"]
    if crouch:
        held |= B["DUCK"]
    return {"tick": t, "steamid": sid, "is_alive": True, "yaw": 0.0, "pitch": -35.0,
            "X": 0 if move is None else max(0, t - move), "Y": 0, "Z": 0,
            CMD: held, CHANGED: 0, ANIM: t >= release, JUMP: jump is not None and t >= 1194,
            LAST_JUMP: 123456 if jump is not None and t >= jump else 123400}


def _match(monkeypatch, sample, *, freeze=100, rate=64):
    calls = []

    def parse(fields, *, players, ticks):
        calls.append((players, ticks))
        assert {ANIM, JUMP, CMD, CHANGED, "buttons", "yaw", "pitch"} <= set(fields)
        return pd.DataFrame([sample(t, sid) for t in reversed(ticks) for sid in players])

    monkeypatch.setattr(demo, "_parser", lambda path: SimpleNamespace(parse_ticks=parse))
    return demo.DemoData(Path("game.dem"), "de_inferno", rate, 1250, [], [Round(1, freeze, 1240)], []), calls


@pytest.mark.parametrize(("direction", "move", "jump", "crouch", "actions", "step"), [
    ("FORWARD", None, 1191, False, ["JUMP"], False),
    ("FORWARD", 1191, 1191, False, ["FORWARD", "JUMP"], False),
    ("FORWARD", 1192, 1191, False, ["FORWARD", "JUMP"], False),
    ("LEFT", 1191, 1191, False, ["LEFT", "JUMP"], False),
    ("FORWARD", None, 1191, True, ["JUMP", "DUCK"], False),
    ("FORWARD", 1179, 1191, False, ["FORWARD", "JUMP"], True),
    ("LEFT", 1179, 1191, False, ["LEFT", "JUMP"], True),
    ("FORWARD", 1150, 1191, False, ["FORWARD", "JUMP"], False),
    ("FORWARD", 1180, None, False, ["FORWARD"], True),
    ("RIGHT", 1180, None, False, ["RIGHT"], True),
    ("BACK", 1180, None, True, ["BACK", "DUCK"], True),
    ("FORWARD", 1130, None, False, ["FORWARD"], False),
    ("FORWARD", None, None, False, [], False),
])
def test_actions_use_the_launch_not_the_projectile_tick(monkeypatch, direction, move, jump, crouch, actions, step):
    def sample(t, sid):
        r = _sample(t, sid, direction=direction, move=move, jump=jump, crouch=crouch)
        if t >= 1197:
            r[CMD] = B["BACK"]  # New key unrelated to the throw.
        return r

    data, _ = _match(monkeypatch, sample)
    row, = utility_motion.enrich(data, [_throw()])
    m = row["motion"]
    assert m["known"] and m["source"] == CMD
    assert m["actions"] == actions and m["one_step"] is step
    assert m["release_tick"] == 1193 and m["jump_tick"] == jump
    assert m["start_tick"] == 880 <= m["stand_tick"] <= m["aim_tick"] < (jump or 1193)
    assert m["start_tick"] <= m["aligned_tick"] <= m["aim_tick"]
    if step:
        assert m["stand_tick"] <= m["aim_tick"] < m["move_tick"] == move
    json.dumps(row, allow_nan=False)


def test_releasing_a_strafe_while_holding_forward_does_not_create_a_new_step(monkeypatch):
    def sample(t, sid):
        r = _sample(t, sid, move=1140)
        if 1160 <= t < 1180:
            r[CMD] |= B["LEFT"]
        return r

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["actions"] == ["FORWARD"] and m["move_tick"] == 1140
    assert not m["one_step"]


@pytest.mark.parametrize("case", ["wall", "already_moving", "short_tap", "missing", "long_stride"])
def test_one_step_requires_observed_short_movement_from_rest(monkeypatch, case):
    def sample(t, sid):
        r = _sample(t, sid, move=1189 if case == "short_tap" else 1179, jump=1191)
        if case == "wall":
            r["X"] = 1
        if case == "already_moving":
            r["X"] = t
        if case == "missing" and t == 1181:
            r["X"] = float("nan")
        if case == "long_stride":
            r["X"] *= 4
        return r

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["actions"] == ["FORWARD", "JUMP"] and not m["one_step"]


def test_multiple_players_one_pass_same_as_individual_and_preserves_fields(monkeypatch):
    def sample(t, sid):
        if sid == 11:
            return _sample(t, sid, move=1179, jump=1191)
        return _sample(t, sid, release=1186, jump=1188, crouch=True)

    data, calls = _match(monkeypatch, sample)
    rows = [_throw(sid="22"), _throw(), _throw(tick=880, sid="22")]
    assert utility_motion.enrich(data, []) == [] and not calls
    out = utility_motion.enrich(data, rows)
    assert len(calls) == 1 and calls[0][0] == [11, 22]
    ticks = calls[0][1]
    assert ticks == sorted(set(ticks)) and min(ticks) >= 100 and max(ticks) == 1200
    assert [{k: v for k, v in row.items() if k != "motion"} for row in out] == rows
    assert [row["motion"]["actions"] for row in out[:2]] == [["JUMP", "DUCK"], ["FORWARD", "JUMP"]]
    assert out[0]["motion"]["aim_tick"] < out[0]["motion"]["release_tick"] == 1186
    for i, row in enumerate(rows):
        assert utility_motion.enrich(data, [row]) == [out[i]]


@pytest.mark.parametrize("jump_source", ["netvar", "subtick", "tag"])
def test_jump_without_a_held_jump_button(monkeypatch, jump_source):
    def sample(t, sid):
        r = _sample(t, sid, release=1187, crouch=True)
        if jump_source == "subtick" and t == 1185:
            r[CHANGED] = B["JUMP"]
        if jump_source == "netvar" and t >= 1185:
            r[LAST_JUMP] += 100
        if jump_source == "tag" and t >= 1193:
            r[JUMP] = True
        return r

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["actions"] == ["JUMP", "DUCK"]
    assert m["aim_tick"] < m["jump_tick"] <= m["release_tick"] == 1187


def test_old_server_mask_compensates_one_tick_and_ignores_unrelated_jump(monkeypatch):
    def sample(t, sid):
        return {"tick": t, "steamid": sid, CMD: None,
                "buttons": ((B["RIGHTCLICK"] if t <= 1186 else 0)
                            | (B["LEFT"] if 1182 <= t <= 1190 else 0) | (B["JUMP"] if t == 1160 else 0))}

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["known"] and m["actions"] == ["LEFT"] and m["source"] == "buttons"
    assert m["aim_tick"] < m["release_tick"] == 1186 and not m["one_step"]
    assert m["mouse"] == "right" and m["mouse_presses"][-1][1:] == (1186, "RIGHTCLICK")


@pytest.mark.parametrize(("left_end", "right_end", "strength", "expected"), [
    (1193, None, 1.0, "left"),
    (None, 1193, 0.0, "right"),
    (1193, 1193, 0.5, "both"),
    (1193, 1192, 0.52, "both"),
    (1190, 1193, 0.439, "both"),
    (1191, 1193, None, "both"),
    (1182, 1193, 0.0, "right"),
    (1193, 1191, 1.0, "left"),
])
def test_mouse_uses_actual_overlap_and_staggered_release(monkeypatch, left_end, right_end, strength, expected):
    def sample(t, sid):
        r = _sample(t, sid)
        r[CMD] = 0
        if left_end and 1024 <= t < left_end:
            r[CMD] |= B["FIRE"]
        if right_end and 1027 <= t < right_end:
            r[CMD] |= B["RIGHTCLICK"]
        if t >= 1194 or t < 1000:  # New click after release and unrelated earlier attack.
            r[CMD] = B["RIGHTCLICK"] | B["FIRE"]
        r[STRENGTH] = strength
        return r

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["mouse"] == expected
    assert m["mouse_presses"] == ([(1024, left_end, "FIRE")] if left_end else []) + (
        [(1027, right_end, "RIGHTCLICK")] if right_end else [])
    if expected == "both":
        assert all(a <= m["aim_tick"] < b for a, b, _ in m["mouse_presses"])
    json.dumps(m, allow_nan=False)


def test_never_freeze_on_an_earlier_wrong_aim_to_show_two_buttons(monkeypatch):
    def sample(t, sid):
        r = _sample(t, sid)
        if t < 1190:
            r[CMD] |= B["RIGHTCLICK"]
            r["pitch"] += 5
        r[STRENGTH] = 0.56
        return r

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["mouse"] == "both" and m["aligned_tick"] == 1190 <= m["aim_tick"] < m["release_tick"]


def test_long_hold_reaches_back_to_the_first_observed_press_during_approach(monkeypatch):
    def sample(t, sid):
        r = _sample(t, sid)
        r["X"] = min(0, t - 700)
        if t < 760:
            r[CMD] = 0
        return r

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["start_tick"] < 760 < 1200 - 5 * 64
    assert m["mouse_presses"] == [(760, 1193, "FIRE")]


def test_legacy_mouse_does_not_follow_a_second_click_after_release(monkeypatch):
    def sample(t, sid):
        held = B["RIGHTCLICK"] if 1170 <= t < 1193 else B["FIRE"] if 1195 <= t <= 1197 else 0
        return {"tick": t, "steamid": sid, CMD: held}

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert m["release_tick"] == 1193 and m["mouse"] == "right"
    assert m["mouse_presses"] == [(1170, 1193, "RIGHTCLICK")]


def test_unsupported_strength_preserves_native_animation_and_movement(monkeypatch):
    attempts = []

    def parse(fields, *, players, ticks):
        attempts.append(fields)
        if STRENGTH in fields:
            raise ValueError("Unrecognized netvar")
        return pd.DataFrame([_sample(t, 11, move=1179, jump=1191) for t in ticks])

    data, _ = _match(monkeypatch, _sample)
    monkeypatch.setattr(demo, "_parser", lambda path: SimpleNamespace(parse_ticks=parse))
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert len(attempts) == 2 and all(ANIM in fields for fields in attempts)
    assert m["mouse"] == "left" and m["one_step"] and m["release_source"] == ANIM
    assert (1191, 1191 + demo.MIN_PRESS_TICKS, "JUMP") in m["presses"]


def test_scroll_jump_on_an_old_server_mask_needs_sustained_rise(monkeypatch):
    def sample(t, sid):
        elapsed = max(0, t - 1190) / 64
        height = 290 * elapsed - 400 * elapsed ** 2
        if sid == 22:
            height = 16 if elapsed else 0  # Step up a curb.
        if sid == 33:
            height = 100 * elapsed  # Uphill run.
        return {"tick": t, "steamid": sid, "Z": height, "buttons": B["FIRE"] if t <= 1193 else 0}

    data, _ = _match(monkeypatch, sample)
    jump, curb, slope = [r["motion"] for r in utility_motion.enrich(
        data, [_throw(sid=sid) for sid in ("11", "22", "33")])]
    assert jump["known"] and jump["actions"] == ["JUMP"] and jump["jump_source"] == "Z"
    assert jump["aim_tick"] < jump["jump_tick"] == 1191
    assert not curb["actions"] and not slope["actions"]


def test_a_missing_input_does_not_create_a_false_release_or_standing_throw(monkeypatch):
    def sample(t, sid):
        return {"tick": t, "steamid": sid, CMD: B["FIRE"] if t < 1186 else None,
                "buttons": (B["RIGHTCLICK"] if t <= 1193 else 0) if sid == 11 else None}

    data, _ = _match(monkeypatch, sample)
    server, missing = [r["motion"] for r in utility_motion.enrich(data, [_throw(), _throw(sid="22")])]
    assert server["known"] and server["release_tick"] == 1193 and server["source"] == "buttons"
    assert not missing["known"] and missing["release_source"] == "estimated"


def test_gone_or_missing_buttons_are_not_a_standing_throw(monkeypatch):
    def sample(t, sid):
        return {"tick": t, "steamid": sid, CMD: None, "buttons": 0, ANIM: t >= 1186}

    data, _ = _match(monkeypatch, sample)
    m = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert not m["known"] and not m["actions"] and m["aim_tick"] < m["release_tick"] == 1186
    assert m["mouse"] == "unknown" and m["mouse_presses"] == []

    def unavailable(path):
        raise RuntimeError("No input properties")

    monkeypatch.setattr(demo, "_parser", unavailable)
    m = utility_motion.enrich(data, [_throw(153)])[0]["motion"]
    assert not m["known"] and m["start_tick"] == 100 <= m["aim_tick"] < m["release_tick"] < 153
    assert m["aligned_tick"] == m["aim_tick"]


def test_retain_wall_approach_or_long_run_but_do_not_add_idle_time(monkeypatch):
    def sample(t, sid):
        if sid == 11:  # Player walks into a corner, waits there, then jumps.
            return dict(_sample(t, sid, jump=1191), X=min(0, t - 768))
        if sid == 22:  # A long uninterrupted run starts from a stop.
            return _sample(t, sid, move=768, jump=1191)
        if sid == 44:
            return dict(_sample(t, sid, move=768, jump=1191), X=0)  # Held W but never moved.
        return _sample(t, sid)  # Already stationary throughout.

    data, _ = _match(monkeypatch, sample, freeze=500)
    wall, run, idle, blocked = [r["motion"] for r in utility_motion.enrich(
        data, [_throw(sid=s) for s in ("11", "22", "33", "44")])]
    assert 500 <= wall["start_tick"] < 768 <= wall["stand_tick"]
    assert 500 <= run["start_tick"] < 768 and run["stand_tick"] < 768 and not run["one_step"]
    assert idle["start_tick"] == blocked["start_tick"] == 1200 - 5 * 64


def test_missing_view_angles_keep_the_throw_input_but_no_verified_aim(monkeypatch):
    def missing_pitch(t, sid):
        return dict(_sample(t, sid), pitch=float("nan"))

    data, _ = _match(monkeypatch, missing_pitch)
    motion = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert motion["known"] and motion["mouse"] == "left"
    assert not motion["aim_verified"]
    data, _ = _match(monkeypatch, _sample)
    assert utility_motion.enrich(data, [_throw()])[0]["motion"]["aim_verified"]


@pytest.mark.parametrize("field,lag", [(CMD, 0), ("buttons", 1)])
def test_parser_supporting_only_one_button_mask_still_reports_a_throw(monkeypatch, field, lag):
    def parse(fields, *, players, ticks=range(1100, 1201)):
        if fields != [field]:
            raise ValueError("unsupported view or button fields")
        return pd.DataFrame([{"tick": t, "steamid": sid,
                              field: (B["RIGHTCLICK"] if sid == 11 else B["FORWARD"]) if t < 1193 + lag else 0}
                             for sid in players for t in ticks])

    data, _ = _match(monkeypatch, _sample)
    monkeypatch.setattr(demo, "_parser", lambda path: SimpleNamespace(parse_ticks=parse))
    motion = utility_motion.enrich(data, [_throw()])[0]["motion"]
    assert motion["known"] and motion["mouse"] == "right"
    assert motion["release_tick"] == 1193 and not motion["aim_verified"]
    # Both the ordinary POV and the split-screen entry need the same fallback.
    keys = demo._load_keys(demo._parser(data.path), "11")
    assert keys["RIGHTCLICK"].any() and keys.attrs["source"] == field
    tracks = demo.load_key_window(data.path, ["11", "22"], 1100, 1200)
    assert tracks["11"]["RIGHTCLICK"].any() and not tracks["11"]["FORWARD"].any()
    assert tracks["22"]["FORWARD"].any() and not tracks["22"]["RIGHTCLICK"].any()


@pytest.mark.parametrize("missing", [None, pd.DataFrame({CMD: [0]})])
def test_incomplete_button_table_falls_back_to_server_input(monkeypatch, missing):
    def parse(fields, **kwargs):
        if fields == ["buttons"]:
            return pd.DataFrame([{"tick": 1100, "steamid": 11, "buttons": B["FORWARD"]}])
        return missing

    parser = SimpleNamespace(parse_ticks=parse)
    monkeypatch.setattr(demo, "_parser", lambda path: parser)
    assert demo._load_keys(parser, "11").attrs["source"] == "buttons"
    assert demo.load_key_window("game.dem", ["11"], 1100, 1200)["11"].attrs["source"] == "buttons"


def test_avoid_freezing_before_final_adjustment_and_handle_yaw_wrap(monkeypatch):
    def sample(t, sid):
        r = _sample(t, sid, move=1179, jump=1191)
        r["yaw"] = 179.98 if t < 1181 else -179.98
        if sid == 22 and t >= 1188:
            r["pitch"] += 3
        return r

    data, _ = _match(monkeypatch, sample)
    stable, adjusted = utility_motion.enrich(data, [_throw(), _throw(sid="22")])
    assert stable["motion"]["aim_tick"] < 1179
    assert adjusted["motion"]["aligned_tick"] == 1188 <= adjusted["motion"]["aim_tick"] < 1191
