import json

from povforge import hlae


def test_quality_change_preserves_old_takes_without_reusing_them(tmp_path):
    job = tmp_path / 'job'
    (job / 'clips').mkdir(parents=True)
    (job / 'clips' / 'clip_000.mp4').write_bytes(b'old 60 fps take')
    (job / 'plan.json').write_text('analysis stays')
    (job / 'recorded.json').write_text('{"r01": 10}')
    settings = hlae.RecordSettings(width=2560, height=1440, fps=120)
    assert not hlae.quality_matches(job, settings)
    hlae.prepare_quality_cache(job, settings)
    assert not (job / 'clips' / 'clip_000.mp4').exists()
    assert (job / 'plan.json').read_text() == 'analysis stays'
    assert [p.read_bytes() for p in (job / 'previous-quality').rglob('clip_000.mp4')] == [b'old 60 fps take']
    assert hlae.quality_matches(job, settings)
    (job / 'clips').mkdir(exist_ok=True)
    (job / 'clips' / 'clip_000.mp4').write_bytes(b'new take')
    hlae.prepare_quality_cache(job, settings)
    assert (job / 'clips' / 'clip_000.mp4').read_bytes() == b'new take'


def test_legacy_and_startup_only_radar_takes_require_new_footage(tmp_path):
    settings = hlae.RecordSettings()
    assert not hlae.quality_matches(tmp_path, settings)
    (tmp_path / 'record-quality.json').write_text(json.dumps(
        {'width': 1920, 'height': 1080, 'fps': 60, 'native_radar': True}))
    paths = ('clips/clip_000.mp4', 'shots/victim.mp4', 'parts/part_000.mp4',
             'overlays/r01.mov', 'shot-cuts.json')
    for name in paths:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'old')
    assert not hlae.quality_matches(tmp_path, settings)
    hlae.prepare_quality_cache(tmp_path, settings)
    archive, = (tmp_path / 'previous-quality').iterdir()
    for name in paths:
        assert (archive / name).read_bytes() == b'old'
        assert not (tmp_path / name).exists()
    assert hlae.quality_matches(tmp_path, settings)
    assert not hlae.quality_matches(tmp_path, settings, placeholder=True)


def test_corrupt_quality_metadata_is_not_reused(tmp_path):
    (tmp_path / 'record-quality.json').write_text('broken')
    assert not hlae.quality_matches(tmp_path, hlae.RecordSettings())
