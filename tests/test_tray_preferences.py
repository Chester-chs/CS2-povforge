"""Close-to-tray preference, native availability and the General settings switch."""
import json
from types import SimpleNamespace

import pytest

from povforge import cdp
from povforge.gui import server
from test_gui_security import http_app, session_token
from test_workspace_browser import workspace_site


def test_close_to_tray_defaults_for_new_and_upgraded_installs(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    assert server.load_prefs()["close_to_tray"] is True
    server.save_prefs({"lang": "en"})
    assert server.load_prefs()["close_to_tray"] is True
    for value in (None, 0, "false", [], {}):
        server.save_prefs({"close_to_tray": value})
        assert server.load_prefs()["close_to_tray"] is True


def test_close_to_tray_is_a_saved_boolean_not_a_capability(http_app, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    app, _, authority, request = http_app
    app.prefs = server.load_prefs()
    app.update = app.screen = None
    app.setup = app.auto = SimpleNamespace(status=dict)
    app.job = app.queue = SimpleNamespace(snapshot=dict)
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request)}

    def save(value):
        return request("/api/prefs", "POST", headers, json.dumps({"close_to_tray": value}))

    assert json.loads(request("/api/state")[1])["tray_available"] is False
    app.window = SimpleNamespace(tray_available=True)
    assert save(False)[0] == 200
    for invalid in (None, 1, "true", [], {}):
        assert save(invalid)[0] == 400
    assert server.load_prefs()["close_to_tray"] is app.prefs["close_to_tray"] is False
    assert json.loads(request("/api/state")[1])["tray_available"] is True
    with monkeypatch.context() as patch:
        def full_disk(_prefs):
            raise OSError("full disk")
        patch.setattr(server, "save_prefs", full_disk)
        assert save(True)[0] == 500
    assert server.load_prefs()["close_to_tray"] is app.prefs["close_to_tray"] is False
    assert save(True)[0] == 200
    assert server.load_prefs()["close_to_tray"] is True


@pytest.mark.skipif(cdp.find_browser() is None, reason="Edge or Chrome required")
def test_tray_switch_follows_the_native_window_and_survives_reload(workspace_site):
    url, state = workspace_site
    with cdp.Browser(size=(1024, 720)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("Alpine.$data(document.body).booted", 15)
            page.evaluate("window.app=Alpine.$data(document.body); app.openSettings('general')", await_promise=True)
            page.evaluate("window.toggle=document.getElementById('close-to-tray')")
            assert page.evaluate("!toggle.checkVisibility()")
            state["tray_available"] = True
            page.evaluate("app.refresh()", await_promise=True)
            assert page.wait_for("toggle.checkVisibility() && toggle.checked", 5)
            assert "关闭窗口时收起到托盘" in page.evaluate("toggle.labels[0].innerText")
            page.evaluate("toggle.click(); app.prefsWrite", await_promise=True)
            assert state["prefs"]["close_to_tray"] is False
            page.call("Page.reload", ignoreCache=True)
            assert page.wait_for("Alpine.$data(document.body).booted", 15)
            page.evaluate("window.app=Alpine.$data(document.body); app.lang='en'; app.openSettings('general')",
                          await_promise=True)
            page.evaluate("window.toggle=document.getElementById('close-to-tray')")
            assert page.wait_for("toggle.checkVisibility() && !toggle.checked", 5)
            assert "tray" in page.evaluate("toggle.labels[0].innerText")
            page.evaluate("toggle.click(); app.prefsWrite", await_promise=True)
            assert state["prefs"]["close_to_tray"] is True
        finally:
            page.close()
