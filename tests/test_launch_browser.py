"""Check the launch animation on a fresh page with the real application assets."""

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site  # noqa: F401


@pytest.mark.skipif(cdp.find_browser() is None, reason="Edge/Chrome required")
def test_launch_and_skip(workspace_site):
    url, _ = workspace_site
    with cdp.Browser(size=(920, 650)) as browser:
        page = browser.page()
        try:
            page.call("Page.enable")
            page.call("Page.addScriptToEvaluateOnNewDocument", source="""
                document.addEventListener('DOMContentLoaded', () => {
                  const layer = document.querySelector('.launch');
                  window.brand = layer?.textContent.trim() || '';
                  window.animating = layer?.getAnimations().some(a => a.animationName === 'launch-out') || false;
                  if (location.hash === '#skip') {
                    window.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape'}));
                  }
                  window.dismissed = !document.querySelector('.launch');
                  window.checked = location.hash;
                });
            """)
            for mode in ('play', 'skip', 'reduce'):
                page.call("Emulation.setEmulatedMedia", features=[{
                    "name": "prefers-reduced-motion", "value": "reduce" if mode == "reduce" else "no-preference"
                }])
                # A new document, not a same-page fragment change.
                page.call("Page.navigate", url="about:blank")
                assert page.wait_for("location.href === 'about:blank'", 5)
                page.call("Page.navigate", url=f"{url}#{mode}")
                assert page.wait_for(f"window.checked === '#{mode}'", 15)
                assert page.evaluate("window.brand") == ("" if mode == "reduce" else "POVForge")
                assert page.evaluate("window.animating") == (mode != "reduce")
                assert page.evaluate("window.dismissed") == (mode != "play")
                assert page.wait_for("!document.querySelector('.launch') && !!document.querySelector('.demo-card')", 15)
        finally:
            page.close()
