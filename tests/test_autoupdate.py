"""Background update at REAPER start: quick no-op, new instruments, waiting for REAPER, lock, template capture."""

from __future__ import annotations

import sqlite3
import struct
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kontakt_fxchains.autoupdate import AutoPaths, exclusive_lock, run_autoupdate
from kontakt_fxchains.blobcache import BlobCache, blob_name
from kontakt_fxchains.catalog import Instrument
from kontakt_fxchains.loader import KontaktInstall, LoadReport
from kontakt_fxchains.rfxchain import Template, build_chain

FX_LINE = '<VST "VST3i: Kontakt 8 (Native Instruments) (64 out)" "Kontakt 8.vst3" 0 "" 952745140{56} ""'


def state(payload: bytes) -> bytes:
    body = struct.pack("<I", 1) + b"hsin" + payload
    return struct.pack("<Q", 8 + len(body)) + body


def template() -> Template:
    header = struct.pack("<IIII", 952745140, 0xFEED5EEE, 0, 1) + struct.pack("<Q", 1)
    return Template(FX_LINE, header + struct.pack("<III", 0, 1, 0xFFFF), b"\0" * 6)


@pytest.fixture
def env(tmp_path: Path) -> SimpleNamespace:
    root = tmp_path / "Lib"
    db = tmp_path / "komplete.db3"
    con = sqlite3.connect(db)
    con.execute("create table k_content_path (id integer, path text, alias text, content_type integer)")
    con.execute("create table k_sound_info (id integer, file_name text, file_ext text, content_path_id integer)")
    con.execute("insert into k_content_path values (1, ?, 'Strings', 2)", (str(root),))
    nkis = []
    for i, name in enumerate(["Violins", "Cellos"]):
        nki = root / "Instruments" / f"{name}.nki"
        nki.parent.mkdir(parents=True, exist_ok=True)
        nki.write_bytes(b"nki")
        con.execute("insert into k_sound_info values (?, ?, 'nki', 1)", (i, str(nki)))
        nkis.append(nki)
    con.commit()
    con.close()
    bundled = tmp_path / "bundled"
    template().dump(bundled / "kontakt8-vst3.json")
    paths = AutoPaths(
        data=tmp_path / "data", out=tmp_path / "FXChains" / "Kontakt", fxfolders=tmp_path / "reaper-fxfolders.ini",
        chunk=tmp_path / "kontakt-fxchains-track.chunk", bundled_templates=bundled,
    )  # fmt: skip
    install = KontaktInstall(8, tmp_path / "Kontakt 8.vst3", db)
    return SimpleNamespace(paths=paths, install=install, nkis=nkis, loads=[], tmp=tmp_path)


def fake_load(env: SimpleNamespace, fail: set[str] | None = None) -> Any:
    def load(instruments: list[Instrument], cache: BlobCache, plugin: Path, tag: str) -> LoadReport:
        env.loads.append([i.name for i in instruments])
        report = LoadReport()
        cache.directory.mkdir(parents=True, exist_ok=True)
        for inst in instruments:
            if inst.name in (fail or set()):
                report.failed.append((inst.key, "Kontakt не загрузил инструмент"))
            else:
                (cache.directory / blob_name(inst.nki_path, tag)).write_bytes(state(inst.name.encode()))
                report.loaded.append(inst.key)
        return report

    return load


class Reaper:
    """REAPER that runs for `polls` checks, on a clock advanced by sleep()."""

    def __init__(self, polls: int, lock: Path | None = None) -> None:
        self.polls, self.now, self.sleeps = polls, 1_000_000.0, 0
        self.lock, self.lock_free_while_waiting = lock, []  # type: ignore[var-annotated]

    def running(self) -> bool:
        if self.lock is not None and self.sleeps:  # waiting for REAPER: a manual refresh may run meanwhile
            with exclusive_lock(self.lock) as free:
                self.lock_free_while_waiting.append(free)
        self.polls -= 1
        return self.polls >= 0

    def sleep(self, seconds: float) -> None:
        self.sleeps += 1
        self.now += seconds


def run(env: SimpleNamespace, reaper: Reaper, **kwargs: Any) -> Any:
    options: dict[str, Any] = {"load": fake_load(env), "reaper_running": reaper.running, "sleep": reaper.sleep}
    options.update(kwargs)
    return run_autoupdate(env.paths, env.install, clock=lambda: reaper.now, **options)


def status(env: SimpleNamespace) -> str:
    return str((env.paths.data / "status.txt").read_text(encoding="utf-8"))


def test_new_instruments_then_quick_noop(env: SimpleNamespace) -> None:
    reaper = Reaper(polls=3, lock=env.paths.data / "autoupdate.lock")  # folders wait for REAPER to close
    first = run(env, reaper, poll=10)
    assert reaper.lock_free_while_waiting == [True, True, True, False]  # re-locked to write the folders
    assert env.loads == [["Cellos", "Violins"]]
    assert (first.state, first.loaded, first.written, first.folders) == ("updated", 2, 2, "updated")
    assert (env.paths.out / "Strings" / "Violins.RfxChain").is_file()
    assert reaper.sleeps == 3 and "Kontakt - Strings" in env.paths.fxfolders.read_text(encoding="utf-8")
    stamp, message = status(env).rstrip("\n").split("\t")
    assert stamp == str(int(reaper.now)) and "загружено инструментов: 2" in message and "папки" in message

    second = run(env, Reaper(polls=5))  # nothing changed: no loader, no waiting, status untouched
    assert (second.state, env.loads[1:]) == ("up-to-date", [])
    assert status(env).split("\t")[0] == stamp


def test_folders_wait_has_a_limit_and_failures_are_reported(env: SimpleNamespace) -> None:
    reaper = Reaper(polls=10**6)
    summary = run(env, reaper, load=fake_load(env, fail={"Cellos"}), poll=600, wait_limit=3600)
    assert (summary.loaded, summary.written, summary.folders) == (1, 1, "reaper-running")
    assert reaper.sleeps == 6
    message = status(env)
    assert "не загрузилось: 1" in message and "после закрытия REAPER" in message
    assert summary.failed == [("Strings/Cellos", "Kontakt не загрузил инструмент")]


def test_second_instance_is_busy(env: SimpleNamespace) -> None:
    with exclusive_lock(env.paths.data / "autoupdate.lock") as locked:
        assert locked
        with exclusive_lock(env.paths.data / "autoupdate.lock") as again:
            assert not again
        assert run(env, Reaper(polls=0)).state == "busy" and env.loads == []
    assert run(env, Reaper(polls=0)).state == "updated"


def test_missing_template_is_captured_through_reaper(env: SimpleNamespace) -> None:
    (env.paths.bundled_templates / "kontakt8-vst3.json").unlink()
    need = env.paths.data / "need-template.txt"
    first = run(env, Reaper(polls=0))
    assert first.state == "need-template" and env.loads == []
    assert need.read_text(encoding="utf-8").strip() == "VST3i:Kontakt 8 (Native Instruments)"
    assert "шаблон" in status(env)

    track = "<TRACK\n<FXCHAIN\n" + build_chain(template(), state(b"empty"), "") + ">\n>\n"
    env.paths.chunk.write_text(track, encoding="utf-8")  # what the REAPER startup script leaves
    second = run(env, Reaper(polls=0))
    assert second.state == "updated" and second.written == 2
    assert (env.paths.data / "templates" / "kontakt8-vst3.json").is_file()
    assert not need.exists() and not env.paths.chunk.exists()


def test_bundled_template_works_at_once_and_a_local_one_is_requested(env: SimpleNamespace) -> None:
    need = env.paths.data / "need-template.txt"
    first = run(env, Reaper(polls=0))
    assert first.state == "updated" and first.written == 2  # the shipped template is used meanwhile
    assert need.read_text(encoding="utf-8").strip() == "VST3i:Kontakt 8 (Native Instruments)"
    track = "<TRACK\n<FXCHAIN\n" + build_chain(template(), state(b"empty"), "") + ">\n>\n"
    env.paths.chunk.write_text(track, encoding="utf-8")
    second = run(env, Reaper(polls=0))
    assert second.state == "up-to-date" and not need.exists()  # same block as the shipped one: nothing to redo
    assert (env.paths.data / "templates" / "kontakt8-vst3.json").is_file()


def test_switched_off_library_and_english_status(env: SimpleNamespace) -> None:
    run(env, Reaper(polls=0), lang="en")
    assert "instruments loaded: 2" in status(env)
    off = run(env, Reaper(polls=0), exclude=["strings"], lang="en")
    assert (off.removed, env.loads[1:]) == (2, [])
    assert not (env.paths.out / "Strings").exists() and "chains removed: 2" in status(env)
