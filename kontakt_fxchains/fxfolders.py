"""REAPER FX browser folders (reaper-fxfolders.ini) listing the Kontakt chains by library section.

REAPER shows an FX chain by its path below the FXChains folder and lists every chain in one flat
"FX Chains" node. To browse by library, this module adds one-level user folders ("Folders" in the
browser's left pane), one per library: "Kontakt - Nucleus", "Kontakt - Cinematic Studio Strings". A chain item in
such a folder is ``Type=1000`` with ``Item=<path below FXChains, "/"-separated, no extension>``.

REAPER keeps the file in memory and rewrites it whenever folders change, so the file is only
written while REAPER is closed. Folders this tool created are recorded in a state file next to
the ini; every other folder and section is kept as it was.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .builder import SUFFIX, chain_path
from .catalog import Instrument

DEFAULT_INI = Path(os.path.expandvars(r"%APPDATA%\REAPER\reaper-fxfolders.ini"))
PREFIX = "Kontakt - "
CHAIN_TYPE = 1000
STATE_SUFFIX = ".kontakt-fxchains.json"
BACKUP_SUFFIX = ".kontakt-fxchains.bak"
_FOLDER_SECTION = re.compile(r"^Folder(\d+)$")
_FOLDERS_KEY = re.compile(r"^(Name\d+|Id\d+|NbFolders)$")

Plan = list[tuple[str, list[str]]]


@dataclass(frozen=True)
class FolderSync:
    status: str  # updated | unchanged | reaper-running | pending (dry run)
    folders: int
    items: int
    pending: bool


def reaper_running() -> bool:
    """True if reaper.exe runs (or the check itself fails: then writing is not safe)."""
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq reaper.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=15, check=False,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return True
    return "reaper.exe" in result.stdout.lower()


def plan_folders(instruments: list[Instrument], out_root: Path) -> Plan:
    """(folder name, chain items) for every built chain: one folder per library, items in library order."""
    fxchains_root = out_root.parent
    groups: dict[str, tuple[str, list[str]]] = {}
    seen: set[str] = set()
    for inst in sorted(instruments, key=lambda i: i.key.lower()):
        path = chain_path(out_root, inst)
        if not path.is_file():
            continue
        item = "/".join(path.relative_to(fxchains_root).parts)[: -len(SUFFIX)]
        if item.lower() in seen:
            continue
        seen.add(item.lower())
        groups.setdefault(inst.library.lower(), (PREFIX + inst.library, []))[1].append(item)
    return [groups[group] for group in sorted(groups)]


def _parse(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """(lines before the first section, [(section, non-empty lines)]) in file order."""
    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            sections.append((stripped[1:-1], []))
        elif stripped:
            (sections[-1][1] if sections else preamble).append(line)
    return preamble, sections


def _values(lines: list[str]) -> dict[str, str]:
    pairs = (line.split("=", 1) for line in lines if "=" in line)
    return {key.strip(): value for key, value in pairs}


def merge_folders(text: str, plan: Plan, owned: set[str]) -> tuple[str, bool]:
    """reaper-fxfolders.ini text with ``plan`` replacing the owned folders; (text, changed)."""
    if not text.strip() and not plan:
        return text, False
    preamble, sections = _parse(text)
    folders_lines = next((lines for name, lines in sections if name == "Folders"), [])
    values = _values(folders_lines)
    # REAPER keeps a folder's items in [Folder<Id>]; the position i only orders the folders in the browser.
    contents = {m.group(1): lines for name, lines in sections if (m := _FOLDER_SECTION.match(name))}
    count = int(values.get("NbFolders", "0") or 0)
    existing = []
    for i in range(count):
        folder_id = values.get(f"Id{i}", str(i))
        existing.append((values.get(f"Name{i}", ""), folder_id, contents.get(folder_id, [])))

    replaced = owned | {name for name, _ in plan}
    ids: dict[str, str] = {}
    for name, folder_id, _ in existing:
        ids.setdefault(name, folder_id)
    next_id = max((int(folder_id) for _, folder_id, _ in existing if folder_id.isdigit()), default=-1) + 1
    final = [folder for folder in existing if folder[0] not in replaced]
    for name, items in plan:
        folder_id = ids.get(name, "")
        if not folder_id:
            folder_id, next_id = str(next_id), next_id + 1
        lines = [f"Item{j}={item}" for j, item in enumerate(items)] + [f"Nb={len(items)}"]
        final.append((name, folder_id, lines + [f"Type{j}={CHAIN_TYPE}" for j in range(len(items))]))

    out: list[tuple[str, list[str]]] = [(f"Folder{folder_id}", lines) for _, folder_id, lines in final]
    index = [line for i, (name, fid, _) in enumerate(final) for line in (f"Id{i}={fid}", f"Name{i}={name}")]
    extra = [line for line in folders_lines if not _FOLDERS_KEY.match(line.split("=", 1)[0].strip())]
    out.append(("Folders", [*index, f"NbFolders={len(final)}", *extra]))
    out += [(name, lines) for name, lines in sections if name != "Folders" and not _FOLDER_SECTION.match(name)]

    result = "".join(line + "\r\n" for line in preamble)
    result += "".join(f"[{name}]\r\n" + "".join(line + "\r\n" for line in lines) + "\r\n" for name, lines in out)
    return result, result != text


def _load_owned(state: Path) -> set[str]:
    try:
        return set(json.loads(state.read_text(encoding="utf-8")).get("folders", []))
    except FileNotFoundError:
        return set()
    except (OSError, ValueError) as exc:
        raise OSError(f"повреждён файл состояния папок {state}: {exc}") from exc


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def sync_folders(
    instruments: list[Instrument],
    out_root: Path,
    ini_path: Path,
    reaper_running: Callable[[], bool] = reaper_running,
    dry_run: bool = False,
) -> FolderSync:
    """Bring REAPER's FX browser folders in line with the built chains."""
    plan = plan_folders(instruments, out_root)
    names = [name for name, _ in plan]
    state = ini_path.with_name(ini_path.name + STATE_SUFFIX)
    owned = _load_owned(state)
    original = ini_path.read_bytes().decode("utf-8", "surrogateescape") if ini_path.exists() else ""
    text, changed = merge_folders(original, plan, owned)
    totals = (len(plan), sum(len(items) for _, items in plan))

    def record() -> None:
        _write(state, (json.dumps({"format": 1, "folders": names}, ensure_ascii=False, indent=1) + "\n").encode())

    if not changed:
        if owned != set(names) and not dry_run:
            record()
        return FolderSync("unchanged", *totals, pending=False)
    if dry_run:
        return FolderSync("pending", *totals, pending=True)
    if reaper_running():
        return FolderSync("reaper-running", *totals, pending=True)
    if ini_path.exists():
        shutil.copyfile(ini_path, ini_path.with_name(ini_path.name + BACKUP_SUFFIX))
    _write(ini_path, text.encode("utf-8", "surrogateescape"))
    record()
    return FolderSync("updated", *totals, pending=False)


def remove_folders(ini_path: Path, reaper_running: Callable[[], bool] = reaper_running) -> str:
    """Remove every folder this tool created (uninstall). Returns a FolderSync status."""
    state = ini_path.with_name(ini_path.name + STATE_SUFFIX)
    owned = _load_owned(state)
    original = ini_path.read_bytes().decode("utf-8", "surrogateescape") if ini_path.exists() else ""
    text, changed = merge_folders(original, [], owned)
    if not changed:
        state.unlink(missing_ok=True)
        return "unchanged"
    if reaper_running():
        return "reaper-running"
    shutil.copyfile(ini_path, ini_path.with_name(ini_path.name + BACKUP_SUFFIX))
    _write(ini_path, text.encode("utf-8", "surrogateescape"))
    state.unlink(missing_ok=True)
    return "updated"
