"""The format choice of the reel page and the cut editor's vertical export, in the page.
The API is the fake one of the workspace tests; nothing is recorded or encoded."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_reel_format_choice_sends_the_vertical_title_and_line(workspace_site):  # noqa: F811
    url, state = workspace_site
    screenshots = os.environ.get('POVFORGE_UI_SHOTS')
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("""window.app = Alpine.$data(document.body);
              app.reelOpen=true; app.libraryOpen=false; app.reel.content='kill_events'; app.reel.title='Test'; app.reel.steamid='a';
              const details={version:1,seconds:{a:[25,18]},rounds:[{number:1,start:0,end:30},{number:2,start:0,end:30}],
                events:[{round:1,tick:100,time:10,attacker:'a',victim:'b',weapon:'ak47',headshot:true,pov:true},
                        {round:1,tick:150,time:15,attacker:'a',victim:'c',weapon:'m4a1',headshot:false,pov:true}]};
              app.reel.sources=[{path:'C:/Demos/match.dem',info:{map_pretty:'Dust2',recording_details:details,
                teams:[{players:[{steamid:'a',name:'Example player'}]},{players:[{steamid:'b',name:'Victim'}]}],duels:[]}}];
              app.reel.items=[{path:'C:/Demos/match.dem',steamid:'a',round:1,mode:'kill_events',key:'one',name:'Example player'}];
              app.fx={...app.fxMeta.defaults};""")
            assert page.wait_for("document.querySelector('.aspect-options')?.offsetHeight > 0", 5)
            assert page.evaluate("document.querySelector('[data-aspect=landscape]').getAttribute('aria-checked')") == 'true'
            assert page.evaluate("document.querySelector('.vertical-setup')") is None

            page.evaluate("document.querySelector('[data-aspect=portrait]').click()")
            assert page.wait_for("app.fx.aspect === 'portrait' && document.querySelector('.vertical-setup')?.offsetHeight > 0", 3)
            assert page.evaluate("document.querySelector('.vp-title').textContent") == 'Test'
            assert page.evaluate("document.querySelector('.vp-sub').textContent") == 'Dust2 · 2 杀'
            assert page.evaluate("document.querySelector('#vertical-title').placeholder") == 'Test'
            page.evaluate("let t=document.querySelector('#vertical-title');t.value='m0NESY 一打二';t.dispatchEvent(new Event('input',{bubbles:true}))")
            assert page.wait_for("document.querySelector('.vp-title').textContent === 'm0NESY 一打二'", 3)
            if screenshots:
                Path(screenshots).mkdir(parents=True, exist_ok=True)
                for theme in ('light', 'dark'):
                    page.evaluate(f"app.prefs.appearance='{theme}';app.applyTheme();"
                                  "document.querySelector('.aspect-options').scrollIntoView({block:'start'})")
                    page.screenshot(Path(screenshots) / f'vertical-format-{theme}.png')
                page.evaluate("app.prefs.appearance='light';app.applyTheme()")

            page.evaluate("document.querySelector('#vertical-stats').click()")
            assert page.wait_for("app.verticalStats === false && document.querySelector('.vp-sub').offsetHeight === 0", 3)
            page.evaluate("app.startReel(false)", await_promise=True)
            fx = state['submitted'][-1]['effects']
            assert (fx['aspect'], fx['vertical_title'], fx['vertical_sub']) == ('portrait', 'm0NESY 一打二', '')

            # Both formats; the empty title falls back to the reel's name, the line to maps and kills.
            page.evaluate("app.verticalStats=true;app.verticalTitle='';document.querySelector('[data-aspect=both]').click()")
            assert page.wait_for("app.fx.aspect === 'both'", 3)
            page.evaluate("app.startReel(false)", await_promise=True)
            fx = state['submitted'][-1]['effects']
            assert (fx['aspect'], fx['vertical_title'], fx['vertical_sub']) == ('both', 'Test', 'Dust2 · 2 杀')
            assert fx['vertical_layout'] == 'full'
            # The zoomed layout: chosen on the page, shown in the small preview, sent with the reel.
            page.evaluate("document.querySelector('[data-vlayout=zoom]').click()")
            assert page.wait_for("app.fx.vertical_layout === 'zoom' && document.querySelector('.vertical-preview').dataset.layout === 'zoom'", 3)
            assert page.evaluate("getComputedStyle(document.querySelector('.vp-radar')).display") == 'block'
            if screenshots:
                page.evaluate("document.querySelector('.aspect-options').scrollIntoView({block:'start'})")
                page.screenshot(Path(screenshots) / 'vertical-format-zoom.png')
            page.evaluate("app.startReel(false)", await_promise=True)
            assert state['submitted'][-1]['effects']['vertical_layout'] == 'zoom'
            # A style never changes the format: it is kept like the music.
            page.evaluate("app.applyPreset('plain')")
            assert page.evaluate("[app.fx.aspect, app.fx.vertical_layout]") == ['both', 'zoom']
            assert page.evaluate("app.fxLook({aspect:'portrait',vertical_layout:'zoom'}) === app.fxLook({})")

            page.evaluate("document.querySelector('[data-aspect=landscape]').click()")
            assert page.wait_for("app.fx.aspect === 'landscape' && !document.querySelector('.vertical-setup')", 3)
            page.evaluate("app.startReel(false)", await_promise=True)
            fx = state['submitted'][-1]['effects']
            assert (fx['aspect'], fx['vertical_title'], fx['vertical_sub']) == ('landscape', '', '')

            page.evaluate("document.querySelector('[data-aspect=portrait]').click()")
            page.call('Emulation.setDeviceMetricsOverride', width=900, height=812, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("document.documentElement.scrollWidth <= 900", 3)
            assert page.evaluate("uiErrors") == []
        finally:
            page.close()


def test_editor_sends_the_vertical_format_and_counts_it_as_an_edit():
    script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8') + ';this.state = movieEditorState();', sandbox);
const s = sandbox.state;
s.lang = 'zh';
s.editor = {name: 'm0NESY 高光集锦.mp4', cuts: [], tracks: [], image: null, intro: 3, game: null, gameVolume: 1,
            aspect: 'landscape', verticalTitle: ''};
assert.ok(!s.editChanged());
assert.strictEqual(s.editOptions().aspect, 'landscape');
s.editor.aspect = 'portrait';
assert.ok(s.editChanged());
let o = s.editOptions();
assert.strictEqual(o.aspect, 'portrait');
assert.strictEqual(o.vertical_title, 'm0NESY 高光集锦');
assert.strictEqual(o.vertical_layout, 'full');
s.editor.verticalLayout = 'zoom';
assert.strictEqual(s.editOptions().vertical_layout, 'zoom');
s.editor.verticalTitle = '  一打三  ';
assert.strictEqual(s.editOptions().vertical_title, '一打三');
console.log('ok');
"""
    result = subprocess.run(['node', '-', str(ROOT / 'povforge/gui/static/editor.js')], input=script,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'ok'


def test_texts_for_the_format_exist_in_both_languages():
    script = r"""
const fs = require('fs'), vm = require('vm');
const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8') + ';this.T = TEXT;', sandbox);
console.log(JSON.stringify(sandbox.T));
"""
    result = subprocess.run(['node', '-', str(ROOT / 'povforge/gui/static/text.js')], input=script,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stderr
    texts = json.loads(result.stdout)
    keys = ['aspectTitle', 'aspectLabel', 'aspectHelp', 'aspect_landscape', 'aspect_portrait', 'aspect_both',
            'aspectNote_landscape', 'aspectNote_portrait', 'aspectNote_both', 'verticalTitle', 'verticalStats',
            'verticalKills', 'aspectTime', 'playVertical', 'verticalLayout', 'vlayout_full', 'vlayout_zoom',
            'vlayoutNote_full', 'vlayoutNote_zoom']
    for lang in ('zh', 'en'):
        assert all(texts[lang].get(k) for k in keys), lang
    assert '{n}' in texts['zh']['verticalKills'] and '{n}' in texts['en']['verticalKills']
