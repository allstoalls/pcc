"""pcc.stdlib.sys — skeleton replacement for ``sys``.

Surface covers what pcc's own source uses: ``argv``, ``exit``,
``stderr.write``, ``platform``, ``byteorder``, ``version_info.major``. Everything
else is out of scope for P6C.4.
"""

from __future__ import annotations

import sys as _native_sys

from pcc.extern import c_int64, c_obj, extern
from pcc.driver.python_target import PYTHON_TARGET_FULL_VERSION, PYTHON_TARGET_MAJOR, PYTHON_TARGET_MINOR, PYTHON_TARGET_MICRO

_recursion_limit_c: "extern" = extern("py_sys_getrecursionlimit", (), c_int64)
_recursion_set_c: "extern" = extern("py_sys_setrecursionlimit", (c_int64,), c_int64)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_error_pending = extern("py_err_occurred", (), c_int64)
_handled_current = extern("py_exc_handled_current", (), c_obj)
_intern_string = extern("py_str_intern", (c_obj,), c_obj)

# Use the compiler's kernel-backed argv projection to construct real pcc
# strings. Publishing this module must not expose raw extern ``char *`` values
# as Python objects.
argv = _native_sys.argv


# The builtin function every ``sys.exit`` value is, so ``from sys import
# exit`` binds the same object: it raises SystemExit as CPython's does.
exit = _native_sys.exit


class _VersionInfo:
    def __init__(self, major: int, minor: int, micro: int) -> None:
        self.major = major
        self.minor = minor
        self.micro = micro

    def __iter__(self):
        return iter((self.major, self.minor, self.micro))


class _Implementation:
    def __init__(self, name: str) -> None:
        self.name = name


# Runtime version introspection agrees with the compiler's version guards.
# A package-selection override does not change the executing language target.
version_info: _VersionInfo = _VersionInfo(
    PYTHON_TARGET_MAJOR, PYTHON_TARGET_MINOR, PYTHON_TARGET_MICRO
)
version: str = PYTHON_TARGET_FULL_VERSION + " (pcc self-host)"
implementation: _Implementation = _Implementation("pcc")


# A local import or a module passed as an argument reads these fields
# through the live object. Use the same runtime values as direct sys reads.
modules = _native_sys.modules
executable = _native_sys.executable
platform = _native_sys.platform
stdin = _native_sys.stdin
stdout = _native_sys.stdout
stderr = _native_sys.stderr
# The streams sys started with, which assigning to the names above leaves.
__stdin__ = _native_sys.__stdin__
__stdout__ = _native_sys.__stdout__
__stderr__ = _native_sys.__stderr__
path = _native_sys.path
byteorder: str = "little"

# CPython keeps hexversion in step with version_info (a final release).  C
# extensions read both through PyImport_ImportModule("sys"), which returns
# this module once a program compiles it in; protobuf's upb reads hexversion.
hexversion: int = (
    (PYTHON_TARGET_MAJOR << 24)
    | (PYTHON_TARGET_MINOR << 16)
    | (PYTHON_TARGET_MICRO << 8)
    | 0xF0
)
maxsize: int = 9223372036854775807


class _HashInfo:
    """The parameters of the hash of a number."""

    modulus = 2305843009213693951
    inf = 314159
    nan = 0


hash_info = _HashInfo()


def getdefaultencoding() -> str:
    return "utf-8"


def getfilesystemencoding() -> str:
    return "utf-8"


def getfilesystemencodeerrors() -> str:
    return "surrogateescape"


def intern(value, /) -> str:
    if _native_sys.implementation.name != "pcc":
        return _native_sys.intern(value)
    if type(value) is not str:
        if isinstance(value, str):
            raise TypeError("can't intern " + type(value).__name__)
        name = "None" if value is None else type(value).__name__
        raise TypeError("intern() argument must be str, not " + name)
    return _intern_string(value)


def _getframe(depth=0, /):
    """The frame ``depth`` activations below the caller."""
    # len(range()) reads depth as an index and a negative one as 0, as
    # CPython does. One more activation is this function's own.
    return _native_sys._getframe(len(range(depth)) + 1)


def exception():
    """The exception being handled, or None."""
    if _native_sys.implementation.name != "pcc":
        return _native_sys.exception()
    return _handled_current()


def exc_info():
    """(type, value, traceback) of the exception being handled, or
    (None, None, None)."""
    if _native_sys.implementation.name != "pcc":
        return _native_sys.exc_info()
    value = _handled_current()
    if value is None:
        return (None, None, None)
    return (type(value), value, value.__traceback__)


def audit(*args, **kwargs):
    """Raise an audit event to the hooks ``addaudithook`` added. A call
    through this module object runs the same function as a direct
    ``sys.audit(...)``: the one in the owned ``_pcc_audit`` module."""
    return _native_sys.audit(*args, **kwargs)


def addaudithook(*args, **kwargs):
    """Add a hook that ``audit`` calls with each later event."""
    return _native_sys.addaudithook(*args, **kwargs)


def getrecursionlimit() -> int:
    """Return the active interpreter's enforced recursion limit."""
    if _native_sys.implementation.name != "pcc":
        return _native_sys.getrecursionlimit()
    return _recursion_limit_c()


def setrecursionlimit(limit, /) -> None:
    """Update the native activation limit without a host interpreter fallback."""
    if _native_sys.implementation.name != "pcc":
        return _native_sys.setrecursionlimit(limit)
    value = _index_value(limit)
    if _error_pending():
        raise
    if value > 2147483647 or value < -2147483648:
        raise OverflowError("Python int too large to convert to C int")
    _recursion_set_c(value)
    if _error_pending():
        raise
