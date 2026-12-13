"""The window's logic (gui.api.Api) without a window: state, choices, the whole run, pause, busy, closing."""

from __future__ import annotations

import sqlite3
import struct
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kontakt_fxchains.autoupdate import exclusive_lock
from kontakt_fxchains.blobcache import BlobCache, blob_name
from kontakt_fxchains.catalog import Instrument
from kontakt_fxchains.gui.api import Api
from kontakt_fxchains.loader import KontaktInstall, LoadReport
from kontakt_fxchains.rfxchain import Template
from kontakt_fxchains.settings import Environment, Settings

LIBS = {"Strings": ["Violins", "Cellos"], "Perc": ["Timpani"]}


def state(payload: bytes) -> bytes:
    body = struct.pack("<I", 1) + b"hsin" + payload
    return struct.pack("<Q", 8 + len(body)) + body


@pytest.fixture
def env(tmp_path: Path) -> SimpleNamespace:
    db = tmp_path / "komplete.db3"
    con = sqlite3.connect(db)
    con.execute("create table k_content_path (id integer, path text, alias text, content_type integer)")
    con.execute("create table k_sound_info (id integer, file_name text, file_ext text, content_path_id integer)")
    for cid, (library, names) in enumerate(LIBS.items(), start=1):
        root = tmp_path / "Libraries" / library
        con.execute("insert into k_content_path values (?, ?, ?, 2)", (cid, str(root), library))
        for name in names:
            nki = root / "Instruments" / f"{name}.nki"
            nki.parent.mkdir(parents=True, exist_ok=True)
            nki.write_bytes(b"nki")
            con.execute("insert into k_sound_info values (?, ?, 'nki', ?)", (cid * 10 + len(name), str(nki), cid))
    con.commit()
    con.close()
    reaper = tmp_path / "REAPER"
    reaper.mkdir()
    (reaper / "reaper.ini").write_text("[REAPER]\n")
    bundled = tmp_path / "bundled"
    header = struct.pack("<IIII", 1, 0xFEED5EEE, 0, 1) + struct.pack("<Q", 1) + struct.pack("<III", 0, 1, 0xFFFF)
    Template('<VST "VST3i: Kontakt 8 (NI)" "Kontakt 8.vst3" 0 "" 1{2} ""', header, b"\0" * 6).dump(
        bundled / "kontakt8-vst3.json"
    )
    kontakt = KontaktInstall(8, tmp_path / "Kontakt 8.vst3", db)
    return SimpleNamespace(tmp=tmp_path, data=tmp_path / "data", reaper=reaper, kontakt=kontakt, bundled=bundled,
                           hooks=[], loads=[], running=[False], dialog=[None])  # fmt: skip


def make_api(env: SimpleNamespace, pause_after: str | None = None) -> Api:
    api: Api

    def load(instruments: list[Instrument], cache: BlobCache, **kw: Any) -> LoadReport:
        env.loads.append([i.name for i in instruments])
        report = LoadReport()
        cache.directory.mkdir(parents=True, exist_ok=True)
        for inst in instruments:
            if kw["cancel"].is_set():
                report.cancelled = True
                break
            kw["on_start"](inst)
            (cache.directory / blob_name(inst.nki_path, kw["tag"])).write_bytes(state(inst.name.encode()))
            report.loaded.append(inst.key)
            kw["on_result"](inst, None)
            if inst.name == pause_after:
                api.pause()
        return report

    def find(settings: Settings) -> Environment:
        return Environment(env.kontakt, settings.reaper_dir or env.reaper)

    api = Api(
        data_dir=env.data, find=find, load=load, loader=lambda: Path("kontakt-loader.exe"),
        reaper_running=lambda: env.running[0], installer=lambda reaper, command: env.hooks.append(reaper),
        command=lambda: "auto.exe autoupdate", bundled=env.bundled, choose=lambda kind, title: env.dialog[0],
        system_language=lambda: 0x0419,
    )  # fmt: skip
    return api


def finish(api: Api) -> dict[str, Any]:
    api.wait(timeout=10)
    return api.progress()


def test_state_shows_what_was_found_and_what_is_to_do(env: SimpleNamespace) -> None:
    view = make_api(env).state()
    assert view["lang"] == "ru" and view["texts"]["add"] == "Добавить в REAPER"
    assert view["kontakt"] == {"found": True, "label": "Kontakt 8", "path": str(env.kontakt.plugin)}
    assert view["reaper"]["found"] and view["reaper"]["path"] == str(env.reaper)
    assert [(lib["name"], lib["count"], lib["ready"], lib["selected"]) for lib in view["libraries"]] == [
        ("Perc", 1, 0, True), ("Strings", 2, 0, True),
    ]  # fmt: skip
    assert view["todo"] == 3 and view["estimate"] == "3 инструмента · ~1 мин · ~8 МБ"  # never "~0 min" for real work
    assert view["autoupdate"] is True and view["job"]["phase"] == "idle"


def test_full_run_then_nothing_left(env: SimpleNamespace) -> None:
    api = make_api(env)
    api.set_library("Perc", False)
    assert Settings.load(env.data).excluded_libraries == ["Perc"] and api.state()["todo"] == 2
    api.start()
    job = finish(api)
    assert (job["phase"], job["done"], job["total"], job["loaded"]) == ("done", 2, 2, 2)
    assert job["libraries"] == [{"name": "Strings", "done": 2, "total": 2}] and job["folders"] == "updated"
    assert (env.reaper / "FXChains" / "Kontakt" / "Strings" / "Violins.RfxChain").is_file()
    assert env.hooks == [env.reaper]  # "update when REAPER starts" was on
    view = api.state()
    assert view["todo"] == 0 and view["estimate"] is None
    assert [lib["ready"] for lib in view["libraries"]] == [0, 2]


def test_pause_and_continue(env: SimpleNamespace) -> None:
    api = make_api(env, pause_after="Cellos")
    api.start()
    job = finish(api)
    assert (job["phase"], job["done"]) == ("paused", 2)  # Perc/Timpani, then Strings/Cellos
    assert (env.reaper / "FXChains" / "Kontakt" / "Strings" / "Cellos.RfxChain").is_file()  # kept
    api.start()
    job = finish(api)
    assert (job["phase"], job["done"], job["total"]) == ("done", 1, 1) and env.loads[-1] == ["Violins"]


def test_busy_background_update_and_reaper_open(env: SimpleNamespace) -> None:
    api = make_api(env)
    with exclusive_lock(env.data / "autoupdate.lock"):
        api.start()
        job = finish(api)
    assert job["phase"] == "error" and "фоновое обновление" in job["message"] and env.loads == []
    env.running[0] = True
    api.start()
    job = finish(api)
    assert (job["phase"], job["folders"], job["reaper_running"]) == ("done", "reaper-running", True)


def test_choosing_paths(env: SimpleNamespace) -> None:
    api = make_api(env)
    env.dialog[0] = str(env.tmp)  # no reaper.ini there
    assert "reaper.ini" in api.choose_reaper()["error"]
    portable = env.tmp / "Portable"
    portable.mkdir()
    (portable / "reaper.ini").write_text("")
    env.dialog[0] = str(portable)
    view = api.choose_reaper()
    assert view["error"] is None and view["reaper"]["path"] == str(portable)
    assert Settings.load(env.data).reaper_dir == portable
    env.dialog[0] = None  # dialog cancelled
    assert api.choose_kontakt()["error"] is None
    env.dialog[0] = str(env.tmp)  # a folder without Kontakt 7/8
    assert "Kontakt" in api.choose_kontakt()["error"]


def test_closing_while_running_asks_first(env: SimpleNamespace) -> None:
    gate = threading.Event()
    api = make_api(env)
    api._load = lambda instruments, cache, **kw: (gate.wait(5), LoadReport(cancelled=kw["cancel"].is_set()))[1]
    api.start()
    assert api.closing() is False and api.progress()["close_requested"]  # the window asks the user instead
    assert api.close(force=True) is True
    gate.set()
    assert finish(api)["phase"] == "paused"
    assert api.closing() is True  # nothing runs: close at once


def test_many_libraries_select_all_and_cached_readiness(env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    from kontakt_fxchains.catalog import load_catalog

    calls: list[Path] = []

    def counting(db: Path) -> list[Instrument]:
        calls.append(db)
        return load_catalog(db)

    monkeypatch.setattr("kontakt_fxchains.gui.api.load_catalog", counting)
    api = make_api(env)
    api.state()
    api.set_all_libraries(False)
    view = api.set_library("Perc", True)
    assert (view["todo"], Settings.load(env.data).excluded_libraries) == (1, ["Strings"])
    view = api.set_all_libraries(True)
    assert view["todo"] == 3 and Settings.load(env.data).excluded_libraries == []
    assert len(calls) == 1  # ticking boxes never re-reads thousands of instruments
    api.start()
    finish(api)
    assert api.state()["todo"] == 0 and len(calls) >= 2  # a run changes readiness: read again


def test_opening_the_window_registers_the_background_update_once(env: SimpleNamespace) -> None:
    api = make_api(env)
    api.state()
    api.state()
    assert env.hooks == [env.reaper]  # points REAPER at this installed copy, even when nothing is left to load
    api.set_autoupdate(False)
    fresh = make_api(env)
    fresh.state()
    assert env.hooks == [env.reaper]  # switched off: opening the window does not bring it back
