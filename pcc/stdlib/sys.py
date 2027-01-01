"""``sys`` for compiled programs.

codegen/attr_load_lowering.py answers the common names (``argv``, ``path``,
``platform``, ...) itself; a program that uses another one, or the module as
a value, has this module (pipeline_import_scan.sys_import_needs_module).

_sys_tools has the names that few programs use, and _imp gives ``meta_path``,
``path_hooks`` and ``path_importer_cache`` to a program that names one of
them. Those of the bytecode interpreter's machinery are missing, so that a
program cannot rely on them: the frames and exceptions of other threads, and
the memory allocator's statistics.
"""

from __future__ import annotations

import sys as _native_sys

from _namespace import SimpleNamespace as _SimpleNamespace, give_module_constructor as _give_module_constructor
from pcc.extern import c_int64, c_obj, extern
from pcc.driver.python_target import (
    PYTHON_RUNTIME_VERSION, PYTHON_TARGET_MAJOR, PYTHON_TARGET_MINOR, PYTHON_TARGET_MICRO,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_recursion_limit_c: "extern" = extern("py_sys_getrecursionlimit", (), c_int64)
_recursion_set_c: "extern" = extern("py_sys_setrecursionlimit", (c_int64,), c_int64)
_index_value = extern("py_obj_index", (c_obj,), c_obj)
_error_pending = extern("py_err_occurred", (), c_int64)
_handled_current = extern("py_exc_handled_current", (), c_obj)
_intern_string = extern("py_str_intern", (c_obj,), c_obj)
_frame_module_name_at = extern("py_frame_module_name_at", (c_int64,), c_obj)
_print_unhandled = extern("py_exc_print_unhandled", (c_obj,), None)
_format_exception = extern("py_exc_traceback_format_exc", (c_obj,), c_obj)
_reference_count = extern("py_sys_getrefcount", (c_obj,), c_int64)
_memory_size = extern("py_obj_sizeof", (c_obj,), c_int64)
_digits_limit = extern("py_int_max_str_digits", (), c_int64)
_digits_set_limit = extern("py_int_set_max_str_digits", (c_int64,), None)
_environment_value = extern("py_os_getenv", (c_obj, c_obj), c_obj)

_NO_DEFAULT = object()

# CPython's sys is C code: none of its functions counts toward the recursion
# limit or has a frame.
__pcc_recursion_counts__ = ()

# Use the compiler's kernel-backed argv projection to construct real pcc
# strings. Publishing this module must not expose raw extern ``char *`` values
# as Python objects.
argv = _native_sys.argv


# The builtin function every ``sys.exit`` value is, so ``from sys import
# exit`` binds the same object: it raises SystemExit as CPython's does.
exit = _native_sys.exit


class _Info(tuple):
    """A tuple whose items have names, like CPython's struct sequences."""

    __slots__ = ()
    _names = ()
    _hidden = {}

    def __getattr__(self, name):
        if name in self._names:
            return self[self._names.index(name)]
        if name in self._hidden:
            return self._hidden[name]
        raise AttributeError("'sys." + type(self).__name__ + "' object has no attribute " + repr(name))

    def __repr__(self):
        parts = [name + "=" + repr(value) for name, value in zip(self._names, self)]
        return "sys." + type(self).__name__ + "(" + ", ".join(parts) + ")"

    def __dir__(self):
        return sorted([*object.__dir__(self), *self._names, *self._hidden])


class _VersionInfo(_Info):
    __slots__ = ()
    _names = ("major", "minor", "micro", "releaselevel", "serial")


class _Flags(_Info):
    __slots__ = ()
    _names = (
        "debug", "inspect", "interactive", "optimize", "dont_write_bytecode", "no_user_site", "no_site",
        "ignore_environment", "verbose", "bytes_warning", "quiet", "hash_randomization", "isolated",
        "dev_mode", "utf8_mode", "warn_default_encoding", "safe_path", "int_max_str_digits",
    )
    _hidden = {"gil": 1, "thread_inherit_context": 0, "context_aware_warnings": 0, "lazy_imports": -1}


class _FloatInfo(_Info):
    __slots__ = ()
    _names = (
        "max", "max_exp", "max_10_exp", "min", "min_exp", "min_10_exp", "dig", "mant_dig", "epsilon", "radix",
        "rounds",
    )


class _IntInfo(_Info):
    __slots__ = ()
    _names = ("bits_per_digit", "sizeof_digit", "default_max_str_digits", "str_digits_check_threshold")


class _HashInfo(_Info):
    __slots__ = ()
    _names = ("width", "modulus", "inf", "nan", "imag", "algorithm", "hash_bits", "seed_bits", "cutoff")


class _ThreadInfo(_Info):
    __slots__ = ()
    _names = ("name", "lock", "version")


for _class, _name in (
    (_VersionInfo, "version_info"), (_Flags, "flags"), (_FloatInfo, "float_info"), (_IntInfo, "int_info"),
    (_HashInfo, "hash_info"), (_ThreadInfo, "thread_info"),
):
    _class.__name__ = _class.__qualname__ = _name
del _class, _name


# Runtime version introspection agrees with the compiler's version guards.
# A package-selection override does not change the executing language target.
version_info = _VersionInfo((PYTHON_TARGET_MAJOR, PYTHON_TARGET_MINOR, PYTHON_TARGET_MICRO, "final", 0))
version: str = PYTHON_RUNTIME_VERSION


def _disable_bytecode(setting):
    # CPython disables writes for a nonempty flag except a decimal zero.
    # The number can have leading C whitespace and a sign.
    if not setting:
        return False
    number = setting.lstrip(" \t\n\r\v\f")
    if number.startswith(("+", "-")):
        number = number[1:]
    return not number or bool(number.strip("0"))


# Source imports need these settings before os itself can import modules.
if _native_sys.implementation.name == "pcc":
    pycache_prefix = _environment_value("PYTHONPYCACHEPREFIX", None) or None
    dont_write_bytecode = _disable_bytecode(_environment_value("PYTHONDONTWRITEBYTECODE", None))
    warnoptions = [_option for _option in (_environment_value("PYTHONWARNINGS", None) or "").split(",") if _option]
else:
    pycache_prefix = _native_sys.pycache_prefix
    dont_write_bytecode = _native_sys.dont_write_bytecode
    warnoptions = _native_sys.warnoptions
flags = _Flags((0, 0, 0, 0, int(dont_write_bytecode), 0, 0, 0, 0, 0, 0, 1, 0, False, 1, 0, False, 4300))
float_info = _FloatInfo((
    1.7976931348623157e+308, 1024, 308, 2.2250738585072014e-308, -1021, -307, 15, 53, 2.220446049250313e-16, 2, 1,
))
int_info = _IntInfo((30, 4, 4300, 640))
hash_info = _HashInfo((64, 2305843009213693951, 314159, 0, 1000003, "siphash13", 64, 128, 0))
thread_info = _ThreadInfo(("pthread", "pymutex", None))
float_repr_style = "short"
maxunicode = 1114111
api_version = 1013
abiflags = ""
platlibdir = "DLLs" if _native_sys.platform == "win32" else "lib"
copyright = (
    "Copyright (c) 2001 Python Software Foundation.\nAll Rights Reserved.\n\n"
    "Copyright (c) 2000 BeOpen.com.\nAll Rights Reserved.\n\n"
    "Copyright (c) 1995-2001 Corporation for National Research Initiatives.\nAll Rights Reserved.\n\n"
    "Copyright (c) 1991-1995 Stichting Mathematisch Centrum, Amsterdam.\nAll Rights Reserved."
)
_xoptions = {}
# The names of CPython's standard library, whether or not a provider exists.
stdlib_module_names = frozenset("""
    __future__ _abc _aix_support _android_support _apple_support _ast _ast_unparse _asyncio _bisect
    _blake2 _bz2 _codecs _codecs_cn _codecs_hk _codecs_iso2022 _codecs_jp _codecs_kr _codecs_tw
    _collections _collections_abc _colorize _compat_pickle _contextvars _csv _ctypes _curses
    _curses_panel _datetime _dbm _decimal _elementtree _frozen_importlib _frozen_importlib_external
    _functools _gdbm _hashlib _heapq _hmac _imp _interpchannels _interpqueues _interpreters _io
    _ios_support _json _locale _lsprof _lzma _markupbase _math_integer _md5 _multibytecodec
    _multiprocessing _opcode _opcode_metadata _operator _osx_support _overlapped _pickle _posixshmem
    _posixsubprocess _py_abc _py_warnings _pydatetime _pydecimal _pyio _pylong _pyrepl _queue
    _random _remote_debugging _scproxy _sha1 _sha2 _sha3 _signal _sitebuiltins _socket _sqlite3 _sre
    _ssl _stat _statistics _string _strptime _struct _suggestions _symtable _sysconfig _thread
    _threading_local _tkinter _tokenize _tracemalloc _types _typing _uuid _warnings _weakref
    _weakrefset _winapi _wmi _zoneinfo _zstd abc annotationlib antigravity argparse array ast
    asyncio atexit base64 bdb binascii bisect builtins bz2 cProfile calendar cmath cmd code codecs
    codeop collections colorsys compileall compression concurrent configparser contextlib
    contextvars copy copyreg csv ctypes curses dataclasses datetime dbm decimal difflib dis doctest
    email encodings ensurepip enum errno faulthandler fcntl filecmp fileinput fnmatch fractions
    ftplib functools gc genericpath getopt getpass gettext glob graphlib grp gzip hashlib heapq hmac
    html http idlelib imaplib importlib inspect io ipaddress itertools json keyword linecache locale
    logging lzma mailbox marshal math mimetypes mmap modulefinder msvcrt multiprocessing netrc nt
    ntpath nturl2path numbers opcode operator optparse os pathlib pdb pickle pickletools pkgutil
    platform plistlib poplib posix posixpath pprint profile profiling pstats pty pwd py_compile
    pyclbr pydoc pydoc_data pyexpat queue quopri random re readline reprlib resource rlcompleter
    runpy sched secrets select selectors shelve shlex shutil signal site smtplib socket socketserver
    sqlite3 ssl stat statistics string stringprep struct subprocess symtable sys sysconfig syslog
    tabnanny tarfile tempfile termios textwrap this threading time timeit tkinter token tokenize
    tomllib trace traceback tracemalloc tty turtle turtledemo types typing unicodedata unittest
    urllib uuid venv warnings wave weakref webbrowser winreg winsound wsgiref xml xmlrpc zipapp
    zipfile zipimport zlib zoneinfo
""".split())
builtin_module_names = tuple("""
    _abc _ast _asyncio _codecs _collections _contextvars _datetime _functools _hashlib _imp _io
    _locale _opcode _operator _signal _sre _ssl _stat _string _suggestions _symtable _sysconfig
    _thread _tokenize _tracemalloc _types _typing _warnings _weakref atexit builtins errno
    faulthandler gc itertools marshal posix pwd sys time
""".split())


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
_give_module_constructor(type(_native_sys))
# The folder that starts sys.path, which runpy takes away for the library's
# command lines, and that of the library's sources, which a program does not have.
_path0 = path[0] if path else None
_stdlib_dir = None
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
implementation = _SimpleNamespace(
    name="pcc", cache_tag="pcc-315", version=version_info, hexversion=hexversion, supports_isolated_interpreters=False)
prefix = _native_sys.prefix
base_prefix = _native_sys.base_prefix
exec_prefix = prefix
base_exec_prefix = base_prefix
orig_argv = [executable, *argv[1:]]


def getdefaultencoding() -> str:
    return "utf-8"


def getfilesystemencoding() -> str:
    return "utf-8"


def getfilesystemencodeerrors() -> str:
    return "surrogatepass" if _native_sys.platform == "win32" else "surrogateescape"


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
    # CPython does.
    return _native_sys._getframe(len(range(depth)))


def _getframemodulename(depth=0):
    """The name of the module the frame ``depth`` runs in, or None."""
    return _frame_module_name_at(len(range(depth)))


def getsizeof(object, default=_NO_DEFAULT, /):
    """The size of ``object`` in bytes as its ``__sizeof__`` answers."""
    method = getattr(type(object), "__sizeof__", None)
    if method is None:
        # A builtin type here has no such method; the runtime knows its layout.
        return _memory_size(object)
    try:
        size = _index_value(method(object))
    except TypeError:
        if default is not _NO_DEFAULT:
            return default
        raise
    if size < 0:
        raise ValueError("__sizeof__() should return >= 0")
    return size


def getrefcount(object, /):
    """The references to ``object``: a compiled program keeps fewer of its
    own than CPython's stack does."""
    return _reference_count(object)


def displayhook(object, /):
    """Print the repr of a value that is not None."""
    if object is None:
        return
    _native_sys.stdout.write(repr(object) + "\n")
    builtins = modules.get("builtins")
    if builtins is not None:
        builtins._ = object


def excepthook(exctype, value, traceback, /):
    """Print an exception with its traceback to standard error.

    The runtime calls the function a program assigned to ``sys.excepthook``
    for an exception that nothing handled (py_exc_handle_uncaught).
    """
    if not isinstance(value, BaseException):
        raise TypeError(
            "print_exception(): Exception expected for value, " + type(value).__name__ + " found")
    if traceback is not None and value.__traceback__ is None:
        value = value.with_traceback(traceback)
    _print_unhandled(value)


class UnraisableHookArgs(_Info):
    """Type used to pass arguments to sys.unraisablehook."""

    __slots__ = ()
    _names = ("exc_type", "exc_value", "exc_traceback", "err_msg", "object")

    def __repr__(self):
        return super().__repr__().removeprefix("sys.")


# Not a name of the module, as in CPython.
_UnraisableHookArgs = UnraisableHookArgs
del UnraisableHookArgs


def unraisablehook(unraisable, /):
    """Print an exception that no code could handle, such as one raised by a
    ``__del__`` method or by the callback of a weak reference."""
    if type(unraisable) is not _UnraisableHookArgs:
        raise TypeError("sys.unraisablehook argument type must be UnraisableHookArgs")
    file = _native_sys.stderr
    if file is None:
        return
    message = unraisable.err_msg
    if unraisable.object is not None:
        try:
            shown = repr(unraisable.object)
        except Exception:
            shown = "<object repr() failed>"
        file.write((message or "Exception ignored in") + ": " + shown + "\n")
    elif message is not None:
        file.write(message + ":\n")
    if unraisable.exc_value is not None:
        file.write(_format_exception(unraisable.exc_value))
    file.flush()


def _report_unraisable(error, message, object):
    """What py_err_report_ignored does with an exception."""
    hook = globals().get("unraisablehook")
    if hook is None:
        hook = __unraisablehook__
    try:
        hook(_UnraisableHookArgs((type(error), error, error.__traceback__, message, object)))
    except BaseException as failed:
        frames = failed.__traceback__
        while frames is not None and frames.tb_frame.f_code.co_name == "_report_unraisable":
            frames = frames.tb_next
        failed.__traceback__ = frames
        __unraisablehook__(_UnraisableHookArgs(
            (type(failed), failed, failed.__traceback__, "Exception ignored in sys.unraisablehook", hook)))


def breakpointhook(*args, **kws):
    """The builtin that starts a debugger calls this function."""
    import _pcc_breakpoint

    return _pcc_breakpoint.call(args, kws)


__breakpointhook__ = breakpointhook
__displayhook__ = displayhook
__excepthook__ = excepthook
__unraisablehook__ = unraisablehook


def is_finalizing():
    """Whether the program is shutting down: its code runs before that."""
    return False


_switch_interval = 0.005


def getswitchinterval():
    return _switch_interval


def setswitchinterval(interval, /):
    global _switch_interval
    interval = float(interval)
    if interval <= 0:
        raise ValueError("switch interval must be strictly positive")
    _switch_interval = interval


def get_int_max_str_digits():
    """The most digits that int() reads and str() of an int writes, or 0."""
    return _digits_limit()


def set_int_max_str_digits(maxdigits):
    limit = _index_value(maxdigits)
    if limit != 0 and limit < 640:
        raise ValueError(f"maxdigits must be >= {640} or 0 for unlimited")
    _digits_set_limit(limit)


# Compiled code has no events; source that exec() runs has them in _pcc_watch.


def gettrace():
    """Return the global debug tracing function set with sys.settrace.

    See the debugger chapter in the library manual."""
    try:
        import _pcc_watch
    except ImportError:
        return None
    return _pcc_watch.gettrace()


def getprofile():
    """Return the profiling function set with sys.setprofile.

    See the profiler chapter in the library manual."""
    try:
        import _pcc_watch
    except ImportError:
        return None
    return _pcc_watch.getprofile()


def settrace(function, /):
    """Set the global debug tracing function.

    It will be called on each function call.  See the debugger chapter
    in the library manual."""
    try:
        import _pcc_watch
    except ImportError:
        if function is not None:
            raise NotImplementedError("sys.settrace: compiled code has no events") from None
        return
    _pcc_watch.settrace(function)


def setprofile(function, /):
    """Set the profiling function.

    It will be called on each function call and return.  See the profiler
    chapter in the library manual."""
    try:
        import _pcc_watch
    except ImportError:
        if function is not None:
            raise NotImplementedError("sys.setprofile: compiled code has no events") from None
        return
    _pcc_watch.setprofile(function)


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


_IMPORT_SYSTEM_NAMES = ("meta_path", "path_hooks", "path_importer_cache")


def __getattr__(name):
    """A name of _sys_tools, or of the import system, which only a program
    that writes the name links (pipeline_dependency_closure.py)."""
    try:
        if name in _IMPORT_SYSTEM_NAMES:
            import _imp  # its start sets them

            return globals()[name]
        if name == "monitoring" or name == "call_tracing":
            import _pcc_watch
            return getattr(_pcc_watch, name)
        if not name.startswith("__"):
            import _sys_tools
            if name in _sys_tools._SYS_NAMES:
                return getattr(_sys_tools, name)
    except ImportError:
        pass
    if name == "getwindowsversion" and platform == "win32":
        import _sys_windows
        return _sys_windows.getwindowsversion
    raise AttributeError("module 'sys' has no attribute " + repr(name))
