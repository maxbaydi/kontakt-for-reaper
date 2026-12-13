"""Settings and environment: settings.json, finding REAPER and Kontakt, language, estimate, log rotation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kontakt_fxchains.catalog import Instrument, exclude_libraries
from kontakt_fxchains.i18n import TEXTS, duration, size, t
from kontakt_fxchains.settings import Settings, estimate, find_environment, interface_language, rotate_log


def make_reaper(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "reaper.ini").write_text("[REAPER]\n", encoding="utf-8")
    return folder


def make_kontakt(tmp_path: Path, version: int, vst3: Path) -> None:
    db = tmp_path / "NI" / f"Kontakt {version}" / "komplete.db3"
    db.parent.mkdir(parents=True, exist_ok=True)
    db.write_bytes(b"db")
    vst3.mkdir(parents=True, exist_ok=True)
    (vst3 / f"Kontakt {version}.vst3").write_bytes(b"dll")


def test_settings_roundtrip_and_corrupt_file(tmp_path: Path) -> None:
    assert Settings.load(tmp_path) == Settings()  # no file yet: defaults
    saved = Settings(reaper_dir=tmp_path / "R", excluded_libraries=["Nucleus"], autoupdate=False, language="en")
    saved.save(tmp_path)
    assert Settings.load(tmp_path) == saved
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["excluded_libraries"] == ["Nucleus"]
    (tmp_path / "settings.json").write_text("{not json", encoding="utf-8")
    assert Settings.load(tmp_path) == Settings()  # a broken file never stops the program
    assert (tmp_path / "settings.json.bad").read_text(encoding="utf-8") == "{not json"


def test_environment_finds_reaper_and_kontakt(tmp_path: Path) -> None:
    appdata, vst3 = tmp_path / "AppData", tmp_path / "VST3"
    empty = find_environment(Settings(), [vst3], tmp_path / "NI", appdata)
    assert (empty.kontakt, empty.reaper_dir) == (None, None)

    default_reaper = make_reaper(appdata / "REAPER")
    make_kontakt(tmp_path, 8, vst3)
    found = find_environment(Settings(), [vst3], tmp_path / "NI", appdata)
    assert found.reaper_dir == default_reaper and found.kontakt is not None and found.kontakt.version == 8

    portable = make_reaper(tmp_path / "Portable REAPER")
    custom = tmp_path / "Plugins" / "Kontakt 7.vst3"
    custom.parent.mkdir()
    custom.write_bytes(b"dll")
    make_kontakt(tmp_path, 7, tmp_path / "unused")
    chosen = find_environment(Settings(reaper_dir=portable, kontakt_plugin=custom), [vst3], tmp_path / "NI", appdata)
    assert chosen.reaper_dir == portable
    assert chosen.kontakt is not None and (chosen.kontakt.version, chosen.kontakt.plugin) == (7, custom)
    assert chosen.kontakt.database == tmp_path / "NI" / "Kontakt 7" / "komplete.db3"

    stale = Settings(reaper_dir=tmp_path / "gone", kontakt_plugin=tmp_path / "gone.vst3")
    fallback = find_environment(stale, [vst3], tmp_path / "NI", appdata)  # chosen paths vanished: detect again
    assert fallback.reaper_dir == default_reaper and fallback.kontakt is not None and fallback.kontakt.version == 8


def test_language_estimate_and_texts() -> None:
    assert interface_language(Settings(), system=lambda: 0x0419) == "ru"  # Russian Windows
    assert interface_language(Settings(), system=lambda: 0x0409) == "en"
    assert interface_language(Settings(language="en"), system=lambda: 0x0419) == "en"
    assert estimate(0).minutes == 0 and estimate(1).minutes == 1 and estimate(272).minutes == 45
    assert 700 <= estimate(272).megabytes <= 800
    assert set(TEXTS["ru"]) == set(TEXTS["en"])  # every text exists in both languages
    assert t("ru", "estimate", count=3, time="1 мин", size="8 МБ") == "3 инструмента · ~1 мин · ~8 МБ"
    assert t("en", "estimate", count=1, time="1 min", size="3 MB") == "1 instrument · ~1 min · ~3 MB"
    assert [duration("ru", m) for m in (1, 59, 60, 95, 840)] == ["1 мин", "59 мин", "1 ч", "1 ч 35 мин", "14 ч"]
    assert [duration("en", m) for m in (45, 125)] == ["45 min", "2 h 5 min"]
    assert [size("ru", mb) for mb in (8, 760, 14112)] == ["8 МБ", "760 МБ", "13,8 ГБ"]
    assert size("en", 14112) == "13.8 GB"
    with pytest.raises(KeyError):
        t("en", "no such text")


def test_rotate_log(tmp_path: Path) -> None:
    log = tmp_path / "loader.log"
    rotate_log(log, max_bytes=10)  # missing file: nothing to do
    log.write_text("x" * 5)
    rotate_log(log, max_bytes=10)
    assert log.read_text() == "x" * 5
    log.write_text("y" * 20)
    (tmp_path / "loader.log.1").write_text("older")
    rotate_log(log, max_bytes=10)
    assert not log.exists() and (tmp_path / "loader.log.1").read_text() == "y" * 20


def test_exclude_libraries() -> None:
    lib = Path("L")
    insts = [
        Instrument(lib / f"{n}.nki", library, lib) for n, library in [("a", "Nucleus"), ("b", "CSS"), ("c", "nucleus")]
    ]
    assert [i.name for i in exclude_libraries(insts, ["Nucleus"])] == ["b"]  # names compare case-insensitively
    assert exclude_libraries(insts, []) == insts
