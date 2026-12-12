"""The ``exit`` and ``quit`` objects, after CPython 3.15's Lib/_sitebuiltins.py.

CPython's site module stores them in builtins at startup. pcc binds a
program's unshadowed ``exit`` and ``quit`` to the two instances below.
The ``copyright``, ``credits``, ``license`` and ``help`` objects of the
same CPython module are not ported.
"""

import sys


class Quitter(object):
    def __init__(self, name, eof):
        self.name = name
        self.eof = eof

    def __repr__(self):
        return 'Use %s() or %s to exit' % (self.name, self.eof)

    def __call__(self, code=None):
        # Shells like IDLE catch the SystemExit, but listen when their
        # stdin wrapper is closed.
        try:
            sys.stdin.close()
        except Exception:
            pass
        raise SystemExit(code)


# site.setquit() names the end-of-file key of the platform's console.
if sys.platform == 'win32':
    _eof = 'Ctrl-Z plus Return'
else:
    _eof = 'Ctrl-D (i.e. EOF)'

exit = Quitter('exit', _eof)
quit = Quitter('quit', _eof)
