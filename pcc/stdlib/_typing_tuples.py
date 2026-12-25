"""typing.NamedTuple, as a function and as the base of a class statement in
running source. In compiled code class statements use collections' factory
(pcc.frontends.python.namedtuple_classes)."""

import collections

from _typing import Generic, _generic_class_getitem, _module_of_caller
from _typing_forms import _type_check


def _functional_named_tuple(module, typename, fields):
    """``NamedTuple(typename, fields)`` called in ``module``."""
    names = []
    types = {}
    for name, annotation in fields:
        names.append(name)
        types[name] = _type_check(annotation, "field " + str(name) + " annotation must be a type")
    result = collections.namedtuple(typename, names, module=module)
    result.__annotations__ = types
    result.__orig_bases__ = (NamedTuple,)
    return result


def NamedTuple(typename, fields, /):
    return _functional_named_tuple(_module_of_caller() or "typing", typename, fields)


def _checked(annotations):
    return {name: _type_check(value, "field " + name + " annotation must be a type")
            for name, value in annotations.items()}


class NamedTupleMeta(type):
    """What makes the class of ``class P(NamedTuple)`` in running source."""

    def __new__(cls, typename, bases, namespace):
        for base in bases:
            if base is not _NamedTuple and base is not Generic:
                raise TypeError("can only inherit from a NamedTuple type and Generic")
        generic = Generic in bases
        bases = (tuple, Generic) if generic else (tuple,)
        names = dict(namespace)
        types = names.get("__annotations__")
        if types is None:
            import annotationlib

            annotate = annotationlib.get_annotate_from_class_namespace(names)
            types = {}
            if annotate is not None:
                types = annotationlib.call_annotate_function(annotate, annotationlib.Format.FORWARDREF)

                def checked_annotate(format):
                    found = annotationlib.call_annotate_function(annotate, format)
                    return found if format == annotationlib.Format.STRING else _checked(found)

                names["__annotate_func__"] = checked_annotate
            _checked(types)
            result = collections._namedtuple_class(typename, bases, names, fields=tuple(types))
        else:
            result = collections._namedtuple_class(typename, bases, names, fields=tuple(types))
            result.__annotations__ = _checked(types)
        if generic:
            result.__class_getitem__ = classmethod(_generic_class_getitem)
        return result


_NamedTuple = type.__new__(NamedTupleMeta, "NamedTuple", (), {})


def _mro_entries(bases):
    return (_NamedTuple,)


NamedTuple.__mro_entries__ = _mro_entries
