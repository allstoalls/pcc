"""Lists and dicts whose stores do not keep the item type of their display.

The type of ``[1.5]`` or ``{"a": True}`` describes the items it is written
with. A later store can add None or any other object, and a machine scalar
read from the container cannot stand for that. Inference asks here once the
statements have their types, and widens the item type of the containers that
get something else.
"""

from __future__ import annotations

from pcc.frontends.python.py_ast import (
    Assign, Attr, BoolType, Call, ClassDef, DictExpr, DictType, ExprStmt, FloatType, For, FuncDef, If,
    ListExpr, ListType, Name, Slice, Subscript, Try, While, With,
)

# Methods that store their last argument, and how many arguments they take.
_ITEM_METHODS = {"append": 1, "insert": 2, "setdefault": 2}


def item_type(container_ty):
    """The type of the items of a list, or of the values of a dict."""
    if isinstance(container_ty, ListType):
        return container_ty.elem
    return container_ty.value if isinstance(container_ty, DictType) else None


def mixed_item_names(statements) -> set:
    """Names of containers of floats or bools that get an item of another type.

    ``statements`` have their inferred types. Nested functions count: they can
    store in a container of the function around them.
    """
    mixed: set = set()
    pending = list(statements)
    while pending:
        statement = pending.pop()
        if isinstance(statement, Assign):
            if statement.has_value:
                for target in statement.targets:
                    if isinstance(target, Subscript) and not isinstance(target.idx, Slice):
                        _note_stored_item(target.obj, statement.value, mixed)
        elif isinstance(statement, ExprStmt):
            call = statement.expr
            if isinstance(call, Call) and isinstance(call.func, Attr):
                name = call.func.name
                if _ITEM_METHODS.get(name, 0) == len(call.args) and call.args:
                    _note_stored_item(call.func.obj, call.args[len(call.args) - 1], mixed)
                elif name == "extend" and len(call.args) == 1 and isinstance(call.args[0], ListExpr):
                    for item in call.args[0].elems:
                        _note_stored_item(call.func.obj, item, mixed)
                elif name == "update" and len(call.args) == 1 and isinstance(call.args[0], DictExpr):
                    if isinstance(call.args[0].ty, DictType):
                        _note_stored_type(call.func.obj, call.args[0].ty.value, mixed)
        elif isinstance(statement, (If, While, For)):
            pending.extend(statement.body)
            pending.extend(statement.else_body)
        elif isinstance(statement, (With, FuncDef, ClassDef)):
            pending.extend(statement.body)
        elif isinstance(statement, Try):
            pending.extend(statement.body)
            for handler in statement.handlers:
                pending.extend(handler.body)
            pending.extend(statement.else_body)
            pending.extend(statement.finally_body)
    return mixed


def _note_stored_item(container, value, mixed: set) -> None:
    _note_stored_type(container, value.ty, mixed)


def _note_stored_type(container, stored, mixed: set) -> None:
    if not isinstance(container, Name):
        return
    item = item_type(container.ty)
    if isinstance(item, (FloatType, BoolType)) and type(stored) is not type(item):
        mixed.add(container.ident)


def binds_mixed_items(statements, mixed: set) -> bool:
    """Whether one of the statements binds a name of ``mixed`` to a container
    whose item type still is a scalar."""
    for statement in statements:
        if isinstance(statement, Assign) and statement.annotation is None:
            for target in statement.targets:
                if (isinstance(target, Name) and target.ident in mixed
                        and isinstance(item_type(target.ty), (FloatType, BoolType))):
                    return True
    return False


__all__ = ["binds_mixed_items", "item_type", "mixed_item_names"]
