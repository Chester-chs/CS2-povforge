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

                nodes = "Array.from(testFilter().querySelectorAll('feDisplacementMap'))"
                scales = page.evaluate(f"{nodes}.map(n=>Number(n.getAttribute('scale')))")
                assert len(scales) == 3 and 0 < scales[0] < scales[1] < scales[2]
                assert (scales[2] - scales[0]) / scales[1] < .12
                normal = capture("lens")
                page.evaluate(f"{nodes}.forEach(n=>n.setAttribute('scale', '0'))")
                delta = ImageChops.difference(normal, capture("flat"))
                rim = delta.crop((20, 1, width - 20, 8)).getchannel("R").histogram()
                assert sum(rim[10:]) > sum(rim) * .025
                centre = delta.crop((30, 22, width - 30, 42))
                assert all(high <= 2 for _, high in centre.getextrema())
                page.evaluate(f"{nodes}.forEach((n,i)=>n.setAttribute('scale', {scales}[i]))")
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_snell_map_points_inwards_and_is_reused_across_theme_and_scroll(workspace_site):
    url, _ = workspace_site
    with cdp.Browser(size=(1100, 720)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("window.Alpine && Alpine.$data(document.body).booted", 12)
            page.evaluate("""
                window.panel = document.createElement('div');
                panel.className = 'glass-surface';
                panel.style.cssText = 'position:fixed;left:40px;top:90px;width:320px;height:80px;' +
                  '--glass-radius:20px;--glass-rim:16px;--glass-ior:1.5;--glass-depth:12px';
                window.flat=panel.cloneNode();flat.style.top='190px';
                flat.style.setProperty('--glass-ior','1');flat.style.setProperty('--glass-dispersion','0');
                document.body.append(panel,flat);
                window.optics = el=>document.getElementById(el.style.getPropertyValue('--glass-filter').slice(5,-1));
                window.samples = async el=>{
                  const image=new Image();image.src=optics(el).querySelector('feImage').getAttribute('href');
                  await image.decode();
                  const c=document.createElement('canvas');c.width=image.width;c.height=image.height;
                  const ctx=c.getContext('2d');ctx.drawImage(image,0,0);
                  const at=(x,y)=>Array.from(ctx.getImageData(x,y,1,1).data).slice(0,2);
                  return [[c.width,c.height], at(80,20), at(0,20), at(159,20), at(80,0), at(80,39),
                          at(3,3), at(80,3), at(80,7)];
                };true
            """)
            assert page.wait_for("panel.hasAttribute('data-glass-ready') && flat.hasAttribute('data-glass-ready')", 5)
            size, center, left, right, top, bottom, corner, halfway, join = page.evaluate(
                "samples(panel)", await_promise=True)
            assert size == [160, 40] and center == join == [128, 128]
            assert left[0] > 150 and right[0] < 106 and left[1] == right[1] == 128
            assert top[1] > halfway[1] > 128 and bottom[1] < 106 and top[0] == bottom[0] == 128
            assert corner[0] == corner[1] > 128
            assert page.evaluate("samples(flat)", await_promise=True)[1:] == [[128, 128]] * 8
            assert page.evaluate("optics(flat).querySelectorAll('feDisplacementMap').length") == 1
            assert page.evaluate("optics(panel).querySelectorAll('feImage').length") == 1
            assert page.evaluate("optics(panel).querySelectorAll('feColorMatrix').length") == 3
            assert page.evaluate("optics(panel).querySelectorAll('feBlend').length") == 2
            page.evaluate("""
                window.newMaps=0;
                new MutationObserver(xs=>newMaps+=xs.length).observe(optics(panel),{subtree:true,attributes:true});
                window.highlight=()=>getComputedStyle(panel,'::before');
                window.app=Alpine.$data(document.body);app.previewAppearance('glass_transparency',80);
                document.querySelector('main').scrollTop=130;true
            """)
            assert page.evaluate("highlight().maskComposite.includes('exclude') && highlight().backgroundImage.includes('gradient')")
            light = page.evaluate("Number(highlight().opacity)")
            page.evaluate("app.setAppearance('dark')", await_promise=True)
            dark = page.evaluate("Number(highlight().opacity)")
            assert .25 < dark < light <= 1
            assert page.evaluate("new Promise(r=>setTimeout(()=>r(newMaps),130))", await_promise=True) == 0
            page.evaluate("""
                window.player=document.createElement('pov-player');
                player.style.cssText='position:fixed;left:10px;top:300px;width:500px;height:100px';
                player.innerHTML='<video muted></video>';document.body.append(player);true
            """)
            assert page.wait_for("player.querySelector('.media-transport')?.hasAttribute('data-glass-ready')", 5)
            page.evaluate("""
                window.dock=player.querySelector('.media-transport');
                window.live=document.getElementById(dock.style.getPropertyValue('--glass-live-filter').slice(5,-1));
                player.setAttribute('data-playing','');true
            """)
            assert page.evaluate("getComputedStyle(dock).backdropFilter.includes(live.id)")
            assert page.evaluate("live.querySelectorAll('feDisplacementMap').length") == 1
            assert page.evaluate("live.querySelector('feImage').getAttribute('href')===optics(dock).querySelector('feImage').getAttribute('href')")
            for name, value in [('forced-colors', 'active'), ('prefers-reduced-transparency', 'reduce')]:
                page.call("Emulation.setEmulatedMedia", features=[dict(name=name, value=value)])
                assert page.evaluate("highlight().content==='none' && getComputedStyle(panel).backdropFilter==='none'")
                assert page.evaluate("getComputedStyle(dock).backdropFilter==='none'")
            page.evaluate("player.remove()")
            assert page.wait_for("!live.isConnected && !dock.style.getPropertyValue('--glass-filter')", 4)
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
            # The list can be ready underneath the opaque launch screen.
            assert page.wait_for("!document.querySelector('.launch')", 5)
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
