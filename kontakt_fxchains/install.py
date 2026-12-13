"""Install into REAPER: a startup script that runs `autoupdate` in the background at every REAPER start.

The script goes to Scripts\\kontakt-fxchains\\startup.lua and is called from a managed block in
Scripts\\__startup.lua; other content of that file (for example other tools' blocks) is kept.
Uninstall removes both; --purge also removes the generated chains, our browser folders and data.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from . import fxfolders
from .builder import MANIFEST

BEGIN = "-- >>> kontakt-fxchains (managed by `kontakt-fxchains install`, do not edit)"
END = "-- <<< kontakt-fxchains"
_BLOCK = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"[ \t]*(?:\r?\n)?", re.DOTALL)
STARTUP_TEMPLATE = Path(__file__).with_name("lua") / "startup.lua"
BACKUP_SUFFIX = ".kontakt-fxchains.bak"


def add_startup_block(text: str, script: Path) -> str:
    """``text`` with exactly one managed block that runs ``script``, appended at the end."""
    text = remove_startup_block(text)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f"{BEGIN}\ndofile([==[{script}]==])\n{END}\n"


def remove_startup_block(text: str) -> str:
    return _BLOCK.sub("", text)


def startup_script(command: str) -> str:
    if "]==]" in command:
        raise ValueError("команда не может содержать ]==]")
    return STARTUP_TEMPLATE.read_text(encoding="utf-8").replace("{{COMMAND}}", command)


def default_command() -> str:
    """The windowless background command: the frozen auto exe, or pythonw with the source tree."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).with_name("kontakt-fxchains-auto.exe")}" autoupdate'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    runner = Path(__file__).resolve().parent.parent / "scripts" / "autoupdate.pyw"
    return f'"{pythonw}" "{runner}"'


def install(reaper_dir: Path, command: str) -> Path:
    scripts = reaper_dir / "Scripts"
    script = scripts / "kontakt-fxchains" / "startup.lua"
    script.parent.mkdir(parents=True, exist_ok=True)
    text = startup_script(command)
    if not script.exists() or script.read_text(encoding="utf-8") != text:
        script.write_text(text, encoding="utf-8")
    startup = scripts / "__startup.lua"
    original = startup.read_text(encoding="utf-8") if startup.exists() else ""
    backup = startup.with_name(startup.name + BACKUP_SUFFIX)
    if startup.exists() and not backup.exists():
        shutil.copyfile(startup, backup)
    updated = add_startup_block(original, script)
    if updated != original:
        startup.write_text(updated, encoding="utf-8")
    return script


def _remove_chains(out: Path) -> None:
    manifest = out / MANIFEST
    if not manifest.exists():
        return
    chains = json.loads(manifest.read_text(encoding="utf-8")).get("chains", {})
    for rel in chains:
        target = out.joinpath(*rel.split("/"))
        target.unlink(missing_ok=True)
        folder = target.parent
        while folder != out and out in folder.parents and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    manifest.unlink()


def uninstall(
    reaper_dir: Path,
    data_dir: Path,
    *,
    purge: bool = False,
    out: Path | None = None,
    fxfolders_ini: Path | None = None,
    reaper_running: Callable[[], bool] = fxfolders.reaper_running,
) -> list[str]:
    """Remove the startup hook; with ``purge`` also chains, our browser folders and data. Returns notes."""
    notes: list[str] = []
    startup = reaper_dir / "Scripts" / "__startup.lua"
    if startup.exists():
        text = startup.read_text(encoding="utf-8")
        cleaned = remove_startup_block(text)
        if cleaned != text:
            startup.write_text(cleaned, encoding="utf-8")
    shutil.rmtree(reaper_dir / "Scripts" / "kontakt-fxchains", ignore_errors=True)
    if not purge:
        return notes
    if out is not None:
        _remove_chains(out)
    folders_left = (
        fxfolders_ini is not None
        and fxfolders_ini.exists()
        and fxfolders.remove_folders(fxfolders_ini, reaper_running) == "reaper-running"
    )
    if folders_left:
        notes.append("папки браузера FX не убраны: REAPER запущен (повторите uninstall --purge при закрытом)")
    shutil.rmtree(data_dir, ignore_errors=True)
    return notes
