"""Keep every test away from this computer's real Kontakt, REAPER and program data.

The command line falls back to auto-detection (%APPDATA%\\REAPER, the VST3 folders) when no path is given; a test
that reaches that fallback would otherwise write into the real REAPER of whoever runs the tests.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kontakt_fxchains import cli
from kontakt_fxchains.settings import Environment, Settings, find_environment


@pytest.fixture(autouse=True)
def isolated_machine(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    machine = tmp_path_factory.mktemp("machine")

    def detect(settings: Settings) -> Environment:
        return find_environment(settings, [machine / "VST3"], machine / "NI", machine / "AppData")

    monkeypatch.setattr(cli, "find_environment", detect)
    monkeypatch.setattr(cli, "REAPER_DIR", machine / "AppData" / "REAPER")
    monkeypatch.setattr(cli, "DATA_DIR", machine / "LocalAppData" / "kontakt-fxchains")
    return machine
