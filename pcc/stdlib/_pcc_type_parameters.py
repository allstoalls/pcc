"""Type parameters and ``type`` statements of source that _pcc_eval runs.

Bounds, constraints, defaults and the values of aliases are functions of the
annotation format, called when their attribute is first read.
"""

from _typing import Generic, _type_alias, _type_parameter


def parameter(kind, name, bound, constraints, default):
    """The object of ``T`` (kind 0), ``*T`` (1) or ``**T`` (2)."""
    if kind == 0:
        return _type_parameter(name, bound, constraints, default)
    from _typing_params import _list_parameter

    return _list_parameter("TypeVarTuple" if kind == 1 else "ParamSpec", name, default)


def alias(name, parameters, value, module):
    return _type_alias(value.__qualname__, value, parameters or (), module)


def generic(parameters):
    """The base ``Generic[...]`` of a class with ``parameters``."""
    found = []
    for item in parameters:
        if hasattr(type(item), "__iter__"):  # a TypeVarTuple, which gives Unpack[item]
            found.extend(item)
        else:
            found.append(item)
    return Generic[tuple(found)]
