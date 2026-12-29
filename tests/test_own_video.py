"""Everyone is recorded in their own picture: the user in their CS2 resolution (read, never written or
looked up), pros with their published settings, others in 16:9 or what the user chose for them."""
import http.client as client
import json
import re
import threading
import time
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from povforge import cdp, coop_capture, hlae, own_video, pro_settings, queue_store, recordings, settings_guard
from povforge.config import load_config
from povforge.gui import server
from test_workspace_browser import workspace_site  # noqa: F401

ME, ALT, PRO, OTHER = '76561198000000001', '76561198000000002', '76561198113666193', '76561198000000009'
SCREEN = (1920, 1080)
CODE = 'CSGO-ssxCh-Y9LFi-B9amu-NWkZo-ObaAB'
PRO_LOOK = {'state': 'found', 'url': 'https://prosettings.net/players/zywoo/', 'name': 'ZywOo', 'resolution': '1280x960',
            'game': [1440, 1080], 'fit': 'stretch', 'commands': ['viewmodel_fov 68']}
THEIRS = ['cl_show_observer_crosshair 2', f'apply_crosshair_code {CODE}']      # the watched player's own crosshair


def write_video(steam, steamid, width, height):
    path = own_video.video_file(steam, steamid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'"video.cfg"\n{{\n\t"Version"\t\t"17"\n\t"setting.defaultres"\t\t"{width}"\n'
                    f'\t"setting.defaultresheight"\t\t"{height}"\n\t"setting.fullscreen"\t\t"1"\n}}\n', encoding='utf-8')
    return path


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A 1080p PC with two Steam accounts: ME (signed in last) plays 4:3, ALT plays 720p."""
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    steam = tmp_path / 'Steam'
    write_video(steam, ME, 1280, 960)
    write_video(steam, ALT, 1280, 720)
    monkeypatch.setattr(hlae, '_steam_dir', lambda: steam)
    monkeypatch.setattr(server, 'own_accounts', lambda: [ME, ALT])
    monkeypatch.setattr(server, 'screen_size', lambda: SCREEN)
    monkeypatch.setattr(server, 'panel_size', lambda: (544, 303))
    return steam


def screen(monkeypatch, width, height):
    monkeypatch.setattr(server, 'screen_size', lambda: (width, height))
    monkeypatch.setattr(server, 'panel_size', lambda: (width // 5, height // 5))


def job(prefs, *players, looks=None, **item):
    """The recorder's settings for a task with these players."""
    item = {'kind': 'reel', 'reel': [{'steamid': sid, 'name': 'someone', **item} for sid in players]}
    looks = looks or {}
    return load_config(server.write_job_config(prefs, None, looks, server.task_sizes(prefs, item, looks))).record


def prefs_in(tmp_path, **changes):
    return {**server.load_prefs(), 'output': str(tmp_path / 'out'), **changes}


def recorded(record, sid):
    """(window, fit, commands) ``sid`` is recorded with."""
    s = hlae.for_player(record, sid, CODE)
    return hlae.game_size(s), s.fit, s.look_commands


@pytest.mark.parametrize('size, shape, desktop, fit, window, frame, shown', [
    ((1920, 1080), None, SCREEN, 'stretch', (1920, 1080), (1920, 1080), 'native'),
    ((2560, 1440), None, (2560, 1440), 'stretch', (2560, 1440), (2560, 1440), 'native'),
    ((1366, 768), None, (1366, 768), 'stretch', (1366, 768), (1366, 768), 'native'),
    ((1280, 960), None, SCREEN, 'stretch', (1280, 960), (1920, 1080), 'stretch'),
    ((1280, 960), None, SCREEN, 'pad', (1280, 960), (1920, 1080), 'pad'),
    ((1920, 1440), None, (2560, 1440), 'stretch', (1920, 1440), (2560, 1440), 'stretch'),
    ((1680, 1050), None, SCREEN, 'nonsense', (1680, 1050), (1920, 1080), 'stretch'),
    ((2560, 1600), (16, 10), (2560, 1600), 'stretch', (2560, 1600), (2560, 1600), 'native'),    # a 16:10 laptop
    ((1280, 960), (16, 10), (2560, 1600), 'stretch', (1280, 960), (1728, 1080), 'stretch'),
    ((1920, 1080), (16, 10), (2560, 1600), 'stretch', (1920, 1080), (1920, 1080), 'native'),
    ((3440, 1440), (43, 18), (3440, 1440), 'pad', (3440, 1440), (3440, 1440), 'native'),        # ultrawide
    ((2560, 1080), (43, 18), (2560, 1080), 'pad', (2560, 1080), (2560, 1080), 'native'),
    ((1280, 960), (16, 9), (1280, 960), 'stretch', (1280, 960), (1920, 1080), 'stretch'),       # a 4:3 desktop
    ((1280, 1024), (5, 4), (1280, 1024), 'stretch', (1280, 1024), (1280, 1024), 'native'),      # a 5:4 monitor
    ((2560, 1440), None, SCREEN, 'stretch', (1920, 1080), (1920, 1080), 'native'),              # the window must fit
    ((1920, 1440), None, SCREEN, 'stretch', (1440, 1080), (1920, 1080), 'stretch'),
    ((1280, 960), None, None, 'stretch', (1280, 960), (1920, 1080), 'stretch'),
])
def test_the_window_is_the_users_and_the_video_shows_what_their_screen_shows(size, shape, desktop, fit, window, frame, shown):
    assert own_video.layout(size, shape, desktop, fit) == {'window': window, 'frame': frame, 'fit': shown}


@pytest.mark.parametrize('desktop, panel, shape', [
    ((1920, 1080), (544, 303), (16, 9)),        # rounded millimetres
    ((1280, 960), (544, 303), (16, 9)),         # the desktop itself set to 4:3
    ((2560, 1600), (344, 215), (16, 10)), ((3440, 1440), (800, 335), (43, 18)), ((2560, 1080), None, (43, 18)),
    ((1920, 1080), (0, 0), (16, 9)), ((1280, 1024), (376, 301), (5, 4)), (None, None, None),
])
def test_the_screens_real_shape_is_known(desktop, panel, shape):
    assert own_video.screen_shape(desktop, panel) == shape


def test_each_account_has_its_own_resolution(pc):
    assert own_video.played_size(pc, [ME, ALT], ME) == (1280, 960)
    assert own_video.played_size(pc, [ME, ALT], ALT) == (1280, 720)
    assert own_video.played_size(pc, [ME, ALT]) == (1280, 960), 'the PC: the account signed in last'
    own_video.video_file(pc, ME).unlink()
    assert own_video.played_size(pc, [ME, ALT], ME) == (1280, 720), 'CS2 was never opened with ME here'
    write_video(pc, ALT, 0, 0)
    assert own_video.played_size(pc, [ME, ALT]) is None
    assert own_video.played_size(None, [ME]) is None
    assert own_video.video_file(pc, '../../evil') is None


def test_video_file_matches_the_full_active_account_range(tmp_path):
    for account in (1, 2**31, 2**32 - 1):
        path = own_video.video_file(tmp_path, str(own_video.STEAM_ID_BASE + account))
        assert path is not None and path.parents[3].name == str(account)
    for account in (-1, 0, 2**32):
        assert own_video.video_file(tmp_path, str(own_video.STEAM_ID_BASE + account)) is None


def test_the_size_is_the_players_even_while_a_recording_has_their_files(pc):
    settings_guard.backup(pc, None)
    live = write_video(pc, ME, 1920, 1080)          # what CS2 saves when a recording closes it
    assert own_video.read_size(live) == (1280, 960)
    settings_guard.restore()
    assert own_video.read_size(live) == (1280, 960)
    assert settings_guard.original(live) == live


def test_the_user_is_never_looked_up(pc, tmp_path):
    asked = []
    lookup = lambda url: asked.append(url) or dict(PRO_LOOK)  # noqa: E731
    prefs = prefs_in(tmp_path)
    assert server.player_look(prefs, ME, 'ZywOo', lookup=lookup)['state'] == 'own', "even with a pro's nickname"
    assert server.task_looks(prefs, {'steamid': ME, 'name': 'ZywOo'}, lookup=lookup) == {}
    # Whatever was entered for this account before v1.0.6 changes nothing for the user.
    for before in ('off', PRO_LOOK['url']):
        prefs['player_look_urls'] = {ME: before}
        assert server.player_look(prefs, ME, 'ZywOo', lookup=lookup)['state'] == 'own'
        assert server.task_looks(prefs, {'steamid': ME, 'name': 'ZywOo'}, lookup=lookup) == {}
    assert asked == []
    record = job(prefs, ME)
    assert (record.width, record.height) == (1920, 1080)
    assert recorded(record, ME) == ((1280, 960), 'stretch', THEIRS), 'no viewmodel or HUD command'
    assert '-width 1280 -height 960' in hlae.launch_command(
        tmp_path / 'HLAE.exe', tmp_path / 'cs2.exe', hlae.for_player(record, ME))[-1]


def test_black_bars_and_higher_resolutions_reach_the_video(pc, tmp_path, monkeypatch):
    assert recorded(job(prefs_in(tmp_path, own_fit='pad'), ME), ME)[:2] == ((1280, 960), 'pad')
    write_video(pc, ME, 2560, 1440)
    screen(monkeypatch, 2560, 1440)
    record = job(prefs_in(tmp_path), ME)
    assert (record.width, record.height) == (2560, 1440) and recorded(record, ME)[0] == (2560, 1440)


def test_footage_made_at_1080p_by_the_last_version_is_still_used(pc, tmp_path):
    def v105(game, *commands):
        return {'width': 1920, 'height': 1080, 'fps': 60, 'native_radar': 2,
                'look': {'game': game, 'fit': 'stretch', 'commands': [*commands, *THEIRS], 'player_look': True}}
    write_video(pc, ME, 1920, 1080)
    for sid in (ME, OTHER):
        assert hlae.quality_key(hlae.for_player(job(prefs_in(tmp_path), sid), sid, CODE)) == v105([1920, 1080])
    pro = job(prefs_in(tmp_path), PRO, looks={PRO: PRO_LOOK})
    assert hlae.quality_key(hlae.for_player(pro, PRO, CODE)) == v105([1440, 1080], 'viewmodel_fov 68')


def test_other_players_never_get_the_users_resolution(pc, tmp_path):
    record = job(prefs_in(tmp_path), OTHER)
    assert (record.width, record.height) == (1920, 1080)
    assert recorded(record, OTHER) == ((1920, 1080), 'stretch', THEIRS)
    not_the_pro = prefs_in(tmp_path, player_look_urls={OTHER: 'off'})
    assert recorded(job(not_the_pro, OTHER), OTHER) == ((1920, 1080), 'stretch', THEIRS)


@pytest.mark.parametrize('choice, window, fit', [('4:3-stretch', (1440, 1080), 'stretch'), ('4:3-pad', (1440, 1080), 'pad'),
                                                 ('16:10-stretch', (1728, 1080), 'stretch'), ('16:10-pad', (1728, 1080), 'pad')])
def test_another_players_picture_can_be_chosen(pc, tmp_path, choice, window, fit):
    record = job(prefs_in(tmp_path, player_pictures={OTHER: choice}), OTHER, ME)
    assert recorded(record, OTHER)[:2] == (window, fit)
    assert recorded(record, ME)[:2] == ((1280, 960), 'stretch')


def test_without_matching_everyone_is_recorded_like_the_user(pc, tmp_path):
    record = job(prefs_in(tmp_path, player_look=False, player_pictures={OTHER: '16:10-pad'}), OTHER)
    assert recorded(record, OTHER) == ((1280, 960), 'stretch', [])


def test_two_accounts_in_one_video_keep_their_own_windows(pc, tmp_path):
    for order in ((ME, ALT), (ALT, ME)):
        record = job(prefs_in(tmp_path), *order)
        assert (record.width, record.height) == (1920, 1080), 'the account signed in last decides, whatever the order'
        assert recorded(record, ME)[:2] == ((1280, 960), 'stretch')
        assert recorded(record, ALT)[:2] == ((1280, 720), 'stretch')


def test_a_pro_keeps_their_look_and_shares_one_1080p_video_with_the_user(pc, tmp_path, monkeypatch):
    record = job(prefs_in(tmp_path), PRO, ME, looks={PRO: PRO_LOOK})
    assert (record.width, record.height, record.game_width) == (1920, 1080, 0)
    assert recorded(record, PRO)[:2] == ((1440, 1080), 'stretch') and 'viewmodel_fov 68' in recorded(record, PRO)[2]
    assert recorded(record, ME) == ((1280, 960), 'stretch', THEIRS)
    write_video(pc, ME, 2560, 1440)
    screen(monkeypatch, 2560, 1440)
    record = job(prefs_in(tmp_path), PRO, ME, looks={PRO: PRO_LOOK})
    assert (record.width, record.height) == (1920, 1080)
    assert recorded(record, ME)[0] == (2560, 1440), 'recorded at their resolution, only scaled down'


def test_a_video_with_other_people_is_always_16_9(pc, tmp_path, monkeypatch):
    write_video(pc, ME, 3440, 1440)
    screen(monkeypatch, 3440, 1440)
    alone = job(prefs_in(tmp_path), ME)
    assert (alone.width, alone.height) == (3440, 1440)
    # A 4:3 opponent or teammate would otherwise be stretched over the ultrawide frame.
    for item in ({'opponent': OTHER}, {'mode': 'coop', 'teammate': OTHER}):
        record = job(prefs_in(tmp_path, player_pictures={OTHER: '4:3-stretch'}), ME, **item)
        assert (record.width, record.height) == (1920, 1080)
        assert recorded(record, ME)[:2] == ((3440, 1440), 'pad')
        assert recorded(record, OTHER)[:2] == ((1440, 1080), 'stretch')


def test_unreadable_settings_keep_1080p(pc, tmp_path, monkeypatch):
    monkeypatch.setattr(hlae, '_steam_dir', lambda: None)
    assert server.own_displays({}) == {ME: None, ALT: None, 'pc': None}
    for look in (True, False):
        record = job(prefs_in(tmp_path, player_look=look), ME)
        assert (record.width, record.height) == recorded(record, ME)[0] == (1920, 1080)


def test_clutch_teamwork_uses_the_same_pictures(pc, tmp_path, monkeypatch):
    monkeypatch.setattr(pro_settings, 'lookup', lambda **k: (_ for _ in ()).throw(OSError('offline')))
    known = next(iter(pro_settings.known_players()))
    prefs = prefs_in(tmp_path, player_pictures={OTHER: '4:3-pad', known: '16:10-pad'})
    record = job(prefs, ME, teammate=ALT)
    crosshair = ['cl_show_observer_crosshair 2']
    assert coop_capture.player_profile(record, ME, 'x') == (1280, 960, 'stretched', crosshair, {})
    assert coop_capture.player_profile(record, ALT, 'x') == (1280, 720, 'native', crosshair, {})
    # Opponents whose death is replayed are not in the task's list of players.
    assert coop_capture.player_profile(record, OTHER, 'x')[:3] == (1440, 1080, 'black_bars')
    assert coop_capture.player_profile(record, '76561198000000010', 'x')[:3] == (1920, 1080, 'native')
    published = coop_capture.player_profile(hlae.RecordSettings(player_look=True), known, 'x')
    assert coop_capture.player_profile(record, known, 'x') == published, 'published settings win over a choice'
    not_the_pro = job({**prefs, 'player_look_urls': {known: 'off'}}, ME, teammate=ALT)
    assert coop_capture.player_profile(not_the_pro, known, 'x') == (1728, 1080, 'black_bars', crosshair, {})
    # The user as the opponent in somebody else's clutch.
    beaten = job(prefs, OTHER, teammate='76561198000000010')
    assert (beaten.width, beaten.height) == (1920, 1080)
    assert coop_capture.player_profile(beaten, ME, 'x') == (1280, 960, 'stretched', crosshair, {})
    everyone = job(prefs_in(tmp_path, player_look=False), ME, teammate=OTHER)
    assert coop_capture.player_profile(everyone, OTHER, 'x')[:3] == (1280, 960, 'stretched')


def test_a_known_pro_is_found_by_steamid_whatever_their_nickname(pc, tmp_path):
    sid, known = next(iter(pro_settings.known_players().items()))
    asked = []
    look = server.player_look(prefs_in(tmp_path), sid, 'other nickname', lookup=lambda url: asked.append(url) or dict(PRO_LOOK))
    assert look['state'] == 'found' and asked == [known['source']]


def test_the_choices_are_saved_and_travel_with_queued_tasks(pc, tmp_path):
    prefs = prefs_in(tmp_path, own_fit='pad', player_pictures={OTHER: '4:3-pad', ALT: 'sideways', PRO: ['4:3-pad']})
    server.save_prefs(prefs)
    saved = server.load_prefs()
    assert (saved['own_fit'], saved['player_pictures']) == ('pad', {OTHER: '4:3-pad'})
    assert queue_store.settings(saved)['player_pictures'] == {OTHER: '4:3-pad'} and queue_store.settings(saved)['own_fit'] == 'pad'
    server.save_prefs({**prefs, 'own_fit': 'sideways', 'player_pictures': None})
    assert (server.load_prefs()['own_fit'], server.load_prefs()['player_pictures']) == ('stretch', {})


@pytest.mark.parametrize('saved', [{}, {'player_pictures': ['4:3-pad'], 'own_fit': 3}, {'player_pictures': {OTHER: ['4:3-pad']}}])
def test_tasks_queued_by_the_last_version_or_damaged_still_record(pc, tmp_path, saved):
    old = {'record_fps': 60, 'player_look': True, 'player_look_urls': {}, 'output': str(tmp_path / 'out'), **saved}
    snapshot = tmp_path / 'queue.json'
    snapshot.write_text(json.dumps({'version': 1, 'items': [{'id': 1, 'kind': 'match', 'state': 'queued', 'path': 'x.dem',
                                                             'steamid': OTHER, 'name': 'x', 'rounds': [], 'settings': old}]}))
    (item,), problem = queue_store.load(snapshot)
    assert not problem and item['settings'] == old
    assert server.task_sizes(item['settings'], item, {})['frame'] == (1920, 1080)
    mine = server.task_sizes(item['settings'], {**item, 'steamid': ME}, {})
    assert mine['players'][ME] == (1280, 960, 'stretch') and OTHER not in mine['players']


def test_the_page_saves_the_choices_and_refuses_anything_else(pc, tmp_path):
    app = SimpleNamespace(prefs=prefs_in(tmp_path), last_seen=0)
    http = ThreadingHTTPServer(('127.0.0.1', 0), server.make_handler(app))
    threading.Thread(target=http.serve_forever, daemon=True).start()
    connection = client.HTTPConnection('127.0.0.1', http.server_port, timeout=20)
    connection.request('GET', '/')
    token = re.search(rb'name="povforge-token" content="([^"]+)"', connection.getresponse().read())[1].decode()

    def post(path, **data):
        connection.request('POST', path, json.dumps(data), {'Content-Type': 'application/json', 'X-Povforge-Token': token})
        answer = connection.getresponse()
        return answer.status, json.loads(answer.read())

    try:
        # "off" keeps the test off the network: this is somebody who is not a pro.
        status, data = post('/api/player-look', steamid=OTHER, name='x', url='off', picture='4:3-pad')
        assert status == 200 and data['look']['state'] == 'off' and data['prefs']['player_pictures'] == {OTHER: '4:3-pad'}
        for wrong in ('4:3', '1x1-pad"\n[upload]', ['4:3-pad'], {'a': 1}, None):
            assert post('/api/player-look', steamid=OTHER, name='x', picture=wrong)[0] == 400
        assert post('/api/player-look', steamid='1"]\n', name='x', picture='4:3-pad')[0] == 400
        assert post('/api/player-look', steamid=OTHER, name='x', picture='4:3-stretch', url='https://example.com/')[0] == 400
        assert server.load_prefs()['player_pictures'] == {OTHER: '4:3-pad'}
        assert post('/api/player-look', steamid=OTHER, name='x', picture='16:9')[0] == 200
        assert server.load_prefs()['player_pictures'] == {}
        assert post('/api/player-look', steamid=ME, name='x')[1]['look']['state'] == 'own'
    finally:
        http.shutdown()
        http.server_close()


def test_large_or_fast_recordings_get_more_time():
    limit = lambda **k: hlae.time_limit(2400, hlae.RecordSettings(**k))  # noqa: E731
    assert limit() == limit(fps=30) == limit(game_width=1280, game_height=960) == 2400 * 3 + 600
    assert limit(width=3840, height=2160, fps=120) == 2400 * 3 * 8 + 600


def test_a_finished_video_remembers_its_size_for_later_estimates(pc, tmp_path, monkeypatch):
    video = tmp_path / 'mine.mp4'
    video.write_bytes(b'video')
    class Finished:
        busy, state, on_finish = False, 'idle', None
        def snapshot(self):
            return {'item': 1, 'state': 'done', 'result': str(video), 'highlights': '', 'cover': '', 'description': '',
                    'title': '', 'error': '', 'elapsed': 60, 'frame': [2560, 1440]}
    monkeypatch.setattr(recordings, 'read_duration', lambda path: 30.0)
    queue = server.Queue(Finished(), prefs_in(tmp_path, check_video=False))
    queue.items = [{'id': 1, 'kind': 'match', 'name': 'x', 'state': 'running', 'rounds': [],
                    '_record_profile': recordings.signature({}, 'match')}]
    queue._finished()
    saved, = recordings._read(server.app_dir())
    assert saved['profile']['frame'] == [2560, 1440] and saved['profile']['mode'] == 'match'


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_the_panel_says_what_will_be_recorded(workspace_site):  # noqa: F811
    url, state = workspace_site
    def display(size, frame, fit='native', window=None):
        return {'size': size, 'window': window or size, 'frame': frame, 'fit': fit}
    mine = display([1280, 960], [1920, 1080], 'stretch')
    state['own_displays'] = {'a': mine, 'pc': mine}
    state['looks'] = {'a': {'state': 'own'}}
    row = "document.querySelector('.fixed-resolution').closest('li').textContent"
    size = "document.querySelector('.fixed-resolution').textContent"
    def until(done):
        deadline = time.monotonic() + 4
        while not done() and time.monotonic() < deadline:
            time.sleep(.02)
        assert done()
    with cdp.Browser(size=(1920, 1080)) as browser:
        page = browser.page()
        page.call('Page.enable')
        page.call('Page.addScriptToEvaluateOnNewDocument', source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
        page.call('Page.navigate', url=url)
        assert page.wait_for("document.querySelectorAll('.demo-card').length===5", 15)
        page.evaluate("window.app=Alpine.$data(document.body)")
        page.evaluate("app.pickDemo('C:/Demos/match-0.dem')", await_promise=True)
        page.evaluate("app.player=app.demo.teams[0].players[0]")
        # The user: their own resolution, nothing to look up or correct.
        assert page.wait_for("document.querySelector('.look-row')?.textContent.includes('不改你的任何设置')", 4)
        assert page.wait_for("![...document.querySelectorAll('.look-row button,.look-row select,.look-row summary')].some(b=>b.offsetHeight)", 4)
        assert '1280×960' in page.evaluate(row) and '1080P' in page.evaluate(row)
        page.evaluate("const s=document.querySelector('#own-fit');s.value='pad';s.dispatchEvent(new Event('change',{bubbles:true}))")
        assert page.wait_for(row + ".includes('黑边')", 4)
        until(lambda: state['prefs'].get('own_fit') == 'pad')
        # The page asks again every few seconds: a resolution changed in CS2 meanwhile shows up.
        state['own_displays'] = {'a': display([2560, 1440], [2560, 1440])}
        page.evaluate("app.refresh()", await_promise=True)
        assert page.wait_for(size + "==='2560×1440' && !document.querySelector('.own-fit').offsetHeight", 4)
        state['own_displays'] = {'a': display([2560, 1440], [1920, 1080], window=[1920, 1080])}
        page.evaluate("app.refresh()", await_promise=True)
        assert page.wait_for(row + ".includes('2560×1440') && " + size + "==='1080P'", 4), 'larger than the desktop'
        # A pro and anyone else: never the user's resolution. Once another account is this PC's,
        # the page asks again who this is.
        state['own_displays'] = {'b': display([2560, 1440], [2560, 1440])}
        state['looks'] = {'a': {'state': 'found', 'url': 'https://prosettings.net/players/zywoo/', 'commands': []}}
        page.evaluate("app.refresh()", await_promise=True)
        assert page.wait_for(size + "==='1080P' && " + row + ".includes('公开设置')", 4)
        page.evaluate("app.looks={a:{state:'missing',url:'https://prosettings.net/players/nobody/'}}")
        assert page.wait_for("document.querySelector('.look-picture').offsetHeight>0 && " + size + "==='1080P'", 4)
        assert 'demo 里没有' in page.evaluate("document.querySelector('.look-row').textContent")
        state['looks'] = {'a': {'state': 'missing', 'url': 'https://prosettings.net/players/nobody/'}}
        page.evaluate("{const s=document.querySelector('.look-picture select');s.value='4:3-stretch';s.dispatchEvent(new Event('change',{bubbles:true}))}")
        until(lambda: state['prefs'].get('player_pictures') == {'a': '4:3-stretch'})
        assert page.wait_for("document.querySelector('.look-picture select').value==='4:3-stretch'", 4)
        assert page.evaluate('uiErrors') == []
