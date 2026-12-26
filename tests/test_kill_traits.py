"""Kill types read from demos (smoke, no-scope, wallbang, blind, in the air, long range)
and the filter that keeps only kills of the chosen types, on the page and in recording."""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import record_profiles
from povforge.demo import kill_traits
from povforge.model import KILL_TRAITS, LONG_RANGE, Death, Player, Round
from povforge.reel import ReelItem, load_spec
from povforge.reel_events import select_views
from test_workspace_browser import workspace_site  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def test_kill_types_come_from_the_demo_fields():
    assert kill_traits({}) == ()
    assert kill_traits({'thrusmoke': True, 'noscope': True, 'penetrated': 2, 'attackerblind': True,
                        'attackerinair': True, 'distance': LONG_RANGE}) == KILL_TRAITS
    # Missing values (a disconnected player) never count, and the order is always KILL_TRAITS.
    assert kill_traits({'distance': float('nan'), 'noscope': float('nan'), 'penetrated': None}) == ()
    assert kill_traits({'distance': LONG_RANGE - .1, 'penetrated': 1, 'thrusmoke': 1}) == ('smoke', 'wallbang')
    assert kill_traits({'distance': 'far'}) == ()


def test_parsed_kills_carry_their_types_into_the_recording_details():
    import pandas as pd
    from povforge.demo import _read_deaths
    from povforge.recording_details import VERSION, build
    rows = pd.DataFrame([dict(tick=100, attacker_steamid='a', user_steamid='b', weapon='awp', headshot=True,
                              noscope=True, thrusmoke=False, penetrated=0, distance=41.0),
                         dict(tick=200, attacker_steamid='a', user_steamid='c', weapon='ak47', headshot=False,
                              noscope=False, thrusmoke=True, penetrated=1, distance=12.0)])

    class Parser:
        def parse_event(self, name, **kwargs):
            return rows

    deaths = _read_deaths(Parser())
    assert [d.traits for d in deaths] == [('noscope', 'long'), ('smoke', 'wallbang')]
    data = SimpleNamespace(tickrate=10, players=[Player('a', 'A')], rounds=[Round(1, 0, 500)], deaths=deaths,
                           last_tick=500)
    events = build(data)['events']
    assert [e['traits'] for e in events] == [['noscope', 'long'], ['smoke', 'wallbang']]
    assert VERSION >= 4        # older saved inspections are read again to get the types


def test_the_filter_keeps_one_of_the_chosen_types_with_one_of_the_chosen_weapons():
    item = ReelItem('x.dem', 'a', 1, 'kill_events', traits=['long', 'smoke', 'smoke'])
    assert item.traits == ('smoke', 'long') and item.filtered
    assert not ReelItem('x.dem', 'a', 1).filtered
    smoke_ak = Death(1, 'b', 'a', 'ak47', traits=('smoke',))
    plain_awp = Death(2, 'b', 'a', 'awp')
    assert item.matches(smoke_ak) and not item.matches(plain_awp)
    both = ReelItem('x.dem', 'a', 1, 'kill_events', weapons=['awp'], traits=['smoke'])
    assert not both.matches(smoke_ak) and not both.matches(plain_awp)
    assert ReelItem('x.dem', 'a', 1, weapons=['awp']).matches(plain_awp)
    for bad in (['smoke;x'], 'smoke', [None], ['headshot']):
        with pytest.raises(ValueError):
            ReelItem('x.dem', 'a', 1, traits=bad)


def demo():
    return SimpleNamespace(tickrate=10, players=[Player('a', 'A'), Player('b', 'B')], rounds=[Round(1, 0, 600)],
                           deaths=[Death(100, 'b', 'a', 'ak47'), Death(150, 'c', 'a', 'awp', traits=('smoke',)),
                                   Death(350, 'd', 'a', 'ak47', traits=('wallbang',)),
                                   Death(500, 'e', 'a', 'awp', traits=('noscope', 'long'))])


@pytest.mark.parametrize('traits,weapons,kills', [
    (['smoke'], [], [(100, 150, 350, 500)]),       # one matching kill keeps the round whole
    (['wallbang', 'noscope'], [], [(100, 150, 350, 500)]),
    (['long'], ['ak47'], []),                      # long-range kills, but none with the AK
    (['smoke'], ['awp'], [(150,)]),                # the other AWP was not through smoke
    ([], [], [(100, 150, 350, 500)]),
])
def test_kill_types_qualify_rounds_without_weapons_and_individual_kills_with_weapons(traits, weapons, kills):
    item = ReelItem('x.dem', 'a', 1, 'kill_events', weapons=weapons, traits=traits)
    views = select_views([item], {'x.dem': (demo(), {})}, 5, 3)
    assert [v.kill_ticks for v in views] == kills


def test_the_kill_types_are_kept_in_specs_queues_and_presets(tmp_path):
    from povforge.gui.server import Queue
    from test_gui import FakeJob
    spec = tmp_path / 'spec.json'
    spec.write_text(json.dumps({'items': [{'demo': 'x.dem', 'steamid': 'a', 'round': 1, 'traits': ['long', 'smoke']}]}))
    assert load_spec(spec)[1][0].traits == ('smoke', 'long')
    queue = Queue(FakeJob(), {}, store=tmp_path / 'queue.json')
    queue.add_reel('Smokes', [{'demo': 'x.dem', 'steamid': 'a', 'round': 1, 'mode': 'kill_events', 'traits': ['smoke']}])
    restored = Queue(FakeJob(), {}, store=tmp_path / 'queue.json')
    assert restored.snapshot()['items'][0]['reel'][0]['traits'] == ['smoke']
    prefs = {'record_fps': 60}
    row = record_profiles.save(prefs, 'Smoke kills', 'kill_events', ['awp'], ['noscope', 'smoke'])
    assert row['traits'] == ['smoke', 'noscope'] and record_profiles.apply(prefs, 'Smoke kills')['traits'] == row['traits']
    # Presets saved before kill types had no such field.
    old = record_profiles.normalize({'name': 'Old', 'mode': 'kills', 'weapons': ['awp']})
    assert old['traits'] == []
    with pytest.raises(ValueError):
        record_profiles.save(prefs, 'Bad', 'kills', [], ['spray'])


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_the_page_and_the_recording_pick_the_same_shots_for_kill_types(tmp_path):
    events = [dict(round=1, time=d.tick / 10, tick=d.tick, attacker=d.attacker_steamid, victim=d.victim_steamid,
                   weapon=d.weapon, pov=True, traits=list(d.traits)) for d in demo().deaths]
    expected = {}
    for traits in (['smoke'], ['wallbang', 'noscope'], []):
        views = select_views([ReelItem('x.dem', 'a', 1, 'kill_events', traits=traits)], {'x.dem': (demo(), {})}, 5, 3)
        expected[','.join(traits)] = [[v.start_tick / 10, v.end_tick / 10] for v in views]
    script = r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(path.dirname(process.argv[2]),f),'utf8')).join(';'),{
 document:{addEventListener:(_,fn)=>fn()},Alpine:{data:(_,fn)=>factory=fn},setTimeout,clearTimeout});
async function main(){
 const input=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
 const app=factory();app.lang='zh';app.toast=()=>{};app.scrollContentTop=()=>{};
 const player={steamid:'a',name:'A',rounds_k:[4],rounds_event_k:[4]};
 const info={map_pretty:'Dust2',teams:[{players:[player]}],recording_details:{rounds:[{number:1,end:60}],seconds:{a:[60]},events:input.events}};
 app.reel.sources=[{path:'x.dem',info,steamid:'a'}];app.reel.steamid='a';app.reel.content='kill_events';
 app.reel.weapons=[];
 const shots={};
 for (const key of Object.keys(input.expected)) {
   app.reel.traits=key?key.split(','):[];app.recompute();
   shots[key]=(app.reelShots||[]).map(s=>[s.start,s.end]);
 }
 assert.deepStrictEqual(JSON.parse(JSON.stringify(shots)),input.expected);
 // Every type is counted, and a kill's types are named in its line.
 assert.deepStrictEqual(JSON.parse(JSON.stringify(app.traitCounts)),{smoke:1,wallbang:1,noscope:1,long:1});
 assert.match(app.eventLabel(input.events[1],info),/穿烟/);
 assert.deepStrictEqual(Array.from(app.killTraits),input.order);
 app.reel.traits=['smoke'];app.recompute();
 let sent;app.post=async(url,body)=>{sent=body;return {queue:{items:[]},state:'idle'}};
 app.fx={};await app.startReel(false);
 assert.deepStrictEqual(Array.from(sent.items[0].traits),['smoke']);
 console.log('ok');
}
main().catch(e=>{console.error(e);process.exit(1)});
'''
    data = tmp_path / 'input.json'
    data.write_text(json.dumps({'events': events, 'expected': expected, 'order': list(KILL_TRAITS)}), encoding='utf-8')
    result = subprocess.run(['node', '-', str(ROOT / 'povforge/gui/static/app.js'), str(data)],
                            input=script, capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(shutil.which('node') is None, reason='Node required')
def test_the_kill_type_row_filters_rounds_in_the_browser(workspace_site):  # noqa: F811
    import os
    from povforge import cdp
    if cdp.find_browser() is None:
        pytest.skip('Edge/Chrome required')
    url, state = workspace_site
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("""window.app = Alpine.$data(document.body);
              app.reelOpen=true; app.libraryOpen=false; app.reel.content='kill_events'; app.reel.steamid='a';
              const events=[{round:1,tick:100,time:10,attacker:'a',victim:'b',weapon:'ak47',pov:true,traits:['smoke']},
                            {round:2,tick:300,time:12,attacker:'a',victim:'c',weapon:'awp',pov:true,traits:['noscope','long']}];
              app.reel.sources=[{path:'C:/Demos/match.dem',steamid:'a',info:{map_pretty:'Dust2',duels:[],
                teams:[{players:[{steamid:'a',name:'A',rounds_k:[1,1],rounds_event_k:[1,1]}]}],
                recording_details:{version:4,seconds:{a:[30,30]},rounds:[{number:1,start:0,end:30},{number:2,start:0,end:30}],events}}}];
              app.reel.weapons=[]; app.reel.traits=[]; app.recompute();""")
            assert page.wait_for("document.querySelector('[data-trait=smoke]')?.offsetHeight > 0", 5)
            assert page.evaluate("document.querySelector('[data-trait=noscope] .trait-count').textContent") == '1'
            assert page.evaluate("app.reel.items.length") == 2
            page.evaluate("document.querySelector('[data-trait=smoke]').click()")
            assert page.wait_for("app.reel.items.length === 1 && app.reel.items[0].round === 1", 3)
            assert page.evaluate("document.querySelector('[data-trait=smoke]').getAttribute('aria-pressed')") == 'true'
            if os.environ.get('POVFORGE_UI_SHOTS'):
                folder = Path(os.environ['POVFORGE_UI_SHOTS'])
                folder.mkdir(parents=True, exist_ok=True)
                page.evaluate("document.querySelector('.weapon-filter').scrollIntoView({block:'start'})")
                page.screenshot(folder / 'kill-types.png')
            page.evaluate("document.querySelector('[data-trait=smoke]').click()")
            assert page.wait_for("app.reel.items.length === 2", 3)
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()
