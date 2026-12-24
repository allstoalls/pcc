"""The names of ``collections.abc``, under the module that defines them in
CPython; pcc's ``collections.abc`` holds the classes themselves."""

from collections.abc import *
from collections.abc import __all__


def _check_methods(C, *methods):
    mro = C.__mro__
    for method in methods:
        for B in mro:
            if method in B.__dict__:
                if B.__dict__[method] is None:
                    return NotImplemented
                break
        else:
            return NotImplemented
    return True
