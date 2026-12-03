import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from povforge import hlae, pipeline, reel, reel_events, video_index
from povforge.config import Config
from povforge.maps import MapAssets, MapInfo
from povforge.model import Death, Plan, Player, Round, Segment


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg required")
@pytest.mark.parametrize("mode,counter,replay", [
    ("kill_events", False, False), ("kill_events", True, True), ("kills_deaths", False, False),
])
def test_cached_solo_event_exports_switchable_radar_on_the_actual_pov(tmp_path, monkeypatch, mode, counter, replay):
    cfg = Config(output_dir=tmp_path / "out")
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 10
    cfg.compose.preset = "ultrafast"
    job = tmp_path / "job"
    (job / "clips").mkdir(parents=True)
    clip = job / "clips/clip_000.mp4"
    data = SimpleNamespace(players=[Player("111","Player"), Player("222","Victim")], tickrate=10,
                           rounds=[Round(1,100,250)], deaths=[Death(180,"222","111","awp")])
    plan = Plan("map.dem","de_test",10,data.players[0],[Segment(1,100,220,"round_end")])
    (job/"plan.json").write_text(json.dumps(plan.to_dict()))
    (job/"recorded.json").write_text('{"r01":102.0}')
    (job/"victims.json").write_text('[[180,"222"]]')
    (job/"kills.json").write_text('[[180,false]]')
    (job/"victim-rounds.json").write_text('{"1":{"start":100,"end":250,"deaths":{"222":180}}}')
    sampled = []
    from povforge.overlay.minimap import MinimapRenderer
    original_render = MinimapRenderer.render
    def observe(self, me, others, *args):
        sampled.append((me.steamid, me.x))
        return original_render(self, me, others, *args)
    monkeypatch.setattr(MinimapRenderer, "render", observe)
    pd.DataFrame([dict(steamid=sid,tick=t,X=t,Y=-400,Z=0,yaw=0,is_alive=True,team_num=n)
        for sid,n in [("111",2),("222",3)] for t in (100,250)]).to_pickle(job/"positions.pkl")
    pd.DataFrame().to_pickle(job/"keys.pkl")
    png = tmp_path / "radar.png"
    Image.new("RGBA",(1024,1024),(10,210,50,255)).save(png)
    monkeypatch.setattr(pipeline,"get_map",lambda name: MapAssets(MapInfo(name,0,0,1),png,None))
    monkeypatch.setattr(reel_events,"load_sources",lambda *a:{"map.dem":(data,{})})
    monkeypatch.setattr(pipeline,"whole_match_job",lambda *a:job)
    monkeypatch.setattr(pipeline,"make_recording",lambda *a:pytest.fail("Cached POV must not start CS2"))
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=320x180:r=10:d=12",
                    "-f","lavfi","-i","sine=frequency=440:duration=12","-c:v","libx264","-preset","ultrafast",
                    "-c:a","aac",str(clip)],check=True)
    def record_shots(plan, job, settings, ffmpeg, *, extra_shots, shots_only):
        assert shots_only and len(extra_shots)==1
        shot=extra_shots[0]
        starts=hlae.actual_starts(job)
        starts[shot["id"]]=shot["start"]+0.25
        (job/"recorded.json").write_text(json.dumps(starts))
        return [clip]
    monkeypatch.setattr(hlae,"record",record_shots)
    item = reel.ReelItem("map.dem","111",1,mode)
    fx = {"kill_counter":counter,"camera":{"victim":replay,"placement":"end"}}
    def radar_pixel(path,at):
        frame = subprocess.check_output(["ffmpeg","-v","error","-ss",str(at),"-i",str(path),"-frames:v","1",
            "-vf","crop=8:8:30:30","-pix_fmt","rgb24","-f","rawvideo","pipe:1"])
        return np.frombuffer(frame,np.uint8).reshape(-1,3).mean(axis=0)
    cfg.overlay.minimap = False
    off = reel.run(cfg,"Off",[item],fx=fx)
    assert not sampled and max(radar_pixel(off,1)) < 20
    cfg.overlay.minimap = True
    on = reel.run(cfg,"On",[item],fx=fx)
    assert radar_pixel(on,1)[1] > 130
    assert sampled[0][0] == "111"
    main = [x for sid,x in sampled if sid=="111"]
    assert main[:2] == pytest.approx([130,131])
    assert [e for e in video_index.read(on) if e["kind"]=="kill"] == [e for e in video_index.read(off) if e["kind"]=="kill"]
    if replay:
        events=video_index.read(on)
        at=next(e["at"] for e in events if e["kind"]=="replay")
        assert radar_pixel(on,at+1)[1]>130
        assert [x for sid,x in sampled if sid=="222"][:2] == pytest.approx([130.25,131.25])


def test_solo_radar_switch_is_available_in_the_reel_editor():
    source=(Path(__file__).parents[1]/"povforge/gui/static/index.html").read_text(encoding="utf-8")
    assert 'x-model="prefs.minimap"' in source and 'id="reel-minimap"' in source
