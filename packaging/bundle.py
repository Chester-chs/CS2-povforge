"""Build-time helpers for the Windows onedir distribution. No changes to site-packages."""
from __future__ import annotations

from pathlib import Path, PurePosixPath
import zipfile


def _name(entry):
    return entry[0].replace("\\", "/")


# POVForge uses Arrow for in-memory pandas conversions, not its RPC servers,
# cloud filesystems, query planner, dataset scanner or file format plugins.
_ARROW_EXTENSIONS = {
    "_acero", "_azurefs", "_dataset", "_dataset_orc", "_dataset_parquet",
    "_dataset_parquet_encryption", "_flight", "_gcsfs", "_parquet",
    "_parquet_encryption", "_pyarrow_cpp_tests", "_s3fs", "_substrait",
}
_ARROW_LIBS = {
    "arrow_acero", "arrow_azure", "arrow_dataset", "arrow_flight", "arrow_gcs",
    "arrow_python_flight", "arrow_python_parquet_encryption", "arrow_s3",
    "arrow_substrait", "parquet",
}


def runtime_binaries(entries, imports):
    """Drop optional wheel components, retaining any transitively linked DLLs.

    Wheel versions differ in which DLLs are split out. Walk both normal and
    delay imports from the retained binaries before dropping a candidate.
    """
    keep, optional = [], {}
    for entry in entries:
        path = _name(entry).lower()
        stem = path.rsplit("/", 1)[-1].split(".", 1)[0]
        if path.startswith("pyarrow/") and path.endswith(".pyd") and stem in _ARROW_EXTENSIONS:
            continue
        # The Python binding embeds the CPU runtime. Some wheels also ship
        # its standalone C API DLL; keep it if a binding links against it.
        if ((path.startswith("pyarrow/") and path.endswith(".dll") and stem in _ARROW_LIBS)
                or path == "onnxruntime/capi/onnxruntime.dll"):
            optional[path.rsplit("/", 1)[-1]] = entry
        else:
            keep.append(entry)
    # Only these packages ship native consumers of the optional libraries.
    pending = [e for e in keep if _name(e).lower().startswith(("pyarrow/", "onnxruntime/"))
               and _name(e).lower().endswith((".dll", ".pyd"))]
    while pending and optional:
        entry = pending.pop()
        for dep in imports(entry[1]):
            needed = optional.pop(dep.lower(), None)
            if needed:
                keep.append(needed)
                pending.append(needed)
    return keep


def pe_imports(filename):
    import pefile  # PyInstaller's existing Windows dependency

    with pefile.PE(filename, fast_load=True) as pe:
        dirs = ("IMAGE_DIRECTORY_ENTRY_IMPORT", "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT")
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY[d] for d in dirs])
        return [item.dll.decode("ascii") for key in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                for item in getattr(pe, key, ())]


def runtime_data(entries, work):
    """Keep wheel licences, runtime assets and app resources. Group pure SDK bytecode
    per provider so updates to one provider don't invalidate the other or either EXE.
    """
    keep = []
    packages = {"openai": [], "anthropic": []}
    for entry in entries:
        path = _name(entry)
        root = path.partition("/")[0]
        if path.startswith(("pyarrow/include/", "pyarrow/src/", "pyarrow/tests/")):
            continue
        if root == "pyarrow" and path.endswith((".lib", ".pxd", ".pxi", ".pyx", ".cmake")):
            continue
        if root in packages and path.endswith(".pyc"):
            packages[root].append(entry)
        else:
            keep.append(entry)

    for name, members in packages.items():
        if not any(_name(e) == f"{name}/__init__.pyc" for e in members):
            raise ValueError(f"Missing frozen {name} client")
        path = Path(work) / f"sdk-{name}.zip"
        # Leave compression to the outer installer/ZIP. Stable ordering and
        # timestamps let the existing manifest reuse this archive unchanged.
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as bundle:
            # zipimport needs directory records to recognise namespace
            # packages without an __init__, e.g. anthropic._decoders.
            dirs = {p.as_posix() for e in members for p in PurePosixPath(_name(e)).parents if p.parts}
            for folder in sorted(dirs):
                bundle.writestr(zipfile.ZipInfo(folder + "/"), b"")
            for entry in sorted(members, key=_name):
                bundle.writestr(zipfile.ZipInfo(_name(entry)), Path(entry[1]).read_bytes())
        keep.append((path.name, str(path), "DATA"))
    return keep


def scripts_for(entries, main):
    """Runtime hooks are shared, but a launcher must run only its own script."""
    selected = [e for e in entries if e[0] not in ("cli_main", "app_main") or e[0] == main]
    if not selected or selected[-1][0] != main:
        raise ValueError(f"Missing or misordered entry point: {main}")
    return selected
