"""typing.NamedTuple as a function. Class statements use collections'
factory (pcc.frontends.python.namedtuple_classes)."""

import collections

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
    return _functional_named_tuple("typing", typename, fields)
