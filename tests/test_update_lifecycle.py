"""Offline updates with a fake installer, application, and release service."""
import hashlib
import io
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest

from povforge import selfupdate
from povforge.gui import updater


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    monkeypatch.delenv("POVFORGE_PLACEHOLDER", raising=False)
    monkeypatch.setattr(updater, "app_dir", lambda: tmp_path)
    monkeypatch.setattr(selfupdate, "app_dir", lambda: tmp_path / "fake-install")
    monkeypatch.setattr(updater, "can_self_update", lambda: True)
    monkeypatch.setattr(updater.time, "sleep", lambda _: None)
    monkeypatch.setattr(updater, "run_installer", lambda _: pytest.fail("unexpected installation"))
    monkeypatch.setattr(selfupdate, "apply", lambda *a, **kw: pytest.fail("unexpected update helper"))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: pytest.fail("unexpected network"))
    instance = updater.Updater("1.0", lambda: False, lambda: pytest.fail("unexpected quit"))
    instance.info = {"version": "2.0", "setup": "https://example.invalid/setup.exe",
                     "sha256": hashlib.sha256(b"fixture").hexdigest(), "size": 7}
    return instance


@pytest.mark.parametrize("expected", ["available", "error"])
def test_concurrent_checks_share_one_release_lookup(client, monkeypatch, expected):
    entered, finish, waiting = threading.Event(), threading.Event(), threading.Event()
    calls = []
    wait_for = client.checked.wait_for

    def wait(predicate):
        waiting.set()
        return wait_for(predicate, timeout=5)

    def release():
        calls.append(1)
        entered.set()
        assert finish.wait(5)
        if expected == "error":
            raise OSError("offline")
        return client.info

    monkeypatch.setattr(updater, "latest_release", release)
    monkeypatch.setattr(client.checked, "wait_for", wait)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(client.check)
        assert entered.wait(3)
        second = pool.submit(client.check)
        try:
            assert waiting.wait(3)
        finally:
            finish.set()
        assert first.result() == second.result()
        assert first.result()["state"] == expected
        assert calls == [1]


@pytest.mark.parametrize("delta", [True, False])
def test_recording_started_during_download_defers_installation(client, monkeypatch, tmp_path, delta):
    client.state = "downloading"

    def prepare(*args, **kw):
        client.busy = lambda: "recording"
        return {"version": "2.0", "changed": [], "bytes": 0}

    def download(*args, **kw):
        client.busy = lambda: "recording"
        response = io.BytesIO(b"fixture")
        response.headers = {"Content-Length": "7"}
        return response

    if delta:
        client.info.update(zip="fixture.zip", manifest_sha256="a" * 64)
    monkeypatch.setattr(selfupdate, "prepare", prepare)
    monkeypatch.setattr(urllib.request, "urlopen", download)
    monkeypatch.setattr(updater.tempfile, "tempdir", str(tmp_path))
    client._work()
    status = client.status()
    assert (status["state"], status["error"], status["busy"]) == ("available", "busy", "recording")
    assert not list(tmp_path.glob("*update-*"))


def test_failed_quit_after_delta_launch_does_not_start_a_second_installer(client, monkeypatch):
    client.info.update(zip="fixture.zip", manifest_sha256="a" * 64)
    monkeypatch.setattr(selfupdate, "prepare", lambda *a, **kw: {"version": "2.0", "changed": [], "bytes": 0})
    monkeypatch.setattr(selfupdate, "apply", lambda *a, **kw: None)
    monkeypatch.setattr(client, "_full", lambda *_: pytest.fail("second installer"))

    def quit_failed():
        raise RuntimeError("cannot close")

    client.quit_app = quit_failed
    client._work()
    assert "cannot close" in client.status()["error"]
    assert client.install()["state"] == "installing"


def test_noninstalled_copy_cannot_run_the_installer(client, monkeypatch, tmp_path):
    def download(*args, **kw):
        response = io.BytesIO(b"fixture")
        response.headers = {}
        return response

    monkeypatch.setattr(updater.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(urllib.request, "urlopen", download)
    monkeypatch.setattr(updater, "can_self_update", lambda: False)
    assert not client.status()["can_install"]
    client._work()
    assert client.status()["state"] == "error"
    assert not list(tmp_path.glob("*update-*"))


@pytest.mark.parametrize("failure", ["construct", "start"])
def test_failed_download_thread_can_retry_without_stuck_progress(client, monkeypatch, failure):
    release = client.info
    client.state = "available"
    client.total_mb, client.done_mb, client.fraction = 30, 12, .4
    calls = []

    class Worker:
        def __init__(self, target, **kwargs):
            self.target = target
            if failure == "construct":
                raise RuntimeError("cannot create worker")

        def start(self):
            if failure == "start":
                raise RuntimeError("cannot start worker")
            self.target()

    monkeypatch.setattr(updater, "latest_release", lambda: release)
    monkeypatch.setattr(updater.threading, "Thread", Worker)
    monkeypatch.setattr(client, "_work", lambda: calls.append("download"))
    status = client.install()
    assert status["state"] == "error" and "worker" in status["error"]
    assert status["fraction"] == -1 and status["total_mb"] == status["done_mb"] == 0
    assert not status["busy"] and not calls
    failure = None
    status = client.install()
    assert status["state"] == "downloading" and not status["error"]
    assert calls == ["download"]
