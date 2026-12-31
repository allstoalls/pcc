"""``list[int]`` and ``int | str``: types.GenericAlias and typing.Union.

CPython writes both classes in C. The runtime imports this module when a
program first evaluates one of them, and a source that does links it.
"""
from __future__ import annotations

from pcc.extern import c_obj, c_void, extern

_NoneType = type(None)


def _type_repr(obj):
    """CPython's _Py_typing_type_repr for one generic or union argument."""
    if obj is Ellipsis:
        return "..."
    if obj is _NoneType or obj is None:
        return "None"
    if isinstance(obj, (GenericAlias, Union)):
        return repr(obj)
    if isinstance(obj, list):
        return "[" + ", ".join([_type_repr(item) for item in obj]) + "]"
    if hasattr(obj, "__origin__") and hasattr(obj, "__args__"):
        return repr(obj)
    qualname = getattr(obj, "__qualname__", None)
    module = getattr(obj, "__module__", None)
    if qualname is None or module is None:
        return repr(obj)
    if module == "builtins":
        return str(qualname)
    return str(module) + "." + str(qualname)


def _fixed_origin(origin):
    # These immutable builtin classes cannot acquire a substitution hook.
    # Query subclasses and user-supplied origins on every use.
    return (origin is list or origin is tuple or origin is dict or origin is set
            or origin is frozenset or origin is type)


def _make_parameters(args):
    """The type variables in ``args`` in order of first appearance: an
    argument with ``__typing_subst__`` (a TypeVar) or the ``__parameters__``
    of another alias; a type contributes none (CPython _Py_make_parameters)."""
    # Type variables are identified by identity. Neither equality nor hashing
    # is part of their substitution protocol.
    parameters = {}
    for argument in args:
        if isinstance(argument, type):
            continue
        # An exact alias delegates this hook to its origin. Ask the current
        # origin directly, while preserving overrides on alias subclasses.
        exact = type(argument) is GenericAlias
        target = argument.__origin__ if exact else argument
        if isinstance(argument, tuple):
            found = _make_parameters(argument)
        elif not (exact and _fixed_origin(target)) and hasattr(target, "__typing_subst__"):
            found = (argument,)
        else:
            found = getattr(argument, "__parameters__", ())
            if not isinstance(found, tuple):
                found = ()
        for parameter in found:
            parameters[id(parameter)] = parameter
    return tuple(parameters.values())


def _parameters(alias):
    """Discover parameters on the first successful read of this alias."""
    result = alias._parameters
    if result is None:
        result = _make_parameters(alias.__args__)
        alias._parameters = result
    return result


# What an alias does not read from its origin.
_OWN_ATTRIBUTES = (
    "__args__", "__bases__", "__class__", "__copy__", "__deepcopy__", "__mro_entries__", "__origin__",
    "__parameters__", "__reduce__", "__reduce_ex__", "__typing_unpacked_tuple_args__", "__unpacked__",
)


class GenericAlias:
    """Represent a PEP 585 generic type

E.g. for t = list[int], t.__origin__ is list and t.__args__ is (int,)."""

    __module__ = "types"
    # Keep the argument tuple and lazy parameter cache on the alias itself.
    # Its origin supplies other attributes, including the origin's __dict__.
    __slots__ = ("__origin__", "__args__", "_parameters", "__unpacked__", "__weakref__")
    __parameters__ = property(_parameters)

    def __init__(self, origin, args):
        if not isinstance(args, tuple):
            args = (args,)
        self.__origin__ = origin
        self.__args__ = args
        self._parameters = None
        self.__unpacked__ = False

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
            substitution[id(parameters[index])] = items[index]
        arguments = []
        for argument in self.__args__:
            if isinstance(argument, type):
                arguments.append(argument)
                continue
            exact = type(argument) is GenericAlias
            target = argument.__origin__ if exact else argument
            subst = None if exact and _fixed_origin(target) else getattr(target, "__typing_subst__", None)
            if subst is not None:
                arguments.append(subst(substitution[id(argument)]))
                continue
            inner = getattr(argument, "__parameters__", ())
            if type(inner) is tuple and len(inner) == 1:
                arguments.append(argument[(substitution[id(inner[0])],)])
            elif isinstance(inner, tuple) and inner:
                arguments.append(argument[tuple(substitution[id(x)] for x in inner)])
            else:
                arguments.append(argument)
        return GenericAlias(self.__origin__, tuple(arguments))

    def __iter__(self):
        unpacked = GenericAlias(self.__origin__, self.__args__)
        unpacked.__unpacked__ = True
        yield unpacked

    @property
    def __typing_unpacked_tuple_args__(self):
        if self.__unpacked__ and self.__origin__ is tuple:
            return self.__args__
        return None

    def __repr__(self):
        star = "*" if self.__unpacked__ else ""
        if not self.__args__:
            return star + _type_repr(self.__origin__) + "[()]"
        parts = []
        for argument in self.__args__:
            parts.append(_type_repr(argument))
        return star + _type_repr(self.__origin__) + "[" + ", ".join(parts) + "]"

    def __instancecheck__(self, obj):
        raise TypeError("isinstance() argument 2 cannot be a parameterized generic")

    def __subclasscheck__(self, cls):
        raise TypeError("issubclass() argument 2 cannot be a parameterized generic")

    def __reduce__(self):
        if self.__unpacked__:
            return next, (iter(GenericAlias(self.__origin__, self.__args__)),)
        return GenericAlias, (self.__origin__, self.__args__)

    def __eq__(self, other):
        if not isinstance(other, GenericAlias):
            return NotImplemented
        return (self.__origin__ == other.__origin__ and self.__args__ == other.__args__
                and self.__unpacked__ == other.__unpacked__)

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
        if name in _OWN_ATTRIBUTES:
            raise AttributeError("'types.GenericAlias' object has no attribute '" + name + "'")
        return getattr(self.__origin__, name)


def _union_member(value):
    """The member that ``Union[..., value]`` has; _typing_forms, which a
    program that names Union contains, puts typing's check here."""
    return _NoneType if value is None else value


class Union:
    """Represent a union type

E.g. for int | str"""

    __module__ = "typing"
    __parameters__ = property(_parameters)

    def __init__(self, args):
        self.__args__ = args
        self._parameters = None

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
        if not self.__parameters__:
            raise TypeError(repr(self) + " is not a generic class")
        alias = GenericAlias(tuple, self.__args__)
        alias._parameters = self.__parameters__
        return _union_of(alias[items].__args__)

    def __repr__(self):
        parts = []
        for argument in self.__args__:
            parts.append(_type_repr(argument))
        return " | ".join(parts)

    def __eq__(self, other):
        if not isinstance(other, Union):
            return NotImplemented
        if type(self) is Union and type(other) is Union:
            left = self.__args__
            if _ordinary_classes(left):
                right = other.__args__
                if _ordinary_classes(right):
                    for member in left:
                        if member not in right:
                            return False
                    for member in right:
                        if member not in left:
                            return False
                    return True
                return frozenset(left) == frozenset(right)
            return frozenset(left) == frozenset(other.__args__)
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


def _ordinary_classes(args):
    # Exact type has identity equality. A metaclass may supply both a
    # different equality and observable hashing. Bound the linear probes.
    if type(args) is not tuple or len(args) > 8:
        return False
    for item in args:
        if type(item) is not type:
            return False
    return True


def _union_operand(value):
    # An object of the _typing module has the class attribute _union_member.
    return (value is None or isinstance(value, (type, GenericAlias, Union))
            or getattr(type(value), "_union_member", False) is True)


def _union(left, right):
    """``left | right`` for types, None, generic aliases and unions."""
    if type(right) is type or right is None:
        value = _NoneType if right is None else right
        if type(left) is type or left is None:
            first = _NoneType if left is None else left
            if first is value:
                return first
            return Union((first, value))
        if type(left) is Union:
            args = left.__args__
            if type(args) is tuple and len(args) == 2:
                a, b = args
                if type(a) is type and type(b) is type and a is not b:
                    # Even a redundant operand makes a fresh union and args.
                    if value is a or value is b:
                        return Union((a, b))
                    return Union((a, b, value))
    if not _union_operand(left) or not _union_operand(right):
        return NotImplemented
    return _union_of((left, right))


def _union_of(operands):
    members = []
    for operand in operands:
        if isinstance(operand, Union):
            items = operand.__args__
        else:
            items = (_NoneType if operand is None else operand,)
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


_register = extern("py_register_type_alias_constructors", (c_obj, c_obj, c_obj), c_void)
_register(GenericAlias, _union, Union)
