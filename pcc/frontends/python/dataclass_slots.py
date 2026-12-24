"""``@dataclass(slots=True)``: the class statement gets the ``__slots__``.

CPython makes the class a second time with them. Here the names are known
before the class exists. A default cannot stay in the class under the name of
a slot; class_gen keeps it under another one.
"""
from __future__ import annotations

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.private_names import mangle_private_name

_NOT_FIELDS = ("ClassVar", "InitVar", "KW_ONLY")


def _slot_options(decorators):
    """``(slots, weakref_slot)`` as the dataclass decorator gives them."""
    slots = False
    weakref_slot = False
    for decorator in decorators:
        if not isinstance(decorator, pa.Call):
            continue
        func = decorator.func
        name = func.ident if isinstance(func, pa.Name) else func.name if isinstance(func, pa.Attr) else ""
        if name != "dataclass":
            continue
        for key, value in decorator.kwargs:
            if isinstance(value, pa.BoolLit):
                if key == "slots":
                    slots = bool(value.value)
                elif key == "weakref_slot":
                    weakref_slot = bool(value.value)
    return (slots, weakref_slot)


def _slots_statement(statement) -> bool:
    if not isinstance(statement, pa.Assign):
        return False
    for target in statement.targets:
        if isinstance(target, pa.Name) and target.ident == "__slots__":
            return True
    return False


def _field_name(statement) -> str:
    """The field that a statement of a dataclass body declares, or empty."""
    if not isinstance(statement, pa.Assign) or statement.annotation is None or len(statement.targets) != 1:
        return ""
    target = statement.targets[0]
    if not isinstance(target, pa.Name) or getattr(statement.annotation, "name", "") in _NOT_FIELDS:
        return ""
    return target.ident


def with_dataclass_slots(class_name, decorators, body) -> tuple:
    """The lifted class body with the ``__slots__`` its decorator asks for."""
    slots, weakref_slot = _slot_options(decorators)
    if not slots:
        return body
    names = []
    for statement in body:
        if _slots_statement(statement):
            return body
        name = _field_name(statement)
        if name:
            name = mangle_private_name(class_name, name)
            if name not in names:
                names.append(name)
    if weakref_slot:
        names.append("__weakref__")
    first = body[0] if body else None
    position = 1 if isinstance(first, pa.ExprStmt) and isinstance(first.expr, pa.StrLit) else 0
    span = decorators[0].span
    dynamic = pa.DynType("dyn")
    record = pa.Assign(
        span, (pa.Name(span, dynamic, "__slots__"),),
        pa.TupleExpr(span, dynamic, tuple([pa.StrLit(span, pa.StrType("str"), name) for name in names])),
    )
    return tuple(body[:position]) + (record,) + tuple(body[position:])


def dataclass_slot_names(cd) -> tuple:
    """The slots of a class that ``slots=True`` gave them to."""
    if not _slot_options(cd.decorators)[0]:
        return ()
    for statement in cd.body:
        if _slots_statement(statement) and isinstance(statement.value, pa.TupleExpr):
            return tuple([item.value for item in statement.value.elems if isinstance(item, pa.StrLit)])
    return ()


def without_slotted_fields(cd) -> tuple:
    """The class body without the fields that are slots."""
    names = dataclass_slot_names(cd)
    if not names:
        return cd.body
    return tuple([statement for statement in cd.body if _field_name(statement) not in names])
