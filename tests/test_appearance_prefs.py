import json
import http.client as client
import re
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from povforge.gui import server


def test_appearance_preferences_survive_restart_and_reject_invalid_values(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    prefs = server.load_prefs()
    server.update_appearance(prefs, {'appearance': 'dark', 'accent': 'purple', 'font': 'yahei', 'popup_radius': 22})
    server.save_prefs(prefs)
    loaded = server.load_prefs()
    assert (loaded['appearance'], loaded['accent'], loaded['font'], loaded['popup_radius']) == ('dark', 'purple', 'yahei', 22)
    server.update_appearance(loaded, {'font': 'arbitrary;css', 'popup_radius': -7})
    assert loaded['font'] == 'yahei'
    assert loaded['popup_radius'] == 22
    saved = server.app_dir() / 'app.json'
    saved.write_text(json.dumps({'font': ['invalid'], 'popup_radius': 'broken'}))
    loaded = server.load_prefs()
    assert loaded['font'] == 'system'
    assert loaded['popup_radius'] == 14


def test_white_replaces_the_graphite_accent(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    from pathlib import Path
    prefs = server.load_prefs()
    server.save_prefs(prefs)
    saved = server.app_dir() / 'app.json'
    saved.write_text(json.dumps({'accent': 'graphite'}))
    assert server.load_prefs()['accent'] == 'white', 'who chose the grey accent gets the white one'
    saved.write_text(json.dumps({'accent': 'teal'}))
    assert server.load_prefs()['accent'] == 'blue'
    server.update_appearance(prefs, {'accent': 'graphite'})
    assert prefs['accent'] == 'blue'
    server.update_appearance(prefs, {'accent': 'white'})
    assert prefs['accent'] == 'white'
    static = Path(server.__file__).parent / 'static'
    assert '"white"]' in (static / 'app.js').read_text(encoding='utf-8').split('accents:')[1].split('\n')[0]
    css = (static / 'app.css').read_text(encoding='utf-8') + (static / 'look.css').read_text(encoding='utf-8')
    assert '.sw-white' in css and 'graphite' not in css
    # white buttons, dark grey thin marks (not the blue accent's), switches the system's green
    assert ':root[data-accent="white"] { --acc-l: #3a3a3c;' in css
    assert ':root[data-accent="white"] .switch:checked { background: var(--green); }' in css
    page = (static / 'index.html').read_text(encoding='utf-8')
    assert page.index('/static/look.css') > page.index('/static/player-controls.css'), 'look.css is loaded last'


def test_glass_transparency_is_kept_and_stays_inside_its_range(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    from pathlib import Path
    from povforge.gui import prefs as saved_prefs
    top = saved_prefs.GLASS_TRANSPARENCY_MAX
    prefs = server.load_prefs()
    assert prefs['glass_transparency'] == 0, 'a new install keeps the standard glass'
    server.update_appearance(prefs, {'glass_transparency': top})
    server.save_prefs(prefs)
    loaded = server.load_prefs()
    assert loaded['glass_transparency'] == top
    for refused in (top + 1, -1, '40', 40.0, True, None):
        server.update_appearance(loaded, {'glass_transparency': refused})
        assert loaded['glass_transparency'] == top, refused
    (server.app_dir() / 'app.json').write_text(json.dumps({'glass_transparency': 500}))
    assert server.load_prefs()['glass_transparency'] == 0
    page = (Path(server.__file__).parent / 'static' / 'index.html').read_text(encoding='utf-8')
    slider = re.search(r'<input id="glass-transparency"[^>]*>', page)[0]
    assert f'min="0" max="{top}"' in slider, 'the slider and the saved range must agree'


def test_sidebar_order_uses_saved_ids_and_appends_new_modes(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    assert server.load_prefs()['mode_order'] == []
    server.save_prefs({'mode_order': ['auto', 'auto', None, {}, 'unknown', 'kills']})
    assert server.load_prefs()['mode_order'] == [
        'auto', 'kills', 'match', 'kill_events', 'kills_deaths', 'duel', 'coop', 'commentary', 'utility', 'execute', 'assistant']
    server.save_prefs({'mode_order': 'kills'})
    assert server.load_prefs()['mode_order'] == []


def test_http_preferences_and_window_theme_are_validated(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    from povforge.gui import window_chrome
    window = object()
    calls = []
    monkeypatch.setattr(window_chrome, 'apply', lambda process, dark: calls.append((process, dark)) or True)
    app = SimpleNamespace(prefs=server.load_prefs(), last_seen=0, window=window)
    http = ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app))
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    # Use the normal token bootstrapped into the frontend, not a test bypass.
    connection = client.HTTPConnection('127.0.0.1', http.server_port, timeout=3)
    try:
        connection.request('GET', '/')
        token = re.search(rb'name="povforge-token" content="([^"]+)"', connection.getresponse().read())[1].decode()

        def post(path, data):
            connection.request('POST', path, json.dumps(data), {'Content-Type': 'application/json', 'X-Povforge-Token': token})
            response = connection.getresponse()
            return response.status, json.loads(response.read())

        status, data = post('/api/prefs', {'font': 'simsun', 'popup_radius': 28, 'appearance': 'dark',
                                           'glass_transparency': 55})
        assert status == 200 and data['font'] == 'simsun' and data['popup_radius'] == 28
        assert data['glass_transparency'] == 55 and server.load_prefs()['glass_transparency'] == 55
        assert server.load_prefs()['font'] == 'simsun'
        order = list(reversed(server.SIDEBAR_MODES))
        assert post('/api/prefs', {'mode_order': order})[0] == 200
        for bad in (None, {}, 'auto', order[1:], order[1:] + ['match'], order[1:] + [[]], order[1:] + ['missing']):
            assert post('/api/prefs', {'mode_order': bad})[0] == 400
        def no_space(_prefs):
            raise OSError("disk full")
        with monkeypatch.context() as patch:
            patch.setattr(server, "save_prefs", no_space)
            assert post('/api/prefs', {'mode_order': []})[0] == 500
        assert server.load_prefs()['mode_order'] == app.prefs['mode_order'] == order
        assert post('/api/prefs', {'mode_order': []})[0] == 200
        assert server.load_prefs()['mode_order'] == []
        assert post('/api/window-theme', {'dark': 'yes'})[0] == 400
        assert calls == []
        assert post('/api/window-theme', {'dark': True}) == (200, {'applied': True})
        assert calls == [(window, True)]
    finally:
        connection.close()
        http.shutdown()
        http.server_close()
        worker.join(3)
