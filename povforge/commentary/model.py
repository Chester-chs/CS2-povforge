"""Round times in seconds from freeze end, broadcast times in seconds from media start."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Kill:
    at: float
    attacker: str
    victim: str


@dataclass(frozen=True)
class Window:
    player: str
    start: float
    end: float


@dataclass(frozen=True)
class DemoRound:
    number: int
    freeze_tick: int
    duration: float
    score: tuple[int, int] | None
    kills: tuple[Kill, ...]
    windows: tuple[Window, ...]


@dataclass(frozen=True)
class Timeline:
    map_name: str
    tickrate: float
    players: tuple[str, ...]
    rounds: tuple[DemoRound, ...]


@dataclass(frozen=True)
class Box:
    """OCR text in normalized full-frame coordinates, top left at (0, 0)."""
    text: str
    confidence: float
    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True)
class Observation:
    at: float
    score: tuple[int, int] | None = None
    clock: int | None = None
    kills: tuple[tuple[str, str], ...] = ()
    replay: bool = False
    number: int | None = None
