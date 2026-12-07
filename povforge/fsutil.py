"""Small file helpers shared by the app's saved state."""

from __future__ import annotations

import os
import secrets
import time
from pathlib import Path


def atomic_write_text(path: Path | str, text: str, *, sync: bool = False) -> None:
    """Replace ``path`` with ``text`` in one step: a failed or interrupted write
    leaves the previous file as it was and no temporary file behind. ``sync``
    also waits for the disk, for files that must survive a power loss."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        if sync:
            with temporary.open("rb+") as stream:
                os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass  # the write itself already succeeded or raised its own error


def quarantine(path: Path | str) -> Path | None:
    """Move a file that could not be read aside as ``<name>.corrupt-<time>`` so
    saving a new one cannot destroy it. Returns the new path, or None when the
    file is gone or could not be moved."""
    path = Path(path)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for attempt in range(100):
        suffix = f".corrupt-{stamp}" + (f"-{attempt}" if attempt else "")
        kept = path.with_name(path.name + suffix)
        if kept.exists():
            continue
        try:
            path.rename(kept)
            return kept
        except FileExistsError:
            continue
        except OSError:
            return None
    return None
