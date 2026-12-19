import pytest

from povforge import cdp
from test_workspace_browser import workspace_site


def drag_selected_match(page, source_index, target_index, cancel=False):
    # Cross title/filename/other child nodes as a real diagonal drag would.
    page.evaluate("document.querySelector('.reel-source-row').scrollIntoView({block:'center'})")
    def center(index, child):
        return page.evaluate(f"""(()=>{{const r=document.querySelectorAll('.reel-source-row')[{index}]
            .querySelector('{child}').getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]}})()""")
    start, end = center(source_index, ".order-grip"), center(target_index, ".row-main b")
    tops = "[...document.querySelectorAll('.reel-source-row')].map(r=>r.getBoundingClientRect().top)"
    before = page.evaluate(tops)
    page.call("Input.dispatchMouseEvent", type="mousePressed", x=start[0], y=start[1], button="left", buttons=1, clickCount=1)
    for i in range(1, 7):
        page.call("Input.dispatchMouseEvent", type="mouseMoved", x=start[0]+(end[0]-start[0])*i/6,
                  y=start[1]+(end[1]-start[1])*i/6, button="left", buttons=1)
    assert page.wait_for("!!document.querySelector('.reel-source-row[data-order-drop]')", 3)
    # The match is in the hand: it has left its slot with the pointer, and the one it passed has made room.
    assert page.wait_for(f"""(()=>{{const rows=[...document.querySelectorAll('.reel-source-row')], was={before},
        moved=i=>Math.abs(rows[i].getBoundingClientRect().top-was[i])>20;
        return rows[{source_index}].dataset.orderLifted==='held' && 'orderSorting' in rows[0].parentElement.dataset
            && moved({source_index}) && moved({target_index})}})()""", 3)
    if cancel:
        page.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        page.call("Input.dispatchKeyEvent", type="keyUp", key="Escape", code="Escape", windowsVirtualKeyCode=27)
    page.call("Input.dispatchMouseEvent", type="mouseReleased", x=end[0], y=end[1], button="left", buttons=0, clickCount=1)
    # Once it has landed nothing is left floating, and every row is back on the list's own slots.
    assert page.wait_for("""!document.querySelector('[data-order-lifted],[data-order-sorting]')
        && [...document.querySelectorAll('.reel-source-row')].every(r=>!r.style.translate && !r.style.transition)""", 3)
    after = page.evaluate(tops)
    assert after == sorted(after) and len(after) == len(before) and abs(after[0] - before[0]) < 1


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_reorder_across_picker_selection_and_submission(workspace_site):
    url, state = workspace_site
    paths = [f"C:/Demos/final-m{i + 1}.dem" for i in range(3)]
    state["demos"] = [
        {"path": path, "name": path.split("/")[-1], "map": name, "map_number": i + 1}
        for i, (path, name) in enumerate(zip(paths, ["Mirage", "Nuke", "Mirage"]))
    ]
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("document.querySelectorAll('.demo-order-row').length === 3", 5)
            page.evaluate("window.app=Alpine.$data(document.body); app.libraryQuery='mirage'")
            assert page.wait_for("document.querySelectorAll('.demo-order-row').length === 2", 5)
            page.evaluate("document.querySelectorAll('.demo-order-row')[1].querySelector('.order-up').click()")
            page.evaluate("app.libraryQuery=''")
            assert page.wait_for("app.libraryDemos[0].map_number===3", 4)
            assert page.evaluate("app.libraryDemos.map(d=>d.path)") == paths[::-1]
            page.evaluate("app.orderSave", await_promise=True)
            original = state["demos"]
            new_pack = [{"path": f"C:/Demos/new-m{n}.dem", "name": f"new-m{n}.dem", "map_number": n} for n in (1, 2, 3)]
            state["demos"] = new_pack + original
            page.evaluate("app.loadDemos(true)", await_promise=True)
            assert page.evaluate("app.libraryDemos.map(d=>d.path)") == [d["path"] for d in new_pack] + paths[::-1]
            state["demos"] = original
            page.call("Page.reload", ignoreCache=True)
            assert page.wait_for("Alpine.$data(document.body).libraryDemos[0]?.map_number===3", 5)
            page.evaluate("window.app=Alpine.$data(document.body); document.querySelectorAll('.modes button')[1].click()")
            for index in (2, 0, 1):
                page.evaluate(f"document.querySelectorAll('.demo-card')[{index}].click()")
            assert page.wait_for("app.reel.sources.length===3 && app.reel.sources.every(s=>s.info)", 5)
            assert page.evaluate("app.reel.sources.map(s=>s.path)") == paths[::-1]
            page.evaluate("document.querySelector('.library-bottom .primary').click()")
            assert page.wait_for("document.querySelector('.reel-source-row')?.checkVisibility()", 3)
            assert page.wait_for("!document.querySelector('.launch')", 5)
            drag_selected_match(page, 1, 0, cancel=True)
            assert page.evaluate("app.reel.sources.map(s=>s.path)") == paths[::-1]
            drag_selected_match(page, 1, 0)
            expected = [paths[1], paths[2], paths[0]]
            assert page.evaluate("app.reel.sources.map(s=>s.path)") == expected
            assert page.evaluate("[...new Set(app.reel.items.map(i=>i.path))]") == expected
            page.evaluate("app.startReel(false)", await_promise=True)
            assert list(dict.fromkeys(x["demo"] for x in state["submitted"][-1]["items"])) == expected
            page.evaluate("app.openMatchMode(); app.toggleMatchBatch()")
            assert page.wait_for("!document.querySelector('.library-caption .select-listed').disabled", 3)
            page.evaluate("document.querySelector('.library-caption .select-listed').click()")
            assert page.wait_for("app.matchBatch.sources.length===3 && app.matchBatch.sources.every(s=>s.info)", 5)
            page.evaluate("document.querySelectorAll('.match-source-row')[2].querySelector('.order-up').click()")
            page.evaluate("app.applyBatchPlayer('a'); app.queueMatchBatch()", await_promise=True)
            assert [x["path"] for x in state["submitted"][-1]["matches"]] == [paths[1], paths[0], paths[2]]
            page.evaluate("document.querySelector('.reset-demo-order').click(); app.orderSave", await_promise=True)
            assert page.evaluate("app.libraryDemos.map(d=>d.path)") == paths
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason="Chromium required")
def test_pending_inspection_keeps_match_order_and_manual_highlight_edits(workspace_site):
    url, state = workspace_site
    paths = [f"C:/Demos/series-m{n}.dem" for n in (1, 2, 3)]
    state["demos"] = [{"path": p, "name": p.split("/")[-1]} for p in paths]
    player = {"steamid": "a", "name": "Alpha", "rounds_k": [5, 3, 4]}
    state["inspection_overrides"] = dict.fromkeys(paths, {"teams": [{"players": [player]}]})
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length===3", 5)
            page.evaluate("window.app=Alpine.$data(document.body); app.openReel(false,'kills')")
            page.evaluate("app.addSources(app.demos.slice(0,2).map(d=>d.path),app.reel)", await_promise=True)
            assert page.evaluate("app.reel.items.map(i=>i.round)") == [2, 3, 1, 2, 3, 1]
            page.evaluate("app.removeReelItem(1); app.moveReelItem(0,1); app.inspectionQueue=new Promise(r=>window.resume=r); app.addSources([app.demos[2].path],app.reel); app.editReel()")
            assert page.wait_for("document.querySelectorAll('.reel-source-row').length===3 && document.querySelector('.reel-source-row').checkVisibility()", 5)
            page.evaluate("document.querySelectorAll('.reel-source-row')[2].querySelector('.order-grip').focus()")
            for _ in range(2):
                page.call("Input.dispatchKeyEvent", type="keyDown", key="ArrowUp", code="ArrowUp", windowsVirtualKeyCode=38)
                page.call("Input.dispatchKeyEvent", type="keyUp", key="ArrowUp", code="ArrowUp", windowsVirtualKeyCode=38)
                assert page.wait_for("document.activeElement.matches('.order-grip')", 3)
            assert page.evaluate("app.reel.sources.map(s=>s.path)") == [paths[2], paths[0], paths[1]]
            assert page.wait_for("!document.querySelector('[data-order-lifted],[data-order-sorting]')", 3), 'a row moved with the keyboard lands too'
            page.evaluate("resume(); app.inspectionQueue", await_promise=True)
            assert page.evaluate("app.reel.items.map(i=>i.path)") == [paths[2]] * 3 + [paths[0]] * 2 + [paths[1]] * 3
            assert page.evaluate("app.reel.items.map(i=>i.round)") == [2, 3, 1, 1, 2, 2, 3, 1]
            page.evaluate("app.savePrefs(); app.orderSave", await_promise=True)
            assert state["prefs"]["demo_order"] == [p.lower() for p in [paths[2], paths[0], paths[1]]]
        finally:
            page.close()
