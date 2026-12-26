"""Speech captions may change appearance without changing lyric rendering or cue timing."""
import re
import shutil
import subprocess

import numpy as np
import pytest

from povforge import lyrics
from povforge.commentary.style import normalize_style


def test_default_and_partial_styles_are_independent():
    expected = {"font": "Microsoft YaHei", "size": 52, "color": "#FFFFFF"}
    raw = {"color": "#a6d1FF"}
    assert normalize_style(raw) == {**expected, "color": "#A6D1FF"}
    assert raw == {"color": "#a6d1FF"}
    normalize_style()["size"] = 80
    assert normalize_style() == normalize_style({}) == expected


@pytest.mark.parametrize("raw", [
    "", 0, [], False, {"extra": 1}, {"size": 27}, {"size": 81}, {"size": True},
    {"size": 52.0}, {"size": "52"}, {"size": None}, {"font": []}, {"font": "Unknown"},
    {"font": "SimHei\nDialogue: "}, {"font": r"Arial{\pos(0,0)}"}, {"font": "C:/simhei.ttf"},
    {"color": {}}, {"color": "#000"}, {"color": "FFFFFF"}, {"color": "#１２３４５６"},
    {"color": "#zzzzzz"}, {"color": "#FF0080\n"}, {"color": "#FFFFFF00"},
])
def test_malformed_or_unsafe_styles_are_rejected(raw, tmp_path):
    with pytest.raises(ValueError, match="字幕"):
        lyrics.ass_filter([], tmp_path, (1920, 1080), spoken=True, style=raw)
    assert not (tmp_path / "commentary.ass").exists()


def _render(folder, text, style=None, size=(1920, 1080)):
    lines = [lyrics.Line(.25, 1.5, lyrics.Cue(250, text))]
    vf = lyrics.ass_filter(lines, folder, size, spoken=True, style=style)
    return vf, (folder / "commentary.ass").read_text(encoding="utf-8")


@pytest.mark.parametrize("family", [
    "Microsoft YaHei", "SimHei", "SimSun", "DengXian", "KaiTi", "FangSong", "Arial", "Segoe UI",
])
def test_ass_font_color_and_long_text_fit(tmp_path, family):
    style = {"font": family, "size": 80, "color": "#1b2450"}
    _, data = _render(tmp_path, "中" * 20, style, (608, 1080))
    assert f"Style: Lyric,{family},80,&H0050241B,&H0050241B,&H00FFFFFF," in data
    assert "Dialogue: 0,0:00:00.25,0:00:01.50," in data
    assert r"\pos(304,846)\fs80" in data
    sx, sy = re.search(r"\\fscx(\d+)\\fscy(\d+)", data).groups()
    assert 0 < int(sx) < 100 and sx == sy
    _, short = _render(tmp_path, "NiKo 补枪", {**style, "size": 28})
    assert r"\fs28\fscx100\fscy100" in short


def test_default_appearance_and_injected_overrides(tmp_path):
    text = r"开枪{\pos(0,0)}\N" + "\r\nDialogue: 1,2,3"
    _, original = _render(tmp_path, text)
    assert original == _render(tmp_path, text, normalize_style())[1]
    assert "Microsoft YaHei,52,&H00FFFFFF,&H00FFFFFF,&H24101218," in original
    assert r"\bord3.3\shad1.5" in original and r"\pos(960,846)\fs52" in original
    assert original.count("\nDialogue:") == 1
    assert r"\pos(0,0)" not in original and r"\N" not in original


def test_spoken_settings_never_change_lyrics(tmp_path):
    lines = [lyrics.Line(0, 1, lyrics.Cue(0, "Original", "译文"))]
    lyrics.ass_filter(lines, tmp_path, (1280, 720))
    original = (tmp_path / "lyrics.ass").read_bytes()
    style = {"font": "KaiTi", "size": 80, "color": "#DD3333"}
    lyrics.ass_filter(lines, tmp_path, (1280, 720), spoken=True, style=style)
    lyrics.ass_filter(lines, tmp_path, (1280, 720), style=style)
    assert original == (tmp_path / "lyrics.ass").read_bytes()
    assert b"Microsoft YaHei,38," in original and b"\\fs40" in original and b"\\fs34" in original


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_rendered_color_size_and_safe_margins(tmp_path):
    if " ass " not in subprocess.check_output(["ffmpeg", "-hide_banner", "-filters"], text=True):
        pytest.skip("FFmpeg built without libass")

    def bounds(size):
        style = {"font": "SimHei", "size": size, "color": "#FF8040"}
        vf, _ = _render(tmp_path, "NiKo 反清中路", style, (960, 540))
        data = subprocess.check_output([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=960x540:r=2:d=1",
            "-vf", vf + ",select=eq(n\\,1)", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ])
        frame = np.frombuffer(data, dtype=np.uint8).reshape(540, 960, 3)
        y, x = np.where(frame[:, :, 0] > 100)
        assert 380 < y.min() < y.max() < 470 and 40 < x.min() < x.max() < 920
        if size == 80:
            assert np.any((np.abs(frame.astype(int) - [255, 128, 64]) < 15).all(axis=2))
        return np.ptp(y)

    assert bounds(80) > 2 * bounds(28)
