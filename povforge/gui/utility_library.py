"""Keep a bounded, server-owned copy of each reviewed match."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import threading
from collections import OrderedDict

from ..utility import revision, selected_rows


def _read(path: Path, work: Path, *, executes=False):
    from .server import cli_command
    try:
        mode = "--execute" if executes else "--utility"
        child = subprocess.run(cli_command("inspect", str(path), mode, "--work", str(work)),
                               capture_output=True, encoding="utf-8", errors="replace", timeout=900,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                               env=dict(os.environ, PYTHONIOENCODING="utf-8"), check=True)
        # U+2028 and U+0085 are legal in player names, not CLI record separators.
        payload = next(line for line in reversed(child.stdout.split("\n")) if line.startswith("{"))
        data = json.loads(payload)
        if not isinstance(data, dict) or not isinstance(data.get("throws"), list):
            raise ValueError
        return data
    except (subprocess.SubprocessError, OSError, StopIteration, ValueError):
        raise RuntimeError("无法解析这场比赛的道具，请检查 Demo。 Utility analysis failed.") from None


class Library:
    def __init__(self):
        self.lock = threading.Lock()
        self.results = OrderedDict()

    def read(self, path: Path, work: Path, *, executes=False) -> dict:
        with self.lock:
            version = revision(path)
            # Team timing and individual throw tutorials need different data.
            key = version, executes
            if key not in self.results:
                result = _read(path, work, executes=executes)
                if version != result.get("revision") or revision(path) != version:
                    raise ValueError("Demo changed during inspection. 请重新分析。")
                self.results[key] = result
                if len(self.results) > 6:
                    self.results.popitem(last=False)
            self.results.move_to_end(key)
            return self.results[key]

    def selection(self, path: Path, body: dict, *, execute=False):
        key = revision(path)
        with self.lock:
            result = self.results.get((key, execute))
        if not result or body.get("revision") != key:
            raise ValueError("请重新分析这场比赛后再录制。 Review this demo before recording.")
        title = body.get("title", "")
        if not isinstance(title, str) or len(title) > 150 or any(ord(c) < 32 for c in title):
            raise ValueError("Invalid video title.")
        if execute:
            from ..execute_recording import selection
            plan, items = selection(path, result, body.get("id"), body.get("entry"))
            name = f"{result['map']} - R{plan['round']} - {plan['site']} Execute"
            return title.strip() or name, items, result["map"]
        selected = selected_rows(result["throws"], body.get("ids"))
        items = [{"demo": str(path), "mode": "utility", "steamid": row["steamid"],
                  "name": row["player"], "round": row["round"], "throw_id": row["id"], "revision": key}
                 for row in selected]
        return title.strip() or f"{result['map']} - Utility", items, result["map"]
