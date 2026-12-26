"""Validated appearance settings for speech captions on a 1080-high ASS canvas."""
from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
import re
import unicodedata

from PIL import ImageFont

from ..overlay import font


_FONTS = {
    "Microsoft YaHei": "msyhbd.ttc",
    "SimHei": "simhei.ttf",
    "SimSun": "simsun.ttc",
    "DengXian": "Dengb.ttf",
    "KaiTi": "simkai.ttf",
    "FangSong": "simfang.ttf",
    "Arial": "arialbd.ttf",
    "Segoe UI": "segoeuib.ttf",
}


def normalize_style(raw=None) -> dict:
    """Reject arbitrary ASS fields, filenames, overrides and ambiguous JSON values."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or raw.keys() - {"font", "size", "color"}:
        raise ValueError("解说字幕样式无效。 Invalid commentary subtitle style.")
    family = raw.get("font", "Microsoft YaHei")
    size = raw.get("size", 52)
    color = raw.get("color", "#FFFFFF")
    if not isinstance(family, str) or family not in _FONTS:
        raise ValueError("请选择列表中的解说字幕字体。 Unsupported commentary subtitle font.")
    if type(size) is not int or not 28 <= size <= 80:
        raise ValueError("解说字幕字号须为 28 到 80 的整数。 Subtitle size must be an integer from 28 to 80.")
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("解说字幕颜色格式应为 #RRGGBB。 Expected a #RRGGBB subtitle color.")
    return {"font": family, "size": size, "color": color.upper()}


def ass_colors(color: str) -> tuple[str, str]:
    """ASS uses alpha-blue-green-red. Give dark text a light outline."""
    rgb = bytes.fromhex(color[1:])
    primary = "&H00" + rgb[::-1].hex().upper()
    luminance = sum(weight * (channel / 255) ** 2.2
                    for weight, channel in zip((.2126, .7152, .0722), rgb))
    return primary, "&H00FFFFFF" if luminance < .2 else "&H24101218"


@lru_cache(maxsize=len(_FONTS))
def _face(family: str):
    # Measure once at high resolution to avoid rounding errors at small sizes.
    if os.name == "nt":
        path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / _FONTS[family]
        try:
            return ImageFont.truetype(str(path), 256)
        except OSError:
            pass
    return font(256, cjk=True)


def fit_scale(text: str, family: str, size: int, width: float) -> int:
    """Keep a single line at the requested size if it fits, preserving glyph proportions."""
    face = _face(family)
    # libass sizes the whole line height, whereas Pillow takes the em size.
    height = sum(face.getmetrics())
    wide = 0
    if family in ("Arial", "Segoe UI") or os.name != "nt":
        # A missing glyph in a Latin face can be much narrower than the fallback Han glyph.
        narrow = "".join(c for c in text if unicodedata.east_asian_width(c) not in "WF")
        wide = len(text) - len(narrow)
        text = narrow
    natural = size * (face.getlength(text) / height + wide)
    return max(1, min(100, int(width * 100 / max(1, natural))))
