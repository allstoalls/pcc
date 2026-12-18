"""Runtime type-tag guard for ``dyn``-receiver container fast paths.

``list``/``dict``/``set`` method fast paths on a ``dyn`` receiver are
selected by method *name* alone, because the static type says nothing.
That is sound only while no other object answers to the same name -- and
user classes routinely define ``update``, ``add``, ``copy`` and ``get``.
Without a guard the call reached ``py_set_update``/``py_dict_get`` with a
user instance, which those helpers ignore: the method body never ran and
nothing was raised, so the call silently evaporated.

``pcc/stdlib/hashlib.py`` is the worked example -- ``clone.update(...)``
in ``_SHA256.digest`` did nothing, and its ``while len(clone._buf) != 56``
padding loop then spun forever.

The list path already tested ``py_obj_type_tag`` before committing; this
mixin is that check, factored out so ``dict`` and ``set`` share it.
"""
from __future__ import annotations

from typing import Callable, Optional, Sequence

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    Attr,
    BoolLit,
    BoolType,
    Call,
    IntLit,
    NoneLit,
    StrLit,
)


_I1 = ir.IntType(1)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()


class DynMethodGuardMixin:
    def _emit_dyn_container_method_with_tag_guard(
        self,
        expr: Call,
        type_tags: Sequence[int],
        emit_native: Callable[[ir.Value], Optional[ir.Value]],
        label: str,
        mutable_set_only: bool = False,
    ) -> Optional[ir.Value]:
        """Run ``emit_native`` only when the receiver really is that container.

        ``mutable_set_only`` also sends a frozenset (a set object with the
        frozen bit) to generic dispatch, for the mutators it lacks.

        Everything else -- a user class that happens to define the same
        method name included -- goes to generic dispatch, which finds the
        bound method through ``py_obj_getattr`` and calls it.
        """
        attr = expr.func
        assert isinstance(attr, Attr)
        if self.current_function is None:
            return None

        recv = self._emit_expr(attr.obj)
        if recv in self._cpy_values:
            return self._emit_cpy_method_call_src(
                recv,
                attr.name,
                expr.args,
                kwargs=expr.kwargs,
            )

        tag = self.builder.call(
            self.runtime["py_obj_type_tag"],
            [recv],
            name=self._fresh(f"{label}.recv.tag"),
        )
        matches = None
        for type_tag in type_tags:
            is_tag = self.builder.icmp_signed(
                "==",
                tag,
                ir.Constant(_I64, type_tag),
                name=self._fresh(f"{label}.recv.is{type_tag}"),
            )
            matches = (
                is_tag
                if matches is None
                else self.builder.or_(
                    matches, is_tag, name=self._fresh(f"{label}.recv.any")
                )
            )
        assert matches is not None
        if mutable_set_only:
            frozen = self.builder.call(
                self.runtime["py_set_is_frozen"],
                [recv],
                name=self._fresh(f"{label}.recv.frozen"),
            )
            matches = self.builder.and_(
                matches,
                self.builder.icmp_signed(
                    "==", frozen, ir.Constant(_I64, 0),
                    name=self._fresh(f"{label}.recv.mutable"),
                ),
                name=self._fresh(f"{label}.recv.native"),
            )

        fn = self.current_function
        native_bb = fn.append_basic_block(name=self._fresh(f"{label}.native"))
        generic_bb = fn.append_basic_block(name=self._fresh(f"{label}.generic"))
        done_bb = fn.append_basic_block(name=self._fresh(f"{label}.done"))
        self.builder.cbranch(matches, native_bb, generic_bb)

        self.builder.position_at_end(native_bb)
        native_result = emit_native(recv)
        if native_result is None:
            # The fast path declined this call shape after the branch was
            # already emitted (argument-count checks only -- none of them
            # lower an argument first, so nothing is evaluated twice).
            # Terminating the block with generic dispatch keeps the IR
            # well-formed and the semantics right.
            native_result = self._emit_generic_dyn_method_call_on_value(
                recv,
                attr.name,
                expr,
            )
        else:
            if native_result.type == _I1:
                # Predicates (issubset, issuperset, isdisjoint) answer a
                # native bit; generic dispatch answers the bool object. Join
                # as objects: py_bool_from_bit returns an immortal singleton.
                native_result = self.builder.call(
                    self.runtime["py_bool_from_bit"],
                    [self.builder.zext(native_result, _I32,
                                       name=self._fresh(f"{label}.bit"))],
                    name=self._fresh(f"{label}.bool"),
                )
            # The join carries one owner on both edges: generic dispatch
            # returns py_obj_call's new reference, so a borrowed native
            # result (set.add's None, a predicate's bool) takes its own
            # reference here, before a temporary receiver is released.
            if not self._owned_release_needed(native_result, expr):
                native_result = self._gc_retain(
                    native_result, name=self._fresh(f"{label}.native.owned"),
                )
        native_exit = self.builder.block
        self._gc_release_if_owned(recv, attr.obj)
        self.builder.branch(done_bb)

        self.builder.position_at_end(generic_bb)
        generic_result = self._emit_generic_dyn_method_call_on_value(
            recv,
            attr.name,
            expr,
        )
        generic_exit = self.builder.block
        self._gc_release_if_owned(recv, attr.obj)
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        result = self.builder.phi(_CSTR, name=self._fresh(f"{label}.result"))
        result.add_incoming(native_result, native_exit)
        result.add_incoming(generic_result, generic_exit)
        # Consumers transfer or release this owner; the call expression's
        # shape cannot tell them which edge produced it.
        self._note_owned_object_value(result)
        return result

    def _emit_dyn_method_with_receiver_guard(
        self,
        expr: Call,
        recv: ir.Value,
        type_tags: Sequence[int],
        emit_native: Callable[[ir.Value], Optional[ir.Value]],
        label: str,
    ) -> ir.Value:
        """Run a native str/bytes route only on an exact receiver.

        ``recv`` is ``expr``'s evaluated receiver, owned or borrowed as its
        source says. ``emit_native(recv)`` consumes it like the unguarded
        route, or returns None before it evaluates any argument and leaves
        the receiver to this helper. Every other receiver -- a user class
        defining ``encode``, ``join`` or ``upper`` -- calls its own
        attribute. Both edges join as one owned object.
        """
        attr = expr.func
        assert isinstance(attr, Attr)
        tag = self.builder.call(
            self.runtime["py_obj_type_tag"],
            [recv],
            name=self._fresh(f"{label}.recv.tag"),
        )
        matches = None
        for type_tag in type_tags:
            is_tag = self.builder.icmp_signed(
                "==", tag, ir.Constant(_I64, type_tag),
                name=self._fresh(f"{label}.recv.is{type_tag}"),
            )
            matches = is_tag if matches is None else self.builder.or_(
                matches, is_tag, name=self._fresh(f"{label}.recv.any"),
            )
        assert matches is not None
        fn = self.current_function
        native_bb = fn.append_basic_block(name=self._fresh(f"{label}.native"))
        generic_bb = fn.append_basic_block(name=self._fresh(f"{label}.generic"))
        done_bb = fn.append_basic_block(name=self._fresh(f"{label}.done"))
        self.builder.cbranch(matches, native_bb, generic_bb)

        self.builder.position_at_end(native_bb)
        native_result = emit_native(recv)
        if native_result is None:
            # A shape the native helpers do not take, such as
            # ``"x".upper(1)``: the receiver's own attribute answers it.
            native_result = self._emit_generic_method_call_holding_receiver(
                recv, expr, label,
            )
        elif native_result.type == _I1:
            # Predicates answer a native bit; the joined value is the bool
            # object, which takes its own reference like every other edge.
            native_result = self._gc_retain(
                self.builder.call(
                    self.runtime["py_bool_from_bit"],
                    [self.builder.zext(native_result, _I32,
                                       name=self._fresh(f"{label}.bit"))],
                    name=self._fresh(f"{label}.bool"),
                ),
                name=self._fresh(f"{label}.bool.owned"),
            )
        elif isinstance(native_result.type, ir.IntType):
            # count/find/index positions: a new int object.
            value = native_result
            if value.type.width < 64:
                value = self.builder.sext(value, _I64, name=self._fresh(f"{label}.i64"))
            native_result = self.builder.call(
                self.runtime["py_int_from_i64"], [value],
                name=self._fresh(f"{label}.int"),
            )
        elif not self._owned_release_needed(native_result, expr):
            native_result = self._gc_retain(
                native_result, name=self._fresh(f"{label}.native.owned"),
            )
        native_exit = self.builder.block
        self.builder.branch(done_bb)

        self.builder.position_at_end(generic_bb)
        generic_result = self._emit_generic_method_call_holding_receiver(
            recv, expr, label,
        )
        generic_exit = self.builder.block
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        result = self.builder.phi(_CSTR, name=self._fresh(f"{label}.result"))
        result.add_incoming(native_result, native_exit)
        result.add_incoming(generic_result, generic_exit)
        self._note_owned_object_value(result)
        return result

    def _emit_typed_method_with_receiver_guard(
        self,
        expr: Call,
        recv: ir.Value,
        type_tags: Sequence[int],
        emit_native: Callable[[ir.Value], Optional[ir.Value]],
        label: str,
    ) -> ir.Value:
        """Run a statically typed receiver's native route on an exact instance.

        A builtin annotation admits subclass instances (docs/python-howto.md):
        a ``str`` receiver may belong to a class that overrides the method, and
        its value then sits in a payload slot the native helper cannot read.
        An exact receiver keeps the native route and its result's IR type (a
        bit, an i64 position, an object). Any other receiver calls its own
        attribute, and the object that returns is converted to that IR type.
        ``emit_native`` consumes ``recv`` as in
        ``_emit_dyn_method_with_receiver_guard``; when it declines, both
        edges call the attribute and join as one owned object.
        """
        attr = expr.func
        assert isinstance(attr, Attr)
        tag = self.builder.call(
            self.runtime["py_obj_type_tag"],
            [recv],
            name=self._fresh(f"{label}.recv.tag"),
        )
        matches = None
        for type_tag in type_tags:
            is_tag = self.builder.icmp_signed(
                "==", tag, ir.Constant(_I64, type_tag),
                name=self._fresh(f"{label}.recv.is{type_tag}"),
            )
            matches = is_tag if matches is None else self.builder.or_(
                matches, is_tag, name=self._fresh(f"{label}.recv.any"),
            )
        assert matches is not None
        fn = self.current_function
        native_bb = fn.append_basic_block(name=self._fresh(f"{label}.exact"))
        generic_bb = fn.append_basic_block(name=self._fresh(f"{label}.subclass"))
        done_bb = fn.append_basic_block(name=self._fresh(f"{label}.done"))
        self.builder.cbranch(matches, native_bb, generic_bb)

        self.builder.position_at_end(native_bb)
        native_result = emit_native(recv)
        if native_result is None:
            native_result = self._emit_generic_method_call_holding_receiver(
                recv, expr, label,
            )
        elif (isinstance(native_result.type, ir.PointerType)
              and not self._owned_release_needed(native_result, expr)):
            native_result = self._gc_retain(
                native_result, name=self._fresh(f"{label}.native.owned"),
            )
        native_exit = self.builder.block
        self.builder.branch(done_bb)

        self.builder.position_at_end(generic_bb)
        generic_result = self._emit_generic_method_call_holding_receiver(
            recv, expr, label,
        )
        if not isinstance(native_result.type, ir.PointerType):
            generic_result = self._guarded_method_result_as(
                generic_result, native_result.type, expr, label,
            )
        generic_exit = self.builder.block
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        result = self.builder.phi(native_result.type, name=self._fresh(f"{label}.result"))
        result.add_incoming(native_result, native_exit)
        result.add_incoming(generic_result, generic_exit)
        if isinstance(result.type, ir.PointerType):
            self._note_owned_object_value(result)
        return result

    def _guarded_method_result_as(self, value, ir_type, expr, label):
        """Convert an overriding method's owned result to the native IR type.

        A bit (``startswith``, or a predicate the helper answers as an i64)
        is the result's truth; a number is its ``__index__``, which raises
        TypeError for anything that is not an int. ``value`` is released.
        """
        span = getattr(expr, "span", None)
        if ir_type == _I1 or (
            isinstance(ir_type, ir.IntType) and isinstance(expr.ty, BoolType)
        ):
            truth = self.builder.call(
                self.runtime["py_obj_truthy"], [value],
                name=self._fresh(f"{label}.truth"),
            )
            self._emit_post_call_err_check(span, pinned_release_on_error=((value, True),))
            converted = self.builder.icmp_signed(
                "!=", truth, ir.Constant(truth.type, 0),
                name=self._fresh(f"{label}.bit"),
            )
            if ir_type != _I1:
                converted = self.builder.zext(converted, ir_type, name=self._fresh(f"{label}.widen"))
        elif isinstance(ir_type, ir.IntType):
            converted = self.builder.call(
                self.runtime["py_index_i64_checked"], [value],
                name=self._fresh(f"{label}.index"),
            )
            self._emit_post_call_err_check(span, pinned_release_on_error=((value, True),))
            if ir_type.width < 64:
                converted = self.builder.trunc(converted, ir_type, name=self._fresh(f"{label}.narrow"))
        elif isinstance(ir_type, ir.DoubleType):
            converted = self.builder.call(
                self.runtime["py_float_to_f64_checked"], [value],
                name=self._fresh(f"{label}.float"),
            )
            self._emit_post_call_err_check(span, pinned_release_on_error=((value, True),))
        else:
            raise NotImplementedError(
                f"guarded method {label} returns {ir_type}"
            )
        self._gc_release(value)
        return converted

    def _emit_generic_method_call_holding_receiver(self, recv, expr, label):
        """``recv.name(args)`` by attribute lookup; consumes an owned ``recv``.

        A borrowed local receiver takes its own reference while an argument
        can run user code and rebind it; an error in an argument releases
        what this call holds."""
        attr = expr.func
        owned = self._owned_release_needed(recv, attr.obj)
        held = recv
        if not owned and any(
            not isinstance(arg, (StrLit, IntLit, BoolLit, NoneLit))
            for arg in tuple(expr.args) + tuple(value for _key, value in expr.kwargs)
        ):
            held = self._gc_retain(recv, name=self._fresh(f"{label}.recv.retain"))
            owned = True
        old_pcc = self._current_try_err_block()
        old_cpy = getattr(self, "_cpy_operand_cleanup_block", None)
        if owned:
            pcc_target = old_pcc if old_pcc is not None else self._ensure_fn_err_exit()
            cpy_target = old_cpy if old_cpy is not None else pcc_target
            pcc_cleanup = self._make_cpy_operand_cleanup_block(
                (), (), pcc_target, f"{label}.generic.pcc.cleanup", ((held, True),),
            )
            cpy_cleanup = pcc_cleanup
            if cpy_target is not pcc_target:
                cpy_cleanup = self._make_cpy_operand_cleanup_block(
                    (), (), cpy_target, f"{label}.generic.cpy.cleanup", ((held, True),),
                )
            self._try_err_block = pcc_cleanup
            self._cpy_operand_cleanup_block = cpy_cleanup
        try:
            result = self._emit_generic_dyn_method_call_on_value(held, attr.name, expr)
        finally:
            self._try_err_block = old_pcc
            self._cpy_operand_cleanup_block = old_cpy
        if owned:
            self._gc_release(held)
        return result
