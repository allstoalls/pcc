"""Functions that run when the program ends, as CPython's C module ``atexit``."""

from pcc.extern import c_obj, c_void, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_report_ignored = extern("py_err_report_ignored", (c_obj, c_obj, c_obj), c_void)

# (function, positional arguments, keyword arguments), the oldest first.
_callbacks = []


def register(func, /, *args, **kwargs):
    """Call ``func(*args, **kwargs)`` when the program ends. Returns ``func``."""
    if not callable(func):
        raise TypeError("the first argument must be callable")
    _callbacks.append((func, args, kwargs))
    return func


def unregister(func):
    """Remove every registration of a function equal to ``func``."""
    _callbacks[:] = [entry for entry in _callbacks if not entry[0] == func]


def _clear():
    del _callbacks[:]


def _ncallbacks():
    return len(_callbacks)


def _run_exitfuncs():
    """Call what was registered, the newest first. A function that raises is
    reported and the others still run."""
    while _callbacks:
        func, args, kwargs = _callbacks.pop()
        try:
            func(*args, **kwargs)
        except BaseException as error:
            error.__traceback__ = error.__traceback__.tb_next  # without this frame
            _report_ignored(error, "Exception ignored in atexit callback " + repr(func), None)
