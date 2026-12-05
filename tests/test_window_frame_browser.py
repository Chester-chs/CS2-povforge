import pytest

from povforge import cdp
from test_workspace_browser import workspace_site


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
            assert page.evaluate("bar.querySelectorAll('.glass-surface').length") == 1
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
            assert size[4] >= 38 and size[5] == "20px" and size[6] < page.evaluate("innerHeight")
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
