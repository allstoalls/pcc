"""``breakpoint`` as a value and ``sys.breakpointhook``, which calls the function that $PYTHONBREAKPOINT names."""

import os
import sys

__pcc_recursion_counts__ = ()


def _named(name):
    """The function, or None when it cannot be imported."""
    module, dot, attribute = name.rpartition(".")
    if dot and not module:
        return None
    try:
        return getattr(__import__(module or "builtins", None, None, (attribute,), 0), attribute)
    except (ImportError, AttributeError):
        return None


def call(args, kws):
    name = os.environ.get("PYTHONBREAKPOINT")
    if name == "0":
        return None
    name = name or "pdb.set_trace"
    hook = _named(name)
    if hook is None:
        import warnings

        warnings.warn('Ignoring unimportable $PYTHONBREAKPOINT: "' + name + '"', RuntimeWarning, 0)
        return None
    return hook(*args, **kws)


def call_hook(args, kws):
    hook = getattr(sys, "breakpointhook", None)
    if hook is None:
        raise RuntimeError("lost sys.breakpointhook")
    return hook(*args, **kws)
