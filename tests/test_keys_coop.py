"""A clutch cut must use the input and time of the currently visible POV."""

import shutil
import subprocess
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from povforge import coop_render, reel, reel_events
from povforge.config import Config
from povforge.coop_render import Piece
from povforge.demo import DemoData
from povforge.model import Player
from povforge.overlay.reel_keys import KeyTrack
from povforge.timeline import Track


def run_pieces(tmp_path, monkeypatch, cfg, pieces):
    sources, items = {}, []
    for demo in dict.fromkeys(p.demo for p in pieces):
        players = [Player(sid, sid) for sid in ("11", "12", "21")]
        sources[demo] = DemoData(tmp_path / demo, "de_test", 10, 100, players, [], []), {}
        items.append(reel.ReelItem(demo, "11", 1, mode="coop", teammate="12"))
    monkeypatch.setattr(reel_events, "load_sources", lambda *_: sources)
    monkeypatch.setattr(coop_render, "_layout", lambda *_: pieces)
    return coop_render.run_coop(cfg, "Clutch", items, True, {})


@pytest.mark.parametrize("enabled", [True, False])
def test_tracks_follow_demo_player_and_fractional_start(tmp_path, monkeypatch, enabled):
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 20
    cfg.overlay.keyboard, cfg.overlay.reel_keyboard = not enabled, enabled
    pieces = [
        Piece("a", "11", 10, 15, .5, [], 1, True, frame_offset=.02),
        Piece("a", "12", 15, 20, .5, [], 1, True),
        Piece("a", "11", 20, 25, .5, [], 1, True, frame_offset=-.01, result_from=22),
        Piece("a", "", 25, 30, .5, [], 1, True),
        Piece("a", "21", 10, 20, 1, [], 1, True, replay=True, death=16),
        Piece("b", "11", 30, 35, .5, [], 1, True),
        Piece("a", "12", 35, 40, .5, [], 1, True),
    ]
    reads, layers, encoded = [], [], []

    def read(path, sid, rate):
        reads.append((path.name, sid, rate))
        if sid == "12":
            return None

        def layer(cfg, output, first, frames, *, death_tick):
            layers.append((path.name, sid, first, frames, death_tick))
            return output
        return SimpleNamespace(layer=layer)

    monkeypatch.setattr(KeyTrack, "from_demo", read)
    monkeypatch.setattr(coop_render, "_placeholder", lambda *_: None)
    monkeypatch.setattr(coop_render, "_card", lambda *_: None)
    monkeypatch.setattr(coop_render, "probe", lambda *_: SimpleNamespace(fps=20, frames=200))
    monkeypatch.setattr(coop_render, "_write_part", lambda *a, keyboard, **kw: encoded.append(keyboard))
    monkeypatch.setattr(coop_render, "_publish", lambda *_: None)
    run_pieces(tmp_path, monkeypatch, cfg, pieces)
    if enabled:
        assert reads == [("a", "11", 10), ("a", "12", 10), ("a", "21", 10), ("b", "11", 10)]
        assert layers == [("a", "11", 10.2, 10, None), ("a", "11", 19.9, 10, 22),
                          ("a", "21", 10, 20, 16), ("b", "11", 30, 10, None)]
        assert [bool(path) for path in encoded] == [True, False, True, False, True, True, False]
    else:
        assert not reads and not layers and not any(encoded)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_encoded_clutch_changes_key_and_hides_on_both_handoffs(tmp_path, monkeypatch):
    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 20
    cfg.compose.preset = "ultrafast"
    cfg.overlay.reel_keyboard = True
    cfg.overlay.keyboard_scale = 3
    cfg.overlay.sync_offset_frames = -2  # delayed inputs must still stop on the exact handoff
    pieces = [
        Piece("a", "11", 10, 15, .5, [], 1, True),
        Piece("a", "12", 15, 20, .5, [], 1, True, result_from=18),
        Piece("a", "21", 10, 15, .5, [], 1, True, replay=True, death=13),
    ]

    def read(path, sid, rate):
        action = {"11": "LEFT", "12": "RIGHT", "21": "FORWARD"}[sid]
        keys = pd.DataFrame({"tick": [0], action: [True]})
        return KeyTrack(Track(pd.DataFrame(columns=["steamid"]), keys), rate)

    monkeypatch.setattr(KeyTrack, "from_demo", read)
    movie = run_pieces(tmp_path, monkeypatch, cfg, pieces)
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie),
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    rgb = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 180, 320, 3)
    assert len(rgb) == 30
    # Locate the bright green key against the neutral placeholder for each frame.
    green = (rgb[..., 1] > 170) & (rgb[..., 0] < 160)
    assert green.any(axis=(1, 2)).tolist() == [True] * 16 + [False] * 4 + [True] * 6 + [False] * 4
    assert np.where(green[9])[1].mean() < 150
    assert np.where(green[10])[1].mean() > 170
    assert np.where(green[20])[1].mean() == pytest.approx(160, abs=3)
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie),
                                   "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"])
    assert len(pcm) // 2 == pytest.approx(72000, abs=1024)  # AAC can pad the last packet.
