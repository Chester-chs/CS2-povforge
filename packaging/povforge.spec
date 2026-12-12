# PyInstaller build: one folder with PovForge.exe (app window) and povforge.exe
# (command line, povforge-cli.exe), sharing the same libraries. The names must
# differ by more than case: Windows file names ignore case. Run inside packaging:
#   pyinstaller --noconfirm povforge.spec
from pathlib import Path
from runpy import run_path
from PyInstaller.utils.win32 import versioninfo as vi
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, copy_metadata

datas = collect_data_files("povforge", includes=["director.js", "player_profiles.json", "gui/static/**/*"])
# Explorer can retain the old red P for the original ICO path. Give shortcuts a
# distinct resource path while keeping the old path valid for existing links.
datas.append((str(Path(SPECPATH).parent / "povforge/gui/static/povforge.ico"), "povforge/gui/static/brand"))
binaries = collect_dynamic_libs("demoparser2")
hidden = ["povforge.gui.server", "povforge.cli", "povforge.app", "win32timezone"]  # IShellLink.GetPath
datas += collect_data_files("webview")  # JS bridge and WebView2 managed assemblies
hidden += ["webview.platforms.winforms", "webview.platforms.edgechromium", "clr"]
for package in ("pywebview", "pythonnet", "clr_loader"):
    datas += copy_metadata(package)

# demoparser2 is a compiled extension that imports polars and pyarrow at run time
# (to build its tables), so PyInstaller can't see them: collect them explicitly.
# polars 1.3x+ keeps its compiled core in a separate _polars_runtime_* package.
for pkg in ("polars", "_polars_runtime_32", "_polars_runtime_64", "_polars_runtime_compat", "pyarrow"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += [x for x in d if not any(k in x[1].replace("\\", "/") for k in ("pyarrow/include", "pyarrow/src", "pyarrow/tests"))]
    binaries += b
    hidden += [m for m in h if ".tests" not in m]

# Read the checkout even when development dependencies were installed editable.
common = dict(pathex=[str(Path(SPECPATH).parent)], binaries=binaries, datas=datas, hiddenimports=hidden,
              excludes=["matplotlib", "IPython", "pytest", "scipy", "pyarrow.tests"],
              # code as separate .pyc files instead of one archive inside each .exe: a code
              # change then alters only the files it touches, so updates stay tiny
              noarchive=True)

a_app = Analysis(["app_main.py"], **common)
a_cli = Analysis(["cli_main.py"], **common)

app_icon = str(Path(SPECPATH).parent / "povforge/gui/static/povforge.ico")
# File Explorer, the installer, the CLI and the UI all use the same source.
version = run_path(str(Path(SPECPATH).parent / "povforge/__init__.py"))["__version__"]
parts = tuple(map(int, version.split("."))) + (0,)


def version_resource(filename):
    fields = {"FileDescription": "CS2 POVForge", "ProductName": "POVForge", "FileVersion": version,
              "ProductVersion": version, "OriginalFilename": filename}
    return vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=parts, prodvers=parts, fileType=1, flags=0),
        kids=[vi.StringFileInfo([vi.StringTable("040904B0", [vi.StringStruct(k, v) for k, v in fields.items()])]),
              vi.VarFileInfo([vi.VarStruct("Translation", [1033, 1200])])])


exe_app = EXE(PYZ(a_app.pure), a_app.scripts, [], exclude_binaries=True, name="PovForge",
              console=False, icon=app_icon, version=version_resource('PovForge.exe'))
exe_cli = EXE(PYZ(a_cli.pure), a_cli.scripts, [], exclude_binaries=True, name="povforge-cli",
              console=True, icon=app_icon, version=version_resource('povforge-cli.exe'))

COLLECT(exe_app, a_app.binaries, a_app.datas, exe_cli, a_cli.binaries, a_cli.datas, name="PovForge")
