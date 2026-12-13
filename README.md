# Kontakt for REAPER

**Every Kontakt instrument in REAPER's FX browser.** Type part of a name, double-click, and Kontakt opens
on the track with that instrument already loaded. New libraries show up by themselves the next time REAPER starts.

[Русская версия](README.ru.md) · [Download](https://github.com/maxbaydi/kontakt-for-reaper/releases/latest) · MIT License · Windows 10/11

![Search "piccolo" in REAPER's FX browser, double-click, Kontakt opens with the instrument](docs/media/reaper-demo.gif)

## What it does

REAPER sees Kontakt as one plugin: to get a particular instrument you insert Kontakt and dig through its
library browser every time. Kontakt for REAPER turns each instrument (`.nki`) of your libraries into its own
entry in REAPER's FX browser:

- **Search by name** in *All Plugins*: `Kontakt/<library>/…/<instrument>`, double-click or drag to a track.
- **A folder per library** on the left, *Folders → Kontakt - Cinematic Studio Strings* and so on.
- **Stays up to date.** Install or update a library, start REAPER: its instruments are added in the background,
  removed ones disappear.
- **Uses what you already have.** Your Kontakt and your libraries, on your computer. Nothing is downloaded or
  uploaded, no account, no other DAW or browser needed.

![REAPER's FX browser: the folder "Kontakt - Cinematic Studio Woodwinds" lists its 13 instruments](docs/media/reaper-folders.png)

## Requirements

- Windows 10 or 11, 64-bit
- REAPER 7 (tested with 7.84)
- Kontakt 8, VST3 version (Kontakt 7 should work but is untested). The libraries must be added to Kontakt,
  because the instrument list comes from Kontakt's own library database.
- Disk space: about 3 MB per instrument (the FX chain stores Kontakt's full state, plus a cache copy)

## Install and use

1. Download **`KontaktForREAPER-Setup-<version>.exe`** from the
   [latest release](https://github.com/maxbaydi/kontakt-for-reaper/releases/latest) and run it.
   No administrator rights needed. The installer is not code-signed, so Windows SmartScreen may warn:
   *More info → Run anyway*.
2. The window opens by itself. Kontakt and REAPER are found automatically (green dots). If not, press
   *Choose* and point to the folder with `reaper.ini` (portable REAPER: *Options → Show REAPER resource path*)
   or the folder with `Kontakt 8.vst3`.
3. Untick libraries you don't want, press **Add to REAPER**. It takes about 10 seconds per instrument; you can
   minimize the window or pause and continue later, nothing is lost.
4. Open (or restart) REAPER → **Add FX** → type the instrument name.

<p align="center"><img src="docs/media/window-flow-en.gif" width="400" alt="The window: libraries, progress, done"></p>

![Three screens of the window: libraries, progress, done](docs/media/window-en.png)

The window copes with big collections: *All / None* selects every library at once, a search box appears when
there are more than ten libraries, and time and disk space are estimated before you start.

## Keeping it up to date

Leave **Update when REAPER starts** on. Every time REAPER starts, a background check (a fraction of a second when
nothing changed) loads new or updated instruments without any window and reports once in REAPER's console, e.g.
`Kontakt FX chains: instruments loaded: 12; chains written: 12`. The library folders on the left are rewritten after REAPER closes,
because REAPER only reads them at startup.

## How it works

1. Reads the list of installed instruments from Kontakt's library database (`komplete.db3`).
2. Loads each `.nki` into a hidden Kontakt with `kontakt-loader.exe`, a small VST3 host made for this project,
   and saves Kontakt's state, the same data REAPER stores in a project.
3. Wraps that state into a REAPER FX chain `%APPDATA%\REAPER\FXChains\Kontakt\<library>\…\<instrument>.RfxChain`
   named *Instrument (Library)*, and adds a *Kontakt - &lt;library&gt;* folder per library to
   `reaper-fxfolders.ini` (only while REAPER is closed; your own folders are kept).
4. A small block in `Scripts\__startup.lua` starts the background update whenever REAPER starts.

| What | Where |
|---|---|
| Program | `%LOCALAPPDATA%\Programs\Kontakt for REAPER` |
| FX chains | `%APPDATA%\REAPER\FXChains\Kontakt` |
| Cache, settings, logs | `%LOCALAPPDATA%\kontakt-fxchains` |
| REAPER startup hook | `%APPDATA%\REAPER\Scripts\__startup.lua` (marked block) and `Scripts\kontakt-fxchains\startup.lua` |

## Uninstall

*Settings → Apps → Kontakt for REAPER → Uninstall* removes the program and the REAPER startup hook. The FX chains
you already have stay in REAPER. To remove them too, run this before uninstalling:

```powershell
& "$env:LOCALAPPDATA\Programs\Kontakt for REAPER\kontakt-fxchains.exe" uninstall --purge
```

## Troubleshooting

- **A library is missing.** It is not in Kontakt's database yet: add it in Native Access or in Kontakt's library
  browser, open Kontakt once, then press *Add to REAPER* again.
- **Some instruments failed.** The *Done* screen lists them with the reason. Run again and they are retried;
  instruments whose samples are missing or that need a newer Kontakt cannot be loaded.
- **"A background update is running".** REAPER is already loading new instruments itself; wait a minute.
- **The library folders are not there yet.** Restart REAPER: folders are written while REAPER is closed.
- **Logs:** `%LOCALAPPDATA%\kontakt-fxchains\autoupdate.log` and `loader.log`.
- **Command line** for advanced use: `kontakt-fxchains.exe status -v | refresh | build | folders | install |
  uninstall` (each has `--help`).

## Build from source

Needs Windows, Visual Studio 2026 with C++, CMake, git, Python 3.12 and [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
git clone https://github.com/maxbaydi/kontakt-for-reaper
cd kontakt-for-reaper
py -3.12 -m pip install -e ".[dev]" pyinstaller
pwsh packaging/build.ps1
```

The build fetches the Steinberg VST3 SDK 3.8.1 (MIT), builds and tests the loader, runs ruff, mypy and pytest,
and produces `dist\KontaktForREAPER-Setup-<version>.exe` and a portable zip. Developer documentation (in Russian)
is in [docs/](docs/README.md).

## License

[MIT](LICENSE). Bundled third-party components and their licenses: [THIRD_PARTY_NOTICES](packaging/THIRD_PARTY_NOTICES.txt).

Kontakt is a trademark of Native Instruments GmbH, REAPER of Cockos Incorporated, VST of Steinberg Media
Technologies GmbH. This is an independent project, not affiliated with or endorsed by them. It contains no part of
Kontakt or of any sample library and works only with the copies installed on your computer.
