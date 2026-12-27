"""Use native test recordings to verify the demo clock through the final MP4."""

import json
import shutil
import subprocess

import numpy as np
import pytest

from povforge import execute_panels, execute_render_zoom, execute_video, utility_video
from povforge.config import Config
from povforge.overlay.reel_keys import KeyTrack


@pytest.fixture(scope="module")
def recordings(tmp_path_factory):
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("requires FFmpeg and ffprobe")
    folder = tmp_path_factory.mktemp("execute")
    takes = {}
    for i, color in enumerate(("red", "lime", "blue", "yellow", "magenta")):
        path = folder / f"take {i}.mp4"
        # Staggered actual starts. A single white frame must coincide in every
        # tile at output frame 6. Player 1's camera switches to cyan at death.
        offset = 2 + i
        size = "160x120" if i == 0 else "160x90"
        source = (f"color={color}:s={size}:r=20:d=2.5,"
                  f"drawbox=c=black:t=fill:enable='lt(n,{offset})',"
                  f"drawbox=c=white:t=fill:enable='eq(n,{offset+6})',"
                  # A neutral calibration frame avoids chroma bleed at the square's edges.
                  # Leave the last pre-death frame in the player's original colour.
                  f"drawbox=c=black:t=fill:enable='eq(n,{offset+8})',"
                  f"drawbox=x=iw/2-6:y=ih/2-6:w=12:h=12:c=white:t=fill:enable='eq(n,{offset+8})'")
        if i == 1:
            source += f",drawbox=c=cyan:t=fill:enable='gte(n,{offset+10})'"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source,
                        "-f", "lavfi", "-i", f"sine=frequency={400+i*200}:r=48000:d=2.5",
                        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)],
                       check=True)
        takes[str(i)] = path, 100 - offset * 5, "black_bars" if not i else "native", 150 if i == 1 else None
    return takes


def _inputs(count=3, entry="3"):
    cfg = Config()
    cfg.record.width, cfg.record.height, cfg.record.fps = 640, 360, 20
    cfg.compose.preset = "ultrafast"
    plan = dict(round=8, site="B", entry=entry, entry_name="突破手", flash_tick=200,
                start_tick=100, split_tick=200, entry_tick=180, end_tick=260)
    throws = [dict(steamid=str(i), player=f"选手 {i}", kind=["smoke", "flash", "fire", "he", "smoke"][i],
                   tick=110 + 15 * i, end_tick=200, location="B入口") for i in range(count)]
    return cfg, plan, throws


def _frames(path):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-an",
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, 360, 640, 3)


def test_clock_handoff_audio_and_freeze(tmp_path, recordings, monkeypatch):
    cfg, plan, throws = _inputs()
    unsafe = "x;[0:v]null[bad]\n' %{" + "长" * 56
    throws[0]["player"], plan["entry_name"] = unsafe, unsafe
    calls = []
    real_run = subprocess.run

    def remember(cmd, *args, **kwargs):
        if "-filter_complex" in cmd:
            calls.append(cmd)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", remember)
    out = tmp_path / "暂存.mp4"
    out.touch()  # reel._reel_destination reserves an empty output file.
    execute_video.render(cfg, out, tmp_path, plan, throws[::-1], recordings, 100)
    assert calls and all("[bad]" not in " ".join(cmd) for cmd in calls)
    frames = _frames(out)
    assert len(frames) == 36
    # Three throwers with a separate entry player use the fourth tile for the live entry.
    tiles = execute_panels.layout(640, 360, 4)
    assert execute_panels.panel_players(throws, "3") == ["0", "1", "2", "3"]
    for i, (x, y, w, h) in enumerate(tiles[:3]):
        pixels = frames[:, y + h // 2, x + w // 2]
        for frame in (0, 5, 7):
            assert pixels[frame, i] > 230 and np.delete(pixels[frame], i).max() < 20
        assert pixels[6].min() > 230
        if i == 1:
            assert pixels[10:20, 2].max() < 20  # cyan observer frame never appears
            assert 60 < pixels[19, 1] < 200  # the last green frame is dimmed
        if i == 0:
            assert frames[0, y + h // 2, x + 6].max() < 25  # preserved 4:3
            # The release highlight starts at exactly (110-100) / 100 s.
            assert int(frames[2, y, x + w // 3, 2]) > int(frames[1, y, x + w // 3, 2]) + 22
    x, y, w, h = tiles[3]
    assert frames[0, y + h // 2, x + w // 2, :2].min() > 225
    assert frames[6, y + h // 2, x + w // 2].min() > 230
    assert frames[20:, 160, 320, :2].min() > 235  # yellow full-screen entry
    assert frames[20:, 160, 320, 2].max() < 20
    streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                         "stream=codec_type,start_time,duration", "-of", "json", str(out)]))["streams"]
    assert [s["codec_type"] for s in streams] == ["video", "audio"]
    assert all(float(s["start_time"]) == 0 and abs(float(s["duration"]) - 1.8) < 1 / 48000
               for s in streams)
    pcm = np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(out),
                        "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]), dtype="<f4")
    for start, hz in ((12000, 400), (54000, 1000)):
        spectrum = abs(np.fft.rfft(pcm[start:start + 24000]))
        assert 2 * spectrum.argmax() == hz
        assert np.delete(spectrum, hz // 2).max() < spectrum.max() / 10


@pytest.mark.parametrize("count", [2, 3, 4, 5])
def test_entry_also_threw_and_rewinds_on_its_native_clock(tmp_path, recordings, count, monkeypatch):
    cfg, plan, throws = _inputs(count, "0")
    cfg.compose.chapter_lang = "en"
    plan.update(entry_tick=130, end_tick=240, flash_tick=160 if count == 2 else None)
    labels = []
    draw_text = execute_panels._text

    def record_text(draw, xy, value, *args):
        labels.append(value)
        draw_text(draw, xy, value, *args)

    monkeypatch.setattr(execute_panels, "_text", record_text)
    # The same POV also contributes a second grenade. It stays in one cell.
    throws.append(dict(throws[0], tick=190, kind="he"))
    takes = dict(recordings)
    path, actual, _, _ = takes["0"]
    takes["0"] = path, actual, "stretched", 240
    out = tmp_path / "entry.mp4"
    execute_video.render(cfg, out, tmp_path, plan, throws, takes, 100)
    frames = _frames(out)
    assert len(frames) == 42
    assert frames[20, 180, 320].min() > 230  # white at entry tick 130
    assert frames[21, 180, 5, 0] > 230  # stretched to the edge
    tiles = execute_panels.layout(640, 360, count)
    assert len(tiles) == count
    assert all(frames[6, y + h // 2, x + w // 2].min() > 230 for x, y, w, h in tiles)
    # A square around a native 16:9 crosshair must remain square, even in a
    # portrait half or the narrower bottom row of a five-player composition.
    for x, y, w, h in tiles[1:]:
        cx, cy = x + w // 2, y + h // 2
        pixels = frames[8, cy-40:cy+40, cx-40:cx+40].mean(axis=2) >= 128
        width, height = pixels[40, :].sum(), pixels[:, 40].sum()
        assert abs(int(width) - int(height)) <= 2
        assert abs(width - 12 * max(w / 160, h / 90)) <= 3
    assert {"B entrance smoke", "B entrance flash", "B entrance HE grenade", "Frozen", "Throw"} <= set(labels)
    assert any("Entry POV" in s and "Replay" in s for s in labels)
    assert any("Flash pops" in s for s in labels) == (count == 2)
    assert not any("出手" in s or "回看" in s or "入口" in s for s in labels)
    if count == 2:
        assert tiles == [(0, 0, 320, 360), (320, 0, 320, 360)]
        assert {"+0.10 s", "+0.25 s", "+0.90 s"} <= set(labels)
        assert any(label.startswith("03") for label in labels)


def test_rejects_missing_frames_and_never_overwrites_takes(tmp_path, recordings):
    cfg, plan, throws = _inputs()
    path, actual, fit, _ = recordings["0"]
    original = path.read_bytes()
    out = tmp_path / "out.mp4"
    with pytest.raises(ValueError, match="original take"):
        execute_video.render(cfg, path, tmp_path, plan, throws, recordings, 100)
    for start in (105, -100):
        takes = {**recordings, "0": (path, start, fit, None)}
        with pytest.raises(RuntimeError, match="Missing recorded frames"):
            execute_video.render(cfg, out, tmp_path, plan, throws, takes, 100)
    plan["entry"] = "1"
    with pytest.raises(RuntimeError, match="entry POV"):
        execute_video.render(cfg, out, tmp_path, plan, throws, recordings, 100)
    assert path.read_bytes() == original and not out.exists()


@pytest.mark.parametrize("width,height", [(1920, 1080), (1280, 720), (1366, 768), (854, 480)])
@pytest.mark.parametrize("count", [2, 3, 4, 5])
def test_grid_covers_the_whole_frame_without_overlap(width, height, count):
    tiles = execute_panels.layout(width, height, count)
    canvas = np.zeros((height, width), dtype=np.uint8)
    for x, y, w, h in tiles:
        assert all(v % 2 == 0 for v in (x, y, w, h))
        assert w > 0 and h > 0 and x + w <= width and y + h <= height
        canvas[y:y+h, x:x+w] += 1
    assert len(tiles) == count and (canvas == 1).all()
    if count == 3:
        throws = [{"steamid": sid} for sid in ("1", "2", "1", "3")]
        assert execute_panels.panel_players(throws, "2") == ["2", "1", "3"]
        assert tiles[0][3] == height and abs(tiles[0][2] - width / 2) <= 1
    if count == 5:
        assert tiles[0][1] == tiles[1][1] == 0
        assert tiles[2][1] == tiles[3][1] == tiles[4][1] == tiles[0][3]
        assert abs(tiles[0][3] - height * .6) <= 1


def test_live_insets_switch_independently_and_use_the_preview_clock():
    rows = [dict(steamid=s, tick=t, id=str(t), kind="smoke") for s, t in
            [("a", 356), ("b", 412), ("a", 524)]]
    cues = execute_panels._events(rows, {"start_tick": 100}, ["a", "b"], 600, 60, 64,
                                  {"356": (340, "one"), "524": (512, "two")}, False)
    first, second = cues["a"]
    assert first["time"] == "+4.00 s" and second["time"] == "+6.63 s"
    assert first["zoom"] == 225 and first["until"] == second["zoom"]
    assert second["until"] - second["zoom"] == 180
    assert "zoom" not in cues["b"][0]


def test_whole_teaching_movie_holds_zoom_then_plays_both_live_clocks(tmp_path, recordings, monkeypatch):
    cfg, plan, throws = _inputs(2, "3")
    cfg.overlay.execute_keyboard = True
    plan["tutorials"] = []
    for row, sid, tick, aim, end in zip(throws, ("0", "2"), (140, 155), (130, 125), (200, 180), strict=True):
        row.update(steamid=sid, id=sid, tick=tick, utility_name="跳台烟", utility_name_en="Stairs smoke",
                   instruction="双键 · 跳投", instruction_en="LMB + RMB · Jump throw",
                   motion=dict(start_tick=100, known=True, aligned_tick=aim, aim_tick=aim, release_tick=tick-5,
                               presses=[[104, 144, "WALK"]], mouse_presses=[
                                   [104, tick-5, "FIRE"], [104, tick-5, "RIGHTCLICK"]]))
        plan["tutorials"].append(dict(steamid=sid, throw_id=sid, start_tick=100, end_tick=end, hold_seconds=3))
    # The first view has no usable split audio. Only the second one should be heard.
    monkeypatch.setattr(execute_video, "_has_audio", lambda p, ff: p != recordings["0"][0])
    out = tmp_path / "team.mp4"
    tracks = {sid: KeyTrack.empty(100) for sid in ("0", "2", "3")}
    stages = execute_video.render(cfg, out, tmp_path, plan, throws[::-1], recordings, 100, tracks=tracks)
    assert [(s["kind"], s["frames"]) for s in stages] == [
        ("tutorial", 80), ("tutorial", 76), ("split", 20), ("entry", 16)]
    frames = _frames(out)
    assert len(frames) == 192
    # The native white pulse falls exactly on the first lineup frame.
    assert frames[5, 180, 320, 1] < 24 and frames[67, 180, 320, 1] < 24
    assert frames[6:66, 180, 320].min() > 230
    assert frames[85:145, 180, 320, 2].min() > 230
    assert frames[85:145, 180, 320, 0].max() < 24
    # Both players move as the independent insets keep the two different aim frames.
    grid = frames[156:176]
    assert grid[6, 180, (160, 480)].min() > 230
    assert grid[7, 180, 160, 1] < 24 and grid[7, 180, 480, 0] < 24
    assert grid[7, 100, 250].min() > 230 and grid[7, 100, 570, 0] < 24
    # A visible green button while holding. The live keyboard releases independently.
    def lit(image):
        r, g, b = image.astype(int).transpose(2, 0, 1)
        return ((g - r > 60) & (g > 130) & (b > 90)).sum()

    assert lit(frames[20, 240:340, 80:240]) > 40
    # Exclude the cyan smoke-release highlight around the outside of the tile.
    assert lit(grid[4, 245:335, 6:135]) > 40
    assert lit(grid[-1, 245:335, 6:135]) < 15
    assert frames[176:, 180, 320, :2].min() > 225 and frames[176:, 180, 320, 2].max() < 24
    pcm = np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(out),
                        "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]), dtype="<f4")
    for start in (6, 85):
        assert np.abs(pcm[(start+2)*2400:(start+58)*2400]).max() < .002
    for start, hz in ((158, 800), (178, 1000)):
        spectrum = abs(np.fft.rfft(pcm[start*2400:(start+10)*2400]))
        assert 2 * spectrum.argmax() == hz


@pytest.mark.parametrize("order", ["teach", "watch", "quick"])
def test_landing_camera_and_audio_follow_the_selected_order(tmp_path, recordings, order, capsys, monkeypatch):
    cfg, plan, throws = _inputs(2, "3")
    cfg.overlay.execute_keyboard = True
    plan.update(order=order, tutorials=[], landings=[])
    insets = []
    draw_inset = execute_panels._inset

    def inspect_inset(image, tile, detail):
        insets.append(np.asarray(detail))
        draw_inset(image, tile, detail)

    monkeypatch.setattr(execute_panels, "_inset", inspect_inset)
    for row, sid, tick in zip(throws, ("0", "2"), (140, 155), strict=True):
        row.update(steamid=sid, id="t" + sid, tick=tick, utility_name="跳台烟", utility_name_en="Stairs smoke",
                   instruction="左键", instruction_en="LMB",
                   motion=dict(known=True, start_tick=100, aim_tick=115, aligned_tick=115, release_tick=tick-5,
                               mouse_presses=[[100, tick-5, "FIRE"]]))
        plan["tutorials"].append(dict(steamid=sid, throw_id=row["id"], start_tick=100, end_tick=180,
                                      hold_seconds=3 if sid == "0" else 0))
        plan["landings"].append(dict(throw_id=row["id"], start_tick=160, end_tick=210))
    # The landing camera starts on its own clock, 30 ticks after its original recording.
    path, origin, fit, _ = recordings["4"]
    out = tmp_path / "combined.mp4"
    stages = execute_video.render(cfg, out, tmp_path, plan, throws, recordings, 100,
                                  landings={"t0": (path, origin + 30, fit, None)})
    live = [("split", 20), ("entry", 16)]
    lessons = [("tutorial", 76), ("landing", 10), ("tutorial", 16)]
    expected = {"quick": live, "teach": lessons + live, "watch": live + lessons}[order]
    assert [(s["kind"], s["frames"]) for s in stages] == expected
    frames = _frames(out)
    assert len(frames) == sum(count for _, count in expected)
    log = capsys.readouterr().out
    if order == "quick":
        assert not insets
        assert "Landing" not in log and "Lineup" not in log
        assert frames[6, 180, (160, 480)].min() > 230
        assert frames[7, 180, 160, 1] < 20
        return
    # The red 4:3 source is free of overlaid name fragments, even at the left edge.
    assert insets and all(pixels[:, :, 1:].max() < 24 for pixels in insets)
    assert "incomplete landing 2" in log
    landing, = (s for s in stages if s["kind"] == "landing")
    assert landing["throw_id"] == "t0" and landing["player"] == throws[0]["player"]
    start = 76 if order == "teach" else 112
    assert frames[start, 180, 320].min() > 225
    assert frames[start + 1, 180, 320, (0, 2)].min() > 225
    assert frames[start + 1, 180, 320, 1] < 24
    assert frames[start + 10, 180, 320, 0] < 24
    pcm = np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(out),
                        "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]), dtype="<f4")
    spectrum = abs(np.fft.rfft(pcm[start*2400:(start+10)*2400]))
    assert 2 * spectrum.argmax() == 1200


def test_aim_context_excludes_the_crosshair_and_keeps_an_ordinary_lineup_at_2_5x():
    preview = np.full((270, 480, 3), [72, 127, 189], dtype=np.uint8)
    preview[131:139, 239:241] = (2, 245, 0)
    preview[134:136, 236:244] = (2, 245, 0)
    preview[173:, :] = (198, 171, 140)  # wall just beyond the usual 2.5× inset
    size = 960, 540
    default = utility_video.zoom_area(size)
    cw, ch, zw, zh = execute_render_zoom._area(preview, size, default)
    assert 1 < zw / cw < 2.5 and 1 < zh / ch < 2.5
    assert ch / 4 > 173 - 135 + 5
    preview[:, 258:] = (191, 170, 139)
    assert execute_render_zoom._area(preview, size, default) == default


@pytest.mark.parametrize("en", [True, False])
def test_shared_timing_groups_one_output_frame_without_losing_actual_offsets(monkeypatch, en):
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (960, 540))
    timeline = {6: [dict(number="01", time="+0.30 s", kind="flash"),
                    dict(number="02", time="+0.31 s", kind="fire")],
                8: [dict(number="03", time="+0.40 s", kind="flash")]}
    labels = []
    monkeypatch.setattr(execute_panels, "_text", lambda d, p, value, *args: labels.append(value))
    execute_panels._sequence(ImageDraw.Draw(image), (0, 0, 960, 540), timeline, 6, en)
    assert labels == [("Last" if en else "已投") + "  01·02   +0.30–0.31 s",
                      ("Next" if en else "下一投") + "  03   +0.40 s"]
    _, top, _, bottom = image.getbbox()
    assert 540 * .61 < top < bottom < 540 * .75
