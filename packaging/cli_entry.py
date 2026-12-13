"""kontakt-fxchains.exe: the console command line."""

import sys

from kontakt_fxchains.cli import main

sys.exit(main(sys.argv[1:]))
