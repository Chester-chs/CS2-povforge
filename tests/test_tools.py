import zipfile

import pytest

from povforge import tools


def test_hlae_url_from_tag():
    assert tools._hlae_url_for("v2.192.8").endswith("/download/v2.192.8/hlae_2_192_8.zip")


def test_old_official_hlae_needs_an_update(tmp_path):
    exe = tmp_path / 'HLAE.exe'
    for version, compatible in [('2.192.8', False), ('2.193.2', True), ('3.0.0', True)]:
        exe.with_name('changelog.xml').write_text(f'<release><name>HLAE</name>\n<version>{version}</version>')
        assert tools.compatible_hlae(exe) is compatible


def test_extract_strips_the_top_folder(tmp_path):
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("ffmpeg-build/bin/ffmpeg.exe", "x")
    tools._extract(z, tmp_path / "ffmpeg", strip_top=True)
    assert (tmp_path / "ffmpeg" / "bin" / "ffmpeg.exe").read_text() == "x"


@pytest.mark.parametrize("entry", ["../evil.txt", r"..\evil.txt", "C:/evil.txt", "/evil.txt",
                                   r"\\host\share\evil.txt", "file:evil.txt", "folder./evil.txt", "bin/tool?.exe"])
def test_extract_refuses_paths_outside_the_folder(tmp_path, entry):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr(entry, "x")
    with pytest.raises(RuntimeError):
        tools._extract(z, tmp_path / "out", strip_top=False)
    assert not (tmp_path / "evil.txt").exists()


def test_extract_does_not_merge_distinct_members_on_windows(tmp_path):
    target = tmp_path / "tool"
    target.mkdir()
    (target / "keep").write_bytes(b"prior")
    archive = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("bin/Tool.exe", "first")
        z.writestr("bin/tool.exe", "second")
    with pytest.raises(RuntimeError, match="Unsafe"):
        tools._extract(archive, target, strip_top=False)
    assert (target / "keep").read_bytes() == b"prior"


def test_install_directory_collision_leaves_personal_file_in_place(tmp_path):
    prior = tmp_path / "tool"
    prior.write_bytes(b"personal file")
    archive = tmp_path / "tool.zip"
    with zipfile.ZipFile(archive, "w") as f:
        f.writestr("file.txt", "fixture")
    with pytest.raises(RuntimeError):
        tools._extract(archive, prior, strip_top=False)
    assert prior.read_bytes() == b"personal file"


def test_device_names_are_rejected_before_component_extraction(tmp_path, monkeypatch):
    archive = tmp_path / "tool.zip"
    with zipfile.ZipFile(archive, "w") as f:
        f.writestr("folder/NUL.txt", "fixture")
    monkeypatch.setattr(zipfile.ZipFile, "extractall", lambda *_: pytest.fail("unexpected extraction"))
    with pytest.raises(RuntimeError, match="Unsafe"):
        tools._extract(archive, tmp_path / "tool", strip_top=False)


def test_downloaded_ffmpeg_is_used_when_none_on_path(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    monkeypatch.setattr(tools.shutil, "which", lambda name: None)
    monkeypatch.setattr(tools, "_usual_ffmpeg_places", lambda: [])
    assert tools.find_ffmpeg() is None
    tools.ffmpeg_exe().parent.mkdir(parents=True)
    tools.ffmpeg_exe().write_text("")
    assert tools.find_ffmpeg() == str(tools.ffmpeg_exe())


def test_bundled_ffmpeg_comes_first_in_the_packaged_app(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    monkeypatch.setattr(tools.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    app = tmp_path / "PovForge"
    (app / "ffmpeg").mkdir(parents=True)
    (app / "ffmpeg" / "ffmpeg.exe").write_text("")
    monkeypatch.setattr(tools.sys, "executable", str(app / "PovForge.exe"))
    assert tools.find_ffmpeg() == "/usr/bin/ffmpeg"  # running from source: no bundle
    monkeypatch.setattr(tools.sys, "frozen", True, raising=False)
    assert tools.find_ffmpeg() == str((app / "ffmpeg" / "ffmpeg.exe").resolve())
    assert tools.find_ffmpeg("D:/my/ffmpeg.exe") == str((app / "ffmpeg" / "ffmpeg.exe").resolve())  # missing path ignored
