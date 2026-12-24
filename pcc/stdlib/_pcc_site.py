"""The builtins ``exit``, ``quit`` and ``help``, which CPython's site module adds."""

import sys

from _sitebuiltins import Quitter, _Helper

# site.setquit() names the end-of-file key of the platform's console.
_eof = "Ctrl-Z plus Return" if sys.platform == "win32" else "Ctrl-D (i.e. EOF)"

exit = Quitter("exit", _eof)
quit = Quitter("quit", _eof)
help = _Helper()
