"""Windowless entry for REAPER's startup script in a source checkout: runs `kontakt-fxchains autoupdate`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kontakt_fxchains.cli import main  # noqa: E402

sys.exit(main(["autoupdate", *sys.argv[1:]]))
