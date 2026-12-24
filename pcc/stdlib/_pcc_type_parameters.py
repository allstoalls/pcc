"""Type parameters and ``type`` statements of source that _pcc_eval runs.

Bounds, constraints, defaults and the values of aliases are functions of the
annotation format, called without one when their attribute is first read.
"""

from _typing import Generic, _type_alias, _type_parameter


def parameter(kind, name, bound, constraints, default):
    """The object of ``T`` (kind 0), ``*T`` (1) or ``**T`` (2)."""
    if kind == 0:
        result = _type_parameter(name, bound, constraints, default)
    else:
        from _typing_params import _later_parameter

        result = _later_parameter(kind == 1, name, default)
    functions = {"bound": bound, "constraints": constraints, "default": default}
    for part in functions:
        if functions[part] is not None:
            result._evaluators[part] = functions[part]
    return result


def alias(name, parameters, value, module):
    result = _type_alias(name, value, parameters or (), module)
    result.__qualname__ = value.__qualname__
    result._evaluator = value
    return result


def generic(parameters):
    """The base ``Generic[...]`` of a class with ``parameters``."""
    found = []
    for item in parameters:
        if hasattr(type(item), "__iter__"):  # a TypeVarTuple, which gives Unpack[item]
            found.extend(item)
        else:
            found.append(item)
    return Generic[tuple(found)]
