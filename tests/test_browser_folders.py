"""REAPER FX browser folders for the Kontakt chains: grouping, merge into reaper-fxfolders.ini, REAPER guard."""

from __future__ import annotations

import configparser
from pathlib import Path

from kontakt_fxchains.builder import chain_path
from kontakt_fxchains.catalog import Instrument
from kontakt_fxchains.fxfolders import merge_folders, plan_folders, sync_folders

NUCLEUS = Path(r"C:\VSTi Library\Nucleus 1.3.0 [Audio Imperia]")
CSW = Path(r"C:\VSTi Library\Cinematic Studio Series\Cinematic Studio Woodwinds")
# As REAPER writes it: a folder's items live in [Folder<Id>], not in [Folder<position>].
USER_INI = (
    "[Folder0]\r\nItem0=C:\\Program Files\\Common Files\\VST3\\Kontakt 8.vst3\r\nNb=1\r\nType0=3\r\n\r\n"
    "[Folder7]\r\nItem0=Kontakt/Old\r\nNb=1\r\nType0=1000\r\n\r\n"
    "[Folder3]\r\nItem0=Drums/Kit\r\nNb=1\r\nType0=1000\r\n\r\n"
    "[Folders]\r\nId0=0\r\nName0=Favorites\r\nId1=7\r\nName1=Kontakt · Old\r\nId2=3\r\nName2=Drums\r\n"
    "NbFolders=3\r\n\r\n"
    "[HiddenFX]\r\nItem0=IX/MIDI_DuplicateFilter\r\nNb=1\r\nType0=2\r\n\r\n"
)


def nucleus(rel: str) -> Instrument:
    return Instrument(NUCLEUS / "Instruments" / rel, "Nucleus", NUCLEUS)


INSTRUMENTS = [
    nucleus(r"04 Sound Design\Nucleus - Drone.nki"),
    nucleus(r"02 Single Patches\05 Percussion\06 Glockenspiel\Nucleus - 01 Glockenspiel - Hit.nki"),
    nucleus(r"02 Single Patches\05 Percussion\01 Timpani\Nucleus - 01 Timpani - Hit.nki"),
    nucleus(r"01 Multi Patches\01 Soloists\Nucleus - Soloists.nki"),
    Instrument(CSW / "Instruments" / "CSW Solo Piccolo.nki", "Cinematic Studio Woodwinds", CSW),
    nucleus("Nucleus - Not Built.nki"),
]


def chains_for(out: Path, instruments: list[Instrument]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for inst in instruments:
        path = chain_path(out, inst)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("chain")


def read_ini(text: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",), strict=False)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string(text)
    return parser


def folder_items(ini: configparser.ConfigParser, name: str) -> list[str]:
    """What REAPER shows for a folder: Name<i> -> Id<i> -> [Folder<Id>]."""
    folders = ini["Folders"]
    index = next(i for i in range(int(folders["NbFolders"])) if folders[f"Name{i}"] == name)
    section = ini[f"Folder{folders[f'Id{index}']}"]
    return [section[f"Item{j}"] for j in range(int(section["Nb"]))]


def test_plan_groups_by_library_sections(tmp_path: Path) -> None:
    out = tmp_path / "FXChains" / "Kontakt"
    chains_for(out, INSTRUMENTS[:-1])  # "Not Built" has no chain: no item, no folder
    assert plan_folders(INSTRUMENTS, out) == [
        ("Kontakt - Cinematic Studio Woodwinds", ["Kontakt/Cinematic Studio Woodwinds/CSW Solo Piccolo"]),
        (
            "Kontakt - Nucleus",  # one folder per library, in the library's own order
            [
                "Kontakt/Nucleus/01 Multi Patches/01 Soloists/Nucleus - Soloists",
                "Kontakt/Nucleus/02 Single Patches/05 Percussion/01 Timpani/Nucleus - 01 Timpani - Hit",
                "Kontakt/Nucleus/02 Single Patches/05 Percussion/06 Glockenspiel/Nucleus - 01 Glockenspiel - Hit",
                "Kontakt/Nucleus/04 Sound Design/Nucleus - Drone",
            ],
        ),
    ]
    assert plan_folders(INSTRUMENTS, tmp_path / "empty") == []


def test_merge_keeps_user_folders_and_other_sections() -> None:
    plan = [("Kontakt · Nucleus", ["Kontakt/A", "Kontakt/B"]), ("Kontakt · CSW", ["Kontakt/C"])]
    text, changed = merge_folders(USER_INI, plan, owned={"Kontakt · Old"})
    assert changed and "\r\n" in text and "Kontakt/Old" not in text
    ini = read_ini(text)
    folders = ini["Folders"]
    assert folders["NbFolders"] == "4"
    assert [(folders[f"Name{i}"], folders[f"Id{i}"]) for i in range(4)] == [
        ("Favorites", "0"),
        ("Drums", "3"),
        ("Kontakt · Nucleus", "8"),
        ("Kontakt · CSW", "9"),
    ]
    assert dict(ini["Folder0"]) == {
        "Item0": r"C:\Program Files\Common Files\VST3\Kontakt 8.vst3",
        "Nb": "1",
        "Type0": "3",
    }
    assert dict(ini["Folder3"]) == {"Item0": "Drums/Kit", "Nb": "1", "Type0": "1000"}  # user folder kept by Id
    assert dict(ini["Folder8"]) == {
        "Item0": "Kontakt/A",
        "Item1": "Kontakt/B",
        "Nb": "2",
        "Type0": "1000",
        "Type1": "1000",
    }
    assert dict(ini["Folder9"]) == {"Item0": "Kontakt/C", "Nb": "1", "Type0": "1000"}
    assert dict(ini["HiddenFX"]) == {"Item0": "IX/MIDI_DuplicateFilter", "Nb": "1", "Type0": "2"}
    folder_sections = sorted(name for name in ini.sections() if name.startswith("Folder") and name != "Folders")
    assert folder_sections == ["Folder0", "Folder3", "Folder8", "Folder9"]  # the old Kontakt folder is gone
    assert folder_items(ini, "Drums") == ["Drums/Kit"]
    assert folder_items(ini, "Kontakt · CSW") == ["Kontakt/C"]

    again, changed_again = merge_folders(text, plan, owned={"Kontakt · Nucleus", "Kontakt · CSW"})
    assert (again, changed_again) == (text, False)  # idempotent, ids reused
    emptied, _ = merge_folders(text, [], owned={"Kontakt · Nucleus", "Kontakt · CSW"})
    assert read_ini(emptied)["Folders"]["NbFolders"] == "2" and "Kontakt/" not in emptied
    assert merge_folders("", plan[:1], owned=set())[0].startswith("[Folder0]\r\nItem0=Kontakt/A\r\n")


def test_merge_repairs_folders_written_by_position() -> None:
    # 1.0 wrote [Folder<position>] while the index said Id1=4, Id2=5: REAPER showed one library's
    # instruments under another library's name.
    broken = (
        "[Folder0]\r\nItem0=Fav\r\nNb=1\r\nType0=3\r\n\r\n"
        "[Folder1]\r\nItem0=Kontakt/Brass/Horn\r\nNb=1\r\nType0=1000\r\n\r\n"
        "[Folder2]\r\nItem0=Kontakt/Piano/Grand\r\nNb=1\r\nType0=1000\r\n\r\n"
        "[Folder4]\r\nItem0=Kontakt/Piano/Grand\r\nNb=1\r\nType0=1000\r\n\r\n"
        "[Folders]\r\nId0=0\r\nName0=Favorites\r\nId1=4\r\nName1=Kontakt - Brass\r\n"
        "Id2=5\r\nName2=Kontakt - Piano\r\nNbFolders=3\r\n\r\n"
    )
    plan = [("Kontakt - Brass", ["Kontakt/Brass/Horn"]), ("Kontakt - Piano", ["Kontakt/Piano/Grand"])]
    text, changed = merge_folders(broken, plan, owned={"Kontakt - Brass", "Kontakt - Piano"})
    ini = read_ini(text)
    assert changed
    assert folder_items(ini, "Favorites") == ["Fav"]
    assert folder_items(ini, "Kontakt - Brass") == ["Kontakt/Brass/Horn"]
    assert folder_items(ini, "Kontakt - Piano") == ["Kontakt/Piano/Grand"]
    folder_sections = sorted(name for name in ini.sections() if name.startswith("Folder") and name != "Folders")
    assert folder_sections == ["Folder0", "Folder4", "Folder5"]
    assert merge_folders(text, plan, owned={"Kontakt - Brass", "Kontakt - Piano"}) == (text, False)


def test_sync_writes_only_when_reaper_is_closed(tmp_path: Path) -> None:
    out = tmp_path / "FXChains" / "Kontakt"
    chains_for(out, INSTRUMENTS[:2])
    ini = tmp_path / "reaper-fxfolders.ini"
    ini.write_bytes(USER_INI.encode("utf-8"))

    running = sync_folders(INSTRUMENTS, out, ini, reaper_running=lambda: True)
    assert running.status == "reaper-running" and ini.read_bytes() == USER_INI.encode("utf-8")
    assert running.pending  # the plan differs from what REAPER has

    updated = sync_folders(INSTRUMENTS, out, ini, reaper_running=lambda: False)
    assert (updated.status, updated.folders, updated.items) == ("updated", 1, 2)
    assert (tmp_path / "reaper-fxfolders.ini.kontakt-fxchains.bak").read_bytes() == USER_INI.encode("utf-8")
    names = [v for k, v in read_ini(ini.read_text(encoding="utf-8"))["Folders"].items() if k.startswith("Name")]
    assert names == [
        "Favorites",
        "Kontakt · Old",
        "Drums",
        "Kontakt - Nucleus",
    ]  # a folder this tool never created stays

    same = sync_folders(INSTRUMENTS, out, ini, reaper_running=lambda: True)
    assert (same.status, same.pending) == ("unchanged", False)  # up to date: REAPER may stay open

    for chain in out.rglob("*.RfxChain"):
        chain.unlink()
    cleared = sync_folders(INSTRUMENTS, out, ini, reaper_running=lambda: False)
    assert cleared.status == "updated" and "Kontakt - Nucleus" not in ini.read_text(encoding="utf-8")

    fresh = tmp_path / "new" / "reaper-fxfolders.ini"
    chains_for(out, INSTRUMENTS[:1])
    assert sync_folders(INSTRUMENTS, out, fresh, reaper_running=lambda: False).status == "updated"
    assert (
        read_ini(fresh.read_text(encoding="utf-8"))["Folder0"]["Item0"]
        == "Kontakt/Nucleus/04 Sound Design/Nucleus - Drone"
    )
