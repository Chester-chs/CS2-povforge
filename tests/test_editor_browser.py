from pathlib import Path
import os
import subprocess
import threading
from http.server import ThreadingHTTPServer

import pytest

from povforge import cdp, video_index
from povforge.gui import server
from povforge.tools import find_ffmpeg


@pytest.mark.skipif(not cdp.find_browser() or not find_ffmpeg(), reason="browser and FFmpeg required")
def test_library_edit_review_and_export_from_actual_controls(tmp_path, monkeypatch):
    from povforge.gui import lyric_tools
    calls = []

    def translate(line):
        calls.append(line)
        return '前方的路'

    monkeypatch.setattr(lyric_tools, '_translate', translate)
    ffmpeg = find_ffmpeg()
    output = tmp_path / 'movies'
    output.mkdir()
    movie = output / 'two rounds.mp4'
    music = tmp_path / 'song.wav'
    subprocess.run([ffmpeg, '-y', '-loglevel','error','-f','lavfi','-i','testsrc2=s=160x90:r=12:d=6',
                    '-f','lavfi','-i','sine=frequency=300:duration=6','-c:v','libx264','-c:a','aac',str(movie)], check=True)
    subprocess.run([ffmpeg,'-y','-loglevel','error','-f','lavfi','-i','sine=frequency=800:duration=5',str(music)], check=True)
    work = output / server.WORK_DIR_NAME
    video_index.write(movie,[{'at':1,'kind':'kill'},{'at':4,'kind':'kill'}],cuts=[{'at':3,'kind':'cut'}])
    video_index.relocate(movie,movie,work)
    monkeypatch.setenv('POVFORGE_STATE',str(tmp_path / 'profile'))
    monkeypatch.setattr(server.App,'_check_update',lambda self:None)
    monkeypatch.setattr(server,'pick_file',lambda initial,kind:str(music if kind=='audio' else movie))
    app = server.App()
    app.prefs.update(output=str(output), lang='zh', notes_seen=True, folders_set=True, organized=True, demo_folders=[])
    app.setup.status=lambda:{'cs2':True,'hlae':True,'ffmpeg':True,'windows':True,'anticheat':[],'problems':[]}
    app.setup.poll = app.setup.status  # model the same tools on heartbeats and fresh preflight
    app.auto.status=lambda:{'enabled':False,'recent':[]}
    http=ThreadingHTTPServer(('127.0.0.1',0),server.make_handler(app))
    threading.Thread(target=http.serve_forever,daemon=True).start()
    try:
        with cdp.Browser(size=(1280,900)) as browser:
            p=browser.page()
            p.call('Page.navigate',url=f'http://127.0.0.1:{http.server_port}/')
            assert p.wait_for('window.Alpine && Alpine.$data(document.body).booted',20)
            p.evaluate('window.app=Alpine.$data(document.body);void app.openVideos()')
            assert p.wait_for("document.querySelector('.video-edit')?.checkVisibility()",10)
            p.evaluate("document.querySelector('.video-edit').click()")
            assert p.wait_for('app.editor?.cuts.length===1',10)
            assert p.wait_for("document.querySelector('.edit-screen pov-player[data-enhanced] video')?.readyState >= 1", 10)
            p.evaluate("window.controls = document.querySelector('.edit-screen pov-player'); window.movie = controls.querySelector('video'); window.slider = controls.querySelector('.media-seek')")
            assert not p.evaluate("movie.controls")
            p.call("Runtime.evaluate", expression="controls.querySelector('.media-play').click()", userGesture=True)
            assert p.wait_for("!movie.paused && controls.hasAttribute('data-playing')", 5)
            p.evaluate("controls.querySelector('.media-play').click()")
            assert p.wait_for("movie.paused && !controls.hasAttribute('data-playing')", 5)
            p.evaluate("slider.focus(); slider.value=2.1; slider.dispatchEvent(new Event('input')); slider.value=3.3; slider.dispatchEvent(new Event('input')); slider.dispatchEvent(new Event('change'))")
            assert p.wait_for("Math.abs(movie.currentTime-3.3)<.05 && !movie.seeking", 5)
            p.call('Input.dispatchKeyEvent', type='keyDown', key='Home', code='Home', windowsVirtualKeyCode=36)
            p.call('Input.dispatchKeyEvent', type='keyUp', key='Home', code='Home', windowsVirtualKeyCode=36)
            assert p.wait_for("movie.currentTime===0 && slider.valueAsNumber===0", 5)
            p.evaluate("controls.querySelector('.media-mute').click()")
            assert p.wait_for("movie.muted && controls.hasAttribute('data-muted')", 5)
            p.evaluate("controls.querySelector('.media-mute').click()")
            p.evaluate("document.querySelector('.review-cuts').click()")
            assert p.wait_for('app.editSequence',3)
            p.evaluate("document.querySelector('.review-cuts').click();document.querySelector('.cut-earlier').click()")
            assert p.wait_for("app.editor.cuts[0].delta < 0 && app.editPreview && !app.editBusy",15)
            p.evaluate("document.querySelector('.edit-mix-tab').click();document.querySelector('.edit-add-song').click()")
            assert p.wait_for('app.editor.tracks.length===1',10)
            p.evaluate("document.querySelector('.edit-add-song').click()")
            assert p.wait_for('app.editor.tracks.length===2',10)
            assert p.evaluate('app.editor.tracks[1].start') == '0:05'
            p.evaluate("document.querySelector('.edit-lyrics').click()")
            assert p.wait_for("document.querySelector('#lyrics-lrc')?.checkVisibility()", 5)
            p.evaluate(r"""(()=>{
              const file=document.querySelector('.lyric-sheet input[type=file]'),dt=new DataTransfer();
              dt.items.add(new File(['[00:00]The road ahead\n[00:02]山海相见'],'sample.lrc'));
              file.files=dt.files;file.dispatchEvent(new Event('change',{bubbles:true}));
            })()""")
            assert p.wait_for("app.lyricDraft?.info?.missing===1 && !app.lyricDraft.busy", 5)
            assert not calls
            p.evaluate("document.querySelector('.lyric-translate').click()")
            assert p.wait_for("app.lyricDraft?.info?.missing===0 && !app.lyricDraft.busy", 5)
            assert calls == ['The road ahead']
            assert p.evaluate("document.querySelector('.lyric-sample').innerText") == 'The road ahead\n前方的路'
            if os.environ.get('POVFORGE_UI_SHOTS'):
                shots = Path(os.environ['POVFORGE_UI_SHOTS'])
                shots.mkdir(parents=True, exist_ok=True)
                p.screenshot(shots / 'lyrics-editor.png')
            p.evaluate("document.querySelector('.lyric-apply').click()")
            assert p.wait_for("!app.lyricDraft && app.editor.tracks[0].lyrics?.includes('前方的路')", 5)
            assert p.evaluate("!app.editOptions().tracks[1].lyrics")
            p.evaluate("window.oldPreview=app.editPreview;document.querySelector('.edit-lyrics-preview').click()")
            assert p.wait_for("!app.editBusy && ((app.editPreview && app.editPreview!==oldPreview) || app.editError)", 40)
            assert not p.evaluate('app.editError')
            p.evaluate("""(async()=>{
              const canvas=document.createElement('canvas');canvas.width=10;canvas.height=10;
              const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
              const files=new DataTransfer();files.items.add(new File([blob],'scoreboard.png',{type:'image/png'}));
              document.querySelector('.edit-drop').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:files}));
            })()""", await_promise=True)
            assert p.wait_for('app.editor.image?.name==="scoreboard.png" && !app.editBusy',8)
            p.evaluate("oldPreview=app.editPreview;document.querySelectorAll('.edit-track-preview')[1].click()")
            assert p.wait_for("app.editPreview && app.editPreview!==oldPreview && !app.editBusy",40)
            p.evaluate("document.querySelector('.edit-export').click()")
            assert p.wait_for("app.editResult?.path || !!app.editError",45), p.evaluate('app.editError')
            assert not p.evaluate('app.editError'), p.evaluate('app.editError')
            result=Path(p.evaluate('app.editResult.path'))
            assert result != movie and result.is_file()
            events = video_index.read(result,work)
            assert [round(e['at'],2) for e in events] == [4,6.75]
            p.evaluate("document.querySelector('.edit-close').click();document.querySelector('.edit-open-file').click()")
            assert p.wait_for('app.editor?.name==="two rounds.mp4"',10)
            p.evaluate("document.querySelector('.edit-close').click()")
    finally:
        http.shutdown()
        http.server_close()
