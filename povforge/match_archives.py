"""Read ordinary CS2 demos from multi-map ZIP and RAR downloads."""

from __future__ import annotations

from contextlib import closing
import lzma
import os
from pathlib import Path, PureWindowsPath
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import zipfile
import zlib


_CHUNK = 1024 * 1024
_DEMO_HEADER = b'PBDEMS2\x00'
MAX_DEMO_BYTES = 8 * 1024**3
MAX_PACK_BYTES = 32 * 1024**3
_DISK_RESERVE = 256 * 1024**2


class ArchiveError(ValueError):
    """A match pack could not be read completely."""


def _demo_name(name: str) -> str | None:
    # Only the filename is used. Reject drive paths, ADS, device names and links'
    # targets even when the same archive is read on a non-Windows system.
    path = PureWindowsPath(name)
    if (path.anchor or '..' in path.parts or not path.name.lower().endswith('.dem')
            or path.is_reserved() or any(c in '<>:"|?*' or ord(c) < 32 for c in path.name)):
        return None
    return path.name


def _bsd_tar() -> Path | None:
    if os.name == 'nt':
        tool = Path(os.environ['SystemRoot']) / 'System32' / 'tar.exe'
    elif sys.platform == 'darwin':
        tool = Path('/usr/bin/tar')
    else:
        found = shutil.which('bsdtar')
        if not found:
            return None
        tool = Path(found)
    return tool if tool.is_file() else None


def _zip_members(source: Path):
    with source.open('rb') as raw:
        # ZipFile loads the entire central directory before it exposes any member.
        # Read its trailer first to bound that allocation (including ZIP64).
        end = zipfile._EndRecData(raw)
        if end is None:
            raise ArchiveError('Invalid or incomplete ZIP archive')
        if end[zipfile._ECD_SIZE] > 16 * _CHUNK or end[zipfile._ECD_ENTRIES_TOTAL] > 50_000:
            raise ArchiveError('ZIP directory is too large')
        with zipfile.ZipFile(raw) as pack:
            for entry in pack.infolist():
                name = _demo_name(entry.filename)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                # Some Windows writers mark directories/reparse points only in DOS attrs.
                if (not name or entry.is_dir() or entry.external_attr & 0x410
                        or mode not in (0, stat.S_IFREG)):
                    continue
                if entry.flag_bits & 1:
                    raise ArchiveError('Password-protected demos cannot be extracted')
                with pack.open(entry) as reader:
                    yield name, entry.file_size, reader


def _rar_members(source: Path):
    with source.open('rb') as raw:
        if not raw.read(8).startswith((b'Rar!\x1a\x07\x00', b'Rar!\x1a\x07\x01\x00')):
            raise ArchiveError('Invalid or incomplete RAR archive')
    tool = _bsd_tar()
    if tool is None:
        raise ArchiveError('The system bsdtar tool is required to read RAR archives')
    # Repack in one pass, including solid RARs. The external reader emits bytes
    # to stdout only; it never writes archive-controlled paths to disk.
    args = [str(tool), '-cf', '-', '--format', 'pax', '--include', '*.[dD][eE][mM]',
            '@' + str(source.resolve())]
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as process:
        try:
            with tarfile.open(fileobj=process.stdout, mode='r|', bufsize=_CHUNK) as pack:
                for index, entry in enumerate(pack):
                    if index >= 50_000:
                        raise ArchiveError('RAR directory is too large')
                    name = _demo_name(entry.name)
                    if not name or entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or entry.sparse:
                        continue
                    with pack.extractfile(entry) as reader:
                        yield name, entry.size, reader
            # Consume the writer's remaining block padding before waiting on its pipe.
            while process.stdout.read(_CHUNK):
                pass
            if process.wait() != 0:
                raise ArchiveError('RAR could not be fully read (damaged, encrypted or missing a volume)')
        finally:
            if process.poll() is None:
                process.kill()
            process.stdout.close()


def extract_match_archive(source: Path, destination: Path) -> list[Path]:
    """Extract into the caller's empty, exclusive staging directory; publish only on success."""
    extension = source.suffix.lower()
    if extension not in ('.rar', '.zip'):
        raise ArchiveError('Expected a RAR or ZIP archive')
    members = _rar_members(source) if extension == '.rar' else _zip_members(source)
    results = []
    total = 0
    try:
        with closing(members):
            for name, size, reader in members:
                if len(results) >= 4096 or size < len(_DEMO_HEADER) or size > MAX_DEMO_BYTES:
                    raise ArchiveError('Invalid demo size or archive entry limit exceeded')
                total += size
                if total > MAX_PACK_BYTES:
                    raise ArchiveError('Uncompressed demos exceed the archive size limit')
                if size + _DISK_RESERVE > shutil.disk_usage(destination).free:
                    raise ArchiveError('Insufficient disk space to extract the demos')
                header = reader.read(len(_DEMO_HEADER))
                if header != _DEMO_HEADER:
                    raise ArchiveError(f'Not a CS2 demo: {name}')
                # Never reproduce archive paths; separate slots preserve duplicate names.
                directory = destination / str(len(results) + 1)
                directory.mkdir()
                target = directory / name
                with target.open('xb') as output:
                    output.write(header)
                    remaining = size - len(header)
                    while remaining:
                        block = reader.read(min(_CHUNK, remaining))
                        if not block:
                            raise ArchiveError(f'Incomplete demo: {name}')
                        output.write(block)
                        remaining -= len(block)
                    if reader.read(1):
                        raise ArchiveError(f'Incorrect demo size: {name}')
                results.append(target)
    except (zipfile.BadZipFile, tarfile.TarError, OSError, RuntimeError, EOFError,
            UnicodeError, struct.error, zlib.error, lzma.LZMAError) as exc:
        raise ArchiveError(str(exc)) from exc
    return results
