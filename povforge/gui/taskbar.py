"""Keep Windows taskbar grouping stable across upgrades and icon changes."""
import ctypes
from pathlib import Path
import sys


# The two installer shortcuts in packaging/povforge.iss must use the same ID.
APP_ID = "ChesterChs.PovForge"


def _upgrade_shortcut(path: Path, exe: Path) -> None:
    """Incremental updates skip Inno. Only migrate its unmodified shortcuts."""
    import pythoncom
    from win32com.propsys import propsys, pscon
    from win32com.shell import shell

    if not path.is_file() or path.is_symlink():
        return
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                      shell.IID_IShellLink)
    file = link.QueryInterface(pythoncom.IID_IPersistFile)
    file.Load(str(path), 2)  # STGM_READWRITE allows setting the shortcut property.
    icon, index = link.GetIconLocation()
    expected = exe.parent / "_internal/povforge/gui/static/povforge.ico"
    # SLGP_RAWPATH reads the stored target without resolving or launching it.
    if (Path(icon) != expected or index != 0 or link.GetArguments()
            or Path(link.GetPath(4)[0]) != exe):
        return
    props = link.QueryInterface(propsys.IID_IPropertyStore)
    key = pscon.PKEY_AppUserModel_ID
    app_id = props.GetValue(key).GetValue()
    replacement = expected.parent / "brand" / expected.name
    if app_id not in (None, "", APP_ID) or not replacement.is_file():
        return
    link.SetIconLocation(str(replacement), 0)
    props.SetValue(key, propsys.PROPVARIANTType(APP_ID, pythoncom.VT_LPWSTR))
    file.Save(str(path), True)


def configure() -> None:
    """Called on the main thread before creating the first window."""
    if sys.platform != "win32":
        return
    try:
        set_id = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        set_id.argtypes = (ctypes.c_wchar_p,)
        if set_id(APP_ID) != 0:
            print("Windows could not set the taskbar application ID.", flush=True)
            return
        exe = Path(sys.executable)
        if (not getattr(sys, "frozen", False) or exe.name.lower() != "povforge.exe"
                or not (exe.parent / "unins000.exe").is_file()):
            return
        from win32com.shell import shell, shellcon
        for folder in (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_PROGRAMS):
            try:
                path = Path(shell.SHGetFolderPath(0, folder, 0, 0)) / "PovForge.lnk"
                _upgrade_shortcut(path, exe)
            except Exception as exc:
                print(f"Skipping unavailable Windows shortcut: {exc}", flush=True)
    except Exception as exc:
        # A read-only or unavailable shell should never block launching the app.
        print(f"Taskbar setup unavailable: {exc}", flush=True)
