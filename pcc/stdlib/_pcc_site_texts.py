"""The builtins ``copyright``, ``credits`` and ``license``, which CPython's
site module adds. A compiled program has no license file of CPython beside it,
so ``license`` names the address, as CPython's does without the file. Calling
one of them shows the text with the pager of _pyrepl, as CPython's does."""

import sys

from _sitebuiltins import _Printer

copyright = _Printer("copyright", sys.copyright)
credits = _Printer("credits", """\
Thanks to CWI, CNRI, BeOpen, Zope Corporation, the Python Software
Foundation, and a cast of thousands for supporting Python
development.  See www.python.org for more information.""")
license = _Printer("license", "See https://www.python.org/psf/license/")
