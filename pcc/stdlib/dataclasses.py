""":mod:`dataclasses` for compiled programs.

The compiler expands ``@dataclass`` on a class statement: class_gen writes the
methods and publishes the fields as a text (``__pcc_dataclass_fields__``),
which :func:`fields` turns into Field objects. A class that ``dataclass()``
gets as a value, make_dataclass() included, is processed here at run time.

The run-time half, Field and the public functions are adapted from CPython
3.15's Lib/dataclasses.py (Python Software Foundation license, see
tokenize.LICENSE.txt); methods are closures where CPython evaluates source.
"""
from __future__ import annotations

import sys
from types import GenericAlias, MappingProxyType

from pcc.extern import c_int64, c_obj, c_str, extern

__all__ = [
    "dataclass", "field", "Field", "FrozenInstanceError", "InitVar", "KW_ONLY", "MISSING",
    "fields", "asdict", "astuple", "make_dataclass", "replace", "is_dataclass",
]

_frozen_instance_error_class = extern("py_frozen_instance_error_class", (), c_obj)
_freeze_fields = extern("py_class_freeze_fields", (c_obj, c_str), c_int64)
_with_signature = extern("py_func_with_signature", (c_obj, c_obj, c_str), c_obj)
_own_member = extern("pcc_class_own_member", (c_obj, c_str), c_int64)
_linked_module = extern("py_linked_module_import", (c_str,), c_obj)

try:
    # The class the runtime raises for a store to a frozen dataclass.
    FrozenInstanceError = _frozen_instance_error_class()
    _HAS_RUNTIME = True
except NotImplementedError:
    # CPython runs this file as the source-level reference, without a runtime.
    FrozenInstanceError = type("FrozenInstanceError", (AttributeError,), {})
    _HAS_RUNTIME = False

# dataclass() and field() have parameters with these names.
_type_of = type


MISSING = sentinel("MISSING")

_HAS_DEFAULT_FACTORY = sentinel("_HAS_DEFAULT_FACTORY", repr="<factory>")

# ``_: KW_ONLY`` makes the fields declared after it keyword only.
KW_ONLY = sentinel("KW_ONLY")

_EMPTY_METADATA = frozendict()


class _FIELD_BASE:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


_FIELD = _FIELD_BASE("_FIELD")
_FIELD_CLASSVAR = _FIELD_BASE("_FIELD_CLASSVAR")
_FIELD_INITVAR = _FIELD_BASE("_FIELD_INITVAR")

# Marks a field that make_dataclass() got without a type.
_ANY_MARKER = object()


class InitVar:
    """The annotation of an argument that only ``__post_init__`` receives."""

    __slots__ = ("type",)

    def __init__(self, type):
        self.type = type

    def __repr__(self):
        name = self.type.__name__ if isinstance(self.type, _type_of) else repr(self.type)
        return "dataclasses.InitVar[" + name + "]"

    def __class_getitem__(cls, type):
        return InitVar(type)


class Field:
    """What a dataclass knows of one field.

    ``type`` of a compiled class's field is missing when the module that
    defines the class was compiled without its annotations, or when they name
    something undefined and the program does not have annotationlib.
    """

    __slots__ = (
        "name", "type", "default", "default_factory", "repr", "hash", "init", "compare",
        "metadata", "kw_only", "doc", "_field_type",
    )

    def __init__(self, default, default_factory, init, repr, hash, compare, metadata, kw_only, doc):
        self.name = None
        self.type = None
        self.default = default
        self.default_factory = default_factory
        self.init = init
        self.repr = repr
        self.hash = hash
        self.compare = compare
        self.metadata = _EMPTY_METADATA if metadata is None else MappingProxyType(metadata)
        self.kw_only = kw_only
        self.doc = doc
        self._field_type = None

    def __repr__(self):
        return (
            f"Field(name={self.name!r},type={self.type!r},default={self.default!r},"
            f"default_factory={self.default_factory!r},init={self.init!r},repr={self.repr!r},"
            f"hash={self.hash!r},compare={self.compare!r},metadata={self.metadata!r},"
            f"kw_only={self.kw_only!r},doc={self.doc!r},_field_type={self._field_type})"
        )

    def __set_name__(self, owner, name):
        # The default replaces this object in the class; a descriptor among
        # them wants its name too.
        func = getattr(type(self.default), "__set_name__", None)
        if func:
            func(self.default, owner, name)

    __class_getitem__ = classmethod(GenericAlias)


class _DataclassParams:
    __slots__ = (
        "init", "repr", "eq", "order", "unsafe_hash", "frozen", "match_args", "kw_only", "slots", "weakref_slot",
    )

    def __init__(self, init, repr, eq, order, unsafe_hash, frozen, match_args, kw_only, slots, weakref_slot):
        self.init = init
        self.repr = repr
        self.eq = eq
        self.order = order
        self.unsafe_hash = unsafe_hash
        self.frozen = frozen
        self.match_args = match_args
        self.kw_only = kw_only
        self.slots = slots
        self.weakref_slot = weakref_slot

    def __repr__(self):
        return (
            f"_DataclassParams(init={self.init!r},repr={self.repr!r},eq={self.eq!r},order={self.order!r},"
            f"unsafe_hash={self.unsafe_hash!r},frozen={self.frozen!r},match_args={self.match_args!r},"
            f"kw_only={self.kw_only!r},slots={self.slots!r},weakref_slot={self.weakref_slot!r})"
        )


def field(*, default=MISSING, default_factory=MISSING, init=True, repr=True, hash=None, compare=True,
          metadata=None, kw_only=MISSING, doc=None):
    """Return an object to identify dataclass fields."""
    if default is not MISSING and default_factory is not MISSING:
        raise ValueError("cannot specify both default and default_factory")
    return Field(default, default_factory, init, repr, hash, compare, metadata, kw_only, doc)


# The fields that a dataclass declares, InitVars and ClassVars too, by name.
# A class that inherits them from a dataclass has the same dict.
_DECLARED = {}


def _compiled_field(owner, name, flags):
    """The Field behind ``name:flags`` (the compiler's dataclass_field_flags)."""
    default = default_factory = MISSING
    if "f" in flags:
        default_factory = getattr(owner, "__pcc_dataclass_factory_" + name + "__")
    elif "p" in flags:
        # A slot has the name in the class.
        default = getattr(owner, "__pcc_dataclass_default_" + name + "__")
    elif "d" in flags or "x" in flags:
        default = getattr(owner, name, MISSING)
    hash_option = True if "H" in flags else False if "h" in flags else None
    if "q" in flags:
        hash_option = getattr(owner, "__pcc_dataclass_hash_" + name + "__")
    made = Field(
        default, default_factory, "i" not in flags, "r" not in flags,
        hash_option, "c" not in flags,
        getattr(owner, "__pcc_dataclass_metadata_" + name + "__") if "m" in flags else None,
        "k" in flags,
        getattr(owner, "__pcc_dataclass_doc_" + name + "__") if "o" in flags else None,
    )
    made.name = name
    made._field_type = _FIELD_INITVAR if "v" in flags else _FIELD_CLASSVAR if "x" in flags else _FIELD
    del made.type
    for cls in owner.__mro__:
        if cls is object:
            break
        try:
            annotations = _annotations_of(cls)
        except (AttributeError, NotImplementedError, NameError):
            continue
        if name in annotations:
            made.type = annotations[name]
            break
    return made


def _annotations_of(cls):
    """The annotations of the class; as in CPython, what names something
    undefined is a ForwardRef."""
    try:
        return cls.__annotations__
    except NameError:
        library = _linked_module("annotationlib") if _HAS_RUNTIME else None
        if library is None:
            raise
        return library.get_annotations(cls, format=library.Format.FORWARDREF)


def _declared_of(cls):
    """The fields that a dataclass declares by name; None for another class."""
    found = _DECLARED.get(cls)
    if found is not None:
        return found
    if (getattr(cls, "__pcc_dataclass_fields__", None) is None
            and getattr(cls, "__dataclass_fields__", None) is None):
        return None
    for owner in cls.__mro__:
        if _owns(owner, "__dataclass_fields__"):
            found = owner.__dataclass_fields__
            break
        if _owns(owner, "__pcc_dataclass_fields__"):
            spec = owner.__pcc_dataclass_fields__
            found = {}
            for item in spec.split(",") if spec else ():
                name, _colon, flags = item.partition(":")
                found[name] = _compiled_field(owner, name, flags)
            _DECLARED[owner] = found
            type.__setattr__(owner, "__dataclass_fields__", found)
            _mark_generated_repr(owner)
            break
    if found is not None:
        _DECLARED[cls] = found
    return found


def _owns(cls, name):
    """Whether the namespace of the class has the name. The compiler's own
    entries count, which the class's __dict__ does not show."""
    return bool(_own_member(cls, name)) if _HAS_RUNTIME else name in cls.__dict__


def _params_of(cls):
    """The parameters of ``@dataclass`` for the class; None for another class."""
    for owner in cls.__mro__:
        if _owns(owner, "__dataclass_params__"):
            return owner.__dataclass_params__
        if _owns(owner, "__pcc_dataclass_fields__"):
            chosen = _chosen_params(owner)
            made = _DataclassParams(*[name in chosen for name in _DataclassParams.__slots__])
            type.__setattr__(owner, "__dataclass_params__", made)
            return made
    return None


def _chosen_params(owner):
    # The compiler writes the text only when it is not the default.
    if _own_member(owner, "__pcc_dataclass_params__"):
        return owner.__pcc_dataclass_params__.split(",")
    return ("init", "repr", "eq", "match_args")


def _mark_generated_repr(owner):
    """Give a generated ``__repr__`` the ``__wrapped__`` that reprlib's
    recursive_repr sets in CPython; pprint knows a generated one by it."""
    chosen = _chosen_params(owner)
    if "repr" in chosen and "own_repr" not in chosen:
        _set_wrapped(owner.__dict__["__repr__"])


def _set_wrapped(function):
    def generated(self):
        return function(self)

    generated.__name__ = "__repr__"
    generated.__qualname__ = "__create_fn__.<locals>.__repr__"
    function.__wrapped__ = generated


def _is_kind(annotation, name, kind):
    """Whether ``annotation``, or the text of one, names ``kind``."""
    if isinstance(annotation, str):
        head = annotation.split("[")[0].strip()
        return head.split(".")[-1].strip() == name
    return annotation is kind or type(annotation) is kind


def _is_classvar(annotation):
    if isinstance(annotation, str):
        return _is_kind(annotation, "ClassVar", None)
    typing = sys.modules.get("typing")
    if typing is None:
        # A compiled program has the parts of typing that it uses, not the module.
        return (_type_of(annotation).__module__ in ("typing", "_typing")
                and repr(annotation).split("[")[0] == "typing.ClassVar")
    return annotation is typing.ClassVar or typing.get_origin(annotation) is typing.ClassVar


def _get_field(cls, name, annotation, default_kw_only):
    # A Field in the class body, or the default value.
    default = getattr(cls, name, MISSING)
    if isinstance(default, Field):
        found = default
    else:
        if _type_of(default).__name__ == "member_descriptor":
            # A slot of the class, not a default.
            default = MISSING
        found = field(default=default)
    found.name = name
    found.type = annotation
    found._field_type = _FIELD
    if _is_classvar(annotation):
        found._field_type = _FIELD_CLASSVAR
    elif _is_kind(annotation, "InitVar", InitVar):
        found._field_type = _FIELD_INITVAR
    if found._field_type is not _FIELD and found.default_factory is not MISSING:
        raise TypeError(f"field {found.name} cannot have a default factory")
    if found._field_type is not _FIELD_CLASSVAR:
        if found.kw_only is MISSING:
            found.kw_only = default_kw_only
    elif found.kw_only is not MISSING:
        raise TypeError(f"field {found.name} is a ClassVar but specifies kw_only")
    if found._field_type is _FIELD and found.default.__class__.__hash__ is None:
        raise ValueError(
            f"mutable default {_type_of(found.default)} for field {found.name} is not allowed: use default_factory"
        )
    return found


def _set_qualname(cls, function, name):
    function.__name__ = name
    function.__qualname__ = cls.__qualname__ + "." + name
    function.__module__ = cls.__module__
    return function


def _set_new_attribute(cls, name, function):
    """Store a generated method unless the class body defines ``name``."""
    if name in cls.__dict__:
        return True
    setattr(cls, name, _set_qualname(cls, function, name))
    return False


def _init_annotate_function(cls, names):
    """What evaluates the annotations of a constructor made here. A base
    can be compiled without its annotations when nothing reads them."""

    def __annotate__(format, /):
        if format not in (1, 3, 4):  # annotationlib.Format's VALUE, FORWARDREF and STRING
            raise NotImplementedError(format)
        library = _linked_module("annotationlib") if _HAS_RUNTIME and format != 1 else None
        if library is None and format != 1:
            raise NotImplementedError(format)
        found = {}
        for base in reversed(cls.__mro__):
            if library is None:
                found.update(getattr(base, "__annotations__", None) or {})
            else:
                found.update(library.get_annotations(base, format=format))
        result = {name: found[name] for name in names if name in found}
        result["return"] = "None" if format == 4 else None
        return result

    __annotate__.__qualname__ = cls.__qualname__ + ".__init__.__annotate__"
    return __annotate__


def _init_function(cls, declared, frozen, has_post_init):
    """``__init__`` of the fields and InitVars ``declared``."""
    seen_default = None
    for item in declared:
        if item.init and not item.kw_only:
            if not (item.default is MISSING and item.default_factory is MISSING):
                seen_default = item
            elif seen_default is not None:
                raise TypeError(
                    f"non-default argument {item.name!r} follows default argument {seen_default.name!r}")
    accepted = [item for item in declared if item.init and not item.kw_only]
    accepted += [item for item in declared if item.init and item.kw_only]
    store = object.__setattr__ if frozen else setattr
    positions = {item.name: index for index, item in enumerate(accepted)}

    def __init__(self, *values):
        init_values = []
        for item in declared:
            if item.init:
                value = values[positions[item.name]]
                if value is _HAS_DEFAULT_FACTORY:
                    value = item.default_factory()
                if item._field_type is _FIELD_INITVAR:
                    init_values.append(value)
                    continue
            elif item._field_type is _FIELD_INITVAR:
                init_values.append(item.default)
                continue
            elif item.default_factory is not MISSING:
                value = item.default_factory()
            else:
                # The class has the default, if there is one.
                continue
            store(self, item.name, value)
        if has_post_init:
            self.__post_init__(*init_values)

    # The binder's description of the parameters: kind 0 is positional and 2
    # keyword only. A marker stands for the value that a factory makes.
    names = ["self"]
    kinds = [0]
    has_defaults = [False]
    defaults = [None]
    for item in accepted:
        names.append(item.name)
        kinds.append(2 if item.kw_only else 0)
        if item.default_factory is not MISSING:
            has_defaults.append(True)
            defaults.append(_HAS_DEFAULT_FACTORY)
        elif item.default is not MISSING:
            has_defaults.append(True)
            defaults.append(item.default)
        else:
            has_defaults.append(False)
            defaults.append(None)
    if _HAS_RUNTIME:
        made = _with_signature(__init__, (
            "__pcc_func_signature_v1__", tuple(names), tuple(kinds), tuple(has_defaults), tuple(defaults),
        ), "__init__")
    else:
        made = _reference_init(__init__, accepted)
    made.__annotate__ = _init_annotate_function(cls, [item.name for item in accepted])
    return made


def _reference_init(run, accepted):
    """The binder's part for CPython: no message is compared there."""

    def __init__(self, *args, **kwargs):
        values = list(args)
        for item in accepted[len(args):]:
            if item.name in kwargs:
                values.append(kwargs.pop(item.name))
            elif item.default_factory is not MISSING:
                values.append(item.default_factory())
            elif item.default is not MISSING:
                values.append(item.default)
            else:
                raise TypeError(f"__init__() missing 1 required argument: {item.name!r}")
        if kwargs or len(values) != len(accepted):
            raise TypeError("__init__() got unexpected arguments")
        run(self, *values)

    return __init__


def _values_of(items):
    names = [item.name for item in items]

    def values(self):
        return tuple([getattr(self, name) for name in names])

    return values


def _repr_function(items):
    names = [item.name for item in items if item.repr]
    running = set()

    def __repr__(self):
        from _thread import get_ident

        key = id(self), get_ident()
        if key in running:
            return "..."
        running.add(key)
        try:
            parts = [name + "=" + repr(getattr(self, name)) for name in names]
        finally:
            running.discard(key)
        return self.__class__.__qualname__ + "(" + ", ".join(parts) + ")"

    _set_wrapped(__repr__)
    return __repr__


def _eq_function(items):
    names = [item.name for item in items if item.compare]

    def __eq__(self, other):
        if self is other:
            return True
        if other.__class__ is self.__class__:
            for name in names:
                if not getattr(self, name) == getattr(other, name):
                    return False
            return True
        return NotImplemented

    return __eq__


def _order_functions(items):
    values = _values_of([item for item in items if item.compare])

    def __lt__(self, other):
        return values(self) < values(other) if other.__class__ is self.__class__ else NotImplemented

    def __le__(self, other):
        return values(self) <= values(other) if other.__class__ is self.__class__ else NotImplemented

    def __gt__(self, other):
        return values(self) > values(other) if other.__class__ is self.__class__ else NotImplemented

    def __ge__(self, other):
        return values(self) >= values(other) if other.__class__ is self.__class__ else NotImplemented

    return (("__lt__", __lt__), ("__le__", __le__), ("__gt__", __gt__), ("__ge__", __ge__))


def _hash_function(items):
    values = _values_of([item for item in items if (item.compare if item.hash is None else item.hash)])

    def __hash__(self):
        return hash(values(self))

    return __hash__


def _freeze(cls, names):
    """Refuse stores and deletes of the fields ``names`` on instances of cls."""
    for name in ("__setattr__", "__delattr__"):
        if name in cls.__dict__:
            raise TypeError(f"Cannot overwrite attribute {name} in class {cls.__name__}")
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


def _annotation_text(annotation):
    """inspect.formatannotation(annotation)"""
    if isinstance(annotation, str):
        return repr(annotation)
    if getattr(annotation, "__module__", None) == "typing":
        return _without_typing(repr(annotation))
    if isinstance(annotation, type) and not isinstance(annotation, GenericAlias):
        if annotation.__module__ == "builtins":
            return annotation.__qualname__
        return annotation.__module__ + "." + annotation.__qualname__
    return repr(annotation)


def _without_typing(text):
    """The text without ``typing.`` at the start of its dotted names."""
    parts = text.split("typing.")
    result = parts[0]
    for part in parts[1:]:
        before = result[-1:]
        result += "typing." + part if before.isalnum() or before in ("_", ".") and before else part
    return result


def _type_text(cls, item):
    """A field's annotation as inspect.signature() shows it, or None. That of
    a base compiled without its annotations is the compiler's text."""
    try:
        return _annotation_text(item.type)
    except AttributeError:
        pass
    for owner in cls.__mro__:
        if _owns(owner, "__pcc_dataclass_types__"):
            for line in owner.__pcc_dataclass_types__.removeprefix("!").split("\n"):
                name, _tab, text = line.partition("\t")
                if name == item.name:
                    return None if text == "?" else text.replace("\x01", owner.__module__ + ".")
    return None


def _signature_text(cls, declared):
    """``(x: int, y: int = 2)`` as inspect.signature() shows ``__init__``, or
    None when an annotation is not known."""
    parts = []
    starred = False
    for keyword_only in (False, True):
        for item in declared:
            if not item.init or bool(item.kw_only) is not keyword_only:
                continue
            if keyword_only and not starred:
                parts.append("*")
                starred = True
            annotation = _type_text(cls, item)
            if annotation is None:
                return None
            text = item.name + ": " + annotation
            if item.default_factory is not MISSING:
                text += " = <factory>"
            elif item.default is not MISSING:
                text += " = " + repr(item.default)
            parts.append(text)
    return "(" + ", ".join(parts) + ")"


def _process_class(cls, init, repr, eq, order, unsafe_hash, frozen, match_args, kw_only, slots, weakref_slot):
    declared = {}
    any_frozen_base = False
    all_frozen_bases = None
    setattr(cls, "__dataclass_params__", _DataclassParams(
        init, repr, eq, order, unsafe_hash, frozen, match_args, kw_only, slots, weakref_slot))
    for base in cls.__mro__[-1:0:-1]:
        if base is object:
            continue
        base_fields = _declared_of(base)
        if base_fields is None:
            continue
        for item in base_fields.values():
            declared[item.name] = item
        params = getattr(base, "__dataclass_params__", None)
        if params is not None:
            if all_frozen_bases is None:
                all_frozen_bases = True
            all_frozen_bases = all_frozen_bases and params.frozen
            any_frozen_base = any_frozen_base or params.frozen

    # The class's own annotations; a compiled class whose module holds none
    # raises NotImplementedError here.
    annotations = _annotations_of(cls)
    own = []
    seen_kw_only = False
    for name in annotations:
        annotation = annotations[name]
        if _is_kind(annotation, "KW_ONLY", KW_ONLY):
            if seen_kw_only:
                raise TypeError(f"{name!r} is KW_ONLY, but KW_ONLY has already been specified")
            seen_kw_only = True
            kw_only = True
        else:
            own.append(_get_field(cls, name, annotation, kw_only))
    for item in own:
        declared[item.name] = item
        if isinstance(getattr(cls, item.name, None), Field):
            if item.default is MISSING:
                delattr(cls, item.name)
            else:
                setattr(cls, item.name, item.default)
    for name, value in list(cls.__dict__.items()):
        if isinstance(value, Field) and name not in annotations:
            raise TypeError(f"{name!r} is a field but has no type annotation")

    if any_frozen_base and not frozen:
        raise TypeError("cannot inherit non-frozen dataclass from a frozen one")
    if all_frozen_bases is False and frozen:
        raise TypeError("cannot inherit frozen dataclass from a non-frozen one")

    setattr(cls, "__dataclass_fields__", declared)
    class_hash = cls.__dict__.get("__hash__", MISSING)
    has_explicit_hash = not (
        class_hash is MISSING or (class_hash is None and "__eq__" in cls.__dict__))
    if order and not eq:
        raise ValueError("eq must be true if order is true")

    arguments = [item for item in declared.values() if item._field_type is not _FIELD_CLASSVAR]
    items = [item for item in declared.values() if item._field_type is _FIELD]
    if init:
        made = _init_function(cls, arguments, frozen, hasattr(cls, "__post_init__"))
        _set_new_attribute(cls, "__init__", made)
    if "__replace__" not in cls.__dict__:
        cls.__replace__ = _replace
    if repr:
        _set_new_attribute(cls, "__repr__", _repr_function(items))
    if eq:
        _set_new_attribute(cls, "__eq__", _eq_function(items))
    if order:
        for name, function in _order_functions(items):
            if _set_new_attribute(cls, name, function):
                raise TypeError(
                    f"Cannot overwrite attribute {name} in class {cls.__name__}. "
                    "Consider using functools.total_ordering")
    if frozen:
        _freeze(cls, [item.name for item in items])

    if unsafe_hash:
        if has_explicit_hash:
            raise TypeError(f"Cannot overwrite attribute __hash__ in class {cls.__name__}")
        cls.__hash__ = _set_qualname(cls, _hash_function(items), "__hash__")
    elif eq and not has_explicit_hash:
        cls.__hash__ = _set_qualname(cls, _hash_function(items), "__hash__") if frozen else None

    if not getattr(cls, "__doc__"):
        signature = _signature_text(cls, arguments)
        cls.__doc__ = None if signature is None else cls.__name__ + signature
    if match_args and "__match_args__" not in cls.__dict__:
        cls.__match_args__ = tuple([item.name for item in arguments if item.init and not item.kw_only])
    if weakref_slot and not slots:
        raise TypeError("weakref_slot is True but slots is False")
    if slots:
        cls = _add_slots(cls, frozen, weakref_slot, items)
    from abc import update_abstractmethods

    update_abstractmethods(cls)
    return cls


def _dataclass_getstate(self):
    return [getattr(self, item.name) for item in fields(self)]


def _dataclass_setstate(self, state):
    for item, value in zip(fields(self), state):
        object.__setattr__(self, item.name, value)


def _add_slots(cls, frozen, weakref_slot, items):
    """The class again, with ``__slots__``: only a new class can have them."""
    if "__slots__" in cls.__dict__:
        raise TypeError(f"{cls.__name__} already specifies __slots__")
    inherited = set()
    for base in cls.__mro__[1:-1]:
        named = base.__dict__.get("__slots__", ())
        inherited.update((named,) if isinstance(named, str) else named)
    names = [item.name for item in items]
    slots = {}
    documented = False
    for item in items:
        if item.name not in inherited:
            slots[item.name] = item.doc
            documented = documented or item.doc is not None
    if weakref_slot and "__weakref__" not in inherited:
        slots["__weakref__"] = None
    namespace = dict(cls.__dict__)
    namespace["__slots__"] = slots if documented else tuple(slots)
    for name in names:
        namespace.pop(name, None)
    namespace.pop("__dict__", None)
    namespace.pop("__weakref__", None)
    if frozen:
        # _freeze made these for the first class; the new one gets its own.
        namespace.pop("__setattr__", None)
        namespace.pop("__delattr__", None)
    made = type(cls)(cls.__name__, cls.__bases__, namespace)
    made.__qualname__ = cls.__qualname__
    if frozen:
        if "__getstate__" not in namespace:
            made.__getstate__ = _dataclass_getstate
        if "__setstate__" not in namespace:
            made.__setstate__ = _dataclass_setstate
        _freeze_fields(made, " " + "".join([name + " " for name in names]))
    return made


def dataclass(cls=None, /, *, init=True, repr=True, eq=True, order=False, unsafe_hash=False, frozen=False,
              match_args=True, kw_only=False, slots=False, weakref_slot=False):
    """Add dunder methods based on the fields defined in the class."""

    def wrap(cls):
        return _process_class(
            cls, init, repr, eq, order, unsafe_hash, frozen, match_args, kw_only, slots, weakref_slot)

    return wrap if cls is None else wrap(cls)


def fields(class_or_instance):
    """The fields of a dataclass or of an instance of one, as a tuple."""
    cls = class_or_instance if isinstance(class_or_instance, type) else type(class_or_instance)
    declared = _declared_of(cls)
    if declared is None:
        raise TypeError("must be called with a dataclass type or instance") from None
    return tuple([item for item in declared.values() if item._field_type is _FIELD])


def _is_dataclass_instance(obj):
    return not isinstance(obj, type) and _declared_of(type(obj)) is not None


def is_dataclass(obj):
    """Whether ``obj`` is a dataclass or an instance of one."""
    return _declared_of(obj if isinstance(obj, type) else type(obj)) is not None


_ATOMIC_TYPES = frozenset({
    type(None), bool, int, float, str, complex, bytes, type(Ellipsis), type(NotImplemented),
    type(len), type(is_dataclass), type, range, property,
})


def _convert(obj, factory, as_tuple):
    """``obj`` with the dataclass instances inside it converted by ``factory``."""
    obj_type = type(obj)
    if obj_type in _ATOMIC_TYPES:
        return obj
    if _declared_of(obj_type) is not None:
        items = fields(obj)
        values = [_convert(getattr(obj, item.name), factory, as_tuple) for item in items]
        if as_tuple:
            return factory(values)
        return factory([(item.name, value) for item, value in zip(items, values)])
    if isinstance(obj, tuple) and hasattr(obj, "_fields"):
        return obj_type(*[_convert(item, factory, as_tuple) for item in obj])
    if isinstance(obj, (list, tuple)):
        return obj_type([_convert(item, factory, as_tuple) for item in obj])
    if isinstance(obj, (dict, frozendict)):
        pairs = [
            (_convert(key, factory, as_tuple), _convert(value, factory, as_tuple))
            for key, value in obj.items()
        ]
        if hasattr(obj_type, "default_factory"):
            result = obj_type(obj.default_factory)
            for key, value in pairs:
                result[key] = value
            return result
        return obj_type(pairs)
    from copy import deepcopy

    return deepcopy(obj)


def asdict(obj, *, dict_factory=dict):
    """The fields of a dataclass instance as a dict, recursively."""
    if not _is_dataclass_instance(obj):
        raise TypeError("asdict() should be called on dataclass instances")
    return _convert(obj, dict_factory, False)


def astuple(obj, *, tuple_factory=tuple):
    """The field values of a dataclass instance as a tuple, recursively."""
    if not _is_dataclass_instance(obj):
        raise TypeError("astuple() should be called on dataclass instances")
    return _convert(obj, tuple_factory, True)


def _replace(self, /, **changes):
    for item in _declared_of(type(self)).values():
        if item._field_type is _FIELD_CLASSVAR:
            continue
        if not item.init:
            if item.name in changes:
                raise TypeError(
                    f"field {item.name} is declared with init=False, it cannot be specified with replace()")
            continue
        if item.name not in changes:
            if item._field_type is _FIELD_INITVAR and item.default is MISSING:
                raise TypeError(f"InitVar {item.name!r} must be specified with replace()")
            changes[item.name] = getattr(self, item.name)
    return self.__class__(**changes)


def replace(obj, /, **changes):
    """A new object like ``obj`` with new values for the fields ``changes`` names."""
    if not _is_dataclass_instance(obj):
        raise TypeError("replace() should be called on dataclass instances")
    return _replace(obj, **changes)


def make_dataclass(cls_name, fields, *, bases=(), namespace=None, init=True, repr=True, eq=True, order=False,
                   unsafe_hash=False, frozen=False, match_args=True, kw_only=False, slots=False,
                   weakref_slot=False, module=None, decorator=dataclass):
    """A new dataclass ``cls_name``; each of ``fields`` is a name, or a tuple
    of a name, a type and, if any, a default or field()."""
    from keyword import iskeyword

    annotations = {}
    defaults = {}
    for item in fields:
        if isinstance(item, str):
            name = item
            annotation = _ANY_MARKER
        elif len(item) == 2:
            name, annotation = item
        elif len(item) == 3:
            name, annotation, default = item
            defaults[name] = default
        else:
            raise TypeError(f"Invalid field: {item!r}")
        if not isinstance(name, str) or not name.isidentifier():
            raise TypeError(f"Field names must be valid identifiers: {name!r}")
        if iskeyword(name):
            raise TypeError(f"Field names must not be keywords: {name!r}")
        if name in annotations:
            raise TypeError(f"Field name duplicated: {name!r}")
        if annotation is _ANY_MARKER:
            typing = sys.modules.get("typing")
            annotation = "typing.Any" if typing is None else typing.Any
        annotations[name] = annotation

    from types import new_class

    def fill(body):
        body.update(namespace or {})
        body.update(defaults)
        body["__annotations__"] = annotations

    cls = new_class(cls_name, bases, {}, fill)
    if module is None:
        module = sys._getframe(1).f_globals.get("__name__", "__main__")
    cls.__module__ = module
    return decorator(
        cls, init=init, repr=repr, eq=eq, order=order, unsafe_hash=unsafe_hash, frozen=frozen,
        match_args=match_args, kw_only=kw_only, slots=slots, weakref_slot=weakref_slot,
    )
