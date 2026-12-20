"""pcc.stdlib.inspect — narrow runtime-friendly subset.

Module lookup, file and source queries follow CPython for modules,
functions, methods, classes, frames and code objects, without linecache,
import loaders or tokenize: getsourcelines/findsource read whole module
files only (a function or class source block raises NotImplementedError),
and files are read as UTF-8. Frames come from ``sys._getframe``.
"""
from __future__ import annotations

import os as _native_os
import sys as _native_sys

_empty = object()


class Parameter:
    POSITIONAL_ONLY = 0
    POSITIONAL_OR_KEYWORD = 1
    VAR_POSITIONAL = 2
    KEYWORD_ONLY = 3
    VAR_KEYWORD = 4
    empty = _empty

    def __init__(self, name, kind=POSITIONAL_OR_KEYWORD, default=_empty, annotation=_empty):
        self.name = name
        self.kind = kind
        self.default = default
        self.annotation = annotation

    def replace(self, **kwargs):
        return Parameter(
            kwargs.get("name", self.name),
            kwargs.get("kind", self.kind),
            kwargs.get("default", self.default),
            kwargs.get("annotation", self.annotation),
        )

    def __repr__(self):
        return "<Parameter " + self.name + ">"


class Signature:
    empty = _empty

    def __init__(self, parameters=(), return_annotation=_empty):
        self.parameters = {p.name: p for p in parameters}
        self.return_annotation = return_annotation

    def replace(self, parameters=None, return_annotation=_empty):
        if parameters is None:
            parameters = tuple(self.parameters.values())
        if return_annotation is _empty:
            return_annotation = self.return_annotation
        return Signature(parameters, return_annotation)

    def bind(self, *args, **kwargs):
        return BoundArguments(self, dict(kwargs))

    def __repr__(self):
        return "<Signature>"


class BoundArguments:
    def __init__(self, signature, arguments):
        self.signature = signature
        self.arguments = arguments

    @property
    def args(self):
        return ()

    @property
    def kwargs(self):
        return self.arguments


def signature(obj, *, follow_wrapped=True):
    params = []
    code = getattr(obj, "__code__", None)
    if code is not None:
        names = getattr(code, "co_varnames", ())
        argc = getattr(code, "co_argcount", 0)
        for name in names[:argc]:
            params.append(Parameter(name))
    return Signature(params, getattr(obj, "__annotations__", {}).get("return", _empty))


# types.FunctionType: a def or lambda, not a builtin, as CPython's
# isfunction checks.
_FunctionType = type(lambda: None)
_BuiltinFunctionType = type(len)


def isfunction(obj):
    return isinstance(obj, _FunctionType)


def isbuiltin(obj):
    return isinstance(obj, _BuiltinFunctionType)


def getmro(cls):
    """Return the class's method resolution order, including the class itself."""
    return cls.__mro__


def ismethod(obj):
    return callable(obj) and hasattr(obj, "__self__")


def isclass(obj):
    return isinstance(obj, type)


def ismodule(obj):
    return type(obj).__name__ == "module"


def isframe(obj):
    return type(obj).__name__ == "frame"


def iscode(obj):
    return type(obj).__name__ == "code"


def istraceback(obj):
    return type(obj).__name__ == "traceback"


def isroutine(obj):
    return callable(obj)


def isgeneratorfunction(obj):
    return bool(getattr(obj, "_is_generator_function", False))


def iscoroutinefunction(obj):
    return bool(getattr(obj, "_is_coroutine_function", False))


def isawaitable(obj):
    return hasattr(obj, "__await__")


def getmodule(obj, _filename=None):
    """The module ``obj`` was defined in: a module is its own, anything
    else names its module in ``__module__``. CPython's search of loaded
    modules by file name is not done; such objects give None."""
    if ismodule(obj):
        return obj
    module_name = getattr(obj, "__module__", None)
    if module_name is not None:
        return _native_sys.modules.get(module_name)
    return None


def getfile(obj):
    """The file ``obj`` was defined in."""
    if ismodule(obj):
        filename = getattr(obj, "__file__", None)
        if filename:
            return filename
        raise TypeError(repr(obj) + " is a built-in module")
    if isclass(obj):
        if hasattr(obj, "__module__"):
            module = _native_sys.modules.get(obj.__module__)
            filename = getattr(module, "__file__", None)
            if filename:
                return filename
            if obj.__module__ == "__main__":
                raise OSError("source code not available")
        raise TypeError(repr(obj) + " is a built-in class")
    if hasattr(obj, "__func__"):
        obj = obj.__func__
    if hasattr(obj, "__code__"):
        obj = obj.__code__
    if istraceback(obj):
        obj = obj.tb_frame
    if isframe(obj):
        obj = obj.f_code
    if iscode(obj) or hasattr(obj, "co_filename"):
        return obj.co_filename
    raise TypeError(
        "module, class, method, function, traceback, frame, or code object "
        "was expected, got " + type(obj).__name__
    )


_BYTECODE_SUFFIXES = (".pyc",)
_EXTENSION_SUFFIXES = (".so", ".pyd", ".dylib")


def getsourcefile(obj):
    """The source file of ``obj`` if it exists, else None."""
    filename = getfile(obj)
    for suffix in _BYTECODE_SUFFIXES:
        if filename.endswith(suffix):
            filename = filename[:len(filename) - len(suffix)] + ".py"
            break
    else:
        for suffix in _EXTENSION_SUFFIXES:
            if filename.endswith(suffix):
                return None
    if _native_os.path.exists(filename):
        return filename
    return None


def _source_lines(filename):
    """The lines of ``filename`` with their ends, the last one ended, as
    linecache gives them; [] when it cannot be read."""
    try:
        with open(filename, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except (OSError, UnicodeDecodeError):
        return []
    if lines and not lines[-1].endswith("\n"):
        lines[-1] = lines[-1] + "\n"
    return lines


def _is_module_source(obj):
    if istraceback(obj):
        obj = obj.tb_frame
    return ismodule(obj) or (isframe(obj) and obj.f_code.co_name == "<module>")


def findsource(obj):
    """The lines of the file ``obj`` was defined in and the index of its
    first line, for a module (or a module body's frame)."""
    filename = getsourcefile(obj)
    if not filename:
        filename = getfile(obj)
        if not (filename.startswith("<") and filename.endswith(">")):
            raise OSError("source code not available")
    lines = _source_lines(filename)
    if not lines:
        raise OSError("could not get source code")
    if _is_module_source(obj):
        return lines, 0
    raise NotImplementedError(
        "pcc inspect reads whole module sources only; the source block of "
        + type(obj).__name__ + " objects needs tokenize"
    )


def getsourcelines(obj):
    obj = unwrap(obj)
    lines, lnum = findsource(obj)
    return lines, lnum


def getsource(obj):
    lines, _lnum = getsourcelines(obj)
    return "".join(lines)


def getmembers(obj, predicate=None):
    out = []
    for name in dir(obj):
        try:
            value = getattr(obj, name)
        except Exception:
            continue
        if predicate is None or predicate(value):
            out.append((name, value))
    out.sort(key=lambda x: x[0])
    return out


def getattr_static(obj, attr, default=_empty):
    try:
        return getattr(obj, attr)
    except AttributeError:
        if default is not _empty:
            return default
        raise


def cleandoc(doc):
    """Remove the common margin after the first line (PEP 257)."""
    lines = doc.expandtabs().split("\n")
    margin = -1
    for index in range(1, len(lines)):
        line = lines[index]
        body = line.lstrip(" ")
        if body:
            width = len(line) - len(body)
            if margin < 0 or width < margin:
                margin = width
    lines[0] = lines[0].lstrip(" ")
    if margin > 0:
        for index in range(1, len(lines)):
            lines[index] = lines[index][margin:]
    # A space-only line can still carry indentation after the common
    # margin is removed. Discard only genuinely empty boundary lines.
    first = 0
    end = len(lines)
    while first < end and not lines[first]:
        first += 1
    while end > first and not lines[end - 1]:
        end -= 1
    return "\n".join(lines[first:end])


def getdoc(obj):
    doc = getattr(obj, "__doc__", None)
    return cleandoc(doc) if isinstance(doc, str) else None


def unwrap(func, *, stop=None):
    seen = set()
    while hasattr(func, "__wrapped__"):
        if stop is not None and stop(func):
            break
        if id(func) in seen:
            break
        seen.add(id(func))
        func = func.__wrapped__
    return func


def currentframe():
    """The caller's frame."""
    return _native_sys._getframe(1)


def stack(context=1):
    return []
