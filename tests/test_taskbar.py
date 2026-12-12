"""Only installer-owned shortcuts take on the new taskbar identity."""
from pathlib import Path
import sys

import pytest

from povforge.gui import taskbar


def test_shortcuts_identify_the_same_application_as_the_window():
    source = Path(__file__).resolve().parents[1] / "packaging/povforge.iss"
    icons = [s for s in source.read_text(encoding="utf-8").splitlines() if s.startswith('Name: "{auto')]
    assert len(icons) == 2
    assert all(f'AppUserModelID: "{taskbar.APP_ID}"' in s for s in icons)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shell links")
@pytest.mark.parametrize("case", ["installer", "custom-icon", "other-program", "arguments", "custom-id"])
def test_incremental_update_migrates_only_standard_shortcuts(tmp_path, case):
    import pythoncom
    from win32com.propsys import propsys, pscon
    from win32com.shell import shell

    def new_link():
        return pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)

    exe = tmp_path / "PovForge.exe"
    path = tmp_path / "PovForge.lnk"
    icon = tmp_path / "_internal/povforge/gui/static/povforge.ico"
    taskbar._upgrade_shortcut(path, exe)
    assert not path.exists()
    link = new_link()
    link.SetPath(str(tmp_path / "other.exe" if case == "other-program" else exe))
    link.SetIconLocation(str(tmp_path / "other.ico" if case == "custom-icon" else icon), 0)
    link.SetDescription("POVForge shortcut")
    key = pscon.PKEY_AppUserModel_ID
    if case == "arguments":
        link.SetArguments("--help")
    if case == "custom-id":
        props = link.QueryInterface(propsys.IID_IPropertyStore)
        props.SetValue(key, propsys.PROPVARIANTType("Custom.Group", pythoncom.VT_LPWSTR))
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), True)
    before = path.read_bytes()
    taskbar._upgrade_shortcut(path, exe)
    after = path.read_bytes()
    if case != "installer":
        assert before == after
    else:
        loaded = new_link()
        loaded.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
        assert loaded.QueryInterface(propsys.IID_IPropertyStore).GetValue(key).GetValue() == taskbar.APP_ID
        assert loaded.GetDescription() == "POVForge shortcut"
        taskbar._upgrade_shortcut(path, exe)
        assert path.read_bytes() == after
