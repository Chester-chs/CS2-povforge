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
