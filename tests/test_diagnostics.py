import json


def test_diagnostics_hide_embedded_identifiers_and_structured_credentials():
    from povforge import diagnostics
    report = diagnostics.build('test', {}, {}, {'lines':[
        'Incomplete clip exec_76561198000000000_200_250',
        '{"access_token": "synthetic-placeholder"}',
        'Cookie: session=synthetic-cookie',
        'Reel source 1/2: private-match.dem.zst',
    ]})
    text = json.dumps(report)
    for value in ('76561198000000000', 'synthetic-placeholder', 'synthetic-cookie', 'private-match'):
        assert value not in text


def test_report_redacts_secrets_paths_ids_and_names(tmp_path):
    from povforge import diagnostics
    raw={'state':'error','kind':'reel','stage':'record','player':'PrivatePlayer',
         'error':r'Failed C:\Users\Chester\secret.dem',
         'lines':['api_key=very-private-key','Authorization: Bearer secret','sk-proj-private',
                  'Player 76561198000000000 PrivatePlayer','mail user@example.com',
                  'Download https://example.com/private?token=abc','Composing 1/4']}
    report=diagnostics.build('test',{'record_fps':60,'output':'private'}, {'ffmpeg':'private/path'},raw)
    text=json.dumps(report)
    for private in ('Chester','secret.dem','very-private-key','Bearer secret','sk-proj-private',
                    '76561198000000000','PrivatePlayer','user@example.com','token=abc','private/path'):
        assert private not in text
    assert 'Composing 1/4' in text and report['components']['ffmpeg'] is True
    assert report['recording']['resolution'] is None, 'not known for this task'
    path=diagnostics.write(tmp_path,report)
    assert json.loads(path.read_text(encoding='utf-8'))==report
    assert diagnostics.write(tmp_path,report)!=path


def test_everyone_in_the_video_is_hidden_and_the_real_size_is_kept(capsys):
    from povforge import diagnostics, trial
    raw={'state':'error','kind':'reel','stage':'record','player':'Reel of Anna + Bert','players':['Anna','Bert'],'frame':[2560,1440],
         'error':"Could not verify Cleo's native capture size, frame rate or start tick.",
         'lines':["Using Bert's own settings from https://prosettings.net/players/bert/",'Parsing positions and inputs for Anna ...',
                  'No published video settings for Dora; using 1920×1080 and the demo\'s observer view.',
                  'Recording Emil at 1280×960 (stretched), 60 FPS.','Dora: done','Recording co-op: match.dem, 4 POV intervals.']}
    report=diagnostics.build('test',{'record_fps':60},{},raw)
    text=json.dumps(report,ensure_ascii=False)
    assert not [name for name in ('Anna','Bert','Cleo','Dora','Emil') if name in text]
    assert report['recording']['resolution']=='2560x1440' and '1280×960 (stretched)' in text and '4 POV intervals' in text
    # Quotes are written differently in the sample's line, and a slash must not leave half a name.
    awkward=['The "Fox"','Gus / Team','Hal ... Ivy']
    trial.announce('de_mirage',3,awkward[0],'kill')
    lines=[capsys.readouterr().out.strip(),'Round 1: Gus / Team','Parsing positions and inputs for Hal ... Ivy ...',
           r'Saved C:\Users\Kim\Videos\a.mp4']
    text=json.dumps(diagnostics.build('test',{},{},{'player':'C','players':awkward[:2],'lines':lines}),ensure_ascii=False)
    assert not [part for part in ('Fox','Gus','Team','Hal','Ivy','Kim') if part in text] and 'de_mirage' in text


def test_demo_read_and_reuse_lines_hide_filenames_without_removing_clip_counts():
    from povforge import diagnostics
    lines = ["Reading Private player 01.dem.gz ...", "Using the earlier reading of Team (2).dem (12 clips)",
             "Reading Private player 02.dem.zst ...", "Reading demo scoreboard ..."]
    report = diagnostics.build("test", {}, {}, {"lines": lines})
    assert report["job"]["recent_log"] == [
        "Reading [demo] ...", "Using the earlier reading of [demo] (12 clips)",
        "Reading [demo] ...", "Reading demo scoreboard ...",
    ]
