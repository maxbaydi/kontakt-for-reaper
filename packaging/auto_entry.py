"""kontakt-fxchains-auto.exe: windowless entry that REAPER's startup script launches."""

import sys

from kontakt_fxchains.cli import main

sys.exit(main(sys.argv[1:] or ["autoupdate"]))
