"""The classes that TypedDict makes (pcc/frontends/python/typeddict_classes.py)."""

from _typing import Generic, _GenericAlias, _type_check
from _typing_forms import NotRequired, ReadOnly, Required, _AnnotatedAlias


class _NoExtraItemsType:
    """The type of the NoExtraItems singleton."""

    def __repr__(self):
        return "NoExtraItems"


NoExtraItems = _NoExtraItemsType()


class _TypedDictMeta(type):
    def __call__(self, *args, **kwargs):
        return dict(*args, **kwargs)

    def __instancecheck__(self, obj):
        raise TypeError("TypedDict does not support instance and class checks")

    def __subclasscheck__(self, other):
        raise TypeError("TypedDict does not support instance and class checks")


def _qualifiers(annotation):
    """The ReadOnly, Required and NotRequired written around a type."""
    found = []
    while True:
        if isinstance(annotation, _AnnotatedAlias):
            annotation = annotation.__origin__
        elif isinstance(annotation, _GenericAlias) and annotation.__origin__ in (Required, NotRequired, ReadOnly):
            found.append(annotation.__origin__)
            annotation = annotation.__args__[0]
        else:
            return found


def _typed_dict(module, name, bases, keys, annotate, total=True):
    """The class of a TypedDict class statement. ``keys`` gives each key, its
    Required (True) or NotRequired (False) qualifier and whether it is
    ReadOnly; ``annotate(1)`` gives the annotations of these keys."""
    parents = []
    for base in bases:
        if isinstance(base, _GenericAlias):
            base = base.__origin__
        if base is TypedDict or base is Generic:
            continue
        if not isinstance(base, _TypedDictMeta):
            raise TypeError("cannot inherit from both a TypedDict type and a non-TypedDict base class")
        parents.append(base)
    required = set()
    optional = set()
    readonly = set()
    mutable = set()
    for base in parents:
        required = (required | base.__required_keys__) - base.__optional_keys__
        optional = (optional | base.__optional_keys__) - base.__required_keys__
        readonly = readonly | base.__readonly_keys__
        mutable = mutable | base.__mutable_keys__
    for key, is_required, is_readonly in keys:
        if total if is_required is None else is_required:
            required.add(key)
            optional.discard(key)
        else:
            optional.add(key)
            required.discard(key)
        if is_readonly:
            if key in mutable:
                raise TypeError("Cannot redefine mutable key " + repr(key) + " as read-only")
            readonly.add(key)
        else:
            mutable.add(key)
            readonly.discard(key)

    def annotations(format):
        merged = {}
        for base in parents:
            merged.update(base.__annotations__)
        if annotate is not None:
            message = "TypedDict('Name', {f0: t0, f1: t1, ...}); each t must be a type"
            for key, value in annotate(format).items():
                merged[key] = _type_check(value, message, True)
        return merged

    return _TypedDictMeta(name, (dict,), {
        "__module__": module,
        "__annotate_func__": annotations,
        "__required_keys__": frozenset(required),
        "__optional_keys__": frozenset(optional),
        "__readonly_keys__": frozenset(readonly),
        "__mutable_keys__": frozenset(mutable),
        "__total__": total,
        "__orig_bases__": tuple(bases),
    })


def _functional_typed_dict(module, typename, fields, *, total=True):
    """``TypedDict(typename, fields)`` called in ``module``."""
    keys = []
    for key, annotation in fields.items():
        qualifiers = _qualifiers(annotation)
        is_required = None
        if Required in qualifiers:
            is_required = True
        elif NotRequired in qualifiers:
            is_required = False
        keys.append((key, is_required, ReadOnly in qualifiers))
    return _typed_dict(module, typename, (TypedDict,), tuple(keys), lambda format: fields, total)


class _TypedDictForm:
    """typing.TypedDict: a base of class statements and a function."""

    __name__ = "TypedDict"
    __qualname__ = "TypedDict"

    def __call__(self, typename, fields, *, total=True):
        return _functional_typed_dict("typing", typename, fields, total=total)

    def __repr__(self):
        return "<function TypedDict>"


TypedDict = _TypedDictForm()


def is_typeddict(tp):
    return isinstance(tp, _TypedDictMeta)
