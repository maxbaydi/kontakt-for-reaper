"""Cache of Kontakt plug-in states, one file per NKI (%LOCALAPPDATA%\\kontakt-fxchains\\cache\\kontakt<N>).

kontakt-loader writes the settled VST3 component state of every loaded NKI as

    1_<Kontakt version>_<FNV-1a 64 of the lower-cased NKI path, UTF-16LE, hex>_<NKI mtime, .NET ticks>.kontaktblob

(the naming Eclectic uses for its own Kontakt cache, so both caches can be read the same way).
The hash is printed without leading zeros. A different mtime means the library was updated
after the state was captured, so the file no longer describes the NKI on disk.
"""

from __future__ import annotations

import enum
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

TICKS_AT_UNIX_EPOCH = 621_355_968_000_000_000

_FNV_OFFSET = 0xCBF29CE484222325
_FNV_PRIME = 0x100000001B3
_MASK = (1 << 64) - 1
_NAME = re.compile(r"^\d+_[0-9a-f]+_([0-9a-f]+)_(\d+)\.kontaktblob$")


class Status(enum.Enum):
    FRESH = "fresh"
    STALE = "stale"
    MISSING = "missing"


class InvalidBlob(Exception):
    """A cache file that is not a Kontakt component state."""


@dataclass(frozen=True)
class Lookup:
    status: Status
    blob: Path | None


def path_hash(path: str | Path) -> int:
    value = _FNV_OFFSET
    for byte in str(path).lower().encode("utf-16-le"):
        value = ((value ^ byte) * _FNV_PRIME) & _MASK
    return value


def mtime_ticks(path: Path) -> int:
    return TICKS_AT_UNIX_EPOCH + os.stat(path).st_mtime_ns // 100


def parse_blob_name(name: str) -> tuple[int, int] | None:
    """(path hash, NKI mtime ticks) of a cache file name, or None for anything else."""
    match = _NAME.match(name)
    return (int(match.group(1), 16), int(match.group(2))) if match else None


def blob_name(nki: Path, plugin_tag: str = "48d246b97ad8d6f8") -> str:
    return f"1_{plugin_tag}_{path_hash(nki):x}_{mtime_ticks(nki)}.kontaktblob"


def read_state(blob: Path) -> bytes:
    """The Kontakt component state: u64 total length, u32 1, "hsin" container."""
    data = blob.read_bytes()
    if len(data) < 16 or struct.unpack_from("<Q", data)[0] != len(data) or data[12:16] != b"hsin":
        raise InvalidBlob(f"не состояние Kontakt или файл недописан: {blob.name}")
    return data


class BlobCache:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._index: dict[int, list[tuple[int, Path]]] | None = None

    def rescan(self) -> None:
        index: dict[int, list[tuple[int, Path]]] = {}
        if self.directory.is_dir():
            for entry in os.scandir(self.directory):
                parsed = parse_blob_name(entry.name)
                if parsed and entry.is_file():
                    index.setdefault(parsed[0], []).append((parsed[1], Path(entry.path)))
        self._index = index

    def lookup(self, nki: Path) -> Lookup:
        if self._index is None:
            self.rescan()
        assert self._index is not None
        entries = self._index.get(path_hash(nki), [])
        if not entries:
            return Lookup(Status.MISSING, None)
        ticks = mtime_ticks(nki)
        matches = [path for entry_ticks, path in entries if entry_ticks == ticks]
        if not matches:
            return Lookup(Status.STALE, None)
        return Lookup(Status.FRESH, max(matches, key=lambda p: p.stat().st_mtime_ns))
