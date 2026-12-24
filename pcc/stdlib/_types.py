"""The types that types.py names and CPython makes in C (_typesmodule.c).

Most are the runtime's own classes. SimpleNamespace is written here, as are
the constructors of module, code, function and cell objects. pcc has no object
of the last classes of the file: their names only answer isinstance() and
repr().
"""
from __future__ import annotations

import _pcc_type_alias as _alias
from _pcc_async import async_generator as AsyncGeneratorType
from _pcc_type_alias import GenericAlias, Union as UnionType

from pcc.extern import c_int64, c_obj, c_ptr, c_str, c_void, extern

_index = extern("py_obj_index", (c_ptr,), c_obj)
_set_class_attribute = extern("py_class_setattr_raw", (c_obj, c_str, c_obj), c_int64)
_add_class_method = extern("py_class_add_method", (c_obj, c_str, c_obj), c_void)
_builtin_type = extern("py_builtin_type_for_tag", (c_int64,), c_obj)
_traceback_type = extern("py_traceback_object_type", (c_int64,), c_obj)
_mappingproxy_type = extern("py_mappingproxy_type", (), c_obj)
_cell_type = extern("py_cell_class", (), c_obj)
_new_cell = extern("py_cell_new", (c_obj,), c_obj)
_function_from_code = extern("py_func_from_code", (c_obj, c_obj, c_obj, c_obj), c_obj)
_thread_ident = extern("py_threading_get_ident", (), c_int64)

# py_builtin_type_for_tag names the function types by numbers below zero.
FunctionType = LambdaType = type(lambda: None)
BuiltinFunctionType = BuiltinMethodType = _builtin_type(-4)
MethodType = _builtin_type(-5)
WrapperDescriptorType = _builtin_type(-7)
MethodWrapperType = _builtin_type(-8)
MethodDescriptorType = _builtin_type(-9)
CodeType = type((lambda: None).__code__)
CoroutineType = _builtin_type(20)
GeneratorType = type((x for x in ()))
TracebackType = _traceback_type(0)
FrameType = _traceback_type(1)
NoneType = type(None)
NotImplementedType = type(NotImplemented)
EllipsisType = type(Ellipsis)

# --- mappingproxy -------------------------------------------------------------

MappingProxyType = _mappingproxy_type()
_set_class_attribute(MappingProxyType, "__class_getitem__", classmethod(GenericAlias))
_add_class_method(MappingProxyType, "__class_getitem__", classmethod(GenericAlias))

# --- module -------------------------------------------------------------------

# The class of every module object. The runtime makes the linked modules
# without calling it; a program's own ``ModuleType(name)`` runs the
# initializer.
ModuleType = type(_alias)


def _module_init(self, name, doc=None):
    if not isinstance(name, str):
        raise TypeError("module() argument 'name' must be str, not "
                        + ("None" if name is None else type(name).__name__))
    namespace = self.__dict__
    namespace["__name__"] = name
    namespace["__doc__"] = doc
    namespace["__package__"] = None
    namespace["__loader__"] = None
    namespace["__spec__"] = None


_set_class_attribute(ModuleType, "__init__", _module_init)
_add_class_method(ModuleType, "__init__", _module_init)

# --- code ---------------------------------------------------------------------

_CODE_FIELDS = (
    "co_argcount", "co_posonlyargcount", "co_kwonlyargcount", "co_nlocals", "co_stacksize", "co_flags", "co_code",
    "co_consts", "co_names", "co_varnames", "co_filename", "co_name", "co_qualname", "co_firstlineno",
    "co_linetable", "co_exceptiontable", "co_freevars", "co_cellvars",
)
_CODE_INTEGERS = ("argcount", "posonlyargcount", "kwonlyargcount", "nlocals", "stacksize", "flags", "firstlineno")


def _code_argument_error(position, expected, value):
    shown = "None" if value is None else type(value).__name__
    return TypeError("code() argument " + str(position) + " must be " + expected + ", not " + shown)


def _code_new(cls, argcount, posonlyargcount, kwonlyargcount, nlocals, stacksize, flags, codestring, constants,
              names, varnames, filename, name, qualname, firstlineno, linetable, exceptiontable,
              freevars=(), cellvars=(), /):
    """A code object that describes a function compiled elsewhere: extension
    modules make one for each of their functions. It cannot be executed."""
    values = (argcount, posonlyargcount, kwonlyargcount, nlocals, stacksize, flags, codestring, constants, names,
              varnames, filename, name, qualname, firstlineno, linetable, exceptiontable, freevars, cellvars)
    code = object.__new__(cls)
    for index, field in enumerate(_CODE_FIELDS):
        value = values[index]
        if field[3:] in _CODE_INTEGERS:
            value = _index(value)
            if value < -2147483648 or value > 2147483647:
                raise OverflowError("Python int too large to convert to C int")
        elif field in ("co_filename", "co_name", "co_qualname"):
            if not isinstance(value, str):
                raise _code_argument_error(index + 1, "str", value)
        elif field in ("co_code", "co_linetable", "co_exceptiontable"):
            if not isinstance(value, bytes):
                raise _code_argument_error(index + 1, "bytes", value)
        elif not isinstance(value, tuple):
            raise _code_argument_error(index + 1, "tuple", value)
        setattr(code, field, value)
    for field in ("argcount", "posonlyargcount", "kwonlyargcount", "nlocals"):
        if getattr(code, "co_" + field) < 0:
            raise ValueError("code: " + field + " must not be negative")
    return code


def _code_replace(self, /, **changes):
    """A copy of the code object with new values for the given fields."""
    for field in changes:
        if field not in _CODE_FIELDS:
            raise TypeError("replace() got an unexpected keyword argument '" + field + "'")
    code = object.__new__(type(self))
    for field in _CODE_FIELDS:
        if field in changes:
            setattr(code, field, changes[field])
        elif hasattr(self, field):
            setattr(code, field, getattr(self, field))
    if "co_code" not in changes and hasattr(self, "_definition"):
        code._definition = self._definition  # the compiled body (py_code_object)
    return code


_set_class_attribute(CodeType, "__new__", staticmethod(_code_new))
_add_class_method(CodeType, "__new__", _code_new)
_set_class_attribute(CodeType, "replace", _code_replace)
_add_class_method(CodeType, "replace", _code_replace)
_set_class_attribute(CodeType, "__replace__", _code_replace)
_add_class_method(CodeType, "__replace__", _code_replace)

# --- function -----------------------------------------------------------------


def _function_new(cls, code, globals, name=None, argdefs=None, closure=None, kwdefaults=None):
    """Create a function object. ``code`` must be the code of a compiled
    function, whose names stay those of its own module."""
    if not isinstance(code, CodeType):
        raise TypeError("function() argument 'code' must be code, not " + type(code).__name__)
    if not isinstance(globals, dict):
        raise TypeError("function() argument 'globals' must be dict, not " + type(globals).__name__)
    if name is not None and not isinstance(name, str):
        raise TypeError("arg 3 (name) must be None or string")
    if argdefs is not None and not isinstance(argdefs, tuple):
        raise TypeError("arg 4 (defaults) must be None or tuple")
    if kwdefaults is not None and not isinstance(kwdefaults, dict):
        raise TypeError("arg 6 (kwdefaults) must be None or dict")
    function = _function_from_code(code, argdefs, closure, kwdefaults)
    if globals is not function.__globals__:
        raise NotImplementedError("a compiled function reads the names of its own module, not those of 'globals'")
    if name is not None:
        function.__name__ = name
    return function


_set_class_attribute(FunctionType, "__new__", staticmethod(_function_new))
_add_class_method(FunctionType, "__new__", _function_new)

# --- SimpleNamespace ----------------------------------------------------------

_shown = set()  # (id, thread) of the namespaces whose repr is running


class SimpleNamespace:
    """A simple attribute-based namespace."""

    __module__ = "types"
    __hash__ = None

    def __init__(self, *args, **kwargs):
        if len(args) > 1:
            raise TypeError(f"{type(self).__name__} expected at most 1 argument, got {len(args)}")
        if args:
            given = dict(args[0])
            for name in given:
                if not isinstance(name, str):
                    raise TypeError("keywords must be strings")
            self.__dict__.update(given)
        self.__dict__.update(kwargs)

    def __repr__(self):
        name = "namespace" if type(self) is SimpleNamespace else type(self).__name__
        key = id(self), _thread_ident()
        if key in _shown:
            return name + "(...)"
        _shown.add(key)
        try:
            parts = [f"{field}={value!r}" for field, value in self.__dict__.items()
                     if isinstance(field, str) and field]
        finally:
            _shown.discard(key)
        return f"{name}({', '.join(parts)})"

    def __eq__(self, other):
        if isinstance(self, SimpleNamespace) and isinstance(other, SimpleNamespace):
            return self.__dict__ == other.__dict__
        return NotImplemented

    def __reduce__(self):
        return type(self), (), self.__dict__

    def __replace__(self, /, **changes):
        result = type(self)()
        result.__dict__.update(self.__dict__)
        result.__dict__.update(changes)
        return result

# --- cell ---------------------------------------------------------------------


CellType = _cell_type()
_no_contents = object()


def _cell_new(cls, contents=_no_contents, /):
    """A variable that nested functions share, or an empty one."""
    if contents is _no_contents:
        cell = _new_cell(None)
        del cell.cell_contents
        return cell
    return _new_cell(contents)


_set_class_attribute(CellType, "__new__", staticmethod(_cell_new))
_add_class_method(CellType, "__new__", _cell_new)

# --- the names alone ----------------------------------------------------------


class _Slot:
    __slots__ = ("field",)


MemberDescriptorType = type(_Slot.__dict__["field"])


def _refuse(cls, *args, **kwargs):
    raise TypeError(f"cannot create '{cls.__name__}' instances")


def _name_type(name):
    return type(name, (), {"__module__": "builtins", "__slots__": (), "__new__": _refuse})


GetSetDescriptorType = type(FunctionType.__dict__["__code__"])
ClassMethodDescriptorType = _name_type("classmethod_descriptor")
CapsuleType = _name_type("PyCapsule")
FrameLocalsProxyType = _name_type("FrameLocalsProxy")
LazyImportType = _name_type("lazy_import")
