import pytest
from PIL import Image

from povforge import cdp
from test_workspace_browser import workspace_site


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_caption_and_workspace_share_one_accent_and_light_arc(workspace_site, tmp_path):
    url, state = workspace_site
    state['prefs']['accent'] = 'orange'
    with cdp.Browser() as browser:
        page = browser.page()
        try:
            page.call('Emulation.setDeviceMetricsOverride', width=1260, height=820, deviceScaleFactor=1, mobile=False)
            page.call('Page.navigate', url=url)
            assert page.wait_for("window.Alpine && Alpine.$data(document.body).booted", 12)
            # Wait for the workspace itself before measuring the panel outlines.
            assert page.wait_for("!document.querySelector('.launch')", 5)
            page.evaluate("document.documentElement.setAttribute('data-native-frame','')")
            assert page.wait_for("document.querySelector('[data-window-titlebar]').checkVisibility()", 5)
            for theme in ('light', 'dark'):
                page.evaluate(f"Alpine.$data(document.body).setAppearance('{theme}')", await_promise=True)
                page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))", await_promise=True)
                crop = dict(x=0, y=0, width=1260, height=60)
                with Image.open(page.screenshot(tmp_path / f'caption-{theme}.png', crop)) as shot:
                    rgb = shot.convert('RGB')
                    # Compare blank areas above/below the gap, clear of the logo and title text.
                    for x in (280, 480, 860, 1060):
                        a, b = rgb.getpixel((x, 18)), rgb.getpixel((x, 52))
                        assert max(abs(i-j) for i, j in zip(a, b)) <= 7, (theme, x, a, b)
                    # The transparent caption ends at y=38. Both panel outlines
                    # start at y=45. Look for the two distinct visual conditions.
                    for x in (145, 280, 480, 860, 1060):
                        def row(y):
                            return [sum(channel)/25 for channel in zip(
                                *(rgb.getpixel((dx, y)) for dx in range(x-12, x+13)))]

                        def jump(y):
                            return max(abs(i-j) for i, j in zip(row(y-1), row(y)))

                        assert max(map(jump, range(35, 41))) <= 3, (theme, x, 'caption divider')
                        assert max(map(jump, range(44, 48))) >= 8, (theme, x, 'missing panel outline')
                    peaks = [max(range(480, 820), key=lambda x: sum(rgb.getpixel((x, y)))) for y in (18, 52)]
                    assert 0 < peaks[1] - peaks[0] < 42, (theme, peaks)
            for name, value in [('prefers-reduced-transparency', 'reduce'), ('forced-colors', 'active')]:
                page.call('Emulation.setEmulatedMedia', features=[dict(name=name, value=value)])
                assert page.evaluate("getComputedStyle(document.body).backgroundImage==='none' && "
                                     "getComputedStyle(document.querySelector('.window-caption')).backdropFilter==='none'")
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_window_controls_require_native_frame_and_keep_inner_corners(workspace_site):
    url, _ = workspace_site
    with cdp.Browser(size=(1280, 820)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("window.Alpine && Alpine.$data(document.body).booted", 12)
            assert page.evaluate("!!document.querySelector('[data-window-titlebar][data-controls-ready]')")
            assert not page.evaluate("document.querySelector('[data-window-titlebar]').checkVisibility()")
            page.evaluate("""
                window.calls=[];
                window.povforgeWindowAction=action=>calls.push(action);
                document.documentElement.setAttribute('data-native-frame','');
                window.bar=document.querySelector('[data-window-titlebar]');
                window.maxButton=document.querySelector('[data-window-maximize]');
                window.contents=document.querySelector('main.content');
                window.frame=contents.parentElement;
                window.sidebar=document.querySelector('.sidebar-glass');
                window.captionGaps=()=>{
                    const rim=getComputedStyle(sidebar,'::before');
                    const top=bar.getBoundingClientRect().bottom;
                    const inset=rim.content==='none' ? 0 : parseFloat(rim.top);
                    return [sidebar.getBoundingClientRect().top+inset-top,frame.getBoundingClientRect().top-top];
                };
            """)
            assert page.wait_for("bar.checkVisibility() && maxButton.title==='最大化'", 5)
            assert page.evaluate("""!bar.querySelector('.glass-surface') &&
                [bar,bar.querySelector('.window-drag'),bar.querySelector('.window-wordmark')].every(el=>{
                  const s=getComputedStyle(el);
                  return s.backgroundColor==='rgba(0, 0, 0, 0)' && s.backgroundImage==='none' &&
                    s.boxShadow==='none' && s.borderBottomWidth==='0px' && s.backdropFilter==='none';
                })""")
            assert page.evaluate("""(()=>{
                const group=bar.querySelector('.window-buttons');
                return getComputedStyle(group).backgroundColor==='rgba(0, 0, 0, 0)' &&
                    getComputedStyle(group,'::before').content==='none';
            })()""")
            assert page.wait_for("""(()=>{const logo=bar.querySelector('.window-drag img');
                return logo.complete && logo.naturalWidth>0 &&
                    document.fonts.check('italic 700 19px "Barlow Semi Condensed"')})()""", 5)
            size = page.evaluate("""(()=>{const br=bar.getBoundingClientRect(), mr=maxButton.getBoundingClientRect(),
                c=frame.getBoundingClientRect();return [br.top,br.height,innerWidth-mr.right,mr.width,c.top,
                getComputedStyle(frame).borderRadius,c.bottom]})()""")
            assert size[:4] == [0, 38, 46, 46]
            assert page.evaluate("captionGaps()") == [7, 7]
            assert page.evaluate("""(()=>{
              const a=getComputedStyle(frame), b=getComputedStyle(sidebar,'::before');
              return a.borderTopWidth==='1px' && a.borderTopColor!=='rgba(0, 0, 0, 0)' &&
                getComputedStyle(sidebar,'::after').content!=='none' &&
                ['backgroundImage','maskImage','opacity'].every(k=>
                  getComputedStyle(sidebar,'::after')[k]===getComputedStyle(frame,'::after')[k]) &&
                ['border','borderRadius','boxShadow'].every(k=>a[k]===b[k]) &&
                sidebar.getBoundingClientRect().bottom-parseFloat(b.bottom)===frame.getBoundingClientRect().bottom;
            })()""")
            # The glint is measured in the sidebar's own gradient length, so the
            # wide workspace shows the same corner highlight instead of a stretched one.
            run = page.evaluate("""(()=>{
              const glint=getComputedStyle(sidebar,'::after'), w=sidebar.getBoundingClientRect().width-
                parseFloat(glint.left)-parseFloat(glint.right), h=sidebar.getBoundingClientRect().height-
                parseFloat(glint.top)-parseFloat(glint.bottom), a=128*Math.PI/180;
              const probe=host=>{const p=document.createElement('div');p.style.cssText='position:absolute;width:var(--pane-run)';
                host.append(p);const v=p.getBoundingClientRect().width;p.remove();return v};
              return [w*Math.sin(a)+h*Math.abs(Math.cos(a)), probe(sidebar), probe(frame)];
            })()""")
            assert abs(run[0] - run[1]) < 1 and run[1] == run[2], run
            assert size[4] >= 38 and size[5] == "19px" and size[6] < page.evaluate("innerHeight")
            assert page.evaluate("getComputedStyle(frame).overflowY") == "clip"
            assert page.evaluate("""(()=>{const b=frame.getBoundingClientRect();
                return [b.left+2,b.right-2].every(x=>[b.top+2,b.bottom-2].every(y=>
                    !frame.contains(document.elementFromPoint(x,y))))})()""")
            page.evaluate("document.querySelector('[data-window-action=minimize]').click(); maxButton.focus();")
            page.call("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", text="\r", windowsVirtualKeyCode=13)
            page.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
            page.evaluate("document.documentElement.setAttribute('data-window-maximized','');")
            assert page.wait_for("maxButton.getAttribute('aria-label')==='还原'", 3)
            assert page.evaluate("captionGaps()") == [7, 7]
            assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
            assert page.evaluate("getComputedStyle(frame).borderRadius") == size[5]
            page.evaluate("document.querySelectorAll('.modes button')[1].click()")
            assert page.wait_for("document.querySelector('.demo-card')", 3)
            page.evaluate("document.querySelector('.demo-card').click()")
            assert page.wait_for("document.querySelector('.library-bottom button:enabled')", 3)
            page.evaluate("document.querySelector('.library-bottom button').click()")
            assert page.wait_for("document.querySelector('.reel .toolbar').checkVisibility()", 5)
            page.evaluate("window.dock=document.querySelector('.reel .toolbar');window.dockTop=dock.getBoundingClientRect().top; contents.scrollTop=300")
            assert page.evaluate("""(()=>{const d=dock.getBoundingClientRect(), f=frame.getBoundingClientRect();
                return contents.scrollTop>0 && d.top===dockTop && d.left>f.left && d.right<f.right && d.bottom<f.bottom})()""")
            page.call("Emulation.setDeviceMetricsOverride", width=780, height=730, deviceScaleFactor=1, mobile=False)
            assert page.evaluate("captionGaps()[0]") == 7
            assert page.evaluate("frame.getBoundingClientRect().top-sidebar.getBoundingClientRect().bottom") == 7
            assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
            assert page.evaluate("""(()=>{const r=frame.getBoundingClientRect(), d=dock.getBoundingClientRect();
                return r.left===4 && r.right===innerWidth-4 && r.bottom<innerHeight &&
                    d.top>r.top && d.left>r.left && d.right<r.right && d.bottom<r.bottom})()""")
            page.evaluate("document.documentElement.lang='en';")
            assert page.wait_for("maxButton.title==='Restore'", 3)
            page.evaluate("maxButton.click(); document.querySelector('[data-window-action=close]').click()")
            assert page.evaluate("calls") == ["minimize", "maximize", "maximize", "close"]
            page.evaluate("document.documentElement.removeAttribute('data-native-frame'); maxButton.click()")
            assert not page.evaluate("bar.checkVisibility()")
            assert len(page.evaluate("calls")) == 4
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason="Edge/Chrome required")
def test_record_dock_leaves_the_native_scrollbar_clear(workspace_site):
    url, _ = workspace_site
    with cdp.Browser(size=(1280, 820), hide_scrollbars=False) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 18)
            page.evaluate("""
                document.documentElement.setAttribute('data-native-frame', '');
                window.pane = document.querySelector('main.content');
                window.track = document.head.appendChild(document.createElement('style'));
                window.gap = (child='') => pane.getBoundingClientRect().left + pane.clientWidth -
                    document.querySelector('.match .toolbar' + child).getBoundingClientRect().right;
                document.querySelector('.demo-card').click()
            """)
            assert page.wait_for("document.querySelector('.players tbody tr')?.checkVisibility()", 5)
            page.evaluate("document.querySelector('.players tbody tr').click()")
            assert page.wait_for("document.querySelector('.match .toolbar')?.checkVisibility()", 5)
            for width, scale, scrollbar in [(1280, 1, 17), (780, 1.25, 12), (750, 1.5, 22), (901, 1, 17)]:
                page.call("Emulation.setDeviceMetricsOverride", width=width, height=730,
                          deviceScaleFactor=scale, mobile=False)
                page.evaluate(f"track.textContent='main.content::-webkit-scrollbar {{width:{scrollbar}px}}'")
                assert page.wait_for(f"pane.offsetWidth - pane.clientWidth >= {scrollbar - 1}", 3)
                page.evaluate("pane.scrollTop = pane.scrollHeight")
                assert page.wait_for(f"gap() >= {7 if width > 760 else 4}", 3), page.evaluate("gap()")
                assert page.evaluate("gap(' .btn.primary') >= gap() + 10")
            assert page.evaluate("""(() => {
                const bar = document.querySelector('.match .toolbar');
                const primary = bar.querySelector('.primary');
                bar.querySelector('.who b').textContent = 'Example'.repeat(20);
                primary.querySelector('span').textContent = 'Add ' + 'Example'.repeat(20) + ' to the queue';
                return primary.getBoundingClientRect().right <= bar.getBoundingClientRect().right &&
                    primary.scrollWidth <= primary.clientWidth + 4 && gap() >= 7;
            })()""")
        finally:
            page.close()
