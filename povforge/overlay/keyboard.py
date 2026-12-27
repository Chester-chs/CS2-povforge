"""Movement keycaps and a split mouse for demo overlays, sized for 1080p."""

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


class KeycapsRenderer:
    FIELDS = ["FORWARD", "LEFT", "BACK", "RIGHT", "DUCK", "JUMP", "WALK"]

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
        # Fit Shift in the spare slot above A, without widening the HUD or moving the mouse.
        label = self.bindings["WALK"]
        face = fonts["WALK"]
        available = (key - max(4, round(u * .18))) * _SS
        if face.getlength(label) > available:
            fonts["WALK"] = font(max(1, int(face.size * available / face.getlength(label))))
        width = 3 * key + 2 * gap
        duck = min(width - gap - need["JUMP"], max(need["DUCK"], round((width - gap) * 0.42)))
        step, row = key + gap, u + gap
        self.size = (width, 2 * row + bar)
        boxes = {
            "WALK": (0, 0, key, u),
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
        face = im.resize((width, height), Image.Resampling.LANCZOS)
        # Resampling a rounded key can leave faint, coloured pixels at the corners.
        for x in (0, width - 1):
            for y in (0, height - 1):
                face.putpixel((x, y), (0, 0, 0, 0))
        return face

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


def _mouse_half(width: int, height: int, unit: int, style: KeyboardStyle, on: bool) -> Image.Image:
    """Draw one half, including half of the wheel. The opposite half is mirrored."""
    ss = _SS
    w, h, u = width * ss, height * ss, unit * ss
    mid = w // 2
    radius = round(w * .46)
    edge, depth = max(2, round(u / 46)), max(2, round(u * .075))
    lip = tuple(c // 2 for c in style.off_fill[:3]) + style.off_fill[3:]
    mouse = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(mouse)
    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=lip)
    draw.rounded_rectangle((edge, edge, w - edge - 1, h - depth - 1), radius - edge,
                           fill=style.off_fill, outline=style.off_border, width=edge)

    # The top follows the shell's contour. Only the button face travels down.
    # Leave room for the Lanczos filter so small buttons never tint the palm.
    seam = min(round(h * .48), (height // 2 - 3) * ss)
    top = depth // 2 if on else 0
    bottom = seam - depth + top
    fill = style.on_fill if on else style.off_fill
    border = style.on_border if on else style.off_border
    button = Image.new("RGBA", (w, seam))
    cap = ImageDraw.Draw(button)
    cap.rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=lip)
    cap.rounded_rectangle((edge, edge + top, w - edge - 1, h - 1), radius - edge,
                          fill=fill, outline=border, width=edge)
    cap.rectangle((mid - edge, 0, mid, seam), fill=lip)
    cap.rectangle((mid - 2 * edge, edge + top, mid - edge - 1, bottom), fill=border)
    cap.rectangle((edge, bottom - edge, mid - edge - 1, bottom), fill=border)
    cap.rectangle((edge, bottom + 1, mid, seam), fill=lip)
    mouse.paste(button, (0, 0))
    draw.rectangle((edge, seam, mid, seam + edge - 1), fill=style.off_border)

    # A recessed scroll wheel remains visible even when both buttons light up.
    r, cy = round(w * .085), round(h * .23)
    draw.rounded_rectangle((mid - r - 2 * edge, cy - 2 * r - 2 * edge,
                            mid + r + 2 * edge, cy + 2 * r + 2 * edge), r + 2 * edge, fill=lip)
    draw.rounded_rectangle((mid - r, cy - 2 * r, mid + r, cy + 2 * r), r,
                           fill=(89, 104, 121, 255), outline=style.off_border, width=edge)
    for y in (cy - r, cy, cy + r):
        draw.line((mid - r // 2, y, mid, y), fill=style.off_text, width=edge)
    return mouse.crop((0, 0, mid, h)).resize((width // 2, height), Image.Resampling.LANCZOS)


class KeyboardRenderer:
    """Seven configurable keys and a mouse, driven by actions in the POV's demo track."""

    FIELDS = [*KeycapsRenderer.FIELDS, "FIRE", "RIGHTCLICK"]

    def __init__(self, scale: float = 1.0, style: KeyboardStyle | None = None,
                 bindings: dict[str, str] | None = None):
        self.keyboard = KeycapsRenderer(scale=scale, style=style, bindings=bindings)
        self.bindings = self.keyboard.bindings
        self.st, self.u = self.keyboard.st, self.keyboard.u
        width, height = self.keyboard.size
        gap = max(3, round(self.keyboard.u * .22))
        mouse_width = 2 * round(height * .30)
        self.size = (width + gap + mouse_width, height)
        self._left = tuple(_mouse_half(mouse_width, height, self.keyboard.u, self.keyboard.st, on)
                           for on in (False, True))
        self._right = tuple(face.transpose(Image.Transpose.FLIP_LEFT_RIGHT) for face in self._left)
        self._state = None
        self._frame = b""

    def render(self, keys: dict[str, bool]) -> bytes:
        # Cache the keycaps separately and keep only the latest combined frame.
        state = tuple(bool(keys.get(field)) for field in self.FIELDS)
        if state != self._state:
            image = Image.new("RGBA", self.size)
            image.paste(self.keyboard.image(keys), (0, 0))
            left, right = self._left[state[-2]], self._right[state[-1]]
            image.paste(left, (image.width - 2 * left.width, 0))
            image.paste(right, (image.width - right.width, 0))
            self._frame = image.tobytes()
            self._state = state
        return self._frame

    def image(self, keys: dict[str, bool]) -> Image.Image:
        return Image.frombytes("RGBA", self.size, self.render(keys))
