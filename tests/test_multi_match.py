import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from povforge import cdp
from povforge.gui import server
from test_gui import FakeJob
from test_gui_security import http_app, session_token
from test_workspace_browser import clutch_site, workspace_site


def test_twenty_full_matches_queue_together_and_survive_restart(http_app, tmp_path):
    app, _, authority, request = http_app
    store = tmp_path / 'queue.json'
    app.job = FakeJob()
    app.queue = server.Queue(app.job, app.prefs, store=store)
    rows = []
    for i in range(20):
        demo = tmp_path / f'match-{i}.dem'
        demo.touch()
        rows.append({'path': str(demo), 'steamid': str(i + 1), 'name': f'Player {i}', 'map': 'Mirage'})
    headers = {'Origin': 'http://' + authority, 'X-Povforge-Token': session_token(request)}
    url = '/api/queue/add-matches'
    batch = {'matches': rows, 'batch_id': str(uuid4())}
    assert request(url, 'POST', {}, json.dumps(batch))[0] == 403
    extra = tmp_path / 'twenty-first.dem'
    extra.touch()
    over_limit = {**batch, 'matches': [*rows, {**rows[-1], 'path': str(extra)}]}
    status, payload = request(url, 'POST', headers, json.dumps(over_limit))
    assert status == 400 and '20' in json.loads(payload)['error']
    assert app.queue.snapshot()['items'] == [] and not app.job.started
    for invalid in ({**rows[-1], 'steamid': ''}, rows[0]):
        bad = {**batch, 'matches': rows[:-1] + [invalid]}
        assert request(url, 'POST', headers, json.dumps(bad))[0] == 400
        assert app.queue.snapshot()['items'] == []
        assert not app.job.started
    status, payload = request(url, 'POST', headers, json.dumps(batch))
    assert status == 200, payload
    items = json.loads(payload)['queue']['items']
    assert [item['path'] for item in items] == [r['path'] for r in rows]
    assert all(item['kind'] == 'match' and item['rounds'] == [] for item in items)
    assert app.job.started == ['Player 0']
    app.job = FakeJob()
    app.queue = server.Queue(app.job, app.prefs, store=store)
    assert request(url, 'POST', headers, json.dumps(batch))[0] == 200
    assert len(app.queue.snapshot()['items']) == 20
    app.queue.resume()
    for _ in rows:
        app.job.finish()
    assert app.job.started == [r['name'] for r in rows]


def test_batch_save_failure_keeps_queue_unchanged_and_can_be_retried(tmp_path, monkeypatch):
    from povforge import queue_store
    queue = server.Queue(FakeJob(), {}, store=tmp_path / 'queue.json')
    demo = tmp_path / 'match.dem'
    demo.touch()
    rows, batch_id = [{'path': str(demo), 'steamid': '1'}], str(uuid4())
    with monkeypatch.context() as patch:
        patch.setattr(queue_store, 'save', lambda *_: 'Cannot save the queue.')
        with pytest.raises(OSError, match='Cannot save'):
            queue.add_matches(rows, batch_id)
    assert queue.snapshot()['items'] == []
    assert not queue.job.started
    queue.add_matches(rows, batch_id)
    assert [i['id'] for i in queue.snapshot()['items']] == [1]


def test_picker_remembers_files_and_folders_across_restarts(http_app, tmp_path, monkeypatch):
    app, _, authority, request = http_app
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    app.prefs = server.load_prefs()
    app.prefs['demo_folders'] = []
    files = []
    for i in range(21):
        folder = tmp_path / f'match-{i}'
        folder.mkdir()
        demo = folder / 'game.dem'
        demo.touch()
        files.append(str(demo))
    headers = {'Origin': 'http://' + authority, 'X-Povforge-Token': session_token(request)}
    monkeypatch.setattr(server, 'pick_file', lambda initial, *, multiple: files if multiple else None)
    status, body = request('/api/browse', 'POST', headers, json.dumps({'multiple': True}))
    assert status == 200, body
    assert json.loads(body)['paths'] == files
    app.prefs = server.load_prefs()
    assert {row['path'] for row in json.loads(request('/api/demos')[1])} == set(files)
    for file in files:
        monkeypatch.setattr(server, 'pick_folder', lambda initial: str(Path(file).parent))
        assert request('/api/folder', 'POST', headers, json.dumps({'which': 'demos'}))[0] == 200
    assert len(server.load_prefs()['demo_folders']) == 21
    assert len(json.loads(request('/api/demos')[1])) == 21


def test_import_outside_watched_folders_deduplicates_only_verified_extractions(http_app, tmp_path, monkeypatch):
    app, _, authority, request = http_app
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    app.prefs.update(demo_folders=[])
    raw, archive = tmp_path / 'original.dem', tmp_path / 'original.dem.zst'
    unrelated, other_archive = tmp_path / 'same-name.dem', tmp_path / 'same-name.dem.zst'
    for file in (raw, archive, unrelated, other_archive):
        file.write_bytes(b'data')
    raw.with_name(raw.name + '.source.json').write_text(json.dumps({
        'source': {'path': str(archive.resolve()), 'size': 4, 'mtime_ns': archive.stat().st_mtime_ns},
        'output': [4, raw.stat().st_mtime_ns]}))
    headers = {'Origin': 'http://' + authority, 'X-Povforge-Token': session_token(request)}
    picked = [str(raw)]
    monkeypatch.setattr(server, 'pick_file', lambda initial, *, multiple: picked)
    def browse():
        status, payload = request('/api/browse', 'POST', headers, '{"multiple":true}')
        assert status == 200
        return json.loads(payload)['paths']
    assert browse() == [str(archive)]
    app.prefs = server.load_prefs()
    assert [row['path'] for row in json.loads(request('/api/demos')[1])] == [str(archive)]
    picked.extend(str(p) for p in (archive, unrelated, other_archive))
    assert browse() == [str(p) for p in (archive, unrelated, other_archive)]


def test_clutches_allow_the_same_round_number_in_twenty_matches(tmp_path):
    store = tmp_path / 'queue.json'
    queue = server.Queue(FakeJob(), {}, store=store)
    rows = [{'demo': f'match-{i}.dem', 'mode': 'coop', 'round': 7,
             'steamid': '1', 'teammate': '2', 'switches': []} for i in range(20)]
    with pytest.raises(ValueError, match='20'):
        queue.add_reel('Too many maps', [*rows, {**rows[0], 'demo': 'extra.dem'}])
    assert queue.snapshot()['items'] == []
    queue.add_reel('Twenty clutches', rows)
    restored, = server.Queue(FakeJob(), {}, store=store).snapshot()['items']
    assert [row['demo'] for row in restored['reel']] == [row['demo'] for row in rows]
    with pytest.raises(ValueError):
        queue.add_reel('Same round twice', [*rows, rows[-1]])
    with pytest.raises(ValueError):
        queue.add_reel('Mixed modes', [*rows, {'mode': 'kills', 'demo': 'other.dem', 'round': 1, 'steamid': '1'}])
    many_rounds = [{**rows[0], 'round': number} for number in range(1, 26)]
    assert len(queue.add_reel('Overtime on one map', many_rounds)['reel']) == 25


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='FFmpeg required')
def test_exported_clutch_movie_includes_each_of_twenty_sources(tmp_path, monkeypatch):
    from povforge import pipeline, reel, reel_events, video_index
    from povforge.config import Config
    from povforge.media import probe
    from test_coop_auto import sample

    cfg = Config(output_dir=tmp_path / 'output')
    cfg.record.width, cfg.record.height, cfg.record.fps = 160, 90, 24
    cfg.compose.preset = 'ultrafast'
    paths = [tmp_path / f'match-{i:02}.dem' for i in range(20)]
    sources = {str(path): sample(path) for path in paths}
    monkeypatch.setattr(reel_events, 'load_sources', lambda *_: sources)
    rows = [{'demo': str(path), 'round': 1, 'mode': 'coop', 'steamid': '11', 'teammate': '12'} for path in paths]
    task = server.Queue(FakeJob(), {}).add_reel('Twenty matches', rows, fx={'camera': {'victim': False}})
    spec = tmp_path / 'reel.json'
    spec.write_text(json.dumps({'title': task['name'], 'items': task['reel'], 'effects': task['effects']}))
    title, items = reel.load_spec(spec)
    movie = reel.run(cfg, title, items, placeholder=True, fx=reel.load_effects(spec))
    events = video_index.read(movie, pipeline.work_root(cfg))
    rounds = [e for e in events if e['kind'] == 'round']
    assert [e['source'] for e in rounds] == [p.name for p in paths]
    assert 0 < rounds[-1]['at'] < probe(movie).duration
    subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', str(movie), '-f', 'null', '-'], check=True)


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_twenty_matches_from_sidebar_to_recording_requests(clutch_site):
    url, state = clutch_site
    paths = [f'C:/Demos/match-{i:02}.dem' for i in range(1, 21)]
    paths[-2:] = ['C:/Demos/qualifier/game.dem', 'C:/Demos/final/game.dem']
    reserve = 'C:/Demos/reserve.dem'
    all_paths = [*paths, reserve]
    state['demos'] = [{'path': path, 'name': path.split('/')[-1], 'map': 'Dust2'} for path in all_paths]
    state['picked'] = [*all_paths, paths[-1]]
    player = {'steamid': 'a', 'name': 'Alpha', 'rounds_k': [3, 1], 'rounds_died': [False, True]}
    opponents = {'teams': [{'players': [player]}, {'players': [{'steamid': 'b', 'name': 'Bravo'}]}],
                 'duels': [{'round': 1, 'tick': 100, 'attacker': 'a', 'victim': 'b'}]}
    state['inspection_overrides'] = dict.fromkeys(all_paths, opponents)
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 21", 15)
            page.evaluate("window.app=Alpine.$data(document.body); window.clickMode=label=>Array.from(document.querySelectorAll('.modes button')).find(b=>b.textContent.trim()===label).click()")
            page.evaluate("document.querySelector('.match-batch-toggle')?.click()")
            assert page.wait_for("document.querySelector('.match-batch-toggle')?.getAttribute('aria-pressed')==='true'", 3)
            page.evaluate("document.querySelector('.demo-card').click()")
            page.evaluate("document.querySelector('.library-caption button').click()")
            page.evaluate("document.querySelectorAll('.demo-card')[20].click()")
            assert page.wait_for("document.querySelectorAll('.batch-player').length===20 && document.querySelector('.batch-common')?.options.length>1", 8)
            assert page.evaluate("app.matchBatch.sources.map(s=>s.path)") == paths
            page.evaluate("document.querySelectorAll('.demo-card')[19].click()")
            page.evaluate("document.querySelectorAll('.demo-card')[20].click()")
            assert page.wait_for("app.matchBatch.sources.at(-1)?.info && app.matchBatch.sources.length===20", 8)
            assert page.evaluate("app.matchBatch.sources.map(s=>s.path)") == [*paths[:-1], reserve]
            page.evaluate("let common=document.querySelector('.batch-common'); common.value='a'; common.dispatchEvent(new Event('change',{bubbles:true}))")
            assert page.wait_for("document.querySelector('.queue-matches')?.disabled===false", 8)
            page.evaluate("let last=Array.from(document.querySelectorAll('.batch-player')).at(-1);last.value='b';last.dispatchEvent(new Event('change',{bubbles:true}))")
            page.evaluate("document.querySelector('.queue-matches').click()")
            assert page.wait_for("!document.querySelector('.queue-matches')?.checkVisibility()", 5)
            assert [row['path'] for row in state['submitted'][0]['matches']] == [*paths[:-1], reserve]
            assert [row['steamid'] for row in state['submitted'][0]['matches']] == ['a'] * 19 + ['b']
            for label, mode in [('Demo击杀视角', 'kill_events'), ('Demo击杀和死亡视角', 'kills_deaths'),
                                ('双人对位数据', 'duel'), ('高光集锦', 'kills'), ('残局配合', 'coop')]:
                page.evaluate(f"clickMode({json.dumps(label)})")
                if mode == 'kill_events':
                    all_demos = state['demos']
                    state['demos'] = all_demos[:5]
                    page.evaluate("app.loadDemos()", await_promise=True)
                    page.evaluate("document.querySelector('.demo-card').click()")
                    assert page.wait_for("app.reel.sources[0]?.info && app.demos.length===5", 5)
                    # A first inspection can take minutes. All newly imported matches must
                    # appear immediately, including when the picker repeats an existing row.
                    page.evaluate("app.inspectionQueue = new Promise(r => window.resumeInspections = r); true")
                    state['demos'] = all_demos
                    page.evaluate("document.querySelector('.library-actions .add-demo-files')?.click()")
                    assert page.wait_for("document.querySelectorAll('.demo-card[aria-pressed=true]').length===20", 5)
                    assert page.evaluate("document.querySelectorAll('.demo-card').length") == 21
                    assert page.evaluate("app.reel.sources.map(s=>s.path)") == paths
                    page.evaluate("resumeInspections()")
                    page.evaluate("document.querySelector('.library-bottom .primary').click()")
                assert page.wait_for("app.reel.sources.length===20 && app.reel.sources.every(s=>s.info && !s.loading)", 10)
                if mode == 'duel':
                    page.evaluate("document.querySelectorAll('.duel-row select').forEach(s=>{s.value='b';s.dispatchEvent(new Event('change',{bubbles:true}))})")
                if mode == 'coop':
                    assert page.wait_for("document.querySelectorAll('.coop-round-pick').length===20", 5)
                    labels = page.evaluate("Array.from(document.querySelectorAll('.coop-round-pick'),el=>el.innerText)")
                    assert len(set(labels)) == 20
                    page.evaluate("document.querySelectorAll('.coop-round-pick input').forEach(b=>b.click())")
                assert page.wait_for("!app.reelWhyNot && new Set(app.reel.items.map(i=>i.path)).size===20", 8)
                page.evaluate("app.startReel(false)", await_promise=True)
                rows = state['submitted'][-1]['items']
                assert list(dict.fromkeys(row['demo'] for row in rows)) == paths
                assert {row['mode'] for row in rows} == {mode}
        finally:
            page.close()
