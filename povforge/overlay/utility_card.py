"""Only the utility name and technique, to the left of the action."""
from __future__ import annotations

from PIL import Image, ImageDraw

from . import font

# Draw just the two small graphics at twice their 1080p size, not the entire frame.
_ACCENTS = {"smoke": "#81ECF7", "flash": "#FFE178", "fire": "#FFB66E", "he": "#FF9587"}
_INK = "#0A1824"


def _line(value, size):
    text = " ".join(str(value or "")[:96].split())
    cjk = not text.isascii()
    face = font(size, cjk)
    # A long combination of custom bindings must stay on the second line.
    width = face.getlength(text)
    if width > 864:
        face = font(int(size * 864 / width), cjk)
    return text, face


def _caption(name, instruction, accent):
    title, how = _line(name, 84), _line(instruction, 62)
    head = max(400, round(title[1].getlength(title[0])) + 110)
    body = max(head - 30, round(how[1].getlength(how[0])) + 108)
    image = Image.new("RGBA", (max(head + 24, body), 242))
    draw = ImageDraw.Draw(image)
    draw.polygon([(0, 0), (head, 0), (head - 30, 134), (0, 134)], fill=accent)
    draw.polygon([(head + 12, 0), (head + 23, 0), (head - 7, 134), (head - 18, 134)], fill=accent)
    draw.polygon([(0, 134), (body, 134), (body - 24, 241), (0, 241)], fill=(9, 19, 30, 230))
    draw.rectangle((0, 134, 9, 241), fill=accent)
    for (text, face), y, color in ((title, 67, _INK), (how, 187, "white")):
        left, top, _, bottom = face.getbbox(text)
        draw.text((42 - left, y - (top + bottom) / 2), text, font=face, fill=color,
                  stroke_width=int(text.isascii()))
    return image


def render_card(size: tuple[int, int], row: dict, *, english=False, game=None, fit="pad") -> Image.Image:
    """Return a transparent, full-frame layer with only the throw name and method."""
    w, h = size
    width, height = w, h
    if (fit == "pad" and isinstance(game, (tuple, list)) and len(game) == 2
            and all(type(n) is int and 2 <= n <= 8192 for n in game)):
        gw, gh = game
        width, height = min(w, h * gw / gh), min(h, w * gh / gw)
    # Keep clear of the native radar and place label above, and the keys below.
    scale = min(height / 2160, width / 2700)
    left = round((w - width) / 2 + 96 * scale)
    top = round((h - height) / 2 + height * .355)

    suffix = "_en" if english else ""
    accent = _ACCENTS.get(row.get("kind"), _ACCENTS["smoke"])
    card = _caption(row["utility_name" + suffix], row["instruction" + suffix], accent)
    layer = Image.new("RGBA", size)
    dims = tuple(max(1, round(n * scale)) for n in card.size)
    layer.paste(card.resize(dims, Image.Resampling.LANCZOS), (left, top))
    return layer
