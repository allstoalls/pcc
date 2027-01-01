"""typing's special forms, aliases and helpers as run-time values.

pcc resolves the names of ``typing`` at compile time where they annotate.
A program that evaluates one (``Handler = Callable[[int], str]``, a class
annotation that something reads, ``get_args(Mode)``) imports the object from
here (pcc/frontends/python/typing_values.py). A program contains only the
modules it needs, so what fewer programs use has its own: _typing (Generic,
Protocol, TypeVar), _typing_params (ParamSpec and TypeVarTuple),
_typing_aliases (the classes of collections.abc), _typing_collections,
_typing_dicts, _typing_protocols and _typing_hints (get_type_hints, which
evaluates text).

As in CPython 3.15, ``Optional[X]`` and ``Union[X, Y]`` make the ``X | Y`` of
the types module, and every other form makes a _GenericAlias.
"""

import sys

import _pcc_type_alias
from _pcc_type_alias import GenericAlias, Union
from _typing import (
    ForwardRef, Generic, NoDefault, Protocol, TypeAliasType, TypeVar, _BaseGenericAlias, _GenericAlias, _NotIterable,
    _module_of_caller, _special_form, _type_check, _type_convert, _type_repr, _union,
)

Text = str
AnyStr = TypeVar("AnyStr", bytes, str)
_ONE_TYPE = "Parameters to generic types must be types."


def _union_member(value):
    return _type_check(value, "Union[arg, ...]: each arg must be a type.")


_pcc_type_alias._union_member = _union_member


class _AnyMeta(type):
    def __instancecheck__(self, obj):
        if self is Any:
            raise TypeError("typing.Any cannot be used with isinstance()")
        return type.__instancecheck__(self, obj)

    def __repr__(self):
        if self is Any:
            return "typing.Any"
        return "<class '" + self.__module__ + "." + self.__qualname__ + "'>"


class Any(metaclass=_AnyMeta):
    """Special type indicating an unconstrained type."""

    def __new__(cls, *args, **kwargs):
        if cls is Any:
            raise TypeError("Any cannot be instantiated")
        return super().__new__(cls)


Any.__module__ = "typing"


def _no_arguments(form, parameters):
    raise TypeError(repr(form) + " is not subscriptable")


def _one_type(form, parameters):
    return _GenericAlias(form, (_type_check(parameters, repr(form) + " accepts only single type."),))


def _one_type_or_form(form, parameters):
    item = _type_check(parameters, repr(form) + " accepts only single type.", allow_special_forms=True)
    return _GenericAlias(form, (item,))


def _one_key_type(form, parameters):
    return _GenericAlias(form, (_type_check(parameters, form._name + " accepts only a single type."),))


def _optional(form, parameters):
    arg = _type_check(parameters, repr(form) + " requires a single type.")
    return Union[arg, type(None)]


NoReturn = _special_form("NoReturn", _no_arguments)
Never = _special_form("Never", _no_arguments)
Self = _special_form("Self", _no_arguments)
LiteralString = _special_form("LiteralString", _no_arguments)
TypeAlias = _special_form("TypeAlias", _no_arguments)
ClassVar = _special_form("ClassVar", _one_type_or_form)
Final = _special_form("Final", _one_type_or_form)
Required = _special_form("Required", _one_key_type)
NotRequired = _special_form("NotRequired", _one_key_type)
ReadOnly = _special_form("ReadOnly", _one_key_type)
TypeGuard = _special_form("TypeGuard", _one_type)
TypeIs = _special_form("TypeIs", _one_type)
TypeForm = _special_form("TypeForm", _one_type)
Optional = _special_form("Optional", _optional)
for _form in (NoReturn, Never, Self, LiteralString, TypeAlias):
    _form._plain = 1
for _form in (ClassVar, Final):
    _form._plain = 2


class _LiteralGenericAlias(_GenericAlias, _root=True):
    def _typed_values(self):
        return frozenset((value, type(value)) for value in self.__args__)

    def __eq__(self, other):
        if not isinstance(other, _LiteralGenericAlias):
            return NotImplemented
        return self._typed_values() == other._typed_values()

    def __hash__(self):
        return hash(self._typed_values())


def _literal(form, parameters):
    if not isinstance(parameters, tuple):
        parameters = (parameters,)
    values = []
    for parameter in parameters:
        if isinstance(parameter, _LiteralGenericAlias):
            values.extend(parameter.__args__)
        else:
            values.append(parameter)
    unique = []
    for value in values:
        seen = False
        for other in unique:
            if type(other) is type(value) and other == value:
                seen = True
        if not seen:
            unique.append(value)
    return _LiteralGenericAlias(form, tuple(unique))


Literal = _special_form("Literal", _literal)


class _AnnotatedAlias(_NotIterable, _GenericAlias, _root=True):
    """``Annotated[t, ...]``: ``t`` with metadata."""

    def __init__(self, origin, metadata):
        if isinstance(origin, _AnnotatedAlias):
            metadata = origin.__metadata__ + metadata
            origin = origin.__origin__
        super().__init__(origin, (origin,), name="Annotated")
        self.__metadata__ = metadata

    def copy_with(self, args):
        return _AnnotatedAlias(args[0], self.__metadata__)

    def __repr__(self):
        parts = [_type_repr(self.__origin__)]
        for value in self.__metadata__:
            parts.append(repr(value))
        return "typing.Annotated[" + ", ".join(parts) + "]"

    def __eq__(self, other):
        if not isinstance(other, _AnnotatedAlias):
            return NotImplemented
        return self.__origin__ == other.__origin__ and self.__metadata__ == other.__metadata__

    def __hash__(self):
        return hash((self.__origin__, self.__metadata__))

    def __mro_entries__(self, bases):
        return (self.__origin__,)


def _annotated(form, parameters):
    if not isinstance(parameters, tuple) or len(parameters) < 2:
        raise TypeError("Annotated[...] should be used with at least two arguments (a type and an annotation).")
    origin = _type_check(parameters[0], "Annotated[t, ...]: t must be a type.", allow_special_forms=True)
    return _AnnotatedAlias(origin, tuple(parameters[1:]))


Annotated = _special_form("Annotated", _annotated)


def _is_param_expr(arg):
    """Whether ``arg`` stands for the whole argument list of a Callable."""
    return arg is ... or isinstance(arg, (tuple, list)) or getattr(type(arg), "_is_param_expr", False)


class _SpecialGenericAlias(_NotIterable, _BaseGenericAlias, _root=True):
    """A bare alias of a builtin or collections.abc class: ``List``."""

    def __init__(self, origin, nparams, *, inst=True, name=None, defaults=()):
        self._inst = inst
        self._name = name or origin.__name__
        self.__origin__ = origin
        self.__args__ = ()
        self.__parameters__ = ()
        self._nparams = nparams
        self._defaults = defaults

    def __getitem__(self, params):
        if not isinstance(params, tuple):
            params = (params,)
        params = tuple(_type_check(p, _ONE_TYPE) for p in params)
        missing = self._nparams - len(params)
        if self._defaults and 0 < missing <= len(self._defaults):
            params = params + self._defaults[len(self._defaults) - missing:]
        if len(params) != self._nparams:
            if not self._nparams:
                raise TypeError(repr(self) + " is not a generic class")
            expected = str(self._nparams)
            if self._defaults:
                expected = "at least " + str(self._nparams - len(self._defaults))
            many = "many" if len(params) > self._nparams else "few"
            raise TypeError("Too " + many + " arguments for " + repr(self) + "; actual "
                            + str(len(params)) + ", expected " + expected)
        return self.copy_with(params)

    def __repr__(self):
        return "typing." + self._name

    def __eq__(self, other):
        return self is other

    def __hash__(self):
        return hash(self._name)

    def __subclasscheck__(self, cls):
        if isinstance(cls, _SpecialGenericAlias):
            return issubclass(cls.__origin__, self.__origin__)
        if not isinstance(cls, _BaseGenericAlias):
            return issubclass(cls, self.__origin__)
        raise TypeError("Subscripted generics cannot be used with class and instance checks")


class _TupleType(_SpecialGenericAlias, _root=True):
    def __getitem__(self, params):
        if not isinstance(params, tuple):
            params = (params,)
        if len(params) >= 2 and params[-1] is ...:
            message = "Tuple[t, ...]: t must be a type."
            return self.copy_with(tuple(_type_check(p, message) for p in params[:-1]) + (...,))
        message = "Tuple[t0, t1, ...]: each t must be a type."
        return self.copy_with(tuple(_type_check(p, message) for p in params))


_alias = _SpecialGenericAlias
Tuple = _TupleType(tuple, -1, inst=False, name="Tuple")
List = _alias(list, 1, inst=False, name="List")
Set = _alias(set, 1, inst=False, name="Set")
FrozenSet = _alias(frozenset, 1, inst=False, name="FrozenSet")
Dict = _alias(dict, 2, inst=False, name="Dict")
Type = _alias(type, 1, inst=False, name="Type")


def get_origin(tp):
    """The unsubscripted version of a type, or None."""
    if isinstance(tp, _AnnotatedAlias):
        return Annotated
    if isinstance(tp, (_BaseGenericAlias, GenericAlias)) or getattr(type(tp), "_is_param_expr", False):
        return getattr(tp, "__origin__", None)
    if tp is Generic:
        return Generic
    if isinstance(tp, Union):
        return Union
    return None


def get_args(tp):
    """The type arguments with all substitutions performed."""
    if isinstance(tp, _AnnotatedAlias):
        return (tp.__origin__,) + tp.__metadata__
    if isinstance(tp, _SpecialGenericAlias):
        return ()
    if isinstance(tp, (_GenericAlias, GenericAlias)):
        args = tp.__args__
        if getattr(type(tp), "_flat", False) and not (len(args) == 2 and _is_param_expr(args[0])):
            return (list(args[:-1]), args[-1])
        return args
    if isinstance(tp, Union):
        return tp.__args__
    return ()


class NewType:
    """``NewType(name, tp)``: a callable that returns its argument."""

    _union_member = True

    def __init__(self, name, tp):
        self.__qualname__ = name
        self.__name__ = name.rpartition(".")[-1]
        self.__supertype__ = tp
        self.__module__ = _module_of_caller() or "typing"

    def __call__(self, x):
        return x

    def __mro_entries__(self, bases):
        superclass_name = self.__name__

        class Dummy:
            def __init_subclass__(cls):
                subclass_name = cls.__name__
                raise TypeError("Cannot subclass an instance of NewType. Perhaps you were looking for: `"
                                + subclass_name + " = NewType(" + repr(subclass_name) + ", "
                                + superclass_name + ")`")

        return (Dummy,)

    def __repr__(self):
        return self.__module__ + "." + self.__qualname__

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)


def _new_type(module, name, tp):
    """``NewType(name, tp)`` called in ``module``."""
    result = NewType(name, tp)
    result.__module__ = module
    return result


def cast(typ, val):
    return val


def assert_type(val, typ):
    return val


def reveal_type(obj):
    print("Runtime type is '" + type(obj).__name__ + "'", file=sys.stderr)
    return obj


_ASSERT_NEVER_REPR_MAX_LENGTH = 100


def assert_never(arg):
    value = repr(arg)
    if len(value) > _ASSERT_NEVER_REPR_MAX_LENGTH:
        value = value[:_ASSERT_NEVER_REPR_MAX_LENGTH] + "..."
    raise AssertionError("Expected code to be unreachable, but got: " + value)


def _mark(value, name):
    try:
        setattr(value, name, True)
    except (AttributeError, TypeError):
        pass
    return value


def final(f):
    return _mark(f, "__final__")


def override(method):
    return _mark(method, "__override__")


def no_type_check(arg):
    return _mark(arg, "__no_type_check__")


def dataclass_transform(*, eq_default=True, order_default=False, kw_only_default=False,
                        frozen_default=False, field_specifiers=(), **kwargs):
    def decorator(cls_or_fn):
        cls_or_fn.__dataclass_transform__ = {
            "eq_default": eq_default,
            "order_default": order_default,
            "kw_only_default": kw_only_default,
            "frozen_default": frozen_default,
            "field_specifiers": field_specifiers,
            "kwargs": kwargs,
        }
        return cls_or_fn
    return decorator


def _overload_dummy(*args, **kwds):
    raise NotImplementedError(
        "You should not call an overloaded function. A series of @overload-decorated functions outside a stub "
        "module should always be followed by an implementation that is not @overload-ed.")


# {module: {qualname: {firstlineno: func}}}
_overload_registry = {}


def overload(func):
    """Decorator for overloaded functions and methods. The compiler applies it
    only in a module that names get_overloads or clear_overloads."""
    # classmethod and staticmethod
    f = getattr(func, "__func__", func)
    try:
        module = _overload_registry.setdefault(f.__module__, {})
        module.setdefault(f.__qualname__, {})[f.__code__.co_firstlineno] = func
    except AttributeError:
        # Not a normal function; ignore.
        pass
    return _overload_dummy


def get_overloads(func):
    """Return all defined overloads for *func* as a sequence."""
    # classmethod and staticmethod
    f = getattr(func, "__func__", func)
    return list(_overload_registry.get(f.__module__, {}).get(f.__qualname__, {}).values())


def clear_overloads():
    """Clear all overloads in the registry."""
    _overload_registry.clear()


def disjoint_base(cls):
    """Mark a class as one that no other disjoint base can be combined with."""
    cls.__disjoint_base__ = True
    return cls


for _class in (_LiteralGenericAlias, _AnnotatedAlias, _SpecialGenericAlias, _TupleType, NewType):
    _class.__module__ = "typing"
