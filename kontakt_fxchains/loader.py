"""Own NKI loader: drives native kontakt-loader.exe (see native/loader) instead of Eclectic.

The loader hosts Kontakt, drops each NKI on its hidden editor and writes the settled plug-in
state into our cache. It is started for batches of instruments; a crash or hang inside Kontakt
costs only the instrument in progress: that one is reported and the rest of the batch goes to a
new loader process. Protocol: see native/loader/src/protocol.h.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .blobcache import BlobCache, Status, blob_name
from .catalog import Instrument
from .paths import DATA_DIR, rotate_log

DEFAULT_VST3_DIRS = [
    Path(os.path.expandvars(r"%COMMONPROGRAMFILES%\VST3")),
    Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\Common\VST3")),
]
DEFAULT_NI_DATA = Path(os.path.expandvars(r"%LOCALAPPDATA%\Native Instruments"))
VERSIONS = (8, 7)

REASONS = {
    "unchanged": "Kontakt не загрузил инструмент",
    "no_drop_target": "редактор Kontakt не принял перетаскивание",
    "rejected": "Kontakt отказался принять файл",
    "timeout": "инструмент грузился дольше таймаута",
}
CRASHED = "загрузчик аварийно завершился на этом инструменте"
HUNG = "загрузчик завис на этом инструменте"


class LoaderError(Exception):
    """Kontakt or the loader cannot be started."""


@dataclass(frozen=True)
class KontaktInstall:
    version: int
    plugin: Path
    database: Path


@dataclass
class LoadReport:
    loaded: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)
    cancelled: bool = False  # stopped by ``cancel``; what was loaded stays in the cache


def find_kontakt(vst3_dirs: Sequence[Path] = DEFAULT_VST3_DIRS, ni_data: Path = DEFAULT_NI_DATA) -> KontaktInstall:
    """The newest Kontakt with both its library database and its VST3 plug-in installed."""
    for version in VERSIONS:
        database = ni_data / f"Kontakt {version}" / "komplete.db3"
        if not database.is_file():
            continue
        for folder in vst3_dirs:
            plugin = folder / f"Kontakt {version}.vst3"
            if plugin.exists():
                return KontaktInstall(version, plugin, database)
    raise LoaderError("не найден Kontakt 8 или 7: нужны плагин VST3 и база библиотек komplete.db3")


def default_loader() -> Path:
    """kontakt-loader.exe next to the frozen app, in the package, or in the native build tree."""
    candidates = []
    if env := os.environ.get("KONTAKT_FXCHAINS_LOADER"):
        candidates.append(Path(env))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).with_name("kontakt-loader.exe"))
    here = Path(__file__).resolve().parent
    candidates += [
        here / "bin" / "kontakt-loader.exe",
        here.parent / "native" / "build" / "bin" / "Release" / "kontakt-loader.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise LoaderError("не найден kontakt-loader.exe: соберите native/ или укажите --loader")


def _popen(args: list[str]) -> Any:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
    rotate_log(DATA_DIR / "loader.log")  # Kontakt is chatty: about 60 KB per instrument
    with open(DATA_DIR / "loader.log", "a", encoding="utf-8") as log:
        return subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
            encoding="utf-8", errors="replace", creationflags=flags,
        )  # fmt: skip


def load_instruments(
    instruments: list[Instrument],
    cache: BlobCache,
    *,
    loader: Path,
    plugin: Path,
    tag: str,
    spawn: Callable[[list[str]], Any] | None = None,
    batch: int = 20,
    timeout: float = 120.0,
    settle: float = 3.0,
    watchdog: float = 60.0,
    progress: Callable[[str], None] | None = None,
    on_start: Callable[[Instrument], None] | None = None,
    on_result: Callable[[Instrument, str | None], None] | None = None,
    cancel: threading.Event | None = None,
) -> LoadReport:
    """Load every instrument without a fresh cached state; states land in ``cache.directory``."""
    say = progress or (lambda _message: None)
    report = LoadReport()
    cache.rescan()
    todo = [inst for inst in instruments if cache.lookup(inst.nki_path).status is not Status.FRESH]
    if not todo:
        return report
    cache.directory.mkdir(parents=True, exist_ok=True)
    args = [os.fspath(loader), "--plugin", os.fspath(plugin), "--timeout", f"{timeout:g}", "--settle", f"{settle:g}"]
    start = spawn or _popen
    counter = [0]

    def record(inst: Instrument, reason: str | None) -> None:
        counter[0] += 1
        if on_result is not None:
            on_result(inst, reason)
        if reason is None:
            report.loaded.append(inst.key)
            say(f"[{counter[0]}/{len(todo)}] готово: {inst.key}")
        else:
            report.failed.append((inst.key, reason))
            say(f"[{counter[0]}/{len(todo)}] ошибка ({reason}): {inst.key}")

    def run_batch(chunk: list[Instrument]) -> list[Instrument]:
        """Run one loader process; returns the instruments it never got to."""
        jobs = {os.path.normcase(os.fspath(inst.nki_path)): inst for inst in chunk}
        lines = "".join(f"{inst.nki_path}\t{cache.directory / blob_name(inst.nki_path, tag)}\n" for inst in chunk)
        process = start(args)
        events: queue.Queue[str | None] = queue.Queue()

        def read() -> None:
            try:
                for line in process.stdout:
                    events.put(line)
            finally:
                events.put(None)

        def write() -> None:
            with contextlib.suppress(OSError, ValueError):
                process.stdin.write(lines)
                process.stdin.close()

        threading.Thread(target=read, daemon=True).start()
        threading.Thread(target=write, daemon=True).start()
        finished: set[Instrument] = set()
        current: Instrument | None = None
        deadline = time.monotonic() + timeout + watchdog
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    report.cancelled = True
                    break
                try:
                    line = events.get(timeout=max(0.0, min(0.2, deadline - time.monotonic())))
                except queue.Empty:
                    if time.monotonic() < deadline:
                        continue
                    process.kill()
                    if current is not None:
                        finished.add(current)
                        record(current, HUNG)
                    elif not finished:
                        raise LoaderError("kontakt-loader не отвечает при запуске Kontakt") from None
                    break
                if line is None:
                    if current is not None:
                        finished.add(current)
                        record(current, CRASHED)
                    elif not finished:
                        log = DATA_DIR / "loader.log"
                        raise LoaderError(f"kontakt-loader завершился при запуске; подробности в {log}")
                    break
                event = _event(line)
                kind = event.get("event")
                if kind == "fatal":
                    raise LoaderError(f"Kontakt не запустился: {event.get('error', '')}")
                inst = jobs.get(os.path.normcase(str(event.get("nki", ""))))
                if kind == "start" and inst is not None:
                    current = inst
                    deadline = time.monotonic() + timeout + watchdog
                    if on_start is not None:
                        on_start(inst)
                elif kind == "result" and inst is not None:
                    status = str(event.get("status"))
                    other = f"ошибка загрузчика: {event.get('error', '')}"
                    reason = None if status == "ok" else REASONS.get(status, other)
                    finished.add(inst)
                    current = None
                    record(inst, reason)
        finally:
            with contextlib.suppress(OSError):
                process.kill()
            with contextlib.suppress(Exception):
                process.wait(timeout=10)
        return [inst for inst in chunk if inst not in finished]

    waiting = deque(todo)
    while waiting and not report.cancelled:
        chunk = [waiting.popleft() for _ in range(min(max(1, batch), len(waiting)))]
        left = run_batch(chunk)
        waiting.extendleft(reversed(left))
    return report


def _event(line: str) -> dict[str, Any]:
    """A protocol event, or {} for anything else on stdout (Kontakt prints its own log lines)."""
    text = line.strip()
    if not text.startswith("{"):
        return {}
    try:
        event = json.loads(text)
    except ValueError:
        return {}
    return event if isinstance(event, dict) else {}
