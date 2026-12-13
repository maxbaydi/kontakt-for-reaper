"""Kontakt NKI -> REAPER .RfxChain: catalog, state cache, chain format, build tree, CLI."""

from __future__ import annotations

import json
import os
import sqlite3
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kontakt_fxchains import cli, fxfolders
from kontakt_fxchains.autoupdate import exclusive_lock
from kontakt_fxchains.blobcache import (
    BlobCache,
    InvalidBlob,
    Status,
    blob_name,
    mtime_ticks,
    parse_blob_name,
    path_hash,
    read_state,
)
from kontakt_fxchains.builder import MANIFEST, build_all, chain_path
from kontakt_fxchains.catalog import CatalogError, load_catalog
from kontakt_fxchains.cli import main
from kontakt_fxchains.rfxchain import Template, TemplateError, build_chain, parse_chain, quote_token

PICCOLO = r"C:\VSTi Library\Cinematic Studio Series\Cinematic Studio Woodwinds\Instruments\CSW Solo Piccolo.nki"
FX_LINE = (
    '<VST "VST3i: Kontakt 8 (Native Instruments) (64 out)" "Kontakt 8.vst3" 0 "" '
    '952745140{5653544E694B386B6F6E74616B742038} ""'
)
TIMPANI = "Instruments/02 Single Patches/01 Timpani/Nucleus - Timpani Hit.nki"
LIBS = {  # folder on disk -> (Kontakt library name, NKI files)
    "Nucleus 1.3.0 [Audio Imperia]": ("Nucleus", [TIMPANI, "Instruments/Nucleus - Full.nki"]),
    "Cinematic.Studio.Piano.KONTAKT-X": ("Cinematic: Studio Piano", ["Instruments/CS Piano.nki"]),
}


def make_state(payload: bytes) -> bytes:
    body = struct.pack("<I", 1) + b"hsin" + payload
    return struct.pack("<Q", 8 + len(body)) + body


def make_template() -> Template:
    header = struct.pack("<IIII", 952745140, 0xFEED5EEE, 0, 2) + struct.pack("<QQ", 1, 2)
    return Template(FX_LINE, header + struct.pack("<III", 0, 1, 0xFFFF), b"\0" * 6)


def put_blob(cache: Path, nki: Path, payload: bytes = b"state") -> Path:
    blob = cache / blob_name(nki)
    blob.write_bytes(make_state(payload))
    return blob


@pytest.fixture
def lib(tmp_path: Path) -> SimpleNamespace:
    db = tmp_path / "komplete.db3"
    con = sqlite3.connect(db)
    con.execute("create table k_content_path (id integer, path text, alias text, content_type integer)")
    con.execute("create table k_sound_info (id integer, file_name text, file_ext text, content_path_id integer)")
    paths: list[Path] = []
    for cid, (folder, (alias, files)) in enumerate(LIBS.items(), start=1):
        root = tmp_path / "VSTi Library" / folder
        con.execute("insert into k_content_path values (?, ?, ?, 2)", (cid, str(root), alias))
        for rel in files:
            nki = root / rel
            nki.parent.mkdir(parents=True, exist_ok=True)
            nki.write_bytes(b"nki")
            os.utime(nki, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
            con.execute("insert into k_sound_info values (?, ?, 'nki', ?)", (len(paths), str(nki), cid))
            paths.append(nki)
    con.execute("insert into k_sound_info values (99, ?, 'nksn', 1)", (str(paths[0]) + ".nksn",))
    con.commit()
    con.close()
    cache = tmp_path / "cache"
    cache.mkdir()
    return SimpleNamespace(db=db, cache=cache, out=tmp_path / "FXChains" / "Kontakt", paths=paths)


def test_cache_key_matches_eclectic() -> None:
    assert path_hash(PICCOLO) == 0xD36E5DBE1F317591  # real KontaktCache file name for this NKI
    assert path_hash(PICCOLO.upper()) == path_hash(PICCOLO)
    assert parse_blob_name("1_48d246b97ad8d6f8_32e694eb871f9f3_639032941035211071.kontaktblob") == (
        0x32E694EB871F9F3,
        639032941035211071,
    )
    assert parse_blob_name("notes.txt") is None
    assert parse_blob_name("1_x_zz_1.kontaktblob") is None


def test_lookup_fresh_stale_missing(lib: SimpleNamespace) -> None:
    timpani, full = lib.paths[0], lib.paths[1]
    put_blob(lib.cache, timpani)
    assert mtime_ticks(timpani) == 621_355_968_000_000_000 + 17_000_000_000_000_000
    cache = BlobCache(lib.cache)
    assert cache.lookup(timpani).status is Status.FRESH
    assert cache.lookup(full).status is Status.MISSING
    os.utime(timpani, ns=(1_800_000_000_000_000_000,) * 2)  # library update
    assert cache.lookup(timpani).status is Status.STALE
    assert BlobCache(lib.cache / "absent").lookup(full).status is Status.MISSING


def test_read_state_rejects_corrupt_blob(tmp_path: Path) -> None:
    good = tmp_path / "good.kontaktblob"
    good.write_bytes(make_state(b"abc"))
    assert read_state(good) == make_state(b"abc")
    for bad in (make_state(b"abc")[:-1], b"\0" * 4, struct.pack("<Q", 16) + b"\1\0\0\0nope"):
        (tmp_path / "bad.kontaktblob").write_bytes(bad)
        with pytest.raises(InvalidBlob):
            read_state(tmp_path / "bad.kontaktblob")


def test_catalog_and_layout(lib: SimpleNamespace, tmp_path: Path) -> None:
    insts = load_catalog(lib.db)
    assert sorted(i.name for i in insts) == ["CS Piano", "Nucleus - Full", "Nucleus - Timpani Hit"]
    timpani = next(i for i in insts if i.name == "Nucleus - Timpani Hit")
    assert timpani.library == "Nucleus"
    assert timpani.rel_dir == ("02 Single Patches", "01 Timpani")
    assert timpani.key == "Nucleus/02 Single Patches/01 Timpani/Nucleus - Timpani Hit"
    assert chain_path(lib.out, timpani) == (
        lib.out / "Nucleus" / "02 Single Patches" / "01 Timpani" / "Nucleus - Timpani Hit.RfxChain"
    )
    assert timpani.display_name == "Nucleus - Timpani Hit (Nucleus)"
    piano = next(i for i in insts if i.name == "CS Piano")
    assert piano.key == "Cinematic_ Studio Piano/CS Piano"
    with pytest.raises(CatalogError):
        load_catalog(tmp_path / "missing.db3")


def test_quote_token() -> None:
    assert quote_token("CSW Solo") == '"CSW Solo"'
    assert quote_token('12" Snare') == "'12\" Snare'"
    assert quote_token("""a"b'c""") == "`a\"b'c`"
    assert quote_token("""a"b'c`d""") == "\"a'b'c`d\""


def test_chain_roundtrip_and_template_capture() -> None:
    tpl, state = make_template(), make_state(bytes(range(256)) * 9)
    text = build_chain(tpl, state, 'Kick "Big"')
    lines = text.splitlines()
    assert lines[:2] == ["BYPASS 0 0 0", FX_LINE.replace('0 "" 952745140', "0 'Kick \"Big\"' 952745140")]
    assert all(len(line.strip()) <= 280 for line in lines[2:])
    assert lines[-2:] == ["FLOATPOS 0 0 0 0", "WAK 0 0"]
    assert parse_chain(text) == ('Kick "Big"', state)
    track = "<TRACK\nNAME x\n<FXCHAIN\nSHOW 0\n" + build_chain(tpl, make_state(b"empty"), "") + "\n>\n>\n"
    captured = Template.from_track_chunk(track)
    assert captured == tpl
    assert captured.fingerprint() == tpl.fingerprint() != Template(FX_LINE, tpl.header, b"").fingerprint()
    with pytest.raises(TemplateError):
        Template.from_track_chunk("<TRACK\n<FXCHAIN\n>\n>")


def test_build_writes_skips_and_removes(lib: SimpleNamespace) -> None:
    tpl = make_template()
    timpani, _full, piano = lib.paths
    put_blob(lib.cache, timpani, b"timp")
    put_blob(lib.cache, piano, b"piano")
    foreign = lib.out / "Nucleus" / "my own.RfxChain"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("user chain")
    old_rel = "Nucleus - Timpani Hit.RfxChain"  # the flat layout of the second pilot
    old = lib.out / old_rel
    old.write_text("old layout")
    old_entry = {"nki": str(timpani), "library_root": str(timpani.parents[3]), "nki_ticks": 0, "template": "x"}
    (lib.out / MANIFEST).write_text(json.dumps({"format": 1, "chains": {old_rel: old_entry}}))

    dry = build_all(load_catalog(lib.db), BlobCache(lib.cache), tpl, lib.out, dry_run=True)
    assert (len(dry.written), dry.removed) == (2, [old_rel]) and old.exists()

    first = build_all(load_catalog(lib.db), BlobCache(lib.cache), tpl, lib.out)
    assert (len(first.written), first.missing, first.removed) == (2, ["Nucleus/Nucleus - Full"], [old_rel])
    assert not old.exists() and foreign.read_text() == "user chain"
    timp_chain = lib.out / "Nucleus" / "02 Single Patches" / "01 Timpani" / "Nucleus - Timpani Hit.RfxChain"
    assert parse_chain(timp_chain.read_text()) == ("Nucleus - Timpani Hit (Nucleus)", make_state(b"timp"))
    assert sorted(json.loads((lib.out / MANIFEST).read_text())["chains"]) == [
        "Cinematic_ Studio Piano/CS Piano.RfxChain",
        "Nucleus/02 Single Patches/01 Timpani/Nucleus - Timpani Hit.RfxChain",
    ]

    for blob in lib.cache.iterdir():  # chains survive a cleared Eclectic cache
        blob.unlink()
    again = build_all(load_catalog(lib.db), BlobCache(lib.cache), tpl, lib.out)
    assert (len(again.unchanged), again.written) == (2, [])

    os.utime(piano, ns=(1_800_000_000_000_000_000,) * 2)  # library update, not yet re-cached
    stale = build_all(load_catalog(lib.db), BlobCache(lib.cache), tpl, lib.out)
    assert (
        stale.stale == ["Cinematic_ Studio Piano/CS Piano"]
        and (lib.out / "Cinematic_ Studio Piano" / "CS Piano.RfxChain").exists()
    )
    put_blob(lib.cache, piano, b"piano v2")
    fresh = build_all(load_catalog(lib.db), BlobCache(lib.cache), tpl, lib.out, only=["nothing*", "cinematic*"])
    assert fresh.written == ["Cinematic_ Studio Piano/CS Piano"] and fresh.unchanged == []

    con = sqlite3.connect(lib.db)  # timpani removed from the library
    con.execute("delete from k_sound_info where file_name = ?", (str(timpani),))
    con.commit()
    con.close()
    gone = build_all(load_catalog(lib.db), BlobCache(lib.cache), tpl, lib.out)
    assert gone.removed == ["Nucleus/02 Single Patches/01 Timpani/Nucleus - Timpani Hit.RfxChain"]
    assert not (lib.out / "Nucleus" / "02 Single Patches").exists() and foreign.read_text() == "user chain"

    rebuilt = build_all(load_catalog(lib.db), BlobCache(lib.cache), Template(FX_LINE, tpl.header, b"\0"), lib.out)
    assert rebuilt.written == ["Cinematic_ Studio Piano/CS Piano"]  # template change rebuilds

    second = lib.paths[1].parents[2] / "Nucleus copy"  # a second install registered under the same name
    clash = second / "Instruments" / "Nucleus - Full.nki"
    clash.parent.mkdir(parents=True)
    clash.write_bytes(b"nki")
    con = sqlite3.connect(lib.db)
    con.execute("insert into k_content_path values (3, ?, 'Nucleus', 2)", (str(second),))
    con.execute("insert into k_sound_info values (77, ?, 'nki', 3)", (str(clash),))
    con.commit()
    con.close()
    report = build_all(load_catalog(lib.db), BlobCache(lib.cache), tpl, lib.out)
    assert [key for key, _ in report.errors] == ["Nucleus/Nucleus - Full"]


def test_cli_build_and_status(
    lib: SimpleNamespace, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fxfolders, "reaper_running", lambda: False)
    monkeypatch.setattr(cli, "DATA_DIR", tmp_path / "data")
    tpl_file = tmp_path / "tpl.json"
    make_template().dump(tpl_file)
    put_blob(lib.cache, lib.paths[0])
    ini = tmp_path / "reaper-fxfolders.ini"
    common = ["--db", str(lib.db), "--cache", str(lib.cache), "--out", str(lib.out), "--template", str(tpl_file)]
    common += ["--fxfolders", str(ini)]
    assert main(["build", *common]) == 0
    assert main(["status", *common]) == 0
    out = capsys.readouterr().out
    assert "Инструментов в Kontakt: 3" in out and "Цепочек актуальных: 1" in out
    assert "Name0=Kontakt - Nucleus" in ini.read_text(encoding="utf-8")
    assert "Папки браузера FX: актуальны" in out

    with exclusive_lock(tmp_path / "data" / "autoupdate.lock"):  # a background update is running
        assert main(["build", *common]) == 3
        assert main(["status", *common]) == 0  # reading is always allowed
    assert "идёт фоновое обновление" in capsys.readouterr().err


def test_cli_writes_utf8_into_pipes(lib: SimpleNamespace, tmp_path: Path) -> None:
    """Piped or redirected output (logs, PowerShell pipelines) is UTF-8 whatever the console code page."""
    tpl_file = tmp_path / "tpl.json"
    make_template().dump(tpl_file)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    args = ["--db", str(lib.db), "--cache", str(lib.cache), "--out", str(lib.out), "--template", str(tpl_file)]
    args += ["--fxfolders", str(tmp_path / "fx.ini")]
    done = subprocess.run(
        [sys.executable, "-m", "kontakt_fxchains", "status", *args],
        capture_output=True, env=env, cwd=Path(__file__).resolve().parents[1], check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert "Инструментов в Kontakt: 3" in done.stdout.decode("utf-8")
