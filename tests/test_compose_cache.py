"""Rendered picture and cache identity must reflect every active layer."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image

from povforge import compose, extras
from povforge.config import Config
from povforge.model import Plan, Player, Segment
from povforge.overlay.hud import intervals


def test_export_names_are_single_windows_components():
    assert compose.safe_filename("de_dust2") == "de_dust2"
    assert compose.safe_filename("con.mp4") == "_con.mp4"
    assert compose.safe_filename("LoNg.NaMe") == "LoNg.NaMe"
    assert compose.safe_filename("LPT1") == "_LPT1"


@pytest.mark.parametrize("replaced", ["clip", "keyboard"])
def test_equal_timestamp_replacement_only_rebuilds_the_composed_part(tmp_path, monkeypatch, replaced):
    cfg = Config(output_dir=tmp_path)
    plan = Plan("match.dem", "de_test", 64, Player("1", "Player"), [Segment(1, 0, 64, "round_end")])
    clip, keyboard = tmp_path / "clip.mp4", tmp_path / "keys.mov"
    clip.write_bytes(b"old clip")
    keyboard.write_bytes(b"old keys")
    renders = []

    def render_command(cmd, **kwargs):
        if "concat" in cmd:
            data = (tmp_path / "parts" / "part_000.mp4").read_bytes()
        else:
            data = clip.read_bytes() + keyboard.read_bytes()
            renders.append(data)
        Path(cmd[-1]).write_bytes(data)

    monkeypatch.setattr(compose.subprocess, "run", render_command)
    monkeypatch.setattr(compose, "probe", lambda *_: SimpleNamespace(width=1920, height=1080, fps=60, duration=1))

    def render():
        return compose.compose(plan, tmp_path, [clip], [{"keyboard": keyboard}], 60, cfg.compose)

    assert render().read_bytes() == render().read_bytes() == b"old clipold keys"
    assert len(renders) == 1
    source = clip if replaced == "clip" else keyboard
    other = tmp_path / "replacement"
    other.write_bytes(source.read_bytes().replace(b"old", b"new"))
    os.utime(other, ns=(source.stat().st_atime_ns, source.stat().st_mtime_ns))
    other.replace(source)
    assert render().read_bytes() == clip.read_bytes() + keyboard.read_bytes()
    assert len(renders) == 2


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_static_overlay_visible_on_all_enabled_frames_and_removed_on_recompose(tmp_path):
    cfg = Config(output_dir=tmp_path)
    plan = Plan("match.dem", "de_test", 64, Player("1", "Player"), [Segment(1, 0, 64, "round_end")])
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=64x64:r=24:d=1",
                    str(clip)], check=True)
    marker = tmp_path / "crosshair.png"
    Image.new("RGBA", (16, 16), "white").save(marker)
    visible = [True] * 12 + [False] * 7 + [True] * 5
    timing = tmp_path / "static.json"
    timing.write_text(json.dumps({"crosshair": intervals(visible, 24)}))

    def render(images):
        return compose.compose(plan, tmp_path, [clip], [{"static": timing}], 24, cfg.compose,
                               size=(64, 64), static_images=images)

    def center(path):
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path),
                                       "-pix_fmt", "gray", "-f", "rawvideo", "-"])
        return [v > 128 for v in raw[32 * 64 + 32::64 * 64]]

    assert center(render({"crosshair": marker})) == visible
    assert center(render({})) == [False] * 24
    # Workshop map names can include a folder. Both exports stay in the job.
    plan.map_name = "workshop/123/de_test"
    assert render({}) == tmp_path / "Player_workshop_123_de_test_POV.mp4"
    (tmp_path / "kills.json").write_text("[[32, false]]")
    highlights = extras.make_highlight_video(cfg, tmp_path, plan, [clip], None)
    assert highlights == tmp_path / "Player_workshop_123_de_test_highlights.mp4"
    assert highlights.is_file()
