"""Misc statement/expression lowering helpers for L1CodeGen."""
from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Attr, ByteArrayType, Call, BoolType, DynType, ExprStmt, IntType, Name, Subscript
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_BYTEARRAY, PY_TYPE_LIST
from pcc.frontends.python.codegen.for_loop_lowering import _for_prepare_owned_object_target, _for_store_owned_target
from pcc.frontends.python.codegen.method_call_lowering import _method_pointer_provenance
from pcc.frontends.python.codegen.lambda_helpers_lowering import lambda_local_slot
from pcc.frontends.python.codegen.local_bound_lowering import is_preplanned_owned_local, mark_local_bound
from pcc.frontends.python.codegen.builtin_exceptions import builtin_call_is_rebound
from pcc.frontends.python.codegen.ownership_lowering import note_owned_cell

_I64 = ir.IntType(64)


class StmtMiscLoweringMixin:
    def _emit_expr_stmt(self, stmt: ExprStmt) -> None:
        # Special-case top-level ``print(...)``.
        expr = stmt.expr
        if (
            isinstance(expr, Call)
            and isinstance(expr.func, Name)
            and expr.func.ident == "print"
            and not builtin_call_is_rebound(self, expr)
            and not self._builtin_call_takes_wrapper(expr, "print")
        ):
            self._emit_print_call(expr)
            return
        if isinstance(expr, Call) and self._maybe_emit_static_test_runner_stmt(expr):
            return
        if isinstance(expr, Call) and isinstance(expr.func, Attr):
            native_gc_callbacks_method = self._emit_native_gc_callbacks_method(expr)
            if native_gc_callbacks_method is not None:
                return
        if isinstance(expr, Call) and self._maybe_emit_bytearray_extend_stmt(expr):
            return
        if isinstance(expr, Call) and self._maybe_emit_bytearray_append_stmt(expr):
            return
        if isinstance(expr, Call) and self._maybe_emit_bytearray_insert_stmt(expr):
            return
        # A None sink requests disposal only when a producer explicitly
        # identifies this exact expression's final owned root. It does not
        # request boxing, alter call dispatch, or consume nested arguments.
        # Producers without that contract keep the ordinary value cleanup.
        self._slot_call_result_sinks.append((expr, None, False))
        try:
            if (isinstance(expr, Call) and isinstance(expr.func, Name) and expr.func.ident == "int"
                    and isinstance(expr.ty, IntType)):
                # ``int(text)`` as a check: its value has any size and no use.
                value = self._emit_exact_int_operand_object(expr)
            else:
                value = self._emit_expr(expr)
        finally:
            _expression, _slot, discarded = self._slot_call_result_sinks.pop()
        if discarded:
            return
        if value in self._cpy_values:
            if self._cpy_value_is_owned(value):
                self._guard_cpy_value_not_null(value)
                self.builder.call(self.runtime["py_cpy_decref"], [value])
                self._forget_owned_cpy_value(value)
            return
        self._gc_release_if_owned(value, expr)

    def _maybe_emit_bytearray_extend_stmt(self, expr: Call) -> bool:
        if (
            not isinstance(expr.func, Attr)
            or expr.func.name != "extend"
            or len(expr.args) != 1
            or expr.kwargs
        ):
            return False
        target = expr.func.obj
        if not isinstance(target, (Name, Attr, Subscript)):
            return False
        if isinstance(target.ty, ByteArrayType):
            self._emit_bytearray_extend_store(target, expr.args[0], expr.span)
            return True
        if isinstance(target.ty, DynType) and isinstance(target, Attr):
            return self._emit_dyn_attr_bytearray_extend_stmt(expr, target)
        return False

    def _emit_bytearray_extend_store(self, target, arg_expr, span) -> None:
        recv_obj = self._emit_as_object(target)
        arg_obj = self._emit_as_object(arg_expr)
        result = self.builder.call(
            self.runtime["py_bytearray_extend"],
            [recv_obj, arg_obj],
            name=self._fresh("bytearray.extend"),
        )
        self._emit_post_call_err_check(span)
        self._gc_release_if_owned(arg_obj, arg_expr)
        self.builder.call(self.runtime["py_decref"], [result])
        self._gc_release_if_owned(recv_obj, target)

    def _emit_dyn_attr_bytearray_extend_stmt(self, expr: Call, target: Attr) -> bool:
        if self.current_function is None:
            return False
        recv_obj = self._emit_as_object(target)
        tag = self.builder.call(
            self.runtime["py_obj_type_tag"],
            [recv_obj],
            name=self._fresh("dyn.extend.recv.tag"),
        )
        is_bytearray = self.builder.icmp_signed(
            "==",
            tag,
            ir.Constant(_I64, PY_TYPE_BYTEARRAY),
            name=self._fresh("dyn.extend.recv.is_bytearray"),
        )
        fn = self.current_function
        bytearray_bb = fn.append_basic_block(name=self._fresh("dyn.extend.bytearray"))
        not_bytearray_bb = fn.append_basic_block(
            name=self._fresh("dyn.extend.not_bytearray")
        )
        list_bb = fn.append_basic_block(name=self._fresh("dyn.extend.list"))
        generic_bb = self._append_unlikely_block("dyn.extend.generic")
        done_bb = fn.append_basic_block(name=self._fresh("dyn.extend.done"))
        self.builder.cbranch(is_bytearray, bytearray_bb, not_bytearray_bb)

        self.builder.position_at_end(bytearray_bb)
        arg_obj = self._emit_as_object(expr.args[0])
        result = self.builder.call(
            self.runtime["py_bytearray_extend"],
            [recv_obj, arg_obj],
            name=self._fresh("dyn.bytearray.extend"),
        )
        self._emit_post_call_err_check(expr.span)
        self._gc_release_if_owned(arg_obj, expr.args[0])
        self.builder.call(self.runtime["py_decref"], [result])
        self.builder.branch(done_bb)

        self.builder.position_at_end(not_bytearray_bb)
        is_list = self.builder.icmp_signed(
            "==",
            tag,
            ir.Constant(_I64, PY_TYPE_LIST),
            name=self._fresh("dyn.extend.recv.is_list"),
        )
        self.builder.cbranch(is_list, list_bb, generic_bb)

        self.builder.position_at_end(list_bb)
        self._emit_dyn_list_native_method(recv_obj, expr)
        self.builder.branch(done_bb)

        self.builder.position_at_end(generic_bb)
        fallback_value = self._emit_generic_dyn_method_call_on_value(
            recv_obj,
            "extend",
            expr,
        )
        self._gc_release_if_owned(fallback_value, expr)
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        # getattr returns a NEW reference; replacing the attribute releases
        # only the container's old reference, not this receiver temporary.
        # Typed field/local reads can be borrowed, so use recorded ownership.
        self._gc_release_if_owned(recv_obj, target)
        return True

    def _maybe_emit_bytearray_append_stmt(self, expr: Call) -> bool:
        if (
            not isinstance(expr.func, Attr)
            or expr.func.name != "append"
            or len(expr.args) != 1
            or expr.kwargs
        ):
            return False
        target = expr.func.obj
        if not isinstance(target, (Name, Attr, Subscript)):
            return False
        if isinstance(target.ty, ByteArrayType):
            self._emit_bytearray_append_store(target, expr.args[0], expr.span)
            return True
        if isinstance(target.ty, DynType) and isinstance(target, Attr):
            return self._emit_dyn_attr_bytearray_append_stmt(expr, target)
        return False

    def _emit_bytearray_append_store(self, target, arg_expr, span) -> None:
        recv_obj = self._emit_as_object(target)
        arg_obj = self._emit_as_object(arg_expr)
        result = self.builder.call(
            self.runtime["py_bytearray_append"],
            [recv_obj, arg_obj],
            name=self._fresh("bytearray.append"),
        )
        self._emit_post_call_err_check(span)
        self._gc_release_if_owned(arg_obj, arg_expr)
        self.builder.call(self.runtime["py_decref"], [result])
        self._gc_release_if_owned(recv_obj, target)

    def _maybe_emit_bytearray_insert_stmt(self, expr: Call) -> bool:
        if (
            not isinstance(expr.func, Attr)
            or expr.func.name != "insert"
            or len(expr.args) != 2
            or expr.kwargs
        ):
            return False
        target = expr.func.obj
        if not isinstance(target, (Name, Attr, Subscript)):
            return False
        if isinstance(target.ty, ByteArrayType):
            self._emit_bytearray_insert_store(
                target, expr.args[0], expr.args[1], expr.span
            )
            return True
        return False

    def _emit_bytearray_insert_store(
        self, target, index_expr, value_expr, span
    ) -> None:
        recv_obj = self._emit_as_object(target)
        index_obj = self._emit_as_object(index_expr)
        value_obj = self._emit_as_object(value_expr)
        result = self.builder.call(
            self.runtime["py_bytearray_insert"],
            [recv_obj, index_obj, value_obj],
            name=self._fresh("bytearray.insert"),
        )
        self._emit_post_call_err_check(span)
        self._gc_release_if_owned(index_obj, index_expr)
        self._gc_release_if_owned(value_obj, value_expr)
        self.builder.call(self.runtime["py_decref"], [result])
        self._gc_release_if_owned(recv_obj, target)

    def _emit_dyn_attr_bytearray_append_stmt(self, expr: Call, target: Attr) -> bool:
        if self.current_function is None:
            return False
        recv_obj = self._emit_as_object(target)
        tag = self.builder.call(
            self.runtime["py_obj_type_tag"],
            [recv_obj],
            name=self._fresh("dyn.append.recv.tag"),
        )
        is_bytearray = self.builder.icmp_signed(
            "==",
            tag,
            ir.Constant(_I64, PY_TYPE_BYTEARRAY),
            name=self._fresh("dyn.append.recv.is_bytearray"),
        )
        fn = self.current_function
        bytearray_bb = fn.append_basic_block(name=self._fresh("dyn.append.bytearray"))
        not_bytearray_bb = fn.append_basic_block(
            name=self._fresh("dyn.append.not_bytearray")
        )
        list_bb = fn.append_basic_block(name=self._fresh("dyn.append.list"))
        generic_bb = self._append_unlikely_block("dyn.append.generic")
        done_bb = fn.append_basic_block(name=self._fresh("dyn.append.done"))
        self.builder.cbranch(is_bytearray, bytearray_bb, not_bytearray_bb)

        self.builder.position_at_end(bytearray_bb)
        arg_obj = self._emit_as_object(expr.args[0])
        result = self.builder.call(
            self.runtime["py_bytearray_append"],
            [recv_obj, arg_obj],
            name=self._fresh("dyn.bytearray.append"),
        )
        self._emit_post_call_err_check(expr.span)
        self._gc_release_if_owned(arg_obj, expr.args[0])
        self.builder.call(self.runtime["py_decref"], [result])
        self.builder.branch(done_bb)

        self.builder.position_at_end(not_bytearray_bb)
        is_list = self.builder.icmp_signed(
            "==",
            tag,
            ir.Constant(_I64, PY_TYPE_LIST),
            name=self._fresh("dyn.append.recv.is_list"),
        )
        self.builder.cbranch(is_list, list_bb, generic_bb)

        self.builder.position_at_end(list_bb)
        self._emit_dyn_list_native_method(recv_obj, expr)
        self.builder.branch(done_bb)

        self.builder.position_at_end(generic_bb)
        fallback_value = self._emit_generic_dyn_method_call_on_value(
            recv_obj,
            "append",
            expr,
        )
        self._gc_release_if_owned(fallback_value, expr)
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        self._gc_release_if_owned(recv_obj, target)
        return True

    def _emit_walrus(self, expr: Call) -> ir.Value:
        """Lower ``x := value`` from the ``_walrus`` sentinel emitted
        by ``pcc.frontends.python.py_lift._e_Assign`` — evaluate the value,
        store into ``x`` via the name-assign helper, return the value
        for use in the surrounding expression."""
        if len(expr.args) != 2:
            raise L1CodegenError("_walrus sentinel expects (target, value) args")
        target, value_expr = expr.args
        lambda_slot = lambda_local_slot(self, target.ident) if isinstance(target, Name) else None
        if lambda_slot is not None:
            return self._emit_lambda_walrus(expr, lambda_slot)
        # direct valueclass constructors store as payloads (mirrors the
        # plain-assignment lowering), not identity instances
        value_payload = self._maybe_emit_valueclass_constructor_payload(
            value_expr.ty,
            value_expr,
        )
        exact_value = None
        rhs_published = False
        result_root = self._slot_call_result_sink(expr)
        if (
            value_payload is None
            and isinstance(value_expr.ty, (IntType, BoolType))
            and (self._walrus_target_needs_exact_int(target)
                 or result_root is not None
                 and self._int_expr_needs_exact_object_boundary(value_expr))
        ):
            if result_root is None:
                exact_value = self._emit_exact_int_operand_object(value_expr)
            else:
                # The operand protocol keeps the integer rooted until the
                # surrounding operand's root owns it.
                operand = self._emit_slot_call_operand(value_expr, "walrus.integer")
                previous = self._current_try_err_block()
                saved_cpy = self._cpy_operand_cleanup_block
                self._try_err_block = self._slot_call_cleanup_block(
                    (operand,), previous if previous is not None else self._ensure_fn_err_exit(),
                )
                self._cpy_operand_cleanup_block = self._try_err_block
                try:
                    moved = self._emit_root_slot_move(result_root, operand, label="walrus.integer.move")
                    self._slot_call_check_status(moved, "walrus integer owner move", value_expr.span)
                finally:
                    self._try_err_block = previous
                    self._cpy_operand_cleanup_block = saved_cpy
                self._release_slot_call_roots((operand,))
                self._slot_call_note_published(result_root)
                exact_value = self.builder.load(result_root, name=self._fresh("walrus.rhs"))
                self._note_owned_object_value(exact_value)
                rhs_published = True
        if value_payload is not None:
            value = value_payload
        elif exact_value is not None:
            value = exact_value
        elif result_root is not None:
            # Let a nested result producer publish before its own cleanup.
            self._slot_call_result_sinks.append((value_expr, result_root, False))
            try:
                value = self._emit_expr(value_expr)
            finally:
                _rhs, _root, rhs_published = self._slot_call_result_sinks.pop()
            if rhs_published:
                value = self.builder.load(result_root, name=self._fresh("walrus.rhs"))
                self._note_owned_object_value(value)
        else:
            value = self._emit_expr(value_expr)
        provenance = _method_pointer_provenance(
            self, value, value_expr.ty, source_expr=value_expr,
            newly_owned=self._owned_release_needed(value, value_expr),
        )
        if provenance[1]:
            # The expression result and each target binding have independent
            # lifetimes. Normalize the result to NEW, including borrowed RHSs.
            if not provenance[3]:
                value = self._gc_retain(value, name=self._fresh("walrus.result"))
            self._note_owned_object_value(value)
            # When a surrounding operand supplies an empty authoritative
            # root, publish before the assignment can release its old owner
            # and execute a finalizer. The target retains its own copy.
            if result_root is not None and not rhs_published:
                self._publish_slot_call_owned(result_root, value, label="walrus result")
        else:
            result_root = None
        if isinstance(target, Call) and self._is_walrus_sentinel(target):
            self._store_walrus_chain_target(target, value, value_expr.ty)
            return self.builder.load(result_root, name=self._fresh("walrus.current")) if result_root is not None else value
        if not isinstance(target, (Name, Attr, Subscript)):
            raise NotImplementedError(
                "walrus target must be a plain Name, Attr, or Subscript"
            )
        if isinstance(target, Name):
            self._store_walrus_single_target(target, value, value_expr.ty)
        else:
            if isinstance(target, Attr):
                self._emit_attr_store_value(target, value, value_expr.ty)
            else:
                self._emit_subscript_store_value(target, value, value_expr.ty)
        if value_payload is not None:
            # the surrounding expression sees an object (the walrus expr is
            # Dyn-typed); the local keeps the payload storage
            boxed = self._emit_valueclass_payload_to_object(
                value_payload,
                value_expr.ty,
            )
            if boxed is not None:
                return boxed
        if result_root is not None:
            return self.builder.load(result_root, name=self._fresh("walrus.current"))
        return value

    def _emit_lambda_walrus(self, expr: Call, slot: ir.Value) -> ir.Value:
        """``name := value`` in a lambda, whose locals live in root slots.

        The value stays in an operand root of its own: storing it can release
        the name's old value and so run a finalizer.
        """
        target, value_expr = expr.args
        result_root = self._slot_call_result_sink(expr)
        operand = self._emit_slot_call_operand(value_expr, "walrus.value")
        previous = self._current_try_err_block()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block(
            (operand,), previous if previous is not None else self._ensure_fn_err_exit(),
        )
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            binding = self._gc_retain(
                self.builder.load(operand, name=self._fresh("walrus.current")),
                name=self._fresh("walrus.binding"),
            )
            # The slot owns its value and is empty until the first store.
            self.builder.call(
                self.runtime["pcc_gc_store_root_take"], [self._as_gc_ptr(slot), binding],
            )
            mark_local_bound(self, target.ident)
            if result_root is not None:
                moved = self._emit_root_slot_move(result_root, operand, label="walrus.move")
                self._slot_call_check_status(moved, "walrus owner move", expr.span)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if result_root is None:
            return self._take_slot_call_root(operand, source_expr=expr)
        self._release_slot_call_roots((operand,))
        self._slot_call_note_published(result_root)
        value = self.builder.load(result_root, name=self._fresh("walrus.result"))
        self._note_owned_object_value(value)
        return value

    def _is_walrus_sentinel(self, expr) -> bool:
        # Total over expressions on purpose.  Half the call sites guarded with
        # isinstance(..., Call) first and half did not, so a Subscript reached
        # the .func read and crashed the frontend.  One predicate that answers
        # for any node beats four call-site guards a new caller can forget.
        return (
            isinstance(expr, Call)
            and isinstance(expr.func, Name)
            and expr.func.ident in ("_walrus", "__walrus__")
            and len(expr.args) == 2
        )

    def _walrus_target_needs_exact_int(self, target) -> bool:
        if isinstance(target, Name):
            return (
                target.ident
                in getattr(self, "_planned_exact_int_local_names", set())
                and isinstance(target.ty, IntType)
            )
        if isinstance(target, Call) and self._is_walrus_sentinel(target):
            return self._walrus_target_needs_exact_int(
                target.args[0]
            ) or self._walrus_target_needs_exact_int(target.args[1])
        return False

    def _walrus_replaced_owner_flag(self, target: Name, value: ir.Value):
        """The ownership flag of a slot that takes ``value`` without a reference.

        A module that also handles raw addresses stores an uncertain value as
        an ordinary assignment does: the slot gives up the object it owned and
        the flag says that it only borrows the new one. The other slots follow
        their own replacement rule in _store_value_at_name.
        """
        entry = self.env.get(target.ident)
        if (entry is None or self.current_func_def is None
                or not isinstance(value.type, ir.PointerType)
                or not isinstance(entry[1], ir.PointerType)
                or target.ident in self._current_global_names
                or target.ident in getattr(self, "_planned_exact_int_local_names", set())
                or is_preplanned_owned_local(self, target.ident, entry[0])):
            return None
        return self._owned_local_flag_for(target.ident, entry[0])

    def _store_walrus_single_target(self, target, value: ir.Value, value_ty) -> None:
        if isinstance(target, Name):
            if (
                self.current_func_def is not None
                and target.ident not in getattr(self, "_current_global_names", set())
                and target.ident not in getattr(self, "_planned_exact_int_local_names", set())
                and self._value_is_owned_object(value)
            ):
                # A plain pointer store does not retain or register a local.
                # Use the shared replaceable-owner slot protocol so consuming
                # the surrounding truth test cannot destroy this binding.
                slot = _for_prepare_owned_object_target(self, target.ident, value_ty)
                binding = self._gc_retain(value, name=self._fresh("walrus.binding"))
                _for_store_owned_target(self, target.ident, slot, binding)
                mark_local_bound(self, target.ident)
                return
            flag = self._walrus_replaced_owner_flag(target, value)
            kept = None
            if flag is not None:
                kept = self._emit_release_owned_local_if_flagged(
                    target.ident, self.env[target.ident][0], incoming=value,
                )
            self._store_value_at_name(
                target,
                value,
                value_ty,
                value_is_owned=False,
            )
            if flag is not None:
                note_owned_cell(self, flag, kept)
            return
        if isinstance(target, Attr):
            self._emit_attr_store_value(target, value, value_ty)
            return
        if isinstance(target, Subscript):
            self._emit_subscript_store_value(target, value, value_ty)
            return
        if isinstance(target, Call) and self._is_walrus_sentinel(target):
            self._store_walrus_chain_target(target, value, value_ty)
            return
        raise NotImplementedError(
            "walrus target must be a plain Name, Attr, or Subscript"
        )

    def _store_walrus_chain_target(self, target: Call, value: ir.Value, value_ty) -> None:
        """Store one value into a chained assignment encoded by py_lift.

        ``a = b = c`` is represented as ``a = _walrus(b, c)``. Longer
        chains can put a nested ``_walrus`` in target position; in that case
        the right-hand name is another assignment target, not a value to
        re-evaluate.
        """
        lhs, rhs_target = target.args
        if isinstance(rhs_target, Call) and self._is_walrus_sentinel(rhs_target):
            self._store_walrus_chain_target(rhs_target, value, value_ty)
        elif isinstance(rhs_target, (Name, Attr, Subscript)):
            self._store_walrus_single_target(rhs_target, value, value_ty)
        self._store_walrus_single_target(lhs, value, value_ty)
