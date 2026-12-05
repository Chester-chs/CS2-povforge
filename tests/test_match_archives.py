import stat
import struct
import zlib
import zipfile

import pytest

from povforge import match_archives as archives


DEMO = b'PBDEMS2\x00'


def stored_rar(path, files):
    # RAR 4 stored entries let the system reader run without a proprietary writer.
    def header(data):
        return struct.pack('<H', zlib.crc32(data) & 0xffff) + data

    with path.open('wb') as stream:
        stream.write(b'Rar!\x1a\x07\x00')
        stream.write(header(struct.pack('<BHHHI', 0x73, 0, 13, 0, 0)))
        for name, data in files:
            encoded = name.encode('ascii')
            info = struct.pack('<BHHIIBIIBBHI', 0x74, 0x8000, 32 + len(encoded),
                               len(data), len(data), 3, zlib.crc32(data), 0, 20,
                               0x30, len(encoded), stat.S_IFREG | 0o644)
            stream.write(header(info + encoded) + data)
        stream.write(header(struct.pack('<BHH', 0x7b, 0x4000, 7)))


@pytest.mark.parametrize('extension', ['zip', 'rar'])
def test_extracts_regular_demos_with_nested_colliding_names(tmp_path, extension):
    if extension == 'rar' and archives._bsd_tar() is None:
        pytest.skip('bsdtar unavailable')
    source = tmp_path / f'event series.{extension}'
    entries = [('set 1/map.dem', DEMO + b'first'), ('set 2/map.dem', DEMO + b'second'),
               ('third MAP.DEM', DEMO + b'third'), ('read me.txt', b'info')]
    if extension == 'rar':
        stored_rar(source, entries)
    else:
        with zipfile.ZipFile(source, 'w') as pack:
            for name, data in entries:
                pack.writestr(name, data)
    out = tmp_path / 'out'
    out.mkdir()
    result = archives.extract_match_archive(source, out)
    assert [p.name for p in result] == ['map.dem', 'map.dem', 'third MAP.DEM']
    assert [p.read_bytes() for p in result] == [entry[1] for entry in entries[:3]]
    assert all(p.is_relative_to(out) for p in result)


def test_zip_ignores_unsafe_names_links_and_non_demo_files(tmp_path):
    source, out = tmp_path / 'mixed.zip', tmp_path / 'out'
    out.mkdir()
    link = zipfile.ZipInfo('linked.dem')
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(source, 'w') as pack:
        for name in ['../elsewhere.dem', 'd:/outside.dem', 'stream:demo.dem', 'NUL.dem']:
            pack.writestr(name, DEMO + b'ignored')
        pack.writestr(link, '../elsewhere.dem')
        reparse = zipfile.ZipInfo('reparse-point.dem')
        reparse.create_system = 0
        reparse.external_attr = 0x400
        pack.writestr(reparse, DEMO + b'ignored')
        pack.writestr('notes.txt', 'not a demo')
        pack.writestr('赛事/地图.dem', DEMO + b'ok')
    assert [p.name for p in archives.extract_match_archive(source, out)] == ['地图.dem']
    assert not (tmp_path / 'elsewhere.dem').exists()


def test_empty_bad_and_oversized_packs(tmp_path, monkeypatch):
    out, source = tmp_path / 'out', tmp_path / 'test.zip'
    out.mkdir()
    with zipfile.ZipFile(source, 'w') as pack:
        pack.writestr('readme.txt', b'hello')
    assert archives.extract_match_archive(source, out) == []
    source.write_bytes(b'incomplete data')
    with pytest.raises(archives.ArchiveError):
        archives.extract_match_archive(source, out)
    with zipfile.ZipFile(source, 'w', zipfile.ZIP_DEFLATED) as pack:
        pack.writestr('large.dem', DEMO + b'x' * 10000)
    monkeypatch.setattr(archives, 'MAX_DEMO_BYTES', 128)
    with pytest.raises(archives.ArchiveError):
        archives.extract_match_archive(source, out)
    assert not list(out.rglob('*.dem'))


def test_partial_rar_is_not_reported_as_an_empty_pack(tmp_path):
    if archives._bsd_tar() is None:
        pytest.skip('bsdtar unavailable')
    source = tmp_path / 'partial.rar'
    stored_rar(source, [('first.dem', DEMO + b'contents'), ('second.dem', DEMO + bytes(128))])
    source.write_bytes(source.read_bytes()[:-100])
    out = tmp_path / 'staging'
    out.mkdir()
    with pytest.raises(archives.ArchiveError):
        archives.extract_match_archive(source, out)
