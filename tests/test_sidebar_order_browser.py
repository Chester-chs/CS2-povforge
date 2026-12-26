"""Sidebar sorting in the real frontend, with a temporary browser and fake workspace."""
import pytest

from povforge import cdp
from povforge.gui.prefs import SIDEBAR_MODES
from test_workspace_browser import workspace_site


def key(page, name, code, *, alt=False):
    for event in ("keyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=event, key=name, code=name,
                  text="\r" if name == "Enter" and event == "keyDown" else "",
                  windowsVirtualKeyCode=code, modifiers=1 if alt else 0)


def drag(page, source, destination, *, cancel=False):
    def center(mode):
        return page.evaluate(f"""(()=>{{
            const b=document.querySelector('.mode-row[data-mode="{mode}"] .mode-grip').getBoundingClientRect();
            return [b.x+b.width/2,b.y+b.height/2]
        }})()""")
    x, y = center(source)
    u, v = center(destination)
    page.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", buttons=1, clickCount=1)
    for i in range(1, 6):
        page.call("Input.dispatchMouseEvent", type="mouseMoved", x=x+(u-x)*i/5, y=y+(v-y)*i/5, button="left", buttons=1)
    assert page.wait_for("!!document.querySelector('.mode-row[data-order-lifted=held]')", 2)
    if cancel:
        key(page, "Escape", 27)
    page.call("Input.dispatchMouseEvent", type="mouseReleased", x=u, y=v, button="left", buttons=0, clickCount=1)
    assert page.wait_for("!document.querySelector('.modes[data-order-sorting]')", 3)
    page.evaluate("app.modeSave", await_promise=True)


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_modes_reorder_without_switching_pages_and_restore(workspace_site):
    url, state = workspace_site
    state["auto"]["enabled"] = True
    order = "[...document.querySelectorAll('.modes button')].map(b=>b.dataset.mode)"
    selected = "document.querySelector('.modes [aria-selected=true]')?.dataset.mode"
    ready = """Alpine.$data(document.body).booted && document.documentElement.lang === 'zh-CN'
        && document.querySelector('.auto-tab.on')?.getAttribute('aria-description')"""
    defaults = list(SIDEBAR_MODES)
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for(ready, 15)
            assert page.wait_for("!document.querySelector('.launch')", 5)
            page.evaluate("window.app=Alpine.$data(document.body)")
            assert page.evaluate(order) == defaults
            drag(page, "auto", "match", cancel=True)
            assert page.evaluate(order) == defaults and not state["prefs"].get("mode_order")
            drag(page, "auto", "match")
            changed = ["auto", *(mode for mode in defaults if mode != "auto")]
            assert page.evaluate(order) == state["prefs"]["mode_order"] == changed
            assert page.evaluate(selected) == "match"
            page.evaluate("document.querySelector('.assistant-tab').focus()")
            key(page, "ArrowUp", 38, alt=True)
            assert page.wait_for("document.activeElement.dataset.mode === 'assistant' && !app.orderLanding", 3)
            page.evaluate("app.modeSave", await_promise=True)
            changed[-2:] = ["assistant", "commentary"]
            assert page.evaluate(order) == state["prefs"]["mode_order"] == changed
            assert page.evaluate(selected) == "match"
            assert "AI 助手" in page.evaluate("document.querySelector('.mode-announcement').textContent")
            key(page, "ArrowDown", 40)
            assert page.evaluate("document.activeElement.dataset.mode") == "commentary"
            key(page, "Enter", 13)
            assert page.wait_for(f"{selected} === 'commentary'", 3)
            page.call("Page.reload", ignoreCache=True)
            # Page.reload can return while the previous document still reports
            # booted. Wait for the new sidebar and its bound accessibility text.
            assert page.wait_for("performance.getEntriesByType('navigation')[0]?.type === 'reload' && " + ready, 15)
            page.evaluate("window.app=Alpine.$data(document.body); app.assistantChat.busy=true; Alpine.nextTick()",
                          await_promise=True)
            assert page.evaluate(order) == changed
            assert page.evaluate("document.querySelectorAll('.modes button[tabindex=\"0\"]').length") == 1
            assert "已开启" in page.evaluate("document.querySelector('.auto-tab').getAttribute('aria-description')")
            assert "正在思考" in page.evaluate("document.querySelector('.assistant-tab').getAttribute('aria-description')")
            for lang in ("zh", "en"):
                page.evaluate(f"app.lang='{lang}'")
                for width, height in ((1264, 400), (1920, 1080), (360, 800), (390, 844), (780, 730)):
                    page.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
                    # Measure the final text, status dots and handles after a resize.
                    page.evaluate("""document.fonts.ready.then(() => new Promise(resolve =>
                        requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))))""",
                                  await_promise=True)
                    assert page.evaluate("[innerWidth, innerHeight]") == [width, height]
                    assert page.evaluate("""[...document.querySelectorAll('.mode-row')].every(row=>{
                        const grip=row.querySelector('.mode-grip').getBoundingClientRect();
                        const last=row.querySelector('i')||row.querySelector('button span');
                        return last.checkVisibility() && last.getBoundingClientRect().right <= grip.left+1
                            && grip.width>=24 && row.scrollWidth <= row.clientWidth;
                    })"""), (lang, width, height)
                    assert page.evaluate("!!document.querySelector('.auto-tab.on .auto-dot')")
                    if width > 900:
                        assert page.evaluate("document.querySelector('.side-foot').getBoundingClientRect().bottom <= innerHeight+1")
                    if width == 390 and lang == "zh":
                        assert page.evaluate("""document.querySelector('.mode-row:last-child').getBoundingClientRect().bottom
                            <= document.querySelector('.sidebar').getBoundingClientRect().bottom""")
            # At 780 px the first two modes are side by side, in one grid row.
            page.evaluate("document.querySelector('.auto-tab').focus()")
            key(page, "ArrowDown", 40)
            assert page.evaluate("document.activeElement.dataset.mode") == changed[2]
            drag(page, "auto", "match")
            assert page.evaluate(order) == ["match", "auto", *changed[2:]]
            assert page.evaluate("document.querySelector('.reset-mode-order').title") == "Restore default sidebar order"
            page.evaluate("document.querySelector('.reset-mode-order').click(); app.modeSave", await_promise=True)
            assert page.wait_for("!document.querySelector('.reset-mode-order') && !app.orderLanding", 3)
            assert page.evaluate(order) == defaults and state["prefs"]["mode_order"] == []
            assert page.evaluate("document.activeElement.dataset.mode") == "match"
        finally:
            page.close()
