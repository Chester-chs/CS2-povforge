"""Pick an execute inset from the real, aligned game frame, before adding any HUD."""
from __future__ import annotations

import subprocess

import numpy as np
from PIL import Image

from .media import LOCAL_INPUT, frame_window


def _has_reference(patch):
    """Look for a distinct edge outside the reticle. Sky gradients alone are poor guides."""
    h, w = patch.shape[:2]
    pixels = patch.astype(np.int16)
    # Two-pixel differences on a small preview retain thin roofs and posts.
    edges = np.zeros((h, w), dtype=bool)
    edges[:, 1:-1] |= np.max(abs(pixels[:, 2:] - pixels[:, :-2]), axis=2) >= 36
    edges[1:-1] |= np.max(abs(pixels[2:] - pixels[:-2]), axis=2) >= 36
    radius = min(h // 2, w // 2, max(3, round(h * .18)))
    edges[h // 2 - radius:h // 2 + radius, w // 2 - radius:w // 2 + radius] = False
    return edges.sum() >= max(12, h * w * .006)


def _area(preview, size, default):
    w, h = size
    ph, pw = preview.shape[:2]

    def visible(area, margin=0):
        cw, ch = area[:2]
        cw, ch = cw * (1 - margin), ch * (1 - margin)
        x, y = round(pw * (w - cw) / (2 * w)), round(ph * (h - ch) / (2 * h))
        return _has_reference(preview[y:ph-y, x:pw-x])

    if visible(default):
        return default
    # Leave the label, keys and scoreboard clear. A taller inset can include
    # a skyline well below a high flash while keeping the real crosshair centred.
    zw, zh = default[2:]
    zh = 4 * round(min(zh * 1.4, h * .60) / 4)
    for factor in (1.8, 1.5, 1.2):
        area = (4 * round(zw / factor / 4), 4 * round(zh / factor / 4), zw, zh)
        if visible(area, .2):
            return area
    return area


def select(cfg, path, info, fit, frame, default):
    """Sample exactly the same native frame as the hold, even during downsampling."""
    w, h = cfg.record.width, cfg.record.height
    seek, trim, _ = frame_window(info, frame / info.fps, (frame + 1) / info.fps)
    resize = (f"scale={w}:{h}" if fit == "stretched" else
              f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
    pixels = subprocess.check_output(
        [cfg.compose.ffmpeg, "-nostdin", "-v", "error", "-ss", str(seek), *LOCAL_INPUT, "-i", str(path),
         "-vf", f"{trim},{resize},format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-"],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if len(pixels) != w * h * 3:
        raise RuntimeError("Missing verified lineup frame.")
    picture = Image.frombytes("RGB", (w, h), pixels)
    preview = picture.resize((480, max(2, 2 * round(240 * h / w))), Image.Resampling.BILINEAR)
    area = _area(np.asarray(preview), (w, h), default)
    # Build the synchronized inset before the lesson's labels, keys or shadow
    # are drawn, using the same crop and frame as the full-screen pause.
    cw, ch, zw, zh = area
    x, y = (w - cw) // 2, (h - ch) // 2
    return area, picture.crop((x, y, x + cw, y + ch)).resize((zw, zh), Image.Resampling.LANCZOS)
