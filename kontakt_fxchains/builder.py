"""Writes and maintains the .RfxChain tree under REAPER's FXChains folder.

A manifest next to the chains records, for every file this tool wrote, the NKI it came from,
the NKI's mtime and the template fingerprint. A chain is up to date while those still match,
even if the state cache has since been cleared. Only files listed in the manifest are ever
overwritten or deleted; chains the user saved by hand are left alone.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .blobcache import BlobCache, InvalidBlob, Status, mtime_ticks, read_state
from .catalog import Instrument, matches
from .rfxchain import Template, build_chain

DEFAULT_OUT = Path(os.path.expandvars(r"%APPDATA%\REAPER\FXChains\Kontakt"))
MANIFEST = ".kontakt-fxchains.json"
SUFFIX = ".RfxChain"


@dataclass
class BuildReport:
    written: list[str] = field(default_factory=list)  # instrument keys
    unchanged: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # no chain yet and no fresh state in the cache
    stale: list[str] = field(default_factory=list)  # chain kept, but the NKI changed since
    removed: list[str] = field(default_factory=list)  # chain paths relative to the output folder
    errors: list[tuple[str, str]] = field(default_factory=list)


def chain_path(out_root: Path, inst: Instrument) -> Path:
    """<out>\\<library>\\<folders inside Instruments>\\<NKI name>.RfxChain; REAPER shows this path."""
    *folders, name = inst.key.split("/")
    return out_root.joinpath(*folders, name + SUFFIX)


def _load_manifest(path: Path) -> dict[str, dict[str, Any]]:
    try:
        chains = json.loads(path.read_text(encoding="utf-8")).get("chains", {})
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise OSError(f"повреждён манифест {path}: {exc}") from exc
    return chains if isinstance(chains, dict) else {}


def _save_manifest(path: Path, chains: dict[str, dict[str, Any]]) -> None:
    doc = {"format": 1, "chains": dict(sorted(chains.items()))}
    _atomic_write(path, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(tmp, path)


def _prune_empty(folder: Path, out_root: Path) -> None:
    while folder != out_root and out_root in folder.parents:
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def build_all(
    instruments: list[Instrument],
    cache: BlobCache,
    template: Template,
    out_root: Path,
    *,
    only: Sequence[str] = (),
    dry_run: bool = False,
    force: bool = False,
) -> BuildReport:
    """Bring the chain tree in line with the catalog. ``only``: globs over instrument keys."""
    report = BuildReport()
    manifest_path = out_root / MANIFEST
    entries = _load_manifest(manifest_path)
    fingerprint = template.fingerprint()
    known: set[str] = set()  # lower-cased: Windows file names ignore case
    changed = False
    try:
        for inst in instruments:
            path = chain_path(out_root, inst)
            rel = inst.key + SUFFIX
            if rel.lower() in known:
                report.errors.append((inst.key, f"второй NKI с тем же именем цепочки: {inst.nki_path}"))
                continue
            known.add(rel.lower())
            if not matches(inst, only):
                continue
            try:
                ticks = mtime_ticks(inst.nki_path)
            except OSError as exc:
                report.errors.append((inst.key, f"NKI недоступен: {exc}"))
                continue
            entry = entries.get(rel)
            current = (
                entry is not None
                and entry.get("nki_ticks") == ticks
                and entry.get("template") == fingerprint
                and entry.get("name") == inst.display_name
            )
            if current and path.exists() and not force:
                report.unchanged.append(inst.key)
                continue
            if path.exists() and entry is None and not force:
                report.errors.append((inst.key, f"файл создан не генератором, оставлен: {path}"))
                continue
            found = cache.lookup(inst.nki_path)
            if found.status is not Status.FRESH or found.blob is None:
                (report.stale if entry is not None and path.exists() else report.missing).append(inst.key)
                continue
            try:
                text = build_chain(template, read_state(found.blob), inst.display_name)
            except (InvalidBlob, OSError) as exc:
                report.errors.append((inst.key, str(exc)))
                continue
            report.written.append(inst.key)
            if not dry_run:
                _atomic_write(path, text)
                entries[rel] = {
                    "nki": str(inst.nki_path),
                    "library_root": str(inst.library_root),
                    "nki_ticks": ticks,
                    "blob": found.blob.name,
                    "template": fingerprint,
                    "name": inst.display_name,
                }
                changed = True

        for rel in sorted(r for r in entries if r.lower() not in known):
            if not Path(entries[rel].get("library_root", "")).is_dir():
                report.errors.append((rel, "папка библиотеки недоступна, цепочка оставлена"))
                continue
            report.removed.append(rel)
            if not dry_run:
                target = out_root.joinpath(*rel.split("/"))
                target.unlink(missing_ok=True)
                _prune_empty(target.parent, out_root)
                del entries[rel]
                changed = True
    finally:
        if changed:
            _save_manifest(manifest_path, entries)
    return report
