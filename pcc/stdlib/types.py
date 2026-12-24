"""pcc.stdlib.types — small runtime subset.

The real CPython ``types`` module exposes many interpreter implementation
classes.  pcc self-host only needs a tiny, runtime-friendly subset: enough for
feature tests, SimpleNamespace-style records, and code that imports names such
as ModuleType / FunctionType without doing CPython-specific introspection.
"""
from __future__ import annotations

import sys

from pcc.extern import c_int64, c_obj, c_ptr, c_str, c_void, extern

_index = extern("py_obj_index", (c_ptr,), c_obj)
_set_class_attribute = extern("py_class_setattr_raw", (c_obj, c_str, c_obj), c_int64)
_add_class_method = extern("py_class_add_method", (c_obj, c_str, c_obj), c_void)
_mark_pattern_kind = extern("py_class_mark_pattern_kind", (c_obj, c_int64), c_void)


class SimpleNamespace:
    def __init__(self, **kwargs) -> None:
        for k, v in kwargs.items():
            setattr(self, k, v)

    def __repr__(self) -> str:
        parts = []
        for k, v in self.__dict__.items():
            parts.append(str(k) + "=" + repr(v))
        return "namespace(" + ", ".join(parts) + ")"

    def __eq__(self, other) -> bool:
        return hasattr(other, "__dict__") and self.__dict__ == other.__dict__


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


# The class of every module object. The runtime makes the linked modules
# without calling it; a program's own ``ModuleType(name)`` runs the
# initializer.
ModuleType = type(sys)
if sys.implementation.name == "pcc":
    _set_class_attribute(ModuleType, "__init__", _module_init)
    _add_class_method(ModuleType, "__init__", _module_init)


class MappingProxyType:
    def __init__(self, mapping) -> None:
        self._mapping = mapping

    def __getitem__(self, key):
        return self._mapping[key]

    def get(self, key, default=None):
        return self._mapping.get(key, default)

    def keys(self):
        return self._mapping.keys()

    def values(self):
        return self._mapping.values()

    def items(self):
        return self._mapping.items()

    def __contains__(self, key) -> bool:
        return key in self._mapping

    def __iter__(self):
        return iter(self._mapping)

    def __len__(self) -> int:
        return len(self._mapping)

    def __reversed__(self):
        return reversed(self._mapping)

    def __eq__(self, other):
        if isinstance(other, MappingProxyType):
            other = other._mapping
        return self._mapping == other

    def __hash__(self) -> int:
        return hash(self._mapping)

    def __or__(self, other):
        if isinstance(other, MappingProxyType):
            other = other._mapping
        return self._mapping | other

    def __ror__(self, other):
        return other | self._mapping

    def __str__(self) -> str:
        return str(self._mapping)

    def __repr__(self) -> str:
        return "mappingproxy(" + repr(self._mapping) + ")"

    def copy(self):
        return self._mapping.copy()


if sys.implementation.name == "pcc":
    # A match pattern takes the instances for mappings.
    _mark_pattern_kind(MappingProxyType, 2)


def new_class(name, bases=(), kwds=None, exec_body=None):
    ns = {}
    if exec_body is not None:
        exec_body(ns)
    return type(name, bases, ns)


def prepare_class(name, bases=(), kwds=None):
    return (type, {}, kwds or {})


def resolve_bases(bases):
    return bases


def coroutine(func):
    return func


class _MethodHost:
    def _method(self):
        pass


FunctionType = type(lambda: None)
LambdaType = FunctionType
BuiltinFunctionType = type(len)
BuiltinMethodType = type([].append)
MethodType = type(_MethodHost()._method)
ModuleTypeType = ModuleType
GeneratorType = type((x for x in ()))
CoroutineType = object
AsyncGeneratorType = object
CodeType = type((lambda: None).__code__)
FrameType = object
TracebackType = object
CellType = object
NoneType = type(None)
NotImplementedType = type(NotImplemented)
EllipsisType = type(Ellipsis)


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
    return code


if sys.implementation.name == "pcc":
    _set_class_attribute(CodeType, "__new__", staticmethod(_code_new))
    _add_class_method(CodeType, "__new__", _code_new)
    _set_class_attribute(CodeType, "replace", _code_replace)
    _add_class_method(CodeType, "replace", _code_replace)


def _type_repr(obj):
    """CPython's _Py_typing_type_repr for one generic or union argument."""
    if obj is Ellipsis:
        return "..."
    if obj is NoneType or obj is None:
        return "None"
    if isinstance(obj, (GenericAlias, Union)):
        return repr(obj)
    if isinstance(obj, type):
        module = getattr(obj, "__module__", "builtins")
        qualname = getattr(obj, "__qualname__", None) or obj.__name__
        if module == "builtins":
            return qualname
        return module + "." + qualname
    return repr(obj)


def _make_parameters(args):
    """The type variables in ``args`` in order of first appearance: an
    argument with ``__typing_subst__`` (a TypeVar) or the ``__parameters__``
    of another alias; a type contributes none (CPython _Py_make_parameters)."""
    parameters = []
    for argument in args:
        if isinstance(argument, type):
            continue
        if isinstance(argument, tuple):
            found = _make_parameters(argument)
        elif hasattr(argument, "__typing_subst__"):
            found = (argument,)
        else:
            found = getattr(argument, "__parameters__", ())
            if not isinstance(found, tuple):
                found = ()
        for parameter in found:
            if parameter not in parameters:
                parameters.append(parameter)
    return tuple(parameters)


class GenericAlias:
    """``list[int]``: a builtin generic type with its arguments."""

    def __init__(self, origin, args):
        if not isinstance(args, tuple):
            args = (args,)
        self.__origin__ = origin
        self.__args__ = args
        self.__parameters__ = _make_parameters(args)

    def __getitem__(self, items):
        """``list[T][int]``: substitute the type variables (CPython
        _Py_subs_parameters)."""
        parameters = self.__parameters__
        if not parameters:
            raise TypeError(repr(self) + " is not a generic class")
        if not isinstance(items, tuple):
            items = (items,)
        for parameter in parameters:
            prepare = getattr(parameter, "__typing_prepare_subst__", None)
            if prepare is not None:
                items = prepare(self, items)
        if len(items) != len(parameters):
            many = "many" if len(items) > len(parameters) else "few"
            raise TypeError("Too " + many + " arguments for " + repr(self) + "; actual "
                            + str(len(items)) + ", expected " + str(len(parameters)))
        substitution = {}
        for index in range(len(parameters)):
            substitution[parameters[index]] = items[index]
        arguments = []
        for argument in self.__args__:
            if isinstance(argument, type):
                arguments.append(argument)
                continue
            subst = getattr(argument, "__typing_subst__", None)
            if subst is not None:
                arguments.append(subst(substitution[argument]))
                continue
            inner = getattr(argument, "__parameters__", ())
            if isinstance(inner, tuple) and inner:
                arguments.append(argument[tuple(substitution[x] for x in inner)])
            else:
                arguments.append(argument)
        return GenericAlias(self.__origin__, tuple(arguments))

    def __repr__(self):
        if not self.__args__:
            return _type_repr(self.__origin__) + "[()]"
        parts = []
        for argument in self.__args__:
            parts.append(_type_repr(argument))
        return _type_repr(self.__origin__) + "[" + ", ".join(parts) + "]"

    def __eq__(self, other):
        if not isinstance(other, GenericAlias):
            return NotImplemented
        return self.__origin__ == other.__origin__ and self.__args__ == other.__args__

    def __hash__(self):
        return hash(self.__origin__) ^ hash(self.__args__)

    def __call__(self, *args, **kwargs):
        result = self.__origin__(*args, **kwargs)
        try:
            result.__orig_class__ = self
        except (AttributeError, TypeError):
            pass
        return result

    def __mro_entries__(self, bases):
        return (self.__origin__,)

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return getattr(self.__origin__, name)


def _union_member(value):
    """The member that ``Union[..., value]`` has; _typing_forms, which a
    program that names Union contains, puts typing's check here."""
    return NoneType if value is None else value


class Union:
    """``int | str``: the union of types (types.UnionType, typing.Union)."""

    def __init__(self, args):
        self.__args__ = args
        self.__parameters__ = _make_parameters(args)

    def __class_getitem__(cls, items):
        if items == ():
            raise TypeError("Cannot take a Union of no types.")
        if not isinstance(items, tuple):
            items = (items,)
        return _union_of(tuple(_union_member(item) for item in items))

    @property
    def __origin__(self):
        return Union

    def __getitem__(self, items):
        """``(int | T)[str]``: substitute the type variables."""
        alias = GenericAlias(tuple, self.__args__)
        if not self.__parameters__:
            raise TypeError(repr(self) + " is not a generic class")
        return _union_of(alias[items].__args__)

    def __repr__(self):
        parts = []
        for argument in self.__args__:
            parts.append(_type_repr(argument))
        return " | ".join(parts)

    def __eq__(self, other):
        if not isinstance(other, Union):
            return NotImplemented
        return frozenset(self.__args__) == frozenset(other.__args__)

    def __hash__(self):
        return hash(frozenset(self.__args__))

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __instancecheck__(self, obj):
        return isinstance(obj, self.__args__)

    def __subclasscheck__(self, cls):
        return issubclass(cls, self.__args__)


Union.__module__ = "typing"
UnionType = Union


def _union_operand(value):
    # An object of the _typing module has the class attribute _union_member.
    return (value is None or isinstance(value, (type, GenericAlias, Union))
            or getattr(type(value), "_union_member", False) is True)


def _union(left, right):
    """``left | right`` for types, None, generic aliases and unions."""
    if not _union_operand(left) or not _union_operand(right):
        return NotImplemented
    return _union_of((left, right))


def _union_of(operands):
    members = []
    for operand in operands:
        if isinstance(operand, Union):
            items = operand.__args__
        else:
            items = (NoneType if operand is None else operand,)
        for item in items:
            seen = False
            for member in members:
                if member is item or (type(member) is type(item) and member == item):
                    seen = True
            if not seen:
                members.append(item)
    if len(members) == 1:
        return members[0]
    return Union(tuple(members))


def _register_type_aliases():
    import sys as _sys
    if _sys.implementation.name != "pcc":
        return
    from pcc.extern import c_obj, c_void, extern
    register = extern("py_register_type_alias_constructors", (c_obj, c_obj, c_obj), c_void)
    register(GenericAlias, _union, Union)


_register_type_aliases()
