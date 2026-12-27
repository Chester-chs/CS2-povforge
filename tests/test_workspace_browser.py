"""Render the real frontend against an isolated fake API; never starts the app/game."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from povforge import cdp
from povforge.gui.server import STATIC, CONTENT_TYPES


@pytest.fixture
def workspace_site():
    state = {
        'version': '0.15.1', 'prefs': {'folders_set': True, 'notes_seen': True, 'lang': 'zh', 'appearance': 'light',
                                    'accent': 'purple', 'demo_folders': ['C:/Demos'], 'output': 'C:/Videos'},
        'setup': {'windows': True, 'cs2': True, 'hlae': True, 'ffmpeg': True, 'anticheat': [], 'problems': []},
        'job': {'state': 'idle', 'lines': [], 'recorded': [], 'planned': [], 'step': [0, 0]},
        'queue': {'items': [], 'paused': False}, 'update': None, 'screen': [1920, 1080], 'sizes': ['1080'],
        'auto': {'enabled': False, 'mode': 'kills', 'folder': 'C:/Steam/steamapps/common/Counter-Strike Global Offensive/game/csgo/replays',
                 'folder_found': True, 'custom_folder': False, 'accounts': [{'steamid': '76561198000000001', 'name': 'Example player', 'recent': True}],
                 'steamid': '76561198000000001', 'account_name': 'Example player', 'waiting': '', 'working': '', 'recent': []},
    }
    demos = [{'path': f'C:/Demos/match-{i}.dem', 'name': f'faceit-match-{i}-example.dem.zst',
              'map': name, 'score': score, 'faceit': True, 'mtime': 1792600000-i*86400,
              'size': mb*1024*1024, 'cached': i != 3}
             for i, (name, score, mb) in enumerate([('Dust2','13:0',101), ('Dust2','16:14',381),
                                                    ('Cache','10:13',179), ('Ancient','13:8',445), ('Nuke','13:16',296)])]
    player = {'steamid': 'a', 'name': 'Example player', 'k': 4, 'd': 1, 'a': 1, 'adr': 90, 'hs': 50,
              'rounds_k': [3, 1], 'rounds_event_k': [3, 1], 'rounds_died': [False, True],
              'rounds_hs': [1, 1], 'rounds_clutch': [0, 0], 'rounds_won': [True, False]}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, data, content='application/json', status=200):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            self.send_header('Content-Type', content)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == '/test-media.mp4' and state.get('media'):
                from povforge.reference import byte_range
                data=Path(state['media']).read_bytes();header=self.headers.get('Range')
                start,end=byte_range(header,len(data)) if header else (0,len(data)-1)
                self.send_response(206 if header else 200)
                self.send_header('Content-Type','video/mp4')
                self.send_header('Accept-Ranges','bytes')
                self.send_header('Content-Length',str(end-start+1))
                if header:self.send_header('Content-Range',f'bytes {start}-{end}/{len(data)}')
                self.end_headers();self.wfile.write(data[start:end+1]);return
            if self.path in state.get('files', {}):
                # A test's own media, with ranges so that the page can seek in it.
                from povforge.reference import byte_range
                data, kind = state['files'][self.path]
                header = self.headers.get('Range')
                start, end = byte_range(header, len(data)) if header else (0, len(data) - 1)
                self.send_response(206 if header else 200)
                self.send_header('Content-Type', kind)
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Length', str(end - start + 1))
                if header:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{len(data)}')
                self.end_headers()
                self.wfile.write(data[start:end + 1])
                return
            if self.path == '/':
                return self.respond((STATIC / 'index.html').read_bytes(), 'text/html; charset=utf-8')
            if self.path.startswith('/static/'):
                f = (STATIC / self.path[len('/static/'):]).resolve()
                if STATIC.resolve() in f.parents and f.is_file():
                    return self.respond(f.read_bytes(), CONTENT_TYPES.get(f.suffix, 'application/octet-stream'))
            if self.path == '/api/state':
                return self.respond({k: v for k, v in state.items() if k not in ('routes', 'files')})
            if self.path == '/api/demos':
                return self.respond(state.get('demos', demos))
            if self.path == '/api/library':
                return self.respond(state.get('library', {'items': [{'path':'C:/Videos/A.mp4','name':'Example clip','players':['Example player'],
                    'maps':['Dust2'],'mode':'kill_events','size':1024,'mtime':1792600000,'duration':20,'missing':False}], 'free_bytes':1000000000}))
            if self.path == '/api/map-thumbnail?map=de_dust2':
                return self.respond((STATIC / 'icon.png').read_bytes(), 'image/png')
            if self.path == '/api/workfiles':
                return self.respond({'bytes': 0, 'path': 'C:/Fake-work'})
            self.respond({}, status=404)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            if self.path in state.get('routes', {}):
                # A test's own endpoint: returns (data, status).
                data, status = state['routes'][self.path](body)
                return self.respond(data, status=status)
            if self.path == '/api/demos/refresh':
                return self.respond({'demos': state.get('demos', demos), 'issues': []})
            if self.path == '/api/preflight':
                return self.respond(state.get('preflight',{'ok':True,'checks':[{'key':'output','state':'ok','reason':'ready','free_bytes':10*1024**3}]}))
            if self.path.startswith('/api/profiles/'):
                from povforge import record_profiles
                if self.path.endswith('/save'):
                    record_profiles.save(state['prefs'],body['name'],body['mode'],body.get('weapons',[]))
                elif self.path.endswith('/apply'):
                    profile=record_profiles.apply(state['prefs'],body['name'])
                    return self.respond({'prefs':state['prefs'],'profile':profile})
                elif self.path.endswith('/remove'):
                    record_profiles.remove(state['prefs'],body['name'])
                return self.respond(state['prefs'])
            if self.path == '/api/diagnostics/export':
                state['diagnostic_exports']=state.get('diagnostic_exports',0)+1
                return self.respond({'path':'C:/Chosen/PovForge-diagnostics.json'})
            if self.path == '/api/browse':
                return self.respond({'paths': state.get('picked', [])})
            if self.path in ('/api/queue/add','/api/queue/add-reel','/api/queue/add-matches'):
                state.setdefault('submitted',[]).append(body)
                return self.respond({**state['job'],'queue':state['queue']})
            if self.path == '/api/library/check':
                state.setdefault('checked',[]).append(body['path'])
                return self.respond({'accepted':True})
            if self.path == '/api/library/play':
                return self.respond(state.get('playback',{'src':'/test-media.mp4','events':[],'name':'Example clip'}))
            if self.path == '/api/inspect':
                if body.get('coop') and state.get('coop_info'):
                    return self.respond({'path':body['path'], **state['coop_info']})
                return self.respond({'path': body['path'], 'name': 'match.dem', 'map': 'de_dust2',
                                     'map_pretty': 'Dust2', 'rounds': 2, 'minutes': 3,
                                     'recording_details': {'version':1,'seconds':{'a':[25,18]},
                                         'rounds':[{'number':1,'start':0,'end':30},{'number':2,'start':0,'end':30}],
                                         'events':[{'round':1,'tick':100,'time':10,'attacker':'a','victim':'b','weapon':'ak47','headshot':True,'pov':True},
                                                   {'round':1,'tick':150,'time':15,'attacker':'a','victim':'c','weapon':'m4a1','headshot':False,'pov':True}]}, 'teams': [
                                         {'name': 'Team A', 'score': 1, 'players': [player]},
                                         {'name': 'Team B', 'score': 1, 'players': []}], 'duels': [],
                                     **state.get('inspection_overrides', {}).get(body['path'], {})})
            if self.path == '/api/player-look':
                state.setdefault('look_posts', []).append(body)
                look = state.get('looks', {}).get(body['steamid']) or {'state': 'missing', 'url': ''}
                if body.get('url') == 'off':
                    look = {'state': 'off'}
                if 'picture' in body:
                    state['prefs'].setdefault('player_pictures', {})[body['steamid']] = body['picture']
                return self.respond({'look': {**look, 'steamid': body['steamid'], 'name': body.get('name', '')}, 'prefs': state['prefs']})
            if self.path == '/api/auto-mm':
                state.setdefault('auto_posts', []).append(body)
                for key in ('enabled', 'mode', 'steamid'):
                    if key in body:
                        state['auto'][key] = body[key]
                return self.respond({'auto': state['auto'], 'prefs': state['prefs']})
            if self.path == '/api/folders/confirm':
                state['prefs']['folders_set'] = True
                return self.respond(state['prefs'])
            if self.path == '/api/prefs':
                state['prefs'].update(body)
                return self.respond(state['prefs'])
            self.respond({})

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}/', state
    server.shutdown()
    server.server_close()


@pytest.fixture
def clutch_site(workspace_site):
    url, state = workspace_site
    state['coop_info'] = {
        'map_pretty':'Dust2', 'tickrate':64, 'coop_version':2,
        'teams':[{'players':[{'steamid':'1','name':'Main'},{'steamid':'2','name':'Mate'}]},
                 {'players':[{'steamid':'3','name':'Other'}]}],
        'coop_rounds':[{'round':8,'players':['1','2'],'opponents':2,'start_tick':1024,
                        'end_tick':7424,'deaths':{'1':6000},'primary':'1','teammate':'2',
                        'body_seconds':108,'body_start_tick':768,'round_end_tick':7423,'banner_end_tick':7679,
                        'kills':[{'tick':5100,'attacker':'1','victim':'3','weapon':'awp','headshot':False}]}],
    }
    return url, state


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_coop_editor_records_selected_round_with_teammate_cut_and_tail(clutch_site):
    url, state = clutch_site
    with cdp.Browser(size=(1264,812)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument', source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("Array.from(document.querySelectorAll('.modes button')).find(b=>b.textContent.trim()==='残局配合').click()")
            page.evaluate("document.querySelector('.demo-card').click()")
            page.evaluate("document.querySelector('.library-bottom button').click()")
            assert page.wait_for("document.querySelector('.coop-round-pick input')", 5)
            page.evaluate("document.querySelector('.coop-round-pick input').click()")
            assert page.wait_for("document.querySelector('.coop-round').innerText.includes('主视角 Main')", 3)
            assert page.evaluate("Alpine.$data(document.body).reelEstimate.seconds") == 108
            page.evaluate("Alpine.$data(document.body).setCoopDirector(false)")
            assert page.wait_for("document.querySelector('.coop-editor select')?.options.length === 2", 5)
            page.evaluate("let mate=document.querySelector('.coop-editor select');mate.value='2';mate.dispatchEvent(new Event('change',{bubbles:true}))")
            assert page.wait_for("document.querySelector('.coop-round-pick input')", 3)
            page.evaluate("document.querySelector('.coop-round-pick input').click()")
            assert page.wait_for("document.querySelector('.coop-round input[type=checkbox]')?.checked", 3)
            page.evaluate("let at=document.querySelector('.coop-cut-controls input');at.value='10';at.dispatchEvent(new Event('input',{bubbles:true}))")
            assert page.wait_for("document.querySelector('.coop-cut-controls button')?.disabled === false", 3)
            page.evaluate("document.querySelector('.coop-cut-controls button').click()")
            assert page.wait_for("document.querySelector('.coop-cuts li')?.textContent.includes('Mate')", 3)
            assert page.evaluate("document.querySelector('.estimate-main').textContent").startswith('主体画面约 1:40')
            page.evaluate("Alpine.$data(document.body).startReel(false)", await_promise=True)
            payload = state['submitted'][-1]
            assert payload['items'][0]['switches'] == [[1664,'2']]
            assert payload['effects']['camera']['placement'] == 'end'
            assert len(payload['effects']['camera']['selected']) == 1
            assert page.evaluate("uiErrors") == []
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_per_kill_replay_choices_reach_event_and_duel_requests(workspace_site):
    url, _ = workspace_site
    with cdp.Browser(size=(1920, 1080)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("""window.app = Alpine.$data(document.body);
              app.reelOpen=true;app.libraryOpen=false;app.reel.content='kill_events';
              app.reel.title='Test'; app.reel.steamid='11';
              app.reel.sources=[{path:'C:/Demos/match.dem.zst', info:{map_pretty:'Dust2',teams:[
                {players:[{steamid:'11',name:'Attacker'}]}, {players:[{steamid:'33',name:'Victim'}]}],
                duels:[{round:1,tick:100,attacker:'11',victim:'33'},
                       {round:1,tick:200,attacker:'11',victim:'33'},
                       {round:1,tick:300,attacker:'33',victim:'11'}]}}];
              app.reel.items=[{path:'C:/Demos/match.dem.zst',steamid:'11',round:1,mode:'kill_events',key:'one',name:'Attacker'}];
              app.fx={transition:'flash',intro:'title',pace:'tight',kill_slowmo:true,
                      camera:app.cameraSettings({victim:true})};
              app.post=async (url,body)=>{window.sent={url,body};return {queue:{items:[]},state:'idle'}};
              app.toast=()=>{};""")
            # One switch: no per-kill picker, every kill is replayed.
            assert page.wait_for("document.querySelector('.victim-controls select') !== null", 3)
            assert page.evaluate("document.querySelector('.victim-list') === null")
            page.evaluate("app.startReel(false)", await_promise=True)
            sent = page.evaluate('window.sent')
            fx = sent['body']['effects']
            assert fx['camera']['victim'] is True
            assert fx['camera']['placement'] == 'after_kill'
            assert 'selected' not in fx['camera']
            assert fx.get('transition', 'cut') == 'cut'
            assert not fx.get('kill_slowmo') and fx.get('pace', 'normal') == 'normal'
            page.evaluate("app.reel.content='duel';app.reel.items[0].opponent='33'")
            assert page.wait_for("document.querySelector('.camera-options') === null", 3)
            page.evaluate("app.startReel(false)", await_promise=True)
            assert page.evaluate('window.sent.body.effects.camera.victim') is False
            assert page.evaluate('app.fx.camera.victim') is True
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_workspace_setup_match_reel_search_and_layout(workspace_site):
    url, state = workspace_site
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Emulation.setDeviceMetricsOverride', width=1264, height=812, deviceScaleFactor=1, mobile=False)
            page.call('Page.addScriptToEvaluateOnNewDocument', source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message));")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("window.visible=s=>!!document.querySelector(s)?.getBoundingClientRect().height")
            # The demo request may finish before Alpine has revealed the booted workspace.
            assert page.wait_for("Alpine.$data(document.body).booted && visible('.library') && !visible('.setup-continue')", 5)
            assert page.evaluate("document.querySelector('.sidebar .demo-card') === null")
            assert page.evaluate("document.querySelector('.sidebar .app-head') === null")
            assert page.evaluate("document.querySelector('#record-resolution') === null")
            assert page.evaluate("document.querySelector('.fixed-resolution').textContent") == '1080P'
            assert page.evaluate("Array.from(document.querySelectorAll('select#record-fps option'), o=>o.value)") == ['24','30','60','120','144','240']
            page.evaluate("let rate=document.querySelector('#record-fps');rate.value='144';rate.dispatchEvent(new Event('change',{bubbles:true}))")
            page.evaluate("Alpine.$data(document.body).savePrefs()", await_promise=True)
            assert state['prefs']['record_fps'] == 144
            assert page.evaluate("document.querySelector('.demo-card').getBoundingClientRect().width > 750")
            assert page.evaluate("Array.from(document.querySelectorAll('.modes button'),b=>b.textContent.trim())") == ['Demo整场录制', 'Demo击杀视角', 'Demo击杀和死亡视角', '双人对位数据', '残局配合', '高光集锦', '解说与字幕', '对局道具', '爆弹配合', '官匹自动录制', 'AI 助手']
            assert page.evaluate("document.querySelector('.library h1').textContent") == 'Demo整场录制'
            assert page.evaluate("document.querySelector('.library-actions .add-demo-files')?.textContent.trim()") == '添加 Demo 文件'
            page.call('Emulation.setDeviceMetricsOverride', width=1920, height=1080, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("document.querySelector('.recording-panel').getBoundingClientRect().left >= document.querySelector('.library').getBoundingClientRect().right", 3)
            assert page.evaluate("Math.abs(document.querySelector('.recording-panel').getBoundingClientRect().top - document.querySelector('.library').getBoundingClientRect().top) < 12")
            assert page.evaluate("document.querySelector('.content').scrollWidth <= document.querySelector('.content').clientWidth")
            page.call('Emulation.setDeviceMetricsOverride', width=1264, height=812, deviceScaleFactor=1, mobile=False)
            screenshots = os.environ.get('POVFORGE_UI_SHOTS')

            def shot(name):
                if screenshots:
                    folder = Path(screenshots)
                    folder.mkdir(parents=True, exist_ok=True)
                    page.screenshot(folder / name)

            shot('workspace-light.png')
            page.evaluate("const input=document.querySelector('input[type=search]');input.value='nuke';input.dispatchEvent(new Event('input',{bubbles:true}))")
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 1", 3)
            page.call('Emulation.setDeviceMetricsOverride', width=1264, height=400, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("document.querySelector('.content').scrollHeight > document.querySelector('.content').clientHeight", 3)
            page.evaluate("document.querySelector('.content').scrollTop = document.querySelector('.content').scrollHeight")
            page.evaluate("document.querySelector('.demo-card').click()")
            assert page.wait_for("visible('.match')", 5)
            page.evaluate("document.querySelector('.players tbody tr').click()")
            assert page.wait_for("document.querySelector('.match-totals')?.textContent.includes('4')", 3)
            assert page.evaluate("document.querySelector('.output-root button') !== null && document.querySelector('.folder-name') === null")
            assert page.wait_for("document.querySelector('.content').scrollTop === 0", 3)
            assert page.wait_for("document.querySelector('.map-scene').naturalWidth > 0", 5)
            assert '/api/map-thumbnail?map=de_dust2' in page.evaluate("document.querySelector('.map-scene').src")
            page.evaluate("Alpine.$data(document.body).demo.map = 'missing_map'")
            assert page.wait_for("document.querySelector('.map-scene').style.visibility === 'hidden'", 3)
            page.evaluate("Alpine.$data(document.body).demo.map = 'de_dust2'")
            assert page.wait_for("document.querySelector('.map-scene').naturalWidth > 0 && document.querySelector('.map-scene').style.visibility === 'visible'", 3)
            page.evaluate("document.querySelector('.match .back-library').click()")
            assert page.wait_for("visible('.library')", 3)
            page.evaluate("document.querySelectorAll('.modes button')[5].click()")
            page.evaluate("document.querySelector('.demo-card').click()")
            assert page.wait_for("!document.querySelector('.library-bottom button').disabled", 3)
            page.evaluate("document.querySelector('.content').scrollTop = document.querySelector('.content').scrollHeight")
            assert page.evaluate("document.querySelector('.content').scrollTop > 0")
            page.evaluate("document.querySelector('.library-bottom button').click()")
            assert page.wait_for("visible('.reel')", 5)
            assert page.wait_for("document.querySelector('.content').scrollTop === 0", 3)
            page.evaluate("Alpine.$data(document.body).fx = { ...Alpine.$data(document.body).fx, camera:{mode:'pov',victim:false} }")
            assert page.wait_for("document.querySelector('.camera-options .group')?.getBoundingClientRect().height > 0", 3)
            assert page.evaluate("document.querySelector('.camera-options .group + .hint').getBoundingClientRect().top - document.querySelector('.camera-options .group').getBoundingClientRect().bottom >= 10")
            page.call('Emulation.setDeviceMetricsOverride', width=1920, height=1080, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("document.querySelector('.reel').getBoundingClientRect().width > 900", 3)
            assert page.evaluate("document.querySelector('.recording-panel').getBoundingClientRect().left >= document.querySelector('.reel').getBoundingClientRect().right")
            assert page.evaluate("document.querySelectorAll('.reel option[value=kill_events]').length === 0")
            for index, title, mode in [(1, 'Demo击杀视角', 'kill_events'), (2, 'Demo击杀和死亡视角', 'kills_deaths'), (3, '双人对位数据', 'duel'), (4, '残局配合', 'coop'), (5, '高光集锦', 'kills')]:
                page.evaluate("document.querySelector('.content').scrollTop = document.querySelector('.content').scrollHeight")
                page.evaluate(f"document.querySelectorAll('.modes button')[{index}].click()")
                assert page.wait_for(f"document.querySelector('.reel h1').textContent === '{title}'", 3)
                assert page.wait_for("document.querySelector('.content').scrollTop === 0", 3)
                assert page.evaluate('Alpine.$data(document.body).reel.content') == mode
                expected = 'true' if mode == 'kills' else 'false'
                assert page.wait_for(f"!!document.querySelector('.reel-style')?.getBoundingClientRect().height === {expected}", 3)
                if mode in ('duel','coop'):
                    assert page.wait_for("document.querySelector('.camera-options') === null", 3)
                else:
                    assert page.wait_for("document.querySelector('.camera-options input[aria-label=\"受害者视角\"]')?.getBoundingClientRect().height > 0", 3)
                    assert page.evaluate("!document.querySelector('.camera-options input[aria-label=\"受害者视角\"]').disabled")
                    assert page.evaluate("document.querySelector('.camera-options input[aria-label=\"显示击杀数\"]').getBoundingClientRect().height > 0")
                assert page.evaluate("document.querySelector('#record-native-radar').getBoundingClientRect().height > 0")
                assert page.evaluate("!document.querySelector('#reel-minimap')")
            page.call('Emulation.setDeviceMetricsOverride', width=1264, height=812, deviceScaleFactor=1, mobile=False)
            page.evaluate("document.querySelector('.reel .back-library').click()")
            assert page.wait_for("visible('.library') && document.querySelector('.demo-card.selected')", 3)
            page.evaluate("document.documentElement.dataset.theme='dark'")
            shot('workspace-dark.png')
            page.call('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("document.documentElement.scrollWidth <= 390", 3)
            shot('workspace-narrow.png')
            assert page.evaluate('uiErrors') == []

            state['prefs']['folders_set'] = False
            page.call('Emulation.setDeviceMetricsOverride', width=1264, height=812, deviceScaleFactor=1, mobile=False)
            page.call('Page.navigate', url=url)
            # Navigation can return before Alpine has bound the new document.
            # A visible uninitialized element is not yet a clickable control.
            assert page.wait_for("Alpine.$data(document.body).prefs.demo_folders?.[0] === 'C:/Demos' && document.querySelector('.folders .primary')?.textContent === '就用这两个' && document.querySelector('.setup-continue')?.getBoundingClientRect().height > 0", 10)
            shot('workspace-setup.png')
            page.evaluate("document.querySelector('.folders .primary').click()")
            assert page.wait_for("Alpine.$data(document.body).prefs.folders_set", 3)
            page.evaluate("document.querySelector('.setup-continue button').click()")
            assert page.wait_for("document.querySelector('.library').getBoundingClientRect().height > 0", 3)
            assert page.evaluate('uiErrors') == []
            page.evaluate("document.querySelector('.side-foot .icon-btn').click()")
            assert page.wait_for("document.querySelector('.settings-page')?.getBoundingClientRect().height > 0", 3)
            # The folder rule is a setting; the recording panel only shows where this task saves.
            assert page.evaluate("document.querySelector('.settings-page #by-player') !== null && document.querySelector('.recording-panel #by-player') === null")
            assert page.evaluate("document.querySelector('.recording-panel .record-preflight:not(.panel-checks)') === null && document.querySelector('.saving-page .record-preflight') !== null")
            page.evaluate("let font=document.querySelector('#app-font');font.value='yahei';font.dispatchEvent(new Event('change',{bubbles:true}))")
            assert page.wait_for("document.documentElement.dataset.font === 'yahei'", 3)
            page.evaluate("let radius=document.querySelector('#popup-radius');radius.value='24';radius.dispatchEvent(new Event('input',{bubbles:true}));radius.dispatchEvent(new Event('change',{bubbles:true}))")
            assert page.wait_for("getComputedStyle(document.querySelector('.popup-preview')).borderRadius === '24px'", 3)
            # The glass slider thins the tint of the panels; the preview pane is one of them.
            tint = r"parseFloat(getComputedStyle(document.querySelector('.glass-preview-pane')).backgroundColor.match(/[\d.]+(?=\)$)/)[0])"
            move_glass = "{let glass=document.querySelector('#glass-transparency');glass.value='%s';glass.dispatchEvent(new Event('input',{bubbles:true}));glass.dispatchEvent(new Event('change',{bubbles:true}))}"
            standard = page.evaluate(tint)
            assert 0 < standard < 1, standard
            page.evaluate(move_glass % 60)
            assert page.wait_for("getComputedStyle(document.documentElement).getPropertyValue('--glass-density').trim() === '40%'", 3)
            assert abs(page.evaluate(tint) - standard * .4) < .02
            assert page.wait_for("Alpine.$data(document.body).prefs.glass_transparency === 60 && !('glass_transparency' in Alpine.$data(document.body).appearanceDraft)", 3)
            shot('settings-appearance.png')
            page.evaluate(move_glass % 0)
            assert page.wait_for("Alpine.$data(document.body).prefs.glass_transparency === 0 && !('glass_transparency' in Alpine.$data(document.body).appearanceDraft)", 3)
            assert abs(page.evaluate(tint) - standard) < .005
            page.call('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("document.documentElement.scrollWidth <= 390", 3)
            shot('settings-narrow.png')
            page.call('Emulation.setDeviceMetricsOverride', width=1264, height=812, deviceScaleFactor=1, mobile=False)
            page.evaluate("document.querySelector('[data-settings-tab=about]').click()")
            assert page.wait_for("document.querySelector('.about-page')?.getBoundingClientRect().height > 0", 3)
            shot('settings-about.png')
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.documentElement.dataset.font === 'yahei'", 5)
            assert page.evaluate("getComputedStyle(document.querySelector('.popup-preview')).borderRadius") == '24px'
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()
