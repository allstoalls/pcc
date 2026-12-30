"""``text += more`` on a local str variable, in place where nobody can tell."""
from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Assign, BinOp, DynType, Name, StrType
from pcc.frontends.python.builtin_function_values import walrus_target_names
from pcc.frontends.python.codegen.static_object_operands import emit_nonmoving_literal_operand
from pcc.frontends.python.codegen.ownership_lowering import cell_is_owned, note_owned_cell

_I1 = ir.IntType(1)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()


def emit_local_str_append(host, stmt: Assign) -> bool:
    """Lower ``text = text + more``, which ``text += more`` becomes as well.

    The ordinary lowering copies the variable's reference into an operand
    root, so the str always looks shared and every step of a loop that builds
    a text copies all of it. Here the runtime gets the variable itself and
    whether it owns its value, and can extend the only reference.

    Returns False, with nothing emitted, unless the target is a function's own
    variable that already has an ownership flag. ``more`` may not rebind it:
    the left operand is the value from before.
    """
    from pcc.frontends.python.codegen.assignment_statement_lowering import _assign_uses_owned_unpack
    from pcc.frontends.python.codegen.local_bound_lowering import check_local_bound
    target = stmt.targets[0]
    value = stmt.value
    if (
        not isinstance(value, BinOp)
        or value.op != "+"
        or not isinstance(target, Name)
        or not isinstance(value.lhs, Name)
        or value.lhs.ident != target.ident
        or not isinstance(value.ty, StrType)
        or not isinstance(value.lhs.ty, StrType)
        or not isinstance(value.rhs.ty, (StrType, DynType))
        or host.current_func_def is None
        or getattr(host, "_generator_ctx_stack", ())
    ):
        return False
    name = target.ident
    entry = host.env.get(name)
    if (
        entry is None
        or name in host._current_global_names
        or not isinstance(entry[2], StrType)
        or not host._ir_type_matches(entry[1], _CSTR)
        or host._cpy_env_flags.get(name, False)
        or name not in host._owned_local_names
        or name in walrus_target_names(value.rhs)
        or not _assign_uses_owned_unpack(host, value.rhs)
    ):
        return False
    slot = entry[0]
    flag = host._owned_local_flag_for(name, slot)
    if flag is None:
        return False
    # An operand that is no str falls back as ``+=`` or ``+`` does, whichever
    # the source has: a TypeError names it.
    augmented = 2 if host._inplace_binop is not None and host._inplace_binop[0] is value else 0
    check_local_bound(host, value.lhs)
    previous = host._current_try_err_block()
    error = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    try:
        more = emit_nonmoving_literal_operand(host, value.rhs)
        roots = ()
        if more is None:
            more = host._emit_slot_call_operand(value.rhs, "str.append.operand")
            roots = (more,)
            host._try_err_block = host._slot_call_cleanup_block(roots, error)
            host._cpy_operand_cleanup_block = host._try_err_block
        mode = host.builder.zext(cell_is_owned(host, flag, "str.append.owned"), _I64)
        if augmented:
            mode = host.builder.add(mode, ir.Constant(_I64, augmented))
        host._slot_call_runtime_call(
            "py_str_append_local", (more,), suffix_args=(host._as_gc_ptr(slot), mode), span=stmt.span,
        )
        note_owned_cell(host, flag)
        host._owned_local_has_value.add(name)
        if name in host._current_param_names:
            host._for_target_owned_names.add(name)
        host._release_slot_call_roots(roots)
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy
    return True
