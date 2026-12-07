"""Project settings that nothing else would notice drifting."""

import io
import re
import tomllib
import zipfile
from pathlib import Path

import povforge

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_declared_once_in_the_package():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in project["project"], "a second copy of the version can fall behind"
    assert "version" in project["project"]["dynamic"]
    assert project["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "povforge.__version__"}
    assert re.fullmatch(r"\d+\.\d+\.\d+", povforge.__version__)
    # The release workflow and the installer read the same line.
    declared = re.findall(r'(?m)^__version__ = "(.+)"$', (ROOT / "povforge/__init__.py").read_text(encoding="utf-8"))
    assert declared == [povforge.__version__]


def test_release_notes_are_for_the_declared_version():
    first = (ROOT / "packaging/RELEASE_NOTES.md").read_text(encoding="utf-8").splitlines()[0]
    assert first == f"## PovForge v{povforge.__version__}"


def test_installer_functions_can_be_replaced_in_one_place_only():
    """A test that replaced server.run_installer would leave the real one in use."""
    from povforge.gui import server, updater
    for name in ("latest_release", "can_self_update", "run_installer"):
        assert hasattr(updater, name) and not hasattr(server, name), name


def test_page_starts_from_the_cut_rules_the_recording_side_uses():
    """The page estimates a reel with these numbers until /api/state answers with the same ones."""
    import json

    from povforge import cut_rules, effects
    from povforge.config import HighlightSettings
    script = (ROOT / "povforge/gui/static/app.js").read_text(encoding="utf-8")
    copies = re.findall(r"(?m)^\s*cutRules: (\{.*\}),$", script)
    assert len(copies) == 1
    assert json.loads(copies[0]) == cut_rules.for_page()
    assert effects.PACES is cut_rules.PACES
    assert (HighlightSettings().before, HighlightSettings().after) == (cut_rules.BEFORE, cut_rules.AFTER)
    for stale in ("[5,3]", "tight:[2,.8]", "c.k >= 3", "kill + 2)"):
        assert stale not in script, f"{stale} is written out again instead of read from cutRules"


def test_page_texts_have_the_same_keys_in_both_languages():
    import shutil
    import subprocess

    import pytest
    if not shutil.which("node"):
        pytest.skip("Node required")
    program = ("const fs=require('fs'),vm=require('vm');const box={};"
               "vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8')+';this.T=TEXT',box);"
               "const zh=Object.keys(box.T.zh),en=Object.keys(box.T.en);"
               "const odd=zh.filter(k=>!(k in box.T.en)).concat(en.filter(k=>!(k in box.T.zh)));"
               "if(odd.length||!zh.length){console.error('only in one language: '+odd.join(', '));process.exit(1)}")
    result = subprocess.run(["node", "-e", program, str(ROOT / "povforge/gui/static/text.js")],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    page = (ROOT / "povforge/gui/static/index.html").read_text(encoding="utf-8")
    assert page.index('src="/static/text.js"') < page.index('src="/static/app.js"')


def test_zip_trailer_reader_used_for_archive_limits_still_exists():
    """match_archives bounds a ZIP's directory through zipfile's private trailer reader
    before ZipFile loads it. A Python release that drops or reorders it must fail here,
    not when a user imports a tournament archive."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as pack:
        pack.writestr("a.dem", b"x")
        pack.writestr("b.dem", b"y")
    directory_size = sum(46 + len(name) for name in ("a.dem", "b.dem"))
    data.seek(0)
    end = zipfile._EndRecData(data)
    assert end is not None
    assert end[zipfile._ECD_ENTRIES_TOTAL] == 2
    assert end[zipfile._ECD_SIZE] == directory_size
