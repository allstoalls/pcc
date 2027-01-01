"""Return statements of a function whose annotation names another type.

Python never compares a returned value with the annotation of the function
(https://docs.python.org/3.15/reference/compound_stmts.html#function-definitions).
Callers take a result by its annotation and look at the object itself where
that may be wrong, so the statement only has to give the object it has. It
passes through a name of no known type, and the code for the annotated type
is not used for it.
"""
from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python.py_ast import Assign, For, If, Name, Return, Try, While, With
from pcc.frontends.python.types import TYPE_DYN

RETURNED_OBJECT = "__pcc_returned_object"


def map_returns(body: tuple, change) -> tuple:
    """``body`` with each of its own return statements replaced by the
    statements of ``change(statement)``, not those of nested functions."""
    out = []
    for stmt in body:
        if isinstance(stmt, Return):
            out.extend(change(stmt))
        elif isinstance(stmt, (If, While, For)):
            out.append(replace(
                stmt, body=map_returns(stmt.body, change), else_body=map_returns(stmt.else_body, change)))
        elif isinstance(stmt, Try):
            handlers = []
            for handler in stmt.handlers:
                handlers.append(replace(handler, body=map_returns(handler.body, change)))
            out.append(replace(
                stmt, body=map_returns(stmt.body, change), handlers=tuple(handlers),
                else_body=map_returns(stmt.else_body, change),
                finally_body=map_returns(stmt.finally_body, change)))
        elif isinstance(stmt, With):
            out.append(replace(stmt, body=map_returns(stmt.body, change)))
        else:
            out.append(stmt)
    return tuple(out)


def return_object_as_it_is(stmt: Return) -> tuple:
    """The statements that return the value of ``stmt`` whatever it is."""
    name = Name(span=stmt.span, ty=TYPE_DYN, ident=RETURNED_OBJECT)
    return (Assign(span=stmt.span, targets=(name,), value=stmt.value), replace(stmt, value=name))
