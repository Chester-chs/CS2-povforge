"""Distribution invariants, runnable without building or installing the app."""
from pathlib import Path
import py_compile
import runpy
import subprocess
import sys
import zipfile

import pytest

helper = runpy.run_path(str(Path(__file__).resolve().parents[1] / "packaging/bundle.py"))


def test_runtime_binary_graph_includes_transitive_imports_only():
    names = ["pyarrow/lib.cp312-win_amd64.pyd", "pyarrow/arrow_python.dll", "pyarrow/arrow_compute.dll",
             "pyarrow/_flight.cp312-win_amd64.pyd", "pyarrow/arrow_flight.dll", "pyarrow/arrow_s3.dll",
             "pyarrow/arrow_acero.dll", "pyarrow/arrow_dataset.dll", "pyarrow/parquet.dll",
             "onnxruntime/capi/onnxruntime_pybind11_state.pyd", "onnxruntime/capi/onnxruntime.dll",
             "onnxruntime/capi/onnxruntime_providers_shared.dll", "elsewhere/parquet.dll"]
    edges = {"arrow_python.dll": ["ARROW_DATASET.dll", "arrow_compute.dll"],
             "arrow_dataset.dll": ["parquet.dll", "arrow_acero.dll"], "parquet.dll": ["arrow_dataset.dll"]}
    entries = [(n.replace('/', '\\'), n.rsplit('/', 1)[-1], 'BINARY') for n in names]

    def retained():
        found = helper['runtime_binaries'](entries, lambda path: edges.get(path, ()))
        return {p.replace('\\', '/') for p, _, _ in found}

    assert retained() == set(names) - {names[3], names[4], names[5], names[10]}
    edges["onnxruntime_pybind11_state.pyd"] = ["ONNXRUNTIME.dll"]
    assert names[10] in retained()


def test_shared_analysis_keeps_runtime_hooks_and_one_entrypoint():
    hooks = [('pyi_rth_inspect', ''), ('pyi_rth_tkinter', '')]
    launchers = [('app_main', ''), ('cli_main', '')]
    for main in launchers:
        assert helper['scripts_for'](hooks + launchers, main[0]) == hooks + [main]
    with pytest.raises(ValueError):
        helper['scripts_for'](hooks, 'cli_main')


def test_sdk_archives_are_repeatable_and_prefer_new_code_over_loose_old_files(tmp_path):
    entries = []
    old = tmp_path / 'old'
    for name in ('openai', 'anthropic'):
        (old / name).mkdir(parents=True)
        (old / name / '__init__.py').write_text("message = 'stale'")
        for module, text in [('__init__', 'from .inner import message'), ('inner', f"message = '{name}'"),
                             ('jsonl', 'ok = True')]:
            src = tmp_path / (name + module + '.py')
            src.write_text(text)
            f = py_compile.compile(str(src), doraise=True)
            prefix = "_decoders/" if module == 'jsonl' else ""
            entries.append((f"{name}\\{prefix}{module}.pyc", f, "DATA"))
    kept = [('pyarrow/__init__.py', 'arrow', 'DATA'), ('pyarrow-26.dist-info/licenses/LICENSE', 'license', 'DATA'),
            ('polars/__init__.py', 'polars', 'DATA'), ('povforge/app.pyc', 'app', 'DATA')]
    skip = [(p, p, 'DATA') for p in ('pyarrow\\include\\foo.h', 'pyarrow/arrow.lib', 'pyarrow/foo.pxi',
                                    'pyarrow/src/arrow/python/bar.cc', 'pyarrow/tests/test.py')]
    packed = helper['runtime_data'](entries + kept + skip, tmp_path)
    assert packed[:len(kept)] == kept
    first = {n: Path(f).read_bytes() for n, f, _ in packed[len(kept):]}
    assert set(first) == {'sdk-openai.zip', 'sdk-anthropic.zip'}
    helper['runtime_data'](list(reversed(entries)), tmp_path)
    for name, blob in first.items():
        assert (tmp_path / name).read_bytes() == blob
        with zipfile.ZipFile(tmp_path / name) as z:
            assert z.testzip() is None
            assert len([i for i in z.infolist() if not i.is_dir()]) == 3
            assert any(n.endswith('/_decoders/') for n in z.namelist())
    check = """
import sys
from povforge.assistant import use_bundled_sdk
sys._MEIPASS = sys.argv[1]
sys.path.insert(0, sys.argv[2])
use_bundled_sdk("openai")
use_bundled_sdk("openai")
assert len([p for p in sys.path if p.endswith("sdk-openai.zip")]) == 1
assert not any(p.endswith("sdk-anthropic.zip") for p in sys.path)
import openai
assert openai.message == "openai"
use_bundled_sdk("anthropic")
import anthropic
assert anthropic.message == "anthropic"
from anthropic._decoders import jsonl
assert jsonl.ok
"""
    subprocess.run([sys.executable, "-B", "-c", check, str(tmp_path), str(old)], check=True, timeout=60)


def test_no_silent_build_without_the_two_provider_clients(tmp_path):
    with pytest.raises(ValueError, match="Missing frozen"):
        helper["runtime_data"]([], tmp_path)


def test_doctor_does_not_report_success_for_importable_but_mismatched_native_runtime(monkeypatch, capsys):
    import importlib
    from types import SimpleNamespace

    from povforge import cdp, cli
    from povforge.config import Config

    def broken_table(_values):
        raise NameError("PySeries is not defined")

    original = importlib.import_module

    def load(name, *args, **kwargs):
        if name == "polars":
            return SimpleNamespace(DataFrame=broken_table)
        if name == "demoparser2":
            return SimpleNamespace()
        return original(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", load)
    monkeypatch.setattr(cli, "sys", SimpleNamespace(platform="test", version=sys.version, version_info=sys.version_info))
    monkeypatch.setattr(cdp, "find_browser", lambda: None)
    cli._cmd_doctor(None, Config())
    report = capsys.readouterr().out
    assert "[FAIL] demoparser2" in report and "PySeries" in report
    assert "[OK  ] demoparser2" not in report
