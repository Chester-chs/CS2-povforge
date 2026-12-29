"""The Windows shell keeps native controls available while the app page loads."""
import importlib
import sys
import json
import os
import socket
import subprocess
import time
import urllib.request
from types import SimpleNamespace

import pytest


def module():
    return importlib.import_module('povforge.gui.native_window')


@pytest.mark.parametrize('url', ['https://example.com/', 'http://localhost.evil:8000/',
                                'file:///C:/demo.html', 'http://127.0.0.1:8000/other'])
def test_native_shell_rejects_non_app_urls(url):
    with pytest.raises(ValueError):
        module().create(url)


def test_no_webview_runtime_keeps_browser_fallback(monkeypatch):
    native = module()
    monkeypatch.setattr(native.sys, 'platform', 'win32')
    monkeypatch.setattr(native, 'runtime_available', lambda: False)
    assert native.create('http://127.0.0.1:8765/') is None


@pytest.mark.parametrize('url', ['http://:ignored@127.0.0.1:8765/', 'http://@127.0.0.1:8765/'])
def test_even_empty_userinfo_is_not_the_native_root(monkeypatch, url):
    native = module()
    monkeypatch.setattr(native, 'runtime_available', lambda: False)
    with pytest.raises(ValueError):
        native.create(url)


@pytest.mark.parametrize('release,version', [('unknown', '120.0'), (394802, None), (394802, 120)])
def test_broken_runtime_metadata_falls_back_to_browser(monkeypatch, release, version):
    from contextlib import nullcontext
    native = module()
    monkeypatch.setattr(native.sys, 'platform', 'win32')
    fake = SimpleNamespace(HKEY_LOCAL_MACHINE=1, HKEY_CURRENT_USER=2,
                           OpenKey=lambda *args: nullcontext(None),
                           QueryValueEx=lambda key, name: (release if name == 'Release' else version, 1))
    monkeypatch.setitem(sys.modules, 'winreg', fake)
    assert not native.runtime_available()


def test_caption_messages_are_scoped_to_the_active_app_document():
    from povforge.gui.desktop_frame import DesktopFrame
    url = 'http://127.0.0.1:8765/'
    host = DesktopFrame(None, url)
    sent, forwarded = [], []
    host.core = SimpleNamespace(Source=url)
    host.user = SimpleNamespace(PostMessageW=lambda *args: sent.append(args), IsZoomed=lambda _: False)
    host._pywebview_message = lambda _, args: forwarded.append(args.WebMessageAsJson)
    def post(source, action):
        host._message(None, SimpleNamespace(Source=source, WebMessageAsJson=json.dumps('povforge:window:' + action)))
    post(url, 'close')
    host.active = True
    post('http://127.0.0.1:8766/', 'close')
    post(url + 'other', 'maximize')
    post(url, 'unknown')
    host.core.Source = 'https://example.org/'
    post(url, 'minimize')
    assert not sent
    host.core.Source = url
    post(url, 'minimize')
    host._message(None, SimpleNamespace(Source=url, WebMessageAsJson='["test","null",1]'))
    assert sent == [(None, 0x112, 0xf020, 0)]
    assert forwarded == ['["test","null",1]']


def test_native_maximize_hit_zone_invokes_on_pointer_release_inside():
    from ctypes import wintypes, memmove, sizeof
    from unittest.mock import Mock
    from povforge.gui import desktop_frame as frame
    host = frame.DesktopFrame(None, 'http://127.0.0.1:8765/')
    host.hwnd, host.max_hit = 1, 2
    cursor = wintypes.POINT(101, 8)
    bounds = wintypes.RECT(0, 0, 46, 38)
    host.user = Mock()
    host.user.GetCursorPos.side_effect = lambda out: memmove(out, bytes(cursor), sizeof(cursor))
    host.user.GetWindowRect.side_effect = lambda _, out: memmove(out, bytes(bounds), sizeof(bounds))
    def pointer(msg):
        host._wndproc(host.max_hit, msg, 9, 0, 2, 0)
    pointer(frame.WM_NCLBUTTONDOWN)
    host.user.SetCapture.assert_called_once_with(host.max_hit)
    pointer(frame.WM_LBUTTONUP)
    host.user.PostMessageW.assert_not_called()
    cursor.x = 23
    host.user.IsZoomed.return_value = False
    pointer(frame.WM_NCLBUTTONDOWN)
    pointer(frame.WM_LBUTTONUP)
    host.user.PostMessageW.assert_called_once_with(1, frame.WM_SYSCOMMAND, frame.COMMANDS['maximize'], 0)
    host.user.IsZoomed.return_value = True
    pointer(frame.WM_NCLBUTTONDOWN)
    pointer(frame.WM_LBUTTONUP)
    host.user.PostMessageW.assert_called_with(1, frame.WM_SYSCOMMAND, frame.COMMANDS['restore'], 0)


def test_closing_native_window_stops_counting_as_a_live_browser(monkeypatch):
    native = module()
    class Event:
        def __iadd__(self, callback):
            self.callback = callback
            return self
    closed = Event()
    window = SimpleNamespace(events=SimpleNamespace(closed=closed), destroy=lambda: closed.callback())
    host = native.NativeWindow(window, SimpleNamespace(), 'unused')
    assert host.pid > 0 and host.poll() is None
    host.close()
    assert host.poll() == 0


def test_fullscreen_removes_the_native_maximize_hit_zone_and_hover_state():
    from ctypes import wintypes, memmove, sizeof
    from unittest.mock import Mock
    from povforge.gui import desktop_frame as frame
    host = frame.DesktopFrame(None, 'http://127.0.0.1:8765/')
    host.hwnd, host.max_hit, host.active = 1, 2, True
    host.core, host.user, host.com, host.view = Mock(), Mock(), Mock(), Mock()
    host.view.ZoomFactor = 1
    host.user.GetDpiForWindow.return_value = 96
    host.user.IsZoomed.return_value = False
    host.core.ContainsFullScreenElement = False
    host.com.DefSubclassProc.return_value = 1
    bounds = wintypes.RECT(0, 0, 46, 38)
    host.user.GetWindowRect.side_effect = lambda _, out: memmove(out, bytes(bounds), sizeof(bounds))
    host._position_max_hit()
    point = 23 | (12 << 16)
    assert host._wndproc(1, frame.WM_NCHITTEST, 0, point, 1, 0) == 9
    host.hover = True
    host.core.ContainsFullScreenElement = True
    host._position_max_hit()
    assert host._wndproc(1, frame.WM_NCHITTEST, 0, point, 1, 0) == 1
    assert not host.hover


@pytest.mark.parametrize('user_closed', [False, True])
def test_failed_async_initialization_requests_fallback_but_user_close_does_not(user_closed):
    native = module()
    class Event:
        def __iadd__(self, callback):
            self.callback = callback
            return self
    closed = Event()
    window = SimpleNamespace(events=SimpleNamespace(closed=closed,
                             loaded=SimpleNamespace(wait=lambda timeout: False)),
                             destroy=lambda: closed.callback())
    # The engine returns from its loop after the host closes the failed window.
    engine = SimpleNamespace(start=lambda ready, **kwargs: ready())
    host = native.NativeWindow(window, engine, 'unused')
    if user_closed:
        host.close()
        host.run()
    else:
        with pytest.raises(RuntimeError, match='initialization'):
            host.run()
    assert host.poll() == 0


@pytest.mark.parametrize('custom', [False, True])
@pytest.mark.skipif(sys.platform != 'win32', reason='Windows native integration')
def test_real_native_host_loads_page_and_quits_with_server(tmp_path, custom):
    if not module().runtime_available():
        pytest.skip('WebView2 runtime unavailable')
    pytest.importorskip('webview')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    script = r'''
import ctypes, json, sys, time
from http.server import BaseHTTPRequestHandler
from types import SimpleNamespace
from povforge.gui import server, native_window, window_chrome
class App:
    def __init__(self):
        self.prefs = {"lang": "zh"}
        self.job = SimpleNamespace(state="idle", busy=False)
        self.references = SimpleNamespace(close=lambda: None)
        self.checker = SimpleNamespace(close=lambda: None)
        self.last_seen = time.time()
        self.bye_at = 0
        self.window = None
    def busy(self): return False
    quit_reason = server.App.quit_reason
def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            if self.path == '/':
                titlebar = '<header data-window-titlebar data-controls-ready>Probe title</header>' if sys.argv[2] == '1' else '<header data-window-titlebar></header>'
                body = ('<html><title>Native host probe</title><body>' + titlebar + 'Isolated fixture</body></html>').encode()
                ctype = 'text/html'
            elif self.path == '/probe':
                host = app.window
                if not isinstance(host, native_window.NativeWindow) or not host.window.events.loaded.is_set():
                    self.send_error(503); return
                if sys.argv[2] == '1' and not host.frame.active:
                    self.send_error(503); return
                marked = host.window.evaluate_js("document.documentElement.hasAttribute('data-native-frame')")
                toggled = False
                if marked:
                    hwnd = host.window.native.Handle.ToInt64()
                    from ctypes import wintypes
                    def size():
                        rect = wintypes.RECT(); ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
                        return rect.right-rect.left, rect.bottom-rect.top
                    before = size()
                    host.window.evaluate_js("window.povforgeWindowAction('minimize')")
                    for _ in range(30):
                        if ctypes.windll.user32.IsIconic(hwnd): break
                        time.sleep(.03)
                    ctypes.windll.user32.ShowWindowAsync(hwnd, 9)
                    for _ in range(30):
                        if not ctypes.windll.user32.IsIconic(hwnd): break
                        time.sleep(.03)
                    first_restore = size()
                    # The caption height comes back for a moment before the frame takes it off again.
                    for _ in range(30):
                        if first_restore == before: break
                        time.sleep(.03); first_restore = size()
                    for wanted in (True, False, True, False):
                        host.window.evaluate_js("window.povforgeWindowAction('maximize')")
                        for _ in range(60):
                            state = host.window.evaluate_js("document.documentElement.hasAttribute('data-window-maximized')")
                            if state == wanted and bool(ctypes.windll.user32.IsZoomed(hwnd)) == wanted:
                                break
                            time.sleep(.05)
                        else: raise AssertionError('Title-bar maximize/restore failed')
                    toggled = True
                    final = size()
                    assert host.tray_available
                    host.window.evaluate_js("window.povforgeWindowAction('close')")
                    for _ in range(60):
                        if not ctypes.windll.user32.IsWindowVisible(hwnd): break
                        time.sleep(.05)
                    assert not ctypes.windll.user32.IsWindowVisible(hwnd) and host.poll() is None
                    from povforge.gui.single_instance import WM_RESTORE_TRAY
                    assert ctypes.windll.user32.PostMessageW(hwnd, WM_RESTORE_TRAY, 0, 0)
                    for _ in range(60):
                        if ctypes.windll.user32.IsWindowVisible(hwnd): break
                        time.sleep(.05)
                    assert ctypes.windll.user32.IsWindowVisible(hwnd)
                body = json.dumps({'native_type': host.window.native.GetType().FullName,
                    'title': host.window.evaluate_js('document.title'),
                    'marked': marked, 'toggled': toggled, 'size': (before,first_restore,final) if marked else [],
                    'dark': window_chrome.apply(host, True),
                    'light': window_chrome.apply(host, False)}).encode()
                ctype = 'application/json'
            elif self.path == '/quit':
                body = b'{}'; ctype = 'application/json'
            else:
                self.send_error(404); return
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body)
            if self.path == '/quit': app.quit()
    return Handler
server.App = App
server.make_handler = make_handler
server.main(int(sys.argv[1]))
'''
    env = {**os.environ, 'POVFORGE_STATE': str(tmp_path), 'PYTHONIOENCODING': 'utf-8'}
    with (tmp_path / 'probe.log').open('w', encoding='utf-8') as log:
        proc = subprocess.Popen([sys.executable, '-c', script, str(port), str(int(custom))], env=env,
                                stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            result = None
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/probe', timeout=10) as response:
                        result = json.load(response)
                        break
                except OSError:
                    time.sleep(.2)
            assert result, (tmp_path / 'probe.log').read_text(encoding='utf-8')
            assert result['native_type'] == 'System.Windows.Forms.Form'
            assert result['title'] == 'Native host probe'
            assert result['marked'] == result['toggled'] == custom
            if custom:
                assert result['size'][0] == result['size'][1] == result['size'][2], result['size']
            if sys.getwindowsversion().build >= 22000:
                assert result['dark'] and result['light']
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/quit', timeout=3) as response:
                assert response.status == 200
            assert proc.wait(timeout=15) == 0
        finally:
            if proc.poll() is None:
                try:
                    urllib.request.urlopen(f'http://127.0.0.1:{port}/quit', timeout=3).close()
                    proc.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    proc.terminate()
                    proc.wait(timeout=10)
