import json
from pathlib import Path

import pandas as pd
import pytest

from povforge import coop_capture, hlae
from povforge.model import Plan, Player


def test_profile_precedence_and_explicit_opt_out(monkeypatch):
    sid = "76561198074762801"
    settings = hlae.RecordSettings(player_look=True)
    monkeypatch.setattr(coop_capture, "_lookup", lambda *args: {"state": "error"})
    width, height, scaling, commands, video = coop_capture.player_profile(settings, sid, "alias")
    assert (width, height, scaling) == (1280, 960, "stretched")
    assert video["msaa_samples"] == 8 and "cl_show_observer_crosshair 2" in commands
    settings.look_urls = {sid: "off"}
    # Not this pro after all: nothing published, but still their own crosshair.
    own_look = (1920, 1080, "native", ["cl_show_observer_crosshair 2"], {})
    assert coop_capture.player_profile(settings, sid, "alias") == own_look
    settings.looks = {sid: {"game_width": 1440, "game_height": 1080, "fit": "pad", "commands": ["hud_scaling 0.9"]}}
    assert coop_capture.player_profile(settings, sid, "alias") == own_look
    settings.looks = {}
    settings.look_urls = {sid: "https://prosettings.net/players/example/"}
    assert coop_capture.player_profile(settings, sid, "alias")[0:3] == (1920, 1080, "native")
    settings.looks = {sid: {"game_width": 1440, "game_height": 1080, "fit": "pad", "commands": ["hud_scaling 0.9", "quit 1"]}}
    width, height, scaling, commands, _ = coop_capture.player_profile(settings, sid, "alias")
    assert (width, height, scaling) == (1440, 1080, "black_bars")
    assert "hud_scaling 0.9" in commands and "quit 1" not in commands


def test_live_page_native_size_and_fresh_demo_viewmodel_override(monkeypatch):
    look = {"state": "found", "resolution": "1024x768", "fit": "stretch",
            "commands": ["viewmodel_fov 60"], "not_applied": {"shader_detail": "High"}}
    monkeypatch.setattr(coop_capture, "_lookup", lambda *args: look)
    settings = hlae.RecordSettings(player_look=True)
    w, h, fit, commands, video = coop_capture.player_profile(settings, "12345", "newplayer")
    assert (w, h, fit, video["shaderquality"]) == (1024, 768, "stretched", 1)
    demo_commands = coop_capture.demo_commands({"viewmodel_fov": 68.0, "viewmodel_left_handed": True,
                                                "viewmodel_offset_x": float("nan")})
    assert "viewmodel_fov 68" in demo_commands and "cl_prefer_lefthanded 1" in demo_commands
    assert not any("nan" in command for command in commands + demo_commands)


def test_private_video_never_writes_the_hardware_template_or_steam_tree(tmp_path):
    steam, job = tmp_path / "Steam", tmp_path / "work" / "shot"
    template = steam / "userdata/123/730/local/cfg/cs2_video.txt"
    template.parent.mkdir(parents=True)
    original = '"video.cfg"\n{\n "VendorID" "4318"\n "DeviceID" "123"\n "Version" "2"\n "setting.msaa_samples" "2"\n}\n'
    template.write_text(original)
    folder = coop_capture.private_video(job, steam, (1280, 960), {"msaa_samples": 8})
    assert folder.parent == job and template.read_text() == original
    saved = (folder / "cfg/cs2_video.txt").read_text()
    assert '"setting.msaa_samples" "8"' in saved and '"setting.defaultres" "1280"' in saved
    assert '"VendorID" "4318"' in saved
    command = hlae.launch_command(Path("HLAE.exe"), Path("cs2.exe"), hlae.RecordSettings(), movie_dir=folder)
    assert command[command.index("-addEnv")+1] == f"USRLOCALCSGO={folder.resolve()}"
    assert "-afxDisableSteamStorage" in command[command.index("-cmdLine")+1].split()
    with pytest.raises(ValueError):
        coop_capture.private_video(template.parent, steam, (1280, 960), {})
    assert template.read_text() == original


def test_playback_warms_target_gun_purchases_picked_up_drops_and_real_handedness():
    class Parser:
        def parse_events(self, kinds):
            return [("item_pickup", pd.DataFrame({"user_steamid":["7","2","7","7"], "tick":[600,750,800,1050],
                                                   "item":["ak47","ak47","flashbang","m4a1"]})),
                    ("item_purchase", pd.DataFrame({"steamid":[7, 7], "tick":[400, 450],
                                                    "item_name":["AK-47", "Kevlar & Helmet"]}))]
    assert coop_capture.pickup_events(Parser()) == {
        "7": {"ak47": (400, 600), "m4a4": (1050,)}, "2": {"ak47": (750,)}}


def test_refresh_only_on_the_target_gun_away_from_switches_and_the_shot():
    def row(tick):
        return {"active_weapon_name": "AK-47" if 920 <= tick < 950 or tick >= 992 else "Butterfly Knife",
                "active_weapon_skin": "Wild Lotus" if 920 <= tick < 950 or tick >= 992 else "Doppler",
                "inventory": ["AK-47", "Glock-18", "Flashbang"]}
    # At 1000 the AK was just drawn. A fixed five-second offset would hit a
    # weapon switch at 950, and regenerating when armour was bought is unsafe.
    rows = {t:row(t) for t in range(750, 1040, 2)}
    events = {"ak47": (350,610), "glock18": (402,), "m4a4": (502,)}
    marks, refresh = coop_capture.material_marks(rows, events, 1000, 1030, 10)
    assert marks == (350,610) and 930 <= refresh <= 933
    assert coop_capture.material_marks(rows, events, 1004, 1030, 10) == (marks, refresh)


def test_multiple_on_screen_guns_and_grenade_only_inventory_fallback():
    events = {"ak47": (305,), "usps": (402,), "awp": (620,)}
    rows = {t: {"active_weapon_name": name, "inventory": ["AK-47", "USP-S", "Flashbang"]}
            for t, name in [(990,"Flashbang"), (1000,"AK-47"), (1004,"USP-S"), (1100,"Butterfly Knife")]}
    assert coop_capture.material_marks(rows, events, 1000, 1030, 10) == ((305,402), None)
    assert coop_capture.material_marks(rows, events, 990, 995, 10) == ((305,402), None)


def test_public_yes_no_radar_preferences_survive_isolated_capture():
    from povforge.movie_profile import video_values
    cmds, _ = video_values({"cl_radar_rotate":"Yes", "cl_radar_always_centered":"No"})
    assert "cl_radar_rotate 1" in cmds and "cl_radar_always_centered 0" in cmds


def test_each_player_and_rewind_has_an_isolated_native_capture(tmp_path, monkeypatch):
    steam = tmp_path / "Steam"
    steam.mkdir()
    demo = tmp_path / "match.dem"
    demo.touch()
    monkeypatch.setattr(hlae, "_steam_dir", lambda: steam)
    monkeypatch.setattr(coop_capture, "_lookup", lambda *args: {"state": "missing"})
    views = {("76561198074762801", 120): ["viewmodel_fov 61"], ("92", 120): ["viewmodel_fov 62"]}
    monkeypatch.setattr(coop_capture, "_demo_materials", lambda *args: ({"body": ((100,), None)}, views))
    calls = []
    def record(plan, job, settings, ffmpeg, *, extra_shots, shots_only, movie):
        shot, = extra_shots
        assert shots_only and movie.folder.parent == job
        setup = hlae.build_job(plan, [], job / "raw", settings, extra_shots=[shot])
        assert [c for c in setup["setup"] if c.startswith("cl_drawhud_force_radar ")] == ["cl_drawhud_force_radar 1"]
        assert "cl_drawhud_force_radar 1" in setup["captureHud"]
        calls.append((settings, movie, shot))
        (job / "shots").mkdir()
        (job / "shots/manifest.json").write_text(json.dumps({
            shot["id"]: {"stop": {"reason": "after_death" if "death" in shot else "end_tick", "tick": 170}}
        }))
        return [job / "out.mp4"]
    monkeypatch.setattr(hlae, "record", record)
    monkeypatch.setattr(hlae, "actual_starts", lambda job: {calls[-1][2]["id"]: 120})
    monkeypatch.setattr(coop_capture, "probe", lambda *a: type("Info", (), {
        "width": calls[-1][0].width, "height": calls[-1][0].height, "frames": 94, "fps": 120})())
    plan = Plan(str(demo), "de_mirage", 64, Player("76561198074762801", "example"))
    settings = hlae.RecordSettings(fps=120, player_look=True, look_urls={"92": "off"})
    shots = [dict(id="body", steamid=plan.player.steamid, cam="pov", player="example", start=120,end=160),
             dict(id="enemy",steamid="92",cam="pov",player="other",start=120,end=160,death=150)]
    result = coop_capture.record_shots(plan, tmp_path / "takes", settings, "ffmpeg", shots)
    assert len(calls) == 2 and all(c[0].fps == 120 for c in calls)
    # Everyone's own view from the demo, also who is not the pro of that name.
    assert "viewmodel_fov 61" in calls[0][0].look_commands and "viewmodel_fov 62" in calls[1][0].look_commands
    assert calls[0][1].folder != calls[1][1].folder and list(calls[0][1].pickups) == [100]
    assert result["body"][1:] == (120, "stretched", None)
    assert abs(result["enemy"][3] - 150.8) < .001
    assert (settings.width, settings.height) == (1920,1080)


def test_enemy_native_stop_is_part_of_the_durable_cache(tmp_path, monkeypatch):
    from test_camera_recording import fake_game, plan_at, shot
    from povforge import media
    plan = plan_at(tmp_path)
    state, original, _, _ = fake_game(tmp_path, monkeypatch, end_reason="after_death")
    monkeypatch.setattr(coop_capture, "_demo_materials", lambda *args: ({}, {}))
    monkeypatch.setattr(coop_capture, "probe", lambda *_: media.VideoInfo(1920, 1080, 1.25, 75, 60))
    camera_shot = {**shot(), "death": 1060}
    capture = lambda: coop_capture.record_shots(plan, tmp_path / "work", hlae.RecordSettings(),
                                                 "ffmpeg", [camera_shot])["shot_victim"]
    result = capture()
    assert result[3] == pytest.approx(1100 - .3 * 64)
    assert original.read_bytes() == b"original settings"
    assert state["job"]["linearWarmup"] == {"pickups": [], "speed": 1, "tailTicks": 22, "refreshTick": None}
    (result[0].parent.parent / "shot-cuts.json").unlink()
    assert capture() == result and state["launched"] == 1


@pytest.mark.parametrize("change", [{"resultFrom": 0}, {"resultFrom": 45, "death": 50}, {"resultFrom": 100}])
def test_result_cut_must_follow_live_footage_and_precede_the_end(change):
    with pytest.raises(ValueError):
        hlae._validated_shots([{"id": "capture", "start": 20, "end": 100, "steamid": "1", **change}])


def test_encoder_startup_lag_is_measured_but_large_frame_losses_are_rejected():
    from povforge.media import VideoInfo
    # A native smoke take armed at 50011.113 and stopped at 50194.578. The
    # first encoded frame arrived about five frames after the arming request.
    info = VideoInfo(1280, 960, 167 / 60, 167, 60)
    first = coop_capture.source_start(50011.113, 50194.578, info, 64)
    assert first + 167 / 60 * 64 == pytest.approx(50194.578)
    assert first == pytest.approx(50016.445, abs=.002)
    info.frames -= 20
    with pytest.raises(ValueError, match="frame count"):
        coop_capture.source_start(50011.113, 50194.578, info, 64)
