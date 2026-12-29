"""The MCP server's way to the running app: find it, open it when needed, call it.

While "Allow AI assistants" is on, the app writes its address and a token to agent.json
(bridge.py). Without that file the app is closed or keeps assistants out: a closed app
whose saved settings allow assistants is opened (only PovForge, never CS2); otherwise the
answer tells the user where the switch is. Requests never go through a proxy: the app
listens on 127.0.0.1 of this PC."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .bridge import read

OFF = ("PovForge 没有允许 AI 助手控制：请打开 PovForge → 设置 → AI 助手，打开「允许 AI 助手控制」后再试。"
       " / PovForge does not allow AI assistants: open PovForge → Settings → AI assistants, turn on"
       " \"Allow AI assistants\" and try again.")


class AppError(RuntimeError):
    """The app said no or could not be reached; the text is meant for the user."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # Only the running app receives its bearer token.


def _alive(pid) -> bool:
    if type(pid) is not int:
        return False
    if sys.platform != "win32":
        return True
    from ..gui.single_instance import _program
    return bool(_program(pid))


def state_dir() -> Path:
    """The app's folder of agent.json. Some MCP clients start servers with a short environment
    that lacks LOCALAPPDATA: then its usual place on Windows."""
    import os
    from ..gui.prefs import app_dir
    if os.environ.get("POVFORGE_STATE") or os.environ.get("LOCALAPPDATA") or sys.platform != "win32":
        return app_dir()
    return Path.home() / "AppData" / "Local" / "povforge"


class AppClient:
    def __init__(self, state: Path | None = None, *, launch: bool = True, wait: float = 45.0):
        self.state = Path(state) if state is not None else state_dir()
        self.launch, self.wait = launch, wait

    def call(self, name: str, args: dict | None = None, timeout: float = 900.0) -> dict:
        """The app's answer to /agent/v1/<name>. Reading a new demo can take minutes."""
        info = self._connect()
        try:
            return self._post(info, name, args or {}, timeout)
        except AppError:
            raise
        except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
            # A refused connection never delivered the request. Once a write may
            # have reached the app, replaying it could queue or cancel another job.
            if (name not in ("status", "demos", "inspect", "highlights", "videos")
                    and not isinstance(getattr(exc, "reason", exc), ConnectionRefusedError)):
                raise AppError("未收到操作结果，请先用 povforge_status 检查。 "
                               "The reply was lost. Check povforge_status before trying again.") from None
            return self._post(self._connect(after_failure=True), name, args or {}, timeout)

    def _post(self, info: dict, name: str, args: dict, timeout: float) -> dict:
        request = urllib.request.Request(
            info["url"] + "agent/v1/" + name, data=json.dumps(args, ensure_ascii=False).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + info["token"]})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
        try:
            with opener.open(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                message = json.loads(e.read().decode("utf-8")).get("error") or str(e)
            except (ValueError, AttributeError):
                message = str(e)
            raise AppError(message) from None

    def _connect(self, *, after_failure: bool = False) -> dict:
        info = read(self.state)
        if info and _alive(info["pid"]) and not after_failure:
            return info
        if after_failure:
            time.sleep(1.0)
            info = read(self.state)
            if info and _alive(info["pid"]):
                return info
        if not self._allowed():
            raise AppError(OFF)
        if self._running():
            raise AppError(OFF)      # open, yet no agent.json: the switch was turned off a moment ago
        if not self.launch:
            raise AppError("PovForge 没有在运行，请先打开它 / PovForge is not running; open it first")
        self._open_app()
        deadline = time.monotonic() + self.wait
        while time.monotonic() < deadline:
            info = read(self.state)
            if info and _alive(info["pid"]):
                return info
            time.sleep(0.5)
        raise AppError("PovForge 没能打开，请手动打开它再试 / PovForge did not open; open it and try again")

    def _allowed(self) -> bool:
        """The saved settings allow assistants (the app reads the same file when it starts)."""
        try:
            return json.loads((self.state / "app.json").read_text(encoding="utf-8")).get("agent_access") is True
        except (OSError, ValueError, AttributeError):
            return False

    def _running(self) -> bool:
        try:
            pid = json.loads((self.state / "instance.json").read_text(encoding="utf-8")).get("pid")
        except (OSError, ValueError, AttributeError):
            return False
        return _alive(pid)

    @staticmethod
    def _open_app() -> None:
        if getattr(sys, "frozen", False):        # packaged: PovForge.exe sits beside povforge-cli.exe
            command = [str(Path(sys.executable).with_name("PovForge.exe"))]
        else:
            command = [sys.executable, "-m", "povforge.cli", "gui"]
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=flags, close_fds=True)
