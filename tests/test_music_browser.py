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
            rows = "[...document.querySelectorAll('.music-list [role=radio] b > span')].map(e=>e.textContent)"
            assert page.evaluate(rows) == ['Calm', 'Drive', 'Old Find']
            assert 'CC BY 4.0' in page.evaluate("document.querySelectorAll('.music-list [role=radio]')[3].textContent")
            shot('music-1-start.png')

            # Recommend: every track is asked about once, the best fit moves to the top and is marked.
            page.evaluate("document.querySelector('#music-recommend-go').click()")
            assert page.wait_for("app.musicRanked", 5)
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
