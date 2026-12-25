"""Operands whose binding can change while a call still borrows them.

A call borrows its object operands, so the binding a name was read from must
hold the object until the call returns. A callee, or an operand evaluated
later, can rebind a module global. A local changes under the call only through
an assignment expression in a later operand: ``f(a, (a := b))``. Such an
operand takes a reference of its own, which the call releases. The proof of
the rule is pcc/proof/operand_owner.py.
"""
from __future__ import annotations

from pcc.ir.compat import ir
from pcc.frontends.python.py_ast import (
    Assign,
    BoolExpr,
    BoolLit,
    BytesLit,
    FloatLit,
    IntLit,
    Name,
    NoneLit,
    RawPointerType,
    StrLit,
)

# Evaluating one of these runs no user code and binds no name. Arithmetic on
# numbers can: an int annotation admits a subclass with its own __add__.
PLAIN_OPERANDS = (Name, IntLit, FloatLit, BoolLit, NoneLit, StrLit, BytesLit)


def _reads_module_global(host, name) -> bool:
    entry = host._module_globals.get(name.ident)
    if entry is None:
        return False
    local = host.env.get(name.ident)
    return local is None or local[0] is entry[0]


def _module_stores_raw_pointer(host, ident) -> bool:
    """Whether this module binds global ``ident`` to a raw address, which
    its cell then holds without a reference (_store_module_global_root_value)."""
    if not host._unsafe_bindings:
        return False
    if host._raw_pointer_global_names is None:
        names = set()
        pending = list(host.ast_module.body)
        while pending:
            node = pending.pop()
            if isinstance(node, Assign) and host._expr_returns_unsafe_raw_pointer(node.value):
                for target in node.targets:
                    if isinstance(target, Name):
                        names.add(target.ident)
            for field in ("body", "else_body", "handlers", "finally_body"):
                child = getattr(node, field, None)
                if isinstance(child, (tuple, list)):
                    pending.extend(child)
        host._raw_pointer_global_names = names
    return ident in host._raw_pointer_global_names


def operand_can_lose_its_owner(host, expr, value, later=(), callee: bool = True) -> bool:
    """``value``, read from the name ``expr``, needs a reference of its own.

    ``later`` are the operands evaluated after it. ``callee`` says that the
    operation itself can run user code. ``a or b`` selects one of its operands
    and is read from both. Raw addresses and the runtime's own hand-counted
    code are left alone.
    """
    if isinstance(expr, BoolExpr):
        for operand in (expr.left, expr.right):
            if operand_can_lose_its_owner(host, operand, value, later, callee):
                return True
        return False
    if (not isinstance(expr, Name) or not isinstance(value.type, ir.PointerType)
            or isinstance(expr.ty, RawPointerType)
            or getattr(host, "_runtime_port_module", False)
            or getattr(host, "_freestanding_module", False)
            or getattr(host, "_module_has_c_abi_export", False)
            or value in host._cpy_values
            or host._value_is_never_gc_object(value)):
        return False
    active = [operand for operand in later if not isinstance(operand, PLAIN_OPERANDS)]
    if _reads_module_global(host, expr):
        declared = host._module_globals[expr.ident][1]
        return ((callee or bool(active)) and not isinstance(declared, RawPointerType)
                and not _module_stores_raw_pointer(host, expr.ident))
    if host._unsafe_bindings:
        return False
    if not active:
        return False
    from pcc.frontends.python.codegen.cpy_call_lowering import _name_is_stored_in

    for operand in active:
        if _name_is_stored_in(operand, expr.ident):
            return True
    return False


def own_operand(host, expr, value, later=(), callee: bool = True):
    """``value``, with a reference the operation releases if its owner can go."""
    if (host._owned_release_needed(value, expr)
            or not operand_can_lose_its_owner(host, expr, value, later, callee)):
        return value
    owned = host._gc_retain(value, name=host._fresh("operand.owner"))
    host._note_owned_object_value(owned)
    return owned
