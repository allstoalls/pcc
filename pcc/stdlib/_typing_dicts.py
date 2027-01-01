"""The classes that TypedDict makes: for a class statement of compiled code
the call of _typed_dict or the metaclass _typed_dict_class that
pcc/frontends/python/typeddict_classes.py writes, for one of running source
the metaclass _TypedDictMeta."""

from _typing import Generic, _GenericAlias, _module_of_caller, _type_check
from _typing_forms import NotRequired, ReadOnly, Required, _AnnotatedAlias


class _NoExtraItemsType:
    """The type of the NoExtraItems singleton."""

    def __repr__(self):
        return "NoExtraItems"


NoExtraItems = _NoExtraItemsType()


class _TypedDictMeta(type):
    def __new__(cls, name, bases, namespace, total=True, closed=None, extra_items=NoExtraItems):
        if bases == (dict,) or bases == (Generic, dict):
            # _typed_dict calls this with the finished namespace.
            return type.__new__(cls, name, bases, namespace)
        return _typed_dict_statement(name, bases, namespace, total, closed, extra_items)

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


_TOTALITY_MESSAGE = "TypedDict('Name', {f0: t0, f1: t1, ...}); each t must be a type"


def _typed_dict_statement(name, bases, namespace, total, closed, extra_items):
    """The class of a statement in running source, which ran its body in
    ``namespace``."""
    names = dict(namespace)
    types = names.pop("__annotations__", None)
    if types is None:
        own_annotations = names.get("__annotate__") or names.get("__annotate_func__")
        types = {}
        if own_annotations is not None:
            try:
                types = own_annotations(1)
            except Exception:
                # A name that is bound later. Most classes name none, and
                # then the program does without the module.
                import annotationlib

                types = annotationlib.call_annotate_function(own_annotations, annotationlib.Format.FORWARDREF)
    else:
        def own_annotations(format):
            return types
    for key in ("__annotate_func__", "__annotate__", "__classcell__", "__classdictcell__"):
        names.pop(key, None)
    keys = _qualified_keys({key: _type_check(value, _TOTALITY_MESSAGE, module=namespace["__module__"])
                            for key, value in types.items()})
    return _typed_dict(names.pop("__module__"), name, names.pop("__orig_bases__", bases), keys, own_annotations,
                       total, closed, extra_items, names)


def _qualified_keys(types):
    """Each key with its qualifiers, as _typed_dict takes them."""
    keys = []
    for key, annotation in types.items():
        qualifiers = _qualifiers(annotation)
        is_required = None
        if Required in qualifiers:
            is_required = True
        elif NotRequired in qualifiers:
            is_required = False
        keys.append((key, is_required, ReadOnly in qualifiers))
    return tuple(keys)


def _typed_dict(module, name, bases, keys, annotate, total=True, closed=None, extra_items=NoExtraItems, names=None):
    """The class of a TypedDict class statement. ``keys`` gives each key, its
    Required (True) or NotRequired (False) qualifier and whether it is
    ReadOnly; ``annotate(1)`` gives the annotations of these keys, and
    ``names`` holds what else the body made."""
    if closed is not None and extra_items is not NoExtraItems:
        raise TypeError("Cannot combine closed=" + repr(closed) + " and extra_items")
    parents = []
    real_bases = (dict,)
    for base in bases:
        if isinstance(base, _GenericAlias):
            base = base.__origin__
        if base is TypedDict:
            continue
        if isinstance(base, type) and issubclass(base, Generic):
            real_bases = (Generic, dict)
        if base is Generic:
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
                raise TypeError("Cannot override mutable key " + repr(key) + " with read-only key")
            readonly.add(key)
        else:
            mutable.add(key)
            readonly.discard(key)

    def annotations(format):
        merged = {}
        for base in parents:
            merged.update(base.__annotations__ if format == 1 else base.__annotate_func__(format))
        if annotate is not None:
            for key, value in annotate(format).items():
                merged[key] = value if format == 4 else _type_check(value, _TOTALITY_MESSAGE, module=module)
        return merged

    return _TypedDictMeta(name, real_bases, {
        **(names or {}),
        "__module__": module,
        "__annotate_func__": annotations,
        "__required_keys__": frozenset(required),
        "__optional_keys__": frozenset(optional),
        "__readonly_keys__": frozenset(readonly),
        "__mutable_keys__": frozenset(mutable),
        "__total__": total,
        "__closed__": closed,
        "__extra_items__": extra_items,
        "__orig_bases__": tuple(bases),
    })


def _typed_dict_class(name, bases, namespace, *, written, keys, **options):
    """The metaclass of a class statement in a scope or with a body that
    _typed_dict cannot serve. ``written`` holds its bases; the body ran in
    ``namespace``."""
    names = dict(namespace)
    annotate = names.pop("__annotate_func__", None)
    for key in ("__annotate__", "__classcell__", "__classdictcell__"):
        names.pop(key, None)
    return _typed_dict(names.pop("__module__"), name, written, keys, annotate, names=names, **options)


def _functional_typed_dict(module, typename, fields, *, total=True, closed=None, extra_items=NoExtraItems):
    """``TypedDict(typename, fields)`` called in ``module``."""
    return _typed_dict(module, typename, (TypedDict,), _qualified_keys(fields), lambda format: fields, total,
                       closed, extra_items)


class _TypedDictForm:
    """typing.TypedDict: a base of class statements and a function."""

    __name__ = "TypedDict"
    __qualname__ = "TypedDict"

    def __call__(self, typename, fields, /, *, total=True, closed=None, extra_items=NoExtraItems):
        return _functional_typed_dict(_module_of_caller() or "typing", typename, fields, total=total,
                                      closed=closed, extra_items=extra_items)

    def __mro_entries__(self, bases):
        return (_TypedDict,)

    def __repr__(self):
        return "<function TypedDict>"


TypedDict = _TypedDictForm()
_TypedDict = type.__new__(_TypedDictMeta, "TypedDict", (), {})


def is_typeddict(tp):
    return isinstance(tp, _TypedDictMeta)
