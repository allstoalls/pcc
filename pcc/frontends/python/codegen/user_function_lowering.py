"""User-function body and direct-call lowering for L1CodeGen."""

from __future__ import annotations

import os
import sys
from typing import Optional

from pcc.ir.compat import ir
from pcc.ir.optimization.text_tokens import SAFEPOINT_POLL_LOAD_ORDERING
from pcc.frontends.python.class_body_statements import BLOCK_NAME_PREFIX
from pcc.frontends.python.private_names import source_name as _source_name
from pcc.runtime.py.py_abi_constants import C_POINTER_SIZE, PYTUPLEOBJECT_ITEMS_OFFSET
from pcc.frontends.python.symbol_names import identifier_symbol
from pcc.frontends.python.codegen.runtime_call_effects import (
    ENTRY_POLL_RUNTIME_FUNCTIONS as _ENTRY_POLL_RUNTIME_FUNCTIONS,
    NO_SAFEPOINT_RUNTIME_FUNCTIONS,
    verify_no_safepoint_runtime_function,
)

from pcc.frontends.python import low_ir as pcc_low_ir
from pcc.frontends.python.py_ast import (
    RawPointerType,
    Arg,
    Assign,
    Attr,
    BinOp,
    BoolLit,
    BoolType,
    BytesLit,
    Call,
    Compare,
    DynType,
    Expr,
    ExprStmt,
    FloatLit,
    FloatType,
    FuncDef,
    If,
    IfExpr,
    IntLit,
    IntType,
    Name,
    NoneLit,
    NoneType,
    Return,
    StrLit,
    StrType,
    Type,
    UnaryOp,
    ValueArrayType,
    While,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.builtin_exceptions import builtin_exc_tag_or_missing
from pcc.frontends.python.codegen.call_object_lowering import (
    direct_call_argument_is_gate_free,
    direct_call_argument_is_managed,
    direct_call_argument_reads_stable_root,
    pin_rooted_direct_call_arguments,
)
from pcc.frontends.python.codegen.code_descriptors import code_descriptor_pointer
from pcc.frontends.python.codegen.errors import CPythonValueRequired, L1CodegenError
from pcc.frontends.python.codegen.raw_pointer_provenance import reject_raw_argument_returned_by_callee
from pcc.frontends.python.codegen.class_body_scope import (
    enter_class_nested_scope,
    leave_class_nested_scope,
)
from pcc.frontends.python.codegen.generator_lowering import (
    emit_function_auto_park_role,
    function_auto_park_role,
    function_header_flags,
)
from pcc.frontends.python.codegen.hoist_boxing import closure_boxed_parameters
from pcc.frontends.python.codegen.literal_lowering import emit_static_aggregate_descriptor
from pcc.frontends.python.codegen.str_default_cells import str_default_cell_ref
from pcc.frontends.python.codegen.exact_int_lowering import (
    allocate_forced_exact_int_locals,
    bind_forced_exact_int_parameter,
    collect_function_bindings,
    forced_exact_int_local_names,
    mixed_scalar_object_local_names,
)
from pcc.frontends.python.codegen.expr_helper_lowering import emit_python_floordiv_i64_unchecked
from pcc.frontends.python.codegen.ownership_lowering import bind_captured_parameter, prepare_rebound_object_parameters
from pcc.frontends.python.codegen.local_bound_lowering import prepare_local_boundness
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.builtin_exceptions import builtin_call_is_rebound

_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
_VOID = ir.VoidType()
_CSTR = _I8.as_pointer()
_LOW_F64 = 5

_METH_DIRECT = "direct"
_METH_CLASS = "class"
_METH_STATIC = "static"

_PCC_FUNC_SIGNATURE_MAGIC = "__pcc_func_signature_v1__"
_PCC_FUNC_KIND = {
    "pos": 0,
    "pos_only": 1,
    "kw_only": 2,
    "*args": 3,
    "**kwargs": 4,
}

# Vector-call root frame, the layout `_VECTOR_FRAME_*` names in
# pcc/runtime/py/py_func.py: the inner captures tuple, then the positional
# arguments.
NATIVE_VECTOR_CAPTURES_SLOT = 0
NATIVE_VECTOR_ARGS_SLOT = 1
NATIVE_VECTOR_MAX_ARGS = 8


def native_vector_arity(original_args) -> Optional[int]:
    """Arity of a vector entry for these formals, or None when there is none.

    Only plain positional formals qualify: at exact arity the signature
    binder returns the positional tuple unchanged, so the vector entry sees
    exactly what the tuple adapter would.
    """
    if len(original_args) > NATIVE_VECTOR_MAX_ARGS:
        return None
    if any(arg.kind not in ("pos", "pos_only") for arg in original_args):
        return None
    return len(original_args)


def native_vector_shape(original_args) -> Optional[int]:
    """The word of a descriptor that says which formals its entry takes.

    It is the number of formals, plus 256 for each keyword-only one, 1 << 16
    for ``*args`` and 1 << 17 for ``**kwargs``. Those follow the positional
    ones, and the runtime fills them from keywords and defaults or makes the
    tuple and the dictionary. Without any the word is the arity, which an
    exactly positional call compares with its count.
    """
    if len(original_args) > NATIVE_VECTOR_MAX_ARGS:
        return None
    keyword_only = 0
    stars = 0
    for arg in original_args:
        if arg.kind == "**kwargs":
            stars += 2
        elif stars > 1:
            return None
        elif arg.kind == "kw_only":
            keyword_only += 1
        elif keyword_only or stars:
            return None
        elif arg.kind == "*args":
            stars = 1
        elif arg.kind not in ("pos", "pos_only"):
            return None
    if stars > 3:
        return None
    return len(original_args) + 256 * keyword_only + 65536 * stars


def _vector_can_forward_borrowed(host, fd, full_fn, original_args, free_names) -> bool:
    """Prove the vector frame outlives every native argument borrow.

    The runtime keeps the input owners and the registered frame live until
    this adapter returns. Ordinary managed bodies borrow on entry, promote
    rebound parameters and own escaping stores and returns. Match the actual
    ABI, not annotations: with only pointer loads up to the call there's no
    conversion or application gate between load and use. Captures follow the
    arguments: the caller also owns the function, whose captures tuple is
    written once, when the function is made, and never changes.
    Foreign and resumable bodies have different lifetime contracts.
    """
    native_count = len(original_args) + len(free_names)
    if (fd is None or not native_count or fd.manual_pointer_abi
            or host._freestanding_module or host._runtime_port_module or host._python_library
            or host._module_has_c_abi_export or full_fn.name in host._manual_pointer_abi_functions
            or len(full_fn.args) != native_count or len(fd.args) != native_count):
        return False
    for index, name in enumerate(free_names, len(original_args)):
        if name != fd.args[index].name or not isinstance(full_fn.args[index].type, ir.PointerType):
            return False
    for index, arg in enumerate(original_args):
        if (arg.name != fd.args[index].name
                or arg.kind not in ("pos", "pos_only", "kw_only", "*args", "**kwargs")
                or not isinstance(full_fn.args[index].type, ir.PointerType)
                or isinstance(arg.annotation, (RawPointerType, ValueArrayType))):
            return False
    return not host._funcdef_has_yield_sentinel(fd) and function_auto_park_role(host, fd) == 0


def _func_codegen_log(parent, enabled: bool, func_name: str, label: str) -> None:
    if not enabled:
        return
    mod_name = parent.ast_module.name or "<module>"
    sys.stderr.write("[pcc.frontends.c.codegen] " + mod_name + ":" + func_name + ":" + label + "\n")


def _export_arg(
    name: str,
    annotation=None,
    *,
    kind: str = "pos",
    has_default: bool = False,
):
    return {
        "name": name,
        "kind": kind,
        "has_default": has_default,
        "annotation": annotation,
    }


def _type_kind_key(ty: Type) -> str:
    if isinstance(ty, IntType):
        return "IntType"
    if isinstance(ty, BoolType):
        return "BoolType"
    if isinstance(ty, StrType):
        return "StrType"
    if isinstance(ty, NoneType):
        return "NoneType"
    if isinstance(ty, DynType):
        return "DynType"
    return ty.__class__.__name__


def _low_ir_enabled() -> bool:
    raw = os.environ.get("PCC_PYTHON_LOW_IR", "on").lower()
    return raw not in ("0", "off", "false", "no")


def _low_ir_type_for_expr(expr: Expr) -> Optional[int]:
    ty = expr.ty
    if isinstance(ty, BoolType):
        return pcc_low_ir.LOW_I1
    if isinstance(ty, IntType):
        # LOW_I64 currently carries signed arithmetic/comparison semantics.
        # Keep explicit unsigned values on the full lowering path until the
        # compact IR records signedness as part of its type.
        if ty.name == "pcc.u64":
            return None
        return pcc_low_ir.LOW_I64
    if isinstance(ty, FloatType):
        return _LOW_F64
    return None


def _low_ir_nonzero_literal(expr: Expr) -> bool:
    """True if ``expr`` is an int/float literal that is provably non-zero.

    The low_ir scaffold lowers ``/`` / ``//`` / ``%`` to a bare
    ``fdiv`` / ``sdiv`` / ``srem`` with no zero-divisor trap (it is the
    pure-leaf path and carries no error-exit), so a zero divisor would
    silently yield ``0`` / ``inf`` instead of raising ``ZeroDivisionError``.
    A division whose divisor is a non-zero literal can never trap, so it
    stays on the fast path; every other divisor bails to the full lowering
    (``binary_op_lowering`` / ``expr_helper_lowering``), which guards it.
    """
    if isinstance(expr, IntLit):
        return expr.value != 0
    if isinstance(expr, FloatLit):
        return expr.value != 0.0
    return False


def _low_ir_coerce_value(
    value: pcc_low_ir.LowValue,
    target_ty: int,
):
    if value is None:
        return None
    if value.ty == target_ty:
        return None
    if value.ty == pcc_low_ir.LOW_I1 and target_ty == pcc_low_ir.LOW_I64:
        return pcc_low_ir.LowSelect(
            pcc_low_ir.LOW_I64,
            value,
            pcc_low_ir.LowConst(pcc_low_ir.LOW_I64, 1),
            pcc_low_ir.LowConst(pcc_low_ir.LOW_I64, 0),
        )
    if value.ty == pcc_low_ir.LOW_I64 and target_ty == pcc_low_ir.LOW_I1:
        return pcc_low_ir.LowCompare(
            pcc_low_ir.LOW_I1,
            "!=",
            value,
            pcc_low_ir.LowConst(pcc_low_ir.LOW_I64, 0),
        )
    if target_ty == _LOW_F64 and value.ty == pcc_low_ir.LOW_I64:
        return pcc_low_ir.LowUnary(_LOW_F64, "sitofp", value)
    if target_ty == _LOW_F64 and value.ty == pcc_low_ir.LOW_I1:
        return pcc_low_ir.LowSelect(
            _LOW_F64,
            value,
            pcc_low_ir.LowF64Const(1.0),
            pcc_low_ir.LowF64Const(0.0),
        )
    return None


def _low_value_ty(value: pcc_low_ir.LowValue) -> int:
    return value.ty


def _low_ir_expr_to_value(
    expr: Expr,
    builder: pcc_low_ir.LowBuilder,
    direct_symbols,
):
    if isinstance(expr, IntLit):
        return pcc_low_ir.LowConst(pcc_low_ir.LOW_I64, expr.value)
    if isinstance(expr, FloatLit):
        return pcc_low_ir.LowF64Const(expr.value)
    if isinstance(expr, BoolLit):
        return pcc_low_ir.LowConst(pcc_low_ir.LOW_I1, 1 if expr.value else 0)
    if isinstance(expr, Name):
        low_ty = _low_ir_type_for_expr(expr)
        if low_ty is None:
            return None
        return pcc_low_ir.LowLocal(low_ty, expr.ident)
    if isinstance(expr, UnaryOp):
        operand = _low_ir_expr_to_value(expr.operand, builder, direct_symbols)
        if operand is None:
            return None
        if expr.op == "-":
            target_ty = (
                _LOW_F64 if _low_value_ty(operand) == _LOW_F64 else pcc_low_ir.LOW_I64
            )
            if _low_value_ty(operand) != target_ty:
                operand = _low_ir_coerce_value(operand, target_ty)
                if operand is None:
                    return None
            if target_ty == _LOW_F64:
                return pcc_low_ir.LowUnary(_LOW_F64, "-", operand)
            return pcc_low_ir.LowBinOp(
                target_ty,
                "-",
                pcc_low_ir.LowConst(target_ty, 0),
                operand,
            )
        if expr.op == "+":
            if _low_value_ty(operand) == _LOW_F64:
                return operand
            if _low_value_ty(operand) == pcc_low_ir.LOW_I64:
                return operand
            return _low_ir_coerce_value(operand, pcc_low_ir.LOW_I64)
        if expr.op == "not":
            if _low_value_ty(operand) != pcc_low_ir.LOW_I1:
                operand = _low_ir_coerce_value(operand, pcc_low_ir.LOW_I1)
                if operand is None:
                    return None
            return pcc_low_ir.LowCompare(
                pcc_low_ir.LOW_I1,
                "==",
                operand,
                pcc_low_ir.LowConst(pcc_low_ir.LOW_I1, 0),
            )
        return None
    if isinstance(expr, BinOp):
        lhs = _low_ir_expr_to_value(expr.lhs, builder, direct_symbols)
        rhs = _low_ir_expr_to_value(expr.rhs, builder, direct_symbols)
        if lhs is None or rhs is None:
            return None
        result_ty = _low_ir_type_for_expr(expr)
        if result_ty == _LOW_F64:
            if _low_value_ty(lhs) != _LOW_F64:
                lhs = _low_ir_coerce_value(lhs, _LOW_F64)
                if lhs is None:
                    return None
            if _low_value_ty(rhs) != _LOW_F64:
                rhs = _low_ir_coerce_value(rhs, _LOW_F64)
                if rhs is None:
                    return None
            if expr.op in ("+", "-", "*", "/"):
                if expr.op == "/" and not _low_ir_nonzero_literal(expr.rhs):
                    return None  # ``x / 0.0`` must raise; bail to guarded path
                return pcc_low_ir.LowBinOp(_LOW_F64, expr.op, lhs, rhs)
            return None
        if _low_value_ty(lhs) != pcc_low_ir.LOW_I64:
            lhs = _low_ir_coerce_value(lhs, pcc_low_ir.LOW_I64)
            if lhs is None:
                return None
        if _low_value_ty(rhs) != pcc_low_ir.LOW_I64:
            rhs = _low_ir_coerce_value(rhs, pcc_low_ir.LOW_I64)
            if rhs is None:
                return None
        op = expr.op
        if op in ("//", "%") and not _low_ir_nonzero_literal(expr.rhs):
            return None  # ``a // 0`` / ``a % 0`` must raise; bail to guarded path
        if op in ("+", "-", "*", "%", "//", "&", "|", "^", "<<", ">>"):
            return pcc_low_ir.LowBinOp(pcc_low_ir.LOW_I64, op, lhs, rhs)
        return None
    if isinstance(expr, Compare):
        lhs = _low_ir_expr_to_value(expr.lhs, builder, direct_symbols)
        rhs = _low_ir_expr_to_value(expr.rhs, builder, direct_symbols)
        if lhs is None or rhs is None:
            return None
        if _low_value_ty(lhs) != pcc_low_ir.LOW_I64:
            lhs = _low_ir_coerce_value(lhs, pcc_low_ir.LOW_I64)
            if lhs is None:
                return None
        if _low_value_ty(rhs) != pcc_low_ir.LOW_I64:
            rhs = _low_ir_coerce_value(rhs, pcc_low_ir.LOW_I64)
            if rhs is None:
                return None
        return pcc_low_ir.LowCompare(pcc_low_ir.LOW_I1, expr.op, lhs, rhs)
    if isinstance(expr, IfExpr):
        cond = _low_ir_expr_to_value(expr.cond, builder, direct_symbols)
        then_value = _low_ir_expr_to_value(expr.then_e, builder, direct_symbols)
        else_value = _low_ir_expr_to_value(expr.else_e, builder, direct_symbols)
        if cond is None or then_value is None or else_value is None:
            return None
        target_ty = _low_ir_type_for_expr(expr)
        if target_ty is None:
            return None
        if _low_value_ty(cond) != pcc_low_ir.LOW_I1:
            cond = _low_ir_coerce_value(cond, pcc_low_ir.LOW_I1)
            if cond is None:
                return None
        if _low_value_ty(then_value) != target_ty:
            then_value = _low_ir_coerce_value(then_value, target_ty)
            if then_value is None:
                return None
        if _low_value_ty(else_value) != target_ty:
            else_value = _low_ir_coerce_value(else_value, target_ty)
            if else_value is None:
                return None
        return pcc_low_ir.LowSelect(target_ty, cond, then_value, else_value)
    if isinstance(expr, Call) and isinstance(expr.func, Name):
        symbol = direct_symbols.get(expr.func.ident)
        if symbol is None:
            return None
        args = []
        for arg in expr.args:
            value = _low_ir_expr_to_value(arg, builder, direct_symbols)
            if value is None:
                return None
            if _low_value_ty(value) != pcc_low_ir.LOW_I64:
                value = _low_ir_coerce_value(value, pcc_low_ir.LOW_I64)
                if value is None:
                    return None
            args.append(value)
        return pcc_low_ir.LowCallDirect(
            pcc_low_ir.LOW_I64,
            symbol,
            tuple(args),
            may_raise=False,
            span=expr.span,
        )
    return None


def _low_builder_add_local(
    builder: pcc_low_ir.LowBuilder,
    name: str,
    ty: int,
) -> None:
    if name in builder._local_names:
        return
    builder._local_names.add(name)
    builder.locals.append((name, ty))


def _low_builder_new_block(
    builder: pcc_low_ir.LowBuilder,
    prefix: str,
) -> pcc_low_ir.LowBlock:
    if not builder.blocks:
        name = prefix
    else:
        builder._block_counter += 1
        name = prefix + "." + str(builder._block_counter)
    block = pcc_low_ir.LowBlock(name=name)
    builder.blocks.append(block)
    return block


def _low_builder_position_at_end(
    builder: pcc_low_ir.LowBuilder,
    block: pcc_low_ir.LowBlock,
) -> None:
    builder.current = block


def _low_builder_terminated(builder: pcc_low_ir.LowBuilder) -> bool:
    return builder.current.terminator is not None


def _low_builder_store(
    builder: pcc_low_ir.LowBuilder,
    name: str,
    value: pcc_low_ir.LowValue,
) -> None:
    _low_builder_add_local(builder, name, value.ty)
    if builder.current.terminator is None:
        builder.current.instrs.append(pcc_low_ir.LowStoreLocal(name=name, value=value))


def _low_builder_eval(
    builder: pcc_low_ir.LowBuilder,
    value: pcc_low_ir.LowValue,
) -> None:
    if builder.current.terminator is None:
        builder.current.instrs.append(pcc_low_ir.LowEval(value=value))


def _low_builder_thread_safepoint(builder: pcc_low_ir.LowBuilder) -> None:
    _low_builder_eval(
        builder,
        pcc_low_ir.LowCallRuntime(
            pcc_low_ir.LOW_VOID,
            "pcc_thread_safepoint",
            (),
            may_raise=False,
        ),
    )


def _emit_thread_safepoint_poll_llvm(builder, llvm_module, fn, runtime) -> None:
    block = getattr(builder, "_block", None)
    if block is not None and getattr(block, "is_terminated", False):
        return
    flag_gv = declare_runtime_global(llvm_module, "pcc_thread_stop_requested")
    # The stop request is the only one: no collector requests a gray-batch
    # publication any more (see CoreHelperMixin._emit_thread_safepoint).
    flag = builder.load_atomic(
        flag_gv,
        SAFEPOINT_POLL_LOAD_ORDERING,
        4,
        name="low.safepoint.flag",
    )
    need_slow = builder.icmp_unsigned(
        "!=",
        flag,
        ir.Constant(_I32, 0),
        name="low.safepoint.need",
    )
    slow_block = fn.append_basic_block(name="low.safepoint.slow")
    cont_block = fn.append_basic_block(name="low.safepoint.cont")
    builder.cbranch(need_slow, slow_block, cont_block)
    builder.position_at_end(slow_block)
    builder.call(runtime["pcc_thread_safepoint"], [])
    block = getattr(builder, "_block", None)
    if block is None or not getattr(block, "is_terminated", False):
        builder.branch(cont_block)
    builder.position_at_end(cont_block)


def _low_builder_branch(
    builder: pcc_low_ir.LowBuilder,
    target: pcc_low_ir.LowBlock,
) -> None:
    if builder.current.terminator is None:
        builder.current.terminator = pcc_low_ir.LowBranch(target=target.name)


def _low_builder_cbranch(
    builder: pcc_low_ir.LowBuilder,
    cond: pcc_low_ir.LowValue,
    true_target: pcc_low_ir.LowBlock,
    false_target: pcc_low_ir.LowBlock,
) -> None:
    if builder.current.terminator is None:
        builder.current.terminator = pcc_low_ir.LowCondBranch(
            cond=cond,
            true_target=true_target.name,
            false_target=false_target.name,
        )


def _low_builder_ret(
    builder: pcc_low_ir.LowBuilder,
    value,
) -> None:
    if builder.current.terminator is None:
        builder.current.terminator = pcc_low_ir.LowReturn(value=value)


def _low_builder_finish(builder: pcc_low_ir.LowBuilder) -> pcc_low_ir.LowFunction:
    return pcc_low_ir.LowFunction(
        name=builder.name,
        symbol=builder.symbol,
        params=builder.params,
        return_ty=builder.return_ty,
        blocks=tuple(builder.blocks),
        locals=tuple(builder.locals),
    )


def _low_ir_lower_stmt_block(
    stmts,
    builder: pcc_low_ir.LowBuilder,
    return_ty: int,
    direct_symbols,
) -> bool:
    for stmt in stmts:
        if isinstance(stmt, Assign):
            value = _low_ir_expr_to_value(stmt.value, builder, direct_symbols)
            if value is None:
                return False
            for target in stmt.targets:
                if not isinstance(target, Name):
                    return False
                target_ty = _low_ir_type_for_expr(target)
                if target_ty is None:
                    return False
                if _low_value_ty(value) == target_ty:
                    _low_builder_store(builder, target.ident, value)
                else:
                    coerced = _low_ir_coerce_value(value, target_ty)
                    if coerced is None:
                        return False
                    _low_builder_store(builder, target.ident, coerced)
            continue
        if isinstance(stmt, ExprStmt):
            value = _low_ir_expr_to_value(stmt.expr, builder, direct_symbols)
            if value is None:
                return False
            _low_builder_eval(builder, value)
            continue
        if isinstance(stmt, Return):
            if stmt.value is None:
                _low_builder_ret(builder, None)
                continue
            value = _low_ir_expr_to_value(stmt.value, builder, direct_symbols)
            if value is None:
                return False
            target_ty = return_ty
            if _low_value_ty(value) == target_ty:
                _low_builder_ret(builder, value)
            else:
                coerced = _low_ir_coerce_value(value, target_ty)
                if coerced is None:
                    return False
                _low_builder_ret(builder, coerced)
            continue
        if isinstance(stmt, While):
            cond_bb = _low_builder_new_block(builder, "while.cond")
            body_bb = _low_builder_new_block(builder, "while.body")
            end_bb = _low_builder_new_block(builder, "while.end")
            _low_builder_branch(builder, cond_bb)
            _low_builder_position_at_end(builder, cond_bb)
            cond = _low_ir_expr_to_value(stmt.cond, builder, direct_symbols)
            if cond is None:
                return False
            if _low_value_ty(cond) != pcc_low_ir.LOW_I1:
                cond = _low_ir_coerce_value(cond, pcc_low_ir.LOW_I1)
                if cond is None:
                    return False
            _low_builder_cbranch(builder, cond, body_bb, end_bb)
            _low_builder_position_at_end(builder, body_bb)
            if not _low_ir_lower_stmt_block(
                stmt.body,
                builder,
                return_ty,
                direct_symbols,
            ):
                return False
            _low_builder_thread_safepoint(builder)
            _low_builder_branch(builder, cond_bb)
            _low_builder_position_at_end(builder, end_bb)
            if stmt.else_body:
                if not _low_ir_lower_stmt_block(
                    stmt.else_body,
                    builder,
                    return_ty,
                    direct_symbols,
                ):
                    return False
            continue
        if isinstance(stmt, If):
            cond = _low_ir_expr_to_value(stmt.cond, builder, direct_symbols)
            if cond is None:
                return False
            if _low_value_ty(cond) != pcc_low_ir.LOW_I1:
                cond = _low_ir_coerce_value(cond, pcc_low_ir.LOW_I1)
                if cond is None:
                    return False
            then_bb = _low_builder_new_block(builder, "if.then")
            else_bb = _low_builder_new_block(builder, "if.else")
            end_bb = _low_builder_new_block(builder, "if.end")
            _low_builder_cbranch(builder, cond, then_bb, else_bb)
            _low_builder_position_at_end(builder, then_bb)
            if not _low_ir_lower_stmt_block(
                stmt.body,
                builder,
                return_ty,
                direct_symbols,
            ):
                return False
            _low_builder_branch(builder, end_bb)
            _low_builder_position_at_end(builder, else_bb)
            if not _low_ir_lower_stmt_block(
                stmt.else_body,
                builder,
                return_ty,
                direct_symbols,
            ):
                return False
            _low_builder_branch(builder, end_bb)
            _low_builder_position_at_end(builder, end_bb)
            continue
        return False
    return True


def _low_ir_lower_typed_int_function(
    fd: FuncDef,
    symbol: str,
    direct_symbols,
) -> Optional[pcc_low_ir.LowFunction]:
    params = []
    for arg in fd.args:
        ann = arg.annotation
        if not isinstance(ann, (IntType, BoolType, FloatType)):
            return None
        if isinstance(ann, BoolType):
            low_ty = pcc_low_ir.LOW_I1
        elif isinstance(ann, FloatType):
            low_ty = _LOW_F64
        else:
            low_ty = pcc_low_ir.LOW_I64
        params.append((arg.name, low_ty))
    if not isinstance(fd.return_ty, (IntType, BoolType, FloatType)):
        return None
    builder: pcc_low_ir.LowBuilder = pcc_low_ir.LowBuilder(
        fd.name,
        symbol,
        tuple(params),
    )
    returns_bool = isinstance(fd.return_ty, BoolType)
    returns_float = isinstance(fd.return_ty, FloatType)
    if returns_bool:
        return_ty = pcc_low_ir.LOW_I1
    elif returns_float:
        return_ty = _LOW_F64
    else:
        return_ty = pcc_low_ir.LOW_I64
    builder.return_ty = return_ty
    if not _low_ir_lower_stmt_block(fd.body, builder, return_ty, direct_symbols):
        return None
    if not _low_builder_terminated(builder):
        if returns_bool:
            _low_builder_ret(builder, pcc_low_ir.LowConst(pcc_low_ir.LOW_I1, 0))
        elif returns_float:
            _low_builder_ret(builder, pcc_low_ir.LowF64Const(0.0))
        else:
            _low_builder_ret(builder, pcc_low_ir.LowConst(pcc_low_ir.LOW_I64, 0))
    return _low_builder_finish(builder)


def _low_ir_llvm_type(low_ty: int):
    if low_ty == pcc_low_ir.LOW_I1:
        return _I1
    if low_ty == pcc_low_ir.LOW_I64:
        return _I64
    if low_ty == _LOW_F64:
        return _DOUBLE
    if low_ty == pcc_low_ir.LOW_VOID:
        return _VOID
    return _CSTR


def _low_ir_coerce_llvm_value(builder, value, from_ty: int, to_ty: int):
    if from_ty == to_ty:
        return value
    if from_ty == pcc_low_ir.LOW_I1 and to_ty == pcc_low_ir.LOW_I64:
        return builder.select(value, ir.Constant(_I64, 1), ir.Constant(_I64, 0))
    if from_ty == pcc_low_ir.LOW_I64 and to_ty == pcc_low_ir.LOW_I1:
        return builder.icmp_signed("!=", value, ir.Constant(_I64, 0))
    if from_ty == pcc_low_ir.LOW_I64 and to_ty == _LOW_F64:
        return builder.sitofp(value, _DOUBLE)
    if from_ty == pcc_low_ir.LOW_I1 and to_ty == _LOW_F64:
        return builder.select(
            value,
            ir.Constant(_DOUBLE, 1.0),
            ir.Constant(_DOUBLE, 0.0),
        )
    return value


def _low_ir_emit_value(
    builder, value, slots, runtime, functions, post_call_error_check
):
    if value is None:
        return None
    if isinstance(value, pcc_low_ir.LowConst):
        return ir.Constant(_low_ir_llvm_type(value.ty), value.value)
    if isinstance(value, pcc_low_ir.LowF64Const):
        return ir.Constant(_DOUBLE, value.value)
    if isinstance(value, pcc_low_ir.LowLocal):
        return builder.load(slots[value.name], name="low." + value.name)
    if isinstance(value, pcc_low_ir.LowUnary):
        inner = _low_ir_emit_value(
            builder,
            value.value,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        if value.op == "sitofp":
            return builder.sitofp(inner, _DOUBLE, name="low.sitofp")
        if value.op == "-":
            if isinstance(inner.type, ir.DoubleType):
                return builder.fneg(inner, name="low.fneg")
            return builder.sub(ir.Constant(inner.type, 0), inner, name="low.neg")
        return inner
    if isinstance(value, pcc_low_ir.LowBinOp):
        lhs = _low_ir_emit_value(
            builder,
            value.lhs,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        rhs = _low_ir_emit_value(
            builder,
            value.rhs,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        if value.ty == _LOW_F64:
            if value.op == "+":
                return builder.fadd(lhs, rhs, name="low.fadd")
            if value.op == "-":
                return builder.fsub(lhs, rhs, name="low.fsub")
            if value.op == "*":
                return builder.fmul(lhs, rhs, name="low.fmul")
            if value.op == "/":
                return builder.fdiv(lhs, rhs, name="low.fdiv")
        if value.op == "+":
            return builder.add(lhs, rhs, name="low.add")
        if value.op == "-":
            return builder.sub(lhs, rhs, name="low.sub")
        if value.op == "*":
            return builder.mul(lhs, rhs, name="low.mul")
        if value.op == "%":
            # Python ``%`` follows the divisor's sign, unlike C ``%``
            # which follows the dividend's.  Adjust: ``r = a srem b;
            # if r != 0 and (r ^ b) < 0 then r += b``.  See
            # docs/issues/python-data-model-gaps.md and the
            # arith_mod_neg corpus case.
            zero = ir.Constant(lhs.type, 0)
            r = builder.srem(lhs, rhs, name="low.mod.r")
            r_nz = builder.icmp_signed("!=", r, zero, name="low.mod.r_nz")
            sign_xor = builder.xor(r, rhs, name="low.mod.sign_xor")
            sign_diff = builder.icmp_signed(
                "<", sign_xor, zero, name="low.mod.sign_diff"
            )
            need_fix = builder.and_(r_nz, sign_diff, name="low.mod.need_fix")
            r_plus_b = builder.add(r, rhs, name="low.mod.r_fix")
            return builder.select(need_fix, r_plus_b, r, name="low.mod")
        if value.op == "//":
            return emit_python_floordiv_i64_unchecked(
                builder,
                lhs,
                rhs,
                "low.div",
            )
        if value.op == "&":
            return builder.and_(lhs, rhs, name="low.and")
        if value.op == "|":
            return builder.or_(lhs, rhs, name="low.or")
        if value.op == "^":
            return builder.xor(lhs, rhs, name="low.xor")
        if value.op == "<<":
            return builder.shl(lhs, rhs, name="low.shl")
        if value.op == ">>":
            return builder.ashr(lhs, rhs, name="low.shr")
        raise L1CodegenError("unsupported low-ir binop " + value.op)
    if isinstance(value, pcc_low_ir.LowCompare):
        lhs = _low_ir_emit_value(
            builder,
            value.lhs,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        rhs = _low_ir_emit_value(
            builder,
            value.rhs,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        if isinstance(lhs.type, ir.DoubleType) or isinstance(rhs.type, ir.DoubleType):
            if value.op == "!=":
                return builder.fcmp_unordered(value.op, lhs, rhs, name="low.fcmp")
            return builder.fcmp_ordered(value.op, lhs, rhs, name="low.fcmp")
        return builder.icmp_signed(value.op, lhs, rhs, name="low.cmp")
    if isinstance(value, pcc_low_ir.LowSelect):
        cond = _low_ir_emit_value(
            builder,
            value.cond,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        then_value = _low_ir_emit_value(
            builder,
            value.then_value,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        else_value = _low_ir_emit_value(
            builder,
            value.else_value,
            slots,
            runtime,
            functions,
            post_call_error_check,
        )
        return builder.select(cond, then_value, else_value, name="low.select")
    if isinstance(value, pcc_low_ir.LowCallDirect):
        args = []
        for arg in value.args:
            args.append(
                _low_ir_emit_value(
                    builder,
                    arg,
                    slots,
                    runtime,
                    functions,
                    post_call_error_check,
                )
            )
        call = builder.call(functions[value.symbol], args, name="low.call")
        if post_call_error_check is not None:
            post_call_error_check(value.span)
        return call
    if isinstance(value, pcc_low_ir.LowCallRuntime):
        if value.name == "pcc_thread_safepoint" and len(value.args) == 0:
            builder.call(runtime["pcc_thread_safepoint"], [])
            return ir.Constant(_I64, 0)
        args = []
        for arg in value.args:
            args.append(
                _low_ir_emit_value(
                    builder,
                    arg,
                    slots,
                    runtime,
                    functions,
                    post_call_error_check,
                )
            )
        call = builder.call(runtime[value.name], args, name="low.runtime")
        if value.may_raise:
            post_call_error_check(value.span)
        return call
    raise L1CodegenError("unsupported low-ir value " + value.__class__.__name__)


def _low_ir_emit_function_to_llvm(
    low_fn,
    *,
    llvm_module,
    fn,
    runtime,
    functions,
    post_call_error_check,
    emit_thread_safepoints=True,
) -> None:
    llvm_blocks = {}
    for low_block in low_fn.blocks:
        llvm_blocks[low_block.name] = fn.append_basic_block(
            name="low." + low_block.name
        )

    builder = ir.IRBuilder(llvm_blocks[low_fn.blocks[0].name])
    if post_call_error_check is None:
        error_exit = None

        def check_native_error(_span):
            nonlocal error_exit
            if error_exit is None:
                error_exit = fn.append_basic_block(name="low.error.exit")
                error_builder = ir.IRBuilder(error_exit)
                if isinstance(fn.function_type.return_type, ir.VoidType):
                    error_builder.ret_void()
                else:
                    error_builder.ret(ir.Constant(fn.function_type.return_type, 0))
            flag = builder.call(runtime["py_err_occurred"], [], name="low.error.flag")
            failed = builder.icmp_signed("!=", flag, ir.Constant(_I64, 0))
            continuation = fn.append_basic_block(name="low.call.cont")
            builder.cbranch(failed, error_exit, continuation)
            builder.position_at_end(continuation)

        post_call_error_check = check_native_error
    slots = {}
    for name, low_ty in low_fn.locals:
        slot = builder.alloca(_low_ir_llvm_type(low_ty), name=name + ".addr")
        slots[name] = slot
    for idx, pair in enumerate(low_fn.params):
        name, _low_ty = pair
        if name in slots:
            builder.store(fn.args[idx], slots[name])

    for low_block in low_fn.blocks:
        block = llvm_blocks[low_block.name]
        builder.position_at_end(block)
        if emit_thread_safepoints and low_block is low_fn.blocks[0]:
            _emit_thread_safepoint_poll_llvm(builder, llvm_module, fn, runtime)
        for instr in low_block.instrs:
            if isinstance(instr, pcc_low_ir.LowStoreLocal):
                value = _low_ir_emit_value(
                    builder,
                    instr.value,
                    slots,
                    runtime,
                    functions,
                    post_call_error_check,
                )
                builder.store(value, slots[instr.name])
            elif isinstance(instr, pcc_low_ir.LowEval):
                _low_ir_emit_value(
                    builder,
                    instr.value,
                    slots,
                    runtime,
                    functions,
                    post_call_error_check,
                )
        term = low_block.terminator
        if isinstance(term, pcc_low_ir.LowBranch):
            builder.branch(llvm_blocks[term.target])
        elif isinstance(term, pcc_low_ir.LowCondBranch):
            cond = _low_ir_emit_value(
                builder,
                term.cond,
                slots,
                runtime,
                functions,
                post_call_error_check,
            )
            cond = _low_ir_coerce_llvm_value(
                builder,
                cond,
                term.cond.ty,
                pcc_low_ir.LOW_I1,
            )
            builder.cbranch(
                cond,
                llvm_blocks[term.true_target],
                llvm_blocks[term.false_target],
            )
        elif isinstance(term, pcc_low_ir.LowReturn):
            if term.value is None:
                builder.ret_void()
            else:
                value = _low_ir_emit_value(
                    builder,
                    term.value,
                    slots,
                    runtime,
                    functions,
                    post_call_error_check,
                )
                builder.ret(value)
        elif term is None:
            builder.ret(ir.Constant(_low_ir_llvm_type(low_fn.return_ty), 0))
        else:
            raise L1CodegenError("unsupported low-ir terminator")


def _replace_arg_with_none_default(arg):
    return Arg(
        name=arg.name,
        annotation=arg.annotation,
        default=NoneLit(
            span=None,
            ty=NoneType(name="None"),
        ),
        kind=arg.kind,
        has_default=True,
        annotation_contract=arg.annotation_contract,
    )


class UserFunctionLoweringMixin:
    def _try_emit_low_ir_user_function(
        self,
        fd: FuncDef,
        fn: ir.Function,
        *,
        c_abi_sym: str | None,
        box_int_abi: bool,
    ) -> bool:
        if not _low_ir_enabled():
            return False
        # Low-IR direct-symbol resolution has no live module-binding model.
        # Keep a module containing a repeated ``def`` on the normal lowering
        # path, where calls load the current rooted module-global callable.
        if self._duplicate_module_function_names:
            return False
        if c_abi_sym is not None:
            return False
        if box_int_abi:
            return False
        if not self._funcdef_uses_unboxed_typed_int_abi(fd):
            return False

        direct_symbols: dict[str, str] = {}
        for stmt in self.ast_module.body:
            if not isinstance(stmt, FuncDef):
                continue
            if not self._funcdef_uses_unboxed_typed_int_abi(stmt):
                continue
            target_fn = self.functions.get(stmt.name)
            if target_fn is None:
                continue
            direct_symbols[stmt.name] = target_fn.name

        low_fn = _low_ir_lower_typed_int_function(
            fd,
            fn.name,
            direct_symbols,
        )
        if low_fn is None:
            return False

        old_builder = self.builder
        old_current_function = self.current_function
        old_current_func_def = self.current_func_def
        old_global_names = self._current_global_names
        try:
            self.builder = None
            self.current_function = fn
            self.current_func_def = fd
            self._current_global_names = self._collect_explicit_global_names(fd.body)
            functions_by_symbol: dict[str, ir.Function] = {}
            for _display_name, target_fn in self.functions.items():
                functions_by_symbol[target_fn.name] = target_fn
            _low_ir_emit_function_to_llvm(
                low_fn,
                llvm_module=self.module,
                fn=fn,
                runtime=self.runtime,
                functions=functions_by_symbol,
                post_call_error_check=None,
                emit_thread_safepoints=getattr(
                    self,
                    "_thread_safepoints_enabled",
                    False,
                ) and fn.name not in NO_SAFEPOINT_RUNTIME_FUNCTIONS,
            )
        finally:
            self.builder = old_builder
            self.current_function = old_current_function
            self.current_func_def = old_current_func_def
            self._current_global_names = old_global_names

        verify_no_safepoint_runtime_function(fn)

        if os.environ.get("PCC_DEBUG_LOW_IR", "").strip():
            sys.stderr.write(
                "[pcc.low_ir] emitted "
                + str(fd.name)
                + " blocks="
                + str(len(low_fn.blocks))
                + "\n"
            )
        return True

    def _strict_first_cpy_call(self, fn: ir.Function):
        """The first CPython bridge call ``fn`` makes, if any."""
        direct_callee = fn._direct_first_libpython_callee
        if direct_callee:
            return "call @" + direct_callee
        for block in fn.blocks:
            for instr in block.instructions:
                text = str(instr)
                if "call " in text and "@py_cpy_" in text:
                    return text
        return None

    def _strict_stub_user_function_with_cpy_fallback(
        self,
        fn: ir.Function,
        fd: FuncDef,
    ) -> bool:
        """Stub the body of ``fd`` if it needs CPython; see below."""
        return self._strict_stub_function_with_cpy_fallback(fn, fd.name)

    def _strict_stub_function_with_cpy_fallback(
        self,
        fn: ir.Function,
        function_name: str,
    ) -> bool:
        """Replace a deferred libpython-only body with an honest native stub.

        Strict no-libpython compilation must not reject a whole import merely
        because an otherwise-unreached public function still needs CPython.
        Keep the exported function and ABI, but make an attempted call raise a
        stable native NotImplementedError instead of linking libpython or
        returning a fabricated result. A lambda adapter is a function body
        too. Module top-level code is emitted by a separate path and is
        deliberately outside this projection.
        """
        first_cpy_call = self._strict_first_cpy_call(fn)
        if first_cpy_call is None:
            return False

        module_name = self.ast_module.name or "<module>"
        debug_filter = os.environ.get("PCC_DEBUG_STRICT_NOLIB_STUB", "").strip()
        qualified_name = module_name + "." + function_name
        if debug_filter and (debug_filter == "1" or debug_filter in qualified_name):
            sys.stderr.write(
                "[pcc.strict-nolib-stub] "
                + qualified_name
                + ": "
                + first_cpy_call
                + "\n"
            )

        fn.blocks.clear()
        # The strict stub replaces the complete body.  The direct builder is
        # the structured mirror of that body, so retaining it here leaves
        # calls from the discarded CPython-backed implementation reachable in
        # the direct call plane even though canonical LLVM text contains only
        # the native fail-closed stub.
        fn._direct_indexed_builder = None
        fn._direct_indexed_function_cache = None
        fn._direct_first_libpython_callee = ""
        entry = fn.append_basic_block(name="strict.nolib.stub")
        self.builder = ir.IRBuilder(entry)
        self._current_entry_block = entry
        msg = self._pooled_cstr_ptr(
            "no-libpython function unavailable: " + qualified_name,
            ".strict.nolib.msg",
        )
        exc = self.builder.call(
            self.runtime["py_exc_new"],
            [ir.Constant(_I64, 11), msg],
            name=self._fresh("strict.nolib.exc"),
        )
        self.builder.call(self.runtime["py_raise"], [exc])
        self._gc_release(exc)
        return_ty = fn.function_type.return_type
        if isinstance(return_ty, ir.VoidType):
            self.builder.ret_void()
        elif isinstance(return_ty, ir.PointerType):
            self.builder.ret(ir.Constant(return_ty, None))
        else:
            self.builder.ret(self._zero_of(return_ty))
        return True

    def _prologue_mark(self, tag: str) -> None:
        """Sub-function-level marker: the statement marker stayed empty while
        the function marker was set, so the failure is inside the prologue --
        before the first statement is lowered.  Narrow that window."""
        path = ""
        try:
            path = str(os.environ.get("PCC_STMT_PROGRESS_FILE", ""))
        except Exception:
            path = ""
        if not path:
            return
        try:
            s = open(path + ".pro." + str(os.getpid()), "w")
            s.write(str(tag) + "\n")
            s.close()
        except Exception:
            pass

    def _emit_user_function(self, fd: FuncDef) -> None:
        # Function-level progress marker, same technique that localised the
        # failing MODULE: under pcc1 a caught exception carries no traceback
        # (verified) so the site cannot be recovered afterwards -- it has to be
        # written down before the work.  Last value written is where it died.
        _marker = ""
        try:
            _marker = str(os.environ.get("PCC_COMPILE_PROGRESS_FILE", ""))
        except Exception:
            _marker = ""
        if _marker:
            try:
                _s = open(_marker + ".fn." + str(os.getpid()), "w", encoding="utf-8")
                _s.write(str(getattr(self, "_codegen_current_module_name", "")) + " :: " + str(fd.name) + "\n")
                _s.close()
            except Exception:
                pass
        debug_codegen = bool(os.environ.get("PCC_DEBUG_CODEGEN_PHASES"))

        if self._codegen_trace_is_enabled():
            saved_trace_stmt_index = self._codegen_current_stmt_index
            saved_trace_stmt_kind = self._codegen_current_stmt_kind
            saved_trace_expr_kind = self._codegen_current_expr_kind
        else:
            saved_trace_stmt_index = -1
            saved_trace_stmt_kind = ""
            saved_trace_expr_kind = ""

        _func_codegen_log(self, debug_codegen, fd.name, "enter")
        fn = self._funcdef_functions.get(id(fd))
        if fn is None:
            fn = self.functions[fd.name]
        _func_codegen_log(self, debug_codegen, fd.name, "generator check begin")
        # Preserve state needed by nested codegen and diagnostics.
        saved_builder = self.builder
        saved_fn = self.current_function
        saved_fd = self.current_func_def
        saved_import_alias_undo = self._function_import_alias_undo
        saved_entry_block = getattr(self, "_current_entry_block", None)
        saved_try_err_block = getattr(self, "_try_err_block", None)
        saved_cpy_operand_cleanup_block = getattr(
            self,
            "_cpy_operand_cleanup_block",
            None,
        )
        saved_env = self.env
        saved_env_class_hint = self.env_class_hint
        saved_env_class_object_hint = self.env_class_object_hint
        saved_env_list_elem_class_hint = self.env_list_elem_class_hint
        saved_box_int_locals = self._box_int_locals
        saved_exact_int_flags = self._exact_int_env_flags
        saved_planned_exact_int_local_names = self._planned_exact_int_local_names
        saved_planned_object_local_names = self._planned_object_local_names
        saved_ir_builder_flags = self._ir_builder_env_flags
        saved_threading_list_elem_flags = self._threading_list_elem_flags
        saved_cpy_env_flags = dict(self._cpy_env_flags)
        saved_cpy_values = set(self._cpy_values)
        saved_owned_cpy_values = set(getattr(self, "_owned_cpy_values", set()))
        saved_async_body_depth = getattr(self, "_async_body_depth", 0)
        saved_owned_local_names = self._owned_local_names
        saved_owned_local_has_value = self._owned_local_has_value
        saved_owned_local_flag_slots = self._owned_local_flag_slots
        saved_owned_local_flag_allocas = self._owned_local_flag_allocas
        saved_for_target_owned_names = getattr(
            self,
            "_for_target_owned_names",
            set(),
        )
        saved_gc_rooted_local_names = self._gc_rooted_local_names
        saved_gc_rooted_local_order = getattr(self, "_gc_rooted_local_order", [])
        saved_borrowed_gc_rooted_local_names = self._borrowed_gc_rooted_local_names
        saved_pinned_gc_rooted_local_names = self._pinned_gc_rooted_local_names
        saved_except_binding_names = self._except_binding_names
        saved_active_handler_excs = self._active_handler_excs
        saved_container_temp_root_slot_names = getattr(
            self,
            "_container_temp_root_slot_names",
            [],
        )
        saved_current_param_names = self._current_param_names
        saved_lambda_lexical_shadow_names = getattr(
            self,
            "_lambda_lexical_shadow_names",
            set(),
        )
        saved_global_names = self._current_global_names
        saved_loop_stack = self.loop_stack
        saved_class = getattr(self, "current_class", None)
        saved_kind = getattr(self, "current_method_kind", None)
        # Locations inside this body must name this subprogram as their scope;
        # LLVM discards the compile unit if one points at an enclosing one.
        saved_di_scope = self._di_declare_function(
            fn, fd.name, getattr(getattr(fd, "span", None), "line", 0)
        )

        if self._codegen_trace_is_enabled():
            self._codegen_current_stmt_index = -1
            self._codegen_current_stmt_kind = ""
            self._codegen_current_expr_kind = ""
            self._codegen_trace_set_stmt_context(-1, "")
            self._codegen_trace_push(
                "function",
                -1,
                "",
                "",
                self._codegen_trace_span(fd),
            )

        self.current_function = fn
        self.current_func_def = fd
        if self._func_c_abi_export_symbol(fd) is None:
            self._open_python_activation(fn)
        self._function_import_alias_undo = []
        self._try_err_block = None
        self._cpy_operand_cleanup_block = None
        # An exception handler cannot span a Python function boundary.  Keep
        # this codegen-time stack function-local as well: a retained IR value
        # from an outer/nested emission is invalid in ``fn`` and must never be
        # used as the implicit context of a raise generated here.
        self._active_handler_excs = []
        enclosing_class_name = getattr(self, "_hoisted_enclosing_class", {}).get(
            fd.name
        )
        if enclosing_class_name is not None:
            self.current_class = self.class_lowering.classes.get(enclosing_class_name)
            self.current_method_kind = getattr(
                self,
                "_hoisted_enclosing_method_kind",
                {},
            ).get(fd.name, "instance")

        try:
            is_generator = self._funcdef_has_yield_sentinel(fd)
            is_factory = self._funcdef_is_continuation_factory(fd)
            if is_factory:
                if self.current_class is None:
                    raise L1CodegenError("continuation_factory currently requires a method")
                is_generator = False
            if (
                not is_generator
                and not is_factory
                and fd.name not in self._duplicate_module_function_names
            ):
                is_generator = fd.name in self._generator_func_names
            if is_generator:
                _func_codegen_log(
                    self, debug_codegen, fd.name, "generator wrapper begin"
                )
                self._generator_func_names.add(fd.name)
                # Mirror the normal-function reset (~line 1053): the generator
                # path returns early and skips that reset, so each new
                # generator inherits the owned-flag / gc-root caches from the
                # previously-emitted user function (mutated in place — the
                # finally restore at the bottom reassigns the same dict
                # reference). When two sibling generators share a local name
                # (e.g. numpy.distutils.misc_util's general_source_files and
                # general_source_directories_files both carry
                # ``pruned_directories``), the second generator's resume
                # function references the first's alloca, producing an
                # undefined-pointer-value IR that the self backend rejects
                # ("self backend expected pointer value
                # 'pruned_directories.owned.<N>'") and capping the numpy
                # auto-mode diagnostic at 149 IR modules.
                self._owned_local_flag_slots = {}
                self._owned_local_flag_allocas = {}
                self._for_target_owned_names = set()
                self._gc_rooted_local_names = set()
                self._gc_rooted_local_order = []
                self._borrowed_gc_rooted_local_names = set()
                self._pinned_gc_rooted_local_names = set()
                self._except_binding_names = set()
                self._cpy_env_flags = {}
                self._cpy_values = set()
                self._owned_cpy_values = set()
                self._emit_generator_wrapper_function(fd, fn)
                _func_codegen_log(self, debug_codegen, fd.name, "generator wrapper end")
                return

            _func_codegen_log(self, debug_codegen, fd.name, "generator check end")
            c_abi_sym = self._func_c_abi_export_symbol(fd)
            auto_root_borrowed_params = c_abi_sym is None and not getattr(
                self, "_suppress_implicit_gc_roots", False
            )
            box_int_abi = self._funcdef_uses_boxed_int_abi(
                fd,
                c_abi_sym=c_abi_sym,
            )
            if self._try_emit_low_ir_user_function(
                fd,
                fn,
                c_abi_sym=c_abi_sym,
                box_int_abi=box_int_abi,
            ):
                _func_codegen_log(self, debug_codegen, fd.name, "low_ir")
                return

            self._current_global_names = self._collect_explicit_global_names(fd.body)
            binding_plan = collect_function_bindings(self, fd)
            forced_exact_int_names = forced_exact_int_local_names(
                self,
                fd,
                self._current_global_names,
                box_int_abi,
                binding_plan[1],
            )
            forced_exact_int_name_set = set(forced_exact_int_names)
            planned_object_name_set = set(
                mixed_scalar_object_local_names(
                    self,
                    fd,
                    self._current_global_names,
                    binding_plan[1],
                )
            )

            # Pick an entry-block name that can't collide with a parameter
            # or local variable of the same name. LLVM keeps labels in the
            # same namespace as SSA value names, so a function with a
            # parameter literally named ``entry`` would otherwise trigger
            # ``unable to create block named 'entry'`` at parse time.
            param_names = {a.name for a in fd.args}
            entry_label = "entry"
            if "entry" in param_names:
                entry_label = "fn.entry"
                while entry_label in param_names:
                    entry_label += "_"
            entry = fn.append_basic_block(name=entry_label)
            self.builder = ir.IRBuilder(entry)
            self._current_entry_block = entry
            self.env = {}
            self.env_class_hint = {}
            self.env_class_object_hint = {}
            self.env_list_elem_class_hint = {}
            self._threading_list_elem_flags = dict(saved_threading_list_elem_flags)
            self._cpy_env_flags = {}
            self._cpy_values = set()
            self._owned_cpy_values = set()
            self._ir_builder_env_flags = {}
            self._box_int_locals = box_int_abi
            self._exact_int_env_flags = {
                name: True for name in forced_exact_int_names
            }
            self._planned_exact_int_local_names = forced_exact_int_name_set
            self._planned_object_local_names = planned_object_name_set
            self._async_body_depth = saved_async_body_depth + (1 if fd.is_async else 0)
            self.loop_stack = []
            self._owned_local_names = set()
            self._owned_local_has_value = set()
            self._owned_local_flag_slots = {}
            self._owned_local_flag_allocas = {}
            self._for_target_owned_names = set()
            self._gc_rooted_local_names = set()
            self._gc_rooted_local_order = []
            self._borrowed_gc_rooted_local_names = set()
            self._pinned_gc_rooted_local_names = set()
            self._except_binding_names = set()
            self._container_temp_root_slot_names = []

            # Promote each incoming argument to an entry-block alloca so
            # assignments within the function body are uniform. Skip the
            # bare ``*`` separator — it has no IR slot.
            _func_codegen_log(self, debug_codegen, fd.name, "params begin")
            runtime_args = []
            for a in fd.args:
                if a.name != "":
                    runtime_args.append(a)
            current_param_names = set()
            for a in runtime_args:
                current_param_names.add(a.name)
            self._current_param_names = current_param_names
            self._lambda_lexical_shadow_names = set(current_param_names)
            boxed_param_names = set(closure_boxed_parameters(self, fd))
            fn_arg_types = fn.function_type.args
            param_index = 0
            runtime_arg_count = len(runtime_args)
            fn_arg_count = len(fn_arg_types)
            from pcc.frontends.python.codegen.frame_root_groups import (
                allocate_function_root,
                begin_function_root_groups,
            )
            if auto_root_borrowed_params:
                begin_function_root_groups(self, runtime_arg_count)
            from pcc.frontends.python.codegen.param_contract_lowering import (
                emit_parameter_contract_checks,
                parameter_contract_tag,
            )
            # Program functions check builtin-annotated parameters at entry;
            # runtime ports, C ABI exports and freestanding code trust them.
            check_contracts = (
                c_abi_sym is None
                and not getattr(self, "_runtime_port_module", False)
                and not getattr(self, "_freestanding_module", False)
                and fn.name not in getattr(self, "_manual_pointer_abi_functions", ())
            )
            contract_checks = []
            if debug_codegen:
                _func_codegen_log(
                    self,
                    debug_codegen,
                    fd.name,
                    "params counts runtime="
                    + str(runtime_arg_count)
                    + " fn="
                    + str(fn_arg_count)
                    + " fn_args_obj="
                    + str(type(fn.args).__name__),
                )
            while param_index < runtime_arg_count and param_index < fn_arg_count:
                ir_arg = fn.args[param_index]
                ast_arg = runtime_args[param_index]
                ir_ty = fn_arg_types[param_index]
                param_index += 1
                if debug_codegen:
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "param bind "
                        + str(param_index)
                        + " name="
                        + str(ast_arg.name)
                        + " ir_ty="
                        + str(ir_ty),
                    )
                _decl_ir_ty, bind_ty = self._param_ir_and_bind_type(
                    ast_arg,
                    require_annotation=True,
                    owner_name=fd.name,
                    box_int_params=box_int_abi,
                )
                if ast_arg.name in boxed_param_names:
                    initial = self._emit_value_as_pcc_object_or_bridge(
                        ir_arg,
                        bind_ty or DynType(name="dyn"),
                        f"{ast_arg.name}.cell.init",
                    )
                    bind_captured_parameter(
                        self, ast_arg.name, initial,
                        not isinstance(ir_ty, ir.PointerType), auto_root_borrowed_params,
                    )
                    continue
                contract_tag = (
                    parameter_contract_tag(ast_arg, bind_ty, ir_ty)
                    if check_contracts else None
                )
                if contract_tag is not None:
                    contract_checks.append((ir_arg, ast_arg, contract_tag))
                if bind_forced_exact_int_parameter(
                    self,
                    ast_arg,
                    ir_arg,
                    ir_ty,
                    bind_ty,
                ):
                    continue
                slot = None
                if auto_root_borrowed_params and ir_ty == _CSTR and (
                    self._is_object(bind_ty)
                    or (isinstance(bind_ty, IntType) and bind_ty.name == "int")
                ):
                    slot = allocate_function_root(self, f"{ast_arg.name}.addr", True)
                if slot is None:
                    slot = self._alloca_in_entry(ir_ty, name=f"{ast_arg.name}.addr")
                self.builder.store(ir_arg, slot)
                if debug_codegen:
                    try:
                        entry_instr_count = len(fn.blocks[0]._instrs)
                    except AttributeError:
                        entry_instr_count = -1
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "param stored "
                        + str(ast_arg.name)
                        + " entry_instrs="
                        + str(entry_instr_count),
                    )
                self.env[ast_arg.name] = (slot, ir_ty, bind_ty)
                if (
                    getattr(ast_arg, "has_default", False)
                    and ast_arg.default is not None
                ):
                    class_object_hint = self._class_object_hint_for_expr(
                        ast_arg.default
                    )
                    if class_object_hint is not None:
                        self.env_class_object_hint[ast_arg.name] = class_object_hint
                if auto_root_borrowed_params and (
                    self._is_object(bind_ty)
                    or (
                        isinstance(bind_ty, IntType)
                        and bind_ty.name == "int"
                        and isinstance(ir_ty, ir.PointerType)
                    )
                ):
                    self._ensure_borrowed_local_gc_root(ast_arg.name, slot, ir_ty)
                if auto_root_borrowed_params and self._is_valueclass_payload_type(
                    bind_ty
                ):
                    self._ensure_valueclass_payload_gc_roots(
                        ast_arg.name, slot, bind_ty
                    )
                threading_elem_kind = self._threading_list_elem_kind_for_type(bind_ty)
                if threading_elem_kind is not None:
                    self._threading_list_elem_flags[ast_arg.name] = threading_elem_kind
            _func_codegen_log(self, debug_codegen, fd.name, "params end")

            if auto_root_borrowed_params:
                prepare_rebound_object_parameters(self, fd, boxed_param_names)

            # Allocate every non-parameter exact-int local before emitting any
            # branch or loop.  The null value means "not assigned yet" only;
            # all valid incoming scalar values are boxed into this same slot,
            # so a fallthrough/zero-iteration edge can never select a synthetic
            # null in place of an earlier integer binding.
            allocate_forced_exact_int_locals(
                self,
                forced_exact_int_names,
                self._current_global_names,
            )
            prepare_local_boundness(self, fd, binding_plan)
            binding_plan = None
            # A runtime port's function polls at its loop back-edges and its
            # explicit pcc_thread_safepoint calls, not at every entry: the
            # entry poll was a fixed cost on each of the thousands of runtime
            # calls a request makes. The root readers keep theirs
            # (test_freestanding_root_reads). Program code always polls.
            if (not getattr(self, "_runtime_port_module", False)
                    or self.current_function.name in _ENTRY_POLL_RUNTIME_FUNCTIONS):
                self._emit_application_safepoint()
            emit_parameter_contract_checks(self, fd, contract_checks)
            contract_checks = None

            # Emit body.
            # A leading string expression is function metadata, not an
            # executable statement.  ``_emit_native_func_value`` publishes it
            # as ``__doc__`` when a Python function object is materialized;
            # the native body must never allocate/release that literal on
            # entry (and freestanding functions cannot reference the managed
            # string runtime at all).
            body_stmts = fd.body
            if (
                body_stmts
                and isinstance(body_stmts[0], ExprStmt)
                and isinstance(body_stmts[0].expr, StrLit)
            ):
                body_stmts = body_stmts[1:]
            if debug_codegen:
                _func_codegen_log(self, debug_codegen, fd.name, "body len begin")
                _func_codegen_log(
                    self,
                    debug_codegen,
                    fd.name,
                    "body len " + str(len(body_stmts)),
                )
                body_index = 0
                for raw_stmt in body_stmts:
                    span = getattr(raw_stmt, "span", None)
                    loc = ""
                    if span is not None:
                        loc = ":" + str(span.line) + ":" + str(span.col)
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "body raw "
                        + str(body_index)
                        + " "
                        + type(raw_stmt).__name__
                        + loc,
                    )
                    body_index += 1
                _func_codegen_log(self, debug_codegen, fd.name, "body len end")
            _func_codegen_log(self, debug_codegen, fd.name, "body begin")
            if debug_codegen:
                _func_codegen_log(
                    self, debug_codegen, fd.name, "terminated probe begin"
                )
                if self._builder_block_is_terminated():
                    _func_codegen_log(
                        self, debug_codegen, fd.name, "terminated probe true"
                    )
                else:
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "terminated probe false",
                    )
                _func_codegen_log(self, debug_codegen, fd.name, "terminated probe end")
                direct_index = 0
                for direct_stmt in body_stmts:
                    if self._builder_block_is_terminated():
                        _func_codegen_log(
                            self,
                            debug_codegen,
                            fd.name,
                            "direct stmt stop terminated " + str(direct_index),
                        )
                        break
                    try:
                        self._codegen_trace_set_stmt_context(
                            direct_index,
                            type(direct_stmt).__name__,
                        )
                    except Exception:
                        pass
                    span = getattr(direct_stmt, "span", None)
                    loc = ""
                    if span is not None:
                        loc = ":" + str(span.line) + ":" + str(span.col)
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "direct stmt begin "
                        + str(direct_index)
                        + " "
                        + type(direct_stmt).__name__
                        + loc,
                    )
                    self._emit_stmt(direct_stmt)
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "direct stmt end "
                        + str(direct_index)
                        + " "
                        + type(direct_stmt).__name__,
                    )
                    direct_index += 1
            else:
                self._emit_stmts(body_stmts)
            _func_codegen_log(self, debug_codegen, fd.name, "body end")
            if debug_codegen:
                try:
                    entry_instr_count = len(fn.blocks[0]._instrs)
                except AttributeError:
                    entry_instr_count = -1
                _func_codegen_log(
                    self,
                    debug_codegen,
                    fd.name,
                    "post body entry_instrs " + str(entry_instr_count),
                )
                try:
                    first_instr = fn.blocks[0]._instrs[0]
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "post body entry_first " + str(first_instr.text),
                    )
                except (AttributeError, IndexError):
                    _func_codegen_log(
                        self,
                        debug_codegen,
                        fd.name,
                        "post body entry_first <missing>",
                    )

            # If the terminator is missing (body fell through), insert the
            # Python implicit-None return. Pointer-ABI functions must return
            # ``py_None`` here: a null pointer is reserved for the C-API error
            # sentinel and makes successful PyObject_Call users report a
            # spurious failure. Non-pointer typed ABIs retain their historical
            # zero-value fallback to keep otherwise-invalid IR well-formed.
            _func_codegen_log(self, debug_codegen, fd.name, "default return begin")
            if not self._builder_block_is_terminated():
                if isinstance(fn.function_type.return_type, ir.VoidType):
                    self._emit_owned_local_cleanup()
                    self.builder.ret_void()
                elif isinstance(fn.function_type.return_type, ir.PointerType):
                    self._emit_owned_local_cleanup()
                    if (
                        getattr(self, "_freestanding_module", False)
                        and c_abi_sym is not None
                    ):
                        self.builder.ret(
                            ir.Constant(fn.function_type.return_type, None)
                        )
                    else:
                        self.builder.ret(self._emit_none_literal())
                else:
                    self._emit_owned_local_cleanup()
                    self.builder.ret(self._zero_of(fn.function_type.return_type))
            _func_codegen_log(self, debug_codegen, fd.name, "default return end")
            _func_codegen_log(self, debug_codegen, fd.name, "exit")
        except CPythonValueRequired as exc:
            # The stub below replaces the body that holds the CPython value.
            if self._strict_first_cpy_call(fn) is None:
                self._codegen_trace_dump(exc)
                raise
        except BaseException as exc:
            self._codegen_trace_dump(exc)
            raise exc
        finally:
            stubbed = self._strict_stub_user_function_with_cpy_fallback(fn, fd)
            if not stubbed and self._func_c_abi_export_symbol(fd) is None:
                self._instrument_python_activation(fn)
            self.builder = saved_builder
            self._di_restore_scope(saved_di_scope)
            self.current_function = saved_fn
            self.current_func_def = saved_fd
            self._restore_function_import_aliases(self._function_import_alias_undo)
            self._function_import_alias_undo = saved_import_alias_undo
            self._current_entry_block = saved_entry_block
            self._try_err_block = saved_try_err_block
            self._cpy_operand_cleanup_block = saved_cpy_operand_cleanup_block
            self._current_global_names = saved_global_names
            self.env = saved_env
            self.env_class_hint = saved_env_class_hint
            self.env_class_object_hint = saved_env_class_object_hint
            self.env_list_elem_class_hint = saved_env_list_elem_class_hint
            self._threading_list_elem_flags = saved_threading_list_elem_flags
            self._cpy_env_flags = saved_cpy_env_flags
            self._cpy_values = saved_cpy_values
            self._owned_cpy_values = saved_owned_cpy_values
            self._ir_builder_env_flags = saved_ir_builder_flags
            self._box_int_locals = saved_box_int_locals
            self._exact_int_env_flags = saved_exact_int_flags
            self._planned_exact_int_local_names = (
                saved_planned_exact_int_local_names
            )
            self._planned_object_local_names = saved_planned_object_local_names
            self._async_body_depth = saved_async_body_depth
            self._owned_local_names = saved_owned_local_names
            self._owned_local_has_value = saved_owned_local_has_value
            self._owned_local_flag_slots = saved_owned_local_flag_slots
            self._owned_local_flag_allocas = saved_owned_local_flag_allocas
            self._for_target_owned_names = saved_for_target_owned_names
            self._gc_rooted_local_names = saved_gc_rooted_local_names
            self._gc_rooted_local_order = saved_gc_rooted_local_order
            self._borrowed_gc_rooted_local_names = saved_borrowed_gc_rooted_local_names
            self._pinned_gc_rooted_local_names = saved_pinned_gc_rooted_local_names
            self._except_binding_names = saved_except_binding_names
            self._active_handler_excs = saved_active_handler_excs
            self._container_temp_root_slot_names = saved_container_temp_root_slot_names
            self._current_param_names = saved_current_param_names
            self._lambda_lexical_shadow_names = saved_lambda_lexical_shadow_names
            self.loop_stack = saved_loop_stack
            self.current_class = saved_class
            self.current_method_kind = saved_kind
            if self._codegen_trace_is_enabled():
                self._codegen_current_stmt_index = saved_trace_stmt_index
                self._codegen_current_stmt_kind = saved_trace_stmt_kind
                self._codegen_current_expr_kind = saved_trace_expr_kind

        verify_no_safepoint_runtime_function(fn)

    def _emit_hoist_adapter(
        self,
        orig_name: str,
        full_fn: ir.Function,
        entry: dict,
    ) -> ir.Function:
        """Synthesize an adapter ir.Function for a hoisted nested def
        with captures, matching the ORIGINAL arity. The adapter:

        1. Reads each capture from an internal global (populated in
           the outer scope at wrap time via ``_emit_hoist_adapter_caps``).
        2. Calls the full hoisted function with
           ``(original_args..., cap_0, cap_1, ...)``.
        3. Returns the result.

        Stores the capture-globals dict in ``entry`` so the outer
        scope's wrap-site can store into the same globals. Caller is
        the wrap site; it invokes this method which is idempotent
        (re-using the adapter on subsequent references)."""
        cached = entry.get("adapter_ir")
        if cached is not None:
            # Still need to populate capture globals from the outer
            # scope. Emit the stores at the CURRENT builder position.
            for fv in entry["free_names"]:
                gv = entry["capture_globals"][fv]
                cpy_val = self._capture_value_as_cpython(fv)
                if cpy_val is None:
                    continue
                self.builder.store(cpy_val, gv)
            return cached

        arity = entry["original_arity"]
        free_names = entry["free_names"]
        adapter_name = (
            f"user_{self._module_symbol_suffix(self.ast_module.name or 'mod')}"
            f"_{orig_name}_adapter"
        )
        fnty = ir.FunctionType(_CSTR, [_CSTR] * arity)
        existing = self.module.globals.get(adapter_name)
        if isinstance(existing, ir.Function):
            adapter_ir = existing
        else:
            adapter_ir = ir.Function(self.module, fnty, name=adapter_name)
            adapter_ir.linkage = "internal"

        # Create a capture-global per free var (if not already).
        capture_globals: dict = {}
        for fv in free_names:
            gv_name = f".hoist_cap_{orig_name}_{fv}"
            gv = self.module.globals.get(gv_name)
            if gv is None:
                gv = ir.GlobalVariable(self.module, _CSTR, name=gv_name)
                gv.linkage = "internal"
                gv.initializer = ir.Constant(_CSTR, None)
            capture_globals[fv] = gv
        entry["capture_globals"] = capture_globals

        # Emit the adapter body. Save outer builder state.
        saved_builder = self.builder
        # Swap self.builder rather than using a local
        # ``tmp_builder = ir.IRBuilder(...)`` alias: pcc-py self-host's
        # ``_ir_builder_env_flags`` doesn't reliably register local
        # IRBuilder names, so ``tmp_builder.METHOD`` falls through
        # scaffold dispatch into the wrong class. The scaffold dispatch
        # recognizes the leading ``self.builder`` form directly.
        entry_block = adapter_ir.append_basic_block(name="entry")
        self.builder = ir.IRBuilder(entry_block)

        # Load each capture from its global.
        cap_vals = []
        for fv in free_names:
            gv = capture_globals[fv]
            v = self.builder.load(gv, name=f"{fv}.cap")
            cap_vals.append(v)
        # Call the full hoisted function with original args + captures.
        all_args = list(adapter_ir.args) + cap_vals
        ret_ty = full_fn.function_type.return_type
        if isinstance(ret_ty, ir.PointerType):
            result = self.builder.call(full_fn, all_args, name="result")
            self.builder.ret(result)
        elif isinstance(ret_ty, ir.VoidType):
            self.builder.call(full_fn, all_args)
            py_none_gv = declare_runtime_global(self.module, "py_None")
            self.builder.ret(self.builder.load(py_none_gv, name="none"))
        elif isinstance(ret_ty, ir.IntType) and ret_ty.width == 1:
            raw = self.builder.call(full_fn, all_args, name="raw")
            bit = self.builder.zext(raw, _I32, name="b2i32")
            boxed = self.builder.call(
                self.runtime["py_bool_from_bit"],
                [bit],
                name="boxed",
            )
            self.builder.ret(boxed)
        elif isinstance(ret_ty, ir.IntType) and ret_ty.width == 64:
            raw = self.builder.call(full_fn, all_args, name="raw")
            boxed = self.builder.call(
                self.runtime["py_int_from_i64"],
                [raw],
                name="boxed",
            )
            self.builder.ret(boxed)
        else:
            raise NotImplementedError(
                f"capture adapter for return type {ret_ty} not supported"
            )

        # Restore the outer builder.
        self.builder = saved_builder
        entry["adapter_ir"] = adapter_ir

        # Store outer-scope capture values into the globals before the
        # adapter is handed to ``py_cpy_wrap_pcc_Narg``. If a capture
        # isn't in env (e.g. the capture is a top-level user function
        # reference), skip the store — the initializer None will leave
        # it unset, which is wrong but matches the existing hoist's
        # fall-through case.
        for fv in free_names:
            gv = capture_globals[fv]
            cpy_val = self._capture_value_as_cpython(fv)
            if cpy_val is None:
                continue
            self.builder.store(cpy_val, gv)

        return adapter_ir

    def _native_adapter_input_error_block(self, owned_inputs: tuple) -> ir.Block:
        target = self._ensure_fn_err_exit()
        cleanup = self.current_function.append_basic_block(
            name=self._fresh("native.adapter.input.unwind"),
        )
        saved_block = self.builder._block
        self.builder.position_at_end(cleanup)
        for owned in reversed(owned_inputs):
            self._gc_release(owned, "native_adapter_input")
        self.builder.branch(target)
        self.builder.position_at_end(saved_block)
        return cleanup

    def _emit_native_adapter_scalar_from_root(self, source_root, target_ty):
        """Unbox a scalar while the object's authoritative owner is leased."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        # One collector: an address lease is token 0 and its release answers 0.
        token = ir.Constant(_I64, 0)
        self._slot_call_check_status(token, "adapter scalar lease")
        self._try_err_block = self._slot_call_cleanup_block(
            (), target, ((source_root, token),),
        )
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            current = self.builder.load(
                source_root, name=self._fresh("native.adapter.scalar.object"),
            )
            value = marshal.marshal_from_object(
                self.builder, self.module, self.runtime, current, target_ty,
            )
            # A conversion can invoke Python. Select the error edge while
            # its exception is still in TLS, before retiring the lease.
            self._emit_post_call_err_check()
            # One collector: an address lease is token 0 and its release answers 0.
            released = ir.Constant(_I64, 0)
            self._try_err_block = target
            self._cpy_operand_cleanup_block = target
            self._slot_call_check_status(released, "adapter scalar lease release")
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return value

    def _emit_native_aggregate_adapter_body(
        self, adapter_ir, full_fn, original_args, free_names, return_ty, adapter_fd,
    ):
        """Forward a valueclass signature through producer-owned input roots."""
        previous = self._current_try_err_block()
        saved_cpy = self._cpy_operand_cleanup_block
        saved_rooted_names = self._gc_rooted_local_names
        saved_rooted_order = self._gc_rooted_local_order
        saved_owned_flags = self._owned_local_flag_slots
        saved_owned_allocas = self._owned_local_flag_allocas
        saved_alloca_function = self._entry_alloca_insert_before_function
        saved_alloca_index = self._entry_alloca_insert_index
        saved_edge_function = self._entry_inline_edge_anchor_function
        saved_edge_record = self._entry_inline_edge_anchor_record
        self._gc_rooted_local_names = set()
        self._gc_rooted_local_order = []
        self._owned_local_flag_slots = {}
        self._owned_local_flag_allocas = {}
        try:
            # Both ABI parameters borrow the runtime caller's carriers. Store
            # them before registration, then copy from those borrowed slots;
            # never turn a delayed load of either carrier into a new owner.
            borrowed_captures = self._alloca_in_entry(
                _CSTR, name=self._fresh("native.adapter.captures.borrowed"),
            )
            borrowed_args = self._alloca_in_entry(
                _CSTR, name=self._fresh("native.adapter.args.borrowed"),
            )
            self.builder.store(adapter_ir.args[0], borrowed_captures)
            self.builder.store(adapter_ir.args[1], borrowed_args)
            for slot in (borrowed_captures, borrowed_args):
                self._ensure_local_gc_frame_root(
                    self._fresh("native.adapter.parameter"), slot, _CSTR,
                    self._gc_one_slot_borrowed_frame_map(), allow_module=True,
                )

            native_formals = (
                tuple(arg for arg in adapter_fd.args if arg.name != "")
                if adapter_fd is not None else original_args
            )
            native_param_names = (
                tuple(arg.name for arg in native_formals)
                if adapter_fd is not None
                else tuple(arg.name for arg in original_args) + tuple(free_names)
            )
            formal_types = {
                arg.name: arg.annotation or DynType(name="dyn")
                for arg in native_formals
            }
            input_names = tuple(arg.name for arg in original_args) + tuple(free_names)
            full_fn_arg_types = tuple(getattr(full_fn.function_type, "args", ()))
            param_ir_types = {}
            for index, name in enumerate(native_param_names):
                param_ir_ty = getattr(full_fn.args[index], "type", None)
                if param_ir_ty is None and index < len(full_fn_arg_types):
                    param_ir_ty = full_fn_arg_types[index]
                param_ir_types[name] = param_ir_ty

            # Every lexical root is entered before the first fallible copy.
            # The output stays at the bottom until all inputs are disposed.
            output = self._new_slot_call_root("native.adapter.result")
            captures = self._new_slot_call_root("native.adapter.captures")
            args = self._new_slot_call_root("native.adapter.args")
            roots = [output, captures, args]
            input_roots = {}
            for name in input_names:
                root = self._new_slot_call_root("native.adapter.input." + name)
                input_roots[name] = root
                roots.append(root)
            error_exit = self._ensure_fn_err_exit()
            unwind = adapter_ir.append_basic_block(
                name=self._fresh("native.adapter.aggregate.unwind"),
            )
            # Fill this edge after lowering so it includes leaves allocated
            # by unboxing and _call_user. They are entry-initialized even on
            # an earlier failure, and clearing their flags makes err.exit's
            # function-owned cleanup harmless after TLS has been restored.
            self._try_err_block = unwind
            self._cpy_operand_cleanup_block = unwind
            self._slot_call_copy_source(captures, borrowed_captures, borrowed=True)
            self._slot_call_copy_source(args, borrowed_args, borrowed=True)

            forwarded = {}
            for index, name in enumerate(input_names):
                is_capture = index >= len(original_args)
                item_index = index - len(original_args) if is_capture else index
                root = input_roots[name]
                self._slot_call_runtime_call(
                    "py_tuple_get" if is_capture else "py_tuple_get_known",
                    (captures if is_capture else args,), result_slot=root,
                    suffix_args=(ir.Constant(_I64, item_index),),
                )
                if isinstance(param_ir_types[name], ir.PointerType):
                    # Load pointer formals only after every input has been
                    # evaluated and all their counted call leases are held.
                    continue
                target_ty = formal_types.get(name, DynType(name="dyn"))
                if self._is_valueclass_payload_type(target_ty):
                    forwarded[name] = self._emit_valueclass_payload_from_root(
                        root, target_ty,
                    )
                else:
                    forwarded[name] = self._emit_native_adapter_scalar_from_root(
                        root, target_ty,
                    )

            leases = []
            for name in native_param_names:
                if not isinstance(param_ir_types[name], ir.PointerType):
                    continue
                root = input_roots[name]
                self._try_err_block = self._slot_call_cleanup_block(
                    (), unwind, tuple(leases),
                )
                self._cpy_operand_cleanup_block = self._try_err_block
                # One collector: an address lease is token 0 and its release answers 0.
                token = ir.Constant(_I64, 0)
                self._slot_call_check_status(token, "adapter argument lease")
                leases.append((root, token))
            self._try_err_block = self._slot_call_cleanup_block(
                (), unwind, tuple(leases),
            )
            self._cpy_operand_cleanup_block = self._try_err_block
            call_args = []
            for name in native_param_names:
                if isinstance(param_ir_types[name], ir.PointerType):
                    call_args.append(self.builder.load(
                        input_roots[name], name=self._fresh("native.adapter.argument"),
                    ))
                else:
                    call_args.append(forwarded[name])
            ret_ir_ty = full_fn.function_type.return_type
            result = self._call_user(
                full_fn, call_args,
                "" if isinstance(ret_ir_ty, ir.VoidType) else "result",
                result_slot=output if isinstance(ret_ir_ty, ir.PointerType) else None,
                aggregate_result_ty=return_ty,
            )
            # _call_user has published object or aggregate results and
            # selected its exception edge before an input lease is retired.
            while leases:
                root, token = leases.pop()
                # One collector: an address lease is token 0 and its release answers 0.
                released = ir.Constant(_I64, 0)
                self._try_err_block = self._slot_call_cleanup_block(
                    (), unwind, tuple(leases),
                )
                self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_check_status(released, "adapter argument lease release")
            self._try_err_block = unwind
            self._cpy_operand_cleanup_block = unwind

            if isinstance(ret_ir_ty, ir.VoidType):
                none_gv = declare_runtime_global(self.module, "py_None")
                none_value = self.builder.load(none_gv, name=self._fresh("native.adapter.none"))
                self._publish_slot_call_owned(output, none_value, label="adapter None result")
            elif not isinstance(ret_ir_ty, ir.PointerType):
                if self._is_valueclass_payload_type(return_ty):
                    self._emit_valueclass_payload_to_object(
                        result, return_ty, result_slot=output,
                    )
                else:
                    boxed = marshal.marshal_to_object(
                        self.builder, self.module, self.runtime,
                        result, return_ty or DynType(name="dyn"),
                    )
                    self._publish_slot_call_owned(output, boxed, label="adapter scalar result")
                self._emit_post_call_err_check()

            self._emit_owned_valueclass_cleanup()
            self._release_slot_call_roots(tuple(roots[1:]))
            # This emitter still has the enclosing function's env. Clean
            # only the adapter's actual registry, never its lexical names.
            for record in reversed(self._fn_gc_root_slot_registry.get(adapter_ir.name, ())):
                self._emit_gc_frame_leave_for_slot(record[1])
            self.builder.ret(self._take_slot_call_root(output))

            payload_roots = tuple(
                record[2]
                for record in self._fn_valueclass_payload_root_slots.get(adapter_ir.name, ())
                if not record[3]
            )
            cleanup = self._slot_call_cleanup_block(
                payload_roots + tuple(roots), error_exit,
            )
            success_block = self.builder._block
            self.builder.position_at_end(unwind)
            self.builder.branch(cleanup)
            self.builder.position_at_end(success_block)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
            self._gc_rooted_local_names = saved_rooted_names
            self._gc_rooted_local_order = saved_rooted_order
            self._owned_local_flag_slots = saved_owned_flags
            self._owned_local_flag_allocas = saved_owned_allocas
            self._entry_alloca_insert_before_function = saved_alloca_function
            self._entry_alloca_insert_index = saved_alloca_index
            self._entry_inline_edge_anchor_function = saved_edge_function
            self._entry_inline_edge_anchor_record = saved_edge_record

    def _emit_native_func_adapter(
        self,
        orig_name: str,
        full_fn: ir.Function,
        original_args: tuple,
        free_names: tuple[str, ...],
        return_ty: Type | None,
    ) -> ir.Function:
        """Build the generic pcc-native function adapter.

        Runtime function objects always call `entry(captures, args)`.
        The adapter unpacks that generic tuple ABI and forwards into the
        real hoisted FuncDef ABI, then boxes the result back to PyObject*.
        """
        adapter_name = (
            f"user_{self._module_symbol_suffix(self.ast_module.name or 'mod')}"
            f"_{identifier_symbol(orig_name)}_native_adapter"
        )
        # The Python name is a live binding and may be reused by a later
        # ``def``.  The native symbol is the stable identity of this exact
        # FuncDef body, so repeated definitions must not share the legacy
        # name-keyed adapter.
        adapter_fd = self._native_symbol_funcdefs.get(full_fn.name)
        if (
            adapter_fd is not None
            and adapter_fd.name in self._duplicate_module_function_names
        ):
            adapter_name = full_fn.name + "_native_adapter"
        declaration = self._declared_method_adapters.get(adapter_name)
        if declaration is not None and declaration[1] is not full_fn:
            # A checked method call reserved the shared name for another body.
            adapter_name = full_fn.name + "_native_adapter"
            declaration = self._declared_method_adapters.get(adapter_name)
        existing = self.module.globals.get(adapter_name)
        if isinstance(existing, ir.Function) and declaration is None and not existing.is_declaration:
            return existing

        if declaration is not None:
            del self._declared_method_adapters[adapter_name]
        # A module can call its own function through a package that exports it.
        # That call declares the adapter first; this fills the declaration in.
        adapter_ir = existing
        if not isinstance(existing, ir.Function):
            adapter_ty = ir.FunctionType(_CSTR, [_CSTR, _CSTR])
            adapter_ir = ir.Function(self.module, adapter_ty, name=adapter_name)
        self._native_adapter_bodies[adapter_name] = full_fn
        entry = adapter_ir.append_basic_block(name="entry")
        saved_builder = self.builder
        saved_current_function = self.current_function
        saved_entry_block = getattr(self, "_current_entry_block", None)
        saved_try_err_block = self._try_err_block
        self.builder = ir.IRBuilder(entry)
        self.current_function = adapter_ir
        self._current_entry_block = entry
        self._try_err_block = None

        boundary_formals = adapter_fd.args if adapter_fd is not None else original_args
        raw_boundary = isinstance(return_ty, RawPointerType)
        if not raw_boundary:
            for ast_arg in boundary_formals:
                if isinstance(ast_arg.annotation, RawPointerType):
                    raw_boundary = True
                    break
        if (adapter_fd is not None and adapter_fd.manual_pointer_abi
                and full_fn.name in self._manual_pointer_abi_functions):
            # The resolved callee's manual ABI gives Dyn pointer formals and
            # results their raw view. A generic tuple contains Python objects,
            # not caller-owned frame storage. Keep explicitly managed types
            # and the tuple/dict carriers of variadic parameters separate.
            if (isinstance(return_ty, DynType)
                    and isinstance(full_fn.function_type.return_type, ir.PointerType)):
                raw_boundary = True
            native_index = 0
            for formal in adapter_fd.args:
                if formal.name == "":
                    continue
                if (formal.kind not in ("*args", "**kwargs")
                        and isinstance(formal.annotation, DynType)
                        and isinstance(full_fn.args[native_index].type, ir.PointerType)):
                    raw_boundary = True
                native_index += 1
        array_boundary = isinstance(return_ty, ValueArrayType)
        if not array_boundary:
            for ast_arg in boundary_formals:
                if isinstance(ast_arg.annotation, ValueArrayType):
                    array_boundary = True
                    break
        if array_boundary or raw_boundary:
            boundary_message = "pcc.array is unavailable through a dynamic function boundary"
            if raw_boundary:
                boundary_message = "raw pointer ABI is unavailable through a dynamic function boundary"
            msg = self._pooled_cstr_ptr(
                boundary_message,
                ".value.array.dynamic.msg",
            )
            exc = self.builder.call(
                self.runtime["py_exc_new"],
                [ir.Constant(_I64, 3), msg],
                name=self._fresh("value.array.dynamic.exc"),
            )
            self.builder.call(self.runtime["py_raise"], [exc])
            self._gc_release(exc)
            self.builder.ret(ir.Constant(_CSTR, None))
            self.builder = saved_builder
            self.current_function = saved_current_function
            self._current_entry_block = saved_entry_block
            self._try_err_block = saved_try_err_block
            return adapter_ir

        aggregate_boundary = self._is_valueclass_payload_type(return_ty)
        aggregate_formals = adapter_fd.args if adapter_fd is not None else original_args
        if not aggregate_boundary:
            aggregate_boundary = any(
                self._is_valueclass_payload_type(arg.annotation)
                for arg in aggregate_formals if arg.name != ""
            )
        if aggregate_boundary:
            try:
                self._emit_native_aggregate_adapter_body(
                    adapter_ir, full_fn, original_args, free_names, return_ty, adapter_fd,
                )
            finally:
                self.builder = saved_builder
                self.current_function = saved_current_function
                self._current_entry_block = saved_entry_block
                self._try_err_block = saved_try_err_block
            return adapter_ir

        if native_vector_shape(original_args) is not None:
            # Lazily created attributes, not ``self.__dict__``: reading the
            # instance dict moves a native instance's fields into it.
            specs = getattr(self, "_native_vector_specs", None)
            if specs is None:
                specs = {}
                self._native_vector_specs = specs
            specs[adapter_name] = (
                full_fn, original_args, free_names, return_ty, adapter_fd,
            )
        try:
            self._emit_native_adapter_forward(
                full_fn, original_args, free_names, return_ty, adapter_fd,
                lambda i, label: self.builder.call(
                    self.runtime["py_tuple_get_known"],
                    [adapter_ir.args[1], ir.Constant(_I64, i)],
                    name=label,
                ),
                lambda: adapter_ir.args[0],
            )
        finally:
            self.builder = saved_builder
            self.current_function = saved_current_function
            self._current_entry_block = saved_entry_block
            self._try_err_block = saved_try_err_block
        return adapter_ir

    def _native_vector_descriptor(self, adapter, fd) -> Optional[ir.GlobalVariable]:
        """The `{vector entry, shape}` descriptor of a generic adapter.

        The vector entry takes one registered root frame: slot 0 is the
        callable's inner captures tuple, slots 1..arity the arguments. A
        synchronous managed body can borrow directly; otherwise retain each
        input like the tuple adapter's `py_tuple_get_known`. An adapter with
        more formals than a frame has words has none (native_vector_shape);
        the runtime calls it when every formal has its value.
        """
        name = getattr(adapter, "name", None)
        descriptors = getattr(self, "_native_vector_descriptors", None)
        if descriptors is None:
            descriptors = {}
            self._native_vector_descriptors = descriptors
        if name in descriptors:
            return descriptors[name]
        spec = (getattr(self, "_native_vector_specs", None) or {}).get(name)
        if spec is None:
            return None
        full_fn, original_args, free_names, return_ty, adapter_fd = spec
        borrow = _vector_can_forward_borrowed(self, fd, full_fn, original_args, free_names)
        vector_ir = ir.Function(
            self.module, ir.FunctionType(_CSTR, [_CSTR]), name=name + "_vector",
        )
        entry = vector_ir.append_basic_block(name="entry")
        saved_builder = self.builder
        saved_current_function = self.current_function
        saved_entry_block = getattr(self, "_current_entry_block", None)
        saved_try_err_block = self._try_err_block
        self.builder = ir.IRBuilder(entry)
        self.current_function = vector_ir
        self._current_entry_block = entry
        self._try_err_block = None
        try:
            frame = self.builder.bitcast(vector_ir.args[0], _CSTR.as_pointer(), name="vector.frame")

            def load_slot(index: int, label: str) -> ir.Value:
                # The caller's frame stays registered for the whole call, so
                # each read observes any relocation since the previous one.
                slot = self.builder.gep(frame, [ir.Constant(_I64, index)], name=label + ".slot")
                return self.builder.load(slot, name=label)

            def load_arg(index: int, label: str) -> ir.Value:
                value = load_slot(NATIVE_VECTOR_ARGS_SLOT + index, label)
                return value if borrow else self._gc_retain(value, name=label + ".owned")

            self._emit_native_adapter_forward(
                full_fn, original_args, free_names, return_ty, adapter_fd,
                load_arg,
                lambda: load_slot(NATIVE_VECTOR_CAPTURES_SLOT, "vector.captures"),
                borrowed_inputs=borrow,
            )
        finally:
            self.builder = saved_builder
            self.current_function = saved_current_function
            self._current_entry_block = saved_entry_block
            self._try_err_block = saved_try_err_block
        descriptor = self._new_vector_descriptor(name, vector_ir, native_vector_shape(original_args))
        descriptors[name] = descriptor
        return descriptor

    def _load_vector_frame_slot(self, frame, index: int, label: str) -> ir.Value:
        """One word of a vector entry's argument frame, borrowed."""
        slot = self.builder.gep(frame, [ir.Constant(_I64, index)], name=self._fresh(label + ".slot"))
        return self.builder.load(slot, name=self._fresh(label))

    def _emit_vector_body_adapter(self, body_fn, arity: int) -> ir.Function:
        """The tuple adapter of a function whose body is its vector entry.

        The runtime moves the bound arguments into a vector frame. The body
        is recorded as the adapter's vector descriptor, so an exact-arity
        call enters it directly.
        """
        adapter = ir.Function(
            self.module, ir.FunctionType(_CSTR, [_CSTR, _CSTR]), name=body_fn.name + "_tuple",
        )
        adapter.linkage = "internal"
        builder = ir.IRBuilder(adapter.append_basic_block(name="entry"))
        builder.ret(builder.call(
            self.runtime["py_func_vector_tuple_entry"],
            [body_fn.bitcast(_CSTR), adapter.args[0], adapter.args[1], ir.Constant(_I64, arity)],
            name="vector.result",
        ))
        descriptors = getattr(self, "_native_vector_descriptors", None)
        if descriptors is None:
            descriptors = {}
            self._native_vector_descriptors = descriptors
        descriptors[adapter.name] = self._new_vector_descriptor(adapter.name, body_fn, arity)
        return adapter

    def _new_vector_descriptor(self, name: str, entry_fn, shape: int) -> ir.GlobalVariable:
        """The static `{vector entry, shape}` words a function object points at."""
        descriptor_ty = ir.LiteralStructType([_CSTR, _I64])
        descriptor = ir.GlobalVariable(self.module, descriptor_ty, name=name + ".vector.desc")
        descriptor.linkage = "internal"
        descriptor.global_constant = True
        descriptor.initializer = ir.Constant(
            descriptor_ty, [entry_fn.bitcast(_CSTR), ir.Constant(_I64, shape)],
        )
        return descriptor

    def _emit_native_adapter_forward(
        self, full_fn, original_args, free_names, return_ty, adapter_fd,
        load_arg, load_captures, borrowed_inputs=False,
    ) -> None:
        """Unpack, marshal and forward an adapter's inputs; box the result.

        ``load_arg`` supplies an owner unless the vector entry proved its
        frame can lend every input. Captures are then lent as well.
        """
        forwarded: list[ir.Value] = []
        owned_inputs: list[ir.Value] = []
        full_fn_arg_types = tuple(getattr(full_fn.function_type, "args", ()))
        native_param_names = (
            tuple(arg.name for arg in adapter_fd.args if arg.name != "")
            if adapter_fd is not None
            else tuple(arg.name for arg in original_args) + tuple(free_names)
        )
        for i, ast_arg in enumerate(original_args):
            native_index = native_param_names.index(ast_arg.name)
            param_ir_ty = getattr(full_fn.args[native_index], "type", None)
            if param_ir_ty is None and native_index < len(full_fn_arg_types):
                param_ir_ty = full_fn_arg_types[native_index]
            if ast_arg.kind == "*args":
                arg_obj = load_arg(i, f"arg.varargs.{i}")
                if not borrowed_inputs:
                    owned_inputs.append(arg_obj)
                if isinstance(param_ir_ty, ir.PointerType):
                    forwarded.append(arg_obj)
                else:
                    self._try_err_block = self._native_adapter_input_error_block(tuple(owned_inputs))
                    forwarded.append(
                        marshal.marshal_from_object(
                            self.builder,
                            self.module,
                            self.runtime,
                            arg_obj,
                            ast_arg.annotation or DynType(name="dyn"),
                        )
                    )
                continue
            arg_obj = load_arg(i, f"arg.{i}")
            if not borrowed_inputs:
                owned_inputs.append(arg_obj)
            target_ty = ast_arg.annotation or DynType(name="dyn")
            if isinstance(param_ir_ty, ir.PointerType):
                forwarded.append(arg_obj)
            else:
                self._try_err_block = self._native_adapter_input_error_block(tuple(owned_inputs))
                payload = self._emit_object_to_valueclass_payload(
                    arg_obj,
                    target_ty,
                )
                if payload is not None:
                    forwarded.append(payload)
                else:
                    value = marshal.marshal_from_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        arg_obj,
                        target_ty,
                    )
                    if (isinstance(param_ir_ty, ir.IntType) and isinstance(value.type, ir.IntType)
                            and 1 < param_ir_ty.width < value.type.width):
                        # The C width that c_abi_typed_export gave the parameter.
                        value = self.builder.trunc(value, param_ir_ty, name="arg.narrow")
                    forwarded.append(value)

        for i, _fv in enumerate(free_names):
            if borrowed_inputs:
                # The proof admits only pointer formals, so nothing below
                # converts or releases this word.
                item = self.builder.gep(
                    load_captures(),
                    [ir.Constant(_I64, PYTUPLEOBJECT_ITEMS_OFFSET + i * C_POINTER_SIZE)],
                    name=f"cap.{i}.slot",
                )
                item = self.builder.bitcast(item, _CSTR.as_pointer())
                forwarded.append(self.builder.load(item, name=f"cap.{i}"))
                continue
            cap_obj = self.builder.call(
                self.runtime["py_tuple_get"],
                [load_captures(), ir.Constant(_I64, i)],
                name=f"cap.{i}",
            )
            owned_inputs.append(cap_obj)
            arg_index = native_param_names.index(_fv)
            param_ir_ty = getattr(full_fn.args[arg_index], "type", None)
            if param_ir_ty is None and arg_index < len(full_fn_arg_types):
                param_ir_ty = full_fn_arg_types[arg_index]
            if isinstance(param_ir_ty, ir.PointerType):
                forwarded.append(cap_obj)
            else:
                self._try_err_block = self._native_adapter_input_error_block(tuple(owned_inputs))
                forwarded.append(
                    marshal.marshal_from_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        cap_obj,
                        DynType(name="dyn"),
                    )
                )

        # Captures are inserted before a bare keyword-only separator by the
        # hoister. Bind user arguments in source signature order, then place
        # user values and captures into the exact native definition's order.
        forwarded_names = tuple(arg.name for arg in original_args) + tuple(free_names)
        forwarded = [forwarded[forwarded_names.index(name)] for name in native_param_names]
        ret_ty = full_fn.function_type.return_type
        if isinstance(ret_ty, ir.VoidType):
            self.builder.call(full_fn, forwarded)
            for owned in owned_inputs:
                self._gc_release(owned, "native_adapter_input")
            self._try_err_block = None
            marshal.emit_null_return_if_raised(self.builder, self.runtime, self.current_function)
            none_gv = declare_runtime_global(self.module, "py_None")
            self.builder.ret(self.builder.load(none_gv, name="none"))
        else:
            result = self.builder.call(full_fn, forwarded, name="result")
            for owned in owned_inputs:
                self._gc_release(owned, "native_adapter_input")
            self._try_err_block = None
            if isinstance(ret_ty, ir.PointerType):
                self.builder.ret(result)
            else:
                marshal.emit_null_return_if_raised(self.builder, self.runtime, self.current_function)
                if isinstance(ret_ty, ir.IntType) and 8 < ret_ty.width < 64 and isinstance(return_ty, IntType):
                    # The C width that c_abi_typed_export gave the result.
                    result = self.builder.sext(result, _I64, name="result.wide")
                boxed = self._emit_valueclass_payload_to_object(
                    result,
                    return_ty or DynType(name="dyn"),
                    consume_fields=True,
                )
                if boxed is None:
                    boxed = marshal.marshal_to_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        result,
                        return_ty or DynType(name="dyn"),
                    )
                self.builder.ret(boxed)

    def _emit_async_native_func_value_adapter(
        self,
        orig_name: str,
        body_adapter: ir.Function,
        code: ir.Value,
    ) -> ir.Function:
        """Build a PyFunc entry for async function values.

        Direct async calls are lowered to ``py_coroutine_new_resumable`` at the
        call site. When an async function is first-class (for example through
        ``functools.partial``), the PyFunc entry itself must return that
        coroutine shell instead of running the async body immediately.
        """
        native_suffix = "_native_adapter"
        if body_adapter.name.endswith(native_suffix):
            adapter_name = (
                body_adapter.name[: -len(native_suffix)]
                + "_async_value_adapter"
            )
        else:
            adapter_name = body_adapter.name + "_async_value_adapter"
        existing = self.module.globals.get(adapter_name)
        if isinstance(existing, ir.Function):
            return existing

        adapter_ty = ir.FunctionType(_CSTR, [_CSTR, _CSTR])
        adapter_ir = ir.Function(self.module, adapter_ty, name=adapter_name)
        entry = adapter_ir.append_basic_block(name="entry")
        saved_builder = self.builder
        self.builder = ir.IRBuilder(entry)
        runner = self.builder.bitcast(
            body_adapter,
            _CSTR,
            name=f"{orig_name}.async.runner",
        )
        coro = self.builder.call(
            self.runtime["py_coroutine_new_resumable"],
            [
                code,
                runner,
                adapter_ir.args[0],
                adapter_ir.args[1],
            ],
            name=f"{orig_name}.async.value.coro",
        )
        self.builder.ret(coro)
        self.builder = saved_builder
        return adapter_ir

    def _emit_class_cell_root(self, expr, label):
        """Read ``__class__`` of a module-scope class into an operand root.

        The class cell is no local or global slot, and the read checks that
        the class body has filled it.
        """
        previous = self._current_try_err_block()
        saved_cpy = self._cpy_operand_cleanup_block
        output = self._new_slot_call_root(label + ".class.cell")
        self._try_err_block = self._slot_call_cleanup_block(
            (output,), previous if previous is not None else self._ensure_fn_err_exit(),
        )
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            self._emit_defining_class_into(output, self.current_class, expr.span)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_class_namespace_name_root(self, expr, label):
        """Read an exact active class binding from its live namespace owner.

        A cached class-global slot is only a compile-time binding identity.
        Its contents are never used as the value or as an owning GC source.
        """
        context = getattr(self, "_class_namespace_context", None)
        if context is None or not isinstance(expr, Name):
            return None
        owner_function, namespace_root, bindings, outer_env = context[:4]
        if owner_function is not self.current_function:
            return None
        binding = bindings.get(expr.ident)
        entry = self.env.get(expr.ident)
        prepared = len(context) > 4 and context[4]
        if prepared and binding is None and (
                expr.ident in context[5] or "." in expr.ident
                or expr.ident.startswith(BLOCK_NAME_PREFIX)):
            # A global or nonlocal of the class body, a temporary of the
            # lowering, or a name that class_body_statements gave to a
            # statement's function.
            return None
        if prepared and binding is None:
            # A prepared mapping can supply names through __missing__ or
            # override a global/builtin. LOAD_NAME must ask it first even
            # when no earlier STORE_NAME established a cached binding.
            binding = (None if entry is None else entry[0], expr.ident)
        elif binding is None or entry is None or binding[0] is not entry[0]:
            return None

        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        output = self._new_slot_call_root(label + ".class.name")
        output_cleanup = self._slot_call_cleanup_block((output,), target)
        self._try_err_block = output_cleanup
        self._cpy_operand_cleanup_block = output_cleanup
        try:
            if binding[1] is None:
                # Synthetic factory captures are explicit owning roots whose
                # lexical lifetime is the surrounding class-definition body.
                self._slot_call_copy_source(output, binding[0], False, expr.span)
                return output

            key = self._emit_slot_call_operand(
                StrLit(span=expr.span, ty=StrType(name="str"), value=binding[1]),
                label + ".class.key",
            )
            cleanup = self._slot_call_cleanup_block((output, key), target)
            lookup_error = self.current_function.append_basic_block(
                self._fresh("class.name.lookup.error"),
            )
            done = self.current_function.append_basic_block(self._fresh("class.name.done"))
            self._try_err_block = lookup_error
            self._cpy_operand_cleanup_block = lookup_error
            # LOAD_NAME is the mapping's own subscript: an exact dict miss
            # raises KeyError like any other mapping. py_obj_getitem's silent
            # NULL would reach the KeyError match below with no exception.
            self._slot_call_runtime_call(
                "py_obj_subscript", (namespace_root, key),
                result_slot=output, span=expr.span,
            )
            self._guard_cpy_value_not_null(self.builder.load(output))
            self._release_slot_call_roots((key,))
            self.builder.branch(done)

            self.builder.position_at_end(lookup_error)
            self._try_err_block = cleanup
            self._cpy_operand_cleanup_block = cleanup
            # This is an implementation catch of builtin KeyError, not a
            # user-written except expression subject to lexical shadowing.
            missing = object()
            saved_key_env = self.env.pop("KeyError", missing)
            saved_key_global = self._module_globals.pop("KeyError", missing)
            try:
                matches = self._emit_exception_class_match(
                    Name(span=expr.span, ty=DynType(name="dyn"), ident="KeyError"),
                )
            finally:
                if saved_key_env is not missing:
                    self.env["KeyError"] = saved_key_env
                if saved_key_global is not missing:
                    self._module_globals["KeyError"] = saved_key_global
            fallback = self.current_function.append_basic_block(self._fresh("class.name.fallback"))
            self.builder.cbranch(
                self.builder.icmp_signed("!=", matches, ir.Constant(_I64, 0)),
                fallback, cleanup,
            )
            self.builder.position_at_end(fallback)
            self.builder.call(self.runtime["py_clear_exception"], [])
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [self._as_gc_ptr(output), ir.Constant(_CSTR, None)],
            )
            self._release_slot_call_roots((key,))
            self._try_err_block = output_cleanup
            self._cpy_operand_cleanup_block = output_cleanup
            saved_binding = self.env.pop(expr.ident, missing)
            saved_context = self._class_namespace_context
            self._class_namespace_context = None
            if expr.ident in outer_env:
                self.env[expr.ident] = outer_env[expr.ident]
            try:
                known = (
                    expr.ident in self.env or expr.ident in self._module_globals
                    or expr.ident in self.functions
                    or expr.ident in getattr(self.class_lowering, "classes", {})
                    or expr.ident in getattr(self, "_native_module_aliases", {})
                    or expr.ident in getattr(self, "_native_module_constant_bindings", {})
                    or self._name_returns_native_builtin_callable_value(expr.ident)
                    or self._native_builtin_value_for_name(expr.ident) is not None
                    or self._name_is_builtin_value(expr.ident)
                    or builtin_exc_tag_or_missing(expr.ident) >= 0
                    or expr.ident in ("Ellipsis", "__name__", "__file__", "__package__")
                )
                if known:
                    value = self._emit_slot_call_operand(expr, label + ".outer")
                    self._try_err_block = self._slot_call_cleanup_block((value,), output_cleanup)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    status = self._emit_root_slot_move(
                        output,
                        value,
                    )
                    self._slot_call_check_status(status, "class name fallback move", expr.span)
                    self._release_slot_call_roots((value,))
                else:
                    # Unknown module names still perform the ordinary dynamic
                    # global lookup, but publish its NEW owner before checking.
                    class_name_module = self.ast_module.name or "__main__"
                    value = self._emit_module_attr_get(
                        class_name_module,
                        expr.ident,
                        self._pooled_cstr_ptr(class_name_module, ".class.name.module"),
                        self._attr_name_ptr(expr.ident),
                    )
                    self._publish_slot_call_owned(output, value, label="class name global lookup")
                    absent = self.builder.icmp_unsigned(
                        "==", self.builder.load(output), ir.Constant(_CSTR, None),
                    )
                    missing_name = self.current_function.append_basic_block(self._fresh("class.name.missing"))
                    found = self.current_function.append_basic_block(self._fresh("class.name.global.found"))
                    self.builder.cbranch(absent, missing_name, found)
                    self.builder.position_at_end(missing_name)
                    self._emit_builtin_exception_and_branch(
                        "NameError", "name '" + expr.ident + "' is not defined", expr.span, about=expr.ident,
                    )
                    self.builder.position_at_end(found)
            finally:
                self._class_namespace_context = saved_context
                if saved_binding is missing:
                    self.env.pop(expr.ident, None)
                else:
                    self.env[expr.ident] = saved_binding
            self._try_err_block = output_cleanup
            self._cpy_operand_cleanup_block = output_cleanup
            self._emit_post_call_err_check(expr.span)
            self.builder.branch(done)
            self.builder.position_at_end(done)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output


    def _emit_native_func_default_root(self, expr: Expr):
        """Keep an ordinary native default owned until signature insertion.

        Inherited dataclass values keep their declaration lookup owner until
        insertion too. Value payloads and CPython bridges retain their explicit
        producers below.
        """
        if self._expr_looks_cpython(expr):
            return None
        if (
            isinstance(expr, Call)
            and isinstance(expr.func, Name)
            and (
                (expr.func.ident == "__pcc_dataclass_inherited_factory__"
                 and expr.span.file == "<pcc-dataclass-factory>")
                or (expr.func.ident == "__pcc_dataclass_inherited_default__"
                    and expr.span.file == "<pcc-dataclass-default>")
            )
            and len(expr.args) == 2
        ):
            return self._emit_inherited_dataclass_default_root(expr)
        old_prefer_native = self._prefer_native_callable_values
        self._prefer_native_callable_values = True
        try:
            return self._emit_slot_call_operand(expr, "func.default")
        finally:
            self._prefer_native_callable_values = old_prefer_native

    def _emit_inherited_dataclass_default_root(self, expr):
        """Resolve declaration metadata without surrendering its owner."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        result = self._new_slot_call_root("dataclass.inherited.default")
        self._try_err_block = self._slot_call_cleanup_block((result,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        base = self._emit_slot_call_operand(expr.args[0], "dataclass.base")
        defaults = self._new_slot_call_root("dataclass.base.declaration")
        cleanup = self._slot_call_cleanup_block((result, base, defaults), target)
        self._try_err_block = cleanup
        self._cpy_operand_cleanup_block = cleanup
        try:
            # Declaration ownership survives ordinary class-attribute,
            # __init__, and function __defaults__ rebinding. Do not infer
            # dataclass fields from the live callable's signature.
            status = self.builder.call(
                self.runtime["py_class_read_namespace_slots"],
                [self._as_gc_ptr(base), self._attr_name_ptr("__pcc_dataclass_defaults__"),
                 self._as_gc_ptr(defaults)],
            )
            self._slot_call_note_published(defaults)
            self._slot_call_check_status(status, "dataclass declaration lookup", expr.span)
            self._emit_attribute_error_if_null(
                self.builder.load(defaults), "__pcc_dataclass_defaults__", expr.span,
            )
            status = self.builder.call(
                self.runtime["py_func_copy_default_slots"],
                [self._as_gc_ptr(defaults), self._emit_expr_as_i64(expr.args[1]), self._as_gc_ptr(result)],
            )
            self._slot_call_note_published(result)
            self._slot_call_check_status(status, "dataclass inherited value", expr.span)
            self._guard_cpy_value_not_null(self.builder.load(result))
            self._release_slot_call_roots((base, defaults))
            self._try_err_block = self._slot_call_cleanup_block((result,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            return result
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_native_func_default_object(self, expr: Expr) -> ir.Value:
        # The dataclass capture caller still consumes one immediate raw owner.
        # Signature construction keeps the authoritative root instead.
        native_root = self._emit_native_func_default_root(expr)
        if native_root is not None:
            return self._take_slot_call_root(native_root)
        valueclass_payload = self._maybe_emit_valueclass_constructor_payload(
            getattr(expr, "ty", None),
            expr,
        )
        if valueclass_payload is not None:
            boxed_valueclass = self._emit_valueclass_payload_to_object(
                valueclass_payload,
                expr.ty,
                consume_fields=True,
            )
            if boxed_valueclass is not None:
                return boxed_valueclass
        old_prefer_native = self._prefer_native_callable_values
        self._prefer_native_callable_values = True
        try:
            raw = self._emit_expr(expr)
        finally:
            self._prefer_native_callable_values = old_prefer_native
        if raw in self._cpy_values:
            return self._emit_value_as_pcc_object_or_bridge(
                raw,
                expr.ty,
                "func.default.bridge",
            )
        return marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            raw,
            expr.ty,
        )

    def _emit_native_func_signature(self, original_args: tuple) -> ir.Value:
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        result_root = self._new_slot_call_root("func.signature.result")
        result_cleanup = self._slot_call_cleanup_block((result_root,), target)
        self._try_err_block = result_cleanup
        self._cpy_operand_cleanup_block = result_cleanup
        static_words = self._static_native_func_signature_words(original_args)
        if static_words is not None:
            try:
                sig = self._emit_static_aggregate_words(static_words, "func.sig")
                self._publish_slot_call_owned(result_root, sig, label="native signature")
                self._emit_post_call_err_check()
                self._guard_cpy_value_not_null(self.builder.load(result_root))
                return self._take_slot_call_root(result_root)
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        n = len(original_args)
        names = self.builder.call(
            self.runtime["py_tuple_new"],
            [ir.Constant(_I64, n)],
            name=self._fresh("func.sig.names"),
        )
        kinds = self.builder.call(
            self.runtime["py_tuple_new"],
            [ir.Constant(_I64, n)],
            name=self._fresh("func.sig.kinds"),
        )
        has_defaults = self.builder.call(
            self.runtime["py_tuple_new"],
            [ir.Constant(_I64, n)],
            name=self._fresh("func.sig.has_defaults"),
        )
        defaults = self.builder.call(
            self.runtime["py_tuple_new"],
            [ir.Constant(_I64, n)],
            name=self._fresh("func.sig.defaults"),
        )

        signature_error_target = self._current_try_err_block()
        signature_cleanup_target = signature_error_target
        if signature_cleanup_target is None:
            signature_cleanup_target = self._ensure_fn_err_exit()
        # Each tuple has one construction owner. Pin that owner while defaults
        # can invoke user code; centralized unwind drops partial tuple cells too.
        tuple_cleanup = self._make_cpy_operand_cleanup_block(
            (), (), signature_cleanup_target, "func.signature.tuples.unwind",
            pinned_pcc=((defaults, True), (has_defaults, True), (kinds, True), (names, True)),
        )
        self._try_err_block = tuple_cleanup
        self._cpy_operand_cleanup_block = tuple_cleanup
        try:
            self._emit_post_call_err_check()
            for value in (names, kinds, has_defaults, defaults):
                self._guard_cpy_value_not_null(value)
            for i, ast_arg in enumerate(original_args):
                default_root = None
                has_default = bool(
                    getattr(ast_arg, "has_default", False)
                    and getattr(ast_arg, "default", None) is not None
                )
                if has_default:
                    default_expr = ast_arg.default
                    is_factory = (
                        isinstance(default_expr, Call)
                        and isinstance(default_expr.func, Name)
                        and default_expr.func.ident == "__pcc_dataclass_factory_default__"
                        and default_expr.span.file == "<pcc-dataclass-factory>"
                        and len(default_expr.args) == 1
                        and not default_expr.kwargs
                    )
                    if is_factory:
                        default_expr = default_expr.args[0]
                    default_root = self._emit_native_func_default_root(default_expr)
                    if default_root is not None:
                        self._try_err_block = self._slot_call_cleanup_block(
                            (default_root,), tuple_cleanup,
                        )
                        self._cpy_operand_cleanup_block = self._try_err_block
                    else:
                        default_obj = self._emit_native_func_default_object(default_expr)
                        default_is_owned = self._value_is_owned_object(default_obj) or self._container_store_temp_needs_release(
                            default_expr,
                            default_expr.ty,
                            self._expr_looks_cpython(default_expr),
                        )
                else:
                    is_factory = False
                    default_obj = self._emit_none_literal()
                    default_is_owned = True
                name_obj = self._emit_str_literal(ast_arg.name)
                kind_obj = self.builder.call(
                    self.runtime["py_int_from_i64"],
                    [ir.Constant(_I64, _PCC_FUNC_KIND.get(ast_arg.kind, 0))],
                    name=self._fresh("func.sig.kind"),
                )
                if is_factory:
                    has_default_obj = self.builder.call(
                        self.runtime["py_int_from_i64"],
                        [ir.Constant(_I64, 2)],
                        name=self._fresh("func.sig.factory"),
                    )
                else:
                    has_default_obj = self.builder.call(
                        self.runtime["py_bool_from_bit"],
                        [ir.Constant(_I32, 1 if has_default else 0)],
                        name=self._fresh("func.sig.has_default"),
                    )
                self.builder.call(
                    self.runtime["py_tuple_set_item"],
                    [names, ir.Constant(_I64, i), name_obj],
                )
                self.builder.call(
                    self.runtime["py_tuple_set_item"],
                    [kinds, ir.Constant(_I64, i), kind_obj],
                )
                self.builder.call(
                    self.runtime["py_tuple_set_item"],
                    [has_defaults, ir.Constant(_I64, i), has_default_obj],
                )
                if default_root is not None:
                    self._gc_release(name_obj)
                    self._gc_release(kind_obj)
                    self._gc_release(has_default_obj)
                    self._slot_call_runtime_call(
                        "py_tuple_set_item", (default_root,),
                        suffix_args=(defaults, ir.Constant(_I64, i)),
                        argument_order=(1, 2, 0), span=default_expr.span,
                    )
                    self._release_slot_call_roots((default_root,))
                    self._try_err_block = tuple_cleanup
                    self._cpy_operand_cleanup_block = tuple_cleanup
                else:
                    self.builder.call(
                        self.runtime["py_tuple_set_item"],
                        [defaults, ir.Constant(_I64, i), default_obj],
                    )
                    self._gc_release(name_obj)
                    self._gc_release(kind_obj)
                    self._gc_release(has_default_obj)
                    if default_is_owned:
                        self._gc_release(default_obj)

            sig = self.builder.call(
                self.runtime["py_tuple_new"],
                [ir.Constant(_I64, 5)],
                name=self._fresh("func.sig"),
            )
            self._publish_slot_call_owned(result_root, sig, label="native signature")
            self._emit_post_call_err_check()
            self._guard_cpy_value_not_null(self.builder.load(result_root))
            # One collector: an address lease is token 0 and its release answers 0.
            token = ir.Constant(_I64, 0)
            self._slot_call_check_status(token, "signature fill lease")
            self._try_err_block = self._slot_call_cleanup_block(
                (), tuple_cleanup, ((result_root, token),),
            )
            self._cpy_operand_cleanup_block = self._try_err_block
            sig = self.builder.load(result_root, name=self._fresh("func.signature.current"))
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [
                    sig,
                    ir.Constant(_I64, 0),
                    self._emit_str_literal(_PCC_FUNC_SIGNATURE_MAGIC),
                ],
            )
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [sig, ir.Constant(_I64, 1), names],
            )
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [sig, ir.Constant(_I64, 2), kinds],
            )
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [sig, ir.Constant(_I64, 3), has_defaults],
            )
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [sig, ir.Constant(_I64, 4), defaults],
            )
            # One collector: an address lease is token 0 and its release answers 0.
            released = ir.Constant(_I64, 0)
            self._try_err_block = tuple_cleanup
            self._cpy_operand_cleanup_block = tuple_cleanup
            self._slot_call_check_status(released, "signature fill lease release")
            self._gc_release(defaults)
            self._gc_release(has_defaults)
            self._gc_release(kinds)
            self._gc_release(names)
            self._try_err_block = result_cleanup
            self._cpy_operand_cleanup_block = result_cleanup
            return self._take_slot_call_root(result_root)

        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    _STATIC_DEFAULT_TYPES = {
        IntLit: IntType, UnaryOp: IntType, StrLit: StrType,
        NoneLit: NoneType, BoolLit: BoolType,
    }

    def _static_native_func_default_word(self, expr):
        """Descriptor leaf for a constant default whose type is its own, or None."""
        natural = self._STATIC_DEFAULT_TYPES.get(type(expr))
        if natural is None:
            return None
        ty = getattr(expr, "ty", None)
        if ty is not None and not isinstance(ty, natural):
            return None
        word = self._static_literal_object_constant(expr)
        if word is None:
            word = self._static_singleton_marker(expr)
        return word

    def _static_native_func_signature_words(self, original_args: tuple):
        """Descriptor words for a signature whose defaults are all constants.

        Same five-tuple as the general path: magic, names, kinds, has-default
        flags and defaults. A dataclass factory or any other default keeps
        the general path, which evaluates it at definition time.
        """
        if os.environ.get("PCC_STATIC_AGGREGATE", "1") in ("0", "off", "no"):
            return None

        def word(value: int):
            return ir.Constant(_I64, value).inttoptr(_CSTR)

        names, kinds, flags, defaults = [], [], [], []
        for ast_arg in original_args:
            if (
                getattr(ast_arg, "has_default", False)
                and getattr(ast_arg, "default", None) is not None
            ):
                default = self._static_native_func_default_word(ast_arg.default)
                if default is None:
                    return None
                flags.append(word(14))
                defaults.append(default)
            else:
                flags.append(word(12))
                defaults.append(word(10))
            names.append(self._emit_str_literal(ast_arg.name).bitcast(_CSTR))
            kinds.append(word((_PCC_FUNC_KIND.get(ast_arg.kind, 0) << 1) | 1))
        count = word((len(original_args) << 1) | 1)
        words = [word(4), word((5 << 1) | 1),
                 self._emit_str_literal(_PCC_FUNC_SIGNATURE_MAGIC).bitcast(_CSTR)]
        for part in (names, kinds, flags, defaults):
            words.extend((word(4), count))
            words.extend(part)
        return words

    def _native_func_signature_has_defaults(self, original_args: tuple) -> bool:
        for ast_arg in original_args:
            if (
                getattr(ast_arg, "has_default", False)
                and getattr(ast_arg, "default", None) is not None
            ):
                return True
        return False

    def _native_func_signature_cache_name(self, key: str) -> str:
        safe = []
        for ch in key:
            if ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9"):
                safe.append(ch)
            else:
                safe.append("_")
        return "__pcc_native_func_sig_cache_" + "".join(safe)

    def _emit_cached_native_func_signature(
        self,
        original_args: tuple,
        cache_key: str,
    ) -> ir.Value:
        if self._native_func_signature_has_defaults(original_args):
            return self._emit_native_func_signature(original_args)

        cache_name = self._native_func_signature_cache_name(cache_key)
        existing = self.module.globals.get(cache_name)
        if isinstance(existing, ir.GlobalVariable):
            cache_gv = existing
        else:
            cache_gv = ir.GlobalVariable(self.module, _CSTR, name=cache_name)
            cache_gv.linkage = "internal"
            cache_gv.initializer = ir.Constant(_CSTR, None)

        cached = self.builder.load(
            cache_gv,
            name=self._fresh("func.sig.cached"),
        )
        has_cached = self.builder.icmp_unsigned(
            "!=",
            cached,
            ir.Constant(_CSTR, None),
            name=self._fresh("func.sig.has_cached"),
        )
        check_bb = self.builder.block
        create_bb = self.current_function.append_basic_block(
            name=self._fresh("func.sig.create"),
        )
        done_bb = self.current_function.append_basic_block(
            name=self._fresh("func.sig.done"),
        )
        self.builder.cbranch(has_cached, done_bb, create_bb)

        self.builder.position_at_end(create_bb)
        created = self._emit_native_func_signature(original_args)
        self.builder.store(created, cache_gv)
        create_exit = self.builder.block
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        result = self.builder.phi(_CSTR, name=self._fresh("func.sig"))
        result.add_incoming(cached, check_bb)
        result.add_incoming(created, create_exit)
        return result

    def _finish_native_callable_metadata(self, output, code, span):
        """Initialize metadata through the callable's authoritative output slot."""
        status = self.builder.call(
            self.runtime["py_func_init_metadata_slots"], [self._as_gc_ptr(output), code],
            name=self._fresh("function.metadata.status"),
        )
        self._slot_call_check_status(status, "callable metadata", span)
        self._emit_post_call_err_check(span)

    def _attach_native_vector_entry(self, adapter, output, fd) -> None:
        """Record the new callable's vector descriptor, when it has one.

        Both construction paths store captures as (inner, signature), the
        shape the runtime's vector call reads.
        """
        descriptor = self._native_vector_descriptor(adapter, fd)
        if descriptor is None:
            return
        self.builder.call(
            self.runtime["py_func_set_vector_entry"],
            [self.builder.load(output), self.builder.bitcast(descriptor, _CSTR)],
        )

    def _emit_rooted_native_callable(
        self, adapter, original_args, capture_exprs, display_name_ptr,
        qualname, captured, fd, label, cache_gv=None, enclosing_capture_names=(),
        nested_scope=False, bridge_capture=None,
    ):
        """Construct, initialize and publish a callable under one output owner.

        ``captured`` is the source name of each of ``capture_exprs`` and
        whether its value is the variable's cell (code_descriptors.py).
        ``enclosing_capture_names`` are capture sources a class statement
        reads from its enclosing function rather than its namespace. With
        ``nested_scope`` no capture sees the bindings of a class body
        (class_body_scope.py). ``bridge_capture(expr, captures, index)`` puts
        a capture into the tuple in the slot ``captures`` itself, when a
        captured value may have no slot producer.
        """
        # A capture-free callable whose signature and docstring are static
        # data needs no definition-time evaluation: one runtime call performs
        # the steps below under its own roots instead of ~80 inline calls
        # (temporary frames, leases and an error edge per step).
        static_words = None
        if not capture_exprs:
            static_words = self._static_native_func_signature_words(original_args)
            if static_words is not None and label == "method" and len(original_args) > 0:
                # Static method descriptors own immutable signature vectors.
                # Embed the receiver-elided projection once, with the same
                # already-evaluated values, rather than copying at every bind.
                n = len(original_args)
                bound_words = [
                    ir.Constant(_I64, 4).inttoptr(_CSTR),
                    ir.Constant(_I64, 11).inttoptr(_CSTR),
                    static_words[2],
                ]
                for part in range(4):
                    start = 3 + part * (n + 2)
                    bound_words.append(static_words[start])
                    bound_words.append(ir.Constant(_I64, ((n - 1) << 1) | 1).inttoptr(_CSTR))
                    bound_words.extend(static_words[start + 3:start + 2 + n])
                static_words[1] = ir.Constant(_I64, 13).inttoptr(_CSTR)
                static_words.extend(bound_words)
        doc = None
        if (static_words is not None and fd.body and isinstance(fd.body[0], ExprStmt)
                and isinstance(fd.body[0].expr, StrLit)):
            doc = self._static_literal_object_constant(fd.body[0].expr)
            if doc is None:
                static_words = None
        code = code_descriptor_pointer(self, fd, qualname, captured)
        # Only a function of the module can be a builtin function.
        function_name = qualname if label == "function" else ""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        output = self._new_slot_call_root(label + ".metadata.result")
        if static_words is not None:
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            try:
                cache = ir.Constant(_CSTR, None)
                if cache_gv is not None:
                    cache = self.builder.bitcast(cache_gv, _CSTR, name=self._fresh(label + ".cache"))
                status = self.builder.call(
                    self.runtime["py_func_new_static_def"],
                    [
                        adapter, display_name_ptr,
                        emit_static_aggregate_descriptor(self, static_words, "func.sig"),
                        code,
                        doc if doc is not None else ir.Constant(_CSTR, None),
                        ir.Constant(_I64, function_header_flags(self, fd, function_name)),
                        cache, self._as_gc_ptr(output),
                    ],
                    name=self._fresh(label + ".construction.status"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "callable construction", fd.span)
                self._emit_post_call_err_check(fd.span)
                self._guard_cpy_value_not_null(self.builder.load(output))
                self._attach_native_vector_entry(adapter, output, fd)
                return self._take_slot_call_root(output)
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        roots = [output]
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            captures = self._new_slot_call_root(label + ".captures")
            roots.append(captures)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            value = self.builder.call(
                self.runtime["py_tuple_new"], [ir.Constant(_I64, len(capture_exprs))],
                name=self._fresh(label + ".captures.new"),
            )
            self._publish_slot_call_owned(captures, value, label="callable captures")
            self._emit_post_call_err_check(fd.span)
            self._guard_cpy_value_not_null(self.builder.load(captures))
            capture_scope = None
            if enclosing_capture_names:
                capture_scope = self.class_lowering._enter_capture_source_scope(enclosing_capture_names)
            try:
                for index, expr in enumerate(capture_exprs):
                    nested = enter_class_nested_scope(self) if nested_scope else None
                    try:
                        if bridge_capture is not None:
                            bridge_capture(expr, captures, index)
                            continue
                        item = self._emit_slot_call_operand(expr, label + ".capture")
                    finally:
                        leave_class_nested_scope(self, nested)
                    roots.append(item)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    self._slot_call_runtime_call(
                        "py_tuple_set_item", (captures, item),
                        suffix_args=(ir.Constant(_I64, index),),
                        argument_order=(0, 2, 1), span=fd.span,
                    )
                    self._release_slot_call_roots((item,))
                    roots.pop()
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
            finally:
                if capture_scope is not None:
                    self.class_lowering._leave_capture_source_scope(capture_scope)
            signature = self._new_slot_call_root(label + ".signature")
            roots.append(signature)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            value = self._emit_native_func_signature(original_args)
            self._publish_slot_call_owned(signature, value, label="callable signature")
            status = self.builder.call(
                self.runtime["py_func_new_signature_slots"],
                [self._as_gc_ptr(captures), self._as_gc_ptr(signature),
                 adapter, display_name_ptr, self._as_gc_ptr(output)],
                name=self._fresh(label + ".construction.status"),
            )
            self._slot_call_note_published(output)
            self._slot_call_check_status(status, "callable construction", fd.span)
            self._emit_post_call_err_check(fd.span)
            self._guard_cpy_value_not_null(self.builder.load(output))
            self._attach_native_vector_entry(adapter, output, fd)
            self._release_slot_call_roots(tuple(roots[1:]))
            output_cleanup = self._slot_call_cleanup_block((output,), target)
            self._try_err_block = output_cleanup
            self._cpy_operand_cleanup_block = output_cleanup
            self._finish_native_callable_metadata(output, code, fd.span)
            if fd.body and isinstance(fd.body[0], ExprStmt) and isinstance(fd.body[0].expr, StrLit):
                doc = self._emit_slot_call_operand(fd.body[0].expr, label + ".doc")
                self._try_err_block = self._slot_call_cleanup_block((doc,), output_cleanup)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_runtime_call(
                    "py_obj_setattr", (output, doc),
                    suffix_args=(self._attr_name_ptr("__doc__"),),
                    argument_order=(0, 2, 1), span=fd.span,
                )
                self._release_slot_call_roots((doc,))
                self._try_err_block = output_cleanup
                self._cpy_operand_cleanup_block = output_cleanup
            # One collector: an address lease is token 0 and its release answers 0.
            token = ir.Constant(_I64, 0)
            self._slot_call_check_status(token, "callable publication lease", fd.span)
            self._try_err_block = self._slot_call_cleanup_block(
                (), output_cleanup, ((output, token),),
            )
            self._cpy_operand_cleanup_block = self._try_err_block
            current = self.builder.load(output, name=self._fresh(label + ".current"))
            emit_function_auto_park_role(self, fd, current, function_name)
            if cache_gv is not None:
                self.builder.call(self.runtime["py_incref"], [current])
                self.builder.store(current, cache_gv)
            # One collector: an address lease is token 0 and its release answers 0.
            released = ir.Constant(_I64, 0)
            self._try_err_block = output_cleanup
            self._cpy_operand_cleanup_block = output_cleanup
            self._slot_call_check_status(released, "callable publication release", fd.span)
            return self._take_slot_call_root(output)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_native_func_value(
        self,
        orig_name: str,
        resolved_name: str,
        full_fn: ir.Function,
        free_names: tuple[str, ...],
        adapter_key: str = "",
    ) -> ir.Value:
        # ``orig_name`` is the name the value shows. ``adapter_key`` names
        # the adapter when that name is not the definition's own: a
        # builtin's value helper shows the builtin's name, and a module def
        # of that name has an adapter of its own.
        # Metadata (arity/defaults/docstring/async) belongs to the exact
        # FuncDef behind ``full_fn``.  A name lookup returns the first or last
        # rebinding and can silently give another definition's contract.
        fd = self._native_symbol_funcdefs.get(full_fn.name)
        if fd is None:
            fd = self._find_user_funcdef(resolved_name)
        runtime_args = tuple(a for a in fd.args if a.name != "")
        original_args = tuple(arg for arg in runtime_args if arg.name not in free_names)
        # A module def publishes this exact callable at definition time. Check
        # its existing identity before evaluating any default expression;
        # recreating a discarded signature still repeats its side effects.
        cache_gv = None
        cached = None
        cached_exit = None
        value_done = None
        is_module_top_level = False
        if not free_names and resolved_name not in getattr(self, "_hoisted_capture_params", {}):
            for top_stmt in self.ast_module.body:
                if top_stmt is fd and isinstance(top_stmt, FuncDef):
                    is_module_top_level = True
                    break
        if is_module_top_level:
            safe_mod = self._module_symbol_suffix(self.ast_module.name or "mod")
            safe_name = identifier_symbol(resolved_name.replace(".", "_").replace("-", "_"))
            cache_name = "__pcc_native_func_value_cache_" + safe_mod + "_" + safe_name
            if fd.name in self._duplicate_module_function_names:
                cache_name = cache_name + "." + full_fn.name
            existing = self.module.globals.get(cache_name)
            if isinstance(existing, ir.GlobalVariable):
                cache_gv = existing
            else:
                cache_gv = ir.GlobalVariable(self.module, _CSTR, name=cache_name)
                cache_gv.linkage = "internal"
                cache_gv.initializer = ir.Constant(_CSTR, None)
            cached = self.builder.load(cache_gv, name=self._fresh("func.value.cached"))
            has_cached = self.builder.icmp_unsigned("!=", cached, ir.Constant(_CSTR, None), name=self._fresh("func.value.has_cached"))
            cached_bb = self.current_function.append_basic_block(name=self._fresh("func.value.use_cached"))
            created_bb = self.current_function.append_basic_block(name=self._fresh("func.value.create"))
            value_done = self.current_function.append_basic_block(name=self._fresh("func.value.done"))
            self.builder.cbranch(has_cached, cached_bb, created_bb)
            self.builder.position_at_end(cached_bb)
            self.builder.call(self.runtime["py_incref"], [cached])
            cached_exit = self.builder.block
            self.builder.branch(value_done)
            self.builder.position_at_end(created_bb)
        if adapter_key == "":
            adapter_key = orig_name
        # A hoisted nested def is emitted as ``__nested_<name>``; the function
        # object still reports CPython's ``__name__`` and ``__qualname__``
        # (``outer.<locals>.inner``), which reprs and argument errors show.
        hoisted_qualnames = getattr(self, "_hoisted_qualnames", {})
        qualname = hoisted_qualnames.get(resolved_name) or hoisted_qualnames.get(
            orig_name
        )
        display_name = _source_name(fd) if orig_name == fd.name else orig_name
        if qualname:
            display_name = qualname.rsplit(".", 1)[-1]
        else:
            qualname = display_name
        cells = self._hoisted_capture_cells.get(("", fd.name, 0, 0), ())
        captured = tuple((name, name in cells) for name in free_names)
        body_adapter = self._emit_native_func_adapter(
            adapter_key,
            full_fn,
            original_args,
            free_names,
            fd.return_ty,
        )
        adapter = (
            self._emit_async_native_func_value_adapter(
                orig_name, body_adapter, code_descriptor_pointer(self, fd, qualname, captured))
            if fd.is_async
            else body_adapter
        )
        capture_exprs = []
        for name in free_names:
            entry = self.env.get(name)
            capture_ty = entry[2] if entry is not None and len(entry) >= 3 else DynType(name="dyn")
            capture_exprs.append(Name(span=fd.span, ty=capture_ty, ident=name))
        if display_name.isidentifier():
            display_name_ptr = self._attr_name_ptr(display_name)
        else:
            # ``<lambda>`` is not a valid symbol suffix for ``.pyattr.*``.
            display_name_ptr = self._pooled_cstr_ptr(display_name, ".pyfunc.name")
        fn_obj = self._emit_rooted_native_callable(
            adapter, original_args, tuple(capture_exprs), display_name_ptr,
            qualname, captured, fd, "function", cache_gv,
        )
        if cache_gv is None:
            return fn_obj
        created_exit = self.builder.block
        self.builder.branch(value_done)

        self.builder.position_at_end(value_done)
        result = self.builder.phi(_CSTR, name=self._fresh("func.value"))
        result.add_incoming(cached, cached_exit)
        result.add_incoming(fn_obj, created_exit)
        self._note_owned_object_value(result)
        return result

    def _decorators_are_native_functions(self, fd: FuncDef) -> bool:
        decorators = self._func_decorators(fd)
        if not decorators:
            return False
        saw_native_decorator = False
        i = 0
        while i < len(decorators):
            dec = decorators[i]
            if (self._decorator_is_runtime_partial_factory(dec)
                    or self._decorator_is_user_factory_call(dec)
                    or self._decorator_is_functools_applied(dec)
                    or self._decorator_reads_decorated_binding(dec)
                    or self._decorator_is_runtime_value(dec)):
                saw_native_decorator = True
                i += 1
                continue
            if self._decorator_is_noop_whitelist(dec):
                i += 1
                continue
            if not isinstance(dec, Name):
                return False
            if dec.ident not in self.functions:
                return False
            saw_native_decorator = True
            i += 1
        return saw_native_decorator

    def _module_def_binds_decorated_value(self, name: str) -> bool:
        """Whether this module's top-level ``def name`` binds its decorators'
        result rather than the function itself.

        Its definition publishes that result as the module binding
        (stmt_dispatch_lowering), and calls already use it; the value of
        ``name`` is that binding too, never the undecorated native function.
        """
        for stmt in getattr(self.ast_module, "body", ()):
            is_funcdef = isinstance(stmt, FuncDef)
            if not is_funcdef:
                is_funcdef = type(stmt).__name__ == "FuncDef"
            if is_funcdef and stmt.name == name:
                return self._decorators_are_native_functions(stmt)
        return False

    def _decorator_is_functools_applied(self, dec: Expr) -> bool:
        """``functools.lru_cache``, ``functools.cache`` or ``functools.wraps``,
        bare or called.

        The definition applies it and binds the result: a cache wrapper
        whose cache, cache_info and cache_clear functools.py owns, or the
        wrapper carrying the wrapped function's metadata and __wrapped__;
        every call goes through that binding. A bare name the
        program compiles (a user decorator, or functools' own lru_cache when
        functools is compiled in) is applied as that function instead.
        """
        target = dec.func if isinstance(dec, Call) else dec
        if isinstance(target, Name) and target.ident in self.functions:
            return False
        return self._decorator_qualname(dec) in (
            "lru_cache",
            "functools.lru_cache",
            "cache",
            "functools.cache",
            "wraps",
            "functools.wraps",
        )

    def _set_decorated_function_annotate(self, fn_obj, ast_func_def) -> None:
        """Give the function its ``__annotate__`` before a decorator sees it.

        The lifter made the accessor (function_annotations.py); a decorator
        such as ``@show.register`` reads ``__annotations__`` through it.
        """
        from pcc.frontends.python.function_annotations import (
            ACCESSOR_PREFIX,
            decorated_accessor_key,
        )

        accessor = ACCESSOR_PREFIX + decorated_accessor_key(
            ast_func_def.name, ast_func_def.span.line,
        )
        accessor_fn = self.functions.get(accessor)
        if accessor_fn is None:
            return
        annotate = self._emit_native_func_value(accessor, accessor, accessor_fn, ())
        status = self.builder.call(
            self.runtime["py_obj_setattr"],
            [fn_obj, self._attr_name_ptr("__annotate__"), annotate],
            name=self._fresh("decorated.annotate.rc"),
        )
        self._gc_release(annotate)
        self._emit_attribute_error_if_status_failed(
            status, "__annotate__", ast_func_def.span,
        )

    def _emit_decorated_user_function_value(
        self,
        *,
        name: str,
        fn: ir.Function,
        ast_func_def: FuncDef,
    ) -> ir.Value:
        decorators = self._func_decorators(ast_func_def)
        # Python evaluates the decorator expressions top to bottom before it
        # creates the function, then applies them bottom to top.
        factories = {}
        borrowed_values = set()
        for index, dec in enumerate(decorators):
            if (self._decorator_is_runtime_partial_factory(dec)
                    or self._decorator_is_user_factory_call(dec)
                    or self._decorator_is_functools_applied(dec)
                    or self._decorator_reads_decorated_binding(dec)):
                factories[index] = self._emit_expr(dec)
            elif (self._decorator_is_runtime_value(dec)
                    or isinstance(dec, Name) and dec.ident in self.functions
                    and self._decorators_are_native_functions(self._find_user_funcdef(dec.ident))):
                # The second kind is a function that is decorated itself: its
                # name is bound to what its decorators returned.
                factories[index] = self._emit_expr(dec)
                borrowed_values.add(index)
        fn_obj = self._emit_native_func_value(name, name, fn, ())
        self._set_decorated_function_annotate(fn_obj, ast_func_def)
        definition_span = self.module.source_span
        for index in reversed(range(len(decorators))):
            dec = decorators[index]
            self.module.source_span = dec.span
            if index in factories:
                decorator_callable = factories[index]
                apply_args = self.builder.call(
                    self.runtime["py_tuple_new"],
                    [ir.Constant(_I64, 1)],
                    name=self._fresh(f"{name}.decorator.args"),
                )
                self.builder.call(
                    self.runtime["py_tuple_set_item"],
                    [apply_args, ir.Constant(_I64, 0), fn_obj],
                )
                none_gv = declare_runtime_global(self.module, "py_None")
                none_obj = self.builder.load(
                    none_gv,
                    name=self._fresh(f"{name}.decorator.none"),
                )
                fn_obj = self.builder.call(
                    self.runtime["py_obj_call"],
                    [decorator_callable, apply_args, none_obj],
                    name=self._fresh(f"{name}.decorator.apply"),
                )
                self._gc_release(apply_args)
                if index in borrowed_values:
                    # A module global such as ``@cfunc`` may load borrowed.
                    self._gc_release_if_owned(decorator_callable, dec)
                else:
                    self._gc_release(decorator_callable)
                self._emit_post_call_err_check(ast_func_def.span)
                continue
            if self._decorator_is_noop_whitelist(dec):
                continue
            assert isinstance(dec, Name)
            dec_fn = self.functions[dec.ident]
            dec_fd = self._find_user_funcdef(dec.ident)
            temp_name = f"__pcc_decorated_fn_{len(self.env)}"
            slot = self._alloca_in_entry(_CSTR, name=f"{temp_name}.addr")
            self.env[temp_name] = (slot, _CSTR, DynType(name="dyn"))
            self.builder.store(fn_obj, slot)
            fn_obj = self._emit_direct_user_function_call(
                display_name=dec.ident,
                fn=dec_fn,
                ast_func_def=dec_fd,
                args=(
                    Name(
                        span=ast_func_def.span,
                        ty=DynType(name="dyn"),
                        ident=temp_name,
                    ),
                ),
                kwargs=(),
            )
        self.module.source_span = definition_span
        return fn_obj

    def _emit_decorated_user_function_call(
        self,
        *,
        name: str,
        fn: ir.Function,
        ast_func_def: FuncDef,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        call_expr=None,
    ) -> ir.Value:
        # The definition applied the decorators once and published the result
        # as the module binding; a call uses that binding. Decorating again at
        # every call ran each decorator once per call and gave stateful ones a
        # fresh state each time.
        fn_obj = self._emit_published_function_binding(name, ast_func_def.span)
        kwdict_unpack = self._split_starstar_kwargs_unpack(args)
        arg_exprs = args
        kwargs_expr = None
        if kwdict_unpack is not None:
            arg_exprs, kwargs_expr = kwdict_unpack
        args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
        kwargs_obj = self._emit_dynamic_call_kwargs_object(
            kwargs,
            kwargs_expr,
            ast_func_def.span,
        )
        result = self.builder.call(
            self.runtime["py_obj_call"],
            [fn_obj, args_tuple, kwargs_obj],
            name=self._fresh(f"{name}.decorated.call"),
        )
        # An operand root waiting for this result (an argument of a slot
        # call) takes it before the releases and the error check below can
        # park or collect.
        sink = None if call_expr is None else self._slot_call_result_sink(call_expr)
        if sink is not None:
            self._publish_slot_call_owned(sink, result, label="decorated call")
        self._gc_release(args_tuple)
        if kwargs:
            self._gc_release(kwargs_obj)
        self._gc_release(fn_obj)
        self._emit_post_call_err_check(ast_func_def.span)
        if sink is not None:
            return self.builder.load(sink, name=self._fresh(f"{name}.decorated.current"))
        return result

    def _emit_published_function_binding(self, name: str, span) -> ir.Value:
        """A NEW reference to the module's current binding for ``name``.

        Raises NameError, as a name lookup would, when the binding is gone.
        """
        module_name = self.ast_module.name or "__main__"
        module_name_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".pcc.def.binding.module.{module_name}")
        )
        value = self._emit_module_attr_get(
            module_name,
            name,
            module_name_ptr,
            self._attr_name_ptr(name),
            self._fresh(f"{name}.binding"),
        )
        missing = self.builder.icmp_signed(
            "==", value, ir.Constant(_CSTR, None), name=self._fresh(f"{name}.binding.missing"),
        )
        err_bb = self.current_function.append_basic_block(name=self._fresh(f"{name}.binding.err"))
        ok_bb = self.current_function.append_basic_block(name=self._fresh(f"{name}.binding.ok"))
        self.builder.cbranch(missing, err_bb, ok_bb)
        self.builder.position_at_end(err_bb)
        # The shared raise releases the exception after py_raise retains it.
        self._emit_builtin_exception_and_branch(
            "NameError", "name '" + name + "' is not defined", span, about=name,
        )
        self.builder.position_at_end(ok_bb)
        return value

    def _emit_direct_user_function_call(
        self,
        *,
        display_name: str,
        fn: ir.Function,
        ast_func_def: FuncDef,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        hoist_capture_name: Optional[str] = None,
    ) -> ir.Value:
        """Shared direct-call lowering for user / extern-native
        functions that already resolved to a concrete IR function."""
        has_click_decorator = any(
            self._decorator_is_noop_whitelist(d)
            and (self._decorator_qualname(d) or "").startswith("click.")
            for d in ast_func_def.decorators
        )
        call_kwargs = kwargs
        hoist_key = (
            hoist_capture_name if hoist_capture_name is not None else display_name
        )
        hoist_caps = getattr(self, "_hoisted_capture_params", {}).get(hoist_key)
        if hoist_caps:
            present_kw = {k for k, _ in call_kwargs}
            extra_kw = tuple(
                (fv, Name(span=ast_arg.span, ty=DynType(name="dyn"), ident=fv))
                for ast_arg in args[:1]
                or (
                    Name(
                        span=ast_func_def.span,
                        ty=DynType(name="dyn"),
                        ident="__unused__",
                    ),
                )
                for fv in hoist_caps
                if fv not in present_kw
            )
            if extra_kw:
                call_kwargs = call_kwargs + extra_kw
        if has_click_decorator:
            patched = tuple(
                (a if a.default is not None else _replace_arg_with_none_default(a))
                for a in ast_func_def.args
            )
            try:
                resolved_args = self._resolve_call_kwargs(
                    args,
                    call_kwargs,
                    patched,
                )
            except L1CodegenError:
                resolved_args = self._resolve_call_kwargs(
                    args,
                    call_kwargs,
                    ast_func_def.args,
                )
        else:
            resolved_args = self._resolve_call_kwargs(
                args,
                call_kwargs,
                ast_func_def.args,
            )
        runtime_formals = [a for a in ast_func_def.args if a.name != ""]
        args_ir: list[ir.Value] = []
        pinned_arg_temps: list[tuple[ir.Value, bool]] = []
        # Arguments read from stable roots of this activation, not pinned.
        rooted_arg_values: list[ir.Value] = []
        may_park_callee = id(ast_func_def) in getattr(self, "_vthread_may_park_func_ids", set())
        for index, (ast_arg, arg_def, ir_arg) in enumerate(
            zip(resolved_args, runtime_formals, fn.args)
        ):
            target_ty = arg_def.annotation or DynType(name="dyn")
            param_ir_ty = self._function_arg_ir_type_or_none(fn, index, ir_arg)
            if param_ir_ty is None:
                param_ir_ty = self._abi_ir_type(target_ty, box_int_abi=False)
            if (isinstance(target_ty, DynType)
                    and fn.name not in self._manual_pointer_abi_functions):
                # A manual-ABI callee takes the raw view below. Any other
                # callee only roots it, unless it returns the parameter.
                reject_raw_argument_returned_by_callee(
                    self, ast_arg, fn.name, arg_def.name, display_name,
                )
            if (fn.name in self._manual_pointer_abi_functions
                    and isinstance(ast_arg.ty, RawPointerType)
                    and isinstance(target_ty, DynType)
                    and isinstance(param_ir_ty, ir.PointerType)):
                # The resolved callee's defining module owns this manual
                # pointer ABI. This is a call view, never managed storage.
                target_ty = ast_arg.ty
            if (rooted_arg_values
                    and not direct_call_argument_is_gate_free(self, ast_arg, target_ty)):
                pin_rooted_direct_call_arguments(self, rooted_arg_values, pinned_arg_temps)
            v = self._emit_arg_for_abi_param_with_cleanup(
                ast_arg,
                target_ty,
                param_ir_ty,
                tuple(pinned_arg_temps),
                (str(display_name).rsplit(".", 1)[-1], arg_def.name),
                tuple(resolved_args[index + 1:]),
            )
            if direct_call_argument_is_managed(self, ast_arg, v, target_ty):
                owned = getattr(self, "_last_call_arg_owned_temp", False)
                if (not owned and not may_park_callee
                        and direct_call_argument_reads_stable_root(self, ast_arg, target_ty)):
                    rooted_arg_values.append(v)
                else:
                    pinned_arg_temps.append((v, owned))
            args_ir.append(v)
        call_name = (
            ""
            if isinstance(fn.function_type.return_type, ir.VoidType)
            else self._fresh(f"{display_name}_ret")
        )
        result = self._call_user(
            fn,
            args_ir,
            call_name,
            pinned_arg_temps=tuple(pinned_arg_temps),
        )
        for arg_value, owned in pinned_arg_temps:
            if owned:
                self._gc_release(
                    arg_value,
                    self._release_context_label("direct_call_arg"),
                )
        return result

    def _call_would_use_callee_defaults(
        self,
        positional: tuple[Expr, ...],
        kwargs_pairs: tuple[tuple[str, Expr], ...],
        formal_args: tuple[Arg, ...],
        *,
        skip_self: bool = False,
    ) -> bool:
        """Best-effort test for calls that would need caller-side
        default filling.

        Cross-module direct calls cannot safely inline default
        expressions when those defaults reference names from the
        callee's module scope. For those cases, callers should fall
        back to the CPython-backed module path instead. This is still
        allowed for simple literal defaults that are safe to materialize
        in the caller."""

        def _safe_default_expr(expr: Expr | None) -> bool:
            if expr is None:
                return True
            if str_default_cell_ref(expr) is not None:
                return True
            return isinstance(
                expr,
                (NoneLit, BoolLit, IntLit, FloatLit, StrLit, BytesLit),
            )

        formals = list(formal_args)
        if skip_self and formals:
            formals = formals[1:]
        formals = [f for f in formals if f.name != ""]
        resolved = [False] * len(formals)
        var_pos_idx = next(
            (i for i, f in enumerate(formals) if f.kind == "*args"),
            None,
        )
        var_kw_idx = next(
            (i for i, f in enumerate(formals) if f.kind == "**kwargs"),
            None,
        )
        pos_formal_indices = [
            i for i, f in enumerate(formals) if f.kind in ("pos", "pos_only")
        ]
        for i, _expr in enumerate(positional):
            if i < len(pos_formal_indices):
                resolved[pos_formal_indices[i]] = True
                continue
            if var_pos_idx is not None:
                continue
            return False
        name_to_idx = {
            f.name: i
            for i, f in enumerate(formals)
            if f.kind not in ("*args", "**kwargs")
        }
        for kw_name, _kw_expr in kwargs_pairs:
            idx = name_to_idx.get(kw_name)
            if idx is None:
                if var_kw_idx is not None:
                    continue
                return False
            if formals[idx].kind == "pos_only" or resolved[idx]:
                return False
            resolved[idx] = True
        for i, formal in enumerate(formals):
            if resolved[i]:
                continue
            if formal.kind in ("*args", "**kwargs"):
                continue
            if formal.has_default:
                if not _safe_default_expr(formal.default):
                    return True
                continue
            return True
        return False
