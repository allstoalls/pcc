"""pcc-owned subset of :mod:`pkgutil`.

CPython's pkgutil does not compile under pcc: it decorates module functions
with ``simplegeneric`` (functools.singledispatch).  Namespace-package
boilerplate needs only ``extend_path``:

    __path__ = __import__('pkgutil').extend_path(__path__, __name__)

(protobuf's google/__init__.py).  CPython's version adds to ``path`` every
other ``sys.path`` directory that holds a portion of the package.  A native
build compiles the package's modules in, so a portion elsewhere on disk
cannot be imported from it; the honest result is ``path`` itself, copied as
CPython copies it.
"""

from __future__ import annotations


def extend_path(path, name):
    """Return ``path``: a list is copied, anything else is returned as is."""
    if not isinstance(path, list):
        return path
    return path[:]
