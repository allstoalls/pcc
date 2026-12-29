"""Which functions of a source file are generator functions."""
from __future__ import annotations

from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value
from pcc.frontends.python.py_ast import Call, ClassDef, FuncDef, Name


def funcdef_has_source_yield(fd: FuncDef) -> bool:
    """True when ``fd`` contains a source ``yield`` / ``yield from``.

    Effect analysis gives ``may_park`` callables the generator ABI too, but in
    Python only a real generator function returns its generator; a parking
    function without a source yield is an ordinary call.
    """
    stack = []
    for stmt in fd.body:
        stack.append(stmt)
    while stack:
        node = stack.pop()
        if node is None:
            continue
        if isinstance(node, FuncDef) or isinstance(node, ClassDef):
            continue
        if (
            isinstance(node, Call)
            and isinstance(node.func, Name)
            and node.func.ident
            in ("_yield", "_yield_from", "__yield__", "__yield_from__")
        ):
            return True
        for slot in _py_ast_field_names(node):
            if slot == "span":
                continue
            value = _py_ast_field_value(node, slot)
            if isinstance(value, tuple):
                for item in value:
                    stack.append(item)
            else:
                stack.append(value)
    return False
