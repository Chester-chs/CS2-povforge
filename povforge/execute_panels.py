"""Frame-timed annotations for live, edge-to-edge CS2 execute POVs."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .overlay import font
from .overlay.utility_card import _ACCENTS
from .utility import HOLD_SECONDS, _NAMES
from .utility_locations import english_callout


def panel_players(throws, entry):
    """Keep launch order and give a new entry POV the fourth tile when one is free."""
    players = list(dict.fromkeys(row["steamid"] for row in throws))
    if len(players) == 3:
        if entry in players:
            players.remove(entry)
            players.insert(0, entry)
        else:
            players.append(entry)
    return players


def layout(width: int, height: int, count: int):
    """Partition the entire canvas into even-pixel rectangles for 4:2:0 video."""
    def row(y, h, cols):
        edges = [0, *(round(width * n / cols / 2) * 2 for n in range(1, cols)), width]
        return [(left, y, right - left, h) for left, right in zip(edges, edges[1:])]

    mid = 2 * round(height / 4)
    if count == 2:
        return row(0, height, 2)
    if count == 3:
        lead, (x, _, w, _) = row(0, height, 2)
        return [lead, (x, 0, w, mid), (x, mid, w, height - mid)]
    if count == 4:
        return row(0, mid, 2) + row(mid, height - mid, 2)
    if count == 5:
        # Two large tiles and three smaller tiles at the same aspect ratio.
        split = 2 * round(.3 * height)
        return row(0, split, 2) + row(split, height - split, 3)
    raise ValueError("An execute needs two to five perspectives.")


def _text(draw, xy, value, size, width, color, anchor="lm"):
    face = font(max(7, round(size)), cjk=True)
    text = " ".join(str(value)[:96].split())
    if face.getlength(text) > width:
        while text and face.getlength(text + "…") > width:
            text = text[:-1]
        text += "…"
    draw.text(xy, text, font=face, fill=color, anchor=anchor)


def _badge(draw, tile, row, *, active=False, frozen=False, en=False):
    """A compact block outside the central aiming area, with a timed release pulse."""
    x, y, w, h = tile
    unit = min(w / 960, h / 540)
    pad = max(2, round(10 * unit))
    left = x + max(3, round(.025 * w))
    top = y + round(.34 * h)
    max_width = round(.44 * w)
    color = _ACCENTS.get(row.get("kind"), "#A5F3D5")
    name, method = row["label"], row.get("method", "")
    player = row["player"]
    if row.get("number"):
        player = row["number"] + "  " + player
    status = row.get("time", "")
    if active:
        status = "Throw" if en else "出手"
    if frozen:
        status = "Frozen" if en else "已定格"
    # Adjust long labels without letting them cover the crosshair.
    label_size, detail_size = max(9, round(26 * unit)), max(8, round(20 * unit))
    head_size = max(8, round(19 * unit))
    player_width = font(head_size, True).getlength(player[:36])
    status_width = font(head_size, True).getlength(status)
    label_width = font(label_size, True).getlength(name[:64])
    method_width = font(detail_size, True).getlength(method[:96])
    width = min(max_width, round(max(player_width + status_width + 3 * pad,
                                      max(label_width, method_width) + 2 * pad, w * .20)))
    first = head_size + pad
    main = label_size + pad
    last = detail_size + pad if method else 0
    right = left + width
    middle = top + first
    lower = middle + main
    draw.rectangle((left, top, right, lower + last), fill=(6, 15, 23, 220))
    draw.rectangle((left, middle, right, lower), fill=color)
    draw.rectangle((left, top, left + max(1, pad // 3), lower + last), fill=color)
    if active:
        draw.rectangle((x, y, x + w - 1, y + h - 1), outline=color, width=max(2, round(5 * unit)))
    available = max(1, width - 2 * pad)
    status_width = min(status_width, available * .45)
    _text(draw, (left + pad, top + first * .5), player, head_size,
          available - status_width - (pad if status else 0), "#FFFFFF")
    if status:
        _text(draw, (right - pad, top + first * .5), status, head_size, status_width + 1, color, "rm")
    _text(draw, (left + pad, middle + main * .5), name,
          label_size * min(1, available / max(1, label_width)), available, "#08131C")
    if method:
        _text(draw, (left + pad, lower + last * .5), method,
              detail_size * min(1, available / max(1, method_width)), available, "#FFFFFF")


def _inset(image, tile, detail):
    x, y, w, h = tile
    # Show the saved aim without obstructing the live moving crosshair or the keys.
    factor = min(w * .37 / detail.width, h * .34 / detail.height)
    patch = detail.resize((max(2, round(detail.width * factor)), max(2, round(detail.height * factor))),
                          Image.Resampling.LANCZOS)
    left = x + w - patch.width - round(.025 * w)
    top = y + round(.19 * h)
    ImageDraw.Draw(image).rectangle((left - 2, top - 2, left + patch.width + 1, top + patch.height + 1),
                                    fill=(7, 15, 24, 226))
    image.paste(patch, (left, top))


def landing_card(size, row, index, en):
    image = Image.new("RGBA", size)
    label = row["utility_name_en" if en else "utility_name"]
    _badge(ImageDraw.Draw(image), (0, 0, *size),
           dict(player=row["player"], number=f"{index:02}", kind=row["kind"],
                label=label, time="Landing" if en else "落点"), en=en)
    return image


def _sequence(draw, tile, timeline, frame, en):
    """One shared timing strip below the first badge, above the keys."""
    x, y, w, h = tile
    size = max(8, round(21 * min(w / 960, h / 540)))
    pad = max(3, round(.5 * size))
    left, top = x + round(.025 * w), y + round(.63 * h)
    current = max((t for t in timeline if t <= frame), default=None)
    upcoming = min((t for t in timeline if t > frame), default=None)
    for tick, title in ((current, "Last" if en else "已投"), (upcoming, "Next" if en else "下一投")):
        if tick is None:
            continue
        rows = timeline[tick]
        numbers = "·".join(r["number"] for r in rows)
        timing = rows[0]["time"]
        if rows[-1]["time"] != timing:  # Distinct ticks can share a frame at low FPS.
            timing = timing.removesuffix(" s") + "–" + rows[-1]["time"].removeprefix("+")
        value = f"{title}  {numbers}   {timing}"
        length = font(size, True).getlength(value)
        width = min(round(.43 * w), round(length) + pad * 2)
        color = _ACCENTS.get(rows[0]["kind"], "#A5F3D5") if len(rows) == 1 else "#FFFFFF"
        draw.rectangle((left, top, left + width, top + size + pad * 2), fill=(6, 15, 23, 220))
        draw.rectangle((left, top, left + width, top + max(1, pad // 5)), fill=color)
        available = max(1, width - pad * 2 + 1)
        _text(draw, (left + pad, top + pad + size / 2), value, size * min(1, available / length), available, color)
        left += width + pad // 2


def _events(throws, plan, players, split, fps, rate, details, en):
    groups = {sid: [] for sid in players}
    pulse = max(1, round(fps * .65))
    # Match executeOffset() in the review page, including half-centisecond ties.
    first = plan["start_tick"]
    suffix = "_en" if en else ""
    for index, r in enumerate(throws, 1):
        at = max(0, min(split - 1, round((r["tick"] - plan["start_tick"]) * fps / rate)))
        label = r.get("utility_name" + suffix)
        if not label:
            where = r.get("location", "")
            if en:
                where = r.get("location_en") or english_callout(where, plan.get("map", ""))
            short, full, kind = _NAMES[r["kind"]]
            label = (f"{where} {kind}".strip() if en else where + short if where else full)
        centiseconds = int((r["tick"] - first) * 100 / rate + .5)
        row = dict(number=f"{index:02}", at=at, off=min(split, at + pulse), player=r.get("player") or r["steamid"],
                   kind=r["kind"], label=label, method=r.get("instruction" + suffix, ""),
                   time=f"+{centiseconds / 100:.2f} s")
        detail = details.get(r.get("id"))
        if detail:
            tick, patch = detail
            begin = max(0, min(at, round((tick - plan["start_tick"]) * fps / rate)))
            row.update(zoom=begin, until=min(split, begin + round(fps * HOLD_SECONDS)), patch=patch)
        own = groups[r["steamid"]]
        if own:
            own[-1]["off"] = min(own[-1]["off"], row.get("zoom", at))
            if "until" in own[-1]:
                own[-1]["until"] = min(own[-1]["until"], row.get("zoom", at))
        own.append(row)
    return groups


def captions(folder: Path, size, tiles, plan, throws, players, cuts, split, total, fps, rate, details, en):
    """Supply only the changing states. The actual POV streams always run in real time."""
    groups = _events(throws, plan, players, split, fps, rate, details, en)
    changes = {0, split, total, *(c.live for c in cuts)}
    timeline = {}
    for rows in groups.values():
        for row in rows:
            changes.update(row[k] for k in ("at", "off", "zoom", "until") if k in row)
            timeline.setdefault(row["at"], []).append(row)
    for rows in timeline.values():
        rows.sort(key=lambda r: r["number"])
    rewind = (plan["split_tick"] - plan["entry_tick"]) / rate
    catch_up = split + round(rewind * fps)
    flash = plan.get("flash_tick")
    burst = split + round((flash - plan["entry_tick"]) * fps / rate) if flash is not None else total
    changes.update((catch_up, burst, burst + max(1, round(.65 * fps))))
    points = sorted(x for x in changes if 0 <= x <= total)
    entry = "Entry POV" if en else "突破手"
    listing = ["ffconcat version 1.0"]
    for index, (frame, stop) in enumerate(zip(points, points[1:])):
        image = Image.new("RGBA", size)
        draw = ImageDraw.Draw(image)
        if frame < split:
            for tile, sid, cut in zip(tiles, players, cuts, strict=True):
                rows = groups[sid]
                frozen = frame >= cut.live
                if frozen:
                    x, y, w, h = tile
                    draw.rectangle((x, y, x + w - 1, y + h - 1), fill=(4, 10, 16, 118))
                if not rows:
                    _badge(draw, tile, dict(player=plan["entry_name"], label=entry), frozen=frozen, en=en)
                    continue
                row = next((r for r in rows if frame < max(r["off"], r.get("until", 0))), rows[-1])
                _badge(draw, tile, row, active=not frozen and row["at"] <= frame < row["off"],
                       frozen=frozen, en=en)
                if not frozen:
                    zoom = next((r for r in rows if r.get("zoom", split) <= frame < r.get("until", 0)), None)
                    if zoom:
                        _inset(image, tile, zoom["patch"])
            _sequence(draw, tiles[0], timeline, frame, en)
        else:
            label = entry
            if frame < catch_up:
                label += (f" · Replay −{rewind:.2f} s" if en else f" · 回看 {rewind:.2f} 秒")
            if burst <= frame < burst + max(1, round(.65 * fps)):
                label += " · Flash pops" if en else " · 闪爆"
            _badge(draw, (0, 0, *size), dict(player=plan["entry_name"], label=label), en=en)
        name = f"state{index}.png"
        image.save(folder / name, compress_level=1)
        us = round(stop * 1_000_000 / fps) - round(frame * 1_000_000 / fps)
        listing.extend((f"file {name}", f"option framerate {fps}", f"duration {us / 1_000_000:.6f}"))
    path = folder / "captions.ffconcat"
    path.write_text("\n".join(listing) + "\n", encoding="ascii")
    return path
