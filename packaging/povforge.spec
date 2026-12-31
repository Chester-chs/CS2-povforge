# PyInstaller build: one folder with PovForge.exe (app window) and povforge.exe
# (command line, povforge-cli.exe), sharing the same libraries. The names must
# differ by more than case: Windows file names ignore case. Run inside packaging:
#   pyinstaller --noconfirm povforge.spec
from pathlib import Path
from runpy import run_path
from PyInstaller.utils.win32 import versioninfo as vi
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, copy_metadata

bundle = run_path(str(Path(SPECPATH) / "bundle.py"))

datas = collect_data_files("povforge", includes=["director.js", "landing_director.js", "player_profiles.json", "gui/static/**/*"])
# Explorer can retain the old red P for the original ICO path. Give shortcuts a
# distinct resource path while keeping the old path valid for existing links.
datas.append((str(Path(SPECPATH).parent / "povforge/gui/static/povforge.ico"), "povforge/gui/static/brand"))
binaries = collect_dynamic_libs("demoparser2")
hidden = ["povforge.gui.server", "povforge.cli", "povforge.app", "win32timezone"]  # IShellLink.GetPath
datas += collect_data_files("webview")  # JS bridge and WebView2 managed assemblies
hidden += ["webview.platforms.winforms", "webview.platforms.edgechromium", "clr"]
for package in ("pywebview", "pythonnet", "clr_loader", "openai", "anthropic"):
    datas += copy_metadata(package)

# RapidOCR resolves its entry point dynamically and reads YAML and ONNX files
# relative to __file__. PyInstaller's cv2, shapely and onnxruntime hooks gather
# their extension modules and DLLs. Hidden imports do not load them on startup.
hidden += ["rapidocr.main", "cv2", "onnxruntime", "voxlock"]
datas += collect_data_files("rapidocr", includes=["**/*.yaml", "models/*.onnx"])
datas += collect_data_files("onnxruntime", includes=["LICENSE", "ThirdPartyNotices.txt"])
datas += collect_data_files("cv2", includes=["LICENSE*.txt"])
datas.append((str(Path(SPECPATH).parent / "THIRD_PARTY_NOTICES.md"), "."))
for package in ("rapidocr", "voxlock", "requests", "shapely", "pyclipper", "omegaconf",
                "PyYAML", "colorlog", "six", "tqdm"):
    datas += copy_metadata(package)  # wheel licences, including GEOS

# demoparser2 is a compiled extension that imports polars and pyarrow at run time
# (to build its tables), so PyInstaller can't see them: collect them explicitly.
# polars 1.3x+ keeps its compiled core in a separate _polars_runtime_* package.
polars_packages = ("polars", "_polars_runtime_32", "_polars_runtime_64", "_polars_runtime_compat")
for pkg in polars_packages:
    d, b, h = collect_all(pkg, include_py_files=False)
    datas += d
    binaries += b
    hidden += [m for m in h if ".tests" not in m]
# PyInstaller's PyArrow hook already collects its submodules and libraries.
hidden += ["pyarrow", "pyarrow.compute", "pyarrow.pandas_compat"]
datas += copy_metadata("pyarrow")

# Read the checkout even when development dependencies were installed editable.
common = dict(pathex=[str(Path(SPECPATH).parent)], binaries=binaries, datas=datas, hiddenimports=hidden,
              # Prior installers included .py alongside .pyc. A full upgrade
              # must replace those sources, since Python prefers them over a
              # newer loose .pyc. Never delete an existing user's files here.
              module_collection_mode={pkg: "py" for pkg in (*polars_packages, "pyarrow")},
              # VoxLock always receives a verified local model_dir.
              excludes=["matplotlib", "IPython", "pytest", "scipy", "pyarrow.tests", "huggingface_hub"],
              # code as separate .pyc files instead of one archive inside each .exe: a code
              # change then alters only the files it touches, so updates stay tiny
              noarchive=True)

a = Analysis(["app_main.py", "cli_main.py"], **common)

# OpenCV only processes images. POVForge decodes video with its own FFmpeg.
binaries = bundle["runtime_binaries"](
    [e for e in a.binaries if not Path(e[0]).match("opencv_videoio_ffmpeg*.dll")], bundle["pe_imports"])
datas = bundle["runtime_data"](a.datas, workpath)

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


archive = PYZ(a.pure)
exe_app = EXE(archive, bundle["scripts_for"](a.scripts, "app_main"), [], exclude_binaries=True, name="PovForge",
              console=False, icon=app_icon, version=version_resource('PovForge.exe'))
exe_cli = EXE(archive, bundle["scripts_for"](a.scripts, "cli_main"), [], exclude_binaries=True, name="povforge-cli",
              console=True, icon=app_icon, version=version_resource('povforge-cli.exe'))

COLLECT(exe_app, exe_cli, binaries, datas, name="PovForge")
