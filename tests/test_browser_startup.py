"""Windows can briefly lock Chromium's port file while publishing its endpoint."""
from pathlib import Path

import pytest

from povforge import cdp


def fake_browser(tmp_path, monkeypatch, outcomes):
    profile = tmp_path/'browser-profile'
    profile.mkdir()
    (profile/'DevToolsActivePort').write_text('pending')
    class Process:
        terminated = False
        def poll(self):
            return 0 if self.terminated else None
        def terminate(self):
            self.terminated = True
        def wait(self, timeout):
            return 0
    proc = Process()
    monkeypatch.setattr(cdp, 'find_browser', lambda: Path('fake-browser.exe'))
    monkeypatch.setattr(cdp.tempfile, 'mkdtemp', lambda **kwargs: str(profile))
    monkeypatch.setattr(cdp.subprocess, 'Popen', lambda *args, **kwargs: proc)
    reads = []
    def read(path, *args, **kwargs):
        reads.append(path)
        result = outcomes[min(len(reads)-1, len(outcomes)-1)]
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(Path, 'read_text', read)
    # Advance both clocks: this also reproduces bounded startup on the old loop.
    counter = iter(n/10 for n in range(100))
    monkeypatch.setattr(cdp.time, 'time', lambda: next(counter))
    monkeypatch.setattr(cdp.time, 'monotonic', lambda: next(counter))
    monkeypatch.setattr(cdp.time, 'sleep', lambda _: None)
    return proc, profile, reads


def test_startup_retries_file_lock_partial_and_invalid_port_then_uses_one_snapshot(tmp_path, monkeypatch):
    outcomes = [PermissionError('sharing violation'), '9222\n', 'bad\n/devtools/browser/id\n',
                '9222\n/devtools/browser/id\n', PermissionError('must not reread')]
    proc, profile, reads = fake_browser(tmp_path, monkeypatch, outcomes)
    monkeypatch.setattr(cdp, 'WebSocket', lambda *a, **k: (_ for _ in ()).throw(ConnectionRefusedError()))
    with cdp.Browser(timeout=2) as browser:
        assert browser.port == 9222
        assert len(reads) == 4
    assert proc.terminated and not profile.exists()


def test_running_private_browser_gets_a_graceful_close_before_termination(tmp_path, monkeypatch):
    proc, profile, _ = fake_browser(tmp_path, monkeypatch, ['9233\n/devtools/browser/owned\n'])
    order = []
    monkeypatch.setattr(cdp.Browser, '_quit_through_devtools', lambda self: order.append('close'))

    def wait(timeout):
        order.append('exited')
        proc.terminated = True
        return 0

    proc.wait = wait
    proc.terminate = lambda: pytest.fail('a cooperative browser must exit on its own')
    with cdp.Browser():
        pass
    assert order == ['close', 'exited'] and not profile.exists()


def test_hung_browser_still_releases_its_profile(tmp_path, monkeypatch):
    proc, profile, _ = fake_browser(tmp_path, monkeypatch, ['9233\n/devtools/browser/owned\n'])
    order = []
    monkeypatch.setattr(cdp.Browser, '_quit_through_devtools', lambda self: order.append('close'))

    def wait(timeout):
        if proc.terminated:
            order.append('terminated')
            return 0
        order.append('timeout')
        raise cdp.subprocess.TimeoutExpired('browser', timeout)

    proc.wait = wait
    with cdp.Browser():
        pass
    assert order == ['close', 'timeout', 'terminated'] and not profile.exists()


def test_large_screenshot_is_read_in_bounded_chunks_with_the_next_frame_intact():
    import struct
    from unittest.mock import Mock

    payload = b'x' * (256 * 1024 + 11)
    ws = cdp.WebSocket.__new__(cdp.WebSocket)
    ws.buf = bytearray(b'\x81\x7f' + struct.pack('>Q', len(payload)))
    ws.sock = Mock()
    data = payload + b'\x81\x02ok'
    ws.sock.recv.side_effect = [data[i:i+8192] for i in range(0, len(data), 8192)]
    assert ws.recv() == payload.decode()
    assert ws.recv() == 'ok'
    assert max(c.args[0] for c in ws.sock.recv.call_args_list) <= 65536


def test_browser_that_hands_over_to_another_process_is_used_and_asked_to_quit(tmp_path, monkeypatch):
    """Edge can start the real browser as another process and exit with 0 at once. That
    was read as "did not start", and the real browser stayed behind in the background."""
    proc, profile, _ = fake_browser(tmp_path, monkeypatch, ['pending', '9222\n/devtools/browser/id\n'])
    proc.terminated = True                      # the process started here has already gone
    asked = []
    monkeypatch.setattr(cdp.Browser, '_quit_through_devtools', lambda self: asked.append(self.port))
    with cdp.Browser(timeout=2) as browser:
        assert browser.port == 9222
        assert asked == []
    assert asked == [9222] and not profile.exists()


def test_browser_that_fails_to_start_is_reported_at_once(tmp_path, monkeypatch):
    proc, profile, reads = fake_browser(tmp_path, monkeypatch, ['pending'])
    proc.poll = lambda: 1
    monkeypatch.setattr(cdp.Browser, '_quit_through_devtools', lambda self: pytest.fail('there is no browser to ask'))
    with pytest.raises(RuntimeError, match='did not start'):
        cdp.Browser(timeout=30)
    assert len(reads) == 1 and not profile.exists()


def test_persistent_port_file_lock_times_out_and_cleans_up(tmp_path, monkeypatch):
    proc, profile, _ = fake_browser(tmp_path, monkeypatch, [PermissionError('locked')])
    with pytest.raises(RuntimeError, match='did not start'):
        cdp.Browser(timeout=.3)
    assert proc.terminated and not profile.exists()


def test_failed_process_creation_releases_the_isolated_profile(tmp_path, monkeypatch):
    _, profile, _ = fake_browser(tmp_path, monkeypatch, ['not started'])
    monkeypatch.setattr(cdp.subprocess, 'Popen', lambda *a, **k: (_ for _ in ()).throw(OSError('missing browser')))
    with pytest.raises(OSError, match='missing browser'):
        cdp.Browser()
    assert not profile.exists()


def test_close_uses_the_original_browser_endpoint_only_once(tmp_path, monkeypatch):
    from unittest.mock import Mock
    proc, profile, _ = fake_browser(tmp_path, monkeypatch, ['9222\n/devtools/browser/session-id\n'])
    proc.terminated = True
    ws = Mock()
    open_socket = Mock(return_value=ws)
    monkeypatch.setattr(cdp, 'WebSocket', open_socket)
    monkeypatch.setattr(cdp.urllib.request, 'urlopen', lambda *a, **k: pytest.fail('must not rediscover a reused port'))
    browser = cdp.Browser()
    browser.close()
    browser.close()
    open_socket.assert_called_once_with('ws://127.0.0.1:9222/devtools/browser/session-id', timeout=5)
    ws.send.assert_called_once()
    ws.close.assert_called_once()
    assert not profile.exists()


def test_failed_inspection_handshake_closes_the_socket(monkeypatch):
    from unittest.mock import Mock
    sock = Mock()
    sock.recv.return_value = b'HTTP/1.1 404 Not Found\r\n\r\n'
    monkeypatch.setattr(cdp.socket, 'create_connection', lambda *a, **k: sock)
    with pytest.raises(ConnectionError):
        cdp.WebSocket('ws://127.0.0.1:9222/devtools/page/mock')
    sock.close.assert_called_once()
