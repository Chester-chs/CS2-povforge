import json
from types import SimpleNamespace

from povforge.gui import server
from test_gui import FakeJob


def test_only_teamwork_upgrades_old_inspections(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    monkeypatch.setattr(server, '_inspect_cache', {})
    demo = tmp_path / 'cache.dem'
    demo.write_bytes(b'demo')
    cached = server._inspection_file(server._inspection_key(demo))
    cached.parent.mkdir(parents=True)
    from povforge.recording_details import VERSION
    previous = {'recording_details': {'version': VERSION}, 'map': 'de_dust2'}
    cached.write_text(json.dumps(previous))
    enriched = {**previous, 'coop_rounds': [], 'coop_version': 2, 'tickrate': 64}
    calls = []

    def inspect(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=json.dumps(enriched), stderr='')

    monkeypatch.setattr(server.subprocess, 'run', inspect)
    assert server.inspect_isolated(str(demo), tmp_path, details=True) == previous
    assert not calls
    assert server.inspect_isolated(str(demo), tmp_path, details=True, coop=True) == enriched
    server._inspect_cache.clear()
    assert server.inspect_isolated(str(demo), tmp_path, details=True, coop=True) == enriched
    assert len(calls) == 1


def test_teamwork_queue_restart_preserves_switches_and_tail_selection(tmp_path):
    from povforge import reel
    row = {'demo': 'a.dem', 'steamid': 'a', 'name': 'Alice', 'round': 2, 'mode': 'coop',
           'teammate': 'b', 'teammate_name': 'Bob', 'switches': [[490, 'b'], [620, 'a']]}
    cam = {'victim': True, 'placement': 'inline', 'selected': ['a.dem|a|430|e']}
    store = tmp_path / 'queue.json'
    server.Queue(FakeJob(), {}, store=store).add_reel('Clutch', [row], fx={'camera': cam})
    restored = server.Queue(FakeJob(), {}, store=store)
    assert restored.recovered
    item, = restored.snapshot()['items']
    saved, = item['reel']
    assert {k: saved[k] for k in row} == row
    assert item['effects']['camera']['placement'] == 'end'
    assert item['effects']['camera']['selected'] == cam['selected']
    spec = tmp_path / 'spec.json'
    spec.write_text(json.dumps({'items': item['reel']}))
    _, sources = reel.load_spec(spec)
    assert sources[0].teammate == 'b'
    assert sources[0].switches == ((490, 'b'), (620, 'a'))


def test_auto_clutch_rounds_keep_their_own_povs_after_restart(tmp_path):
    from povforge import reel
    from pytest import raises

    rows = [
        {'demo': 'match.dem', 'steamid': 'alice', 'round': 1, 'mode': 'coop',
         'teammate': 'bob', 'auto_director': True},
        {'demo': 'match.dem', 'steamid': 'charlie', 'round': 3, 'mode': 'coop',
         'teammate': '', 'auto_director': True},
    ]
    store = tmp_path / 'queue.json'
    server.Queue(FakeJob(), {}, store=store).add_reel('Clutches', rows, fx={'camera': {'victim': True}})
    saved, = server.Queue(FakeJob(), {}, store=store).snapshot()['items']
    spec = tmp_path / 'reel.json'
    spec.write_text(json.dumps({'items': saved['reel'], 'effects': saved['effects']}))
    assert [(item.round, item.teammate, item.auto_director) for item in reel.load_spec(spec)[1]] == [
        (1, 'bob', True), (3, '', True)]
    assert reel.load_effects(spec)['camera']['victim']
    with raises(ValueError):
        reel.ReelItem('a.dem', '1', 4, mode='coop', auto_director='yes')


def test_teamwork_library_indexes_both_players_and_profile(tmp_path, monkeypatch):
    from povforge import recordings, record_profiles
    prefs = {'output': str(tmp_path)}
    video = tmp_path / 'team.mp4'
    video.write_bytes(b'video')
    monkeypatch.setattr(recordings, 'read_duration', lambda path: 50)
    row = {'steamid': 'a', 'name': 'Alice', 'mode': 'coop', 'teammate': 'b', 'teammate_name': 'Bob'}
    recordings.remember(tmp_path, {'result': str(video), 'kind': 'reel', 'reel': [row, row]}, prefs, 5)
    info, = recordings.list_videos(tmp_path, prefs)['items']
    assert info['players'] == ['Alice', 'Bob']
    assert info['mode'] == 'coop'
    assert record_profiles.save(prefs, 'Clutch', 'coop', [])['mode'] == 'coop'
    solo = tmp_path / 'solo.mp4'
    solo.write_bytes(b'video')
    recordings.remember(tmp_path, {'result': str(solo), 'kind': 'reel',
                                   'reel': [{**row,'teammate':'','teammate_name':''}]}, prefs, 4)
    assert next(item['players'] for item in recordings.list_videos(tmp_path, prefs)['items']
                if item['path'] == str(solo)) == ['Alice']


def test_portable_copy_uses_its_recording_component_ahead_of_system_path(tmp_path, monkeypatch):
    import sys
    from povforge import hlae
    portable = tmp_path / 'hlae' / 'HLAE.exe'
    portable.parent.mkdir()
    portable.touch()
    old = tmp_path / 'older' / 'HLAE.exe'
    old.parent.mkdir()
    old.touch()
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(tmp_path / 'PovForge.exe'))
    monkeypatch.setattr(hlae.shutil, 'which', lambda name: str(old))
    assert hlae.find_hlae(hlae.RecordSettings()) == portable
    assert hlae.find_hlae(hlae.RecordSettings(hlae_path=str(old))) == old
