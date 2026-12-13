"""Background update started by REAPER at launch (see install.py and the Lua startup script).

1. One instance at a time (a lock file); a second launch returns "busy" at once.
2. A quick dry run: when every chain is current and the browser folders match, nothing else runs.
3. Otherwise only new and updated NKIs are loaded into Kontakt, chains are rebuilt (REAPER sees them
   immediately), and the browser folders are written once REAPER has closed (REAPER reads them only
   at start and rewrites the file from memory, so they are never written while it runs).
4. A one-line summary goes to status.txt; the startup script shows it once in REAPER's console.
5. Without a block template for this Kontakt version, the run asks the startup script to capture
   one (need-template.txt) and picks it up from the chunk file the script leaves on the next run.
"""

from __future__ import annotations

import contextlib
import os
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import fxfolders
from .blobcache import BlobCache
from .builder import build_all
from .catalog import Instrument, exclude_libraries, load_catalog
from .i18n import t
from .loader import KontaktInstall, LoadReport
from .paths import cache_dir, plugin_label, template_name
from .rfxchain import Template, TemplateError

Load = Callable[[list[Instrument], BlobCache, Path, str], LoadReport]


@dataclass(frozen=True)
class AutoPaths:
    data: Path  # %LOCALAPPDATA%\kontakt-fxchains
    out: Path  # FXChains\Kontakt
    fxfolders: Path  # reaper-fxfolders.ini
    chunk: Path  # track chunk left by the REAPER startup script
    bundled_templates: Path

    @property
    def status(self) -> Path:
        return self.data / "status.txt"

    @property
    def need_template(self) -> Path:
        return self.data / "need-template.txt"


@dataclass
class Summary:
    state: str  # updated | up-to-date | busy | need-template
    loaded: int = 0
    written: int = 0
    removed: int = 0
    folders: str = "unchanged"  # fxfolders.FolderSync.status
    failed: list[tuple[str, str]] = field(default_factory=list)
    message: str = ""


@contextlib.contextmanager
def exclusive_lock(path: Path) -> Iterator[bool]:
    """Yields True while this process holds the lock, False if another holder has it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")  # noqa: SIM115 - held for the whole block
    try:
        try:
            _lock(handle.fileno())
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            with contextlib.suppress(OSError):
                _unlock(handle.fileno())
    finally:
        handle.close()


if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:  # pragma: no cover - the program targets Windows
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _write_status(paths: AutoPaths, stamp: float, message: str) -> None:
    paths.data.mkdir(parents=True, exist_ok=True)
    tmp = paths.status.with_name(paths.status.name + ".tmp")
    tmp.write_text(f"{int(stamp)}\t{message}\n", encoding="utf-8")
    os.replace(tmp, paths.status)


def resolve_template(paths: AutoPaths, version: int) -> Path | None:
    """The block template: one captured in this user's REAPER, else the shipped one meanwhile.

    Until a local capture exists, need-template.txt asks the REAPER startup script for one; the chunk
    it leaves is turned into the local template on the next run (chains are rebuilt only if it differs).
    """
    local = paths.data / "templates" / template_name(version)
    if paths.chunk.is_file():
        captured = Template.from_track_chunk(paths.chunk.read_text(encoding="utf-8", errors="replace"))
        if f"Kontakt {version}" not in captured.fx_line:
            raise TemplateError(f"Kontakt {version} block expected, REAPER captured: {captured.fx_line}")
        captured.dump(local, source="captured by the REAPER startup script")
        paths.chunk.unlink()
    if local.is_file():
        paths.need_template.unlink(missing_ok=True)
        return local
    paths.data.mkdir(parents=True, exist_ok=True)
    paths.need_template.write_text(plugin_label(version) + "\n", encoding="utf-8")
    bundled = paths.bundled_templates / template_name(version)
    return bundled if bundled.is_file() else None


def _message(summary: Summary, lang: str) -> str:
    parts = []
    if summary.loaded:
        parts.append(t(lang, "status_loaded", count=summary.loaded))
    if summary.written:
        parts.append(t(lang, "status_written", count=summary.written))
    if summary.removed:
        parts.append(t(lang, "status_removed", count=summary.removed))
    if summary.failed:
        parts.append(t(lang, "status_failed", count=len(summary.failed)))
    if summary.folders == "updated":
        parts.append(t(lang, "status_folders"))
    elif summary.folders == "reaper-running":
        parts.append(t(lang, "status_folders_wait"))
    return "; ".join(parts)


def run_autoupdate(
    paths: AutoPaths,
    install: KontaktInstall,
    *,
    load: Load,
    reaper_running: Callable[[], bool] = fxfolders.reaper_running,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
    poll: float = 10.0,
    wait_limit: float = 12 * 3600.0,
    exclude: Sequence[str] = (),
    lang: str = "ru",
) -> Summary:
    lock = paths.data / "autoupdate.lock"
    with exclusive_lock(lock) as locked:
        if not locked:
            return Summary("busy")
        summary, instruments = _update_chains(paths, install, load, clock, exclude, lang)
        if summary.folders != "reaper-running":
            return summary

    # The lock is free while REAPER stays open, so a manual refresh is not blocked for hours.
    started = clock()
    while reaper_running() and clock() - started < wait_limit:
        sleep(poll)
    with exclusive_lock(lock) as locked:
        if locked:  # otherwise a newer update is running and will write the folders itself
            summary.folders = fxfolders.sync_folders(
                instruments, paths.out, paths.fxfolders, reaper_running=reaper_running
            ).status
            summary.message = _message(summary, lang)
            if summary.message:
                _write_status(paths, clock(), summary.message)
    return summary


def _update_chains(
    paths: AutoPaths,
    install: KontaktInstall,
    load: Load,
    clock: Callable[[], float],
    exclude: Sequence[str],
    lang: str,
) -> tuple[Summary, list[Instrument]]:
    """Load new and updated NKIs and rebuild chains; folders="reaper-running" means they still differ."""
    template_file = resolve_template(paths, install.version)
    if template_file is None:  # need-template.txt is already written: REAPER captures one at its next start
        message = t(lang, "status_template", version=install.version)
        _write_status(paths, clock(), message)
        return Summary("need-template", message=message), []

    template = Template.load(template_file)
    instruments = exclude_libraries(load_catalog(install.database), exclude)
    cache = BlobCache(cache_dir(install.version, paths.data))
    plan = build_all(instruments, cache, template, paths.out, dry_run=True)
    folders_plan = fxfolders.sync_folders(instruments, paths.out, paths.fxfolders, dry_run=True)
    if not (plan.missing or plan.stale or plan.written or plan.removed or folders_plan.pending):
        return Summary("up-to-date"), instruments

    summary = Summary("updated")
    todo = set(plan.missing) | set(plan.stale)
    if todo:
        loaded = load([inst for inst in instruments if inst.key in todo], cache, install.plugin, str(install.version))
        summary.loaded, summary.failed = len(loaded.loaded), loaded.failed
        cache.rescan()
    report = build_all(instruments, cache, template, paths.out)
    summary.written, summary.removed = len(report.written), len(report.removed)
    if fxfolders.sync_folders(instruments, paths.out, paths.fxfolders, dry_run=True).pending:
        summary.folders = "reaper-running"  # chains are already in REAPER; folders wait for it to close
    summary.message = _message(summary, lang)
    if summary.message:
        _write_status(paths, clock(), summary.message)
    return summary, instruments
