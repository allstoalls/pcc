"""pcc.stdlib.types — small runtime subset.

The real CPython ``types`` module exposes many interpreter implementation
classes.  pcc self-host only needs a tiny, runtime-friendly subset: enough for
feature tests, SimpleNamespace-style records, and code that imports names such
as ModuleType / FunctionType without doing CPython-specific introspection.
"""
from __future__ import annotations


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


class ModuleType:
    def __init__(self, name: str, doc=None) -> None:
        self.__name__ = name
        self.__doc__ = doc
        self.__package__ = ""
        self.__loader__ = None
        self.__spec__ = None

    def __repr__(self) -> str:
        return "<module '" + self.__name__ + "'>"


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
CodeType = object
FrameType = object
TracebackType = object
CellType = object
NoneType = type(None)
NotImplementedType = type(NotImplemented)
EllipsisType = type(Ellipsis)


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


class Union:
    """``int | str``: the union of types (types.UnionType)."""

    def __init__(self, args):
        self.__args__ = args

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


UnionType = Union


def _union_operand(value):
    return value is None or isinstance(value, (type, GenericAlias, Union))


def _union(left, right):
    """``left | right`` for types, None, generic aliases and unions."""
    if not _union_operand(left) or not _union_operand(right):
        return NotImplemented
    members = []
    for operand in (left, right):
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
