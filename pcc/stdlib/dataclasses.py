"""Small pcc-native subset of :mod:`dataclasses`.

The compiler recognizes ``@dataclass`` for pcc's own frozen AST classes at
compile time. This module exists for runtime imports in self-hosted binaries and
for lightweight stdlib tests; it deliberately avoids importing CPython's
``dataclasses`` module so pcc1 can start without libpython.
"""
from __future__ import annotations

from pcc.extern import c_int64, c_obj, c_str, extern

_frozen_instance_error_class = extern("py_frozen_instance_error_class", (), c_obj)
_freeze_fields = extern("py_class_freeze_fields", (c_obj, c_str), c_int64)

try:
    # The class the runtime raises for a store to a frozen dataclass.
    FrozenInstanceError = _frozen_instance_error_class()
    _HAS_RUNTIME = True
except NotImplementedError:
    # CPython runs this file as the source-level reference, without a runtime.
    FrozenInstanceError = type("FrozenInstanceError", (AttributeError,), {})
    _HAS_RUNTIME = False


def _freeze(cls, names):
    """Refuse stores and deletes of the fields ``names`` on instances of cls."""
    if _HAS_RUNTIME:
        _freeze_fields(cls, " " + "".join([name + " " for name in names]))
        return

    def __setattr__(self, name, value):
        if type(self) is cls or name in names:
            raise FrozenInstanceError("cannot assign to field " + repr(name))
        super(cls, self).__setattr__(name, value)

    def __delattr__(self, name):
        if type(self) is cls or name in names:
            raise FrozenInstanceError("cannot delete field " + repr(name))
        super(cls, self).__delattr__(name)

    cls.__setattr__ = __setattr__
    cls.__delattr__ = __delattr__


class _MissingType:
    pass


MISSING = _MissingType()

# dataclass() and field() have parameters named ``repr``.
_text_of = repr


class _KW_ONLY_TYPE:
    pass


# ``_: KW_ONLY`` makes the fields declared after it keyword only.
KW_ONLY = _KW_ONLY_TYPE()


class InitVar:
    """The annotation of an argument that only ``__post_init__`` receives."""

    __slots__ = ("type",)

    def __init__(self, type):
        self.type = type

    def __repr__(self):
        name = self.type.__name__ if isinstance(self.type, type) else repr(self.type)
        return "dataclasses.InitVar[" + name + "]"

    def __class_getitem__(cls, type):
        return InitVar(type)


class _FieldSpec:
    def __init__(
        self,
        default=MISSING,
        default_factory=MISSING,
        init=True,
        repr=True,
        compare=True,
        kw_only=False,
    ):
        self.default = default
        self.default_factory = default_factory
        self.init = init
        self.repr = repr
        self.compare = compare
        self.kw_only = kw_only


class _Field:
    def __init__(
        self,
        name,
        default=MISSING,
        default_factory=MISSING,
        init=True,
        repr=True,
        compare=True,
        kw_only=False,
    ):
        self.name = name
        self.default = default
        self.default_factory = default_factory
        self.init = init
        self.repr = repr
        self.compare = compare
        self.kw_only = kw_only
        self._init_var = False
        self._class_var = False
        self._has_default = default is not MISSING


def field(
    default=MISSING,
    default_factory=MISSING,
    init=True,
    repr=True,
    compare=True,
    kw_only=False,
):
    return _FieldSpec(default, default_factory, init, repr, compare, kw_only)


class _DataclassFactory:
    def __init__(
        self,
        init=True,
        repr=True,
        eq=True,
        frozen=False,
        kw_only=False,
        slots=False,
        order=False,
        unsafe_hash=False,
    ):
        self.init = init
        self.repr = repr
        self.eq = eq
        self.frozen = frozen
        self.kw_only = kw_only
        self.slots = slots
        self.order = order
        self.unsafe_hash = unsafe_hash

    def __call__(self, cls):
        return dataclass(
            cls,
            init=self.init,
            repr=self.repr,
            eq=self.eq,
            frozen=self.frozen,
            kw_only=self.kw_only,
            slots=self.slots,
            order=self.order,
            unsafe_hash=self.unsafe_hash,
        )


def _class_fields(cls, class_kw_only):
    annotations = getattr(cls, "__annotations__", {})
    out = {}
    for name in annotations:
        annotation = annotations[name]
        if annotation is KW_ONLY:
            class_kw_only = True
            continue
        default = getattr(cls, name, MISSING)
        default_factory = MISSING
        init = True
        repr_flag = True
        compare = True
        kw_only = class_kw_only
        if isinstance(default, _FieldSpec):
            spec = default
            default = spec.default
            default_factory = spec.default_factory
            init = spec.init
            repr_flag = spec.repr
            compare = spec.compare
            kw_only = spec.kw_only or class_kw_only
            if default is not MISSING:
                setattr(cls, name, default)
        out[name] = _Field(
            name,
            default,
            default_factory,
            init,
            repr_flag,
            compare,
            kw_only,
        )
        out[name]._init_var = annotation is InitVar or isinstance(annotation, InitVar)
    return out


def dataclass(
    cls=None,
    init=True,
    repr=True,
    eq=True,
    frozen=False,
    kw_only=False,
    slots=False,
    order=False,
    unsafe_hash=False,
):
    if cls is None:
        return _DataclassFactory(
            init=init,
            repr=repr,
            eq=eq,
            frozen=frozen,
            kw_only=kw_only,
            slots=slots,
            order=order,
            unsafe_hash=unsafe_hash,
        )

    field_map = _class_fields(cls, kw_only)
    setattr(cls, "__dataclass_fields__", field_map)
    field_items = list(field_map.values())

    if init:
        def __init__(self, *args, **kwargs):
            arg_index = 0
            init_values = []
            accepted = [item.name for item in field_items if item.init]
            for name in kwargs:
                if name not in accepted:
                    raise TypeError(
                        type(self).__qualname__ + ".__init__() got an unexpected keyword argument "
                        + _text_of(name)
                    )
            for item in field_items:
                if not item.init:
                    continue
                if arg_index < len(args):
                    value = args[arg_index]
                    arg_index += 1
                elif item.name in kwargs:
                    value = kwargs[item.name]
                elif item.default_factory is not MISSING:
                    value = item.default_factory()
                elif item.default is not MISSING:
                    value = item.default
                else:
                    raise TypeError("missing required dataclass field: " + item.name)
                if item._init_var:
                    init_values.append(value)
                elif frozen:
                    object.__setattr__(self, item.name, value)
                else:
                    setattr(self, item.name, value)
            if hasattr(self, "__post_init__"):
                self.__post_init__(*init_values)

        setattr(cls, "__init__", __init__)

    if repr:
        def __repr__(self):
            parts = []
            for item in field_items:
                if item.repr and not item._init_var:
                    parts.append(item.name + "=" + _text_of(getattr(self, item.name)))
            return type(self).__qualname__ + "(" + ", ".join(parts) + ")"

        setattr(cls, "__repr__", __repr__)

    if eq:
        def __eq__(self, other):
            if type(self) is not type(other):
                return False
            for item in field_items:
                if item.compare and not item._init_var and getattr(self, item.name) != getattr(other, item.name):
                    return False
            return True

        setattr(cls, "__eq__", __eq__)

    if unsafe_hash or frozen:
        def __hash__(self):
            values = []
            for item in field_items:
                if item.compare and not item._init_var:
                    values.append(getattr(self, item.name))
            return hash(tuple(values))

        setattr(cls, "__hash__", __hash__)

    if frozen:
        _freeze(cls, [item.name for item in field_items if not item._init_var])

    return cls


class _CompiledField:
    """A field, or an InitVar or ClassVar, of a compiled dataclass.

    It has no ``type``, ``default``, ``default_factory`` or ``metadata``:
    reading one raises AttributeError instead of answering wrongly.
    """

    def __init__(self, name, flags):
        self.name = name
        self.init = "i" not in flags
        self.repr = "r" not in flags
        self.compare = "c" not in flags
        self.hash = True if "H" in flags else False if "h" in flags else None
        self.kw_only = "k" in flags
        self._init_var = "v" in flags
        self._class_var = "x" in flags
        self._has_default = "d" in flags


# The text a compiled class publishes -> its fields.
_COMPILED_FIELDS = {}


def _declared_of(cls):
    """What a dataclass declares, InitVars and ClassVars too; None for another class."""
    spec = getattr(cls, "__pcc_dataclass_fields__", None)
    if spec is not None:
        found = _COMPILED_FIELDS.get(spec)
        if found is None:
            made = []
            for item in spec.split(",") if spec else ():
                name, _colon, flags = item.partition(":")
                made.append(_CompiledField(name, flags))
            found = tuple(made)
            _COMPILED_FIELDS[spec] = found
        return found
    raw = getattr(cls, "__dataclass_fields__", None)
    return None if raw is None else tuple(raw.values())


def _fields_of(cls):
    """The fields of a dataclass, or None for another class."""
    declared = _declared_of(cls)
    if declared is None:
        return None
    return tuple([item for item in declared if not item._init_var and not item._class_var])


def fields(class_or_instance):
    cls = class_or_instance if isinstance(class_or_instance, type) else type(class_or_instance)
    found = _fields_of(cls)
    if found is None:
        raise TypeError("must be called with a dataclass type or instance")
    return found


def is_dataclass(obj):
    cls = obj if isinstance(obj, type) else type(obj)
    return _fields_of(cls) is not None


_ATOMIC_TYPES = (type(None), bool, int, float, str, complex, bytes, type)


def _convert(obj, factory, as_tuple):
    """``obj`` with the dataclass instances inside it converted by ``factory``."""
    if isinstance(obj, _ATOMIC_TYPES):
        return obj
    found = _fields_of(type(obj))
    if found is not None:
        values = [_convert(getattr(obj, item.name), factory, as_tuple) for item in found]
        if as_tuple:
            return factory(values)
        return factory([(item.name, value) for item, value in zip(found, values)])
    if isinstance(obj, tuple) and hasattr(obj, "_fields"):
        return type(obj)(*[_convert(item, factory, as_tuple) for item in obj])
    if isinstance(obj, (list, tuple)):
        return type(obj)([_convert(item, factory, as_tuple) for item in obj])
    if isinstance(obj, dict):
        pairs = [
            (_convert(key, factory, as_tuple), _convert(value, factory, as_tuple))
            for key, value in obj.items()
        ]
        if hasattr(type(obj), "default_factory"):
            result = type(obj)(obj.default_factory)
            for key, value in pairs:
                result[key] = value
            return result
        return type(obj)(pairs)
    import copy

    return copy.deepcopy(obj)


def _instance_fields(obj, name):
    if isinstance(obj, type) or _fields_of(type(obj)) is None:
        raise TypeError(name + "() should be called on dataclass instances")


def asdict(obj, *, dict_factory=dict):
    _instance_fields(obj, "asdict")
    return _convert(obj, dict_factory, False)


def astuple(obj, *, tuple_factory=tuple):
    _instance_fields(obj, "astuple")
    return _convert(obj, tuple_factory, True)


def replace(obj, /, **changes):
    if isinstance(obj, type) or _declared_of(type(obj)) is None:
        raise TypeError("replace() should be called on dataclass instances")
    for item in _declared_of(type(obj)):
        if item._class_var:
            continue
        if not item.init:
            if item.name in changes:
                raise TypeError(
                    "field " + item.name + " is declared with init=False, "
                    "it cannot be specified with replace()"
                )
            continue
        if item.name not in changes:
            if item._init_var and not item._has_default:
                raise TypeError("InitVar " + repr(item.name) + " must be specified with replace()")
            changes[item.name] = getattr(obj, item.name)
    return obj.__class__(**changes)


def make_dataclass(cls_name: str, fields, **kwargs):
    annotations = {}
    namespace = {"__annotations__": annotations}
    for item in fields:
        name = item[0]
        annotations[name] = item[1]
        if len(item) > 2:
            namespace[name] = item[2]
    cls = type(cls_name, (), namespace)
    return dataclass(
        cls,
        init=kwargs.get("init", True),
        repr=kwargs.get("repr", True),
        eq=kwargs.get("eq", True),
        frozen=kwargs.get("frozen", False),
        kw_only=kwargs.get("kw_only", False),
        slots=kwargs.get("slots", False),
        order=kwargs.get("order", False),
        unsafe_hash=kwargs.get("unsafe_hash", False),
    )
