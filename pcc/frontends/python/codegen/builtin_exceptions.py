"""Shared builtin exception tag metadata for Python lowering."""

from __future__ import annotations

from pcc.frontends.python.builtin_function_values import BUILTIN_HELPER_PREFIX, PYTHON_BUILTIN_CLASSES, module_bound_names
from pcc.frontends.python.codegen.hoist_analysis import _PY_BUILTINS_NS
from pcc.frontends.python.codegen.hoist_boxing import function_local_bindings
from pcc.frontends.python.py_ast import Name

# The runtime's lazy iterator kinds (py_iter_adapter_type) by builtin name:
# the value of each name is its class, and a call makes the iterator.
ITERATOR_ADAPTER_KINDS = {"map": 0, "filter": 1, "zip": 2, "enumerate": 3, "reversed": 4}
# Builtin classes the runtime makes on first use (py_iter_adapter_type):
# the lazy iterators above and range, whose slot is 8.
BUILTIN_CLASS_KINDS = dict(ITERATOR_ADAPTER_KINDS, range=8)

# What makes a lazy iterator from that many positional arguments and no
# keyword, without a call of its class.
ITERATOR_MAKERS = {
    ("map", 2): "py_map_of",
    ("filter", 2): "py_filter_of",
    ("zip", 2): "py_zip_of_two",
    ("enumerate", 1): "py_enumerate_of",
    ("reversed", 1): "py_obj_reversed",
}

BUILTIN_EXC_TAG = {
    "BaseException": 0,
    "Exception": 1,
    "ValueError": 2,
    "TypeError": 3,
    "KeyError": 4,
    "IndexError": 5,
    "AttributeError": 6,
    "SyntaxError": 49,
    "RuntimeError": 7,
    "StopIteration": 8,
    "ZeroDivisionError": 9,
    "NameError": 10,
    "NotImplementedError": 11,
    "ArithmeticError": 12,
    "LookupError": 13,
    "OSError": 14,
    "IOError": 14,
    "EnvironmentError": 14,
    "OverflowError": 15,
    "AssertionError": 16,
    "ReferenceError": 18,
    "MemoryError": 19,
    "FileNotFoundError": 34,
    "FileExistsError": 35,
    "IsADirectoryError": 37,
    "NotADirectoryError": 38,
    "PermissionError": 36,
    "BrokenPipeError": 45,
    "ConnectionError": 44,
    "ConnectionAbortedError": 46,
    "ConnectionRefusedError": 47,
    "ConnectionResetError": 48,
    "BlockingIOError": 43,
    "ChildProcessError": 40,
    "InterruptedError": 42,
    "TimeoutError": 41,
    # Every builtin exception has its own tag and runtime parent, so a
    # handler for a subclass (``except FileNotFoundError``) no longer catches
    # its siblings and ``type(e).__name__`` names the real class.
    "UnicodeError": 57,
    "UnicodeDecodeError": 58,
    "UnicodeEncodeError": 59,
    "RecursionError": 56,
    "ImportError": 20,
    "ModuleNotFoundError": 21,
    "EOFError": 52,
    "SystemExit": 53,
    "KeyboardInterrupt": 54,
    "GeneratorExit": 55,
    "StopAsyncIteration": 17,
    "ProcessLookupError": 39,
    "IndentationError": 50,
    "TabError": 51,
    "UnicodeTranslateError": 60,
    "FloatingPointError": 61,
    "BufferError": 62,
    "UnboundLocalError": 63,
    "SystemError": 64,
    # Each warning class has its own identity. The runtime parent table makes
    # the subclasses match Warning without making sibling handlers match.
    "Warning": 22,
    "UserWarning": 23,
    "DeprecationWarning": 24,
    "PendingDeprecationWarning": 25,
    "SyntaxWarning": 26,
    "RuntimeWarning": 27,
    "FutureWarning": 28,
    "ImportWarning": 29,
    "UnicodeWarning": 30,
    "BytesWarning": 31,
    "EncodingWarning": 32,
    "ResourceWarning": 33,
}


def builtin_exc_tag_or_missing(name: str) -> int:
    if name in BUILTIN_EXC_TAG:
        return BUILTIN_EXC_TAG[name]
    return -1


# The names of the builtins namespace a binding of the program can hide.
_BUILTIN_NAMES = frozenset(
    name for name in _PY_BUILTINS_NS if not name.startswith("_")
)


def is_builtin_name(name: str) -> bool:
    """``name`` names a public object of the builtins namespace."""
    return name in _BUILTIN_NAMES


def means_builtin_class(name: str) -> bool:
    """Whether a class name that no module binds or qualifies is the builtin.

    Some module of the program can have a class of the same name, as
    ``google.auth.exceptions`` has ``OSError``: only an import or the name of
    that module means it, however unique it is.
    """
    return name in _BUILTIN_NAMES and name not in PYTHON_BUILTIN_CLASSES


def module_bound_builtin_names(module) -> frozenset:
    """The builtins' names that ``module``'s statements bind.

    A ``def``, ``class``, import or assignment at module level, or a
    ``global`` declaration in a function, binds the module's name.
    """
    names: set = set()
    for name in module_bound_names(module.body):
        if name in _BUILTIN_NAMES:
            names.add(name)
    return frozenset(names)


def _module_has_no_builtins(host) -> bool:
    """Raw ABI modules call their intrinsics by the builtins' names."""
    return (getattr(host, "_freestanding_module", False)
            or getattr(host, "_runtime_port_module", False)
            or getattr(host, "_module_has_c_abi_export", False))


def _in_builtin_helper(host) -> bool:
    """A builtin's own wrapper and helpers call the builtin itself."""
    current = getattr(host, "current_func_def", None)
    return current is not None and current.name.startswith(BUILTIN_HELPER_PREFIX)


def builtin_helper_means_builtin(host, name: str) -> bool:
    """``name`` in a builtin's own wrapper is the builtin, whatever the
    module that the wrapper was added to binds it to."""
    return name in _BUILTIN_NAMES and _in_builtin_helper(host)


def module_global_shadows_builtin(host, name: str) -> bool:
    """A module binding of ``name`` is read through the live namespace.

    CPython reads such a name from the module first and falls back to the
    builtin of the same name only while the global is unbound. The binding
    is a module global or a module-level ``def``, ``class`` or import
    (module_bound_builtin_names); each statement publishes it when it runs.
    Local storage still has its own UnboundLocalError contract. Raw ABI,
    foreign and value-payload globals do not publish ordinary module
    objects.
    """
    entry = host._module_globals.get(name)
    if entry is None and name not in host._module_bound_builtin_names:
        return False
    if _in_builtin_helper(host):
        return False
    local = host.env.get(name)
    if local is not None and (entry is None or local[0] is not entry[0]):
        return False
    if (_module_has_no_builtins(host)
            or getattr(host, "_cpy_module_flags", {}).get(name, False)):
        return False
    if entry is not None and host._is_valueclass_payload_type(entry[1]):
        return False
    return True


def builtin_name_uses_module_lookup(host, name: str) -> bool:
    """A builtin's name that the module binds reads the live binding.

    The builtin is the fallback while the binding is unbound
    (_emit_owned_module_name_lookup), for a call as for any other read.
    Module dunders such as ``__name__`` have their own lowering.
    """
    return name in _BUILTIN_NAMES and module_global_shadows_builtin(host, name)


def builtin_name_is_rebound(host, name: str) -> bool:
    """A binding of the program, not the builtin, is what ``name`` reads.

    A local binding hides the builtin of the same name for the whole
    function; a module binding hides it while bound
    (builtin_name_uses_module_lookup). A call through either is an ordinary
    call of the bound object, never the builtin's own lowering.
    """
    if name not in _BUILTIN_NAMES or _module_has_no_builtins(host):
        return False
    if host.env.get(name) is not None and not _in_builtin_helper(host):
        return True
    return module_global_shadows_builtin(host, name)


def builtin_call_is_rebound(host, call) -> bool:
    """``call`` calls a binding of the program named like a builtin.

    Such a call is an ordinary call of that binding, never the builtin's own
    lowering (builtin_name_is_rebound). The compiler's own calls of a
    builtin (``Call.builtin_callee``) always reach the builtin.
    """
    func = call.func
    return (
        isinstance(func, Name)
        and not call.builtin_callee
        and builtin_name_is_rebound(host, func.ident)
    )


def function_hidden_builtin_names(host, fd, local_names=None) -> frozenset:
    """The builtins' names a binding hides throughout ``fd``'s body.

    These are its own locals and the module's bindings: the names for which
    builtin_name_is_rebound holds once the function's locals are bound. A
    plan made before that reads them from the source.
    """
    if _module_has_no_builtins(host):
        return frozenset()
    names: set = set(host._module_bound_builtin_names)
    if local_names is None:
        local_names = function_local_bindings(fd)
    for name in local_names:
        if name in _BUILTIN_NAMES:
            names.add(name)
    return frozenset(names)
