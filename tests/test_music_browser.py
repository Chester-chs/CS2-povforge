"""The music part of the reel page in a real browser: both switches, the ranking of
the user's tracks and the online search. The API is the fake one of the workspace
tests; nothing reaches the network."""
import json
import os
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site  # noqa: F401

RESULTS = [
    {'id': '387f7aed-000a-411b-922d-4fbecd39afbd', 'title': 'Night Drive', 'creator': 'Some Artist', 'seconds': 185,
     'license': 'CC BY 3.0', 'needs_credit': True, 'page': 'https://www.jamendo.com/track/1',
     'preview': 'https://files.example.org/1.mp3', 'credit': 'Night Drive by Some Artist', 'license_url': '', 'source': 'jamendo'},
    {'id': '487f7aed-000a-411b-922d-4fbecd39afbd', 'title': 'A very long title that has to be cut off before it pushes the button out of the row ' * 2,
     'creator': 'Another Artist', 'seconds': 75, 'license': 'CC0', 'needs_credit': False, 'page': 'https://freesound.org/s/2',
     'preview': 'https://files.example.org/2.mp3', 'credit': '', 'license_url': '', 'source': 'freesound'},
]


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_music_switches_ranking_and_online_search(workspace_site):  # noqa: F811
    url, state = workspace_site
    state['prefs'].update(music_recommend=True, music_online=False, music_library=[
        {'path': 'C:/Music/calm.mp3', 'name': 'Calm'}, {'path': 'C:/Music/drive.mp3', 'name': 'Drive'},
        {'path': 'C:/Videos/音乐/Old Find [1234abcd].mp3', 'name': 'Old Find', 'license': 'CC BY 4.0',
         'credit': '"Old Find" by Someone is licensed under CC BY 4.0.', 'link': 'https://www.jamendo.com/track/9'}])
    screenshots = os.environ.get('POVFORGE_UI_SHOTS')
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()

        def shot(name):
            if screenshots:
                Path(screenshots).mkdir(parents=True, exist_ok=True)
                page.evaluate("document.querySelector('.music-list').scrollIntoView({block:'start'})")
                page.screenshot(Path(screenshots) / name)
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("""window.app = Alpine.$data(document.body); window.sent = [];
              app.reelOpen=true; app.libraryOpen=false; app.reel.content='kill_events'; app.reel.title='Test'; app.reel.steamid='a';
              const details={version:1,seconds:{a:[25,18]},rounds:[{number:1,start:0,end:30},{number:2,start:0,end:30}],
                events:[{round:1,tick:100,time:10,attacker:'a',victim:'b',weapon:'ak47',headshot:true,pov:true},
                        {round:1,tick:150,time:15,attacker:'a',victim:'c',weapon:'m4a1',headshot:false,pov:true}]};
              app.reel.sources=[{path:'C:/Demos/match.dem',info:{map_pretty:'Dust2',recording_details:details,
                teams:[{players:[{steamid:'a',name:'Example player'}]},{players:[{steamid:'b',name:'Victim'}]}],duels:[]}}];
              app.reel.items=[{path:'C:/Demos/match.dem',steamid:'a',round:1,mode:'kill_events',key:'one',name:'Example player'}];
              app.fx={...app.fxMeta.defaults,transition:'cut',intro:'none',pace:'normal',music:'',music_volume:0.8,music_sync:false,game_audio:'keep'};
              const real=app.post.bind(app);
              app.post=async (url,body)=>{ sent.push([url,body]);
                if(url==='/api/music/score') { await new Promise(r=>setTimeout(r,40));
                  if(body.path.endsWith('calm.mp3')) return {seconds:200,bpm:92,kills:2,matched:1,start:12.5,repeats:false,score:0.5,energy:0.3};
                  if(body.path.endsWith('drive.mp3')) return {seconds:180,bpm:128,kills:2,matched:2,start:42,repeats:false,score:1,energy:0.7};
                  throw new Error('missing'); }
                if(url==='/api/music/search') return {results:window.musicResults,page:body.page,pages:3};
                if(url==='/api/music/add') { const r=window.musicResults[0];
                  app.prefs.music_library=[...app.prefs.music_library,{path:'C:/Videos/音乐/Night Drive [387f7aed].mp3',name:r.title,license:r.license,credit:r.credit,link:r.page}];
                  return {prefs:app.prefs,path:'C:/Videos/音乐/Night Drive [387f7aed].mp3'}; }
                return real(url,body); };""")
            page.evaluate(f"window.musicResults = {json.dumps(RESULTS)}")
            page.evaluate("""app.selectMusic('C:/Music/calm.mp3');
              const post=app.post.bind(app); app.post=async (url,body)=>{
                if(url==='/api/lyrics/prepare') return {text:body.text,missing:0,count:1,original:'一程山海',error:''};
                return post(url,body); };""")
            assert page.wait_for("document.querySelector('.reel-lyrics')?.checkVisibility()", 4)
            page.evaluate("document.querySelector('.reel-lyrics').click()")
            assert page.wait_for("document.querySelector('.lyric-apply')?.checkVisibility()", 4)
            page.evaluate("app.lyricDraft.text='[00:01.000]一程山海'")
            assert page.wait_for("!document.querySelector('.lyric-apply').disabled", 4)
            page.evaluate("document.querySelector('.lyric-apply').click()")
            assert page.wait_for("!app.lyricDraft && app.fx.lyrics?.includes('一程山海')", 4)
            page.evaluate("app.applyPreset('plain')")
            assert page.evaluate("app.fx.lyrics") == '[00:01.000]一程山海'
            page.evaluate("app.selectMusic('C:/Music/drive.mp3')")
            assert page.evaluate("app.fx.lyrics") == ''
            # Drop the delayed reel settings save from the steps above, so the
            # switch checks below see only their own requests.
            page.evaluate("app.selectMusic('');app.fx.game_audio='keep';clearTimeout(app.fxTimer);sent.length=0")
            assert page.wait_for("document.querySelector('#music-recommend') !== null && document.querySelector('.music-find').offsetHeight > 0", 5)

            # As installed: recommending is on, the online search is off and shows no search box.
            assert page.evaluate("[document.querySelector('#music-recommend').checked, document.querySelector('#music-online').checked]") == [True, False]
            assert page.evaluate("document.querySelector('.music-search').offsetHeight") == 0
            assert page.evaluate("JSON.stringify(app.musicTimeline)") == '{"kills":[10,15],"total":23}'
            rows = "[...document.querySelectorAll('.music-options [role=radio] b > span')].map(e=>e.textContent)"
            menu_open = "document.querySelector('.music-options').offsetHeight > 0"
            # The library is a closed dropdown; opened, it lists the tracks in the order they were added.
            assert not page.evaluate(menu_open)
            assert page.evaluate("document.querySelector('.music-count').textContent") == '曲库 3 首'
            page.evaluate("document.querySelector('.music-current').click()")
            assert page.wait_for(menu_open, 3)
            assert page.evaluate(rows) == ['Calm', 'Drive', 'Old Find']
            assert 'CC BY 4.0' in page.evaluate("document.querySelectorAll('.music-options [role=radio]')[3].textContent")
            shot('music-1-start.png')
            page.evaluate("document.querySelector('.music-current').click()")
            assert page.wait_for(f"!({menu_open})", 3)

            # Recommend: every track is asked about once, and the dropdown opens on the result,
            # best fit first and marked, without taking the focus.
            page.evaluate("document.querySelector('#music-recommend-go').click()")
            assert page.wait_for("app.musicRanked", 5)
            assert page.wait_for(menu_open, 3)
            assert not page.evaluate("document.querySelector('.music-options').contains(document.activeElement)")
            assert page.evaluate("sent.filter(s=>s[0]==='/api/music/score').map(s=>[s[1].path.split('/').pop(),[...s[1].kills],s[1].total])") == [
                ['calm.mp3', [10, 15], 23], ['drive.mp3', [10, 15], 23], ['Old Find [1234abcd].mp3', [10, 15], 23]]
            assert page.evaluate(rows) == ['Drive', 'Calm', 'Old Find']
            assert page.evaluate("[...document.querySelectorAll('.music-pick')].filter(e=>e.offsetHeight).map(e=>e.closest('li').querySelector('b > span').textContent)") == ['Drive']
            assert '2 个击杀里 2 个能踩在拍点上' in page.evaluate("document.querySelector('.music-fit[data-state=done]').textContent")
            assert page.evaluate("document.querySelector('.music-fit[data-state=error]').textContent") == '找不到这个音乐文件，可能被移动或删除了。'
            shot('music-2-ranked.png')
            # Another plan: the old ranking no longer applies and goes away.
            page.evaluate("app.reel.items=[...app.reel.items,{path:'C:/Demos/match.dem',steamid:'a',round:2,mode:'kill_events',key:'two',name:'Example player'}]")
            assert page.wait_for("!app.musicRanked && [...document.querySelectorAll('.music-fit')].every(e=>e.offsetHeight === 0)", 3)
            assert page.evaluate(rows) == ['Calm', 'Drive', 'Old Find']
            page.evaluate("document.querySelector('.music-options').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
            assert page.wait_for(f"!({menu_open})", 3)

            # Turning the switch off hides the button and is saved.
            page.evaluate("document.querySelector('#music-recommend').click()")
            assert page.wait_for("app.prefs.music_recommend === false && document.querySelector('#music-recommend-go').offsetHeight === 0", 3)
            assert page.evaluate("sent.at(-1)") == ['/api/prefs', {'music_recommend': False}]
            page.evaluate("document.querySelector('#music-recommend').click()")
            assert page.wait_for("app.prefs.music_recommend === true", 3)

            # Online search: only after its switch is turned on.
            page.evaluate("document.querySelector('#music-online').click()")
            assert page.wait_for("app.prefs.music_online === true && document.querySelector('.music-search').offsetHeight > 0", 3)
            assert page.evaluate("sent.at(-1)") == ['/api/prefs', {'music_online': True}]
            page.evaluate("document.querySelector('.music-moods .chip').click()")
            assert page.wait_for("document.querySelectorAll('.music-result').length === 2", 3)
            assert page.evaluate("sent.at(-1)") == ['/api/music/search', {'query': 'electronic', 'length': '', 'page': 1, 'wide': False}]
            assert page.evaluate("document.querySelector('.music-result small').textContent") == 'Some Artist · 3:05 · CC BY 3.0 · 发布时需署名'
            # A long title is cut off instead of pushing its button out of the list.
            assert page.evaluate("""[...document.querySelectorAll('.music-result')].every(row => {
              const list=document.querySelector('.music-find').getBoundingClientRect(), button=row.querySelector('.btn').getBoundingClientRect();
              return button.right <= list.right && button.width > 40 })""")
            assert page.evaluate("document.querySelector('.content').scrollWidth <= document.querySelector('.content').clientWidth")
            shot('music-3-results.png')
            page.evaluate("document.querySelector('.music-result .btn').click()")
            assert page.wait_for("app.fx.music === 'C:/Videos/音乐/Night Drive [387f7aed].mp3'", 3)
            assert page.evaluate("document.querySelector('.music-result .btn').disabled") is True, 'a track already on the list cannot be added twice'
            assert page.evaluate(rows)[-1] == 'Night Drive'
            assert page.evaluate("document.querySelector('.music-current b > span').textContent") == 'Night Drive'
            page.evaluate("app.setAppearance('dark')")
            assert page.wait_for("document.documentElement.dataset.theme === 'dark' || app.prefs.appearance === 'dark'", 3)
            shot('music-4-dark.png')

            # Off again: the results are gone and nothing more can be searched.
            page.evaluate("document.querySelector('#music-online').click()")
            assert page.wait_for("app.prefs.music_online === false && document.querySelectorAll('.music-result').length === 0", 3)
            searches = page.evaluate("sent.filter(s=>s[0]==='/api/music/search').length")
            page.evaluate("app.musicSearch.query='rock'; app.searchMusic(1)")
            assert page.evaluate("sent.filter(s=>s[0]==='/api/music/search').length") == searches
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_an_empty_music_list_says_what_it_is_and_takes_several_tracks(workspace_site):  # noqa: F811
    url, state = workspace_site
    state['prefs'].update(music_recommend=True, music_online=False, music_library=[])
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("""window.app = Alpine.$data(document.body); window.sent = []; window.toasts = [];
              app.reelOpen=true; app.libraryOpen=false; app.reel.content='kill_events'; app.reel.title='Test';
              app.fx={...app.fxMeta.defaults,transition:'cut',intro:'none',pace:'normal',music:'',music_volume:0.8,music_sync:false,game_audio:'keep'};
              app.toast=m=>toasts.push(m);
              const real=app.post.bind(app);
              app.post=async (url,body)=>{ sent.push([url,body]);
                if(url==='/api/pick') return {paths:['D:/配乐/One.m4a','D:/配乐/Two.m4a','D:/配乐/One.m4a']};
                return real(url,body); };""")
            # Empty: it says what the music list is, and the button adds music instead of a greyed-out ranking.
            assert page.wait_for("document.querySelector('#music-recommend-add')?.offsetHeight > 0", 5)
            assert page.evaluate("[document.querySelector('.music-current small').textContent, document.querySelector('.music-count').offsetHeight]") == [
                '曲库还是空的，点右上方的“上传音乐…”加歌。', 0]
            page.evaluate("document.querySelector('.music-current').click()")
            assert page.wait_for("document.querySelector('.music-options .music-none')?.offsetHeight > 0", 3)
            page.evaluate("document.querySelector('.music-current').click()")
            assert page.evaluate("document.querySelector('#music-recommend-go').offsetHeight") == 0
            line = page.evaluate("document.querySelector('.music-find [role=status]').textContent")
            assert '不会自动读取文件夹' in line and 'Ctrl+A' in line
            page.evaluate("document.querySelector('#music-recommend-add').click()")
            assert page.wait_for("app.musicLibrary.length === 2", 5)
            assert page.evaluate("sent.find(s=>s[0]==='/api/pick')[1]") == {'kind': 'audio', 'multiple': True}
            assert page.evaluate("app.musicLibrary.map(m=>m.name)") == ['One', 'Two']
            assert state['prefs']['music_library'] == [{'path': 'D:/配乐/One.m4a', 'name': 'One'},
                                                       {'path': 'D:/配乐/Two.m4a', 'name': 'Two'}]
            assert page.evaluate("[toasts, app.fx.music]") == [['已加入曲库：2 首。'], '']
            assert page.wait_for("document.querySelector('#music-recommend-go').offsetHeight > 0"
                                 " && document.querySelector('#music-recommend-add').offsetHeight === 0", 3)
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()


LIBRARY = [{'path': f'C:/Music/{name}.mp3', 'name': name} for name in
           ['Alpha', 'Beta', 'Calm', 'Drive', 'Echo', 'Gamma', 'Night Ride', 'Opening', 'Rush', 'Sunset', 'Thunder', 'Zero']]
KEYS = {'ArrowDown': 40, 'ArrowUp': 38, 'Enter': 13, 'Escape': 27}


def press(page, key):
    """A real key press, as the keyboard sends it."""
    text = {'text': chr(13)} if key == 'Enter' else {}
    page.call('Input.dispatchKeyEvent', type='keyDown', key=key, code=key, windowsVirtualKeyCode=KEYS[key], **text)
    page.call('Input.dispatchKeyEvent', type='keyUp', key=key, code=key, windowsVirtualKeyCode=KEYS[key])


def click(page, element):
    """A real mouse click in the middle of the element that the expression finds, brought to the
    middle of the window first so that the bottom toolbar does not cover it."""
    x, y = page.evaluate(f"""(() => {{ const e = {element}; e.scrollIntoView({{block: 'center'}});
      const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()""")
    assert page.wait_for("!document.querySelector('.launch')", 5)
    page.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y, button='left', buttons=1, clickCount=1)
    page.call('Input.dispatchMouseEvent', type='mouseReleased', x=x, y=y, button='left', buttons=0, clickCount=1)


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_the_music_library_is_a_dropdown(workspace_site):  # noqa: F811
    """A long music library takes one row of the page; the list opens over the page
    and works with the mouse and the keyboard."""
    url, state = workspace_site
    state['prefs'].update(music_recommend=True, music_online=False, music_library=[dict(m) for m in LIBRARY])
    screenshots = os.environ.get('POVFORGE_UI_SHOTS')
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()

        def shot(name):
            if screenshots:
                Path(screenshots).mkdir(parents=True, exist_ok=True)
                page.screenshot(Path(screenshots) / name)
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("""window.app = Alpine.$data(document.body);
              app.reelOpen=true; app.libraryOpen=false; app.reel.content='kill_events'; app.reel.title='Test';
              app.fx={...app.fxMeta.defaults,transition:'cut',intro:'none',pace:'normal',music:'',music_volume:0.8,music_sync:false,game_audio:'keep'};""")
            assert page.wait_for("document.querySelector('.music-current')?.offsetHeight > 0", 5)
            page.evaluate("document.querySelector('.music-list').scrollIntoView({block: 'center'})")
            current = ("[document.querySelector('.music-current b > span').textContent,"
                       " document.querySelector('.music-current small').textContent, document.querySelector('.music-count').textContent]")
            is_open = "document.querySelector('.music-options').offsetHeight > 0"
            closed = f"!({is_open})"
            # Opened by a click, a library of more than six tracks puts the focus in the search box.
            opened = is_open + " && document.activeElement === document.querySelector('.music-filter')"
            names = "[...document.querySelectorAll('.music-options [role=radio] b > span')].map(e => e.textContent)"

            # Closed, twelve tracks take one row, and it says what to do.
            assert page.evaluate(current) == ['不加音乐', '点开从曲库里选一首', '曲库 12 首']
            assert page.evaluate(closed) and page.evaluate("document.querySelector('.music-list').offsetHeight") < 90

            # A click opens it with the search box focused; the list scrolls inside a bounded height,
            # over the page below it, which neither shows through nor takes the clicks.
            click(page, "document.querySelector('.music-current')")
            assert page.wait_for(opened, 3)
            assert page.evaluate("document.querySelector('.music-current').getAttribute('aria-expanded')") == 'true'
            assert page.evaluate(names) == [m['name'] for m in LIBRARY]
            inner, full = page.evaluate("(l => [l.clientHeight, l.scrollHeight])(document.querySelector('.music-options > ul'))")
            assert inner <= 340 and full > inner
            assert page.evaluate("""(() => { const o = document.querySelector('.music-options'), r = o.getBoundingClientRect();
              const below = document.querySelector('.music-find').getBoundingClientRect();
              const y = Math.min(r.bottom - 10, below.top + 20);
              const bar = [...document.querySelectorAll('.toolbar')].find(e => e.offsetHeight).getBoundingClientRect();
              return below.top < r.bottom && r.bottom <= bar.top && o.contains(document.elementFromPoint(r.x + r.width / 2, y)); })()""")
            assert page.evaluate("getComputedStyle(document.querySelector('.music-options')).backgroundColor") == 'rgb(255, 255, 255)'
            shot('dropdown-1-open.png')

            # Typing narrows the list; Enter takes the first match, closes it and gives the focus back.
            page.evaluate("(i => { i.value = 'ri'; i.dispatchEvent(new Event('input')); })(document.querySelector('.music-filter'))")
            assert page.wait_for(names + ".join() === 'Drive,Night Ride'", 3)
            page.evaluate("(i => { i.value = 'night'; i.dispatchEvent(new Event('input')); })(document.querySelector('.music-filter'))")
            assert page.wait_for(names + ".join() === 'Night Ride'", 3)
            press(page, 'Enter')
            assert page.wait_for(closed + " && app.fx.music === 'C:/Music/Night Ride.mp3'", 3)
            assert page.evaluate("document.activeElement === document.querySelector('.music-current')")
            assert page.evaluate(current) == ['Night Ride', 'Night Ride.mp3', '曲库 12 首']
            assert page.wait_for("document.querySelector('.reel-lyrics')?.checkVisibility()", 3), 'the rows of the chosen song stay under it'

            # The keyboard: down opens it with an empty search box, down and up move, Enter takes the track.
            press(page, 'ArrowDown')
            assert page.wait_for(is_open + " && document.activeElement === document.querySelector('.music-filter')", 3)
            assert page.evaluate("app.musicFilter") == '' and page.evaluate(names) == [m['name'] for m in LIBRARY]
            for key in ('ArrowDown', 'ArrowDown', 'ArrowDown', 'ArrowUp'):
                press(page, key)
            assert page.evaluate("document.activeElement.querySelector('b > span')?.textContent") == 'Alpha'
            press(page, 'Enter')
            assert page.wait_for(closed + " && app.fx.music === 'C:/Music/Alpha.mp3'", 3)

            # Down on the button of the open list goes into it. Escape closes it and gives the focus
            # back; so does a click elsewhere on the page.
            click(page, "document.querySelector('.music-current')")
            assert page.wait_for(opened, 3)
            page.evaluate("document.querySelector('.music-current').focus()")
            press(page, 'ArrowDown')
            assert page.evaluate(is_open + " && document.activeElement === document.querySelector('.music-filter')")
            press(page, 'Escape')
            assert page.wait_for(closed + " && document.activeElement === document.querySelector('.music-current')", 3)
            click(page, "document.querySelector('.music-current')")
            assert page.wait_for(opened, 3)
            click(page, "document.querySelector('.music-list').parentElement.querySelector('.group-title h3')")
            assert page.wait_for(closed, 3)

            # A track can be removed from the open list, which stays open; leaving it with the focus closes it.
            click(page, "document.querySelector('.music-current')")
            assert page.wait_for(opened, 3)
            click(page, "[...document.querySelectorAll('.music-options [role=radio]')].find(r => r.textContent.includes('Zero')).querySelector('.icon-btn:last-child')")
            assert page.wait_for("app.musicLibrary.length === 11", 3)
            assert page.evaluate(is_open) and 'Zero' not in page.evaluate(names)
            assert page.evaluate("document.querySelector('.music-count').textContent") == '曲库 11 首'
            assert [m['name'] for m in state['prefs']['music_library']] == [m['name'] for m in LIBRARY[:-1]]
            page.evaluate("document.querySelector('.music-filter').focus(); document.querySelector('#music-recommend').focus()")
            assert page.wait_for(closed, 3)

            # Opened again with nothing of it chosen, the list starts at its top.
            page.evaluate("app.fx.music = 'D:/Other/My Song.flac'")
            click(page, "document.querySelector('.music-current')")
            assert page.wait_for(opened + " && document.querySelector('.music-options > ul').scrollTop === 0", 3)
            press(page, 'Escape')
            assert page.wait_for(closed, 3)
            # A finished recommendation opens it, but does not pull back a page scrolled elsewhere.
            page.evaluate("document.querySelector('.content').scrollTo(0, 0)")
            row = "document.querySelector('.music-current').getBoundingClientRect().top"
            top = page.evaluate(row)
            assert top > page.evaluate("innerHeight")
            page.evaluate("app.openMusicMenu(false)")
            page.evaluate("new Promise(done => setTimeout(done, 150))", await_promise=True)
            assert page.evaluate(is_open) and page.evaluate(row) == top
            page.evaluate("app.closeMusicMenu()")
            # A song chosen before it was in the library still shows by its name.
            page.evaluate("app.fx.music = 'D:/Other/My Song.flac'")
            assert page.wait_for("document.querySelector('.music-current b > span').textContent === 'My Song'", 3)
            assert page.evaluate("document.querySelector('.music-current small').textContent") == 'My Song.flac'

            page.evaluate("app.setAppearance('dark')")
            assert page.wait_for("document.documentElement.dataset.theme === 'dark' || app.prefs.appearance === 'dark'", 3)
            click(page, "document.querySelector('.music-current')")
            assert page.wait_for(opened, 3)
            shot('dropdown-2-dark.png')
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()
