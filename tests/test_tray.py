"""Windows tray behavior that must hold even when the shell is unavailable."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from povforge.gui import server
from povforge.gui.tray import Tray, status_text


@pytest.fixture
def tray():
    app = SimpleNamespace(prefs={"lang": "zh"}, job=SimpleNamespace(state="idle", busy=False),
                          busy=Mock(return_value=False), quit=Mock())
    tray = Tray(app, Mock())
    tray.forms = SimpleNamespace(CloseReason=SimpleNamespace(UserClosing="user"),
                                 FormWindowState=SimpleNamespace(Normal=0, Minimized=1), MessageBox=Mock())
    tray.available = True
    return tray


def test_close_hides_without_quitting_and_does_not_expire_on_a_stale_beacon(tray):
    event = SimpleNamespace(Cancel=False, CloseReason="user")
    tray.on_closing(tray.form, event)
    assert event.Cancel
    tray.form.Hide.assert_called_once()
    tray.app.quit.assert_not_called()
    tray.app.window = SimpleNamespace(tray_available=True, poll=lambda: None)
    tray.app.last_seen, tray.app.bye_at = 1, 2
    assert not server.App.quit_reason(tray.app, 10000)
    tray.app.window.poll = lambda: 0
    assert server.App.quit_reason(tray.app, 10000) == "window closed"


@pytest.mark.parametrize("reason,enabled,available,exiting", [
    ("shutdown", True, True, False), ("user", False, True, False),
    ("user", True, False, False), ("user", True, True, True),
])
def test_real_closes_are_not_intercepted(tray, reason, enabled, available, exiting):
    event = SimpleNamespace(Cancel=False, CloseReason=reason)
    tray.app.prefs["close_to_tray"] = enabled
    tray.available, tray.exiting = available, exiting
    tray.on_closing(tray.form, event)
    assert not event.Cancel
    tray.form.Hide.assert_not_called()


def test_exit_protects_running_work_and_quits_once_when_idle(tray):
    tray.app.busy.return_value = True
    tray.exit()
    tray.form.Show.assert_called_once()
    tray.forms.MessageBox.Show.assert_called_once()
    tray.app.quit.assert_not_called()
    assert not tray.exiting
    tray.app.busy.return_value = False
    tray.exit()
    tray.exit()
    tray.app.quit.assert_called_once()
    assert tray.exiting


def test_folder_uses_current_output_and_never_opens_a_file(tray, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(server, "open_path", opened.append)
    output = tmp_path / "成片"
    tray.app.prefs["output"] = str(output)
    tray.open_videos()
    assert opened == [str(output.resolve())] and output.is_dir()
    file = output / "movie.mp4"
    file.touch()
    tray.app.prefs["output"] = str(file)
    tray.open_videos()
    assert len(opened) == 1
    tray.forms.MessageBox.Show.assert_called_once()


def test_status_tracks_recording_even_with_auto_enabled(tray):
    tray.app.prefs["auto_mm"] = True
    assert "官匹" in status_text(tray.app, False)
    tray.app.job = SimpleNamespace(state="running", stage="record", busy=True)
    assert status_text(tray.app, False) == "正在录制"
    assert status_text(tray.app, True) == "Recording"
    tray.app.job.stage = "compose"
    assert "视频" in status_text(tray.app, False)


def test_tray_disposes_remaining_resources_after_a_shell_error(tray):
    icon, menu, image = Mock(), Mock(), Mock()
    icon.Dispose.side_effect = RuntimeError('shell closed')
    tray.icon, tray.menu, tray.image = icon, menu, image
    tray.dispose()
    tray.dispose()
    assert not tray.available and tray.icon is tray.menu is tray.image is None
    for resource in (icon, menu, image):
        resource.Dispose.assert_called_once()


@pytest.mark.parametrize('output', [None, ''])
def test_unset_output_never_opens_the_process_working_folder(tray, output, monkeypatch):
    monkeypatch.setattr(server, 'open_path', lambda *_: pytest.fail('unexpected directory'))
    tray.app.prefs['output'] = output
    tray.open_videos()
    tray.forms.MessageBox.Show.assert_called_once()
