# Builds the distributable kontakt-fxchains package (Windows x64):
#   1. kontakt-loader.exe (C++, VST3 SDK) and its unit tests
#   2. ruff, mypy, pytest
#   3. the icon, then KontaktForREAPER.exe (window) + kontakt-fxchains.exe + kontakt-fxchains-auto.exe
#      (PyInstaller, one shared runtime folder)
#   4. loader, licenses and the user README next to them; a smoke run; a zip in dist\
#   5. KontaktForREAPER-Setup-<version>.exe with Inno Setup 6 (skipped with a warning if it is missing)
# Needs: Visual Studio 2026 (C++), CMake, Python 3.12 with pywebview, pytest, ruff, mypy, pyinstaller, Inno Setup 6,
# and git (the VST3 SDK is cloned into native\third_party\vst3sdk on the first build).
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent

function Invoke-Step([string]$Title, [scriptblock]$Action) {
    Write-Host "== $Title"
    & $Action
    if ($LASTEXITCODE -ne 0) { throw "$Title failed with exit code $LASTEXITCODE" }
}

Push-Location $root
try {
    $version = (& py -3.12 -c "import kontakt_fxchains; print(kontakt_fxchains.__version__)").Trim()
    $sdk = 'native\third_party\vst3sdk'
    if (-not (Test-Path "$sdk\LICENSE.txt")) {
        Invoke-Step 'get VST3 SDK 3.8.1' {
            git clone --quiet --depth 1 --branch v3.8.1_build_84 https://github.com/steinbergmedia/vst3sdk $sdk
            if ($LASTEXITCODE -eq 0) { git -C $sdk submodule update --quiet --init --depth 1 base pluginterfaces public.sdk cmake }
        }
    }
    Invoke-Step 'configure native' { cmake -S native -B native\build -G 'Visual Studio 18 2026' -A x64 | Out-Null }
    Invoke-Step 'build native' { cmake --build native\build --config Release -- -m }
    Invoke-Step 'native tests' { ctest --test-dir native\build -C Release --output-on-failure }
    Invoke-Step 'ruff' { py -3.12 -m ruff check . }
    Invoke-Step 'mypy' { py -3.12 -m mypy }
    Invoke-Step 'pytest' { py -3.12 -m pytest -q }
    New-Item -ItemType Directory -Force build | Out-Null
    Invoke-Step 'icon' { py -3.12 -I packaging\make_icon.py build\icon.ico }
    Invoke-Step 'pyinstaller' {
        py -3.12 -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build\pyinstaller packaging\kontakt-fxchains.spec
    }

    $app = Join-Path $root 'dist\kontakt-fxchains'
    Copy-Item native\build\bin\Release\kontakt-loader.exe $app
    Copy-Item LICENSE, packaging\README.txt $app
    $notices = (Get-Content -Raw packaging\THIRD_PARTY_NOTICES.txt) + "`r`n" + (Get-Content -Raw native\third_party\vst3sdk\LICENSE.txt)
    Set-Content -Path (Join-Path $app 'THIRD_PARTY_NOTICES.txt') -Value $notices -Encoding utf8
    # not -I: pywebview may be in the user site-packages
    Invoke-Step 'licenses' { py -3.12 packaging\collect_licenses.py (Join-Path $app 'THIRD_PARTY_NOTICES.txt') }

    Invoke-Step 'smoke: help' { & (Join-Path $app 'kontakt-fxchains.exe') --help | Out-Null }
    if (-not (Test-Path (Join-Path $app 'KontaktForREAPER.exe'))) { throw 'KontaktForREAPER.exe is missing' }
    if (-not (Test-Path (Join-Path $app '_internal\kontakt_fxchains\gui\web\index.html'))) { throw 'window page is missing' }
    Invoke-Step 'smoke: startup script' {
        & (Join-Path $app 'kontakt-fxchains.exe') install --reaper-dir (Join-Path $root 'build\smoke-reaper') --command 'smoke'
    }

    $zip = Join-Path $root "dist\kontakt-fxchains-$version-win64.zip"
    Remove-Item -ErrorAction SilentlyContinue $zip
    Compress-Archive -Path $app -DestinationPath $zip
    Write-Host "== zip: $zip"

    $iscc = @('C:\InnoSetup6\ISCC.exe', "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($iscc) {
        Invoke-Step 'installer' { & $iscc /Q "/DAppVersion=$version" packaging\installer.iss }
        Write-Host "== done: dist\KontaktForREAPER-Setup-$version.exe"
    }
    else {
        Write-Warning 'Inno Setup 6 not found: the installer was not built'
    }
}
finally {
    Pop-Location
}
