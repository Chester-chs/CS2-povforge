"""Smoke tests for the installed CPU backends. No downloads or real recordings."""
from pathlib import Path
import subprocess
import sys


def test_entry_points_do_not_load_inference_backends():
    # Other tests may have imported these packages already.
    script = """
import sys
from povforge import app, cli
from povforge.gui import server
from povforge.commentary import service
loaded = {"rapidocr", "cv2", "onnxruntime", "voxlock"} & sys.modules.keys()
assert not loaded, loaded
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=60)


def test_bundled_ocr_reads_a_clock_offline(monkeypatch):
    import cv2
    import numpy as np
    import requests
    from povforge.commentary.scan import BOARD, Reader

    def offline(*args, **kwargs):
        raise AssertionError("OCR must use the models supplied by the wheel")

    monkeypatch.setattr(requests.Session, "request", offline)
    reader = Reader(Path("unused.mp4"), "unused", ())
    width, height = BOARD[-2:]
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.putText(frame, "1:23", (135, 79), cv2.FONT_HERSHEY_SIMPLEX, 2.1,
                (255, 255, 255), 4, cv2.LINE_AA)
    assert reader.observe(0, frame, BOARD).clock == 83


def test_voice_download_matches_installed_voxlock():
    from voxlock.core import PRECISIONS, REVISION
    from povforge.commentary import voice

    assert voice._REVISION == REVISION
    assert [name for name, _, _ in voice._WEIGHTS] == [f"{stem}.onnx" for stem in PRECISIONS["int8"]]
