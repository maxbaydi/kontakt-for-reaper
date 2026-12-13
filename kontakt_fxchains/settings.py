"""User settings (settings.json) and the environment found from them: Kontakt, REAPER, language.

Everything has a working default, so a fresh install needs no settings at all. A path the user chose
in the window wins while it is valid; when it disappears, detection takes over again.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .loader import DEFAULT_NI_DATA, DEFAULT_VST3_DIRS, KontaktInstall, LoaderError, find_kontakt
from .paths import DATA_DIR, rotate_log

__all__ = ["rotate_log"]  # re-exported for callers that import it with the settings

APPDATA = Path(os.path.expandvars(r"%APPDATA%"))
SETTINGS_FILE = "settings.json"
SECONDS_PER_INSTRUMENT = 10  # measured: 272 NKIs in 40 minutes, Kontakt start included
MEGABYTES_PER_INSTRUMENT = 2.8  # chain (base64 of the state) plus the cached state
RUSSIAN = 0x19  # primary language id of Russian in a Windows LANGID


@dataclass
class Settings:
    kontakt_plugin: Path | None = None
    kontakt_db: Path | None = None
    reaper_dir: Path | None = None
    excluded_libraries: list[str] = field(default_factory=list)
    autoupdate: bool = True
    language: str | None = None  # "ru" or "en"; None follows Windows

    @classmethod
    def load(cls, data_dir: Path = DATA_DIR) -> Settings:
        path = data_dir / SETTINGS_FILE
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                kontakt_plugin=_path(raw.get("kontakt_plugin")),
                kontakt_db=_path(raw.get("kontakt_db")),
                reaper_dir=_path(raw.get("reaper_dir")),
                excluded_libraries=[str(name) for name in raw.get("excluded_libraries", [])],
                autoupdate=bool(raw.get("autoupdate", True)),
                language=raw.get("language") if raw.get("language") in ("ru", "en") else None,
            )
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, AttributeError, TypeError):
            path.replace(path.with_name(path.name + ".bad"))  # keep it for diagnosis, start clean
            return cls()

    def save(self, data_dir: Path = DATA_DIR) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        doc: dict[str, Any] = {"format": 1, **asdict(self)}
        for key in ("kontakt_plugin", "kontakt_db", "reaper_dir"):
            doc[key] = str(doc[key]) if doc[key] is not None else None
        path = data_dir / SETTINGS_FILE
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)


def _path(value: object) -> Path | None:
    return Path(str(value)) if value else None


@dataclass(frozen=True)
class Environment:
    kontakt: KontaktInstall | None
    reaper_dir: Path | None


def is_reaper_dir(folder: Path | None) -> bool:
    return folder is not None and (folder / "reaper.ini").is_file()


def kontakt_from_plugin(
    plugin: Path, ni_data: Path = DEFAULT_NI_DATA, database: Path | None = None
) -> KontaktInstall | None:
    """Kontakt chosen by hand: its version from the file name, its library database next to NI's data."""
    match = re.search(r"(\d+)", plugin.stem)
    if not plugin.exists() or match is None:
        return None
    version = int(match.group(1))
    database = database or ni_data / f"Kontakt {version}" / "komplete.db3"
    return KontaktInstall(version, plugin, database) if database.is_file() else None


def find_environment(
    settings: Settings,
    vst3_dirs: Sequence[Path] = DEFAULT_VST3_DIRS,
    ni_data: Path = DEFAULT_NI_DATA,
    appdata: Path = APPDATA,
) -> Environment:
    kontakt = None
    if settings.kontakt_plugin is not None:
        kontakt = kontakt_from_plugin(settings.kontakt_plugin, ni_data, settings.kontakt_db)
    if kontakt is None:
        try:
            kontakt = find_kontakt(vst3_dirs, ni_data)
        except LoaderError:
            kontakt = None
    reaper = settings.reaper_dir if is_reaper_dir(settings.reaper_dir) else None
    if reaper is None and is_reaper_dir(appdata / "REAPER"):
        reaper = appdata / "REAPER"
    return Environment(kontakt, reaper)


def _system_ui_language() -> int:
    if sys.platform != "win32":
        return 0x0409
    return int(ctypes.windll.kernel32.GetUserDefaultUILanguage())


def interface_language(settings: Settings, system: Callable[[], int] = _system_ui_language) -> str:
    if settings.language in ("ru", "en"):
        return settings.language
    return "ru" if system() & 0x3FF == RUSSIAN else "en"


@dataclass(frozen=True)
class Estimate:
    minutes: int
    megabytes: int


def estimate(count: int) -> Estimate:
    if count <= 0:
        return Estimate(0, 0)
    return Estimate(max(1, round(count * SECONDS_PER_INSTRUMENT / 60)), max(1, round(count * MEGABYTES_PER_INSTRUMENT)))
