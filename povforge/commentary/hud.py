"""Read the top-centre scoreboard and upper-right kill feed of a CS2 broadcast."""
from __future__ import annotations

import re
import unicodedata

from .model import Box, Observation


_REPLAY = re.compile(r"\bre\s*play\b|回放|重播")
_CLOCK = re.compile(r"(?<!\w)([01oil]{1,2})\s*:\s*([0-5o][0-9oil])(?!\w)")
_DIGITS = str.maketrans("oil", "011")
# Mask whole counters before looking for the two standalone scores. Even an
# invalid or partially read timer must not contribute one of its digits.
_COUNTERS = re.compile(
    r"\b(?:round|rnd|rd|r|map|best of)\s*[#:.-]?\s*\d+(?:\s*(?:/|of)\s*\d+)?"
    r"|第?\s*\d+\s*回合|回合\s*\d+"
    r"|[0-9oil]+\s*[:/]\s*[0-9oil]+"
)
_NUMBER = re.compile(r"(?<![\w:/])\d{1,2}(?![\w:/])")
_TOKEN = re.compile(r"[^\W_]+|\+")


def _text(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def _y(box: Box) -> float:
    return (box.top + box.bottom) / 2


def _rows(boxes: list[Box]) -> list[list[Box]]:
    """Independent OCR boxes can have slightly different baselines."""
    rows = []
    for box in sorted(boxes, key=_y):
        if not rows:
            rows.append([box])
            continue
        first = rows[-1][0]
        height = max(box.bottom - box.top, first.bottom - first.top)
        if _y(box) - _y(first) > 0.55 * height:
            rows.append([box])
        else:
            rows[-1].append(box)
    return [sorted(row, key=lambda box: box.left) for row in rows]


def _scoreboard(boxes: list[Box]) -> tuple[tuple[int, int] | None, int | None]:
    scores, clocks = set(), set()
    for row in _rows(boxes):
        # Estimate character centres when OCR merged scores, timer or labels.
        parts, xs = [], []
        for box in row:
            part = _text(box.text)
            parts.append(part)
            xs.extend(box.left + (i + 0.5) * (box.right - box.left) / len(part)
                      for i in range(len(part)))
            xs.append(box.right)  # space between boxes
        line = " ".join(parts)

        def centre(match):
            return (xs[match.start()] + xs[match.end() - 1]) / 2

        for match in _CLOCK.finditer(line):
            minutes, seconds = (int(value.translate(_DIGITS)) for value in match.groups())
            clock = 60 * minutes + seconds
            if 0.43 <= centre(match) <= 0.57 and clock <= 115:
                clocks.add(clock)
        masked = _COUNTERS.sub(lambda m: " " * len(m[0]), line)
        numbers = list(_NUMBER.finditer(masked))
        if len(numbers) == 2:
            left, right = map(centre, numbers)
            if left < 0.5 < right and abs(left + right - 1) <= 0.08:
                scores.add((int(numbers[0][0]), int(numbers[1][0])))

    return (scores.pop() if len(scores) == 1 else None,
            clocks.pop() if len(clocks) == 1 else None)


def _players(players: tuple[str, ...]) -> dict[str, str | None]:
    # Never resolve a collision (including common OCR confusions) by which
    # player happened to appear first in the demo.
    names = {}
    for name in players:
        key = "".join(c for c in _text(name) if c.isalnum()).translate(_DIGITS)
        if len(key) >= 2:
            names[key] = None if key in names else name
    return names


def _kill(line: str, names: dict[str, str | None]) -> tuple[str, str] | None:
    """Match complete tokens, joining name fragments but never substrings."""
    tokens = _TOKEN.findall(line.translate(_DIGITS))
    longest = max(map(len, names), default=0)
    hits = []
    i = 0
    while i < len(tokens):
        end, key, player = i, "", None
        for j in range(i, len(tokens)):
            key += tokens[j]
            if tokens[j] == "+" or len(key) > longest:
                break
            if key in names:
                end, player = j + 1, names[key]
        if end == i:
            i += 1
            continue
        if player is None:
            return None
        hits.append((i, player))
        i = end

    if len(hits) not in (2, 3) or hits[0][1] == hits[-1][1]:
        return None
    # A visible '+' with a missing name could turn an assist into a false
    # attacker or victim. In a complete row the assister is the middle name.
    if "+" in tokens and (len(hits) != 3 or not hits[0][0] < tokens.index("+") < hits[1][0]):
        return None
    return hits[0][1], hits[-1][1]


def parse_hud(at: float, boxes: list[Box], players: tuple[str, ...]) -> Observation:
    """Return evidence in this frame only. Missing or conflicting fields stay empty."""
    visible = [b for b in boxes if b.confidence >= 0.5 and b.text.strip()
               and 0 <= b.left < b.right <= 1 and 0 <= b.top < b.bottom <= 1]
    replay = any(_REPLAY.search(_text(box.text)) for box in visible)
    board = [b for b in visible if _y(b) <= 0.15 and 0.32 <= (b.left + b.right) / 2 <= 0.68]
    score, clock = _scoreboard(board)
    names = _players(players)
    feed = [b for b in visible if _y(b) <= 0.35 and b.left >= 0.58]
    kills = []
    for row in _rows(feed):
        if max(b.right for b in row) < 0.86:
            continue
        kill = _kill(" ".join(_text(b.text) for b in row), names)
        if kill and kill not in kills:
            kills.append(kill)
    # In some broadcasts the small single-digit scores vanish in compression,
    # but the explicit ROUND label remains legible through the entire round.
    numbers = {int(m[1]) for b in board if (m := re.fullmatch(r"(?:round|回合)\s*(\d{1,2})", _text(b.text)))}
    number = numbers.pop() if len(numbers) == 1 else None
    return Observation(at, score, clock, tuple(kills), replay, number)
