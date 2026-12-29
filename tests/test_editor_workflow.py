import io
import json
from pathlib import Path
import shutil
import subprocess

import pytest
from PIL import Image

from test_gui_security import http_app, session_token


def test_editor_accepts_a_library_movie_and_image_drop_without_exposing_paths(http_app, tmp_path, monkeypatch):
    from povforge import cut_review
    from povforge.gui import server
    app, output, authority, request = http_app
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    monkeypatch.setattr('povforge.tools.find_ffmpeg', lambda:'ffmpeg')
    monkeypatch.setattr(cut_review, 'describe', lambda *args: {'duration': 8.0, 'fps': 24, 'cuts': [], 'source': 'manual'})
    headers = {'X-Povforge-Token': session_token(request), 'Origin': 'http://' + authority}
    def post(action, **values):
        code, raw = request('/api/editor/' + action, 'POST', headers, json.dumps(values))
        return code, json.loads(raw)
    outside = tmp_path / 'private.mp4'
    outside.write_bytes(b'outside')
    assert post('open', path=str(outside))[0] == 404
    movie = output / 'demo.mp4'
    movie.write_bytes(b'library movie')
    status, edit = post('open', path=str(movie))
    assert status == 200 and edit['cuts'] == [] and request(edit['src']) == (200, b'library movie')
    status, _ = post('asset', session=edit['id'], kind='audio', path=str(outside))
    assert status == 400
    image = io.BytesIO()
    Image.new('RGB', (18, 12), 'red').save(image, 'PNG')
    route = '/api/editor/image?session=' + edit['id']
    code, raw = request(route, 'POST', {**headers, 'Content-Type':'image/png'}, image.getvalue())
    assert code == 200
    asset = json.loads(raw)
    assert 'id' in asset and request(asset['src'])[0] == 200
    assert request(route, 'POST', headers, b'invalid')[0] == 400
    assert post('close', session=edit['id'])[0] == 200
    assert request(edit['src'])[0] == 404 and request(asset['src'])[0] == 404


def test_edit_exports_a_new_video_preserving_navigation_and_library_metadata(tmp_path, monkeypatch):
    from povforge import cut_review, movie_edit, recordings, video_index
    from povforge.gui.movie_editor import MovieEditor
    movie = tmp_path / 'movie.mp4'
    movie.write_bytes(b'original')
    work = tmp_path / 'cache'
    row = {'path': str(movie), 'name': 'POV', 'players': ['m0NESY'], 'maps': ['Mirage'], 'mode': 'kill_events'}
    monkeypatch.setattr(cut_review, 'describe', lambda *args: {'duration': 8., 'fps': 10., 'cuts': [], 'source':'manual'})
    monkeypatch.setattr(cut_review, 'shifted_cuts', lambda *args: [])
    monkeypatch.setattr(recordings, 'read_duration', lambda p: 10.)
    picture = tmp_path / 'card.png'
    Image.new('RGB', (12, 10)).save(picture)
    video_index.write(movie, [{'kind':'kill','at':3}])
    def fake_render(src, out, scratch, ffmpeg, **opts):
        assert opts['image'].is_file() and opts['intro_seconds'] == 2
        out.write_bytes(b'new movie')
    monkeypatch.setattr(movie_edit, 'render', fake_render)
    editor = MovieEditor()
    sid = editor.open(movie, row, work, 'ffmpeg')['id']
    image = editor.add_file(sid, 'image', picture)
    options = {'image':image['id'], 'intro_seconds':2, 'game_volume':1, 'tracks':[], 'adjustments':[]}
    first = Path(editor.render(sid, 'export', options, tmp_path / 'state', 'zh')['path'])
    second = Path(editor.render(sid, 'export', options, tmp_path / 'state', 'zh')['path'])
    assert first != second and movie.read_bytes() == b'original'
    assert video_index.read(first, work) == [{'kind':'kill','at':5.0}]
    stored = recordings.list_videos(tmp_path / 'state', {'output':str(tmp_path)})['items']
    assert next(r for r in stored if r['path'] == str(first))['players'] == ['m0NESY']
    assert all(p.suffix == '.mp4' for p in first.parent.glob('movie*'))
    with pytest.raises(ValueError):
        editor.render(sid, 'export', {**options,'image':str(picture)}, tmp_path/'state','zh')
    movie.write_bytes(b'changed source')
    with pytest.raises(ValueError):
        editor.render(sid, 'export', options, tmp_path/'state','zh')


def test_idle_session_releases_previews_and_allows_work_cleanup(tmp_path, monkeypatch):
    from povforge import cut_review
    from povforge.gui.movie_editor import MovieEditor, SESSION_LIFETIME
    monkeypatch.setattr(cut_review, 'describe', lambda *args:{'duration':2,'fps':10,'cuts':[]})
    source = tmp_path / 'sample.mp4'
    source.write_bytes(b'original')
    manager = MovieEditor()
    session = manager.open(source, {}, tmp_path/'work', 'ffmpeg')
    manager.sessions[session['id']].last_used -= SESSION_LIFETIME + 1
    with pytest.raises(KeyError):
        manager.media(session['src'].split('=')[1])
    assert not manager.has_session()


def test_closing_an_active_render_retains_its_work_directory_until_release(tmp_path, monkeypatch):
    from povforge import cut_review
    from povforge.gui.movie_editor import MovieEditor
    monkeypatch.setattr(cut_review, 'describe', lambda *args: {'duration':2,'fps':10,'cuts':[]})
    source = tmp_path / 'sample.mp4'
    source.write_bytes(b'original')
    manager = MovieEditor()
    sid = manager.open(source, {}, tmp_path/'work', 'ffmpeg')['id']
    with manager._operation(sid) as s:
        manager.close(sid)
        assert manager.has_session() and s.scratch.is_dir()
        assert not manager.has_session(sid)
    assert not manager.has_session() and not s.scratch.exists()


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_switching_tabs_cancels_pending_or_in_flight_cut_previews():
    script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('node:assert/strict');
const context = {setTimeout, clearTimeout};
vm.runInNewContext(fs.readFileSync(process.argv[2],'utf8'), context);
async function test(){
  const e=context.movieEditorState(), played=[];
  e.$refs={}; e.editPlayWindow=(...args)=>played.push(args);
  e.editor={id:'session', duration:8, fps:30, image:{id:'image'}, intro:.25,
    cuts:[{at:2,delta:-.2,min_delta:-1,max_delta:1}], tracks:[], gameVolume:1};
  let finish;
  e.post=()=>new Promise(resolve=>finish=resolve);
  const pending=e.auditionCut(0,true);
  e.stopReview(); e.editTab='mix'; finish({src:'old.mp4'}); await pending;
  assert.equal(played.length,0,'obsolete render should never play');
  assert.equal(e.editBusy,'');
  e.editTab='cuts'; e.editor.cuts[0].delta=0;
  e.auditionCut=()=>played.push('timer');
  e.nudgeCut(-.25); e.nudgeCut(.25); e.stopReview();
  await new Promise(resolve=>setTimeout(resolve,200));
  assert.equal(played.length,0,'stopReview must cancel the delayed nudge');
  assert.equal(e.editor.cuts[0].delta,0,'opposite nudges must cancel on a 30 fps timeline');
  assert.equal(e.editTotal(),8+8/30,'match the encoded intro');
}
test().catch(e=>{console.error(e);process.exitCode=1});
"""
    path = Path(__file__).parents[1] / 'povforge/gui/static/editor.js'
    result = subprocess.run(['node', '-', str(path)], input=script, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_intro_only_preview_validates_cuts_even_when_gameplay_is_outside_the_preview(tmp_path, monkeypatch):
    from povforge import cut_review, movie_edit
    from povforge.gui.movie_editor import MovieEditor
    from povforge.media import VideoInfo
    source = tmp_path / 'movie.mp4'
    source.write_bytes(b'original')
    image = tmp_path / 'image.png'
    Image.new('RGB', (16, 16)).save(image)
    monkeypatch.setattr(cut_review, 'probe', lambda *a, **k: VideoInfo(64, 48, 5, 50, 10))
    monkeypatch.setattr(movie_edit, 'render', lambda *a, **k: pytest.fail('invalid edits reached the renderer'))
    editor = MovieEditor()
    sid = editor.open(source, {}, tmp_path/'work', 'ffmpeg')['id']
    card = editor.add_file(sid, 'image', image)
    try:
        for invalid in ([{'at':8, 'delta':-.1}], [{'at':2, 'delta':.5}], [{}]):
            with pytest.raises(ValueError):
                editor.render(sid, 'sound-preview', {'adjustments':invalid, 'image':card['id'],
                                                     'intro_seconds':8, 'at':1}, tmp_path/'state', 'en')
    finally:
        editor.close(sid)


@pytest.mark.parametrize('failure', ['index','source-change'])
def test_failed_navigation_or_changed_source_keeps_export_unpublished(tmp_path, monkeypatch, failure):
    from povforge import cut_review, video_index
    from povforge.gui.movie_editor import MovieEditor
    source = tmp_path/'source.mp4'
    source.write_bytes(b'original')
    monkeypatch.setattr(cut_review, 'describe', lambda *args: {'fps':10.,'duration':3.,'cuts':[]})
    def render(src, out, *args):
        out.write_bytes(b'edited')
        video_index.write(out,[])
        if failure == 'source-change':
            src.write_bytes(b'newly replaced original')
    monkeypatch.setattr(cut_review, 'render', render)
    if failure == 'index':
        monkeypatch.setattr(video_index, 'relocate', lambda *args:False)
    manager = MovieEditor()
    sid = manager.open(source,{},tmp_path/'work','ffmpeg')['id']
    with pytest.raises((ValueError,OSError)):
        manager.render(sid,'export',{'adjustments':[{'at':1,'delta':-.25}]},tmp_path/'state','en')
    assert list(tmp_path.glob('*.mp4')) == [source]
