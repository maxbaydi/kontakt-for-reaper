"""Kontakt instrument list from Kontakt's own library database (komplete.db3).

Kontakt keeps every registered library in ``k_content_path`` (root folder plus the library's
display name) and every patch in ``k_sound_info`` (full file path). Kontakt's own browser and
other hosts (Eclectic, Komplete Kontrol) read the same file, so they all agree on what is installed.
"""

from __future__ import annotations

import fnmatch
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

_QUERY = """
    SELECT s.file_name, c.path, c.alias
    FROM k_sound_info AS s JOIN k_content_path AS c ON c.id = s.content_path_id
    WHERE lower(s.file_ext) = 'nki'
"""


class CatalogError(Exception):
    """komplete.db3 is missing or unreadable."""


def safe_name(value: str) -> str:
    """A string usable as one Windows path component."""
    cleaned = _UNSAFE.sub("_", value).rstrip(" .")
    return cleaned or "_"


@dataclass(frozen=True)
class Instrument:
    nki_path: Path
    library: str
    library_root: Path

    @property
    def name(self) -> str:
        return self.nki_path.stem

    @property
    def rel_dir(self) -> tuple[str, ...]:
        """Folders between the library root and the NKI, without the leading "Instruments"."""
        try:
            parts = self.nki_path.parent.relative_to(self.library_root).parts
        except ValueError:
            parts = ()
        if parts and parts[0].lower() == "instruments":
            parts = parts[1:]
        return tuple(parts)

    @property
    def display_name(self) -> str:
        """FX name in REAPER: the instrument and, in brackets, its library."""
        return f"{self.name} ({self.library})"

    @property
    def key(self) -> str:
        """Chain path below FXChains\\Kontakt, "/"-separated and without extension."""
        return "/".join([safe_name(self.library), *map(safe_name, self.rel_dir), safe_name(self.name)])


def matches(inst: Instrument, patterns: Sequence[str]) -> bool:
    """True when no patterns are given or the instrument's key matches one glob (case-insensitive)."""
    key = inst.key.lower()
    return not patterns or any(fnmatch.fnmatch(key, pattern.lower()) for pattern in patterns)


def load_catalog(db_path: Path) -> list[Instrument]:
    """All NKI instruments Kontakt knows about and that exist on disk, sorted by key."""
    if not db_path.is_file():
        raise CatalogError(f"нет базы библиотек Kontakt: {db_path}")
    try:
        con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            rows = con.execute(_QUERY).fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise CatalogError(f"не удалось прочитать {db_path}: {exc}") from exc

    instruments = []
    for file_name, root, alias in rows:
        nki = Path(file_name)
        if not nki.is_file():  # the database lags behind deletions; a missing file is not an instrument
            continue
        root_path = Path(root)
        instruments.append(Instrument(nki, alias or root_path.name, root_path))
    return sorted(instruments, key=lambda inst: inst.key.lower())


def exclude_libraries(instruments: list[Instrument], excluded: Sequence[str]) -> list[Instrument]:
    """Instruments outside the libraries the user switched off (names compare case-insensitively)."""
    skip = {name.lower() for name in excluded}
    return [inst for inst in instruments if inst.library.lower() not in skip]
