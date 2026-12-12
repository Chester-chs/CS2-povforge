import pytest

from povforge import cdp, effects
from test_workspace_browser import workspace_site


@pytest.mark.skipif(cdp.find_browser() is None,reason='Edge/Chrome required')
def test_match_and_reel_trial_controls_keep_the_selected_rounds_and_effects(workspace_site):
    url, state = workspace_site
    state['effects'] = {'defaults': effects.normalize({}), 'presets': {}}
    with cdp.Browser(size=(1280,800)) as browser:
        page = browser.page()
        try:
            page.call('Page.navigate',url=url)
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length===5",16)
            page.evaluate("window.app=Alpine.$data(document.body);app.openMatchMode()")
            page.evaluate("app.pickDemo(app.demos[0].path)",await_promise=True)
            page.evaluate("app.pickPlayer(app.playersOf(app.demo)[0])")
            assert page.wait_for("document.querySelector('.sample-match')?.checkVisibility()",4)
            assert page.wait_for("document.querySelectorAll('.after-pick button[role=radio]').length >= 3", 3)
            page.evaluate("document.querySelectorAll('.after-pick button[role=radio]')[2].click()")
            assert page.wait_for("document.querySelector('.after-pick .round')?.checkVisibility()", 3)
            page.evaluate("""document.querySelectorAll('.after-pick .rounds-top button')[1].click();
                document.querySelectorAll('.after-pick .round')[1].click()""")
            page.call('Emulation.setDeviceMetricsOverride',width=900,height=812,deviceScaleFactor=1,mobile=False)
            assert page.wait_for("document.querySelector('.sample-match').getBoundingClientRect().right<=900",3)
            page.evaluate("document.querySelector('.sample-match').click()")
            assert page.wait_for("app.showRun",4)
            assert state['submitted'][0]['trial'] and state['submitted'][0]['rounds'] == [2]
            assert state['submitted'][0]['continuous_match'] is False
            page.evaluate("app.showRun=false;app.openReel(true,'kill_events');app.fx.kill_counter=true")
            assert page.wait_for("!document.querySelector('.sample-reel').disabled",4)
            page.evaluate("document.querySelector('.sample-reel').click()")
            assert page.wait_for("app.showRun",4)
            assert state['submitted'][-1]['trial']
            assert state['submitted'][-1]['effects']['kill_counter']
            assert state['submitted'][-1]['items'][0]['mode'] == 'kill_events'
            page.evaluate("app.job={...app.job,state:'done',trial:true,kind:'reel',item:1,sample:{map:'Mirage',round:2,player:'Alpha',reason:'kill'}}")
            assert page.wait_for("document.querySelector('.trial-record')?.checkVisibility()",4)
            assert 'Mirage' in page.evaluate("document.querySelector('.run .title-block p').textContent")
            assert page.wait_for("document.querySelector('.trial-preview video')?.dataset.sample==='1'",3)
        finally:
            page.close()
