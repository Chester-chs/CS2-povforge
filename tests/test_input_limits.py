"""Bounds on what the app unpacks, accepts over HTTP, waits for and installs."""

import bz2
import gzip
import hashlib
import http.client
import io
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import demo, hlae
from povforge.gui import server, updater
from test_gui import _Resp, _wait
from test_gui_security import http_app, session_token  # noqa: F401  (fixture)


# --- compressed demos -----------------------------------------------------------

def packed(tmp_path, suffix: str, size: int) -> Path:
    data = b"\0" * size
    path = tmp_path / ("match.dem" + suffix)
    if suffix == ".zst":
        import zstandard
        path.write_bytes(zstandard.ZstdCompressor().compress(data))
    else:
        path.write_bytes((gzip.compress if suffix == ".gz" else bz2.compress)(data))
    return path


@pytest.mark.parametrize("suffix", [".gz", ".bz2", ".zst"])
def test_demo_that_unpacks_past_the_limit_is_refused_and_leaves_nothing(tmp_path, monkeypatch, suffix):
    monkeypatch.setattr(demo, "MAX_UNPACKED_BYTES", 64 * 1024, raising=False)
    archive = packed(tmp_path, suffix, 5 * 1024 * 1024)
    work = tmp_path / "work"
    with pytest.raises(RuntimeError, match="larger than"):
        demo.prepare_demo(archive, work)
    assert [p for p in work.rglob("*") if p.is_file()] == []
    assert not (tmp_path / ".povforge-demos").exists(), "a refused demo is not tried again elsewhere"


@pytest.mark.parametrize("suffix", [".gz", ".bz2", ".zst"])
def test_demo_within_the_limit_still_unpacks(tmp_path, monkeypatch, suffix):
    monkeypatch.setattr(demo, "MAX_UNPACKED_BYTES", 64 * 1024, raising=False)
    archive = packed(tmp_path, suffix, 64 * 1024)
    assert demo.prepare_demo(archive, tmp_path / "work").stat().st_size == 64 * 1024


def test_zstd_demo_stored_as_several_frames_unpacks_completely(tmp_path):
    import zstandard
    archive = tmp_path / "match.dem.zst"
    pack = zstandard.ZstdCompressor().compress
    archive.write_bytes(pack(b"a" * 1000) + pack(b"b" * 2000) + pack(b"c" * 3000))
    assert demo.prepare_demo(archive, tmp_path / "work").read_bytes() == b"a" * 1000 + b"b" * 2000 + b"c" * 3000


def test_unpack_failure_names_its_cause(tmp_path, monkeypatch):
    archive = packed(tmp_path, ".gz", 1024)

    def full(path, target, *args):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(demo, "_unpack_archive", full)
    with pytest.raises(RuntimeError, match="No space left on device") as raised:
        demo.prepare_demo(archive, tmp_path / "work")
    assert isinstance(raised.value.__cause__, OSError)


# --- local HTTP server ----------------------------------------------------------

def raw_post(authority, headers, body=b"", pause=0.0):
    host, port = authority.split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=5)
    try:
        conn.putrequest("POST", "/api/preflight")
        for key, value in headers.items():
            conn.putheader(key, value)
        conn.endheaders()
        if body:
            time.sleep(pause)
            conn.send(body)
            time.sleep(pause)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


@pytest.mark.parametrize("length", ["-1", "abc", "99999999999"])
def test_request_with_an_impossible_body_length_is_refused_without_reading_it(http_app, length):
    _, _, authority, request = http_app
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request), "Content-Length": length}
    status, body = raw_post(authority, headers)
    assert status == 413 and b"error" in body


def test_rejected_request_with_a_body_is_answered_not_reset(http_app):
    _, _, authority, _ = http_app
    body = b"x" * 1_000_000      # unread, this much makes Windows reset the connection
    for _ in range(40):
        status, _ = raw_post(authority, {"Content-Length": str(len(body))}, body)
        assert status == 403


def test_rejected_request_cannot_hold_a_thread_by_sending_slowly(http_app, monkeypatch):
    monkeypatch.setattr(server, "REJECTED_BODY_SECONDS", 0.6)
    _, _, authority, _ = http_app
    host, port = authority.split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=10)
    stop = threading.Event()

    def trickle():
        while not stop.wait(0.2):
            try:
                conn.send(b"x")
            except OSError:
                return
    try:
        conn.putrequest("POST", "/api/preflight")
        conn.putheader("Content-Length", "1000000")
        conn.endheaders()
        sender = threading.Thread(target=trickle, daemon=True)
        began = time.monotonic()
        sender.start()
        response = conn.getresponse()
        assert response.status == 403
        assert time.monotonic() - began < 3, "each byte must not buy the sender more time"
    finally:
        stop.set()
        conn.close()


@pytest.mark.parametrize("pause", [0, 0.03])     # the body right behind the headers, or a moment later
def test_chunked_request_is_refused_instead_of_leaving_its_body_on_the_connection(http_app, pause):
    _, _, authority, request = http_app
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request),
               "Transfer-Encoding": "chunked"}
    status, body = raw_post(authority, headers, b"2\r\n{}\r\n0\r\n\r\n", pause)
    assert status == 411 and b"Content-Length" in body


def test_cancel_treats_an_unknown_game_state_as_still_open(monkeypatch, tmp_path):
    from povforge import settings_guard
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    job = server.Job()
    job.proc = SimpleNamespace(pid=4242, poll=lambda: 0)
    job.state = "running"

    def stuck():
        raise subprocess.TimeoutExpired("tasklist", 15)
    monkeypatch.setattr(server.sys, "platform", "win32")
    monkeypatch.setattr(server.subprocess, "run", lambda args, **kwargs: None)
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    monkeypatch.setattr(hlae, "running_processes", stuck)
    monkeypatch.setattr(settings_guard, "owned_by", lambda pid: True)
    restored = []
    monkeypatch.setattr(settings_guard, "restore", lambda: restored.append(1))
    job.cancel()
    assert not restored, "settings are not put back while the game may still be open"
    assert any("still open" in line for line in job.snapshot()["lines"])


@pytest.mark.parametrize("error", [ConnectionAbortedError, ConnectionResetError, BrokenPipeError])
def test_video_stream_ends_quietly_when_the_player_goes_away(tmp_path, error):
    movie = tmp_path / "clip.mp4"
    movie.write_bytes(b"x" * 200_000)
    handler_type = server.make_handler(SimpleNamespace())
    handler = handler_type.__new__(handler_type)
    handler.headers = {}
    handler.request_version = "HTTP/1.1"
    handler.requestline = "GET /api/library/video HTTP/1.1"
    handler.client_address = ("127.0.0.1", 1)
    handler.log_request = lambda *args: None
    sent = io.BytesIO()

    class Gone(io.BytesIO):
        def write(self, data):
            if b"x" * 100 in data:
                raise error("the player closed the connection")
            return sent.write(data)
    handler.wfile = Gone()
    handler._video(movie)
    assert b"200" in sent.getvalue()


def test_inspection_count_survives_many_threads():
    app = SimpleNamespace()
    seen = []
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        def work():
            for _ in range(3000):
                with server.inspecting(app):
                    pass
        with server.inspecting(app):
            seen.append(app.inspecting)
            threads = [threading.Thread(target=work) for _ in range(8)]
            [t.start() for t in threads]
            [t.join() for t in threads]
            seen.append(app.inspecting)
    finally:
        sys.setswitchinterval(interval)
    assert seen == [1, 1] and app.inspecting == 0


def test_inspection_count_is_released_when_the_work_fails():
    app = SimpleNamespace(inspecting=0)
    with pytest.raises(ValueError):
        with server.inspecting(app):
            raise ValueError("bad demo")
    assert app.inspecting == 0


# --- updates --------------------------------------------------------------------

def blocked_api(monkeypatch, payload=b"installer", sums=None):
    """GitHub's API is unreachable: only the release page and its files answer."""
    tag = "v9.9.9"
    listing = sums if sums is not None else f"{hashlib.sha256(payload).hexdigest()}  PovForge-Setup.exe\n"
    asked = []

    def fake_urlopen(req, timeout=0):
        url = req.full_url if hasattr(req, "full_url") else req
        asked.append(url)
        if url == updater.RELEASES_API:
            raise urllib.error.HTTPError(url, 403, "rate limit exceeded", {}, None)
        if url == updater.RELEASES_PAGE:
            return _Resp(b"", "https://github.com/Chester-chs/CS2-povforge/releases/tag/" + tag)
        if url == f"{updater.DOWNLOADS}{tag}/SHA256SUMS.txt":
            if listing is False:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return _Resp(listing.encode())
        if url == f"{updater.DOWNLOADS}{tag}/PovForge-Setup.exe":
            return _Resp(payload)
        raise AssertionError("unexpected download: " + url)
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return asked


def an_updater(monkeypatch):
    ran, opened, quit_ = [], [], []
    monkeypatch.setattr(updater, "can_self_update", lambda: True)
    monkeypatch.setattr(updater, "run_installer", lambda p: ran.append(p.read_bytes()))
    monkeypatch.setattr(server.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    up = updater.Updater("0.8.4", busy=lambda: False, quit_app=lambda: quit_.append(1))
    return up, ran, opened, quit_


def install_by_installer(up):
    up.check()
    up.info["zip"] = ""         # the installer path, not the file-by-file update
    up.install()


def test_release_found_without_the_api_still_carries_its_checksum(monkeypatch):
    blocked_api(monkeypatch)
    info = updater.latest_release()
    assert info["version"] == "9.9.9" and info["sha256"] == hashlib.sha256(b"installer").hexdigest()


def test_installer_found_without_the_api_is_checked_before_it_runs(monkeypatch):
    blocked_api(monkeypatch)
    up, ran, opened, quit_ = an_updater(monkeypatch)
    install_by_installer(up)
    state = _wait(up, ("installing", "error"), also=lambda: bool(quit_) or up.status()["state"] == "error")
    assert state["state"] == "installing" and ran == [b"installer"] and not opened


def test_installer_that_differs_from_the_published_checksum_never_runs(monkeypatch):
    blocked_api(monkeypatch, sums="0" * 64 + "  PovForge-Setup.exe\n")
    up, ran, _, _ = an_updater(monkeypatch)
    install_by_installer(up)
    state = _wait(up, ("error",))
    assert state["state"] == "error" and "checksum" in state["error"] and not ran


@pytest.mark.parametrize("sums", [False, "", "not a checksum list", "abc  PovForge-Setup.exe\n",
                                  "0" * 64 + "  SomethingElse.exe\n"])
def test_installer_without_a_usable_checksum_is_not_run_and_the_page_opens(monkeypatch, sums):
    asked = blocked_api(monkeypatch, sums=sums)
    up, ran, opened, quit_ = an_updater(monkeypatch)
    install_by_installer(up)
    state = _wait(up, ("error",))
    assert state["state"] == "error" and "release page" in state["error"]
    assert not ran and not quit_
    assert opened == ["https://github.com/Chester-chs/CS2-povforge/releases/tag/v9.9.9"]
    assert f"{updater.DOWNLOADS}v9.9.9/PovForge-Setup.exe" not in asked, "nothing unverifiable is downloaded"


def test_release_workflow_publishes_the_checksum_list():
    workflow = (Path(server.__file__).parents[2] / ".github/workflows/windows-app.yml").read_text(encoding="utf-8")
    release = [line for line in workflow.splitlines() if 'gh release create "$env:TAG"' in line]
    assert len(release) == 1 and "SHA256SUMS.txt" in release[0]
    assert "Get-FileHash" in workflow and "PovForge-Setup.exe" in workflow


# --- other programs -------------------------------------------------------------

def test_process_listing_fallback_cannot_wait_forever(monkeypatch):
    calls = []

    def unavailable():
        raise OSError("no access")

    def run(args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(stdout='"cs2.exe","1","Console","1","1 K"\n')
    monkeypatch.setattr(hlae.sys, "platform", "win32")
    monkeypatch.setattr(hlae, "_process_names_win32", unavailable)
    monkeypatch.setattr(hlae.subprocess, "run", run)
    assert hlae.running_processes() == {"cs2.exe"}
    assert calls and all(0 < kwargs.get("timeout", 0) <= 30 for kwargs in calls)


def test_closing_a_stuck_game_cannot_wait_forever(monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        raise subprocess.TimeoutExpired(args, kwargs.get("timeout"))
    monkeypatch.setattr(hlae, "running_processes", lambda: {"cs2.exe"})
    monkeypatch.setattr(hlae.subprocess, "run", run)
    monkeypatch.setattr(hlae.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="CS2 is still open"):
        hlae._put_settings_back(False)
    assert calls and calls[0][0][0] == "taskkill" and 0 < calls[0][1].get("timeout", 0) <= 30
