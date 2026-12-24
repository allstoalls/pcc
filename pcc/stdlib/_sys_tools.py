"""The parts of ``sys`` that few programs use. A program that names one of
them has this module, and ``sys.__getattr__`` takes them from here.

Compiled code has no frames to trace, no bytecode events and one import mode,
fixed when it was compiled. What only switches those off works here, as in
CPython; what would switch one on raises NotImplementedError.
"""

from __future__ import annotations

import sys as _sys
from operator import index as _index
from types import ModuleType as _ModuleType, SimpleNamespace as _SimpleNamespace

from pcc.extern import c_obj, c_str, extern

_publish_builtin: "extern" = extern("py_builtin_function_publish_in", (c_obj, c_str, c_str, c_str), c_obj)

# What sys.__getattr__ takes from this module.
_SYS_NAMES = frozenset((
    "_base_executable", "_clear_internal_caches", "_clear_type_cache", "_framework", "_get_cpu_count_config",
    "_git", "_home", "_is_gil_enabled", "abi_info", "activate_stack_trampoline", "call_tracing",
    "deactivate_stack_trampoline", "get_asyncgen_hooks", "get_coroutine_origin_tracking_depth",
    "get_lazy_imports", "get_lazy_imports_filter", "getallocatedblocks", "is_remote_debug_enabled",
    "is_stack_trampoline_active", "lazy_modules", "monitoring", "remote_exec", "set_asyncgen_hooks",
    "set_coroutine_origin_tracking_depth", "set_lazy_imports", "set_lazy_imports_filter",
))

abi_info = _SimpleNamespace(pointer_bits=64, free_threaded=False, debug=False, byteorder=_sys.byteorder)
lazy_modules = set()
_git = ("pcc", "", "")
_framework = ""
_home = None
_base_executable = _sys.executable


class _AsyncGenHooks(_sys._Info):
    """asyncgen_hooks

A named tuple providing information about asynchronous
generators hooks.  The attributes are read only."""

    __slots__ = ()
    _names = ("firstiter", "finalizer")

    def __repr__(self):
        return f"asyncgen_hooks(firstiter={self[0]!r}, finalizer={self[1]!r})"


_AsyncGenHooks.__name__ = _AsyncGenHooks.__qualname__ = "asyncgen_hooks"


def call_tracing(func, args, /):
    """Call func(*args), while tracing is enabled.

    The tracing state is saved, and restored afterwards.  This is intended
    to be called from a debugger from a checkpoint, to recursively debug
    some other code."""
    if type(args) is not tuple:
        raise TypeError("call_tracing() argument 2 must be tuple, not " + type(args).__name__)
    return func(*args)


def get_asyncgen_hooks():
    """Return the installed asynchronous generators hooks.

    This returns a namedtuple of the form (firstiter, finalizer)."""
    return _AsyncGenHooks((None, None))


def set_asyncgen_hooks(firstiter=None, finalizer=None):
    """set_asyncgen_hooks([firstiter] [, finalizer])

    Set a finalizer for async generators objects."""
    for name, hook in (("finalizer", finalizer), ("firstiter", firstiter)):
        if hook is not None:
            if not callable(hook):
                raise TypeError("callable " + name + " expected, got " + type(hook).__name__)
            raise NotImplementedError("sys.set_asyncgen_hooks: the event loop closes compiled asynchronous generators")


def get_coroutine_origin_tracking_depth():
    """Check status of origin tracking for coroutine objects in this thread."""
    return 0


def set_coroutine_origin_tracking_depth(depth):
    """Enable or disable origin tracking for coroutine objects in this thread.

    Coroutine objects will track 'depth' frames of traceback information
    about where they came from, available in their cr_origin attribute.

    Set a depth of 0 to disable."""
    if depth < 0:
        raise ValueError("depth must be >= 0")
    if depth:
        raise NotImplementedError("sys.set_coroutine_origin_tracking_depth: compiled coroutines record no origin")


def get_lazy_imports():
    """Return the lazy import mode for the current interpreter.

    The mode is "all" if eligible module-scope imports are potentially lazy.
    The default mode, "normal", respects the 'lazy' keyword and
    __lazy_modules__."""
    return "normal"


def set_lazy_imports(mode):
    """Set the lazy import mode for the current interpreter.

    The mode parameter must be one of these strings:
    - "all": Make eligible module-scope imports potentially lazy.
    - "normal": Respect the 'lazy' keyword and __lazy_modules__.

    The filter from sys.set_lazy_imports_filter can force an eager import."""
    if not isinstance(mode, str):
        raise TypeError("mode must be a string: 'normal' or 'all'")
    if mode == "all":
        raise NotImplementedError("sys.set_lazy_imports: a program's imports are fixed when it is compiled")
    if mode != "normal":
        raise ValueError("mode must be 'normal' or 'all'")


def get_lazy_imports_filter():
    """Get the current lazy imports filter callback.

    Returns the filter callable or None if no filter is set."""
    return None


def set_lazy_imports_filter(filter):
    """Set the lazy imports filter callback.

    The filter receives three positional arguments:

    (importing_module_name, resolved_imported_module_name, fromlist)

    The filter returns True to allow a lazy import, or False to force an
    eager import.
    The filter runs when the import statement executes.

    Pass None to clear the filter."""
    if filter is not None:
        if not callable(filter):
            raise ValueError("filter provided but is not callable")
        raise NotImplementedError("sys.set_lazy_imports_filter: a program's imports are fixed when it is compiled")


def activate_stack_trampoline(backend, /):
    """Activate stack profiler trampoline *backend*."""
    if not isinstance(backend, str):
        raise TypeError("activate_stack_trampoline() argument must be str, not " + type(backend).__name__)
    if backend not in ("perf", "perf_jit"):
        raise ValueError("invalid backend: " + backend)
    raise ValueError("perf trampoline not available")


def deactivate_stack_trampoline():
    """Deactivate the current stack profiler trampoline backend.

    If no stack profiler is activated, this function has no effect."""


def is_stack_trampoline_active():
    """Return *True* if a stack profiler trampoline is active."""
    return False


def is_remote_debug_enabled():
    """Return True if remote debugging is enabled, False otherwise."""
    return False


def remote_exec(pid, script):
    """Executes a file containing Python code in a given remote Python process.

    This function returns immediately, and the code will be executed by the
    target process's main thread at the next available opportunity,
    similarly to how signals are handled.  There is no interface to
    determine when the code has been executed.  The caller is responsible
    for making sure that the file still exists whenever the remote process
    tries to read it and that it hasn't been overwritten.

    The remote process must be running a CPython interpreter of the same
    major and minor version as the local process.  If either the local or
    remote interpreter is pre-release (alpha, beta, or release candidate)
    then the local and remote interpreters must be the same exact version.

    Args:
         pid (int): The process ID of the target Python process.
         script (str|bytes): The path to a file containing
             the Python code to be executed."""
    raise RuntimeError("Remote debugging is not enabled")


def getallocatedblocks():
    """Return the number of memory blocks currently allocated."""
    # The documented answer of an implementation that does not count them.
    return 0


def _is_gil_enabled():
    """Return True if the GIL is currently enabled and False otherwise."""
    return True


def _clear_internal_caches():
    """Clear all internal performance-related caches."""


def _clear_type_cache():
    """Clear the internal type lookup cache."""


def _get_cpu_count_config():
    """Private function for getting PyConfig.cpu_count"""
    return -1


_publish_builtin(call_tracing, "sys", "call_tracing", "sys.call_tracing")
_publish_builtin(get_asyncgen_hooks, "sys", "get_asyncgen_hooks", "sys.get_asyncgen_hooks")
_publish_builtin(set_asyncgen_hooks, "sys", "set_asyncgen_hooks", "sys.set_asyncgen_hooks")
_publish_builtin(get_coroutine_origin_tracking_depth, "sys", "get_coroutine_origin_tracking_depth", "sys.get_coroutine_origin_tracking_depth")
_publish_builtin(set_coroutine_origin_tracking_depth, "sys", "set_coroutine_origin_tracking_depth", "sys.set_coroutine_origin_tracking_depth")
_publish_builtin(get_lazy_imports, "sys", "get_lazy_imports", "sys.get_lazy_imports")
_publish_builtin(set_lazy_imports, "sys", "set_lazy_imports", "sys.set_lazy_imports")
_publish_builtin(get_lazy_imports_filter, "sys", "get_lazy_imports_filter", "sys.get_lazy_imports_filter")
_publish_builtin(set_lazy_imports_filter, "sys", "set_lazy_imports_filter", "sys.set_lazy_imports_filter")
_publish_builtin(activate_stack_trampoline, "sys", "activate_stack_trampoline", "sys.activate_stack_trampoline")
_publish_builtin(deactivate_stack_trampoline, "sys", "deactivate_stack_trampoline", "sys.deactivate_stack_trampoline")
_publish_builtin(is_stack_trampoline_active, "sys", "is_stack_trampoline_active", "sys.is_stack_trampoline_active")
_publish_builtin(is_remote_debug_enabled, "sys", "is_remote_debug_enabled", "sys.is_remote_debug_enabled")
_publish_builtin(remote_exec, "sys", "remote_exec", "sys.remote_exec")
_publish_builtin(getallocatedblocks, "sys", "getallocatedblocks", "sys.getallocatedblocks")
_publish_builtin(_is_gil_enabled, "sys", "_is_gil_enabled", "sys._is_gil_enabled")
_publish_builtin(_clear_internal_caches, "sys", "_clear_internal_caches", "sys._clear_internal_caches")
_publish_builtin(_clear_type_cache, "sys", "_clear_type_cache", "sys._clear_type_cache")
_publish_builtin(_get_cpu_count_config, "sys", "_get_cpu_count_config", "sys._get_cpu_count_config")


# ------------------------------------------------------------ sys.monitoring

monitoring = _ModuleType("sys.monitoring")
_EVENTS = (
    "PY_START", "PY_RESUME", "PY_RETURN", "PY_YIELD", "CALL", "LINE", "INSTRUCTION", "JUMP", "BRANCH_LEFT",
    "BRANCH_RIGHT", "STOP_ITERATION", "RAISE", "EXCEPTION_HANDLED", "PY_UNWIND", "PY_THROW", "RERAISE",
    "C_RETURN", "C_RAISE", "BRANCH",
)
monitoring.events = _SimpleNamespace(**{name: 1 << index for index, name in enumerate(_EVENTS)}, NO_EVENTS=0)
monitoring.DISABLE = object()
monitoring.MISSING = object()
monitoring.DEBUGGER_ID = 0
monitoring.COVERAGE_ID = 1
monitoring.PROFILER_ID = 2
monitoring.OPTIMIZER_ID = 5
_tools = {}
_callbacks = {}


def _tool(tool_id, used=True):
    if not 0 <= _index(tool_id) <= 5:
        raise ValueError(f"invalid tool {tool_id} (must be between 0 and 5)")
    if used and tool_id not in _tools:
        raise ValueError(f"tool {tool_id} is not in use")
    return tool_id


def _no_events(event_set):
    if event_set < 0 or event_set >= 1 << len(_EVENTS):
        raise ValueError(f"invalid event set 0x{event_set & 0xffffffff:x}")
    if event_set:
        raise NotImplementedError("sys.monitoring: compiled code has no events")


def use_tool_id(tool_id, name, /):
    _tool(tool_id, False)
    if not isinstance(name, str):
        raise ValueError("tool name must be a str")
    if tool_id in _tools:
        raise ValueError(f"tool {tool_id} is already in use")
    _tools[tool_id] = name


def clear_tool_id(tool_id, /):
    if _tool(tool_id, False) in _tools:
        for key in [key for key in _callbacks if key[0] == tool_id]:
            del _callbacks[key]


def free_tool_id(tool_id, /):
    clear_tool_id(tool_id)
    _tools.pop(tool_id, None)


def get_tool(tool_id, /):
    return _tools.get(_tool(tool_id, False))


def register_callback(tool_id, event, func, /):
    _tool(tool_id, False)
    if event <= 0 or event.bit_count() != 1:
        raise ValueError("The callback can only be set for one event at a time")
    if event >= 1 << len(_EVENTS):
        raise ValueError(f"invalid event {event}")
    previous = _callbacks.pop((tool_id, event), None)
    if func is not None:
        _callbacks[tool_id, event] = func
    return previous


def get_events(tool_id, /):
    _tool(tool_id)
    return 0


def set_events(tool_id, event_set, /):
    _tool(tool_id)
    _no_events(event_set)


def get_local_events(tool_id, code, /):
    _code(code)
    _tool(tool_id)
    return 0


def set_local_events(tool_id, code, event_set, /):
    _code(code)
    _tool(tool_id)
    _no_events(event_set)


def _code(code):
    if type(code).__name__ != "code":
        raise TypeError("code must be a code object")


def restart_events():
    return None


for _name in ("clear_tool_id", "free_tool_id", "get_events", "get_local_events", "get_tool", "register_callback",
              "restart_events", "set_events", "set_local_events", "use_tool_id"):
    setattr(monitoring, _name, globals()[_name])
del _name
