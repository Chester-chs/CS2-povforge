"""Time-coded lyrics on the music clock. Parsing and rendering are fully offline."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .commentary import style as caption_style
from .overlay import font

MAX_TEXT = 128 * 1024
_TIMESTAMP = re.compile(r'\[(\d{1,4}):([0-5]?\d)(?:[.:](\d{1,3}))?\]')
_OFFSET = re.compile(r'^\s*\[offset:\s*([+-]?\d{1,8})\s*\]\s*$', re.I | re.M)
_HAN = re.compile(r'[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]')
_ENGLISH = re.compile('[A-Za-z]')
MAX_HOLD = 8.0  # Clear the frame over an instrumental, even without an empty LRC marker.


def has_chinese(text: str) -> bool:
    return bool(_HAN.search(text))


@dataclass(frozen=True)
class Cue:
    ms: int
    original: str
    translation: str = ''

    @property
    def missing(self) -> bool:
        return bool(not self.translation and not _HAN.search(self.original) and _ENGLISH.search(self.original))


@dataclass(frozen=True)
class Line:
    start: float
    end: float
    cue: Cue


def _parts(line: str) -> list[str]:
    line = re.sub(r'<\d{1,4}:\d{1,2}(?:[.:]\d{1,3})?>', '', line)
    line = ' '.join(line.split())
    # A vertical bar, a spaced slash or a final Chinese parenthesis can pair two languages.
    parts = re.split(r'\s*[|｜]\s*|\s+/\s+|(?<=[a-zA-Z.!?])\s*[(（](?=[^()（）]*[\u3400-\u9fff])', line, maxsplit=1)
    if len(parts) == 2 and bool(_HAN.search(parts[0])) != bool(_HAN.search(parts[1])):
        return [parts[0].strip(), parts[1].rstrip('）)').strip()]
    return [line]


def parse(text: str, *, require_complete: bool = True) -> list[Cue]:
    """Normalize standard, enhanced, paired and repeated LRC timestamps."""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise ValueError('歌词文件过大或格式有误。 Invalid or oversized lyrics.')
    text = text.lstrip('\ufeff')
    offset = _OFFSET.search(text)
    advance = int(offset[1]) if offset else 0
    groups = defaultdict(list)
    count = 0
    for raw in text.splitlines():
        row = raw.strip()
        times = []
        while match := _TIMESTAMP.match(row):
            times.append((int(match[1]) * 60 + int(match[2])) * 1000 + int((match[3] or '').ljust(3, '0')))
            row = row[match.end():].lstrip()
        if not times:
            continue
        count += len(times)
        if count > 4000 or len(row) > 700:
            raise ValueError('歌词行过多或单行过长。 Too many lyrics or an oversized line.')
        parts = _parts(row)
        for stamp in times:
            lines = groups[stamp]  # Empty tags end the preceding lyric.
            for part in parts:
                if part and part not in lines:
                    lines.append(part)
                    if sum(map(len, lines)) > 700:
                        raise ValueError('同一时间的歌词过长。 Too much text at one timestamp.')
    cues = []
    for stamp, words in sorted(groups.items()):
        en = [w for w in words if not _HAN.search(w)]
        zh = [w for w in words if _HAN.search(w)]
        original = ' / '.join(en or zh)
        translation = ' / '.join(zh) if en else ''
        cue = Cue(max(0, stamp - advance), original, translation)
        if cues and cue.ms == cues[-1].ms:
            cues.pop()
        cues.append(cue)
    if not any(c.original for c in cues):
        raise ValueError('请导入带时间轴的 LRC 歌词，或粘贴带 [分:秒] 的歌词。 Use timed LRC lyrics.')
    if require_complete and any(c.missing for c in cues):
        raise ValueError('还有英文歌词缺少中文，请先翻译或手动补齐。 Translate the remaining English lines first.')
    return cues


def serialize(cues: list[Cue]) -> str:
    rows = []
    for c in cues:
        minutes, ms = divmod(c.ms, 60000)
        rows.append(f'[{minutes:02}:{ms // 1000:02}.{ms % 1000:03}]' + c.original
                    + (' | ' + c.translation if c.translation else ''))
    result = '\n'.join(rows)
    if len(result) > MAX_TEXT:
        raise ValueError('歌词内容过长。 Lyrics are too long.')
    return result


def timeline(text: str, *, start: float, end: float, offset: float = 0,
             loop: float = 0, complete: bool = True) -> list[Line]:
    """The song plays at offset at movie time start. Clip to [0, end) for a preview.
    ``complete=False`` also draws English lines that have no Chinese yet (lyric_video)."""
    cues = parse(text, require_complete=complete)
    if end <= max(0, start):
        return []
    origin = start - offset
    if loop:
        if not math.isfinite(loop) or loop < .1:
            raise ValueError('Invalid song duration for lyrics.')
        origin += math.floor((max(0, start) - origin) / loop) * loop
    lines = []
    while origin < end:
        for i, c in enumerate(cues):
            at = c.ms / 1000
            if origin + at >= end or (loop and at >= loop):
                break
            if not c.original:
                continue
            until = min(at + MAX_HOLD, cues[i+1].ms / 1000 if i+1 < len(cues) else math.inf,
                        loop or math.inf)
            a, b = max(0, start, origin + at), min(end, origin + until)
            if b > a:
                lines.append(Line(a, b, c))
                if len(lines) > 50000:
                    raise ValueError('歌词重复次数过多。 Too many repeated lyrics.')
        if not loop:
            break
        origin += loop
    return lines


def _clock(t: float) -> str:
    seconds, cs = divmod(round(t * 100), 100)
    return f'{seconds//3600}:{seconds//60%60:02}:{seconds%60:02}.{cs:02}'


def _escape_text(text: str) -> str:
    # Neither lyrics nor transcribed speech can add ASS commands or dialogue rows.
    return text.translate(str.maketrans({'\\': '＼', '{': '｛', '}': '｝', '\0': '', '\r': ' ', '\n': ' '}))


def _draw(text: str, center: int, y: int, size: int) -> str:
    text = _escape_text(text)
    natural = max(1, font(size, cjk=True).getlength(text))
    scale = min(100, int(center * 1.38 * 100 / natural))
    return rf'{{\pos({center},{y})\fs{size}\fscx{max(1, scale)}}}' + text


def _draw_caption(text: str, center: int, style: dict) -> str:
    text = _escape_text(text)
    size = style['size']
    scale = caption_style.fit_scale(text, style['font'], size, 1.78 * center)
    border = 3.3 * size / 52 * scale / 100
    return (rf'{{\bord{border:.1f}\shad1.5}}'
            rf'{{\pos({center},846)\fs{size}\fscx{scale}\fscy{scale}}}' + text)


def filter_for(file: Path) -> str:
    """The ass filter for a subtitle file, escaped for a filter graph."""
    # Escape the AVOption value first, then the filter graph (including Windows drive letters).
    path = file.resolve().as_posix().replace(':', r'\:').replace("'", r"\'")
    return "ass=filename='" + path.replace("'", r"'\''") + "'"


def ass_filter(lines: list[Line], folder: Path, size: tuple[int, int], *,
               letterbox=False, spoken=False, style: dict | None = None) -> str:
    """Two fixed baselines above the HUD. Scale with the output instead of resizing gameplay."""
    caption = caption_style.normalize_style(style) if spoken else None
    if not lines:
        return ''
    x = round(540 * size[0] / size[1])
    matte = (1080 - (x * 2 / 2.35)) / 2 if letterbox else 0
    y = round(1080 - matte / 2) if matte >= 95 else 856 - round(max(0, matte))
    family, point_size = 'Microsoft YaHei', 38
    primary, outline = '&H00FFFFFF', '&H24101218'
    if caption:
        family, point_size = caption['font'], caption['size']
        primary, outline = caption_style.ass_colors(caption['color'])
    rows = [
        '[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {2*x}', 'PlayResY: 1080',
        'ScaledBorderAndShadow: yes', 'WrapStyle: 2', '', '[V4+ Styles]',
        'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, '
        'Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, '
        'Alignment, MarginL, MarginR, MarginV, Encoding',
        f'Style: Lyric,{family},{point_size},{primary},{primary},{outline},&H70000000,'
        '-1,0,0,0,100,100,0,0,1,2.1,1,5,0,0,0,1', '', '[Events]',
        'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text',
    ]
    for line in lines:
        begin, finish = _clock(line.start), _clock(line.end)
        if begin == finish:
            continue
        cue = line.cue
        prefix = f'Dialogue: 0,{begin},{finish},Lyric,,0,0,0,,'
        if caption:
            rows.append(prefix + _draw_caption(cue.original, x, caption))
            continue
        rows.append(prefix + _draw(cue.original, x, y - 20 if cue.translation else y, 40))
        if cue.translation:
            rows.append(prefix + _draw(cue.translation, x, y + 20, 34))
    file = folder / ('commentary.ass' if spoken else 'lyrics.ass')
    file.write_text('\n'.join(rows) + '\n', encoding='utf-8')
    return filter_for(file)
