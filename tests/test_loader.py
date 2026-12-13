"""Own NKI loader (kontakt-loader.exe) driven from Python: Kontakt lookup, batches, failures, crash, hang, cancel."""

from __future__ import annotations

import json
import os
import queue
import struct
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kontakt_fxchains.blobcache import BlobCache, Status
from kontakt_fxchains.catalog import Instrument
from kontakt_fxchains.loader import LoaderError, find_kontakt, load_instruments

ROOT = Path("Lib")


def state(payload: bytes = b"x") -> bytes:
    body = struct.pack("<I", 1) + b"hsin" + payload
    return struct.pack("<Q", 8 + len(body)) + body


class FakeLoader:
    """A kontakt-loader process: answers each job line according to a per-NKI script."""

    def __init__(self, args: list[str], script: dict[str, str], log: list[list[str]]) -> None:
        self.args, self.script, self.killed = args, script, threading.Event()
        self.lines: queue.Queue[str | tuple[str, str] | None] = queue.Queue()
        self.returncode: int | None = None
        self.ready_sent = False
        self.jobs: list[str] = []
        log.append(self.jobs)
        self.stdin = self

    def write(self, text: str) -> int:
        for line in text.splitlines():
            if line:
                nki, out = line.split("\t")
                self.jobs.append(nki)
                self._answer(nki, out)
        return len(text)

    def _answer(self, nki: str, out: str) -> None:
        if self.script.get("*") == "dead":  # crashed or hung: says nothing more
            return
        action = self.script.get(Path(nki).stem, "ok")
        if not self.ready_sent:
            self.ready_sent = True
            self.lines.put('{"event":"ready","plugin":"Kontakt 8","version":"8.8.0"}')
        if action == "fatal":
            self.lines.put('{"event":"fatal","error":"no audio module class"}')
            self.lines.put(None)
            return
        self.lines.put("[kontakt.app] noise that is not JSON")
        self.lines.put(json.dumps({"event": "start", "nki": nki}))
        if action in ("crash", "hang"):
            if action == "crash":
                self.lines.put(None)
            self.script = {"*": "dead"}
            return
        status = "ok" if action == "ok" else action
        result = json.dumps({"event": "result", "nki": nki, "status": status, "error": "x"})
        self.lines.put((result, out) if action == "ok" else result)  # the state file appears with its result

    def close(self) -> None:
        if self.script.get("*") != "dead":
            self.lines.put('{"event":"done"}')
            self.lines.put(None)

    def flush(self) -> None:
        pass

    @property
    def stdout(self) -> Iterator[str]:
        while not self.killed.is_set():  # a killed process says nothing more
            try:
                line = self.lines.get(timeout=0.05)
            except queue.Empty:
                if self.killed.is_set():
                    return
                continue
            if line is None:
                return
            if isinstance(line, tuple):
                if self.killed.wait(0.15):  # loading takes time: a kill in the meantime loses this one
                    return
                line, out = line
                Path(out).write_bytes(state())
            yield line + "\n"

    def kill(self) -> None:
        self.killed.set()

    def wait(self, timeout: float | None = None) -> int:
        return 0


def make_instruments(tmp_path: Path, names: list[str]) -> list[Instrument]:
    out = []
    for name in names:
        nki = tmp_path / "Lib" / "Instruments" / f"{name}.nki"
        nki.parent.mkdir(parents=True, exist_ok=True)
        if not nki.exists():
            nki.write_bytes(b"nki")
        out.append(Instrument(nki, "Lib", tmp_path / "Lib"))
    return out


def run(tmp_path: Path, names: list[str], script: dict[str, str], **kwargs: Any) -> tuple[Any, list[list[str]]]:
    instruments = make_instruments(tmp_path, names)
    cache_dir = tmp_path / "cache"
    log: list[list[str]] = []

    def spawn(args: list[str]) -> FakeLoader:
        return FakeLoader(args, script, log)

    options: dict[str, Any] = {"loader": Path("kontakt-loader.exe"), "plugin": Path("Kontakt 8.vst3"), "tag": "8"}
    options.update(kwargs)
    report = load_instruments(instruments, BlobCache(cache_dir), spawn=spawn, **options)
    return report, log


def test_find_kontakt_prefers_8_then_7(tmp_path: Path) -> None:
    vst3, ni = tmp_path / "VST3", tmp_path / "NI"
    for version in (7, 8):
        (ni / f"Kontakt {version}").mkdir(parents=True)
        (ni / f"Kontakt {version}" / "komplete.db3").write_bytes(b"db")
    vst3.mkdir()
    (vst3 / "Kontakt 7.vst3").write_bytes(b"dll")
    assert find_kontakt([vst3], ni).version == 7  # Kontakt 8 data exists, its plug-in does not
    (vst3 / "Kontakt 8.vst3").mkdir()  # a VST3 bundle folder also counts
    found = find_kontakt([tmp_path / "missing", vst3], ni)
    expected = (8, vst3 / "Kontakt 8.vst3", ni / "Kontakt 8" / "komplete.db3")
    assert (found.version, found.plugin, found.database) == expected
    with pytest.raises(LoaderError, match="Kontakt"):
        find_kontakt([tmp_path / "missing"], ni)


def test_loads_missing_instruments_in_batches(tmp_path: Path) -> None:
    progress: list[str] = []
    report, log = run(tmp_path, ["A", "B", "C"], {}, batch=2, progress=progress.append)
    assert report.loaded == ["Lib/A", "Lib/B", "Lib/C"] and report.failed == []
    assert [len(jobs) for jobs in log] == [2, 1]
    cache = BlobCache(tmp_path / "cache")
    assert all(cache.lookup(i.nki_path).status is Status.FRESH for i in make_instruments(tmp_path, ["A", "B", "C"]))
    assert len(progress) == 3 and progress[-1].startswith("[3/3]")

    again, log = run(tmp_path, ["A", "B", "C"], {})  # everything cached: no loader process at all
    assert (again.loaded, log) == ([], [])


def test_failures_are_reported_in_russian(tmp_path: Path) -> None:
    report, _ = run(tmp_path, ["A", "B", "C"], {"A": "unchanged", "B": "no_drop_target"})
    assert report.loaded == ["Lib/C"]
    assert dict(report.failed) == {
        "Lib/A": "Kontakt не загрузил инструмент",
        "Lib/B": "редактор Kontakt не принял перетаскивание",
    }


def test_crash_marks_instrument_and_continues(tmp_path: Path) -> None:
    report, log = run(tmp_path, ["A", "B", "C"], {"B": "crash"}, batch=10)
    assert report.loaded == ["Lib/A", "Lib/C"]
    assert report.failed == [("Lib/B", "загрузчик аварийно завершился на этом инструменте")]
    assert [[Path(j).stem for j in jobs] for jobs in log] == [["A", "B", "C"], ["C"]]


def test_hang_is_killed_by_watchdog(tmp_path: Path) -> None:
    report, log = run(tmp_path, ["A", "B"], {"A": "hang"}, timeout=0.2, watchdog=0.3)
    assert report.failed == [("Lib/A", "загрузчик завис на этом инструменте")]
    assert report.loaded == ["Lib/B"] and len(log) == 2


def test_fatal_start_raises(tmp_path: Path) -> None:
    with pytest.raises(LoaderError, match="no audio module class"):
        run(tmp_path, ["A"], {"A": "fatal"})


def test_cancel_kills_the_loader(tmp_path: Path) -> None:
    spawned: list[FakeLoader] = []
    instruments = make_instruments(tmp_path, ["A", "B"])

    def spawn(args: list[str]) -> FakeLoader:
        spawned.append(FakeLoader(args, {}, []))
        return spawned[-1]

    def interrupt(_: str) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        load_instruments(
            instruments, BlobCache(tmp_path / "cache"), loader=Path("l.exe"), plugin=Path("k.vst3"), tag="8",
            spawn=spawn, progress=interrupt,
        )  # fmt: skip
    assert spawned[0].killed.is_set()
    assert "--plugin" in spawned[0].args and os.fspath(Path("k.vst3")) in spawned[0].args


def test_events_and_pause(tmp_path: Path) -> None:
    events: list[tuple[str, str, str | None]] = []
    pause = threading.Event()

    def started(inst: Instrument) -> None:
        events.append(("start", inst.name, None))

    def finished(inst: Instrument, reason: str | None) -> None:
        events.append(("result", inst.name, reason))
        if inst.name == "B":
            pause.set()  # the user presses "Pause" after the second instrument

    report, log = run(
        tmp_path, ["A", "B", "C", "D"], {"B": "unchanged"}, batch=10, on_start=started, on_result=finished, cancel=pause
    )
    assert events == [
        ("start", "A", None), ("result", "A", None),
        ("start", "B", None), ("result", "B", "Kontakt не загрузил инструмент"),
    ]  # fmt: skip
    assert report.cancelled and report.loaded == ["Lib/A"] and len(log) == 1  # stopped at once, no new loader

    resumed, _ = run(tmp_path, ["A", "B", "C", "D"], {})  # "Continue": only what is still missing
    assert resumed.loaded == ["Lib/B", "Lib/C", "Lib/D"] and not resumed.cancelled
