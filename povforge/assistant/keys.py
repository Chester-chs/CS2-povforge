"""The chat's API keys, encrypted for this Windows user with DPAPI in assistant-keys.json beside
app.json. A key is decrypted only to call its own provider; the page learns whether one is
saved and its last four characters, never the key. app.json, /api/state, the logs and the
diagnostics report never hold it."""
from __future__ import annotations

import base64
import ctypes
import json
import re
import sys
import threading
from pathlib import Path

from .. import fsutil

FILE = "assistant-keys.json"
# Bound into each encryption: another program of this user calling DPAPI without it can't
# decrypt the keys.
ENTROPY = b"PovForge assistant API key v1"
_KEY = re.compile(r"[\x21-\x7e]{8,512}")      # printable ASCII, no spaces: every provider's keys


class BadKey(ValueError):
    """The text pasted is not an API key; the message says why, in Chinese and English."""


def check(key) -> str:
    text = key.strip() if isinstance(key, str) else ""
    if not _KEY.fullmatch(text):
        raise BadKey("这不像 API Key：应为 8 到 512 个英文字母、数字或符号，不含空格 / "
                     "That does not look like an API key: 8 to 512 letters, digits or symbols, no spaces")
    return text


# --- DPAPI (crypt32), the encryption Windows keeps for each user ---------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


_api = None


def _dpapi():
    global _api
    if _api is None:
        if sys.platform != "win32":
            raise OSError("API keys can only be stored on Windows")
        # Own handles, so these argument types never touch anyone else's ctypes.windll.
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        blob = ctypes.POINTER(_Blob)
        for name in ("CryptProtectData", "CryptUnprotectData"):
            fn = getattr(crypt32, name)
            fn.argtypes = [blob, ctypes.c_void_p, blob, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, blob]
            fn.restype = ctypes.c_int
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        _api = crypt32, kernel32
    return _api


def _run(name: str, data: bytes) -> bytes:
    crypt32, kernel32 = _dpapi()
    source = ctypes.create_string_buffer(data, len(data))
    salt = ctypes.create_string_buffer(ENTROPY, len(ENTROPY))
    blob_in = _Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_char)))
    blob_salt = _Blob(len(ENTROPY), ctypes.cast(salt, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    ui_forbidden = 0x1      # never show a Windows dialog
    if not getattr(crypt32, name)(ctypes.byref(blob_in), None, ctypes.byref(blob_salt), None, None,
                                  ui_forbidden, ctypes.byref(blob_out)):
        raise OSError(ctypes.get_last_error(), f"{name} failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def protect(data: bytes) -> bytes:
    return _run("CryptProtectData", data)


def unprotect(data: bytes) -> bytes:
    return _run("CryptUnprotectData", data)


# --- the file ------------------------------------------------------------------------------

class KeyStore:
    """provider id -> encrypted key, in one small JSON file."""

    def __init__(self, folder: Path | str):
        self.path = Path(folder) / FILE
        self._lock = threading.Lock()

    def _load(self, *, strict: bool = False) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except ValueError:
            return {}           # damaged: nothing in it can be decrypted anyway
        except OSError:
            if strict:          # in use or not allowed: never overwrite what may still be fine
                raise
            return {}
        keys = data.get("keys") if isinstance(data, dict) else None
        if not isinstance(keys, dict):
            return {}
        return {k: v for k, v in keys.items() if isinstance(k, str) and isinstance(v, str)}

    def _save(self, keys: dict[str, str]) -> None:
        fsutil.atomic_write_text(self.path, json.dumps({"format": 1, "keys": keys}, indent=2))

    def get(self, provider: str) -> str | None:
        with self._lock:
            sealed = self._load().get(provider)
        if not sealed:
            return None
        try:
            return unprotect(base64.b64decode(sealed, validate=True)).decode("utf-8")
        except (OSError, ValueError):
            return None         # sealed for another Windows user or PC, or damaged: ask again

    def hints(self) -> dict[str, str]:
        """provider -> "••••" and the key's last four characters, for each key that opens."""
        with self._lock:
            names = list(self._load())
        out = {}
        for name in names:
            key = self.get(name)
            if key:
                out[name] = "••••" + key[-4:]
        return out

    def set(self, provider: str, key: str) -> None:
        sealed = base64.b64encode(protect(check(key).encode("utf-8"))).decode("ascii")
        with self._lock:
            keys = self._load(strict=True)
            keys[provider] = sealed
            self._save(keys)

    def delete(self, provider: str) -> None:
        with self._lock:
            keys = self._load(strict=True)
            if keys.pop(provider, None) is not None:
                self._save(keys)
