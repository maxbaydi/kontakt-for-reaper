"""Where kontakt-fxchains keeps its data and finds Kontakt block templates."""

from __future__ import annotations

import os
from pathlib import Path

DATA_DIR = Path(os.path.expandvars(r"%LOCALAPPDATA%\kontakt-fxchains"))
REAPER_DIR = Path(os.path.expandvars(r"%APPDATA%\REAPER"))
BUNDLED_TEMPLATES = Path(__file__).with_name("templates")
REAPER_CHUNK = REAPER_DIR / "kontakt-fxchains-track.chunk"  # written by the REAPER startup script


def template_name(version: int) -> str:
    return f"kontakt{version}-vst3.json"


def find_template(version: int, data_dir: Path = DATA_DIR, bundled: Path = BUNDLED_TEMPLATES) -> Path | None:
    """A template captured on this machine wins over the one shipped with the program."""
    for folder in (data_dir / "templates", bundled):
        candidate = folder / template_name(version)
        if candidate.is_file():
            return candidate
    return None


def cache_dir(version: int, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / "cache" / f"kontakt{version}"


def plugin_label(version: int) -> str:
    """How REAPER's TrackFX_AddByName finds the plug-in."""
    return f"VST3i:Kontakt {version} (Native Instruments)"


def rotate_log(path: Path, max_bytes: int = 5_000_000) -> None:
    """Keep one previous log (.1) once the file grows past ``max_bytes``."""
    try:
        if path.stat().st_size > max_bytes:
            path.replace(path.with_name(path.name + ".1"))
    except OSError:
        pass
