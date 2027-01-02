"""Which variables of a module hold a number at one time and something else at another.

The storage of a module variable is chosen once, for all code that reads it.
The first statement that assigned it used to choose: after ``limit = 1.5`` it
was a machine double, so ``limit = 3`` later, or in a function that declares
it global, stored 3.0, a bool kept one bit of ``flag = 5``, and an object of
another type raised TypeError. Such a variable has to hold objects.
"""

from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python.codegen.exact_int_lowering import _collect_local_binding_types
from pcc.frontends.python.py_ast import (
    Assign, AugAssign, BoolType, ClassDef, DynType, FloatType, For, FuncDef, Global, IntType, Name, With,
)


def _blocks(stmt):
    """The statement lists inside ``stmt``."""
    for field in ("body", "else_body", "finally_body"):
        inner = getattr(stmt, field, ())
        if inner:
            yield inner
    for handler in getattr(stmt, "handlers", ()):
        yield handler.body


def _own_statements(body):
    """The statements of a scope, in blocks too, and the definitions in it."""
    pending = [body]
    while pending:
        for stmt in pending.pop():
            yield stmt
            if not isinstance(stmt, (FuncDef, ClassDef)):
                pending.extend(_blocks(stmt))


def _stores(body, out) -> None:
    """The names that statements of a scope give a value, each with its type.
    What an import binds is as the other module has it, and import lowering
    chooses the storage for that."""
    for stmt in _own_statements(body):
        if isinstance(stmt, (Assign, AugAssign)):
            _collect_local_binding_types((stmt,), out)
        elif isinstance(stmt, For):
            _collect_local_binding_types((replace(stmt, body=(), else_body=()),), out)
        elif isinstance(stmt, With):
            for _context, target in stmt.items:
                if isinstance(target, Name):
                    out.append((target.ident, DynType(name="dyn")))


def _global_stores(body, out) -> None:
    """The stores to variables of the module in the functions and classes
    below ``body``."""
    pending = [body]
    while pending:
        for stmt in _own_statements(pending.pop()):
            if not isinstance(stmt, (FuncDef, ClassDef)):
                continue
            pending.append(stmt.body)
            names: set = set()
            for inner in _own_statements(stmt.body):
                if isinstance(inner, Global):
                    names.update(inner.names)
            if names:
                found: list = []
                _stores(stmt.body, found)
                out.extend([store for store in found if store[0] in names])


def mixed_module_variables(body) -> list:
    """These names, in the order of their first store."""
    stores: list = []
    _stores(body, stores)
    _global_stores(body, stores)
    first: dict = {}
    mixed: dict = {}
    for name, ty in stores:
        before = first.setdefault(name, ty)
        if (type(before) is not type(ty) or before.name != ty.name) and (
                isinstance(before, (FloatType, BoolType, IntType)) or isinstance(ty, (FloatType, BoolType, IntType))):
            mixed[name] = True
    return list(mixed)
