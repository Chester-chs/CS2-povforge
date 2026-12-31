"""In-memory GitHub responses and dummy files only. No component is downloaded or executed."""

import hashlib
import io
import json
import math
import os
import subprocess
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import style, tools
from povforge.commentary import inputs


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _release(tag, url, data):
    return {"tag_name": tag, "draft": False, "prerelease": False, "assets": [
        {"name": url.rsplit("/", 1)[1], "browser_download_url": url, "state": "uploaded",
         "digest": "sha256:" + _sha(data)}]}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    monkeypatch.setattr(tools, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(tools, "_ytdlp_release", None)
    monkeypatch.setattr(tools, "_get", lambda *a: pytest.fail("unexpected network request"))
    monkeypatch.setattr(tools, "_download", lambda *a: pytest.fail("unexpected download"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("unexpected execution"))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected execution"))


def _serve(monkeypatch, api, release):
    def metadata(url, accept):
        assert url == api and accept == "application/vnd.github+json"
        return io.BytesIO(json.dumps(release).encode())
    monkeypatch.setattr(tools, "_get", metadata)


def _provide(monkeypatch, url, data):
    def download(actual, path, what, progress):
        assert actual == url
        assert not path.exists()
        path.write_bytes(data)
    monkeypatch.setattr(tools, "_download", download)


@pytest.mark.parametrize("problem", [
    "missing", "malformed", "wrong-algorithm", "mismatch-pin", "wrong-origin", "wrong-name",
    "wrong-tag", "older", "draft", "prerelease", "multiple", "incomplete", "untrusted-tag",
])
def test_hlae_rejects_invalid_release_before_download(monkeypatch, problem):
    tag = tools.HLAE_KNOWN_TAG
    release = _release(tag, tools._hlae_url_for(tag), b"dummy")
    asset = release["assets"][0]
    asset["digest"] = "sha256:" + tools.HLAE_SHA256
    if problem == "missing":
        del asset["digest"]
    elif problem == "malformed":
        asset["digest"] = "sha256:abc"
    elif problem == "wrong-algorithm":
        asset["digest"] = "sha512:" + tools.HLAE_SHA256
    elif problem == "mismatch-pin":
        asset["digest"] = "sha256:" + "0" * 64
    elif problem == "wrong-origin":
        asset["browser_download_url"] = asset["browser_download_url"].replace("github.com", "github.com.invalid")
    elif problem == "wrong-name":
        asset["name"] = "hlae_other.zip"
    elif problem == "wrong-tag":
        release["tag_name"] = "v3.0.0"
    elif problem == "older":
        release = _release("v2.193.2", tools._hlae_url_for("v2.193.2"), b"dummy")
    elif problem in ("draft", "prerelease"):
        release[problem] = True
    elif problem == "multiple":
        release["assets"].append(asset.copy())
    elif problem == "incomplete":
        asset["state"] = "starter"
    else:
        release = _release("v3.0.0/../other", tools._hlae_url_for("v3.0.0/../other"), b"dummy")
    _serve(monkeypatch, tools.HLAE_API, release)
    with pytest.raises(RuntimeError, match="SHA-256"):
        tools.install_hlae()
    assert not tools.hlae_exe().exists()


@pytest.mark.parametrize("url", [
    "http://release-assets.githubusercontent.com/file",
    "https://release-assets.githubusercontent.com.invalid/file",
    "https://github.com@example.invalid/file",
    "https://example.invalid/file",
])
def test_redirect_is_rejected_before_contacting_another_host(url):
    req = urllib.request.Request(tools.FFMPEG_URL)
    with pytest.raises(RuntimeError, match="redirect"):
        tools._ReleaseRedirect().redirect_request(req, None, 302, "Found", {}, url)


def test_only_assets_follow_github_cdn_redirects():
    cdn = "https://release-assets.githubusercontent.com/github-production-release-asset/file"
    handler = tools._ReleaseRedirect()
    redirected = handler.redirect_request(urllib.request.Request(tools.FFMPEG_URL), None, 302, "Found", {}, cdn)
    assert redirected.full_url == cdn
    with pytest.raises(RuntimeError, match="redirect"):
        handler.redirect_request(urllib.request.Request(tools.HLAE_API), None, 302, "Found", {}, cdn)


@pytest.mark.parametrize("kind", ["hlae", "ffmpeg"])
@pytest.mark.parametrize("problem", ["checksum", "missing-file", "bad-zip", "rename", "ok"])
def test_archive_must_be_verified_and_complete_before_replacing_install(monkeypatch, kind, problem):
    if kind == "hlae":
        install, exe = tools.install_hlae, tools.hlae_exe()
        files = {"HLAE.exe": b"new", "lib.dll": b"library"}
        url = tools._hlae_url_for("v3.0.0")
    else:
        install, exe = tools.install_ffmpeg, tools.ffmpeg_exe()
        files = {"build/bin/ffmpeg.exe": b"new", "build/bin/ffprobe.exe": b"probe", "build/bin/ffplay.exe": b"play"}
        url = tools.FFMPEG_URL
        assert url.startswith("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-")
    if problem == "missing-file":
        del files["HLAE.exe" if kind == "hlae" else "build/bin/ffprobe.exe"]
    data = b"damaged" if problem == "bad-zip" else _zip(files)
    if kind == "hlae":
        _serve(monkeypatch, tools.HLAE_API, _release("v3.0.0", url, data))
    else:
        monkeypatch.setattr(tools, "FFMPEG_SHA256", _sha(data))
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"old")
    previous = exe.with_name("old-library.dll")
    previous.write_bytes(b"keep")
    _provide(monkeypatch, url, data + b"corrupted" if problem == "checksum" else data)
    if problem == "checksum":
        monkeypatch.setattr(tools, "_extract", lambda *a, **kw: pytest.fail("extraction before verification"))
    if problem == "rename":
        rename = Path.rename
        def fail_once(src, dest):
            if dest == tools.tools_dir() / kind and not src.name.startswith("."):
                raise PermissionError("locked target")
            return rename(src, dest)
        monkeypatch.setattr(Path, "rename", fail_once)
    if problem == "ok":
        assert install() == exe
        assert exe.read_bytes() == b"new"
        assert not previous.exists()
        if kind == "ffmpeg":
            assert exe.with_name("ffprobe.exe").read_bytes() == b"probe"
            assert not exe.with_name("ffplay.exe").exists()
    else:
        error = {"bad-zip": zipfile.BadZipFile, "rename": PermissionError}.get(problem, RuntimeError)
        with pytest.raises(error, match="SHA-256" if problem == "checksum" else None):
            install()
        assert exe.read_bytes() == b"old" and previous.read_bytes() == b"keep"
    assert list(tools.tools_dir().iterdir()) == [tools.tools_dir() / kind]


def test_rate_limited_first_install_uses_only_known_pinned_hlae(monkeypatch):
    def offline(*args):
        raise OSError("no API")
    monkeypatch.setattr(tools, "_get", offline)
    _provide(monkeypatch, tools._hlae_url_for(tools.HLAE_KNOWN_TAG), b"fake")
    with pytest.raises(RuntimeError, match="SHA-256"):
        tools.install_hlae()
    assert not tools.hlae_exe().exists()


def test_unknown_ffmpeg_download_origin_is_rejected(monkeypatch):
    monkeypatch.setattr(tools, "FFMPEG_URL", "https://example.invalid/ffmpeg.zip")
    with pytest.raises(RuntimeError, match="address"):
        tools.install_ffmpeg()


@pytest.mark.parametrize("cause", ["network", "metadata", "replaced", "unchanged"])
def test_ytdlp_weekly_check_only_marks_verified_success(monkeypatch, cause):
    exe = tools.ytdlp_exe()
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"prior")
    os.utime(exe, (1, 1))
    monkeypatch.setattr(tools, "YTDLP_SHA256", _sha(b"prior"))
    tag = tools.YTDLP_KNOWN_TAG
    release = _release(tag, tools._ytdlp_url_for(tag), b"prior")

    def metadata(*args):
        if cause == "network":
            raise OSError("offline")
        if cause == "metadata":
            return io.BytesIO(b"invalid")
        if cause == "replaced":
            exe.write_bytes(b"other")
            os.utime(exe, (1, 1))
        return io.BytesIO(json.dumps(release).encode())

    monkeypatch.setattr(tools, "_get", metadata)
    if cause == "unchanged":
        assert tools.find_ytdlp() == [str(exe)]
        assert exe.stat().st_mtime > 1
    else:
        with pytest.raises(RuntimeError):
            tools.find_ytdlp()
        assert exe.stat().st_mtime == 1
    assert exe.read_bytes() == (b"other" if cause == "replaced" else b"prior")


@pytest.mark.parametrize(("age_ns", "refresh"), [
    (0, False),
    (-1, True),
    (7 * 86400 * 1_000_000_000 - 1, False),
    (7 * 86400 * 1_000_000_000, True),
])
def test_verified_ytdlp_cache_uses_exact_file_age(monkeypatch, age_ns, refresh):
    exe = tools.ytdlp_exe()
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"verified build")
    st = exe.stat()
    now = st.st_mtime_ns + age_ns
    # CPython on Windows can report the same instant one float step earlier
    # via time.time() than via stat().st_mtime, just after replacing a file.
    seconds = math.nextafter(st.st_mtime, -math.inf) if age_ns == 0 else now / 1e9
    monkeypatch.setattr(tools, "time", SimpleNamespace(time=lambda: seconds, time_ns=lambda: now))
    monkeypatch.setattr(tools, "YTDLP_SHA256", _sha(exe.read_bytes()))
    calls = []

    def metadata(api, accept):
        calls.append(api)
        tag = tools.YTDLP_KNOWN_TAG
        release = _release(tag, tools._ytdlp_url_for(tag), exe.read_bytes())
        return io.BytesIO(json.dumps(release).encode())

    monkeypatch.setattr(tools, "_get", metadata)
    assert tools.find_ytdlp() == [str(exe)]
    assert calls == ([tools.YTDLP_API] if refresh else [])


def test_ytdlp_verified_first_download_cached_recheck_and_weekly_update(monkeypatch):
    exe = tools.ytdlp_exe()
    url = tools._ytdlp_url_for("2027.01.01")
    _serve(monkeypatch, tools.YTDLP_API, _release("2027.01.01", url, b"first"))
    _provide(monkeypatch, url, b"first")
    assert tools.find_ytdlp() == [str(exe)]
    assert exe.read_bytes() == b"first"
    monkeypatch.setattr(tools, "_get", lambda *a: pytest.fail("unexpected release lookup"))
    monkeypatch.setattr(tools, "_download", lambda *a: pytest.fail("unexpected repeated download"))
    assert tools.find_ytdlp() == [str(exe)]
    os.utime(exe, (1, 1))
    newer = tools._ytdlp_url_for("2027.01.02")
    _serve(monkeypatch, tools.YTDLP_API, _release("2027.01.02", newer, b"second"))
    _provide(monkeypatch, newer, b"second")
    assert tools.find_ytdlp() == [str(exe)]
    assert exe.read_bytes() == b"second"
    exe.write_bytes(b"forged")
    _provide(monkeypatch, newer, b"bad")
    with pytest.raises(RuntimeError, match="SHA-256"):
        tools.find_ytdlp()
    assert list(tools.tools_dir().iterdir()) == [exe]


@pytest.mark.parametrize("caller", ["style", "commentary"])
@pytest.mark.parametrize("prior", ["none", "legacy", "weekly"])
def test_ytdlp_checksum_failure_never_executes_or_overwrites(monkeypatch, tmp_path, caller, prior):
    exe = tools.ytdlp_exe()
    if prior != "none":
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"old")
        if prior == "weekly":
            monkeypatch.setattr(tools, "YTDLP_SHA256", _sha(b"old"))
            os.utime(exe, (1, 1))
    url = tools._ytdlp_url_for("2027.01.01")
    _serve(monkeypatch, tools.YTDLP_API, _release("2027.01.01", url, b"new"))
    _provide(monkeypatch, url, b"bad")
    link = "https://www.bilibili.com/video/BV1234567890/"
    with pytest.raises(RuntimeError, match="SHA-256"):
        if caller == "style":
            style.fetch(link, tmp_path / "style")
        else:
            inputs._formats(link)
    if prior == "none":
        assert not list(tools.tools_dir().iterdir())
    else:
        assert list(tools.tools_dir().iterdir()) == [exe]
        assert exe.read_bytes() == b"old"
        if prior == "weekly":
            assert exe.stat().st_mtime == 1


def test_style_disables_saved_credentials_config_plugins_and_input_flags(tmp_path, monkeypatch):
    fake = tmp_path / "ref.mp4"
    fake.write_bytes(b"dummy")
    monkeypatch.setattr(tools, "find_ytdlp", lambda progress: ["verified-downloader"])
    def run(cmd, **kwargs):
        assert cmd[0] == "verified-downloader" and cmd[-2:] == ["--", "https://example.invalid/video"]
        assert {"--ignore-config", "--no-plugin-dirs", "--no-playlist", "--no-cache-dir",
                "--no-cookies", "--no-cookies-from-browser"} <= set(cmd)
        assert kwargs["stdin"] == subprocess.DEVNULL
        return SimpleNamespace(stdout=["title:example", f"file:{fake}"], wait=lambda: 0)
    monkeypatch.setattr(subprocess, "Popen", run)
    assert style.fetch("https://example.invalid/video", tmp_path) == (fake, "example")
