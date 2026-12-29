"""Basic statement and expression control-flow lowering for L1CodeGen."""
from __future__ import annotations

from dataclasses import replace as _replace
import os

from pcc.ir.compat import ir
from pcc.driver.python_target import PYTHON_TARGET_VERSION_INFO

from pcc.frontends.python.py_ast import (
    RawPointerType,
    Assign,
    Attr,
    BinOp,
    BoolExpr,
    BoolLit,
    BoolType,
    Break,
    Call,
    Compare,
    DynType,
    For,
    If,
    IfExpr,
    IntType,
    IntLit,
    Name,
    NoneLit,
    NoneType,
    Pass,
    StrLit,
    Try,
    TupleExpr,
    While,
    With,
    Subscript,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.class_alias_lowering import (
    join_local_class_facts,
    local_class_facts,
    restore_local_class_facts,
)
from pcc.frontends.python.types import type_eq
from pcc.frontends.python.codegen.cpy_import_state import live_import_name_slot
from pcc.frontends.python.codegen.generator_lowering import (
    begin_generator_statement_spills,
    finish_generator_statement_spills,
    plan_generator_expression_spills,
    unbind_generator_statement_spills,
)
from pcc.frontends.python.codegen.local_bound_lowering import check_local_bound
from pcc.frontends.python.codegen.method_call_lowering import _method_pointer_provenance


_CSTR = ir.IntType(8).as_pointer()
_I1 = ir.IntType(1)
_TARGET_SYS_VERSION_INFO = PYTHON_TARGET_VERSION_INFO


def _emit_scalar_valueclass_conditional_branch(host, branch, target_ty):
    # A constructor of a different class must not be built directly into the
    # target layout. Preserve the original expression/coercion route whenever
    # semantic payload identity is unknown or different, including foreign and
    # raw values. Nested conditionals choose their own branch protocol.
    if (isinstance(branch, IfExpr)
            or not host._is_valueclass_payload_type(branch.ty)
            or not type_eq(branch.ty, target_ty)):
        return host._emit_expr(branch)
    return host._emit_valueclass_payload_expr(branch, target_ty)


def _jumping_conditions_enabled() -> bool:
    """Lower ``and``/``or`` in if/while tests as jumps (see
    ``_emit_condition_exits``).  On by default; ``PCC_JUMPING_CONDITIONS=0``
    restores the ``cond.end`` phi lowering."""
    value = str(os.environ.get("PCC_JUMPING_CONDITIONS", "") or "").strip().lower()
    return value not in ("0", "false", "no", "off")


def _mask_test(expr):
    """Only the truth of a local masked by a small exact integer is needed."""
    return (isinstance(expr, BinOp) and expr.op == "&" and isinstance(expr.lhs, Name)
            and isinstance(expr.lhs.ty, (IntType, DynType))
            and expr.lhs.ty.name in ("int", "dyn")
            and isinstance(expr.rhs, IntLit) and type(expr.rhs.value) is int
            and 0 <= expr.rhs.value < 1 << 62)


def _emit_tagged_exit(host, expr, blocks, values, when_true, when_false):
    """Append the checked fast edge. Continue lowering the ordinary operator on a miss."""
    if (not _mask_test(expr) or getattr(host, "_generator_ctx_stack", ())
            or getattr(host, "_runtime_port_module", False) or getattr(host, "_python_library", False)
            or getattr(host, "_freestanding_module", False)
            or host._frame_root_slot_for_operand(expr.lhs) is None):
        return
    from pcc.frontends.python.codegen.call_object_lowering import frame_operand_sources
    from pcc.ir.eqsat.tagged import checked_mask

    shifted = checked_mask(expr.rhs.value)
    if shifted is None:
        return
    sources = frame_operand_sources(host, (expr.lhs,))
    if sources is None:
        return
    # Boundness was checked by frame_operand_sources. No callback, allocation
    # or safepoint occurs between reading the slot and branching on the bits.
    # The ordinary path re-reads the slot and owns its operands as usual.
    i64 = ir.IntType(64)
    b = host.builder
    word = b.ptrtoint(b.load(sources[0][0]), i64, name=host._fresh("mask.word"))
    bit = b.and_(word, ir.Constant(i64, 1), name=host._fresh("mask.tag"))
    fast = host.current_function.append_basic_block(name=host._fresh("mask.tagged"))
    other = host._append_unlikely_block("mask.object")
    b.cbranch(b.icmp_unsigned("!=", bit, ir.Constant(i64, 0)), fast, other)
    b.position_at_end(fast)
    hits = b.and_(word, ir.Constant(i64, shifted), name=host._fresh("mask.bits"))
    blocks.append(fast)
    values.append(b.icmp_unsigned("!=", hits, ir.Constant(i64, 0)))
    when_true.append(None)
    when_false.append(None)
    b.position_at_end(other)


def resumable_loop_else(host, stmt):
    """The statements of a loop with an ``else`` clause in a resumable
    function: the flag its breaks set is a variable of the frame, so a
    suspension keeps it."""
    span = stmt.span
    broke = Name(span=span, ty=DynType(name="dyn"), ident=host._generator_loop_broke_name(stmt))

    def assign(value):
        return Assign(span=span, targets=(broke,),
                      value=BoolLit(span=span, ty=BoolType(name="bool"), value=value))
    return (
        assign(False),
        _replace(stmt, body=_tag_loop_breaks(stmt.body, assign(True)), else_body=()),
        If(span=span, cond=broke, body=(Pass(span=span),), else_body=stmt.else_body),
    )


def _tag_loop_breaks(stmts, set_broke_true):
    """Put ``set_broke_true`` before each ``break`` that leaves this loop.

    ``stmts`` is the body of a ``while``/``for`` that has an ``else`` clause;
    the clause is lowered as a flag the body sets before it breaks. A
    ``break`` belongs to the nearest enclosing loop, so the walk enters
    ``if``, ``try`` and ``with`` bodies and the ``else`` clause of a nested
    loop, which runs outside that loop. It does not enter a nested loop's
    body: a ``break`` there leaves the nested loop only.
    """
    out = []
    for s in stmts:
        if isinstance(s, Break):
            out.append(set_broke_true)
            out.append(s)
            continue
        if isinstance(s, If):
            out.append(
                _replace(
                    s,
                    body=_tag_loop_breaks(s.body, set_broke_true),
                    else_body=_tag_loop_breaks(s.else_body, set_broke_true),
                )
            )
            continue
        if isinstance(s, Try):
            # An explicit loop, not a generator expression: the self-hosted
            # compiler mis-hoisted ``for h in ...`` here and left ``h`` unbound.
            new_handlers_list = []
            for h in s.handlers:
                new_handlers_list.append(
                    _replace(h, body=_tag_loop_breaks(h.body, set_broke_true))
                )
            new_handlers = tuple(new_handlers_list)
            out.append(
                _replace(
                    s,
                    body=_tag_loop_breaks(s.body, set_broke_true),
                    else_body=_tag_loop_breaks(s.else_body, set_broke_true),
                    finally_body=_tag_loop_breaks(s.finally_body, set_broke_true),
                    handlers=new_handlers,
                )
            )
            continue
        if isinstance(s, With):
            out.append(_replace(s, body=_tag_loop_breaks(s.body, set_broke_true)))
            continue
        if (isinstance(s, While) or isinstance(s, For)) and s.else_body:
            out.append(
                _replace(s, else_body=_tag_loop_breaks(s.else_body, set_broke_true))
            )
            continue
        out.append(s)
    return tuple(out)


class ControlFlowLoweringMixin:
    def _static_bool_condition(self, expr) -> object:
        if isinstance(expr, BoolLit):
            return bool(expr.value)
        if isinstance(expr, Name):
            if self._native_builtin_value_for_name(expr.ident) == "typing.TYPE_CHECKING":
                return False
        if (
            isinstance(expr, Attr)
            and expr.name == "TYPE_CHECKING"
            and isinstance(expr.obj, Name)
            and self._native_builtin_module_for_name(expr.obj.ident) == "typing"
        ):
            return False
        if isinstance(expr, Compare) and expr.op in ("is", "is not"):
            def optional_missing_none(e) -> bool:
                return (
                    isinstance(e, Name)
                    and self._native_builtin_value_for_name(e.ident)
                    == "pcc.optional_import_missing.None"
                )

            lhs_missing = optional_missing_none(expr.lhs)
            rhs_missing = optional_missing_none(expr.rhs)
            lhs_none = isinstance(expr.lhs, NoneLit) or isinstance(expr.lhs.ty, NoneType)
            rhs_none = isinstance(expr.rhs, NoneLit) or isinstance(expr.rhs.ty, NoneType)
            if (lhs_missing and rhs_none) or (rhs_missing and lhs_none):
                return expr.op == "is"
        if isinstance(expr, Compare) and expr.op in (
            "==",
            "!=",
            "<",
            "<=",
            ">",
            ">=",
        ):
            lhs = expr.lhs
            # Native sys.platform reads target_sys_platform() from the runtime.
            # Use the same target here so a guarded platform ABI never reaches
            # another target's linker, even inside a lazily imported module.
            if (
                expr.op in ("==", "!=")
                and isinstance(lhs, Attr) and lhs.name == "platform"
                and isinstance(lhs.obj, Name)
                and self._native_builtin_module_for_name(lhs.obj.ident) == "sys"
                and isinstance(expr.rhs, StrLit)
            ):
                equal = expr.rhs.value == self._target_sys_platform_text()
                return equal if expr.op == "==" else not equal
            if (
                expr.op in ("==", "!=")
                and isinstance(lhs, Attr) and lhs.name == "name"
                and isinstance(lhs.obj, Attr) and lhs.obj.name == "implementation"
                and isinstance(lhs.obj.obj, Name)
                and self._native_builtin_module_for_name(lhs.obj.obj.ident) == "sys"
                and not self._sys_attribute_is_assigned("implementation")
                and isinstance(expr.rhs, StrLit)
            ):
                equal = expr.rhs.value == "pcc"
                return equal if expr.op == "==" else not equal
            lhs_is_version = (
                isinstance(expr.lhs, Attr)
                and expr.lhs.name == "version_info"
                and isinstance(expr.lhs.obj, Name)
                and self._native_builtin_module_for_name(expr.lhs.obj.ident) == "sys"
            )
            if lhs_is_version and isinstance(expr.rhs, TupleExpr):
                rhs_values = []
                for item in expr.rhs.elems:
                    if not isinstance(item, IntLit):
                        return None
                    rhs_values.append(item.value)
                # The whole value is (3, 15, 3, "final", 0): no tuple of ints
                # equals it, and it follows its own first three items.
                if expr.op == "==":
                    return False
                if expr.op == "!=":
                    return True
                if len(rhs_values) > len(_TARGET_SYS_VERSION_INFO):
                    return None
                after = _TARGET_SYS_VERSION_INFO >= tuple(rhs_values)
                return after if expr.op in (">", ">=") else not after
        return None

    def _emit_condition_value(self, cond_expr) -> ir.Value:
        """Evaluate one truth test, consuming its temporary object owner."""
        if isinstance(cond_expr, BoolExpr):
            if cond_expr.op == "chain":
                return self._emit_chain_truth(cond_expr)
            left = self._emit_condition_value(cond_expr.left)
            left_end = self.builder.block
            right_bb = self.current_function.append_basic_block(self._fresh("cond.right"))
            end_bb = self.current_function.append_basic_block(self._fresh("cond.end"))
            if cond_expr.op == "and":
                self.builder.cbranch(left, right_bb, end_bb)
            else:
                self.builder.cbranch(left, end_bb, right_bb)
            self.builder.position_at_end(right_bb)
            right = self._emit_condition_value(cond_expr.right)
            right_end = self.builder.block
            self.builder.branch(end_bb)
            self.builder.position_at_end(end_bb)
            result = self.builder.phi(ir.IntType(1), name=self._fresh("cond.result"))
            result.add_incoming(left, left_end)
            result.add_incoming(right, right_end)
            return result
        if self._is_text_test(cond_expr):
            return self._emit_text_test(cond_expr)
        # A test that parks after evaluating other operands decides from
        # frame roots and releases them before either branch runs.
        spill = plan_generator_expression_spills(self, cond_expr)
        if spill is not None:
            spills = begin_generator_statement_spills(self, spill[0], spill[1])
            try:
                result = self._emit_condition_value(spill[1])
                finish_generator_statement_spills(self, spills)
            finally:
                unbind_generator_statement_spills(self, spills)
            return result
        if (
            isinstance(cond_expr, Compare)
            and isinstance(cond_expr.ty, DynType)
            and cond_expr.op in ("==", "!=", "<", "<=", ">", ">=")
        ):
            # A comparison's value may be any object, but a test needs only
            # its truth, which the predicate lowering takes directly.
            return self._emit_compare(cond_expr)
        payload = self._maybe_emit_valueclass_constructor_payload(cond_expr.ty, cond_expr)
        if payload is not None:
            return self._truthy(payload, cond_expr.ty)
        rooted = self._frame_root_slot_for_operand(cond_expr)
        if rooted is not None:
            # The runtime reads the object from this frame's own root and
            # protects it only on the path that can run user code.
            check_local_bound(self, cond_expr)
            truth = self.builder.call(
                self.runtime["py_obj_truthy_rooted"],
                [self._as_gc_ptr(rooted, name=self._fresh(cond_expr.ident + ".truth.slot"))],
                name=self._fresh("cond.rooted.truth"),
            )
            self._emit_post_call_err_check(None)
            return self.builder.trunc(truth, _I1, name=self._fresh("cond.rooted.i1"))
        expected = self._expected_scalar_type(cond_expr)
        if expected is not None and not isinstance(expected, BoolType):
            # Any object can be here, and a test takes any object. A bool
            # lane already holds the truth of what arrived.
            return self._emit_operand_truth(cond_expr, "expected.test")
        if ((isinstance(cond_expr, (Attr, Subscript))
             or isinstance(cond_expr, Call) and self._call_is_int_builtin(cond_expr))
                and self._int_expr_needs_exact_object_boundary(cond_expr)):
            # An int read from an object, or converted from one, need not fit
            # a machine integer, and an item or a field can be another object.
            return self._emit_operand_truth(cond_expr, "exact.test")
        # A native method that answers a bit gives it to a test as it is
        # (DynMethodGuardMixin); every other value is an object.
        wanted = getattr(self, "_method_truth_wanted", None)
        self._method_truth_wanted = cond_expr
        try:
            value = self._emit_expr(cond_expr)
        finally:
            self._method_truth_wanted = wanted
        if value in self._cpy_values:
            if not self._cpy_value_is_owned(value):
                self.builder.call(self.runtime["py_cpy_incref"], [value])
                self._mark_owned_cpy_value(value)
            result = self._truthy(value, cond_expr.ty)
            self.builder.call(self.runtime["py_cpy_decref"], [value])
            self._forget_owned_cpy_value(value)
            return result
        provenance = _method_pointer_provenance(
            self, value, cond_expr.ty, source_expr=cond_expr,
            newly_owned=self._owned_release_needed(value, cond_expr),
        )
        managed = provenance[1] and self._pcc_pointer_source_needs_pin(cond_expr)
        if not managed:
            return self._truthy(value, cond_expr.ty)
        if not provenance[3]:
            value = self._gc_retain(value, name=self._fresh("cond.retain"))
        old_pcc = self._current_try_err_block()
        target = old_pcc if old_pcc is not None else self._ensure_fn_err_exit()
        self._try_err_block = self._make_cpy_operand_cleanup_block(
            (), (), target, "cond.error.cleanup", ((value, True),),
        )
        try:
            result = self._truthy(value, cond_expr.ty)
        finally:
            self._try_err_block = old_pcc
        self._gc_release(value)
        return result

    def _emit_operand_truth(self, expr, label):
        """The truth of ``expr``'s object, which its own root owns meanwhile."""
        operand = self._emit_slot_call_operand(expr, label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block((operand,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            truth = self._slot_call_runtime_call("py_obj_truthy", (operand,), span=expr.span)
            self._release_slot_call_roots((operand,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return self.builder.trunc(truth, _I1, name=self._fresh(label + ".bit"))

    def _frame_root_slot_for_operand(self, expr):
        """The current activation's own root slot holding ``expr``'s object.

        Only a local Name of this function qualifies: a registered frame root
        that no global, class namespace, import binding or CPython value
        shares. The caller must check boundness and preserve expression
        evaluation order before borrowing it. A consumer that retains the
        address across a callback must also exclude resumable-frame slots.
        Every other operand keeps the general path.
        """
        if not isinstance(expr, Name):
            return None
        if expr.ident not in getattr(self, "_gc_rooted_local_names", set()):
            return None
        context = getattr(self, "_class_namespace_context", None)
        if context is not None and context[0] is self.current_function:
            return None
        if live_import_name_slot(self, expr.ident) is not None:
            return None
        if self._cpy_env_flags.get(expr.ident, False):
            return None
        entry = self.env.get(expr.ident)
        if entry is None:
            return None
        slot, ir_ty, declared_ty = entry
        if not isinstance(ir_ty, ir.PointerType) or not self._ir_type_matches(ir_ty, _CSTR):
            return None
        if isinstance(declared_ty, RawPointerType):
            return None
        module_binding = self._module_globals.get(expr.ident)
        if module_binding is not None and module_binding[0] is slot:
            return None
        registry = getattr(self, "_fn_gc_root_slot_registry", {}).get(
            self.current_function.name, ()
        )
        if not any(item[1] is slot for item in registry):
            return None
        return slot

    def _emit_condition_exits(
        self,
        cond_expr,
        exit_blocks: list,
        exit_values: list,
        exit_true: list,
        exit_false: list,
    ) -> None:
        """Evaluate a truth test as jumps instead of an ``i1`` phi.

        ``a and b`` / ``a or b`` in a branch condition used to materialize the
        short-circuit result through a ``cond.end`` phi that the branch then
        tested; the native backend keeps such a phi in a stack byte.  Here each
        leaf's value ends its own block with a conditional branch whose targets
        are the next operand's block or the whole condition's successors.  A
        ``None`` target is the condition's true (in ``exit_true``) or false
        (in ``exit_false``) successor, bound by ``_bind_condition_exits`` once
        the caller has created those blocks.  Leaves go through
        ``_emit_condition_value`` exactly as before.
        """
        if isinstance(cond_expr, BoolExpr) and cond_expr.op != "chain":
            start = len(exit_blocks)
            self._emit_condition_exits(
                cond_expr.left, exit_blocks, exit_values, exit_true, exit_false,
            )
            right_bb = self.current_function.append_basic_block(self._fresh("cond.right"))
            index = start
            while index < len(exit_blocks):
                if cond_expr.op == "and":
                    if exit_true[index] is None:
                        exit_true[index] = right_bb
                elif exit_false[index] is None:
                    exit_false[index] = right_bb
                index += 1
            self.builder.position_at_end(right_bb)
            self._emit_condition_exits(
                cond_expr.right, exit_blocks, exit_values, exit_true, exit_false,
            )
            return
        if self._is_text_test(cond_expr):
            self._emit_text_test_exits(cond_expr, exit_blocks, exit_values, exit_true, exit_false)
            return
        _emit_tagged_exit(self, cond_expr, exit_blocks, exit_values, exit_true, exit_false)
        value = self._emit_condition_value(cond_expr)
        exit_blocks.append(self.builder.block)
        exit_values.append(value)
        exit_true.append(None)
        exit_false.append(None)

    def _bind_condition_exits(
        self,
        exit_blocks: list,
        exit_values: list,
        exit_true: list,
        exit_false: list,
        true_bb,
        false_bb,
    ) -> None:
        index = 0
        while index < len(exit_blocks):
            true_target = exit_true[index]
            false_target = exit_false[index]
            self.builder.position_at_end(exit_blocks[index])
            self.builder.cbranch(
                exit_values[index],
                true_bb if true_target is None else true_target,
                false_bb if false_target is None else false_target,
            )
            index += 1

    def _emit_if(self, stmt: If) -> None:
        static_cond = self._static_bool_condition(stmt.cond)
        if static_cond is not None:
            if static_cond:
                self._emit_stmts(stmt.body)
            elif stmt.else_body:
                self._emit_stmts(stmt.else_body)
            return

        exit_blocks: list = []
        exit_values: list = []
        exit_true: list = []
        exit_false: list = []
        cond_i1 = None
        if _jumping_conditions_enabled() and (
            isinstance(stmt.cond, BoolExpr) or self._is_text_test(stmt.cond) or _mask_test(stmt.cond)
        ):
            self._emit_condition_exits(
                stmt.cond, exit_blocks, exit_values, exit_true, exit_false,
            )
        else:
            cond_i1 = self._emit_condition_value(stmt.cond)
        class_attr_state_before = dict(
            getattr(self, "_class_attr_runtime_state", {})
        )
        scaffold_facts_before = dict(getattr(self, "_ir_builder_env_flags", {}))
        class_facts_before = local_class_facts(self)

        fn = self.current_function
        then_bb = fn.append_basic_block(name=self._fresh("if.then"))
        else_bb = fn.append_basic_block(name=self._fresh("if.else"))
        merge_bb = fn.append_basic_block(name=self._fresh("if.end"))

        if cond_i1 is None:
            self._bind_condition_exits(
                exit_blocks, exit_values, exit_true, exit_false, then_bb, else_bb,
            )
        else:
            self.builder.cbranch(cond_i1, then_bb, else_bb)

        self.builder.position_at_end(then_bb)
        self._emit_stmts(stmt.body)
        class_attr_state_then = dict(
            getattr(self, "_class_attr_runtime_state", {})
        )
        scaffold_facts_then = dict(self._ir_builder_env_flags)
        class_facts_then = local_class_facts(self)
        then_reaches_merge = not self._builder_block_is_terminated()
        if then_reaches_merge:
            self.builder.branch(merge_bb)

        self.builder.position_at_end(else_bb)
        self._class_attr_runtime_state = dict(class_attr_state_before)
        self._ir_builder_env_flags = dict(scaffold_facts_before)
        restore_local_class_facts(self, class_facts_before)
        if stmt.else_body:
            self._emit_stmts(stmt.else_body)
        class_attr_state_else = dict(
            getattr(self, "_class_attr_runtime_state", {})
        )
        scaffold_facts_else = dict(self._ir_builder_env_flags)
        else_reaches_merge = not self._builder_block_is_terminated()
        if else_reaches_merge:
            self.builder.branch(merge_bb)

        self.builder.position_at_end(merge_bb)
        merged_class_attr_state = {}
        merged_keys = []
        for key in class_attr_state_then:
            merged_keys.append(key)
        for key in class_attr_state_else:
            if key not in class_attr_state_then:
                merged_keys.append(key)
        for key in merged_keys:
            then_state = class_attr_state_then.get(key)
            else_state = class_attr_state_else.get(key)
            if then_state == else_state:
                if then_state is not None:
                    merged_class_attr_state[key] = then_state
            else:
                merged_class_attr_state[key] = "unknown"
        self._class_attr_runtime_state = merged_class_attr_state
        if then_reaches_merge and else_reaches_merge:
            self._ir_builder_env_flags = {
                name: kind
                for name, kind in scaffold_facts_then.items()
                if scaffold_facts_else.get(name) == kind
            }
            join_local_class_facts(self, class_facts_then, local_class_facts(self))
        elif then_reaches_merge:
            self._ir_builder_env_flags = scaffold_facts_then
            restore_local_class_facts(self, class_facts_then)
        elif else_reaches_merge:
            self._ir_builder_env_flags = scaffold_facts_else
        else:
            self._ir_builder_env_flags = scaffold_facts_before

    def _emit_if_expr(self, expr: IfExpr) -> ir.Value:
        """Lower ``then_e if cond else else_e`` into a diamond CFG plus phi."""
        if self._valueclass_payload_pointer_field_paths(expr.ty):
            return self._emit_valueclass_payload_expr(expr, expr.ty)
        # Scalar-only payloads still need an authoritative source when a
        # branch returns a boxed object. Select that owner before evaluation,
        # while keeping constructors and native aggregate results inline.
        scalar_payload_join = self._is_valueclass_payload_type(expr.ty)
        static_cond = self._static_bool_condition(expr.cond)
        raw_manual_join = (
            (getattr(self, "_runtime_port_module", False) or getattr(self, "_freestanding_module", False))
            and isinstance(expr.ty, RawPointerType)
            and isinstance(expr.then_e.ty, (RawPointerType, DynType))
            and isinstance(expr.else_e.ty, (RawPointerType, DynType))
        )
        raw_freestanding_join = (
            getattr(self, "_freestanding_module", False)
            and isinstance(expr.ty, DynType)
        )
        if static_cond is not None:
            selected = expr.then_e if static_cond else expr.else_e
            selected_val = (
                _emit_scalar_valueclass_conditional_branch(self, selected, expr.ty)
                if scalar_payload_join
                else self._emit_expr_for_type(selected, expr.ty)
            )
            if raw_manual_join and isinstance(selected_val.type, ir.PointerType):
                coerced = selected_val
            else:
                coerced = selected_val if raw_freestanding_join and isinstance(selected_val.type, ir.IntType) else self._coerce(selected_val, selected.ty, expr.ty, selected)
            if selected_val in self._cpy_values:
                if self._cpy_value_is_owned(selected_val):
                    return self._mark_owned_cpy_value(coerced)
                return self._mark_cpy_value(coerced)
            if (
                isinstance(coerced.type, ir.PointerType)
                and self._is_object(expr.ty)
                and self._if_expr_branches_are_owned(expr)
                and not self._expr_returns_unsafe_raw_pointer(selected)
            ):
                selected_is_owned = (
                    self._value_is_owned_object(selected_val)
                    or self._pcc_pointer_source_is_owned(selected)
                )
                if not selected_is_owned:
                    coerced = self._gc_retain(
                        coerced,
                        name=self._fresh("ternary.static.retain"),
                    )
                self._note_owned_object_value(coerced)
            return coerced

        result_ty = expr.ty
        cond_b = self._emit_condition_value(expr.cond)

        fn = self.current_function
        then_bb = fn.append_basic_block(name=self._fresh("ternary_true"))
        else_bb = fn.append_basic_block(name=self._fresh("ternary_false"))
        join_bb = fn.append_basic_block(name=self._fresh("ternary_end"))
        self.builder.cbranch(cond_b, then_bb, else_bb)

        self.builder.position_at_end(then_bb)
        then_val = (
            _emit_scalar_valueclass_conditional_branch(self, expr.then_e, result_ty)
            if scalar_payload_join
            else self._emit_expr_for_type(expr.then_e, result_ty)
        )
        if not ((raw_freestanding_join and isinstance(then_val.type, ir.IntType))
                or (raw_manual_join and isinstance(then_val.type, ir.PointerType))):
            then_val = self._note_scalar_box(
                then_val, self._coerce(then_val, expr.then_e.ty, result_ty, expr.then_e),
            )
        then_exit = self.builder._block

        self.builder.position_at_end(else_bb)
        else_val = (
            _emit_scalar_valueclass_conditional_branch(self, expr.else_e, result_ty)
            if scalar_payload_join
            else self._emit_expr_for_type(expr.else_e, result_ty)
        )
        if not ((raw_freestanding_join and isinstance(else_val.type, ir.IntType))
                or (raw_manual_join and isinstance(else_val.type, ir.PointerType))):
            else_val = self._note_scalar_box(
                else_val, self._coerce(else_val, expr.else_e.ty, result_ty, expr.else_e),
            )
        else_exit = self.builder._block

        phi_ty = self._storage_ir_type(result_ty)
        if raw_freestanding_join and isinstance(then_val.type, ir.IntType) and isinstance(else_val.type, ir.IntType):
            phi_ty = ir.IntType(max(then_val.type.width, else_val.type.width))
            if then_val.type.width < phi_ty.width:
                self.builder.position_at_end(then_exit)
                if then_val.type.width == 1 or getattr(expr.then_e.ty, "name", "") == "pcc.u64":
                    then_val = self.builder.zext(then_val, phi_ty, name=self._fresh("ternary.raw.zext"))
                else:
                    then_val = self.builder.sext(then_val, phi_ty, name=self._fresh("ternary.raw.sext"))
            if else_val.type.width < phi_ty.width:
                self.builder.position_at_end(else_exit)
                if else_val.type.width == 1 or getattr(expr.else_e.ty, "name", "") == "pcc.u64":
                    else_val = self.builder.zext(else_val, phi_ty, name=self._fresh("ternary.raw.zext"))
                else:
                    else_val = self.builder.sext(else_val, phi_ty, name=self._fresh("ternary.raw.sext"))
        cpy_result = False
        if isinstance(phi_ty, ir.PointerType):
            then_is_cpy = then_val in self._cpy_values
            else_is_cpy = else_val in self._cpy_values
            if then_is_cpy or else_is_cpy:
                cpy_result = True
                self.builder.position_at_end(then_exit)
                if not then_is_cpy:
                    then_val, then_owned = (
                        self._marshal_to_cpython_consuming_source(
                        then_val,
                        expr.then_e.ty,
                        expr.then_e,
                        )
                    )
                else:
                    then_owned = self._cpy_value_is_owned(then_val)
                self._guard_cpy_value_not_null(then_val)
                if then_owned:
                    self._forget_owned_cpy_value(then_val)
                else:
                    self.builder.call(self.runtime["py_cpy_incref"], [then_val])
                then_exit = self.builder._block

                self.builder.position_at_end(else_exit)
                if not else_is_cpy:
                    else_val, else_owned = (
                        self._marshal_to_cpython_consuming_source(
                        else_val,
                        expr.else_e.ty,
                        expr.else_e,
                        )
                    )
                else:
                    else_owned = self._cpy_value_is_owned(else_val)
                self._guard_cpy_value_not_null(else_val)
                if else_owned:
                    self._forget_owned_cpy_value(else_val)
                else:
                    self.builder.call(self.runtime["py_cpy_incref"], [else_val])
                else_exit = self.builder._block
            if not isinstance(then_val.type, ir.PointerType):
                self.builder.position_at_end(then_exit)
                then_val = self._note_scalar_box(then_val, marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    then_val,
                    expr.then_e.ty,
                ))
                then_exit = self.builder._block
            if not isinstance(else_val.type, ir.PointerType):
                self.builder.position_at_end(else_exit)
                else_val = self._note_scalar_box(else_val, marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    else_val,
                    expr.else_e.ty,
                ))
                else_exit = self.builder._block

        pcc_owned_result = (
            isinstance(phi_ty, ir.PointerType)
            and not cpy_result
            and (self._is_object(result_ty) or isinstance(result_ty, IntType))
            and self._if_expr_branches_are_owned(expr)
        )
        if pcc_owned_result:
            then_is_owned = (
                self._value_is_owned_object(then_val)
                or self._pcc_pointer_source_is_owned(expr.then_e)
            )
            if not then_is_owned:
                self.builder.position_at_end(then_exit)
                then_val = self._gc_retain(
                    then_val,
                    name=self._fresh("ternary.then.retain"),
                )
                then_exit = self.builder._block
            else_is_owned = (
                self._value_is_owned_object(else_val)
                or self._pcc_pointer_source_is_owned(expr.else_e)
            )
            if not else_is_owned:
                self.builder.position_at_end(else_exit)
                else_val = self._gc_retain(
                    else_val,
                    name=self._fresh("ternary.else.retain"),
                )
                else_exit = self.builder._block

        self.builder.position_at_end(then_exit)
        self.builder.branch(join_bb)
        self.builder.position_at_end(else_exit)
        self.builder.branch(join_bb)

        self.builder.position_at_end(join_bb)
        phi = self.builder.phi(phi_ty, name=self._fresh("ternary"))
        phi.add_incoming(then_val, then_exit)
        phi.add_incoming(else_val, else_exit)
        if cpy_result:
            return self._mark_owned_cpy_value(phi)
        if pcc_owned_result:
            self._note_owned_object_value(phi)
        return phi

    def _emit_if_expr_as_pcc_object(self, expr: IfExpr) -> ir.Value:
        """Lower a conditional expression whose result crosses an object boundary."""
        static_cond = self._static_bool_condition(expr.cond)
        if static_cond is not None:
            selected = expr.then_e if static_cond else expr.else_e
            return self._emit_expr_as_pcc_object(selected)

        cond_b = self._emit_condition_value(expr.cond)

        fn = self.current_function
        then_bb = fn.append_basic_block(name=self._fresh("ternary_obj_true"))
        else_bb = fn.append_basic_block(name=self._fresh("ternary_obj_false"))
        join_bb = fn.append_basic_block(name=self._fresh("ternary_obj_end"))
        self.builder.cbranch(cond_b, then_bb, else_bb)

        self.builder.position_at_end(then_bb)
        then_val = self._own_if_expr_branch(
            expr, expr.then_e, self._emit_expr_as_pcc_object(expr.then_e), "then",
        )
        then_exit = self.builder._block

        self.builder.position_at_end(else_bb)
        else_val = self._own_if_expr_branch(
            expr, expr.else_e, self._emit_expr_as_pcc_object(expr.else_e), "else",
        )
        else_exit = self.builder._block

        self.builder.position_at_end(then_exit)
        self.builder.branch(join_bb)
        self.builder.position_at_end(else_exit)
        self.builder.branch(join_bb)

        self.builder.position_at_end(join_bb)
        phi = self.builder.phi(_CSTR, name=self._fresh("ternary.obj"))
        phi.add_incoming(then_val, then_exit)
        phi.add_incoming(else_val, else_exit)
        if self._if_expr_branches_are_owned(expr):
            self._note_owned_object_value(phi)
        return phi

    def _if_expr_branches_are_owned(self, expr: IfExpr) -> bool:
        """Whether both branches of an object conditional hand over a reference.

        A runtime module counts references by hand and also selects raw
        addresses, which have no type of their own, so nothing is retained
        there: ``a if c else b`` is the selected value, as in an ``if``.
        """
        return not (
            getattr(self, "_runtime_port_module", False)
            or getattr(self, "_freestanding_module", False)
            or self._expr_returns_unsafe_raw_pointer(expr)
        )

    def _own_if_expr_branch(self, expr: IfExpr, branch: Expr, value, which: str):
        """``value`` of one branch as a reference the joined result may own."""
        if self._if_expr_branches_are_owned(expr):
            borrowed = not (
                self._value_is_never_gc_object(value)
                or self._value_is_owned_object(value)
                or self._pcc_pointer_source_is_owned(branch)
            )
        else:
            borrowed = isinstance(branch, Name) and self._exact_int_env_flags.get(
                branch.ident, False,
            )
        if not borrowed:
            return value
        return self._gc_retain(value, name=self._fresh("ternary.obj." + which + ".retain"))

    def _emit_while(self, stmt: While) -> None:
        if stmt.else_body and self._generator_ctx_stack:
            self._emit_stmts(resumable_loop_else(self, stmt))
            return
        if stmt.else_body:
            broke_name = self._fresh("whileelse_broke")
            span = stmt.span
            broke_lit_false = BoolLit(
                span=span,
                ty=BoolType(name="bool"),
                value=False,
            )
            broke_lit_true = BoolLit(
                span=span,
                ty=BoolType(name="bool"),
                value=True,
            )
            broke_ref = Name(
                span=span,
                ty=BoolType(name="bool"),
                ident=broke_name,
            )
            set_broke_true = Assign(
                span=span,
                targets=(broke_ref,),
                value=broke_lit_true,
                annotation=BoolType(name="bool"),
            )

            ir_ty = self._map_type(BoolType(name="bool"))
            alloca = self._alloca_in_entry(
                ir_ty,
                name=f"{broke_name}.addr",
            )
            self.builder.store(ir.Constant(ir_ty, 0), alloca)
            self.env[broke_name] = (alloca, ir_ty, BoolType(name="bool"))

            new_stmt = _replace(
                stmt,
                body=_tag_loop_breaks(stmt.body, set_broke_true),
                else_body=(),
            )
            self._emit_while(new_stmt)
            broke_val = self.builder.load(
                alloca,
                name=self._fresh("whileelse.broke"),
            )
            should_else = self.builder.icmp_unsigned(
                "==",
                broke_val,
                ir.Constant(ir_ty, 0),
                name=self._fresh("whileelse.should_else"),
            )
            else_bb = self.current_function.append_basic_block(
                name=self._fresh("whileelse.else"),
            )
            end_bb = self.current_function.append_basic_block(
                name=self._fresh("whileelse.end"),
            )
            self.builder.cbranch(should_else, else_bb, end_bb)
            self.builder.position_at_end(else_bb)
            self._emit_stmts(stmt.else_body)
            if not self._builder_block_is_terminated():
                self.builder.branch(end_bb)
            self.builder.position_at_end(end_bb)
            return
        fn = self.current_function
        class_attr_state_before = dict(
            getattr(self, "_class_attr_runtime_state", {})
        )
        cond_bb = fn.append_basic_block(name=self._fresh("while.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("while.body"))
        latch_bb = fn.append_basic_block(name=self._fresh("while.latch"))
        end_bb = fn.append_basic_block(name=self._fresh("while.end"))

        self.builder.branch(cond_bb)
        self.builder.position_at_end(cond_bb)
        if _jumping_conditions_enabled() and (
            isinstance(stmt.cond, BoolExpr) or self._is_text_test(stmt.cond) or _mask_test(stmt.cond)
        ):
            exit_blocks: list = []
            exit_values: list = []
            exit_true: list = []
            exit_false: list = []
            self._emit_condition_exits(
                stmt.cond, exit_blocks, exit_values, exit_true, exit_false,
            )
            self._bind_condition_exits(
                exit_blocks, exit_values, exit_true, exit_false, body_bb, end_bb,
            )
        else:
            cond_i1 = self._emit_condition_value(stmt.cond)
            self.builder.cbranch(cond_i1, body_bb, end_bb)

        self.loop_stack.append((latch_bb, end_bb, self._loop_finally_base()))
        self.builder.position_at_end(body_bb)
        self._class_attr_runtime_state = dict(class_attr_state_before)
        old_class_attr_loop_depth = getattr(
            self,
            "_class_attr_mutation_in_loop_depth",
            0,
        )
        self._class_attr_mutation_in_loop_depth = old_class_attr_loop_depth + 1
        self._emit_stmts(stmt.body)
        self._class_attr_mutation_in_loop_depth = old_class_attr_loop_depth
        class_attr_state_body = dict(
            getattr(self, "_class_attr_runtime_state", {})
        )
        if not self._builder_block_is_terminated():
            self.builder.branch(latch_bb)
        self.loop_stack.pop()

        self.builder.position_at_end(latch_bb)
        self._emit_application_safepoint(runs_signal_handlers=True)
        self.builder.branch(cond_bb)

        self.builder.position_at_end(end_bb)
        merged_class_attr_state = dict(class_attr_state_before)
        for key in class_attr_state_body:
            before_state = class_attr_state_before.get(key)
            body_state = class_attr_state_body.get(key)
            if before_state == body_state:
                if body_state is not None:
                    merged_class_attr_state[key] = body_state
            else:
                merged_class_attr_state[key] = "unknown"
        self._class_attr_runtime_state = merged_class_attr_state
