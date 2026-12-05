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


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_library_and_source_sheets_show_the_workspace_through_their_rows(workspace_site, tmp_path):
    url, state = workspace_site
    state["demos"] = [dict(path=f"C:/Demos/match-{i}.dem", name=f"match-{i}.dem") for i in range(80)]
    with cdp.Browser(size=(1280, 860)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 80", 15)
            page.evaluate("document.querySelectorAll('.modes button')[1].click()")
            for stage, selector in [("library", ".library-list"), ("sources", ".reel .workspace-sheet")]:
                if stage == "sources":
                    page.evaluate("document.querySelector('.demo-card').click()")
                    assert page.wait_for("!document.querySelector('.library-bottom button').disabled", 5)
                    page.evaluate("document.querySelector('.library-bottom button').click()")
                assert page.wait_for(f"document.querySelector('{selector}').checkVisibility() && document.querySelector('{selector}').hasAttribute('data-glass-ready')", 10)
                page.evaluate(f"window.sheet = document.querySelector('{selector}');window.work = document.querySelector('.glass-workspace')")
                assert page.evaluate("getComputedStyle(work).backgroundImage.includes('gradient')")
                # An 80-match list has the same small optical texture as a one-row source list.
                lip = page.evaluate("getComputedStyle(sheet, '::before').height")
                texture = page.evaluate("document.getElementById(sheet.style.getPropertyValue('--glass-filter').slice(5,-1)).querySelector('feImage').getAttribute('height')")
                assert 0 < float(texture) == float(lip.removesuffix("px")) < 32
                clip = page.evaluate("""(()=>{const r=sheet.getBoundingClientRect();
                  return {x:Math.round(r.left+r.width*.64),y:Math.round(r.top+20),width:12,height:10}})()""")
                for theme in ("light", "dark"):
                    page.evaluate(f"Alpine.$data(document.body).setAppearance('{theme}')")
                    # Changing only the light behind the sheet must change the
                    # row pixels. An opaque list would produce identical crops.
                    crops = []
                    for color in ("#203040", "#e0c0a0"):
                        page.evaluate(f"work.style.background='{color}'")
                        page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))", await_promise=True)
                        with Image.open(page.screenshot(tmp_path / "sheet.png", clip)) as image:
                            crops.append(image.convert("RGB"))
                    delta = ImageChops.difference(*crops)
                    assert all(high > 15 for _, high in delta.getextrema()), (stage, theme)
                    page.evaluate("work.style.removeProperty('background')")
            page.call("Emulation.setEmulatedMedia", features=[dict(name="prefers-reduced-transparency", value="reduce")])
            assert page.evaluate("getComputedStyle(sheet,'::before').content==='none' && getComputedStyle(work).backgroundImage==='none'")
        finally:
            page.close()
