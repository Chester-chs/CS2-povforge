"""Update the installed app by downloading only the files that changed.

Every build ships ``manifest.json`` (each file's size and SHA-256). A release's
``PovForge-windows.zip`` holds the whole app plus that manifest. Updating:

1. bind the manifest in the release zip to a separately published digest from
   GitHub, fetching only the bytes needed (HTTP range requests);
2. compare it with this install's files and download just the ones that differ,
   checking each against its SHA-256;
3. after the app has closed, a small hidden PowerShell step moves the old files
   aside, puts the new ones in place (putting everything back if anything fails),
   records the new version for Windows' Apps list, and opens PovForge again.

Before step 3, download failures can fall back to the checked installer.
Local file conflicts must stop the update before either route writes anything.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PureWindowsPath
from typing import Callable

MANIFEST = "manifest.json"
ARCHIVE_MANIFEST = "PovForge-manifest.json"
INSTALL_NOTICE = "PovForge-privacy-v2.txt"  # installed by the first installer with a non-recursive uninstall log
KEEP = {"unins000.exe", "unins000.dat", MANIFEST, INSTALL_NOTICE.lower()}
LAUNCHERS = {"povforge.exe", "povforge-cli.exe"}
ZIP_ROOT = "PovForge/"
UNINSTALL_KEY = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0B5A4C-2F1E-4C7B-9C64-6A1D2C9F7B11}_is1"

Progress = Callable[[int, int], None]                       # (bytes done, bytes to fetch)


class LocalConflict(ValueError):
    """An installer fallback must not overwrite unrelated data at a conflicting path."""


# --- manifests -----------------------------------------------------------------------

def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def make_manifest(app_dir: Path, version: str) -> dict:
    files = {}
    for p in sorted(app_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(app_dir).as_posix()
            if rel.lower() not in KEEP:
                files[rel] = {"size": p.stat().st_size, "sha256": file_hash(p)}
    return {"version": version, "files": files}


def local_manifest(app_dir: Path, version: str) -> dict:
    """An absent or outdated file list is never permission to remove personal files."""
    return _local_snapshot(app_dir, version)[0]


def _local_snapshot(app_dir: Path, version: str) -> tuple[dict, str]:
    """Bind the ownership decision to the exact manifest seen before staging."""
    _safe_target(app_dir, MANIFEST)
    f = app_dir / MANIFEST
    empty = {"version": version, "files": {}}
    try:
        data = f.read_bytes()
        m = json.loads(data)
    except FileNotFoundError:
        return empty, ""
    except (OSError, ValueError, RecursionError) as e:
        raise LocalConflict("Cannot read the installed manifest.json. Check this file before updating.") from e
    if not isinstance(m, dict) or not isinstance(m.get("files"), dict):
        raise LocalConflict("Unexpected local manifest.json. Check this file before updating.")
    if m.get("version") != version:
        m = empty
    try:
        _validate_paths(m["files"])
    except ValueError as exc:
        raise LocalConflict("Ambiguous paths in the installed manifest.json. Check it before updating.") from exc
    for entry in m["files"].values():
        if (not isinstance(entry, dict) or not isinstance(entry.get("sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])):
            raise LocalConflict("Invalid file record in the installed manifest.json. Check it before updating.")
    return m, hashlib.sha256(data).hexdigest()


def _validate_paths(files: dict) -> None:
    for p in files:
        _safe_relative(p)
    if len({p.casefold() for p in files}) != len(files):
        raise ValueError("Unsafe duplicate Windows update paths")


def changes(new: dict, old: dict) -> tuple[list[str], list[str]]:
    """(files to fetch, files to remove) to turn ``old`` into ``new``."""
    nf, of = new["files"], old["files"]
    for files in (nf, of):
        _validate_paths(files)
    old_files = {p.casefold(): i for p, i in of.items()}
    new_names = {p.casefold() for p in nf}
    fetch = [p for p, i in nf.items() if old_files.get(p.casefold(), {}).get("sha256") != i["sha256"]]
    remove = [p for p in of if p.casefold() not in new_names and p.lower() not in KEEP]
    return fetch, remove


def _safe_relative(name: str) -> str:
    if (not isinstance(name, str) or not name or name.startswith("/")
            or PureWindowsPath(name).drive or "\\" in name or re.search(r'[<>:"|?*\x00-\x1f]', name)
            or any(part in ("", ".", "..") or part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
                   for part in name.split("/"))):
        raise ValueError(f"Unsafe update path: {name!r}")
    return name


def _safe_target(root: Path, rel: str) -> None:
    _safe_relative(rel)
    # A link inside the root is just as much a conflict as one pointing out of it.
    # Reject it before reading a file or falling back to the full installer.
    target = root / rel
    cursor = root
    for part in ("", *rel.split("/")):
        cursor = cursor / part
        try:
            info = cursor.lstat()
        except FileNotFoundError:
            break
        except OSError as e:
            raise LocalConflict(f"Cannot inspect the update path: {rel}") from e
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise LocalConflict(f"Unsafe update path through a linked directory: {rel!r}")
        if cursor != target and not stat.S_ISDIR(info.st_mode):
            raise LocalConflict(f"A personal file occupies an update folder. Move it before updating: {rel}")


# --- reading a zip on a web server, a few bytes at a time ----------------------------

class HttpRangeFile(io.RawIOBase):
    """A read-only, seekable file over HTTP range requests (zipfile needs only seek/read)."""

    BLOCK = 256 * 1024

    def __init__(self, url: str):
        self.origin, self.pos = url, 0
        self._resolve()
        self.cache_start, self.cache = -1, b""

    def _resolve(self) -> None:
        req = urllib.request.Request(self.origin, headers={"Range": "bytes=0-0", "User-Agent": "PovForge"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status != 206 or not r.headers.get("Content-Range"):
                raise RuntimeError("The download server doesn't allow partial downloads.")
            self.url = r.geturl()                     # GitHub redirects to its file server
            self.size = int(r.headers["Content-Range"].rsplit("/", 1)[1])

    def _fetch(self, start: int, end: int) -> bytes:
        for attempt in range(3):
            try:
                req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end}", "User-Agent": "PovForge"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    if r.status != 206:
                        raise RuntimeError("The download server ignored a partial download request.")
                    chunk = r.read(end - start + 2)
                    if len(chunk) != end - start + 1:
                        raise RuntimeError("Incomplete update download range.")
                    return chunk
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 404, 410) and attempt < 2:
                    self._resolve()                   # the signed file-server link expired
                    continue
                raise
        raise RuntimeError("Downloading failed.")

    def prefetch(self, start: int, end: int, on_bytes: Callable[[int], None] | None = None) -> None:
        """Load bytes start..end (inclusive) in one streamed request, so reading a
        big file from the zip doesn't take hundreds of small requests."""
        end = min(end, self.size - 1)
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end}", "User-Agent": "PovForge"})
        try:
            r = urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code not in (401, 403, 404, 410):
                raise
            self._resolve()
            req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end}", "User-Agent": "PovForge"})
            r = urllib.request.urlopen(req, timeout=60)
        with r:
            if r.status != 206:
                raise RuntimeError("The download server ignored a partial download request.")
            parts, remaining = [], end - start + 1
            while remaining:
                chunk = r.read(min(1 << 20, remaining))
                if not chunk:
                    raise RuntimeError("Incomplete update download range.")
                remaining -= len(chunk)
                parts.append(chunk)
                if on_bytes:
                    on_bytes(len(chunk))
        self.cache_start, self.cache = start, b"".join(parts)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        if n <= 0:
            return b""
        out = bytearray()
        while n > 0:
            if not (self.cache_start <= self.pos < self.cache_start + len(self.cache)):
                end = min(self.size, self.pos + max(n, self.BLOCK)) - 1
                self.cache_start, self.cache = self.pos, self._fetch(self.pos, end)
            i = self.pos - self.cache_start
            piece = self.cache[i:i + n]
            out += piece
            self.pos += len(piece)
            n -= len(piece)
        return bytes(out)

    def readinto(self, b) -> int:
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def open_zip(source: str | Path) -> tuple[zipfile.ZipFile, HttpRangeFile | None]:
    if str(source).startswith(("http://", "https://")):
        raw = HttpRangeFile(str(source))
        return zipfile.ZipFile(raw), raw
    return zipfile.ZipFile(source), None


def _rel(info: zipfile.ZipInfo) -> str:
    return info.filename.replace("\\", "/")[len(ZIP_ROOT):]


def _end_of(info: zipfile.ZipInfo) -> int:
    """Last byte of a member's local header + data (+ room for its extra field)."""
    return info.header_offset + 30 + len(info.orig_filename.encode("utf-8")) + 1024 + info.compress_size


def _runs(infos: list[zipfile.ZipInfo], gap: int = 256 * 1024, most: int = 64 << 20) -> list[list[zipfile.ZipInfo]]:
    """Group members lying close together in the zip (fetching a small unneeded gap
    is cheaper than another request), capped so one group stays modest in memory."""
    runs: list[list[zipfile.ZipInfo]] = []
    for info in sorted(infos, key=lambda i: i.header_offset):
        if runs and info.header_offset - _end_of(runs[-1][-1]) < gap \
                and _end_of(info) - runs[-1][0].header_offset < most:
            runs[-1].append(info)
        else:
            runs.append([info])
    return runs


def _members(z: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    out = {}
    names = set()
    for info in z.infolist():
        name = info.filename.replace("\\", "/")
        if name.startswith(ZIP_ROOT) and not name.endswith("/"):
            rel = _safe_relative(name[len(ZIP_ROOT):])
            if rel.casefold() in names:
                raise ValueError("Unsafe duplicate Windows update paths")
            names.add(rel.casefold())
            out[rel] = info
    return out


# --- the update ----------------------------------------------------------------------

def prepare(app_dir: Path, source: str | Path, version: str, work: Path,
            progress: Progress | None = None, *, manifest_sha256: str = "", expected_version: str = "") -> dict:
    """Download what changed into ``work/stage``; returns the plan for apply()."""
    if (app_dir / "unins000.exe").exists() and not (app_dir / INSTALL_NOTICE).is_file():
        raise RuntimeError("Run the new full installer once to replace the old uninstall log.")
    remote = str(source).startswith(("http://", "https://"))
    if remote and not re.fullmatch(r"[a-f0-9]{64}", manifest_sha256):
        raise ValueError("A trusted manifest checksum is required for online updates.")
    z, raw = open_zip(source)
    try:
        return _prepare_zip(app_dir, z, raw, version, work, progress, manifest_sha256, expected_version)
    finally:
        z.close()
        if raw is not None:
            raw.close()


def _prepare_zip(app_dir: Path, z, raw, version: str, work: Path, progress,
                 manifest_sha256: str, expected_version: str) -> dict:
    members = _members(z)
    entry = members.pop(ARCHIVE_MANIFEST, None) or members.pop(MANIFEST, None)
    if entry is None:
        raise RuntimeError("This release has no file list; using the full installer.")
    if entry.file_size > 16 * 1024 * 1024:
        raise ValueError("Oversized update manifest.")
    encoded = z.read(entry)
    digest = hashlib.sha256(encoded).hexdigest()
    if manifest_sha256 and digest != manifest_sha256:
        raise ValueError("Update manifest checksum differs from the published release.")
    new = json.loads(encoded.decode("utf-8"))
    if not isinstance(new, dict) or not isinstance(new.get("files"), dict):
        raise ValueError("Invalid update manifest.")
    if not isinstance(new.get("version"), str) or (expected_version and new["version"] != expected_version):
        raise ValueError("Update manifest version differs from the selected release.")
    for info in new["files"].values():
        if (not isinstance(info, dict) or not isinstance(info.get("sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", info["sha256"])):
            raise ValueError("Invalid update file metadata.")
    old, previous_manifest = _local_snapshot(app_dir, version)
    _, removed = changes(new, old)
    tracked = {p.casefold() for p in old["files"]}
    if set(members) != set(new["files"]):
        raise ValueError("File list differs from the contents of the release ZIP.")
    # Never assume installed bytes still match their shipped hashes. Measure only
    # named release files, not unrelated files in a user's installation directory.
    fetch, remove, previous = [], [], []
    for p, info in new["files"].items():
        if (p.lower() in KEEP or p.casefold() == ARCHIVE_MANIFEST.casefold()
                or info.get("size") != members[p].file_size):
            raise ValueError("Invalid update file metadata.")
        _safe_target(app_dir, p)
        target = app_dir / p
        if target.exists() and not target.is_file():
            raise LocalConflict(f"A folder occupies an update path. Move it before updating: {p}")
        before = file_hash(target) if target.is_file() else ""
        if before and p.casefold() not in tracked:
            # A missing list can be rebuilt from matching files. Only the two
            # fixed launchers can be repaired without a usable ownership list.
            if tracked or (before != info["sha256"] and p.casefold() not in LAUNCHERS):
                raise LocalConflict(f"A personal file occupies an update path. Move it before updating: {p}")
        if before != info["sha256"]:
            fetch.append(p)
            previous.append(before)
    for p in removed:
        _safe_target(app_dir, p)
        target = app_dir / p
        if target.is_file() and file_hash(target) == old["files"][p].get("sha256"):
            remove.append(p)
    _safe_target(work, "stage")
    stage = work / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    total = sum(members[p].compress_size for p in fetch) or 1
    done = 0
    # neighbours in the zip come down together: one request per run of files, not per file
    for group in _runs([members[p] for p in fetch]):
        if raw is not None:
            first, last = group[0], group[-1]
            seen = [0]

            def tick(n: int, base=done) -> None:
                seen[0] += n
                if progress:
                    progress(min(base + seen[0], total), total)
            raw.prefetch(first.header_offset, _end_of(last), tick)
        for info in group:
            p = _rel(info)
            dest = stage / p
            dest.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            with z.open(info) as src, open(dest, "wb") as out:
                while chunk := src.read(1 << 20):
                    out.write(chunk)
                    h.update(chunk)
            if dest.stat().st_size != new["files"][p]["size"] or h.hexdigest() != new["files"][p]["sha256"]:
                raise RuntimeError(f"{p} didn't download correctly (checksum differs).")
            done += info.compress_size
            if progress:
                progress(done, total)
    (stage / MANIFEST).write_bytes(encoded)
    return {"version": new["version"], "changed": fetch, "removed": remove, "bytes": total if fetch else 0,
            "manifest_sha256": digest, "previous_hashes": [*previous, previous_manifest],
            "removed_hashes": [old["files"][p]["sha256"] for p in remove]}


APPLY_PS1 = r"""
param([string]$Config)
$ErrorActionPreference = 'Stop'
$c = Get-Content -Raw -LiteralPath $Config -Encoding UTF8 | ConvertFrom-Json
function Log([string]$m) {
  try { Add-Content -LiteralPath $c.log -Value ("{0} {1}" -f (Get-Date -Format 's'), $m) -Encoding UTF8 }
  catch { }  # A full or inaccessible log destination must never interrupt rollback.
}
function Get-PovForgeDigest([string]$FilePath) {
  $sha = [Security.Cryptography.SHA256]::Create()
  try {
    $stream = [IO.File]::OpenRead($FilePath)
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
    finally { $stream.Dispose() }
  } finally { $sha.Dispose() }
}
function Retry([scriptblock]$b) {
  for ($i = 0; $i -lt 60; $i++) { try { & $b; return } catch { Start-Sleep -Milliseconds 250 } }
  & $b
}
function Resolve-PovForgeTarget([string]$root, [string]$rel) {
  # Recheck every component at swap time. Literal filesystem operations avoid
  # wildcard expansion and several PowerShell provider calls per directory.
  $sep = [IO.Path]::DirectorySeparatorChar
  $base = [IO.Path]::GetFullPath($root).TrimEnd($sep)
  if ([IO.Path]::IsPathRooted($rel)) { throw "Unsafe update path: $rel" }
  $target = [IO.Path]::GetFullPath([IO.Path]::Combine($root, $rel))
  if (-not $target.StartsWith($base + $sep, [StringComparison]::Ordinal)) { throw "Unsafe update path: $rel" }
  $cursor = $target
  while ($true) {
    try {
      $attrs = [IO.File]::GetAttributes($cursor)
      if ($attrs -band [IO.FileAttributes]::ReparsePoint) {
        throw "Unsafe linked update path: $rel"
      }
      if ($cursor -ne $target -and -not ($attrs -band [IO.FileAttributes]::Directory)) {
        throw "Folder conflict: $rel"
      }
    } catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] {
      # A new file or backup directory may not exist. Still check its parents.
    }
    if ($cursor.TrimEnd($sep).Equals($base, [StringComparison]::Ordinal)) { break }
    $cursor = [IO.Path]::GetDirectoryName($cursor)
    if (-not $cursor) { throw "Unsafe update path: $rel" }
  }
  return $target
}
Log "update to $($c.version): waiting for PovForge to close"
if ($c.wait_pid -gt 0) { try { Wait-Process -Id $c.wait_pid -Timeout 90 -ErrorAction SilentlyContinue } catch {} }
Start-Sleep -Milliseconds 700
$moved = New-Object System.Collections.Generic.List[string]
$added = New-Object System.Collections.Generic.List[string]
$ok = $true
try {
  # Put the manifest through the same swap and rollback as the files it describes.
  $changes = @($c.changed) + @('manifest.json')
  $index = 0
  foreach ($rel in $changes) {
    $dst = Resolve-PovForgeTarget $c.app $rel
    $src = Resolve-PovForgeTarget $c.stage $rel
    $bk = Resolve-PovForgeTarget $c.backup $rel
    $hash = if ($rel -eq 'manifest.json') { $c.manifest_sha256 } elseif ($c.manifest_sha256) { $c.changed_hashes[$index] }
    if ($hash -and (Get-PovForgeDigest $src) -ne $hash) {
      throw "Staged file changed: $rel"
    }
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dst))
    if (Test-Path -LiteralPath $dst) {
      if (-not (Test-Path -LiteralPath $dst -PathType Leaf)) { throw "Folder conflict: $rel" }
      if ($hash -and (Get-PovForgeDigest $dst) -ne $c.previous_hashes[$index]) {
        throw "Local file changed during update: $rel"
      }
      [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($bk))
      Retry { [IO.File]::Move($dst, $bk) }
      $moved.Add($rel)
      if ($hash -and (Get-PovForgeDigest $bk) -ne $c.previous_hashes[$index]) {
        throw "Local file changed during replacement: $rel"
      }
    } elseif ($hash -and $c.previous_hashes[$index]) {
      throw "Local file disappeared during update: $rel"
    }
    [IO.File]::Copy($src, $dst, $false)
    $added.Add($rel)
    if ($hash -and (Get-PovForgeDigest $dst) -ne $hash) { throw "Installed file failed verification: $rel" }
    $index++
  }
  $index = 0
  foreach ($rel in @($c.removed)) {
    $dst = Resolve-PovForgeTarget $c.app $rel
    $bk = Resolve-PovForgeTarget $c.backup $rel
    $expected = $c.removed_hashes[$index]
    $index++
    if ($expected -and (Test-Path -LiteralPath $dst -PathType Leaf) -and (Get-PovForgeDigest $dst) -eq $expected) {
      [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($bk))
      Retry { [IO.File]::Move($dst, $bk) }
      $moved.Add($rel)
      if ((Get-PovForgeDigest $bk) -ne $expected) { throw "Retired file changed: $rel" }
    }
  }
  if ($c.uninstall_key -and (Test-Path -LiteralPath $c.uninstall_key)) {
    try { Set-ItemProperty -LiteralPath $c.uninstall_key -Name DisplayVersion -Value $c.version } catch {}
  }
  Log "updated to $($c.version): $($added.Count) file(s) replaced, $(@($c.removed).Count) removed"
} catch {
  $ok = $false
  Log "failed: $($_.Exception.Message); putting the old files back"
  $recovery = 'recovered-' + [Guid]::NewGuid().ToString('N')
  $index = 0
  foreach ($rel in $added) {
    # Move before comparing, just as for retired files. A local edit made
    # during the swap must survive rollback alongside the restored original.
    try {
      $dst = Resolve-PovForgeTarget $c.app $rel
      $saved = Resolve-PovForgeTarget $c.work ($recovery + '/' + $rel)
      [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($saved))
      [IO.File]::Move($dst, $saved)
      $hash = if ($rel -eq 'manifest.json') { $c.manifest_sha256 } elseif ($c.manifest_sha256) { $c.changed_hashes[$index] }
      if ($hash -and (Get-PovForgeDigest $saved) -eq $hash) {
        [IO.File]::Delete($saved)
      } else { Log "kept changed replacement at $saved" }
    } catch { Log "could not finish withdrawing replacement $rel" }
    $index++
  }
  foreach ($rel in $moved) {
    try { [IO.File]::Move((Resolve-PovForgeTarget $c.backup $rel), (Resolve-PovForgeTarget $c.app $rel)) }
    catch { Log "could not put back $rel" }
  }
}
if ($ok -and $c.relaunch) { Start-Process -FilePath (Join-Path $c.app 'PovForge.exe') -WorkingDirectory $c.app }
# files still in use stay behind, the rest goes
if ($ok) { try { Remove-Item -LiteralPath $c.work -Recurse -Force -ErrorAction SilentlyContinue } catch {} ; exit 0 }
exit 1
"""


def unused_backup(work: Path) -> Path:
    """A folder of its own for the files an update replaces. What an earlier update moved aside can
    still be in use (an AI client keeps the povforge-cli.exe it started running): such a file can be
    moved, but nothing can take its place."""
    folder, n = work / "backup", 1
    while folder.exists():
        n += 1
        folder = work / f"backup-{n}"
    return folder


def apply(app_dir: Path, work: Path, plan: dict, log: Path, wait_pid: int = 0,
          relaunch: bool = True, wait: bool = False) -> int | None:
    """Swap the staged files in (after ``wait_pid`` has exited). With ``wait``,
    runs in the foreground and returns the exit code (for tests)."""
    backup = unused_backup(work)
    _safe_target(work, "stage")
    _safe_target(work, backup.name)
    _safe_target(app_dir, MANIFEST)
    _safe_target(work / "stage", MANIFEST)
    for rel in (*plan["changed"], *plan["removed"]):
        _safe_relative(rel)
        _safe_target(app_dir, rel)
        _safe_target(work / "stage", rel)
        _safe_target(backup, rel)
    if {p.casefold() for p in plan["changed"]} & {p.casefold() for p in plan["removed"]}:
        raise ValueError("Unsafe overlapping update changes and removals")
    script = work / "apply.ps1"
    script.write_text(APPLY_PS1, encoding="utf-8-sig")       # BOM: Windows PowerShell reads it as UTF-8
    cfg = {"app": str(app_dir), "stage": str(work / "stage"), "backup": str(backup), "work": str(work),
           "changed": plan["changed"], "removed": plan["removed"], "version": plan["version"],
           "log": str(log.absolute()), "wait_pid": wait_pid, "relaunch": relaunch, "uninstall_key": UNINSTALL_KEY}
    if plan.get("manifest_sha256"):
        manifest = (work / "stage" / MANIFEST).read_bytes()
        if hashlib.sha256(manifest).hexdigest() != plan["manifest_sha256"]:
            raise ValueError("Staged manifest changed before installation.")
        verified = json.loads(manifest)["files"]
        cfg.update(manifest_sha256=plan["manifest_sha256"],
                   changed_hashes=[verified[p]["sha256"] for p in plan["changed"]],
                   previous_hashes=plan["previous_hashes"],
                   removed_hashes=plan["removed_hashes"])
    (work / "apply.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    cmd = [os.environ.get("POVFORGE_POWERSHELL", "powershell.exe"), "-NoProfile", "-NonInteractive",
           "-ExecutionPolicy", "Bypass", *(["-WindowStyle", "Hidden"] if sys.platform == "win32" else []),
           "-File", str(script), "-Config", str(work / "apply.json")]
    flags = (0x08000000 | 0x00000200) if sys.platform == "win32" else 0   # no window, own process group
    # Started beside the work folder: PowerShell never removes the folder it is in.
    step = subprocess.Popen(cmd, creationflags=flags, close_fds=True, cwd=str(work.parent))
    return step.wait() if wait else None


def app_dir() -> Path:
    return Path(sys.executable).resolve().parent
