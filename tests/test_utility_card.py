import pytest
from PIL import ImageDraw

from povforge.overlay.utility_card import render_card
from povforge.utility_video import zoom_area


_ROW = {
    "kind": "smoke", "utility_name": "警家烟", "instruction": "按 W 走一步跳投",
    "utility_name_en": "CT smoke", "instruction_en": "One step (W) + jump throw",
    "player": "Player", "round": 7, "origin": [2, 3, 4], "spawn": [5, 6, 7],
    "motion": {"stand_label": "香蕉道", "stand": [8, 9, 10]},
}


@pytest.mark.parametrize("english", [False, True])
@pytest.mark.parametrize("mouse", ["双键", "左键"])
def test_only_two_lines_in_the_selected_language(monkeypatch, english, mouse):
    lines = []
    original = ImageDraw.ImageDraw.text

    def record(draw, xy, text, **kwargs):
        lines.append(text)
        return original(draw, xy, text, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", record)
    row = dict(_ROW, instruction=mouse + " · 按 W 走一步跳投", instruction_en="RMB · SHIFT + RIGHT + Crouch +\nJump throw")
    render_card((1280, 720), row, english=english)
    assert lines == (["CT smoke", "RMB · SHIFT + RIGHT + Crouch + Jump throw"] if english
                     else ["警家烟", mouse + " · 按 W 走一步跳投"])


@pytest.mark.parametrize("size,game,fit,active", [
    ((1920, 1080), None, "pad", (0, 0, 1920, 1080)),
    ((1920, 1080), [1280, 960], "pad", (240, 0, 1440, 1080)),
    ((1280, 720), (1280, 960), "stretch", (0, 0, 1280, 720)),
    ((1440, 1080), (1920, 1080), "pad", (0, 135, 1440, 810)),
    ((640, 360), (0, 0), "pad", (0, 0, 640, 360)),
])
def test_caption_clears_radar_crosshair_and_keys(size, game, fit, active):
    row = dict(_ROW, instruction_en="SHIFT + RIGHT + Crouch + Jump throw")
    layer = render_card(size, row, english=True, game=game, fit=fit)
    assert layer.size == size and layer.mode == "RGBA"
    x, y, width, height = active
    left, top, right, bottom = layer.getbbox()
    assert x < left < x + width * .06
    assert right < x + width * .41
    assert y + height * .34 < top < bottom < y + height * .7


@pytest.mark.parametrize("size", [(1920, 1080), (640, 360), (1280, 960)])
def test_centre_is_reserved_for_actual_enlarged_game_pixels(size):
    layer = render_card(size, _ROW)
    cx, cy = size[0] // 2, size[1] // 2
    cw, ch, width, height = zoom_area(size)
    assert width / cw == height / ch == 2.5
    assert not layer.crop((cx - width // 2, cy - height // 2, cx + width // 2, cy + height // 2)).getbbox()
