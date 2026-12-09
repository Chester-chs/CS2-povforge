"""Make the Chinese interface font: Noto Sans SC at weights 500 and 700, cut down to the
6763 hanzi and the symbols of GB2312 plus every CJK character the page uses, as WOFF2.

Microsoft YaHei, which Windows uses for Chinese, has no medium weight, so the page could
not make Chinese text a little bolder without blurring it. This font has one.

Source: NotoSansSC[wght].ttf from https://github.com/google/fonts/tree/main/ofl/notosanssc
(SIL Open Font License 1.1; its reserved font name is "Source", which these files do not use).
Needs fontTools and brotli, for building only:  python -m pip install fonttools brotli

    python packaging/subset_font.py NotoSansSC[wght].ttf povforge/gui/static/vendor
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

STATIC = Path(__file__).resolve().parents[1] / "povforge" / "gui" / "static"
WEIGHTS = {500: "Medium", 700: "Bold"}
# The blocks this font draws; look.css gives the same list as its unicode-range, so Latin
# text, digits and Western punctuation stay with Segoe UI.
BLOCKS = ((0x2E80, 0x2FDF), (0x3000, 0x30FF), (0x3100, 0x312F), (0x3190, 0x31FF), (0x3200, 0x33FF),
          (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF), (0xFE10, 0xFE1F), (0xFE30, 0xFE4F),
          (0xFF00, 0xFFEF))


def in_blocks(ch: str) -> bool:
    return any(a <= ord(ch) <= b for a, b in BLOCKS)


def gb2312() -> set[str]:
    """Every character GB2312 encodes: its symbols, kana and the 6763 hanzi."""
    chars = set()
    for first in range(0xA1, 0xF8):
        for second in range(0xA1, 0xFF):
            try:
                chars.add(bytes((first, second)).decode("gb2312"))
            except UnicodeDecodeError:
                pass
    return chars


def page_characters() -> set[str]:
    """The CJK characters written in the page's own files."""
    chars = set()
    for f in STATIC.glob("*"):
        if f.suffix in (".js", ".html", ".css"):
            chars.update(re.findall(r"[^\x00-\x7f]", f.read_text(encoding="utf-8")))
    return chars


def main(source: Path, out: Path) -> None:
    wanted = sorted(ch for ch in gb2312() | page_characters() if in_blocks(ch))
    out.mkdir(parents=True, exist_ok=True)
    for weight, style in WEIGHTS.items():
        font = instancer.instantiateVariableFont(TTFont(source), {"wght": weight})
        options = subset.Options()
        options.flavor = "woff2"
        options.layout_features = ["*"]
        options.name_IDs = ["*"]
        options.name_languages = ["*"]
        cutter = subset.Subsetter(options)
        cutter.populate(unicodes=[ord(ch) for ch in wanted])
        cutter.subset(font)
        target = out / f"NotoSansSC-{style}.subset.woff2"
        subset.save_font(font, str(target), options)
        cmap = TTFont(target).getBestCmap()
        missing = [ch for ch in page_characters() if in_blocks(ch) and ord(ch) not in cmap]
        print(f"{target.name}: {len(cmap)} characters, {target.stat().st_size} bytes,"
              f" page characters missing: {''.join(missing) or 'none'}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
