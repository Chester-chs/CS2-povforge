"""Translate public CS2 video settings into a local profile for one movie take."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

# Valve's settings_video.xml maps each menu choice to these cs2_video.txt values.
LEVELS = {"low": 0, "medium": 1, "high": 2, "very high": 3}
TOGGLE = {"disabled": 0, "enabled": 1}
VIDEO_OPTIONS = {
    "global_shadow_quality": ("videocfg_shadow_quality", LEVELS),
    "dynamic_shadows": ("videocfg_dynamic_shadows", {"sun only": 0, "all": 1}),
    "model_texture_detail": ("videocfg_texture_detail", LEVELS),
    "texture_filtering_mode": ("r_texturefilteringquality", {
        "bilinear": 0, "trilinear": 1, "anisotropic 2x": 2, "anisotropic 4x": 3,
        "anisotropic 8x": 4, "anisotropic 16x": 5}),
    "shader_detail": ("shaderquality", {"low": 0, "high": 1}),
    "particle_detail": ("videocfg_particle_detail", LEVELS),
    "ambient_occlusion": ("videocfg_ao_detail", {"disabled": 0, "medium": 2, "high": 3}),
    "high_dynamic_range": ("videocfg_hdr_detail", {"performance": 3, "quality": -1}),
    "fidelityfx_super_resolution": ("videocfg_fsr_detail", {
        "disabled (highest quality)": 0, "ultra quality": 1, "quality": 2, "balanced": 3, "performance": 4}),
    "wait_for_vertical_sync": ("mat_vsync", TOGGLE),
    "nvidia_reflex_low_latency": ("r_low_latency", {"disabled": 0, "enabled": 1, "enabled + boost": 2}),
}
HUD_COLORS = ("team color", "white", "bright white", "light blue", "blue", "purple", "red",
              "orange", "yellow", "green", "aqua", "pink", "teammate color")
RADAR = {"cl_hud_radar_scale": (.8, 1.3), "cl_radar_scale": (.25, 1.0),
         "cl_radar_always_centered": (0, 1), "cl_radar_rotate": (0, 1)}
VIDEO_FIELDS = set(VIDEO_OPTIONS) | set(RADAR) | {
    "brightness", "boost_player_contrast", "multisampling_anti-aliasing_mode", "cl_hud_color"}


def video_values(fields: dict) -> tuple[list[str], dict]:
    commands, video = [], {}
    fields = {key: str(v).strip().lower() for key, v in fields.items() if key in VIDEO_FIELDS}
    for field, (name, choices) in VIDEO_OPTIONS.items():
        if fields.get(field) in choices:
            video[name] = choices[fields[field]]
    aa = fields.get("multisampling_anti-aliasing_mode")
    if aa in ("none", "cmaa2", "2x msaa", "4x msaa", "8x msaa"):
        video.update(msaa_samples=0 if aa in ("none", "cmaa2") else int(aa[0]),
                     r_csgo_cmaa_enable=int(aa == "cmaa2"))
    color = fields.get("cl_hud_color")
    if color in HUD_COLORS:
        commands += [f"cl_hud_color {HUD_COLORS.index(color)}", f"cl_force_spec_hud_color_to_team {int(color == 'team color')}"]
    if fields.get("boost_player_contrast") in TOGGLE:
        commands.append(f"r_player_visibility_mode {TOGGLE[fields['boost_player_contrast']]}")
    brightness = fields.get("brightness", "").rstrip("%")
    if re.fullmatch(r"\d{2,3}", brightness) and 50 <= int(brightness) <= 150:
        commands.append(f"r_fullscreen_gamma {min(4, max(1, 5 - .03 * int(brightness))):.2f}")
    for key, (low, high) in RADAR.items():
        raw = fields.get(key, "")
        if key in ("cl_radar_always_centered", "cl_radar_rotate"):
            raw = {"yes": "1", "no": "0"}.get(raw, raw)
        if re.fullmatch(r"\d+(\.\d{1,4})?", raw):
            value = float(raw)
            if low <= value <= high:
                commands.append(f"{key} {value:g}")
    return commands, video


def private_video(job: Path, steam: Path, size: tuple[int, int], options: dict) -> Path:
    """Read device capabilities from Steam, write solely under this capture's job."""
    job, steam = Path(job).resolve(), Path(steam).resolve()
    folder = (job / "movie-config").resolve()
    output = (folder / "cfg" / "cs2_video.txt").resolve()
    if (folder.parent != job or not output.is_relative_to(folder) or folder.is_relative_to(steam)
            or steam.is_relative_to(folder)):
        raise ValueError("The private movie configuration overlaps Steam or escapes its job.")
    output.parent.mkdir(parents=True, exist_ok=True)
    templates = (steam / "userdata").glob("*/730/local/cfg/cs2_video.txt")
    # Keep the device and video options specific to this machine; skip unrelated text.
    for template in sorted(templates, key=lambda p: p.stat().st_mtime_ns, reverse=True):
        try:
            src = template.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        values = dict(re.findall(r'^\s*"([A-Za-z0-9_.]+)"\s+"([-\w.]+)"\s*$', src, re.MULTILINE))
        if all(key in values for key in ("VendorID", "DeviceID", "Version")):
            break
    else:
        # CS2 can generate its own hardware defaults inside the movie directory.
        # Its window dimensions still come directly from the command line.
        output.unlink(missing_ok=True)
        return folder
    width, height = size
    video = {**options, "defaultres": width, "defaultresheight": height, "fullscreen": 0,
             "nowindowborder": 0, "coop_fullscreen": 0, "high_dpi": 0,
             "aspectratiomode": 1 if width * 9 == height * 16 else 2 if width * 10 == height * 16 else 0}
    values.update({f"setting.{key}": str(value) for key, value in video.items()})
    text = '"video.cfg"\n{\n' + "".join(f'\t"{k}" "{v}"\n' for k, v in values.items()) + '}\n'
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.close()
            os.replace(tmp, output)
        finally:
            tmp.unlink(missing_ok=True)
    return folder
