"""How a ``d.keys()``, ``d.values()`` or ``d.items()`` call is consumed.

Such a call on a value typed ``dict`` gives a live view, an object of a type
the frontend does not track. Type inference marks the calls whose view no
program code can see: the iterable of a loop, whose lowering walks the dict
itself, and the argument of list(), tuple() and sorted(), which copy the
items at once. The marked call has a list type, so its consumer keeps the
element type and its indexed lowering.
"""

from dataclasses import replace

from pcc.frontends.python.py_ast import Attr, Call, DictType, Expr, ListType, TupleType

DICT_VIEW_KINDS = {"keys": 0, "values": 1, "items": 2}  # py_dict_view.py's

# The name of a marked iterable's list type: the call gives an iterator.
DICT_VIEW_ITERATOR = "dict_view_iterator"

# Builtins that only iterate every argument, and those that copy the first.
ITERATING_BUILTINS = frozenset(("enumerate", "zip", "map", "filter"))
COPYING_BUILTINS = frozenset(("list", "tuple", "sorted"))


def dict_view_call(expr: Expr) -> bool:
    """Whether ``expr`` is a view call on a value typed ``dict``."""
    if not isinstance(expr, Call) or expr.args or expr.kwargs:
        return False
    func = expr.func
    return (isinstance(func, Attr) and func.name in DICT_VIEW_KINDS
            and isinstance(func.obj.ty, DictType))


def mark_dict_view(expr: Expr, type_name: str) -> Expr:
    """``expr``, given a list type called ``type_name`` if it is a view call."""
    if not dict_view_call(expr):
        return expr
    func = expr.func
    mapping = func.obj.ty
    if func.name == "keys":
        elem = mapping.key
    elif func.name == "values":
        elem = mapping.value
    else:
        elem = TupleType(name="tuple", elems=(mapping.key, mapping.value))
    return replace(expr, ty=ListType(name=type_name, elem=elem))


def is_dict_view_iterator(expr: Expr) -> bool:
    return isinstance(expr.ty, ListType) and expr.ty.name == DICT_VIEW_ITERATOR
