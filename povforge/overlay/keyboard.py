"""Compact movement keycaps for demo overlays, sized for 1080p."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from PIL import Image, ImageDraw

from ..key_bindings import normalize_bindings
from . import font

_SS = 4  # Supersample each keycap just once in each of its two states.


@dataclass
class KeyboardStyle:
    unit: int = 46
    radius: int = 9
    off_fill: tuple = (19, 25, 35, 210)
    off_border: tuple = (179, 195, 212, 150)
    off_text: tuple = (245, 249, 255, 255)
    on_fill: tuple = (108, 244, 183, 250)
    on_border: tuple = (212, 255, 235, 255)
    on_text: tuple = (9, 38, 31, 255)


class KeyboardRenderer:
    FIELDS = ["FORWARD", "LEFT", "BACK", "RIGHT", "DUCK", "JUMP"]

    def __init__(self, scale: float = 1.0, style: KeyboardStyle | None = None,
                 bindings: dict[str, str] | None = None):
        self.st = style or KeyboardStyle()
        self.bindings = normalize_bindings(bindings)
        u = self.u = max(14, round(self.st.unit * scale))
        gap = max(2, round(u * 0.11))
        bar = round(u * 0.76)
        # Allow a long binding (e.g. ENTER on forward) to widen the columns
        # equally so the forward key still sits directly above back.
        fonts = {k: font(round(u * _SS * (0.51 if len(v) == 1 else 0.32)))
                 for k, v in self.bindings.items()}
        need = {k: ceil(fonts[k].getlength(v) / _SS + u * 0.34)
                for k, v in self.bindings.items()}
        key = max(u, *(need[k] for k in self.FIELDS[:4]),
                  ceil((need["DUCK"] + need["JUMP"] - gap) / 3))
        width = 3 * key + 2 * gap
        duck = min(width - gap - need["JUMP"], max(need["DUCK"], round((width - gap) * 0.42)))
        step, row = key + gap, u + gap
        self.size = (width, 2 * row + bar)
        boxes = {
            "FORWARD": (step, 0, key, u),
            "LEFT": (0, row, key, u),
            "BACK": (step, row, key, u),
            "RIGHT": (2 * step, row, key, u),
            "DUCK": (0, 2 * row, duck, bar),
            "JUMP": (duck + gap, 2 * row, width - duck - gap, bar),
        }
        self._caps = []
        for field in self.FIELDS:
            x, y, w, h = boxes[field]
            faces = tuple(self._cap(w, h, self.bindings[field], fonts[field], on) for on in (False, True))
            self._caps.append(((x, y), faces))
        self._cache: dict[tuple, bytes] = {}

    def _cap(self, width, height, label, face, on):
        st = self.st
        w, h, u = width * _SS, height * _SS, self.u * _SS
        im = Image.new("RGBA", (w, h))
        d = ImageDraw.Draw(im)
        radius = max(_SS, round(st.radius * u / st.unit))
        edge = max(2, round(u / 46))
        depth = max(2, round(u * 0.075))
        # A dark lower lip stays anchored as the key face presses down.
        top = depth // 2 if on else 0
        bottom = h - depth + top - 1
        fill = st.on_fill if on else st.off_fill
        border = st.on_border if on else st.off_border
        text = st.on_text if on else st.off_text
        lip = tuple(c // 2 for c in fill[:3]) + fill[3:]
        d.rounded_rectangle((0, top, w - 1, h - 1), radius, fill=lip)
        d.rounded_rectangle((edge, top + edge, w - 1 - edge, bottom), radius - edge,
                            fill=fill, outline=border, width=edge)

        # Center capitals by their ink height, preserving punctuation baselines.
        _, y0, _, y1 = face.getbbox("H", anchor="mm")
        center = (w / 2, (top + edge + bottom + 1 - y0 - y1) / 2)
        stroke = max(1, round(face.size / 32)) if label.isalnum() else 0  # keep '=' strokes separate
        d.text(center, label, font=face, fill=text, stroke_width=stroke, anchor="mm")
        return im.resize((width, height), Image.Resampling.LANCZOS)

    def render(self, keys: dict[str, bool]) -> bytes:
        state = tuple(bool(keys.get(f)) for f in self.FIELDS)
        hit = self._cache.get(state)
        if hit is not None:
            return hit
        im = Image.new("RGBA", self.size)
        for on, (xy, faces) in zip(state, self._caps):
            im.paste(faces[on], xy)
        data = im.tobytes()
        self._cache[state] = data
        return data

    def image(self, keys: dict[str, bool]) -> Image.Image:
        return Image.frombytes("RGBA", self.size, self.render(keys))
