"""Render continuous and round-based progress against the isolated test API."""

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_continuous_progress_does_not_display_fake_percent_or_other_match_rounds(workspace_site):
    url, _ = workspace_site
    with cdp.Browser(size=(960, 812)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            # The fake API would otherwise replace the live test job with its idle snapshot.
            page.evaluate("""window.app=Alpine.$data(document.body);
                window.originalGet=app.get.bind(app);
                app.get=p=>['/api/state','/api/job'].includes(p)?new Promise(()=>{}):originalGet(p);
                app.job={...app.job,state:'running',kind:'match',item:1,stage:'record',
                         elapsed:125,continuous_match:true,step:[0,1],player:'Example player'};
                app.showRun=true""")
            assert page.wait_for("document.querySelector('.run .bar.continuous')?.checkVisibility()", 4)
            assert page.evaluate("""!document.querySelector('.run .rounds').checkVisibility()
                && !document.querySelector('.run .bar').hasAttribute('aria-valuenow')
                && document.querySelector('.progress-top').innerText.includes('2:05')
                && !document.querySelector('.progress-top').innerText.includes('%')
                && !document.querySelector('.run .steps').innerText.includes('0 / 1')""")
            page.evaluate("""app.job={...app.job,planned:[2,4],step:[1,2],continuous_match:false}""")
            assert page.wait_for("""document.querySelector('.run .bar')?.getAttribute('aria-valuenow')==='36'
                && document.querySelector('.progress-top').innerText.includes('36%')
                && document.querySelector('.run .rounds').checkVisibility()
                && document.querySelectorAll('.run .round').length===2""", 4)
        finally:
            page.close()
