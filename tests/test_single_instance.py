"""Starting PovForge twice brings the open window back (povforge/gui/single_instance.py)."""
import json
import os
import subprocess
import sys
import time

import pytest

from povforge.gui import server, single_instance
from povforge.gui.single_instance import Instance

windows_only = pytest.mark.skipif(sys.platform != 'win32', reason='Windows mutex and windows')


@windows_only
def test_only_the_first_copy_of_a_state_folder_is_first(tmp_path):
    a = Instance(tmp_path / 'one')
    b = Instance(tmp_path / 'one')
    c = Instance(tmp_path / 'other')
    try:
        assert a.first and not b.first and c.first
    finally:
        for i in (a, b, c):
            i.close()
    again = Instance(tmp_path / 'one')       # gone with the copies that held it
    try:
        assert again.first
    finally:
        again.close()


@windows_only
def test_the_running_page_is_only_trusted_from_a_live_copy_of_this_program(tmp_path):
    first = Instance(tmp_path)
    try:
        first.remember('http://127.0.0.1:4757/')
        assert json.loads(first.file.read_text(encoding='utf-8')) == {'pid': os.getpid(), 'url': 'http://127.0.0.1:4757/'}
        assert first.running_url() == ''                     # this process is not "another copy"
        # The interpreter this test runs in, as the program file another copy would run.
        other = subprocess.Popen([single_instance._this_program(), '-c', 'import time; time.sleep(30)'])
        try:
            first.file.write_text(json.dumps({'pid': other.pid, 'url': 'http://127.0.0.1:4757/'}), encoding='utf-8')
            assert first.running_url() == 'http://127.0.0.1:4757/'
            for bad in ({'pid': other.pid, 'url': 'https://example.org/'},
                        {'pid': other.pid, 'url': 'http://127.0.0.1:4757@example.org/'},
                        {'pid': other.pid, 'url': 'http://127.0.0.1:65536/'},
                        {'pid': -1, 'url': 'http://127.0.0.1:4757/'}, {'pid': str(other.pid), 'url': 'x'}, []):
                first.file.write_text(json.dumps(bad), encoding='utf-8')
                assert first.running_url() == ''
        finally:
            other.kill()
            other.wait()
        first.file.write_text(json.dumps({'pid': other.pid, 'url': 'http://127.0.0.1:4757/'}), encoding='utf-8')
        assert first.running_url() == ''                     # that copy has ended
        first.file.write_text(json.dumps({'pid': os.getpid(), 'url': 'http://127.0.0.1:4757/'}), encoding='utf-8')
        first.forget()
        assert not first.file.exists()
    finally:
        first.close()


@windows_only
def test_the_minimized_window_of_the_running_copy_comes_back(tmp_path):
    base = single_instance._this_program()
    code = ("import tkinter as tk; root = tk.Tk(); root.title('PovForge'); root.geometry('320x200');"
            "root.update(); root.iconify(); root.update(); print('ready', flush=True); root.after(20000, root.destroy);"
            "root.mainloop()")
    try:
        copy = subprocess.Popen([base, '-c', code], stdout=subprocess.PIPE, text=True)
    except OSError:
        pytest.skip('Python without tkinter')
    instance = Instance(tmp_path)
    try:
        if copy.stdout.readline().strip() != 'ready':
            pytest.skip('tkinter could not open a window')
        instance.file.write_text(json.dumps({'pid': copy.pid, 'url': 'http://127.0.0.1:4757/'}), encoding='utf-8')
        deadline = time.monotonic() + 5
        while not single_instance.windows(owner_pid=copy.pid) and time.monotonic() < deadline:
            time.sleep(.1)
        [hwnd] = single_instance.windows(owner_pid=copy.pid)
        user32 = single_instance._api()[1]
        assert user32.IsIconic(hwnd)
        assert instance.show_running(wait=3)
        deadline = time.monotonic() + 3
        while user32.IsIconic(hwnd) and time.monotonic() < deadline:
            time.sleep(.05)
        assert not user32.IsIconic(hwnd)
        # Another program's window with the same title is never taken for PovForge.
        assert single_instance.windows(program=r'C:\Windows\explorer.exe') == []
    finally:
        instance.close()
        copy.kill()
        copy.wait()


@windows_only
def test_hidden_window_is_restored_by_its_own_profile_only(tmp_path):
    # A hidden, isolated top-level HWND. Only the application's restore message
    # can make this window visible. No shell icon or installed app is involved.
    code = """
import ctypes, sys
from ctypes import wintypes as w
user = ctypes.WinDLL('user32')
user.CreateWindowExW.restype = w.HWND
hwnd = user.CreateWindowExW(0, 'STATIC', 'PovForge', 0, 0, 0, 1, 1, None, None, None, None)
assert hwnd
print(hwnd, flush=True)
msg = w.MSG()
while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
    if msg.hWnd == hwnd and msg.message == int(sys.argv[1]):
        user.ShowWindow(w.HWND(hwnd), 4)
    user.DispatchMessageW(ctypes.byref(msg))
"""
    owner = Instance(tmp_path)
    copy = subprocess.Popen([single_instance._this_program(), '-c', code, str(single_instance.WM_RESTORE_TRAY)],
                            stdout=subprocess.PIPE, text=True)
    try:
        hwnd = int(copy.stdout.readline())
        user32 = single_instance._api()[1]
        assert not user32.IsWindowVisible(hwnd)
        assert not owner.show_running(wait=0)
        owner.file.write_text(json.dumps({'pid': copy.pid, 'url': 'http://127.0.0.1:4757/'}), encoding='utf-8')
        assert owner.show_running(wait=3)
        deadline = time.monotonic() + 3
        while not user32.IsWindowVisible(hwnd) and time.monotonic() < deadline:
            time.sleep(.05)
        assert user32.IsWindowVisible(hwnd)
        # Even the visible same-title window is off limits for another profile.
        owner.file.unlink()
        assert not owner.show_running(wait=0)
    finally:
        owner.close()
        copy.kill()
        copy.wait()


class FakeInstance:
    shown, url, told = True, '', []

    def __init__(self, state):
        self.first = False
        self.closed = False

    def show_running(self, wait=12.0):
        return FakeInstance.shown

    def running_url(self):
        return FakeInstance.url

    def tell_running(self):
        FakeInstance.told.append(True)

    def close(self):
        self.closed = True


@pytest.mark.parametrize('shown,url,expected', [
    (True, '', ([], [])),                                       # the window came back
    (False, 'http://127.0.0.1:4757/', (['http://127.0.0.1:4757/'], [])),   # a window onto its page
    (False, '', ([], [True])),                                  # nothing to show: say it runs
])
def test_a_second_start_shows_the_first_copy_and_starts_nothing(monkeypatch, shown, url, expected):
    FakeInstance.shown, FakeInstance.url, FakeInstance.told = shown, url, []
    opened = []
    monkeypatch.setattr(single_instance, 'Instance', FakeInstance)
    monkeypatch.setattr(server, 'open_window', lambda u: opened.append(u))
    monkeypatch.setattr(server, 'App', lambda: pytest.fail('a second copy must not start'))
    server.main(0)
    assert (opened, FakeInstance.told) == expected


def test_a_server_without_a_window_is_never_held_back(monkeypatch):
    monkeypatch.setattr(single_instance, 'Instance', lambda state: pytest.fail('no window, no guard'))
    monkeypatch.setattr(server, 'App', lambda: (_ for _ in ()).throw(RuntimeError('started')))
    with pytest.raises(RuntimeError, match='started'):
        server.main(0, open_browser=False)
