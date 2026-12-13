# PyInstaller spec: three executables sharing one runtime folder.
#   KontaktForREAPER.exe       the window (what users start)
#   kontakt-fxchains.exe       console command line
#   kontakt-fxchains-auto.exe  no window; REAPER's startup script runs it for the background update
# Build with packaging/build.ps1, which also draws build/icon.ico and adds the loader, licenses and README.
from pathlib import Path

root = Path(SPECPATH).parent
icon = str(root / "build" / "icon.ico")
datas = [
    (str(root / "kontakt_fxchains" / "templates" / "*.json"), "kontakt_fxchains/templates"),
    (str(root / "kontakt_fxchains" / "lua" / "startup.lua"), "kontakt_fxchains/lua"),
    (str(root / "kontakt_fxchains" / "gui" / "web"), "kontakt_fxchains/gui/web"),
]


def analysis(entry):
    return Analysis([str(root / "packaging" / entry)], pathex=[str(root)], datas=datas, excludes=["tkinter"])


def exe(parts, name, console):
    return EXE(PYZ(parts.pure), parts.scripts, [], exclude_binaries=True, name=name, console=console, icon=icon)


gui = analysis("gui_entry.py")
cli = analysis("cli_entry.py")
auto = analysis("auto_entry.py")
COLLECT(
    exe(gui, "KontaktForREAPER", False), gui.binaries, gui.datas,
    exe(cli, "kontakt-fxchains", True), cli.binaries, cli.datas,
    exe(auto, "kontakt-fxchains-auto", False), auto.binaries, auto.datas,
    name="kontakt-fxchains",
)
