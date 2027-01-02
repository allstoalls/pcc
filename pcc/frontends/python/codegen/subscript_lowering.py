"""Subscript and slice lowering helpers for L1CodeGen."""

from __future__ import annotations

import os
import sys
from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import BinOp, BoolType, ByteArrayType, BytesType, Call, DictType, DynType, Expr, FloatType, IntLit, IntType, ListExpr, ListType, Name, Slice, StrType, Subscript, TupleExpr, UnaryOp, TupleType, Type, ValueArrayType
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.cpy_import_state import live_import_expr_binding
from pcc.frontends.python.codegen.operand_owner import PLAIN_OPERANDS, own_operand
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global

_I8 = ir.IntType(8)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


def native_owned_getitem_runtime(receiver: Type, index: Type) -> str | None:
    """Select the typed container getter whose native ABI returns a NEW reference."""
    if isinstance(receiver, DictType):
        return "py_dict_getitem"
    if isinstance(index, (IntType, BoolType)):
        if isinstance(receiver, ListType):
            return "py_list_getitem"
        if isinstance(receiver, TupleType):
            return "py_tuple_getitem"
    return None


def _same_type_kind(a: Type, b: Type) -> bool:
    return type(a) is type(b)


class SubscriptLoweringMixin:
    def _emit_value_array_subscript_load(self, expr: Subscript) -> ir.Value:
        array_ty = expr.obj.ty
        payload = self._emit_expr(expr.obj)
        index_value = self._emit_expr(expr.idx)

        if isinstance(index_value.type, ir.PointerType):
            if index_value in self._cpy_values:
                index_i64 = self.builder.call(
                    self.runtime["py_cpy_to_i64"],
                    [index_value],
                    name=self._fresh("value.array.cpy.index"),
                )
                self._emit_post_call_err_check(expr.span)
                self._gc_release_if_owned(index_value, expr.idx)
            else:
                overflow_slot = self._alloca_in_entry(
                    ir.IntType(32),
                    name=self._fresh("value.array.index.overflow"),
                )
                self.builder.store(ir.Constant(ir.IntType(32), 0), overflow_slot)
                index_i64 = self.builder.call(
                    self.runtime["py_int_to_i64"],
                    [index_value, overflow_slot],
                    name=self._fresh("value.array.index"),
                )
                overflow = self.builder.load(
                    overflow_slot,
                    name=self._fresh("value.array.index.overflow.flag"),
                )
                overflowed = self.builder.icmp_signed(
                    "!=",
                    overflow,
                    ir.Constant(ir.IntType(32), 0),
                    name=self._fresh("value.array.index.overflowed"),
                )
                self._gc_release_if_owned(index_value, expr.idx)
                overflow_bb = self.current_function.append_basic_block(
                    name=self._fresh("value.array.index.overflow"),
                )
                converted_bb = self.current_function.append_basic_block(
                    name=self._fresh("value.array.index.converted"),
                )
                self.builder.cbranch(overflowed, overflow_bb, converted_bb)

                self.builder.position_at_end(overflow_bb)
                overflow_exc = self.builder.call(
                    self.runtime["py_exc_new"],
                    [
                        ir.Constant(_I64, 15),
                        self._pooled_cstr_ptr(
                            "pcc.array index does not fit in a signed 64-bit integer",
                            ".value.array.index.overflow.msg",
                        ),
                    ],
                    name=self._fresh("value.array.index.overflow.exc"),
                )
                self.builder.call(self.runtime["py_raise"], [overflow_exc])
                self._gc_release(overflow_exc)
                frame_exc = self.builder.call(
                    self.runtime["py_current_exception"],
                    [],
                    name=self._fresh("value.array.index.overflow.frame"),
                )
                self._emit_exception_frame(frame_exc, expr.span)
                err_target = self._current_try_err_block()
                if err_target is None:
                    err_target = self._ensure_fn_err_exit()
                self.builder.branch(err_target)
                self.builder.position_at_end(converted_bb)
        else:
            index_i64 = self._to_int64(index_value, expr.idx.ty)
            self._gc_release_if_owned(index_value, expr.idx)
        is_negative = self.builder.icmp_signed(
            "<",
            index_i64,
            ir.Constant(_I64, 0),
            name=self._fresh("value.array.index.negative"),
        )
        from_end = self.builder.add(
            index_i64,
            ir.Constant(_I64, array_ty.length),
            name=self._fresh("value.array.index.from_end"),
        )
        normalized = self.builder.select(
            is_negative,
            from_end,
            index_i64,
            name=self._fresh("value.array.index.normalized"),
        )
        at_least_zero = self.builder.icmp_signed(
            ">=",
            normalized,
            ir.Constant(_I64, 0),
            name=self._fresh("value.array.index.nonnegative"),
        )
        below_length = self.builder.icmp_signed(
            "<",
            normalized,
            ir.Constant(_I64, array_ty.length),
            name=self._fresh("value.array.index.below_length"),
        )
        in_bounds = self.builder.and_(
            at_least_zero,
            below_length,
            name=self._fresh("value.array.index.in_bounds"),
        )
        bounds_ok_bb = self.current_function.append_basic_block(
            name=self._fresh("value.array.index.bounds_ok"),
        )
        bounds_error_bb = self.current_function.append_basic_block(
            name=self._fresh("value.array.index.bounds_error"),
        )
        self.builder.cbranch(in_bounds, bounds_ok_bb, bounds_error_bb)

        self.builder.position_at_end(bounds_error_bb)
        bounds_exc = self.builder.call(
            self.runtime["py_exc_new"],
            [
                ir.Constant(_I64, 5),
                self._pooled_cstr_ptr(
                    "pcc.array index out of range",
                    ".value.array.index.bounds.msg",
                ),
            ],
            name=self._fresh("value.array.index.bounds.exc"),
        )
        self.builder.call(self.runtime["py_raise"], [bounds_exc])
        self._gc_release(bounds_exc)
        frame_exc = self.builder.call(
            self.runtime["py_current_exception"],
            [],
            name=self._fresh("value.array.index.bounds.frame"),
        )
        self._emit_exception_frame(frame_exc, expr.span)
        err_target = self._current_try_err_block()
        if err_target is None:
            err_target = self._ensure_fn_err_exit()
        self.builder.branch(err_target)

        self.builder.position_at_end(bounds_ok_bb)
        elem_ir_ty = self._valueclass_payload_ir_type(array_ty.elem)
        result_slot = self._alloca_in_entry(
            elem_ir_ty,
            name=self._fresh("value.array.index.result"),
        )
        done_bb = self.current_function.append_basic_block(
            name=self._fresh("value.array.index.done"),
        )
        candidate = 0
        while candidate < array_ty.length:
            match_bb = self.current_function.append_basic_block(
                name=self._fresh(f"value.array.index.match{candidate}"),
            )
            next_bb = self.current_function.append_basic_block(
                name=self._fresh(f"value.array.index.next{candidate}"),
            )
            matches = self.builder.icmp_signed(
                "==",
                normalized,
                ir.Constant(_I64, candidate),
                name=self._fresh(f"value.array.index.is{candidate}"),
            )
            self.builder.cbranch(matches, match_bb, next_bb)

            self.builder.position_at_end(match_bb)
            if candidate == 0:
                selected = self.builder.extract_value(payload, [0])
            elif candidate == 1:
                selected = self.builder.extract_value(payload, [1])
            elif candidate == 2:
                selected = self.builder.extract_value(payload, [2])
            elif candidate == 3:
                selected = self.builder.extract_value(payload, [3])
            elif candidate == 4:
                selected = self.builder.extract_value(payload, [4])
            elif candidate == 5:
                selected = self.builder.extract_value(payload, [5])
            else:
                selected = self.builder.extract_value(payload, [6])
            self.builder.store(selected, result_slot)
            self.builder.branch(done_bb)

            self.builder.position_at_end(next_bb)
            candidate += 1

        fallback = self.builder.extract_value(payload, [0])
        self.builder.store(fallback, result_slot)
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        return self.builder.load(
            result_slot,
            name=self._fresh("value.array.index.value"),
        )

    def _emit_index_expr_as_i64(self, expr: Expr) -> ir.Value:
        # This helper's callers are exact list/tuple get/setitem. Their index
        # narrowing requires IndexError, without rewriting an OverflowError
        # raised by __index__ itself. Keep machine/scalar and CPython paths
        # below; native managed operands must originate in an existing caller
        # root or a producer that publishes directly into its registered sink.
        cpython = self._expr_looks_cpython(expr)
        if not isinstance(expr.ty, (IntType, BoolType)) and not cpython:
            root = self._emit_slot_call_operand(expr, "index.receiver")
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            self._try_err_block = self._slot_call_cleanup_block((root,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            try:
                index = self.builder.call(
                    self.runtime["py_obj_index_i64_slots"], [self._as_gc_ptr(root)],
                    name=self._fresh("index"),
                )
                self._emit_post_call_err_check(expr.span)
                self._release_slot_call_roots((root,))
                return index
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        value = self._emit_expr(expr)
        if value in self._cpy_values:
            self._guard_cpy_value_not_null(value)
            result = self.builder.call(
                self.runtime["py_cpy_to_i64"],
                [value],
                name=self._fresh("cpy.index.to_i64"),
            )
            if self._cpy_value_is_owned(value):
                self.builder.call(self.runtime["py_cpy_decref"], [value])
                self._forget_owned_cpy_value(value)
            return result
        if isinstance(expr.ty, (IntType, BoolType)):
            return self._to_int64(value, expr.ty)
        obj = marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            value,
            expr.ty,
        )
        idx = self.builder.call(
            self.runtime["py_obj_index_i64"],
            [obj],
            name=self._fresh("index"),
        )
        self._emit_post_call_err_check(expr.span)
        return idx

    def _emit_exact_container_subscript_load_object(
        self,
        expr: Subscript,
        obj: ir.Value,
    ) -> Optional[tuple]:
        """Emit the raw object result for exact list/tuple/dict getitem.

        Both ordinary expression lowering and the exact-int object boundary
        need this behavior.  Keep runtime-symbol selection, raising helpers,
        the post-call exception edge, and receiver ownership in one place;
        callers only decide whether to coerce the returned object.

        Returns ``(raw_object, semantic_element_type_or_none, None, None)``
        or ``None`` when the receiver is outside this finite exact-container
        family.  The raw object is a NEW reference the caller owns.  An owned
        key or receiver temporary is released here, with the result pinned
        across the release so a collector the release triggers cannot move
        it.  (The two trailing slots are the retired result-root protocol:
        store_root, frame_enter_lifo, reload, store_root(null),
        frame_leave_lifo around every subscript, whether or not anything was
        released in between.)
        """
        obj_ty = expr.obj.ty
        span = getattr(expr, "span", None)
        elem_ty: Optional[Type] = None
        key_obj: Optional[ir.Value] = None
        getter = native_owned_getitem_runtime(obj_ty, expr.idx.ty)
        if getter is None:
            # Slices and __index__ instances use the object subscript.
            return None
        if isinstance(obj_ty, (ListType, TupleType)):
            idx = self._emit_index_beside_receiver(expr, obj, as_i64=True)
            category = "list" if isinstance(obj_ty, ListType) else "tuple"
            got = self.builder.call(
                self.runtime[getter], [obj, idx],
                name=self._fresh("subscript." + category + ".getitem"),
            )
            if isinstance(obj_ty, ListType):
                elem_ty = obj_ty.elem
            elif obj_ty.elems:
                first = obj_ty.elems[0]
                if all(_same_type_kind(item, first) for item in obj_ty.elems):
                    elem_ty = first
        elif isinstance(obj_ty, DictType):
            key_obj = self._emit_index_beside_receiver(expr, obj)
            got = self.builder.call(
                self.runtime[getter],
                [obj, key_obj],
                name=self._fresh("subscript.dict.getitem"),
            )
            elem_ty = obj_ty.value
        else:
            return None

        # A key produced by another getitem/call is a NEW reference that this
        # site consumes (``d[keys[i]]`` never released it: a key with
        # ``__del__`` was never finalized).
        release_key = key_obj is not None and self._owned_release_needed(
            key_obj, expr.idx
        )
        release_receiver = self._owned_release_needed(obj, expr.obj)
        release_on_error = tuple(
            value
            for value, needed in ((key_obj, release_key), (obj, release_receiver))
            if needed
        )
        # These public getitem variants raise IndexError/KeyError.  Keep the
        # exception edge paired with symbol selection so no caller can regress
        # to a silent NULL result.
        self._emit_post_call_err_check(span, release_on_error=release_on_error)
        if not release_key and not release_receiver:
            # Nothing is released between here and the caller's use of the
            # result, so nothing can run a collector on this thread.
            return got, elem_ty, None, None
        # Release the operand temporaries; the one collector never moves the
        # NEW result held in this register.
        if release_key:
            self._gc_release_if_owned(key_obj, expr.idx)
        self._gc_release_if_owned(obj, expr.obj)
        return got, elem_ty, None, None

    def _emit_subscript_store(self, target: Subscript, value_expr: Expr) -> None:
        if live_import_expr_binding(self, target.obj):
            root = self._emit_slot_call_operand(value_expr, "import.item.value")
            previous = self._current_try_err_block()
            error = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            self._try_err_block = self._slot_call_cleanup_block((root,), error)
            self._cpy_operand_cleanup_block = self._try_err_block
            try:
                self._store_unpack_root_target(target, root, DynType(name="dyn"))
                self._release_slot_call_roots((root,))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            return
        rhs = self._emit_expr_as_pcc_object(value_expr)
        self._emit_subscript_store_value(
            target,
            rhs,
            DynType(name="dyn"),
            release_expr=value_expr,
        )

    def _emit_subscript_store_value(
        self,
        target: Subscript,
        rhs: ir.Value,
        value_ty: Type,
        release_expr: Optional[Expr] = None,
    ) -> None:
        idx_expr = target.idx
        keys = (idx_expr,)
        if isinstance(idx_expr, Slice):
            keys = tuple([bound for bound in (idx_expr.lo, idx_expr.hi, idx_expr.step) if bound is not None])
        if release_expr is not None:
            rhs = own_operand(self, release_expr, rhs, (target.obj, *keys))
        obj = own_operand(self, target.obj, self._emit_expr(target.obj), keys)
        obj_ty = target.obj.ty
        rhs_obj = marshal.marshal_to_object(
            self.builder, self.module, self.runtime, rhs, value_ty
        )
        if isinstance(value_ty, (IntType, FloatType)):
            self._note_scalar_box(rhs, rhs_obj)

        def release_rhs() -> None:
            if release_expr is not None:
                self._gc_release_if_owned(rhs, release_expr)

        def owned_operands(keys) -> tuple[ir.Value, ...]:
            # The container takes its own references, so this statement still
            # holds those of the temporaries it evaluated.
            owned = self._owned_operands(keys + ((obj, target.obj),))
            if rhs_obj is not rhs and self._value_is_owned_object(rhs_obj):
                return owned + (rhs_obj,)
            if release_expr is not None:
                return owned + self._owned_operands(((rhs, release_expr),))
            return owned

        if isinstance(idx_expr, Slice):
            if obj not in self._cpy_values:
                if isinstance(obj_ty, ListType):
                    store = "py_list_set_slice"
                elif isinstance(obj_ty, ByteArrayType):
                    store = "py_bytearray_set_slice"
                else:
                    # The type of a field or name is its first value's; what
                    # it holds now answers at run time, by a TypeError when
                    # it has no item assignment.
                    store = "py_obj_set_slice"
                    obj = marshal.marshal_to_object(self.builder, self.module, self.runtime, obj, obj_ty)
                bounds = [
                    (self._emit_slice_bound_object(bound), bound)
                    for bound in (idx_expr.lo, idx_expr.hi, idx_expr.step)
                ]
                self.builder.call(
                    self.runtime[store],
                    [obj, bounds[0][0], bounds[1][0], bounds[2][0], rhs_obj],
                )
                # A mismatched extended slice, a bound's __index__, a rejected
                # replacement or an extension's mp_ass_subscript failure
                # reports through the pending-exception channel; without this
                # check the store vanished.
                owned = owned_operands(tuple([
                    (value, bound) for value, bound in bounds if bound is not None
                ]))
                self._emit_post_call_err_check(target.span, release_on_error=owned)
                self._release_operands(owned)
                return

            def _as_cpy_obj(obj_v: ir.Value) -> ir.Value:
                if obj_v in self._cpy_values:
                    return obj_v
                return self.builder.call(
                    self.runtime["py_cpy_from_pcc_obj"],
                    [obj_v],
                    name=self._fresh("cpy.slice.obj"),
                )

            def _slice_bound(e):
                if e is None:
                    gv = declare_runtime_global(self.module, "py_None")
                    none = self.builder.load(gv, name=self._fresh("none"))
                    return self.builder.call(
                        self.runtime["py_cpy_from_pcc_obj"],
                        [none],
                        name=self._fresh("cpy.none"),
                    )
                v = self._emit_expr(e)
                obj_v = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    v,
                    e.ty,
                )
                return _as_cpy_obj(obj_v)

            obj_cpy = _as_cpy_obj(obj)
            rhs_cpy = _as_cpy_obj(rhs_obj)
            slice_fn = self._load_cpython_builtin("slice")
            lo_cpy = _slice_bound(idx_expr.lo)
            hi_cpy = _slice_bound(idx_expr.hi)
            step_cpy = _slice_bound(idx_expr.step)
            slice_obj = self.builder.call(
                self.runtime["py_cpy_call3"],
                [slice_fn, lo_cpy, hi_cpy, step_cpy],
                name=self._fresh("cpy.slice"),
            )
            setitem_gv = self._cstr_global(
                "__setitem__",
                ".cpy.attr.__setitem__",
            )
            setitem_fn = self.builder.call(
                self.runtime["py_cpy_getattr"],
                [obj_cpy, self._ptr_to_cstr(setitem_gv)],
                name=self._fresh("cpy.setitem.fn"),
            )
            self.builder.call(
                self.runtime["py_cpy_call2"],
                [setitem_fn, slice_obj, rhs_cpy],
                name=self._fresh("cpy.setitem"),
            )
            release_rhs()
            return
        if obj in self._cpy_values:
            cpy_key, key_owned = self._marshal_to_cpython(
                self._emit_expr(idx_expr),
                idx_expr.ty,
            )
            cpy_val, val_owned = self._marshal_to_cpython(
                rhs_obj,
                value_ty,
            )
            self.builder.call(
                self.runtime["py_cpy_setitem"],
                [obj, cpy_key, cpy_val],
            )
            if key_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [cpy_key])
            if val_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [cpy_val])
            release_rhs()
            return
        if isinstance(obj_ty, ListType) and isinstance(idx_expr.ty, (IntType, BoolType)):
            # User-visible store contract: out-of-range raises catchable
            # IndexError (py_list_set stays the internal non-raising setter).
            key = self._emit_index_expr_as_i64(idx_expr)
            store = "py_list_setitem"
            owned = owned_operands(())
        else:
            # A tuple-typed target still needs Python's runtime assignment
            # error, including catch/finally and prior RHS/receiver/key
            # evaluation. The native protocol dispatches on the actual
            # object, not a static hint. The unknown receiver may be a
            # mapping: preserve its Python key just as the dynamic load
            # path does, including computed wide ints.
            key = self._emit_subscript_key_object(idx_expr)
            store = "py_dict_set" if isinstance(obj_ty, DictType) else "py_obj_assign_subscript"
            owned = owned_operands(((key, idx_expr),))
        self.builder.call(self.runtime[store], [obj, key, rhs_obj])
        # Each store reports a rejected key, index or value through the
        # pending-exception channel. Branch before the next source statement
        # so the error is catchable instead of leaving a stale TypeError
        # behind a seemingly successful assignment.
        self._emit_post_call_err_check(target.span, release_on_error=owned)
        self._release_operands(owned)

    def _emit_slice_bound_object(self, expr: Optional[Expr]) -> ir.Value:
        """Emit a slice bound as a pcc PyObject*."""
        if expr is None:
            gv = declare_runtime_global(self.module, "py_None")
            return self.builder.load(gv, name=self._fresh("none"))
        return self._emit_as_object(expr)

    def _emit_slice_object_expr(self, sl: Slice) -> ir.Value:
        """Emit a Python ``slice`` object for expression contexts.

        Runtime slicing helpers consume loose ``lo`` / ``hi`` / ``step``
        bounds, but tuple-index paths such as ``obj[:, None]`` need a real
        slice object as an element of the index tuple.  Build that object with
        the native runtime: C-extension ``mp_subscript`` sees the same object
        through the C-API slice bridge, without importing CPython's builtins.
        """
        result = self.builder.call(
            self.runtime["py_slice_new"],
            [
                self._emit_slice_bound_object(sl.lo),
                self._emit_slice_bound_object(sl.hi),
                self._emit_slice_bound_object(sl.step),
            ],
            name=self._fresh("slice.expr"),
        )
        self._emit_post_call_err_check(getattr(sl, "span", None))
        return result

    def _emit_slice_load(self, expr: Subscript) -> ir.Value:
        debug_codegen = bool(os.environ.get("PCC_DEBUG_CODEGEN_PHASES"))

        def slice_log(label: str) -> None:
            if not debug_codegen:
                return
            mod_name = self.ast_module.name or "<module>"
            func_name = (
                self.current_func_def.name
                if self.current_func_def is not None
                else "<top>"
            )
            sys.stderr.write(
                "[pcc.frontends.c.codegen] " + mod_name + ":" + func_name + ":slice " + label + "\n"
            )

        slice_log("begin")
        sl = expr.idx
        assert isinstance(sl, Slice)
        slice_log("emit obj begin")
        if isinstance(expr.obj.ty, (BoolType, FloatType, IntType)):
            obj = self._emit_as_object(expr.obj)
        else:
            obj = self._emit_expr(expr.obj)
        slice_log("emit obj end")
        if obj in self._cpy_values:
            live_owned = self._begin_cpy_operand_evaluation(obj)
            obj_owned = bool(live_owned)

            # Loading the internal ``slice`` callable can itself fail.  Chain
            # that failure through cleanup of a fresh receiver and any outer
            # CPython operand scope rather than bypassing both.
            previous_cpy_cleanup = getattr(
                self,
                "_cpy_operand_cleanup_block",
                None,
            )
            if live_owned:
                cleanup_target = previous_cpy_cleanup
                if cleanup_target is None:
                    cleanup_target = self._ensure_fn_err_exit()
                self._cpy_operand_cleanup_block = (
                    self._make_cpy_operand_cleanup_block(
                        tuple(live_owned),
                        (),
                        cleanup_target,
                        "cpy.slice.callable.cleanup",
                    )
                )
            try:
                slice_fn = self._load_cpython_builtin("slice")
            finally:
                self._cpy_operand_cleanup_block = previous_cpy_cleanup
            self._guard_cpy_value_not_null(slice_fn, tuple(live_owned))
            live_owned.append(slice_fn)

            def _bound_cpy(e: Optional[Expr]) -> tuple[ir.Value, bool]:
                if e is None:
                    gv = declare_runtime_global(self.module, "py_None")
                    none = self.builder.load(gv, name=self._fresh("none"))
                    value = self._mark_owned_cpy_value(
                        self.builder.call(
                            self.runtime["py_cpy_from_pcc_obj"],
                            [none],
                            name=self._fresh("cpy.none"),
                        )
                    )
                    self._guard_cpy_value_not_null(value, tuple(live_owned))
                    live_owned.append(value)
                    return value, True
                return self._emit_checked_cpython_call_arg(
                    e,
                    live_owned,
                )

            lo_cpy, lo_owned = _bound_cpy(sl.lo)
            hi_cpy, hi_owned = _bound_cpy(sl.hi)
            step_cpy, step_owned = _bound_cpy(sl.step)
            slice_obj = self.builder.call(
                self.runtime["py_cpy_call3"],
                [slice_fn, lo_cpy, hi_cpy, step_cpy],
                name=self._fresh("cpy.slice"),
            )
            if lo_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [lo_cpy])
                self._forget_owned_cpy_value(lo_cpy)
            if hi_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [hi_cpy])
                self._forget_owned_cpy_value(hi_cpy)
            if step_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [step_cpy])
                self._forget_owned_cpy_value(step_cpy)
            self.builder.call(self.runtime["py_cpy_decref"], [slice_fn])
            self._forget_owned_cpy_value(slice_fn)
            self._mark_owned_cpy_value(slice_obj)
            self._guard_cpy_value_not_null(
                slice_obj,
                (obj,) if obj_owned else (),
            )
            result = self.builder.call(
                self.runtime["py_cpy_getitem"],
                [obj, slice_obj],
                name=self._fresh("cpy.slice.getitem"),
            )
            self.builder.call(self.runtime["py_cpy_decref"], [slice_obj])
            self._forget_owned_cpy_value(slice_obj)
            if obj_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [obj])
                self._forget_owned_cpy_value(obj)
            self._mark_owned_cpy_value(result)
            self._guard_cpy_value_not_null(result)
            return result
        slice_log("obj ty begin")
        obj_ty = expr.obj.ty
        slice_log("obj ty end")

        # Slicing borrows its operands. A field/call receiver is already a
        # NEW reference; a borrowed binding needs an independent owner while
        # later bounds can replace that binding or run a collector.
        if not self._owned_release_needed(obj, expr.obj):
            obj = self._gc_retain(obj, name=self._fresh("slice.receiver.retain"))
        pinned = [(obj, True)]

        def _bound(e: Optional[Expr]) -> ir.Value:
            if e is None:
                slice_log("bound none")
                return ir.Constant(_CSTR, None)
            slice_log("bound expr emit begin")
            v = self._emit_expr_with_cpy_operand_cleanup(
                e, (), pinned_pcc=tuple(pinned),
            )
            slice_log("bound expr emit end")
            slice_log("bound marshal begin")
            value = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                v,
                e.ty,
            )
            # Boxing a scalar creates its own result reference (or an
            # immortal/tagged value). Pointer passthrough can still borrow.
            if value is v and not self._owned_release_needed(value, e):
                value = self._gc_retain(value, name=self._fresh("slice.bound.retain"))
            pinned.append((value, True))
            return value

        slice_log("lo begin")
        lo = _bound(sl.lo)
        slice_log("lo end")
        slice_log("hi begin")
        hi = _bound(sl.hi)
        slice_log("hi end")
        slice_log("step begin")
        step = _bound(sl.step)
        slice_log("step end")
        if isinstance(obj_ty, ListType):
            helper = "py_list_slice"
        elif isinstance(obj_ty, TupleType):
            helper = "py_tuple_slice"
        elif isinstance(obj_ty, StrType):
            helper = "py_str_slice"
        elif isinstance(obj_ty, (BytesType, ByteArrayType)):
            helper = "py_bytes_slice"
        else:
            # py_obj_slice dispatches __getitem__(slice(...)) for user
            # instances. Another operand is a field or name whose type is its
            # first value's and which may since hold a list; a value without
            # items raises TypeError there, as in CPython.
            helper = "py_obj_slice"
        slice_log("call begin")
        result = self.builder.call(
            self.runtime[helper],
            [obj, lo, hi, step],
            name=self._fresh("slice"),
        )
        self._note_owned_object_value(result)
        self._emit_post_call_err_check(
            getattr(expr, "span", None), pinned_release_on_error=tuple(pinned),
        )
        # A user __getitem__ may return the receiver itself. Preserve its NEW
        # result reference across operand finalizers and moving collections.
        for value, _owned in reversed(pinned):
            self._gc_release(value)
        return result

    def _maybe_emit_cpython_subscript_key_literal(
        self,
        expr: Expr,
    ) -> Optional[ir.Value]:
        if isinstance(expr, Name) and expr.ident in (
            "bool",
            "int",
            "float",
            "str",
            "list",
            "dict",
            "tuple",
            "bytes",
            "bytearray",
        ):
            # A CPython-owned typing key must contain CPython type objects.
            # Emitting the normal pcc builtin type here creates a foreign
            # pointer inside a real CPython list/tuple (for example
            # ``Callable[[str], str]``), which crashes when CPython later
            # decrefs that container.
            return self._load_cpython_builtin(expr.ident)
        if isinstance(expr, ListExpr):
            ops: list[tuple[str, ir.Value, Type]] = []
            for el in expr.elems:
                if (
                    isinstance(el, Call)
                    and isinstance(el.func, Name)
                    and el.func.ident == "*"
                    and len(el.args) == 1
                ):
                    return None
                nested = self._maybe_emit_cpython_subscript_key_literal(el)
                value = nested if nested is not None else self._emit_expr(el)
                ops.append(("append", value, el.ty))
            return self._emit_cpython_list_ops(ops)
        if isinstance(expr, TupleExpr):
            ops: list[tuple[str, ir.Value, Type]] = []
            for el in expr.elems:
                if (
                    isinstance(el, Call)
                    and isinstance(el.func, Name)
                    and el.func.ident in ("*", "__starred__")
                    and len(el.args) == 1
                ):
                    return None
                nested = self._maybe_emit_cpython_subscript_key_literal(el)
                value = nested if nested is not None else self._emit_expr(el)
                ops.append(("append", value, el.ty))
            return self._emit_cpython_tuple_ops(ops)
        return None

    def _emit_subscript_load(self, expr: Subscript) -> ir.Value:
        if live_import_expr_binding(self, expr.obj):
            value = self._take_slot_call_root(self._emit_slot_call_subscript(expr, "import.item"))
            if isinstance(expr.ty, IntType) and expr.ty.name == "int":
                return value
            return self._unbox_scalar_attr_result(value, expr.ty)
        if isinstance(expr.idx, Slice):
            return self._emit_slice_load(expr)
        if isinstance(expr.obj.ty, ValueArrayType):
            return self._emit_value_array_subscript_load(expr)
        native_module_name = self._native_module_name_for_object_expr(expr)
        if native_module_name is not None:
            return self._emit_native_module_placeholder(native_module_name)
        dunder = self._try_dispatch_dunder_unary(expr, "__getitem__", (expr.idx,), operation=expr)
        if dunder is not None:
            return dunder
        native_os_environ_item = self._emit_native_os_environ_subscript(expr)
        if native_os_environ_item is not None:
            return native_os_environ_item

        obj = self._emit_expr(expr.obj)
        if obj in self._cpy_values:
            live_owned = self._begin_cpy_operand_evaluation(obj)
            obj_owned = bool(live_owned)
            literal_key = self._maybe_emit_cpython_subscript_key_literal(expr.idx)
            if literal_key is not None:
                cpy_key, owned = literal_key, True
                self._guard_cpy_value_not_null(cpy_key, tuple(live_owned))
                live_owned.append(cpy_key)
            else:
                cpy_key, owned = self._emit_checked_cpython_call_arg(
                    expr.idx,
                    live_owned,
                )
            result = self.builder.call(
                self.runtime["py_cpy_getitem"],
                [obj, cpy_key],
                name=self._fresh("cpy.getitem"),
            )
            if owned:
                self.builder.call(self.runtime["py_cpy_decref"], [cpy_key])
                self._forget_owned_cpy_value(cpy_key)
            if obj_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [obj])
                self._forget_owned_cpy_value(obj)
            self._mark_owned_cpy_value(result)
            self._guard_cpy_value_not_null(result)
            return result
        obj_ty = expr.obj.ty
        obj = own_operand(self, expr.obj, obj, (expr.idx,), isinstance(obj_ty, DynType))
        exact_container = self._emit_exact_container_subscript_load_object(expr, obj)
        if exact_container is not None:
            got, elem_ty, _root, _root_ptr = exact_container
            unboxes_native_scalar = (
                elem_ty is not None
                and self._is_native_scalar_type(elem_ty)
                and not (isinstance(elem_ty, IntType) and self._int_exprs_are_boxed())
            )
            if unboxes_native_scalar:
                # Exact-container public getitem helpers return a NEW object
                # reference.  Native scalar coercion consumes only its value,
                # so balance the original owner after the synchronous unbox.
                if isinstance(elem_ty, FloatType):
                    return self._unbox_expected_scalar(got, elem_ty, getattr(expr, "span", None), True)
                coerced = self._coerce_from_object(got, elem_ty)
                self._gc_release(
                    got,
                    self._release_context_label("exact-container-subscript"),
                )
                return coerced
            if elem_ty is None:
                return got
            return self._coerce_from_object(got, elem_ty)
        if isinstance(obj_ty, StrType) and isinstance(expr.idx.ty, (IntType, BoolType)):
            idx_obj = self._emit_index_beside_receiver(expr, obj)
            result = self.builder.call(
                self.runtime["py_str_index"],
                [obj, idx_obj],
                name=self._fresh("str.idx"),
            )
            self._emit_post_call_err_check(
                getattr(expr, "span", None),
                release_on_error=(obj,) if self._owned_release_needed(obj, expr.obj) else (),
            )
            self._gc_release_if_owned(obj, expr.obj)
            return result
        if (isinstance(obj_ty, (BytesType, ByteArrayType))
                and isinstance(expr.idx.ty, (IntType, BoolType))):
            idx_obj = self._emit_index_beside_receiver(expr, obj)
            got = self.builder.call(
                self.runtime["py_bytes_getitem"],
                [obj, idx_obj],
                name=self._fresh("bytes.idx"),
            )
            self._emit_post_call_err_check(
                getattr(expr, "span", None),
                release_on_error=(obj,) if self._owned_release_needed(obj, expr.obj) else (),
            )
            result = marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                got,
                expr.ty,
            )
            self._gc_release_if_owned(obj, expr.obj)
            return result
        return self._emit_object_subscript(expr, obj)

    def _emit_object_subscript(self, expr: Subscript, obj: ir.Value) -> ir.Value:
        """``obj[expr.idx]`` for any receiver and any key, a NEW reference."""
        # Dynamic operand: the raising subscript entry points convert the
        # getitem primitives' silent NULL (missing key, out-of-range index,
        # non-subscriptable object) into KeyError/IndexError/TypeError, and the
        # post-call check routes it to the handler or function exit like every
        # other raise-capable call.  An unconditionally owned operand
        # temporary is released on the exceptional edge as well.
        # A dynamic receiver can be a mapping or a user __getitem__ method.
        # Its key is a Python object, not a sequence's machine-sized index:
        # the object boundary also emits exact integer expressions in modules
        # that use extern/scaffold scalar lanes (for example, 1 << 70).
        key_obj = self._emit_index_beside_receiver(expr, obj)
        release_key = self._owned_release_needed(key_obj, expr.idx)
        release_receiver = self._owned_release_needed(obj, expr.obj)
        release_on_error = tuple(
            value for value, needed in ((key_obj, release_key), (obj, release_receiver))
            if needed
        )
        result = self.builder.call(
            self.runtime["py_obj_subscript"],
            [obj, key_obj],
            name=self._fresh("obj.subscript"),
        )
        self._note_owned_object_value(result)
        self._emit_post_call_err_check(
            getattr(expr, "span", None),
            release_on_error=release_on_error,
        )
        if release_key or release_receiver:
            if release_key:
                self._gc_release_if_owned(key_obj, expr.idx)
            self._gc_release_if_owned(obj, expr.obj)
        return result

    def _emit_index_beside_receiver(self, expr: Subscript, obj: ir.Value, as_i64: bool = False) -> ir.Value:
        """The index of ``expr``, releasing an owned receiver if it raises."""
        plain = isinstance(expr.idx, PLAIN_OPERANDS)
        if as_i64 and not isinstance(expr.idx, IntLit):
            plain = False  # What a name holds need not be an index.
        if plain or not self._owned_release_needed(obj, expr.obj):
            if as_i64:
                return self._emit_index_expr_as_i64(expr.idx)
            return self._emit_subscript_key_object(expr.idx)
        previous_target = self._current_try_err_block()
        previous_cpy_cleanup = getattr(self, "_cpy_operand_cleanup_block", None)
        target = previous_target
        if target is None:
            target = self._ensure_fn_err_exit()
        cleanup = self._make_cpy_operand_cleanup_block(
            (), (), target, "subscript.receiver.cleanup", ((obj, True),),
        )
        cpy_cleanup = cleanup
        if previous_cpy_cleanup is not None and previous_cpy_cleanup is not target:
            cpy_cleanup = self._make_cpy_operand_cleanup_block(
                (), (), previous_cpy_cleanup, "subscript.receiver.cpy.cleanup", ((obj, True),),
            )
        self._try_err_block = cleanup
        self._cpy_operand_cleanup_block = cpy_cleanup
        try:
            if as_i64:
                return self._emit_index_expr_as_i64(expr.idx)
            return self._emit_subscript_key_object(expr.idx)
        finally:
            self._try_err_block = previous_target
            self._cpy_operand_cleanup_block = previous_cpy_cleanup

    def _emit_subscript_key_object(self, expr: Expr) -> ir.Value:
        valueclass_payload = self._maybe_emit_valueclass_constructor_payload(
            expr.ty,
            expr,
        )
        if valueclass_payload is not None:
            boxed_valueclass = self._emit_valueclass_payload_to_object(
                valueclass_payload,
                expr.ty,
            )
            if boxed_valueclass is not None:
                return boxed_valueclass
        key = self._emit_as_object(expr)
        if isinstance(expr, (BinOp, UnaryOp)) and isinstance(expr.ty, IntType):
            # Exact integer arithmetic at this object boundary returns a NEW
            # reference, even when the surrounding extern/scaffold module
            # otherwise stores scalar ints. Names and fields stay borrowed.
            self._note_owned_object_value(key)
        return key
