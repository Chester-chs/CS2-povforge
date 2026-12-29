import json
import os

from test_gui_security import http_app,session_token


def test_player_handle_cannot_follow_a_same_size_replacement(tmp_path):
    from povforge.library_player import LibraryPlayer
    source = tmp_path / 'movie.mp4'
    source.write_bytes(b'first')
    player = LibraryPlayer()
    key = player.open(source, [{'path':str(source)}])['src'].split('=')[1]
    assert player.get(key) == source
    other = tmp_path / 'new.mp4'
    other.write_bytes(b'other')
    stamp = source.stat().st_mtime_ns
    os.utime(other, ns=(stamp, stamp))
    other.replace(source)
    assert player.get(key) is None


def test_player_streams_only_library_videos_with_opaque_ids_and_ranges(http_app,monkeypatch,tmp_path):
    from povforge import video_index as vi
    from povforge.gui import server
    app,output,authority,request=http_app
    monkeypatch.setenv('POVFORGE_STATE',str(tmp_path/'state'))
    video=output/'clip.mp4';video.write_bytes(b'0123456789')
    vi.write(video,[{'at':1,'kind':'kill','round':2,'weapon':'awp'}])
    headers={'Origin':'http://'+authority,'X-Povforge-Token':session_token(request)}
    body=json.dumps({'path':str(video)})
    assert request('/api/library/play','POST',{},body)[0]==403
    status,payload=request('/api/library/play','POST',headers,body)
    assert status==200
    data=json.loads(payload);src=data['src']
    assert str(video) not in src and data['events'][0]['weapon']=='awp'
    assert request(src,headers={'Range':'bytes=2-5'})==(206,b'2345')
    assert request(src,headers={'Range':'bytes=-3'})==(206,b'789')
    assert request(src,headers={'Range':'bytes=99-100'})[0]==416
    assert request(src,headers={'Host':'evil.example'})[0]==403
    assert request('/api/library/video?id=guessed')[0]==404
    outside=tmp_path/'outside.mp4';outside.write_bytes(b'private')
    assert request('/api/library/play','POST',headers,json.dumps({'path':str(outside)}))[0]==404
    assert request('/api/library/video?path='+str(outside))[0]==404
    video.write_bytes(b'changed')
    assert request(src)[0]==404
