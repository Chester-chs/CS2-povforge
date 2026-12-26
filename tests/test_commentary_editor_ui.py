"""Use the real page with synthetic demo timings and the isolated workspace HTTP fixture."""
import os
from pathlib import Path

import pytest

from povforge import cdp, effects
from test_workspace_browser import workspace_site


pytestmark = pytest.mark.skipif(cdp.find_browser() is None, reason="Edge/Chrome required")


def screenshot(page, name):
    folder = os.environ.get("POVFORGE_UI_SHOTS")
    if folder:
        dest = Path(folder)
        dest.mkdir(parents=True, exist_ok=True)
        page.screenshot(dest / (name + ".png"))


@pytest.fixture
def editor(workspace_site, request):
    url, state = workspace_site
    lang, _, example = request.param.partition("-")
    state["effects"] = {"defaults": effects.normalize({}), "presets": {}}
    state["prefs"].update(lang=lang, appearance="dark" if lang == "en" else "light", player_look=False)
    players = [{"steamid": sid, "name": name, "k": 9, "a": 0, "d": 0, "adr": 90, "hs": 33,
                "rounds_k": [3, 3, 3], "rounds_event_k": [3, 3, 3], "rounds_died": [False] * 3,
                "rounds_clutch": [0] * 3, "rounds_hs": [1] * 3, "rounds_won": [True] * 3}
               for sid, name in (("a", "Example player"), ("b", "Second player"))]
    events = [{"round": r, "time": t, "tick": (r * 150 + t) * 64, "attacker": sid, "victim": "c",
               "weapon": "ak47", "pov": True}
              for sid in ("a", "b") for r, times in enumerate(((15, 22, 25), (30, 32, 36), (20, 21, 22)), 1)
              for t in times]
    state["inspection_overrides"] = {"C:/Demos/match-0.dem": {
        "teams": [{"name": "Team A", "score": 3, "players": players}, {"name": "Team B", "score": 0, "players": []}],
        "rounds": 3, "recording_details": {"version": 1, "events": events,
            "rounds": [{"number": i, "start": 0, "end": 130, "result": 125,
                        "buy_seconds": 20 if i < 3 else 0} for i in range(1, 4)],
            "seconds": {p["steamid"]: [133, 63.25, 27.129] for p in players},
            "pov_seconds": {p["steamid"]: [130, 60.25, 24.129] for p in players}}}}
    if example == "outro":
        info = state["inspection_overrides"]["C:/Demos/match-0.dem"]
        info["rounds"] = 12
        players[0]["name"] = "NiKo"
        for player in players:
            for field in ("rounds_k", "rounds_event_k", "rounds_clutch", "rounds_hs", "rounds_won", "rounds_died"):
                player[field] = [player[field][0] if n in (8, 10, 12) else 0 for n in range(1, 13)]
        details = info["recording_details"]
        details["rounds"] = [{"number": n, "start": 0, "end": 116.25, "result": 111.25, "buy_before": 20,
                              "buy_seconds": 20 if n < 12 else 0} for n in range(1, 13)]
        details["rounds"][-1].update(end=490, highlight_end=116.25)
        details["events"] = [{"round": r, "time": t, "tick": (r * 150 + t) * 64, "attacker": sid, "victim": "c",
                              "weapon": "ak47", "pov": True}
                             for sid in ("a", "b") for r, times in ((8, (87.1875, 100, 111.25)),
                                                                  (10, (30, 32, 36)), (12, (20, 21, 22))) for t in times]
        details["pov_seconds"] = {sid: [116.25] * 9 + [60.25, 116.25, 116.25] for sid in ("a", "b")}
        details["seconds"] = {sid: [s + 3 for s in times] for sid, times in details["pov_seconds"].items()}
    else:
        # Three non-adjacent choices exercise independent per-clip fields.
        info = state["inspection_overrides"]["C:/Demos/match-0.dem"]
        info["rounds"] = 5
        for player in players:
            for field in ("rounds_k", "rounds_event_k", "rounds_clutch", "rounds_hs", "rounds_won", "rounds_died"):
                a, b, c = player[field]
                player[field] = [a, 0, b, 0, c]
        details = info["recording_details"]
        for event in details["events"]:
            event["round"] = event["round"] * 2 - 1
        details["rounds"] = [{"number": n, "start": 0, "end": end, "result": end - 5, "buy_seconds": 20 if n < 5 else 0}
                             for n, end in enumerate([130, 100, 60.25, 100, 24.129], 1)]
        details["pov_seconds"] = {sid: [130, 100, 60.25, 100, 24.129] for sid in ("a", "b")}
        details["seconds"] = {sid: [s + 3 for s in times] for sid, times in details["pov_seconds"].items()}
    with cdp.Browser(size=(1200, 820)) as browser:
        page = browser.page()
        try:
            page.call("Page.enable")
            page.call("Emulation.setDeviceMetricsOverride", width=1200, height=820, deviceScaleFactor=1, mobile=False)
            page.call("Page.addScriptToEvaluateOnNewDocument", source="""
                window.errors = [];
                window.addEventListener('error',e=>errors.push(e.message));
                window.addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
                for(const level of ['warn','error']) {
                    const original = console[level];
                    console[level] = (...args) => { errors.push(args.join(' ')); original(...args); };
                }
            """)
            page.call("Page.navigate", url=url)
            assert page.wait_for("document.title==='PovForge' && window.Alpine && document.querySelectorAll('.demo-card').length === 5", 30)
            assert page.evaluate("location.href") == url
            page.evaluate("""
                window.app=Alpine.$data(document.body);
                window.q=s=>document.querySelector(s);
                window.fill=(s,value,event='input')=>{
                    const el=q(s); el.value=value; el.dispatchEvent(new Event(event,{bubbles:true}));
                };
                window.row=(n,s)=>'.cc-round:nth-of-type('+n+') .cc-'+s;
                window.queue='.reel .toolbar > .btn:not(.sample-reel,.primary)';
                window.record='.reel .toolbar > .btn.primary';
                window.link='https://bilibili.com/video/BV1234567890/';
                app.openMatchMode();app.pickDemo('C:/Demos/match-0.dem')
            """, await_promise=True)
            page.evaluate("app.pickPlayer(app.playersOf(app.demo)[0]);app.openReel(true)")
            assert page.wait_for("app.activeMode==='kills' && !q('.reel-commentary') && app.reel.items.length===3 && q('.weapon-filter').checkVisibility()", 5)
            page.evaluate("q('button[data-mode=commentary]').click()")
            assert page.wait_for("app.activeMode==='commentary' && app.libraryOpen && !app.reel.sources.length", 4)
            page.evaluate("app.selectLibraryDemo('C:/Demos/match-0.dem')", await_promise=True)
            assert page.wait_for("q('.reel-commentary input')?.checkVisibility() && app.reelGrids.length===1 && app.reel.items.length===0", 5)
            page.evaluate("window.pickRounds=ns=>ns.forEach(n=>q('.reel-grid .round:nth-of-type('+n+')').click())")
            page.evaluate("pickRounds([12,8,10])" if example == "outro" else "pickRounds([5,1,3])")
            assert page.wait_for("app.reel.items.length===3 && app.commentarySegments().length===3", 3)
            assert page.wait_for("q(queue).disabled && !q('.sample-reel').checkVisibility() && q('.weapon-filter').checkVisibility()", 3)
            assert page.wait_for("!q('.trait-filter').checkVisibility() && app.allWeaponsSelected", 3)
            page.evaluate("fill('.reel-commentary input',link)")
            assert page.wait_for("q('.cc-preview')?.checkVisibility() && !q(queue).disabled", 5)
            yield page, state
            assert page.evaluate("errors") == []
        finally:
            page.close()


@pytest.mark.parametrize("editor", ["zh-outro", "en-outro"], indirect=True)
def test_commentary_groups_only_consecutive_rounds_in_selected_order(editor):
    page, state = editor
    lang = state["prefs"]["lang"]
    page.evaluate("q('.reel-grid [data-pick=none]').click()")
    assert page.wait_for("q(queue).disabled && !app.reel.items.length", 4)
    page.evaluate("pickRounds([10,8,9])")
    assert page.wait_for("""app.reelEstimate.segments===1 && app.reelEstimate.seconds===408.75 &&
        q('.cc-segment-summary').innerText.includes('8–10') && !q(queue).disabled""", 4)
    page.evaluate("q('.reel-rounds').scrollIntoView({block:'start', behavior:'instant'})")
    assert page.wait_for("q('.cc-segment-summary').getBoundingClientRect().bottom < innerHeight", 3)
    screenshot(page, "commentary-rounds-" + lang)
    page.evaluate("q(queue).click()")
    assert page.wait_for("""q('.cc-editor').open && document.querySelectorAll('.cc-round').length===1 &&
        q(row(1,'fields')).innerText.includes('8') && q(row(1,'fields')).innerText.includes('10')""", 4)
    screenshot(page, "commentary-grouped-" + lang)
    page.evaluate("fill(row(1,'start'),'50');fill(row(1,'end'),'1:35')")
    assert page.wait_for("!q('.cc-confirm').disabled && q(row(1,'length')).innerText.includes('228')", 4)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 5)
    item, = state["submitted"][-1]["items"]
    assert (item["round"], item["end_round"], item["cut_start"], item["cut_end"]) == (8, 10, 65, 20)
    page.evaluate("q('.reel-list li:nth-of-type(2) .row-tools button').click()")
    assert page.wait_for("app.reelEstimate.segments===3 && app.reel.items[0].round===9", 4)
    page.evaluate("""window.changePlayer=sid=>fill('.reel select[x-model="reel.steamid"]',sid,'change');
        changePlayer('b')""")
    assert page.wait_for("!app.reel.items.length", 4)
    page.evaluate("pickRounds([8,9,10])")
    assert page.wait_for("app.reelEstimate.segments===1", 4)
    page.evaluate("changePlayer('a')")
    assert page.wait_for("app.reelEstimate.segments===3 && app.reel.items[0].round===9", 4)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && app.commentaryEditor.rows.every(r=>!r.start && !r.end)", 4)
    page.evaluate("q('.cc-cancel').click();q('.reel-grid [data-pick=none]').click()")
    assert page.wait_for("!app.reel.items.length", 4)
    page.evaluate("pickRounds([7,1,5])")
    assert page.wait_for("app.reelEstimate.segments===3", 4)
    page.evaluate("pickRounds([6]);q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && app.commentaryEditor.rows.length===2", 4)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 5)
    first, second = state["submitted"][-1]["items"]
    assert first["round"] == 1 and "end_round" not in first
    assert second["round"] == 5 and second["end_round"] == 7
    page.evaluate("q('.reel-grid [data-pick=all]').click()")
    assert page.wait_for("app.reel.items.length===12 && app.reelEstimate.segments===1", 4)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && app.commentaryEditor.rows[0].max===116.25", 3)
    page.evaluate("q(row(1,'advanced')+' summary').click();fill(row(1,'unit'),'elapsed','change');fill(row(1,'end'),'116.26')")
    assert page.wait_for("q('.cc-confirm').disabled && q(row(1,'error')).innerText.includes('116.25')", 3)
    page.evaluate("q('.cc-cancel').click()")
    assert len(state["submitted"]) == 2


@pytest.mark.parametrize("editor", ["zh-outro", "en-outro"], indirect=True)
def test_broadcast_times_and_optional_audio_preview(editor):
    page, state = editor
    lang = state["prefs"]["lang"]
    page.evaluate("""
        window.loads=[];
        const originalPost=app.post.bind(app);
        app.post=async (url,body)=>{
            if(url!=='/api/commentary/preview') return originalPost(url,body);
            loads.push(body);
            return {src:'/api/commentary/media/fixture_audio',duration:2};
        };
        q('.reel-commentary').scrollIntoView({block:'center'});
    """)
    screenshot(page, "commentary-page-" + lang)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(1,'by-commentary')).checkVisibility()", 5)
    page.evaluate("q(row(1,'outro')).click();q(row(1,'by-commentary')).click()")
    assert page.wait_for("q(row(1,'broadcast-start')).checkVisibility() && !q(row(1,'outro')).checkVisibility()", 3)
    page.evaluate("fill(row(1,'broadcast-start'),'18:35.42')")
    assert page.wait_for("q('.cc-confirm').disabled && q(row(1,'error')).checkVisibility()", 3)
    page.evaluate("fill(row(1,'broadcast-end'),'19:46.77')")
    assert page.wait_for("!q('.cc-confirm').disabled && q(row(1,'length')).innerText.includes('71.35')", 3)
    assert page.evaluate("!loads.length && !q('.cc-audio audio').getAttribute('src')")
    screenshot(page, "commentary-broadcast-" + lang)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 5)
    first, *others = state["submitted"][-1]["items"]
    assert first["commentary_start"] == 1115.42 and first["commentary_end"] == 1186.77 and first["mode"] == "kills"
    assert not {"keep_outro", "outro_seconds", "cut_start", "cut_end"}.intersection(first)
    assert all("commentary_start" not in item and "commentary_end" not in item for item in others)
    assert page.evaluate("app.reelEstimate.seconds") == pytest.approx(71.35 + 2 * 136.25)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q(row(1,'broadcast-start'))?.value==='18:35.42' && q(row(1,'broadcast-end')).value==='19:46.77'", 3)
    # Exercise the native player with a two-second silent WAV. No external media or real stream.
    page.evaluate("""
        window.sound=q('.cc-audio audio');
        const data=new Uint8Array(44+16000), view=new DataView(data.buffer);
        const tag=(i,s)=>data.set(new TextEncoder().encode(s),i);
        tag(0,'RIFF');tag(8,'WAVEfmt ');tag(36,'data');
        for(const [i,n] of [[4,16036],[16,16],[24,8000],[28,8000],[40,16000]])view.setUint32(i,n,true);
        for(const [i,n] of [[20,1],[22,1],[32,1],[34,8]])view.setUint16(i,n,true);
        data.fill(128,44);
        window.testURL=URL.createObjectURL(new Blob([data],{type:'audio/wav'}));
        Object.defineProperty(sound,'src',{set(path){ window.loadedPath=path;this.setAttribute('src',testURL); }});
        window.audioState=()=>JSON.stringify({
            requested:loads.length, loadedPath:window.loadedPath, ready:sound.readyState, paused:sound.paused,
            error:sound.error?.message, time:sound.currentTime, duration:sound.duration,
            media:app.commentaryEditor?.media, playing:app.commentaryEditor?.playing, ended:sound.ended,
            stopAt:app.commentaryEditor?.stopAt, frame:app.commentaryEditor?.frame, position:app.commentaryEditor?.position,
            visibility:document.visibilityState, network:sound.networkState, seeking:sound.seeking,
            issue:app.commentaryEditor?.audioError, editorDuration:app.commentaryEditor?.duration,
            selected:[q(row(1,'broadcast-start'))?.value,q(row(1,'broadcast-end'))?.value],
            confirmDisabled:q('.cc-confirm')?.disabled, errors
        });
        q('.cc-load').click()
    """)
    assert page.wait_for("sound.readyState>=1 && loadedPath==='/api/commentary/media/fixture_audio' && q('.cc-confirm').disabled", 5), page.evaluate("audioState()")
    assert page.evaluate("loads.length===1 && loads[0].demo===app.reel.sources[0].path && loads[0].commentary===link")
    page.evaluate("sound.currentTime=.25;q(row(1,'mark-start')).click();sound.currentTime=1.25;q(row(1,'mark-end')).click()")
    assert page.wait_for("""q(row(1,'broadcast-start')).value==='00:00.25' && q(row(1,'broadcast-end')).value==='00:01.25'
        && q(row(1,'play')).matches(':enabled') && !q('.cc-confirm').disabled""", 4), page.evaluate("audioState()")
    page.call("Runtime.evaluate", expression="q(row(1,'play')).click()", userGesture=True)
    assert page.wait_for("!sound.paused && app.commentaryEditor.playing", 3), page.evaluate("audioState()")
    assert page.wait_for("sound.paused && !app.commentaryEditor.playing && Math.abs(sound.currentTime-1.25)<.03", 5), page.evaluate("audioState()")
    screenshot(page, "commentary-preview-" + lang)
    page.call("Emulation.setDeviceMetricsOverride", width=390, height=740, deviceScaleFactor=1, mobile=True)
    assert page.wait_for("""['.cc-editor','.cc-rounds','.cc-form','.cc-audio','.cc-broadcast','.cc-audio-actions'].every(s=>
        q(s).scrollWidth<=q(s).clientWidth) && q('.cc-confirm').getBoundingClientRect().bottom<=innerHeight""", 3)
    screenshot(page, "commentary-preview-narrow-" + lang)
    page.evaluate("q('.cc-cancel').click();URL.revokeObjectURL(testURL)")
    assert page.wait_for("!sound.getAttribute('src') && sound.paused && !q('.cc-editor').open", 3)
    assert len(state["submitted"]) == 1


@pytest.mark.parametrize("editor", ["zh-outro", "en-outro"], indirect=True)
def test_keep_post_round_commentary_through_respawn(editor):
    page, state = editor
    lang = state["prefs"]["lang"]
    page.evaluate("q('.reel-commentary').scrollIntoView({block:'center'});q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(1,'round-info')).innerText.includes('NiKo')", 5)
    assert page.evaluate("q(row(1,'unit')).value==='clock' && !q(row(1,'unit')).checkVisibility()")
    assert page.evaluate("""!q(row(1,'outro')).disabled && !q(row(1,'outro')).checked && !q(row(2,'outro')).disabled &&
        q(row(3,'outro')).disabled && q(row(3,'outro-note')).innerText""")
    info = page.evaluate("q(row(1,'round-info')).innerText")
    assert ("默认录完整回合，含买枪时间" if lang == "zh" else "Full rounds including buy time") in info
    assert "116.25" not in info and "114.25" not in info and "77.18" not in info
    screenshot(page, "postround-default-" + lang)
    page.evaluate("fill(row(1,'start'),'50');fill(row(1,'end'),'8')")
    assert page.wait_for("q(row(1,'outro')).disabled && q(row(1,'end')).value==='8'", 3)
    page.evaluate("fill(row(1,'end'),'');fill(row(1,'start'),'0:52.70')")
    assert page.wait_for("!q(row(1,'outro')).disabled", 3)
    page.evaluate("q(row(1,'outro')).click()")
    assert page.wait_for("""q(row(1,'end')).disabled && q(row(1,'outro-seconds')).checkVisibility() &&
        !q('.cc-confirm').disabled && q(row(1,'length')).innerText.includes('74')""", 3)
    screenshot(page, "postround-auto-" + lang)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 5)
    first, *others = state["submitted"][-1]["items"]
    assert first["round"] == 8 and first["cut_start"] == 62.3 and first["keep_outro"] is True
    assert "outro_seconds" not in first and "cut_end" not in first
    assert all("outro_seconds" not in item and "keep_outro" not in item for item in others)
    assert page.evaluate("app.reelEstimate.seconds") == pytest.approx(136.25 - 62.3 + 2 * 136.25)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(1,'outro')).checked && q(row(1,'start')).value==='0:52.70'", 3)
    page.evaluate("fill(row(1,'outro-seconds'),'20.01')")
    assert page.wait_for("q('.cc-confirm').disabled && q(row(1,'error')).innerText.includes('20')", 3)
    page.evaluate("fill(row(1,'outro-seconds'),'18')")
    assert page.wait_for("!q('.cc-confirm').disabled && q(row(1,'length')).innerText.includes('72')", 3)
    screenshot(page, "postround-custom-" + lang)
    page.call("Emulation.setDeviceMetricsOverride", width=390, height=740, deviceScaleFactor=1, mobile=True)
    assert page.wait_for("""['.cc-editor','.cc-rounds','.cc-form','.cc-options','.cc-outro-options'].every(s=>
        q(s).scrollWidth<=q(s).clientWidth) && q('.cc-confirm').getBoundingClientRect().bottom<=innerHeight""", 4)
    screenshot(page, "postround-narrow-" + lang)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 5)
    first = state["submitted"][-1]["items"][0]
    assert first["keep_outro"] is True and first["outro_seconds"] == 18 and "cut_end" not in first
    assert page.evaluate("app.reelEstimate.seconds") == pytest.approx(134.25 - 62.3 + 2 * 136.25)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q(row(1,'outro-seconds'))?.value==='18'", 3)
    page.evaluate("q(row(1,'reset')).click()")
    assert page.wait_for("!q(row(1,'outro')).checked && !q(row(1,'end')).disabled && !q(row(1,'start')).value", 3)
    page.evaluate("q('.cc-cancel').click()")
    assert page.wait_for("!q('.cc-editor').open", 3)
    assert len(state["submitted"]) == 2


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_custom_intervals_estimates_validation_and_cancellation(editor):
    page, state = editor
    page.evaluate("q('.reel-commentary').scrollIntoView({block:'center'})")
    assert page.wait_for("q('#commentary-font').selectedOptions[0].text==='微软雅黑'", 3)
    screenshot(page, "commentary-style-default-zh")
    page.evaluate("fill('#commentary-font','SimHei','change');fill('#commentary-color','#1f2250');fill('#commentary-size','64')")
    assert page.wait_for("getComputedStyle(q('.cc-preview span')).webkitTextStrokeColor==='rgb(255, 255, 255)'", 3)
    screenshot(page, "commentary-style-zh")
    page.evaluate("q('.cc-reset-style').click()")
    assert page.wait_for("q('#commentary-font').value==='Microsoft YaHei' && q('#commentary-color').value==='#ffffff'", 3)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q('.cc-confirm').innerText==='按默认时间入队'", 4)
    assert page.evaluate("""q('#cc-title').innerText.includes('起止时间') && q(row(1,'unit')).value==='clock' &&
        !q(row(1,'unit')).checkVisibility() && q(row(1,'round-info')).innerText.includes('默认录完整回合')""")
    screenshot(page, "commentary-default-zh")
    page.evaluate("q('.cc-cancel').click()")
    assert page.wait_for("!q('.cc-editor').open", 3)
    assert not state.get("submitted")
    page.evaluate("q('.cc-edit-timing button').click()")
    assert page.wait_for("q('.cc-editor').open && q('.cc-confirm').innerText==='保存'", 3)
    page.evaluate("""for (const n of [1,2,3]) {
        q(row(n,'advanced')+' summary').click();fill(row(n,'unit'),'elapsed','change');
    }""")
    assert page.wait_for("q(row(1,'unit')).checkVisibility() && q(row(1,'unit')).value==='elapsed'", 3)
    page.evaluate("fill(row(1,'start'),'0');fill(row(2,'end'),'36.25');fill(row(3,'start'),'23.88');fill(row(3,'end'),'24.13')")
    assert page.wait_for("q('.cc-confirm').disabled && q(row(3,'error')).innerText.includes('24.12')", 3)
    screenshot(page, "commentary-limit-zh")
    page.evaluate("fill(row(3,'end'),'24.12')")
    assert page.wait_for("q('.cc-confirm').disabled && q(row(3,'error')).innerText.includes('0.25')", 3)
    page.evaluate("fill(row(3,'start'),'23.87');fill(row(2,'unit'),'clock','change')")
    assert page.wait_for("!q('.cc-confirm').disabled && q(row(2,'end')).value==='1:18.75'", 3)
    page.evaluate("fill(row(2,'end'),'1:60')")
    assert page.wait_for("q('.cc-confirm').disabled && q(row(2,'error')).innerText.includes('1:55')", 3)
    page.evaluate("fill(row(2,'end'),'1:56')")
    assert page.wait_for("q('.cc-confirm').disabled", 3)
    page.evaluate("fill(row(2,'end'),'1:54.90')")
    assert page.wait_for("q('.cc-confirm').disabled && q(row(2,'error')).innerText.includes('同时填写')", 3)
    page.evaluate("fill(row(2,'end'),'1:18.75');fill(row(1,'start'),'119.99');fill(row(1,'end'),'129.99')")
    assert page.wait_for("!q('.cc-confirm').disabled", 3)
    page.evaluate("fill(row(1,'unit'),'clock','change')")
    assert page.wait_for("q(row(1,'unit')).value==='elapsed' && q(row(1,'start')).value==='119.99'", 3)
    page.evaluate("q(row(1,'reset')).click();fill(row(1,'start'),'115')")
    assert page.wait_for("q('.cc-estimate').innerText.includes('2:47') && !q('.cc-confirm').disabled", 3)
    screenshot(page, "commentary-edited-zh")
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!q('.cc-editor').open && app.reelEstimate.seconds===166.5", 3)
    assert not state.get("submitted")
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(2,'end')).value==='1:18.75' && q(row(3,'end')).value==='24.12'", 3)
    page.evaluate("q('.cc-reset-all').click()")
    assert page.wait_for("q('.cc-confirm').innerText==='按默认时间入队' && q(row(2,'end')).value===''", 3)
    page.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
    page.call("Input.dispatchKeyEvent", type="keyUp", key="Escape", code="Escape", windowsVirtualKeyCode=27)
    assert page.wait_for("!q('.cc-editor').open && app.reelEstimate.seconds===166.5", 3)
    page.evaluate("app.moveReelItem(0,1);q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(1,'end')).value==='1:18.75'", 3)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 5)
    assert len(state["submitted"]) == 1
    body = state["submitted"][0]
    assert "commentary_style" not in body
    assert [{k: v for k, v in item.items() if k in {"round", "cut_start", "cut_end"}} for item in body["items"]] == [
        {"round": 3, "cut_end": 36.25}, {"round": 1, "cut_start": 0}, {"round": 5, "cut_start": 23.87, "cut_end": 24.12}]


@pytest.mark.parametrize("editor", ["en"], indirect=True)
def test_style_preview_defaults_subtitles_off_and_narrow_editor(editor):
    page, state = editor
    page.evaluate("q('.reel-commentary').scrollIntoView({block:'center'})")
    assert page.evaluate("q('#commentary-font').value==='Microsoft YaHei' && q('#commentary-size').value==='52'")
    assert page.evaluate("q('#commentary-color').value==='#ffffff' && q('#commentary-font').options.length===8")
    page.evaluate("fill('#commentary-size','81')")
    assert page.wait_for("q(queue).disabled && q('.cc-error').innerText.includes('28')", 3)
    page.evaluate("fill('#commentary-size','40.5')")
    assert page.wait_for("q(record).disabled && q('#commentary-size').ariaInvalid==='true'", 3)
    page.evaluate("fill('#commentary-font','KaiTi','change');fill('#commentary-size','70');fill('#commentary-color','#facd42')")
    assert page.wait_for("""!q(record).disabled && q('.cc-preview span').style.fontSize==='28px' &&
        q('.cc-preview span').style.color==='rgb(250, 205, 66)' && q('.cc-preview span').style.fontFamily.includes('KaiTi')""", 3)
    screenshot(page, "commentary-style-en")
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q('.cc-confirm').innerText==='Queue with defaults'", 3)
    page.evaluate("fill(row(2,'start'),'1:24.5');fill(row(2,'end'),'1:19')")
    assert page.wait_for("!q('.cc-confirm').disabled && q(row(2,'round-info')).innerText.includes('Full rounds')", 3)
    screenshot(page, "commentary-edited-en")
    page.call("Emulation.setDeviceMetricsOverride", width=390, height=740, deviceScaleFactor=1, mobile=True)
    assert page.wait_for("""['.cc-editor','.cc-rounds','.cc-form','.cc-fields'].every(s=>q(s).scrollWidth<=q(s).clientWidth) &&
        q('.cc-confirm').getBoundingClientRect().bottom <= innerHeight && q('.cc-rounds').scrollHeight>q('.cc-rounds').clientHeight""", 3)
    screenshot(page, "commentary-narrow-en")
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 5)
    body = state["submitted"][-1]
    assert body["commentary_style"] == {"font": "KaiTi", "size": 70, "color": "#FACD42"}
    assert body["items"][1]["cut_start"] == 30.5 and body["items"][1]["cut_end"] == 36
    assert all("cut_start" not in body["items"][i] and "cut_end" not in body["items"][i] for i in (0, 2))
    page.call("Emulation.setDeviceMetricsOverride", width=1200, height=820, deviceScaleFactor=1, mobile=False)
    page.evaluate("fill('#commentary-subtitles','off','change')")
    assert page.wait_for("!q('.cc-style')", 3)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(2,'start')).value==='1:24.50'", 3)
    page.evaluate("q('.cc-reset-all').click()")
    assert page.wait_for("q('.cc-confirm').innerText==='Queue with defaults'", 3)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting", 5)
    body = state["submitted"][-1]
    assert body["commentary_subtitles"] == "off" and "commentary_style" not in body
    assert all("cut_start" not in row and "cut_end" not in row for row in body["items"])
    page.evaluate("fill('#commentary-subtitles','auto','change')")
    assert page.wait_for("q('#commentary-size')?.value==='70'", 3)
    page.evaluate("q('.cc-reset-style').click()")
    assert page.wait_for("""q('#commentary-size').value==='52' && q('#commentary-font').value==='Microsoft YaHei' &&
        q('#commentary-color').value==='#ffffff' && q('.cc-reset-style').disabled""", 3)
    page.evaluate("q(record).click()")
    assert page.wait_for("q('.cc-editor').open && q('.cc-confirm').innerText==='Record with defaults'", 3)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && app.showRun", 5)
    assert len(state["submitted"]) == 3 and "commentary_style" not in state["submitted"][-1]


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_player_and_source_isolation_and_stale_preflight(editor):
    page, state = editor
    page.evaluate("""window.playerSelect='.reel select[x-model="reel.steamid"]';
        window.choose=sid=>fill(playerSelect,sid,'change');
        window.preflight=app.checkRecording.bind(app);
        app.checkRecording=()=>new Promise(resolve=>window.release=resolve);
        q(queue).click()""")
    assert page.wait_for("q('.cc-editor').open", 3)
    page.evaluate("fill(row(1,'start'),'1:51.86');q(row(1,'outro')).click();q('.cc-confirm').click()")
    assert page.wait_for("app.commentarySubmitting && typeof release==='function'", 3)
    page.evaluate("choose('b'); release(true)")
    assert page.wait_for("!app.commentarySubmitting && app.reel.steamid==='b' && !app.reel.items.length", 3)
    page.evaluate("pickRounds([1])")
    assert page.wait_for("app.reel.items[0].steamid==='b'", 3)
    assert not state.get("submitted")
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(1,'start')).value==='' && !q(row(1,'outro')).checked", 3)
    page.evaluate("fill(row(1,'start'),'1:47.11');choose('a')")
    assert page.wait_for("!q('.cc-editor').open && app.reel.items[0].steamid==='a'", 3)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(1,'start')).value==='1:51.86' && q(row(1,'outro')).checked", 3)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("app.commentarySubmitting", 3)
    page.evaluate("app.lang='en';release(true)")
    assert page.wait_for("!app.commentarySubmitting", 3)
    assert not state.get("submitted")
    page.evaluate("fill('#commentary-size','65');q(queue).click()")
    assert page.wait_for("q('.cc-editor').open", 3)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("app.commentarySubmitting", 3)
    page.evaluate("app.setCommentaryUrl(link+'?p=2');release(true)")
    assert page.wait_for("!app.commentarySubmitting && q('#commentary-size').value==='52'", 3)
    assert not state.get("submitted")
    page.evaluate("app.checkRecording=preflight; q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && q(row(1,'start')).value==='' && !q(row(1,'outro')).checked", 3)
    page.evaluate("q('.cc-cancel').click();app.setCommentaryUrl('')")
    assert page.wait_for("!app.commentary && q(queue).disabled && !q('.sample-reel').checkVisibility()", 3)
    page.evaluate("app.startReel(false);app.openMode('kills')")
    assert page.wait_for("!q('.reel-commentary') && q('.sample-reel').checkVisibility()", 3)
    page.evaluate("app.startReel(false)", await_promise=True)
    assert len(state["submitted"]) == 1
    body = state["submitted"][0]
    assert "commentary_style" not in body and "commentary" not in body
    assert all("cut_start" not in row and "cut_end" not in row for row in body["items"])


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_a_spoken_round_without_a_kill_can_be_picked_explicitly(editor):
    page, state = editor
    page.evaluate("""
        const info = app.reel.sources[0].info;
        const p = app.playerIn(info, 'a');
        p.rounds_k[2] = p.rounds_event_k[2] = 0;
        info.recording_details.events = info.recording_details.events.filter(e => e.round !== 3);
        info.recording_details.rounds[2].highlight_end = 57.25;
        app.recompute()
    """)
    assert page.wait_for("app.reel.items.length===3 && app.reelGrids[0].rounds[2].usable", 3)
    page.evaluate("pickRounds([3])")
    assert page.wait_for("app.reel.items.length===2", 3)
    page.evaluate("pickRounds([3]); q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && app.commentaryEditor.rows.length===3", 3)
    assert page.evaluate("app.commentaryEditor.rows.find(r=>r.round===3).autoEnd") == 60.25
    page.evaluate("""
        const row2 = app.commentaryEditor.rows.find(r => r.round === 3);
        app.switchCommentaryUnit(row2, false);
        row2.start='12.5';row2.end='23.9';q('.cc-confirm').click()
    """)
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 4)
    custom = next(row for row in state["submitted"][0]["items"] if row["round"] == 3)
    assert (custom["cut_start"], custom["cut_end"]) == (12.5, 23.9)
    page.evaluate("app.setCommentaryUrl('')")
    assert page.wait_for("app.reel.items.length===3 && app.reelGrids[0].rounds[2].usable && q(queue).disabled", 3)
    page.evaluate("app.openMode('kills')")
    assert page.wait_for("!app.reelGrids[0].rounds[1].usable && !q('.reel-commentary')", 3)
