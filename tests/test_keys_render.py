"""Check the actual RGBA key layer independently of the video encoder."""

from itertools import product

import pytest
from PIL import ImageChops, ImageStat

from povforge.key_bindings import DEFAULT_BINDINGS
from povforge.overlay.keyboard import KeyboardRenderer, KeyboardStyle


def changed_box(renderer, action):
    idle = renderer.image({})
    active = renderer.image({action: True})
    return ImageChops.difference(idle, active).convert("RGB").getbbox()


def test_seven_keys_and_two_mouse_buttons_affect_the_layer_independently():
    kb = KeyboardRenderer()
    assert set(kb.FIELDS) == {"FORWARD", "LEFT", "BACK", "RIGHT", "DUCK", "JUMP", "WALK", "FIRE", "RIGHTCLICK"}
    assert kb.bindings == dict(FORWARD="W", LEFT="A", BACK="S", RIGHT="D", JUMP="SPACE", DUCK="CTRL", WALK="SHIFT")
    frames = set()
    for pressed in product((False, True), repeat=9):
        keys = dict(zip(kb.FIELDS, pressed))
        rendered = kb.render(keys)
        assert kb.render(dict(keys, USE=True, RELOAD=True)) is rendered
        frames.add(rendered)
    assert len(frames) == 512


@pytest.mark.parametrize("scale", [0.5, 720 / 1080, 1, 1440 / 1080, 2])
def test_movement_and_bottom_row_positions(scale):
    kb = KeyboardRenderer(scale)
    idle = kb.image({})
    assert idle.mode == "RGBA"
    assert idle.getpixel((0, 0))[3] == idle.getpixel((idle.width - 1, 0))[3] == 0
    boxes = {action: changed_box(kb, action) for action in kb.FIELDS}
    w, a, s, d, ctrl, space = (boxes[k] for k in ("FORWARD", "LEFT", "BACK", "RIGHT", "DUCK", "JUMP"))
    assert w[0] == s[0] and w[2] == s[2] and w[0] + w[2] == kb.keyboard.size[0]
    shift = boxes["WALK"]
    assert shift[0] == a[0] and shift[2] == a[2] and shift[2] < w[0]
    assert shift[1] == w[1] and shift[3] == w[3] < a[1]
    assert d[2] < boxes["FIRE"][0] < boxes["FIRE"][2] <= boxes["RIGHTCLICK"][0] < idle.width
    assert w[3] < a[1] == s[1] == d[1] and a[3] < ctrl[1] == space[1]
    assert a[2] < s[0] < s[2] < d[0] and ctrl[2] < space[0]
    assert a[0] == ctrl[0] and d[2] == space[2]
    for action, box in boxes.items():
        before = idle.crop(box).convert("L")
        after = kb.image({action: True}).crop(box).convert("L")
        assert ImageStat.Stat(after).mean[0] > ImageStat.Stat(before).mean[0]


def test_swapping_shift_and_ctrl_preserves_the_two_actions():
    kb = KeyboardRenderer(bindings={**DEFAULT_BINDINGS, "DUCK": "shift", "WALK": "ctrl"})
    assert kb.bindings["DUCK"] == "SHIFT"
    assert kb.bindings["WALK"] == "CTRL"
    assert kb.render({"WALK": True}) != kb.render({})
    assert kb.render({"WALK": True}) != kb.render({"DUCK": True})
    assert kb.render({"DUCK": True}) != kb.render({})
    assert kb.render({}) != KeyboardRenderer().render({})
    assert changed_box(kb, "DUCK")[1] > changed_box(kb, "LEFT")[3]
    assert changed_box(kb, "WALK")[3] < changed_box(kb, "LEFT")[1]


@pytest.mark.parametrize("scale", [0.5, 1, 2])
def test_long_custom_labels_fit_with_padding(scale):
    bindings = dict(FORWARD="ENTER", LEFT="SHIFT", BACK="DOWN", RIGHT="SPACE", DUCK="RIGHT", JUMP="CTRL")
    style = KeyboardStyle(off_fill=(0, 0, 0, 255), off_border=(0, 0, 0, 255))
    kb = KeyboardRenderer(scale, style, bindings)
    labels = kb.image({}).convert("L").point(lambda v: 255 if v > 100 else 0)
    for action in kb.bindings:  # The mouse has no labels.
        label = labels.crop(changed_box(kb, action))
        left, top, right, bottom = label.getbbox()
        assert min(left, top, label.width - right, label.height - bottom) >= 2
