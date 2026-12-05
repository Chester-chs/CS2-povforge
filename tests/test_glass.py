import pytest
from PIL import Image, ImageChops

from povforge import cdp
from test_workspace_browser import workspace_site


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_displacement_bends_the_rim_and_preserves_the_centre(workspace_site, tmp_path):
    url, _ = workspace_site
    with cdp.Browser(size=(920, 620)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("window.Alpine && document.querySelector('.library')", 8)
            # A fixed grid isolates geometric displacement from highlights, tint
            # and shadow. The lens is mounted by the same code as the video controls.
            page.evaluate("""
                const board = document.createElement('div');
                board.style.cssText = 'position:fixed;top:24px;left:24px;width:510px;height:110px;z-index:1000;' +
                    'background:repeating-conic-gradient(#2244da 0 25%,#f8e38b 0 50%) 0 0/16px 16px';
                const lens = document.createElement('div');
                lens.id = 'test-lens'; lens.className = 'glass-surface';
                lens.style.cssText = 'position:absolute;left:10px;top:16px;height:64px;width:440px;' +
                    '--glass-radius:16px;--glass-tint:transparent';
                board.append(lens); document.body.append(board);
                window.testFilter = () => document.getElementById(
                    lens.style.getPropertyValue('--glass-filter').slice(5,-1));
                true
            """)
            for width in (440, 325):
                page.evaluate(f"document.getElementById('test-lens').style.width='{width}px'")
                assert page.wait_for(f"testFilter()?.querySelector('feImage').getAttribute('width') === '{width}'", 5)
                clip = dict(x=34, y=40, width=width, height=64)
                def capture(name):
                    page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))", await_promise=True)
                    screenshot = page.screenshot(tmp_path / f"{width}-{name}.png", clip)
                    with Image.open(screenshot) as image:
                        return image.convert("RGB")

                node = "testFilter().querySelector('feDisplacementMap')"
                scale = page.evaluate(f"{node}.getAttribute('scale')")
                normal = capture("lens")
                page.evaluate(f"{node}.setAttribute('scale', '0')")
                delta = ImageChops.difference(normal, capture("flat"))
                rim = delta.crop((20, 1, width - 20, 8)).getchannel("R").histogram()
                assert sum(rim[10:]) > sum(rim) * .025
                centre = delta.crop((30, 22, width - 30, 42))
                assert all(high <= 2 for _, high in centre.getextrema())
                page.evaluate(f"{node}.setAttribute('scale', '{scale}')")
        finally:
            page.close()
