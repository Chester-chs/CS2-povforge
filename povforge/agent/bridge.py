"""The app's side of the agent connection: its token, agent.json and the local HTTP server.

While "Allow AI assistants" is on, agent.json beside instance.json names this app's
address and a token made at each start; povforge.agent.client reads it, so an MCP server
started by any client reaches the app without settings of its own. With the address
option on as well, the app keeps `povforge-cli mcp --http` running for clients that take
an address instead of a command. That server has its own token, kept in agent-http.json
between starts so a client's settings keep working, and it quits when the app does."""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import threading
from pathlib import Path

from .. import __version__

HTTP_PORT = 18765          # the address option's port unless the user picks another
FILE = "agent.json"
HTTP_FILE = "agent-http.json"


def read(state: Path) -> dict:
    """agent.json of the running app, or {} when assistants are not allowed (or it is not running)."""
    try:
        data = json.loads((Path(state) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not (isinstance(data, dict) and type(data.get("pid")) is int and data["pid"] > 0
            and isinstance(data.get("token"), str) and re.fullmatch(r"[A-Za-z0-9_-]+", data["token"])
            and isinstance(data.get("url"), str)):
        return {}
    endpoint = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/", data["url"])
    return data if endpoint and int(endpoint[1]) <= 65535 else {}


def http_token(state: Path, *, renew: bool = False) -> str:
    """The address option's token: made once, kept between starts, renewed on request."""
    f = Path(state) / HTTP_FILE
    token = ""
    if not renew:
        try:
            token = json.loads(f.read_text(encoding="utf-8")).get("token", "")
        except (OSError, ValueError, AttributeError):
            token = ""
    if not isinstance(token, str) or len(token) < 32:
        from ..fsutil import atomic_write_text
        token = secrets.token_urlsafe(32)
        atomic_write_text(f, json.dumps({"token": token}))
    return token


def port(prefs: dict) -> int:
    value = prefs.get("agent_http_port")
    return value if type(value) is int and 1024 <= value <= 65535 else HTTP_PORT


class Bridge:
    def __init__(self, prefs: dict, state: Path, command=None):
        """``command(*args)`` is the app's way to run its command line (server.cli_command)."""
        self.prefs, self.state, self.command = prefs, Path(state), command
        self.file = self.state / FILE
        self.token = secrets.token_urlsafe(32)
        self.url = ""
        self.lock = threading.Lock()
        self.child: subprocess.Popen | None = None
        self.child_port = 0

    def enabled(self) -> bool:
        return self.prefs.get("agent_access") is True

    def start(self, url: str) -> None:
        self.url = url
        self.sync()

    def sync(self) -> None:
        """Make agent.json and the HTTP server match the settings."""
        with self.lock:
            if self.enabled() and self.url:
                from ..fsutil import atomic_write_text
                try:
                    atomic_write_text(self.file, json.dumps({"pid": os.getpid(), "url": self.url,
                                                             "token": self.token, "version": __version__}))
                except OSError as e:
                    print(f"Allowing AI assistants failed: {e}", flush=True)
            else:
                self._forget()
            if self.enabled() and self.url and self.prefs.get("agent_http") is True:
                self._run_http()
            else:
                self._stop_http()

    def renew_http_token(self) -> None:
        with self.lock:
            http_token(self.state, renew=True)
            self._stop_http()
        self.sync()

    def close(self) -> None:
        with self.lock:
            self._stop_http()
            self._forget()

    def _forget(self) -> None:
        try:
            if json.loads(self.file.read_text(encoding="utf-8")).get("pid") == os.getpid():
                self.file.unlink()
        except (OSError, ValueError, AttributeError):
            pass

    def _run_http(self) -> None:
        wanted = port(self.prefs)
        if self.child is not None and self.child.poll() is None and self.child_port == wanted:
            return
        self._stop_http()
        if self.command is None:
            return
        http_token(self.state)
        log = self.state / "agent-http.log"
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            with open(log, "w", encoding="utf-8") as out:
                self.child = subprocess.Popen(self.command("mcp", "--http", "--port", str(wanted)),
                                              stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                              creationflags=flags)
            self.child_port = wanted
        except OSError as e:
            print(f"Starting the local MCP address failed: {e}", flush=True)
            self.child = None

    def _stop_http(self) -> None:
        child, self.child = self.child, None
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()

    def info(self) -> dict:
        """What the settings page shows: the command for MCP clients and the address option."""
        command = self.command("mcp") if self.command else []
        child = self.child
        running = child is not None and child.poll() is None
        error = ""
        if self.enabled() and self.prefs.get("agent_http") is True and not running:
            try:
                lines = (self.state / "agent-http.log").read_text(encoding="utf-8", errors="replace").splitlines()
                error = next((line for line in reversed(lines) if line.strip()), "")[-300:]
            except OSError:
                error = ""
        http = {"on": self.prefs.get("agent_http") is True, "url": f"http://127.0.0.1:{port(self.prefs)}/mcp",
                "running": running, "error": error}
        if self.enabled() and http["on"]:
            http["token"] = http_token(self.state)
        return {"enabled": self.enabled(), "command": command[0] if command else "", "args": command[1:], "http": http}
