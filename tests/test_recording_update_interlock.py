"""An update cannot take the application away from a capture, in either order."""
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from povforge.gui import server, updater


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "profile"))
    prefs = server.load_prefs()
    prefs.update(output=str(tmp_path / "output"), demo_folders=[], demo_files=[],
                 auto_mm=False, by_player=False, agent_access=False, agent_http=False)
    monkeypatch.setattr(server, "load_prefs", lambda: prefs)
    monkeypatch.setattr(server.App, "_check_update", lambda app: None)
    monkeypatch.setattr(server, "screen_size", lambda: None)
    monkeypatch.setattr(updater, "can_self_update", lambda: False)
    instance = server.App()
    instance.updater.state = "downloading"
    monkeypatch.setattr(instance.job, "_launch", lambda *a: pytest.fail("no real recording"))
    try:
        yield instance
    finally:
        instance.auto.close()
        instance.agent.close()


def enqueue(app, *, held=False):
    return app.queue.add("fixture.dem", "1", "Example", [1], "Mirage", hold=held)


@pytest.mark.parametrize("before_job_start", [True, False])
def test_reserved_and_preparing_capture_both_defer_installer(app, monkeypatch, before_job_start):
    entered, release = threading.Event(), threading.Event()
    real_start = app.job.start

    def block():
        entered.set()
        assert release.wait(8)

    def start(*args):
        if before_job_start:
            block()
        real_start(*args)

    def prepare(*args):
        if not before_job_start:
            block()

    monkeypatch.setattr(app.job, "start", start)
    monkeypatch.setattr(app.job, "_launch", prepare)
    with ThreadPoolExecutor(2) as pool:
        capture = pool.submit(enqueue, app)
        try:
            assert entered.wait(5)
            install = pool.submit(app.updater._begin_install)
            assert not install.result(timeout=4)
            assert app.updater.status()["busy"] == "recording"
        finally:
            release.set()
        assert capture.result()["state"] == "running"
    assert not app.updater._begin_install()  # child active after preparation


@pytest.mark.parametrize("entry", ["add", "resume", "direct", "idle_callback"])
def test_install_reservation_blocks_all_recording_entries(app, monkeypatch, entry):
    seen = []
    monkeypatch.setattr(app.job, "_launch", lambda *a: seen.append("spawn"))
    if entry in ("resume", "idle_callback"):
        enqueue(app, held=True)
    assert app.updater._begin_install()
    if entry == "direct":
        with pytest.raises(RuntimeError, match="updat|install"):
            app.job.start({"id": 1, "name": "manual", "path": "fixture.dem", "steamid": "1"}, app.prefs)
    else:
        if entry == "add":
            enqueue(app)
        elif entry == "resume":
            app.queue.resume()
        else:
            app.queue.paused = False
            app.queue._start_next()
        snapshot = app.queue.snapshot()
        assert snapshot["paused"] and snapshot["items"][0]["state"] == "queued"
    assert not seen and not app.job.busy
    assert app.updater.status()["state"] == "installing"
    if entry != "direct":
        app.updater.state = "error"  # installer did not start; a retry is now safe
        app.queue.resume()
        assert seen == ["spawn"]


def test_no_gap_after_last_busy_check(app, monkeypatch):
    """Hold the updater after checking idle but before publishing 'installing'."""
    checked, release, asked = threading.Event(), threading.Event(), threading.Event()
    launches = []
    monkeypatch.setattr(app.job, "_launch", lambda *a: launches.append("spawn"))
    original = app.updater.busy

    def checking():
        result = original()
        checked.set()
        assert release.wait(8)
        return result

    def submit():
        asked.set()
        return enqueue(app)

    monkeypatch.setattr(app.updater, "busy", checking)
    with ThreadPoolExecutor(2) as pool:
        install = pool.submit(app.updater._begin_install)
        try:
            assert checked.wait(5)
            recording = pool.submit(submit)
            assert asked.wait(4)
        finally:
            release.set()
        assert install.result(timeout=5)
        assert recording.result(timeout=5)["state"] == "queued"
    assert launches == []


def test_failed_recording_preparation_releases_the_reservation(app, monkeypatch):
    def failed(*args):
        raise OSError("temporary preflight failure")

    monkeypatch.setattr(app.job, "_launch", failed)
    assert enqueue(app)["state"] == "error"
    assert app.updater._begin_install()


def test_assistant_preflight_is_reserved_and_failure_is_not_reported_as_started(app, monkeypatch):
    from povforge import preflight
    from povforge.agent import service

    enqueue(app, held=True)
    monkeypatch.setattr(app.setup, "status", lambda: {})
    monkeypatch.setattr(preflight, "environment", lambda status: [])
    seen = []

    def checking(*args):
        seen.append(app.updater._begin_install())
        return []

    def failed(*args):
        raise OSError("failed to spawn")

    monkeypatch.setattr(server, "recording_storage", checking)
    monkeypatch.setattr(app.job, "_launch", failed)
    with pytest.raises(service.AgentError):
        service.start(app)
    assert seen == [False]
    assert app.job.state == "error"
    assert app.updater._begin_install()
