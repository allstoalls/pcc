"""Warnings of the ports of C modules.

A port does not import ``warnings``: a program that never asks for the module
would then compile it and everything that it imports.
"""
import sys as _sys

from pcc.extern import c_int64, c_obj, c_str, extern
from pcc.unsafe import ptr_is_null

_linked_module = extern("py_linked_module_import", (c_str,), c_obj)
error_pending = extern("py_err_occurred", (), c_int64)

_OWN_MODULES = (
    "_ast", "_clibrary", "_compression_library", "_pcc_warn", "_posix_programs", "_posixcall",
    "_select_darwin", "_select_linux", "_select_posix", "_select_windows", "_signal", "_socket", "_sqlite3",
    "_ssl", "binascii", "faulthandler", "fcntl", "nt", "os", "posix", "ssl", "termios", "traceback", "zlib",
)
_warned = []


def inverted_bool():
    """What the runtime calls for ``~True`` and ``~False``."""
    warn(DeprecationWarning, (
        "Bitwise inversion '~' on bool is deprecated and will be removed in Python 3.16. This returns the bitwise "
        "inversion of the underlying int object and is usually not what you expect from negating a bool. Use the 'not' "
        "operator for boolean negation or ~int(x) if you really want the bitwise inversion of the underlying int."))


def warn(category, text, source=None):
    """Issue a warning at the line that called the standard library.

    A program without the ``warnings`` module has no filters. It gets what
    the default ones do: one message for each line, on standard error. Those
    ignore ResourceWarning, and DeprecationWarning outside the main program.
    """
    level = 1
    filename = "<sys>"
    line = 0
    place = "sys"
    while True:
        try:
            frame = _sys._getframe(level)
        except ValueError:
            break
        name = frame.f_globals.get("__name__")
        if name not in _OWN_MODULES:
            place = name
            filename = frame.f_code.co_filename
            line = frame.f_lineno
            break
        level += 1
    module = _linked_module("warnings")
    if error_pending():
        raise
    if not ptr_is_null(module):
        module.warn(text, category, level + 1, source)
        return
    if category in (PendingDeprecationWarning, ImportWarning, ResourceWarning):
        return
    if category is DeprecationWarning and place != "__main__":
        return
    key = (text, category, filename, line)
    if key in _warned:
        return
    _warned.append(key)
    output = filename + ":" + str(line) + ": " + category.__name__ + ": " + text + "\n"
    try:
        with open(filename, encoding="utf-8") as source:
            source_line = source.readlines()[line - 1].strip()
        output += "  " + source_line + "\n"
    except (OSError, IndexError, ValueError):
        pass
    if _sys.stderr is not None:
        _sys.stderr.write(output)
