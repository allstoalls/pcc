"""Names of typing in the namespace of the module that imports them.

The compiler resolves ``from typing import Optional`` and ``import typing``
itself, and compiled code finds the objects without the module's namespace.
Others look there: ``eval`` for the source text of a postponed annotation,
``from module import *``, ``getattr(module, "Optional")``. In a program that
reads annotations the imports of a module call ``bind`` as well
(pcc/frontends/python/typing_namespace.py).
"""

import sys
import typing


def bind(module, names):
    """``names`` holds ``Optional``, ``Opt=Optional``, ``typing=`` or ``*``
    with blanks between them."""
    namespace = sys.modules[module].__dict__
    for item in names.split():
        if item == "*":
            for name in typing.__all__:
                namespace[name] = getattr(typing, name)
            continue
        local, equals, name = item.partition("=")
        if equals and not name:
            namespace[local] = typing
            continue
        try:
            namespace[local] = getattr(typing, name or local)
        except AttributeError:
            raise ImportError("cannot import name " + repr(name or local) + " from 'typing'", name="typing",
                              name_from=name or local) from None
