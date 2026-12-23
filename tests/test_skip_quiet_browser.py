"""The switch "skip 10 s without a kill" in the reel panel."""

import json
import time

import pytest

from povforge import cdp, cut_rules, effects
from test_workspace_browser import workspace_site

PATH = 'C:/Demos/match-0.dem'
SWITCH = "document.querySelector('.quiet-option input')"
ROW = "document.querySelector('.quiet-option').textContent"
ESTIMATE = "document.querySelector('.reel .estimate-main').textContent"


@pytest.fixture
def waiting_match(workspace_site):  # noqa: F811
    """Round 1: kills at 20, 28 and 70 s. Round 2: kills at 20 and 25 s, the player dies at 50 s."""
    url, state = workspace_site
    player = {'steamid': 'a', 'name': 'Example player', 'k': 5, 'd': 1, 'rounds_k': [3, 2], 'rounds_event_k': [3, 2],
              'rounds_died': [False, True], 'rounds_hs': [0, 0], 'rounds_clutch': [0, 0], 'rounds_won': [True, False]}
    times = [(1, 20, 'a', 'b'), (1, 28, 'a', 'c'), (1, 70, 'a', 'd'), (2, 20, 'a', 'b'), (2, 25, 'a', 'c'), (2, 50, 'b', 'a')]
    events = [{'round': r, 'tick': r * 10000 + t * 64, 'time': t, 'attacker': a, 'victim': v, 'weapon': 'ak47',
               'headshot': False, 'pov': True} for r, t, a, v in times]
    state['inspection_overrides'] = {PATH: {
        'rounds': 2, 'tickrate': 64, 'teams': [{'name': 'A', 'score': 1, 'players': [player]}, {'name': 'B', 'score': 1, 'players': []}],
        'recording_details': {'version': 1, 'seconds': {'a': [80, 50]}, 'events': events,
                              'rounds': [{'number': n, 'start': 0, 'end': 90} for n in (1, 2)]}}}
    state['effects'] = {'defaults': effects.DEFAULTS, 'presets': effects.PRESETS, 'transitions': [], 'grades': []}
    state['cut_rules'] = cut_rules.for_page()
    return url, state


def open_reel(browser, url, mode):
    page = browser.page()
    page.call('Page.enable')
    page.call('Page.addScriptToEvaluateOnNewDocument', source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
    page.call('Page.navigate', url=url)
    assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
    page.evaluate(f"""window.app=Alpine.$data(document.body);app.openReel(false,'{mode}');
        app.libraryOpen=false;app.addSources([{json.dumps(PATH)}],app.reel)""")
    assert page.wait_for("app.reel.items.length === (app.reel.content === 'kills' ? 1 : 2)", 8)
    return page


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_the_switch_shortens_the_estimate_is_saved_and_sent(waiting_match):
    url, state = waiting_match
    with cdp.Browser(size=(1264, 811)) as browser:
        page = open_reel(browser, url, 'kill_events')
        assert page.wait_for(SWITCH + "?.checkVisibility() && !" + SWITCH + ".checked", 6), 'off until the user wants it'
        assert '10 秒没击杀就跳过' in page.evaluate(ROW) and '3 秒' in page.evaluate(ROW) and '5 秒' in page.evaluate(ROW)
        # Round 1 from 10 s to 72 s, round 2 from 10 s to 33 s.
        assert '1:25 · 2 段' in page.evaluate(ESTIMATE)
        assert '会跳过' not in page.evaluate("[...document.querySelectorAll('.quiet-option small')].filter(s=>s.checkVisibility()).map(s=>s.textContent).join()")
        page.evaluate(SWITCH + '.click()')
        # Between the kills at 28 s and 70 s: 31 s to 65 s are left out.
        assert page.wait_for(ESTIMATE + ".includes('0:51 · 3 段')", 6)
        assert '会跳过 1 处，大约短 0:34' in page.evaluate(ROW)
        deadline = time.monotonic() + 20
        while not state['prefs'].get('reel_fx', {}).get('skip_quiet') and time.monotonic() < deadline:
            time.sleep(.05)
        assert state['prefs']['reel_fx']['skip_quiet'] is True, 'the choice is kept for the next video'
        # Another style is only a look: the switch stays as it is.
        page.evaluate("app.applyPreset('plain')")
        assert page.evaluate(SWITCH + '.checked') and page.evaluate('app.fxPreset') == 'plain'
        page.evaluate("document.querySelector('.reel .toolbar .btn.primary').click()")
        assert page.wait_for('app.showRun', 6)
        assert state['submitted'][-1]['effects']['skip_quiet'] is True
        assert page.evaluate('uiErrors') == []


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_each_mode_says_what_the_switch_does_there(waiting_match):
    url, state = waiting_match
    state['prefs']['reel_fx'] = {'skip_quiet': True}
    with cdp.Browser(size=(1264, 811)) as browser:
        page = open_reel(browser, url, 'kills_deaths')
        # The death at 50 s counts as well: a second gap, from the kill at 25 s.
        assert page.wait_for(SWITCH + "?.checked && " + ROW + ".includes('会跳过 2 处')", 6)
        assert '阵亡' in page.evaluate(ROW)
        page.evaluate("app.setReelContent('kills');app.pickReelRounds(app.reelGrids[0],'none');app.toggleReelRound(app.reelGrids[0].rounds[1].c)")
        assert page.wait_for(ROW + ".includes('没有这样的空档')", 6), 'nothing to skip: the user is told so'
        assert '阵亡' not in page.evaluate(ROW)
        page.evaluate("app.pickReelRounds(app.reelGrids[0],'none')")
        assert page.wait_for("!document.querySelector('.quiet-option .num').checkVisibility()", 6), 'no rounds yet'
        for mode in ('duel', 'coop'):
            page.evaluate(f"app.setReelContent('{mode}')")
            assert page.wait_for("!document.querySelector('.quiet-option')", 6), mode
        page.evaluate("app.lang='en';app.setReelContent('kill_events')")
        assert page.wait_for(ROW + ".includes('Skip 10 s without a kill') && " + ROW + ".includes('Gaps left out of this video: 1. It gets about 0:34 shorter.')", 6)
        assert page.evaluate('uiErrors') == []
