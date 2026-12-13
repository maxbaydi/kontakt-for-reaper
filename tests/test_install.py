"""Install into REAPER: managed block in Scripts\\__startup.lua, startup script, uninstall, purge."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kontakt_fxchains.install import (
    BEGIN,
    END,
    add_startup_block,
    install,
    remove_startup_block,
    startup_script,
    uninstall,
)  # fmt: skip

DAEMON = "-- >>> reaper-daemon\ndofile([[C:\\mcps\\bridge.lua]])\n-- <<< reaper-daemon\n"


def test_startup_block_is_idempotent_and_keeps_other_blocks() -> None:
    script = Path(r"C:\Users\me\AppData\Roaming\REAPER\Scripts\kontakt-fxchains\startup.lua")
    once = add_startup_block(DAEMON, script)
    assert once.startswith(DAEMON) and once.count(BEGIN) == 1 and once.count(END) == 1
    assert f"dofile([==[{script}]==])" in once
    assert add_startup_block(once, script) == once
    moved = add_startup_block(once, Path(r"D:\other\startup.lua"))
    assert moved.count(BEGIN) == 1 and r"D:\other\startup.lua" in moved and str(script) not in moved
    assert remove_startup_block(once) == DAEMON
    assert add_startup_block("", script).startswith(BEGIN)
    assert remove_startup_block(DAEMON) == DAEMON


def test_startup_script_embeds_the_command() -> None:
    command = r'"C:\Program Files\kontakt-fxchains\kontakt-fxchains-auto.exe" autoupdate'
    lua = startup_script(command)
    assert f"local command = [==[{command}]==]" in lua
    assert "--reaper-dir" in lua and "reaper.GetResourcePath()" in lua and "reaper.ExecProcess(" in lua
    assert "{{COMMAND}}" not in lua


def test_install_and_uninstall(tmp_path: Path) -> None:
    reaper = tmp_path / "REAPER"
    (reaper / "Scripts").mkdir(parents=True)
    (reaper / "Scripts" / "__startup.lua").write_text(DAEMON, encoding="utf-8")
    data = tmp_path / "data"

    install(reaper, "run-me autoupdate")
    install(reaper, "run-me autoupdate")  # reinstall is harmless
    startup = (reaper / "Scripts" / "__startup.lua").read_text(encoding="utf-8")
    script = reaper / "Scripts" / "kontakt-fxchains" / "startup.lua"
    assert startup.count(BEGIN) == 1 and startup.startswith(DAEMON) and script.is_file()
    assert "run-me autoupdate" in script.read_text(encoding="utf-8")
    assert (reaper / "Scripts" / "__startup.lua.kontakt-fxchains.bak").read_text(encoding="utf-8") == DAEMON

    out = reaper / "FXChains" / "Kontakt"
    chain = out / "Strings" / "Violins.RfxChain"
    chain.parent.mkdir(parents=True)
    chain.write_text("chain")
    mine = out / "Strings" / "my own.RfxChain"
    mine.write_text("user")
    manifest = {"format": 1, "chains": {"Strings/Violins.RfxChain": {"nki": "x"}}}
    (out / ".kontakt-fxchains.json").write_text(json.dumps(manifest))
    (data / "cache").mkdir(parents=True)

    uninstall(reaper, data, purge=False)
    assert (reaper / "Scripts" / "__startup.lua").read_text(encoding="utf-8") == DAEMON
    assert not script.parent.exists() and chain.exists() and data.exists()

    ini = reaper / "reaper-fxfolders.ini"
    ini.write_text(
        "[Folder0]\r\nItem0=Mine\r\nNb=1\r\nType0=3\r\n\r\n[Folder1]\r\nItem0=Kontakt/Strings/Violins\r\n"
        "Nb=1\r\nType0=1000\r\n\r\n[Folders]\r\nId0=0\r\nName0=Favorites\r\nId1=1\r\nName1=Kontakt - Strings\r\n"
        "NbFolders=2\r\n\r\n",
        encoding="utf-8",
        newline="",
    )
    state = reaper / "reaper-fxfolders.ini.kontakt-fxchains.json"
    state.write_text(json.dumps({"format": 1, "folders": ["Kontakt - Strings"]}), encoding="utf-8")
    install(reaper, "run-me autoupdate")
    notes = uninstall(reaper, data, purge=True, out=out, fxfolders_ini=ini, reaper_running=lambda: True)
    assert notes and "Kontakt - Strings" in ini.read_text(encoding="utf-8")  # REAPER open: folders stay
    assert not chain.exists() and mine.read_text() == "user" and not data.exists()
    assert not (out / ".kontakt-fxchains.json").exists()
    assert uninstall(reaper, data, purge=True, fxfolders_ini=ini, reaper_running=lambda: False) == []
    text = ini.read_text(encoding="utf-8")
    assert "Kontakt - Strings" not in text and "Name0=Favorites" in text and not state.exists()


def test_cli_install_and_uninstall_default_to_the_reaper_chosen_in_the_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kontakt_fxchains import cli
    from kontakt_fxchains.settings import Settings

    portable = tmp_path / "PortableREAPER"
    portable.mkdir()
    (portable / "reaper.ini").write_text("[REAPER]\n", encoding="utf-8")
    data = tmp_path / "data"
    Settings(reaper_dir=portable).save(data)
    monkeypatch.setattr(cli, "DATA_DIR", data)
    monkeypatch.setattr(cli, "REAPER_DIR", tmp_path / "default")

    assert cli.main(["install", "--command", "auto.exe autoupdate"]) == 0
    startup = portable / "Scripts" / "__startup.lua"
    assert BEGIN in startup.read_text(encoding="utf-8")
    assert not (tmp_path / "default").exists()  # the uninstaller has no --reaper-dir either
    assert cli.main(["uninstall"]) == 0
    assert BEGIN not in startup.read_text(encoding="utf-8")

    Settings(reaper_dir=tmp_path / "gone").save(data)  # chosen folder vanished: back to the standard one
    assert cli.main(["install", "--command", "auto.exe autoupdate"]) == 0
    assert (tmp_path / "default" / "Scripts" / "__startup.lua").is_file()  # conftest keeps the real REAPER out
