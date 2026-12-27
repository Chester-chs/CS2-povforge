from itertools import product

import pytest
from PIL import Image

from povforge.key_bindings import DEFAULT_BINDINGS
from povforge.overlay.keyboard import KeyboardRenderer
from povforge.overlay.utility_keys import UtilityKeyboardRenderer


@pytest.mark.parametrize("scale", [.25, 720 / 1080, 1, 2])
def test_mouse_is_beside_the_same_seven_keys(scale):
    bindings = dict(DEFAULT_BINDINGS, FORWARD="ENTER", LEFT="Q", DUCK="SHIFT", WALK="CTRL")
    regular = KeyboardRenderer(scale=scale, bindings=bindings)
    utility = UtilityKeyboardRenderer(scale=scale, bindings=bindings)
    keycaps = regular.keyboard
    w, h = keycaps.size
    assert utility.size == regular.size and utility.size[1] == h
    assert set(utility.FIELDS) == set(keycaps.FIELDS) | {"FIRE", "RIGHTCLICK"}
    for fire, right in product((False, True), repeat=2):
        keys = dict(FORWARD=True, DUCK=True, WALK=True, FIRE=fire, RIGHTCLICK=right)
        frame = utility.image(keys)
        assert frame.mode == "RGBA"
        assert frame.tobytes() == regular.render(keys)
        assert frame.crop((0, 0, w, h)).tobytes() == keycaps.render(keys)
        gap, top, end, bottom = frame.crop((w, 0, frame.width, h)).getbbox()
        assert gap > 0 and top == 0 and end == frame.width - w and bottom == h
        assert h / 2 < end - gap < h * .7


@pytest.mark.parametrize("scale", [.25, 720 / 1080, 1, 2])
def test_left_and_right_click_light_independently_and_together(scale):
    kb = UtilityKeyboardRenderer(scale)
    w, h = kb.size
    kw = kb.keyboard.size[0]
    gap = kb.image({}).crop((kw, 0, w, h)).getbbox()[0]
    box = (kw + gap, 0, w, h)
    idle, left, right, both = (kb.image(keys).crop(box) for keys in (
        {}, {"FIRE": True}, {"RIGHTCLICK": True}, {"FIRE": True, "RIGHTCLICK": True}))
    assert left.tobytes() == right.transpose(Image.Transpose.FLIP_LEFT_RIGHT).tobytes()
    half = idle.width // 2
    for button, other, x in ((left, right, 0), (right, left, half)):
        side = (x, 0, x + half, h)
        assert button.crop(side).tobytes() == both.crop(side).tobytes()
        assert other.crop(side).tobytes() == idle.crop(side).tobytes()
        center = (x + half // 2, h // 4)
        assert button.getpixel(center)[1] > idle.getpixel(center)[1] + 120
    # Neither the scroll wheel nor the palm rest should flash with the buttons.
    assert both.getpixel((half, h // 4)) == idle.getpixel((half, h // 4))
    palm = (0, h // 2, idle.width, h)
    assert both.crop(palm).tobytes() == idle.crop(palm).tobytes()


def test_click_release_does_not_stick_and_unrelated_input_is_ignored():
    kb = UtilityKeyboardRenderer()
    idle = kb.render({})
    assert len(idle) == kb.size[0] * kb.size[1] * 4
    assert kb.render({"USE": True, "RELOAD": True}) is idle
    assert kb.render({"WALK": True}) != idle
    down = kb.render({"FIRE": True, "RIGHTCLICK": True})
    assert down != idle
    assert kb.render({"FIRE": False, "RIGHTCLICK": False}) == idle
    assert kb.render({"FIRE": True, "RIGHTCLICK": True, "JUMP": True}) != down
