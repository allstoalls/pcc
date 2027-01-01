"""Publish native builtin objects for module attributes and dynamic lookups.

Bare references reuse the compiler's ordinary builtin function wrappers,
exception classes and type caches. Updating the live module dictionary also
publishes names which cannot be assignment targets in Python.
"""
from pcc.extern import c_int32, c_int64, c_obj, c_str, extern

# These functions stand for C code: they do not count toward the recursion
# limit and have no frames.
__pcc_recursion_counts__ = ()

_import_level: "extern" = extern(
    "PyImport_ImportModuleLevelObject", (c_obj, c_obj, c_obj, c_obj, c_int32), c_obj)
_publish_builtin: "extern" = extern("py_builtin_function_publish_in", (c_obj, c_str, c_str, c_str), c_obj)
_set_original: "extern" = extern("py_import_set_original", (c_obj,), c_int32)
_error_pending: "extern" = extern("py_err_occurred", (), c_int64)


def _import(name, globals=None, locals=None, fromlist=(), level=0):
    module = _import_level(name, globals, locals, fromlist, level)
    if _error_pending():
        raise
    return module


_import.__name__ = _import.__qualname__ = "__import__"
_publish_builtin(_import, "builtins", "__import__", "module.__import__")


def _break(*args, **kws):
    """Call sys.breakpointhook(*args, **kws)."""
    import _pcc_breakpoint

    return _pcc_breakpoint.call_hook(args, kws)


_break.__name__ = _break.__qualname__ = "breakpoint"
_publish_builtin(_break, "builtins", "breakpoint", "module.breakpoint")

globals().update({
    "False": False, "True": True, "None": None, "NotImplemented": NotImplemented,
    "Ellipsis": Ellipsis, "__debug__": True,
    "abs": abs, "aiter": aiter, "all": all, "anext": anext, "any": any, "ascii": ascii, "bin": bin,
    "bool": bool, "breakpoint": _break, "bytearray": bytearray, "bytes": bytes, "callable": callable,
    "chr": chr, "classmethod": classmethod, "compile": compile, "complex": complex,
    "copyright": copyright, "credits": credits, "exit": exit, "help": help, "license": license, "quit": quit,
    "delattr": delattr, "dict": dict, "dir": dir, "divmod": divmod, "enumerate": enumerate,
    "eval": eval, "exec": exec, "filter": filter, "float": float,
    "format": format, "frozendict": frozendict, "sentinel": sentinel, "frozenset": frozenset, "getattr": getattr,
    "globals": globals, "hasattr": hasattr, "hash": hash, "hex": hex, "id": id, "input": input,
    "int": int, "isinstance": isinstance, "issubclass": issubclass, "iter": iter,
    "len": len, "list": list, "locals": locals, "map": map, "max": max, "memoryview": memoryview,
    "min": min, "next": next, "object": object, "oct": oct, "open": open,
    "ord": ord, "pow": pow, "print": print, "property": property,
    "range": range, "repr": repr, "reversed": reversed, "round": round,
    "set": set, "setattr": setattr, "slice": slice, "sorted": sorted,
    "staticmethod": staticmethod, "str": str, "sum": sum, "super": super,
    "tuple": tuple, "type": type, "vars": vars, "zip": zip,
    "ArithmeticError": ArithmeticError, "AssertionError": AssertionError,
    "AttributeError": AttributeError, "BaseException": BaseException,
    "BaseExceptionGroup": BaseExceptionGroup, "ExceptionGroup": ExceptionGroup,
    "BlockingIOError": BlockingIOError, "BrokenPipeError": BrokenPipeError,
    "BufferError": BufferError, "BytesWarning": BytesWarning,
    "ChildProcessError": ChildProcessError, "ConnectionAbortedError": ConnectionAbortedError,
    "ConnectionError": ConnectionError, "ConnectionRefusedError": ConnectionRefusedError,
    "ConnectionResetError": ConnectionResetError, "DeprecationWarning": DeprecationWarning,
    "EOFError": EOFError, "EncodingWarning": EncodingWarning, "Exception": Exception,
    "FileExistsError": FileExistsError, "FileNotFoundError": FileNotFoundError,
    "FloatingPointError": FloatingPointError,
    "FutureWarning": FutureWarning, "GeneratorExit": GeneratorExit, "ImportCycleError": ImportCycleError, "ImportError": ImportError,
    "ImportWarning": ImportWarning, "IndentationError": IndentationError, "IndexError": IndexError,
    "InterruptedError": InterruptedError, "IsADirectoryError": IsADirectoryError,
    "KeyError": KeyError, "KeyboardInterrupt": KeyboardInterrupt, "LookupError": LookupError,
    "MemoryError": MemoryError, "ModuleNotFoundError": ModuleNotFoundError, "NameError": NameError,
    "NotADirectoryError": NotADirectoryError, "NotImplementedError": NotImplementedError,
    "OSError": OSError, "OverflowError": OverflowError,
    "PendingDeprecationWarning": PendingDeprecationWarning, "PermissionError": PermissionError,
    "PythonFinalizationError": PythonFinalizationError,
    "ProcessLookupError": ProcessLookupError, "RecursionError": RecursionError,
    "ReferenceError": ReferenceError,
    "ResourceWarning": ResourceWarning, "RuntimeError": RuntimeError,
    "RuntimeWarning": RuntimeWarning, "StopAsyncIteration": StopAsyncIteration,
    "StopIteration": StopIteration, "SyntaxError": SyntaxError, "SyntaxWarning": SyntaxWarning,
    "SystemError": SystemError, "SystemExit": SystemExit, "TabError": TabError,
    "TimeoutError": TimeoutError, "TypeError": TypeError, "UnboundLocalError": UnboundLocalError,
    "UnicodeDecodeError": UnicodeDecodeError, "UnicodeEncodeError": UnicodeEncodeError,
    "UnicodeError": UnicodeError, "UnicodeTranslateError": UnicodeTranslateError,
    "UnicodeWarning": UnicodeWarning, "UserWarning": UserWarning, "ValueError": ValueError,
    "Warning": Warning, "_IncompleteInputError": _IncompleteInputError, "ZeroDivisionError": ZeroDivisionError, "EnvironmentError": OSError,
    "IOError": OSError, "__import__": _import,
})
# Import statements call what the program puts in its place.
_set_original(_import)
del _break, _import
