"""Landing cameras must not change player POVs or trust input from the page."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pandas as pd
import pytest

from povforge import demo, execute_landings as landing, hlae
from povforge.config import Config
from povforge.model import Plan, Player


def scene():
    row = dict(id="r6", player="A", steamid="111", team="T", round=6, kind="smoke",
               tick=690, end_tick=822, target=[-714, -1621, -170], site="A")
    d = SimpleNamespace(path=Path("map.dem"), tickrate=64, map_name="de_mirage", last_tick=2000,
                        players=[Player("111", "A")])
    p = dict(site="A", round=6, order="watch", landing=True,
             landings=[dict(throw_id="r6", start_tick=800, end_tick=950)])
    return d, p, row


@pytest.mark.parametrize("kind,point", [
    ("smoke", [-714, -1621, -170]), ("smoke", [-483, -1573, -38]),
    ("flash", [60, -1719, 267]), ("flash", [65, -1900, 890]),
    ("flash", [-784, -1544, -46]), ("flash", [-585, -1516, -10]),
    ("fire", [99, -2025, -36]), ("fire", [99, -2025, -155]),
])
def test_independent_camera_covers_verified_effect(kind, point, monkeypatch):
    monkeypatch.setattr(demo, "_parser", lambda _: pytest.fail("fixed cameras should not parse the demo"))
    d, plan, row = scene()
    row.update(kind=kind, target=point)
    (identity, take), = landing.landing_shots(d, plan, [row])
    assert identity == "r6" and take["cam"] == "landing"
    assert take["start"] < 800 < row["end_tick"] < 950 < take["end"]
    assert hlae._validated_shots([take]) == [take]
    # Changing a title or the teaching order doesn't change the camera cache.
    assert landing.landing_shots(d, dict(plan, order="teach"), [dict(row, utility_name="my name")]) == [
        (identity, take)]
    view = take["view"]
    assert view["rZ"] == 0
    if kind == "flash" and point[2] < 0:
        assert view["z"] >= 200 and view["rX"] > 20  # above both smoke clouds
    elif point[2] > 240:
        assert view["rX"] < 0  # looking up without losing the skyline


@pytest.mark.parametrize("bad", [
    {"x": float("nan")}, {"y": float("inf")}, {"z": False}, {"x": 65000}, {"fov": 130},
    {"rX": -91}, {"rY": "0; quit"}, {"rZ": 1}, {"extra": 80},
])
def test_only_numeric_poses_can_reach_the_camera(bad):
    d, p, r = scene()
    (_, item), = landing.landing_shots(d, p, [r])
    with pytest.raises(ValueError, match="pose"):
        hlae._validated_shots([dict(item, view={**item["view"], **bad})])


def test_directors_are_isolated_and_fail_closed(tmp_path):
    d, p, r = scene()
    (_, item), = landing.landing_shots(d, p, [r])
    pov = dict(id="other", start=300, end=490, cam="pov", steamid="111")
    for shots in ([pov, item], [dict(item, death=880)], [dict(pov, view=item["view"])],
                  [dict(pov, cam="landing")]):
        with pytest.raises(ValueError):
            hlae._validated_shots(shots)
    take = Plan("map.dem", "de_mirage", 64, d.players[0])
    with pytest.raises(ValueError, match="separate"):
        hlae.record(take, tmp_path, hlae.RecordSettings(), extra_shots=[item])
    for clip in [item, pov]:
        job = hlae.build_job(take, [], tmp_path, hlae.RecordSettings(), extra_shots=[clip])
        script = hlae.write_director(job, tmp_path / "director.js").read_text(encoding="utf8")
        assert "__POVFORGE_JOB__" not in script
        assert ("cViewRenderSetupView" in script) == (clip["cam"] == "landing")


def test_generic_camera_samples_only_alive_players_near_the_effect(monkeypatch):
    d, p, r = scene()
    d.map_name = "de_inferno"
    r.update(target=[1920, 350, 133])

    def sample(fields, *, ticks):
        return pd.DataFrame([dict(X=1605, Y=465, Z=135, is_alive=False),
                             dict(X=2220, Y=410, Z=-545, is_alive=True),
                             dict(X=2270, Y=418, Z=135, is_alive=True)])

    monkeypatch.setattr(demo, "_parser", lambda path: SimpleNamespace(parse_ticks=sample))
    (_, shot), = landing.landing_shots(d, p, [r])
    assert tuple(shot["view"][k] for k in "xyz") == (2270, 418, 199)
    for ext in (dict(target=None), dict(round=3), dict(team="CT"), dict(end_tick=970)):
        with pytest.raises(ValueError, match="reliable"):
            landing.landing_shots(d, p, [dict(r, **ext)])


def _generic_scene(monkeypatch, positions, events=None):
    data, plan, row = scene()
    data.map_name = "de_inferno"
    data.rounds = [SimpleNamespace(number=6, freeze_end_tick=600)]
    row.update(target=[2000, 300, 133], kind="flash")

    def parse_ticks(fields, *, ticks):
        return pd.DataFrame([dict(X=x, Y=y, Z=133, is_alive=True) for x, y in positions])

    def parse_events(names):
        if events is None:
            raise RuntimeError("No smoke events in this demo.")
        return {key: pd.DataFrame(values) for key, values in events.items()}

    monkeypatch.setattr(demo, "_parser", lambda path: SimpleNamespace(
        parse_ticks=parse_ticks, parse_events=parse_events))
    return data, plan, row


def _position(shot):
    return tuple(shot["view"][k] for k in "xyz")


def test_generic_view_prefers_a_lane_players_actually_crossed(monkeypatch):
    d, plan, row = _generic_scene(monkeypatch, [(2325, 300), (2000, 655),
                                               (2000, 390), (2000, 478), (2000, 567)])
    # Nearest to the nominal distance is east. Only the north lane has samples along it.
    (_, shot), = landing.landing_shots(d, plan, [row])
    assert _position(shot) == (2000, 655, 197)


def test_blocking_smokes_from_either_team_change_only_the_affected_cache_key(monkeypatch):
    events = {
        # The entity was reused. Its earlier expiry must not hide the new smoke.
        "smokegrenade_detonate": [dict(entityid=1, tick=700, x=2160, y=300, z=133)],
        "smokegrenade_expired": [dict(entityid=1, tick=620), dict(entityid=1, tick=850)],
    }
    d, plan, row = _generic_scene(monkeypatch, [(2325, 300), (2000, 655), (1630, 300)], events)
    (_, north), = landing.landing_shots(d, plan, [row])
    assert _position(north) == (2000, 655, 197)
    # A second unselected smoke covers the camera itself.
    events["smokegrenade_detonate"].append(dict(entityid=2, tick=800, x=2000, y=655, z=133))
    (_, west), = landing.landing_shots(d, plan, [row])
    assert _position(west) == (1630, 300, 197) and west["id"] != north["id"]
    events["smokegrenade_detonate"].reverse()
    assert landing.landing_shots(d, dict(plan, order="teach"), [dict(row, utility_name="new")]) == [
        (row["id"], west)]
    events["smokegrenade_expired"][-1]["tick"] = row["end_tick"]
    (_, east), = landing.landing_shots(d, plan, [row])
    assert _position(east) == (2325, 300, 197) and east["id"] != west["id"]


@pytest.mark.parametrize("x,z,tick", [(2160, 133, 590), (2160, 133, 823), (2160, -200, 720),
                                     (2500, 133, 720), (1800, 133, 720), (float("nan"), 133, 720)])
def test_smoke_must_intersect_the_actual_view_segment_during_effect(monkeypatch, x, z, tick):
    events = {"smokegrenade_detonate": [dict(entityid=7, tick=tick, x=x, y=300, z=z)]}
    d, plan, row = _generic_scene(monkeypatch, [(2325, 300), (2000, 655)], events)
    (_, shot), = landing.landing_shots(d, plan, [row])
    assert _position(shot) == (2325, 300, 197)


def test_missing_events_keep_confirmed_smokes_and_a_last_resort_camera(monkeypatch):
    d, plan, row = _generic_scene(monkeypatch, [(2325, 300), (2000, 655)])
    smoke = dict(row, id="smoke", kind="smoke", end_tick=721, target=[2160, 300, 133])
    (_, shot), = landing.landing_shots(d, plan, [row, smoke])
    assert _position(shot) == (2000, 655, 197)
    d, plan, row = _generic_scene(monkeypatch, [(2325, 300)])
    (_, shot), = landing.landing_shots(d, plan, [smoke, row])
    assert _position(shot) == (2325, 300, 197)


def test_fallback_without_a_parser_stays_inside_the_site_and_avoids_smoke(monkeypatch):
    d, plan, row = _generic_scene(monkeypatch, [])
    smoke = dict(row, id="smoke", kind="smoke", end_tick=721, target=[2000, 460, 133])

    def missing(path):
        raise OSError("Demo positions unavailable.")

    monkeypatch.setattr(demo, "_parser", missing)
    (_, shot), = landing.landing_shots(d, plan, [row, smoke])
    assert hlae._validated_shots([shot]) == [shot]
    assert 1600 <= shot["view"]["x"] <= 2400 and -116 <= shot["view"]["y"] <= 716
    assert shot["view"]["y"] <= 300
    d.map_name = "unknown"
    assert landing.landing_shots(d, plan, [row]) == []


def test_a_smoke_is_not_its_own_obstruction(monkeypatch):
    d, plan, row = _generic_scene(monkeypatch, [])
    row["kind"] = "smoke"
    calls = []

    def parse_ticks(fields, *, ticks):
        return pd.DataFrame([dict(X=2390, Y=300, Z=133, is_alive=True),
                             dict(X=1610, Y=300, Z=32, is_alive=True)])

    def parse_events(names):
        calls.append(names)
        return {"smokegrenade_detonate": pd.DataFrame([
            dict(entityid=1, tick=822, x=2000, y=300, z=133)])}

    monkeypatch.setattr(demo, "_parser", lambda path: SimpleNamespace(
        parse_ticks=parse_ticks, parse_events=parse_events))
    flash = dict(row, id="later", end_tick=888, kind="flash")
    plan["landings"].append(dict(throw_id="later", start_tick=866, end_tick=980))
    shots = dict(landing.landing_shots(d, plan, [row, flash]))
    assert len(calls) == 1
    assert _position(shots[row["id"]]) == (2390, 300, 197)
    # The later flash has no clear view. Prefer the shorter path through smoke.
    assert _position(shots["later"]) == (1610, 300, 96)


def test_no_game_for_disabled_or_quick_and_cache_is_partitioned(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path)
    d, plan, r = scene()
    monkeypatch.setattr(hlae, "record", lambda *a, **k: pytest.fail("unwanted launch"))
    monkeypatch.setattr(demo, "_parser", lambda _: pytest.fail("unwanted parser"))
    d.map_name = "de_inferno"
    for p in (dict(plan, order="quick"), dict(plan, landing=False), dict(plan, landings=[])):
        assert landing.capture_landings(cfg, d, p, [r], tmp_path, "a"*24, False) == {}
    with pytest.raises(ValueError):
        landing.capture_root(cfg, "../escape", 60)
    loc = landing.capture_root(cfg, "a"*24, 64)
    assert loc.resolve().is_relative_to(tmp_path) and not loc.exists()
    assert loc != landing.capture_root(cfg, "a"*24, 120)
    cfg.record.height = 720
    assert loc != landing.capture_root(cfg, "a"*24, 64)


@pytest.mark.parametrize("newline,old_digest", [
    (b"\n", "482876e72964fc2f6598282223fc336d487f95d5960a6ca3008b3c3ec008cc98"),
    (b"\r\n", "5691338746529b882e52e5c35ea86684b0dc357a0acfa31fe77382d28a14bd33"),
])
def test_only_the_exact_timeout_patch_preserves_verified_camera_cache(newline, old_digest):
    original = Path(landing.__file__).with_name("landing_director.js").read_bytes()
    script = original.replace(b"\r\n", b"\n").replace(b"\n", newline)
    assert hashlib.sha256(landing.cache_program(script)).hexdigest() == old_digest
    for change in (b"recording clock stalled", b"spec_mode 4"):
        modified = script.replace(change, b"changed")
        assert modified != script and landing.cache_program(modified) == modified


def test_cache_uses_the_actual_demo_clock_and_requires_verified_end(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path)
    d, plan, r = scene()
    stop = dict(tick=976.25, reason="end_tick")
    calls = []

    def existing(take, job, settings, program, *, extra_shots, shots_only):
        shot, = extra_shots
        calls.append(shot)
        assert shots_only and settings.fps == 64 and not settings.player_look
        folder = job / "shots"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps({shot["id"]: dict(complete=True, stop=stop)}))
        return [folder / "take.mp4"]

    monkeypatch.setattr(hlae, "record", existing)
    monkeypatch.setattr(landing, "probe", lambda *a, **k: SimpleNamespace(
        frames=215, width=1920, height=1080, fps=64))
    monkeypatch.setattr(hlae, "actual_starts", lambda _: {calls[-1]["id"]: 758.75})
    take = landing.capture_landings(cfg, d, plan, [r], tmp_path, "a"*24, False)
    assert take["r6"][1:] == (761.25, "native", None)
    assert cfg.record.fps == 60
    stop.update(reason="demo_end")
    with pytest.raises(RuntimeError, match="Unverified"):
        landing.capture_landings(cfg, d, plan, [r], tmp_path, "a"*24, False)
    # Retrying this take must not reuse an unverified cached recording.
    manifest = landing.capture_root(cfg, "a"*24, 64) / "shots" / "manifest.json"
    assert json.loads(manifest.read_text())[calls[-1]["id"]]["complete"] is False


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_director_overlapping_shots_and_missing_camera():
    script = Path(__file__).with_name("landing_director_sim.js")
    subprocess.run(["node", str(script)], check=True, timeout=30)
