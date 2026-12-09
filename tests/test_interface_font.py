"""The Chinese interface font: Noto Sans SC at weights 500 and 700, bundled as WOFF2 subsets
made by packaging/subset_font.py. Without fontTools (as on CI) the glyph check is skipped."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "povforge" / "gui" / "static"
FILES = ("NotoSansSC-Medium.subset.woff2", "NotoSansSC-Bold.subset.woff2")


def blocks_of_the_script():
    text = (ROOT / "packaging" / "subset_font.py").read_text(encoding="utf-8")
    body = text.split("BLOCKS = (", 1)[1].split("\n\n", 1)[0]
    return [(int(a, 16), int(b, 16)) for a, b in re.findall(r"\(0x([0-9A-F]+), 0x([0-9A-F]+)\)", body)]


def page_characters(blocks):
    chars = set()
    for f in STATIC.glob("*"):
        if f.suffix in (".js", ".html", ".css"):
            chars.update(ch for ch in f.read_text(encoding="utf-8") if any(a <= ord(ch) <= b for a, b in blocks))
    return chars


def test_the_font_and_its_licence_are_bundled_and_used():
    for name in FILES:
        data = (STATIC / "vendor" / name).read_bytes()
        assert data[:4] == b"wOF2" and 500_000 < len(data) < 2_000_000, name
    licence = (STATIC / "vendor" / "LICENSE-noto-sans-sc.txt").read_text(encoding="utf-8")
    assert "SIL Open Font License, Version 1.1" in licence
    css = (STATIC / "look.css").read_text(encoding="utf-8")
    for name in FILES:
        assert f'url("vendor/{name}")' in css
    ranges = re.findall(r"unicode-range:([^;]+);", css)
    assert len(ranges) == 2 and ranges[0] == ranges[1]
    blocks = [(int(a, 16), int(b, 16)) for a, b in re.findall(r"U\+([0-9A-F]+)-([0-9A-F]+)", ranges[0])]
    assert blocks == blocks_of_the_script(), "look.css and packaging/subset_font.py must name the same blocks"
    assert '"Segoe UI", "PovForge SC"' in css, "English text keeps Segoe UI; only Chinese takes the bundled font"
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "Noto Sans SC" in notices and "LICENSE-noto-sans-sc.txt" in notices


def test_every_chinese_character_of_the_page_is_in_both_weights():
    ttlib = pytest.importorskip("fontTools.ttLib")
    pytest.importorskip("brotli")
    page = page_characters(blocks_of_the_script())
    assert len(page) > 500
    for name in FILES:
        cmap = ttlib.TTFont(STATIC / "vendor" / name).getBestCmap()
        missing = "".join(sorted(ch for ch in page if ord(ch) not in cmap))
        assert not missing, f"{name} lacks {missing}: run packaging/subset_font.py again"
