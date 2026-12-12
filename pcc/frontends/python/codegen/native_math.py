"""Native ``math`` module lowering helpers."""
from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    Attr,
    BoolType,
    Call,
    Expr,
    FloatType,
    IntType,
    Name,
)
from pcc.frontends.python.codegen.cpy_import_state import live_import_expr_binding


_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()
_DOUBLE = ir.DoubleType()
_MAGNITUDE_MASK = (0x7FFFFFFF << 32) | 0xFFFFFFFF
_INFINITY_BITS = 0x7FF00000 << 32
# Static operand types the inline lowering converts exactly as CPython's
# PyFloat_AsDouble does. Any other operand goes through __float__,
# __index__ or __floor__, which only the compiled provider implements.
_REAL_OPERAND_TYPES = (FloatType, IntType, BoolType)
_INTEGER_OPERAND_TYPES = (IntType, BoolType)
_ROUNDING_KINDS = ("math.floor", "math.ceil", "math.trunc")



class NativeMathLoweringMixin:
    # `_get_pow_function` intentionally lives only in
    # ExprHelperLoweringMixin: two identical copies across mixins is a
    # silent-divergence trap, and the source lint in
    # tests/python/test_layer1_mixin_state_protocol.py now rejects it
    # (ARCH-P3-LAYER1-STATE-PROTOCOL).
    def _get_sqrt_function(self) -> ir.Function:
        name = "sqrt"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_DOUBLE, [_DOUBLE])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "external"
        return fn

    def _emit_native_math_call(self, expr: Call) -> Optional[ir.Value]:
        attr = expr.func
        assert isinstance(attr, Attr)
        if (
            not isinstance(attr.obj, Name)
            or self._native_builtin_module_for_name(attr.obj.ident) != "math"
        ):
            return None
        return self._emit_native_math_value_call(
            "math." + attr.name,
            expr.args,
            expr.kwargs,
        )

    def _native_math_operands_are(
        self,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        count: int,
        types: tuple[type, ...],
    ) -> bool:
        return (
            not kwargs
            and len(args) == count
            and all(isinstance(arg.ty, types) for arg in args)
        )

    def _emit_native_math_real(self, expr: Expr) -> ir.Value:
        """The ``double`` CPython's PyFloat_AsDouble gives for ``expr``.

        Only static float, int and bool operands reach here. A boxed int may
        be arbitrary precision: ``float(10**400)`` raises OverflowError
        ("int too large to convert to float") instead of returning inf.
        """
        raw = self._emit_expr(expr)
        if (
            isinstance(expr.ty, IntType)
            and isinstance(raw.type, ir.PointerType)
            and raw not in self._cpy_values
        ):
            owned = self._owned_release_needed(raw, expr)
            value = self.builder.call(
                self.runtime["py_float_value_of"],
                [raw],
                name=self._fresh("math.real.int"),
            )
            self._emit_post_call_err_check(
                getattr(expr, "span", None),
                release_on_error=(raw,) if owned else (),
            )
            self._gc_release_if_owned(raw, expr)
            return value
        return self._to_double(raw, expr.ty)

    def _emit_f64_magnitude_bits(self, value: ir.Value, name: str) -> ir.Value:
        bits = self.builder.bitcast(value, _I64, name=self._fresh(name + ".bits"))
        return self.builder.and_(
            bits,
            ir.Constant(_I64, _MAGNITUDE_MASK),
            name=self._fresh(name + ".magnitude"),
        )

    def _emit_f64_is_finite(self, value: ir.Value, name: str) -> ir.Value:
        return self.builder.icmp_unsigned(
            "<",
            self._emit_f64_magnitude_bits(value, name),
            ir.Constant(_I64, _INFINITY_BITS),
            name=self._fresh(name + ".finite"),
        )

    def _emit_native_math_rounded(self, kind: str, value: ir.Value) -> ir.Value:
        if kind == "math.floor":
            return self.builder.call(
                self._get_floor_intrinsic(),
                [value],
                name=self._fresh("math.floor.f64"),
            )
        if kind == "math.ceil":
            return self.builder.call(
                self._get_ceil_intrinsic(),
                [value],
                name=self._fresh("math.ceil.f64"),
            )
        # math.trunc(float) is int(float): the conversion truncates.
        return value

    def _native_math_rounding_kind(self, expr: Expr) -> Optional[str]:
        """``math.floor/ceil/trunc(x)`` that the inline lowering owns.

        A compiled ``math`` provider binding owns every call; without one
        (a ``--python-library`` module) the inline lowering takes a float,
        int or bool operand.
        """
        if not isinstance(expr, Call):
            return None
        func = expr.func
        kind = None
        if isinstance(func, Attr) and isinstance(func.obj, Name):
            if (self._native_builtin_module_for_name(func.obj.ident) == "math"
                    and not live_import_expr_binding(self, func.obj)):
                kind = "math." + func.name
        elif isinstance(func, Name):
            kind = self._native_builtin_value_for_name(func.ident)
        if kind not in _ROUNDING_KINDS:
            return None
        if not self._native_math_operands_are(
            expr.args, expr.kwargs, 1, _REAL_OPERAND_TYPES,
        ):
            return None
        return kind

    def _emit_native_math_rounding_object(self, expr: Expr) -> Optional[ir.Value]:
        """The exact int object of an inline ``math.floor/ceil/trunc``.

        The i64 lane cannot hold ``math.floor(1e300)``; this projection
        returns the exact int, as ``int(<float>)``'s does.
        """
        kind = self._native_math_rounding_kind(expr)
        if kind is None:
            return None
        arg = expr.args[0]
        if isinstance(arg.ty, IntType):
            # int.__floor__, __ceil__ and __trunc__ return the int itself.
            return self._maybe_emit_exact_int_object(arg)
        if not isinstance(arg.ty, FloatType):
            return None
        got = self._emit_native_math_rounded_int(kind, arg)
        self._emit_post_call_err_check(getattr(expr, "span", None))
        self._note_owned_dynamic_call_value(got)
        return got

    def _emit_native_math_rounded_int(self, kind: str, arg: Expr) -> ir.Value:
        """The NEW exact int of a rounded float operand, or NULL with
        int(<float>)'s ValueError or OverflowError raised."""
        value = self._emit_native_math_real(arg)
        return self.builder.call(
            self.runtime["py_int_from_f64_exact"],
            [self._emit_native_math_rounded(kind, value)],
            name=self._fresh(kind + ".obj"),
        )

    def _emit_slot_call_math_rounding(self, expr: Expr, label: str) -> Optional[ir.Value]:
        """Publish an inline ``math.floor/ceil/trunc(<float>)`` as an exact
        int object in a slot-call root, as the ``int()`` constructor does:
        ``math.floor(x) + math.ceil(x)`` must not pass through the i64 lane.
        """
        kind = self._native_math_rounding_kind(expr)
        if kind is None or not isinstance(expr.args[0].ty, FloatType):
            return None
        output = self._new_slot_call_root(label)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            value = self._emit_native_math_rounded_int(kind, expr.args[0])
            # Publish the NEW result before its error check, as
            # _slot_call_runtime_call does.
            self._publish_slot_call_owned(output, value, label=kind)
            self._emit_post_call_err_check(getattr(expr, "span", None))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_native_math_value_call(
        self,
        kind: str,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> Optional[ir.Value]:
        """Lower a ``math`` call without a compiled provider binding.

        Each form keeps CPython's result and errors for the static operand
        types it accepts and declines every other call.
        """
        if kind == "math.copysign" and self._native_math_operands_are(
            args, kwargs, 2, _REAL_OPERAND_TYPES,
        ):
            magnitude = self._emit_native_math_real(args[0])
            sign = self._emit_native_math_real(args[1])
            cleared = self._emit_f64_magnitude_bits(magnitude, "math.copysign.magnitude")
            sign_bits = self.builder.bitcast(
                sign,
                _I64,
                name=self._fresh("math.copysign.sign.bits"),
            )
            # The sign mask 0x8000000000000000 spelled as the i64 it is:
            # as an unsigned literal it is 2**63, which pcc's own raw-int lane
            # cannot hold -- pcc1 unboxed it to 0 and every copysign result
            # lost its sign (the lane now raises OverflowError instead).
            selected_sign = self.builder.and_(
                sign_bits,
                ir.Constant(_I64, -0x7FFFFFFFFFFFFFFF - 1),
                name=self._fresh("math.copysign.sign"),
            )
            result_bits = self.builder.or_(
                cleared,
                selected_sign,
                name=self._fresh("math.copysign.bits"),
            )
            return self.builder.bitcast(
                result_bits,
                _DOUBLE,
                name=self._fresh("math.copysign"),
            )
        if kind in ("math.isfinite", "math.isinf", "math.isnan") and self._native_math_operands_are(
            args, kwargs, 1, _REAL_OPERAND_TYPES,
        ):
            value = self._emit_native_math_real(args[0])
            magnitude = self._emit_f64_magnitude_bits(value, kind)
            infinity = ir.Constant(_I64, _INFINITY_BITS)
            predicate = {"math.isfinite": "<", "math.isinf": "==", "math.isnan": ">"}[kind]
            return self.builder.icmp_unsigned(
                predicate,
                magnitude,
                infinity,
                name=self._fresh(kind),
            )
        if kind in _ROUNDING_KINDS and self._native_math_operands_are(
            args, kwargs, 1, _REAL_OPERAND_TYPES,
        ):
            arg = args[0]
            if isinstance(arg.ty, _INTEGER_OPERAND_TYPES):
                # int.__floor__ returns the int itself; a round trip through
                # double loses every digit past 2**53.
                return self._emit_expr_as_i64(arg)
            value = self._emit_native_math_real(arg)
            # NaN raises ValueError and the infinities OverflowError, with
            # int(<float>)'s messages. The exact projection,
            # _emit_native_math_rounding_object, holds results past i64.
            return self._emit_float_to_i64_lane(
                self._emit_native_math_rounded(kind, value),
                arg,
            )
        if kind == "math.gcd" and self._native_math_operands_are(
            args, kwargs, 2, _INTEGER_OPERAND_TYPES,
        ):
            left = self._emit_expr_as_i64(args[0])
            right = self._emit_expr_as_i64(args[1])
            return self._emit_i64_gcd(left, right)
        if kind == "math.factorial" and self._native_math_operands_are(
            args, kwargs, 1, _INTEGER_OPERAND_TYPES,
        ):
            # factorial(n): bignum-correct product via py_int_mul (n! overflows
            # i64 at n>=21). Negative n raises ValueError, like CPython.
            n = self._emit_expr_as_i64(args[0])
            fn = self.current_function
            neg_bb = fn.append_basic_block(name=self._fresh("math.fact.neg"))
            ok_bb = fn.append_basic_block(name=self._fresh("math.fact.ok"))
            is_neg = self.builder.icmp_signed(
                "<", n, ir.Constant(_I64, 0), name=self._fresh("math.fact.isneg")
            )
            self.builder.cbranch(is_neg, neg_bb, ok_bb)
            self.builder.position_at_end(neg_bb)
            self._emit_builtin_exception_and_branch(
                "ValueError",
                "factorial() not defined for negative values",
                getattr(args[0], "span", None),
            )
            self.builder.position_at_end(ok_bb)
            acc_slot = self._alloca_in_entry(_CSTR, name="math.fact.acc.addr")
            one = self.builder.call(
                self.runtime["py_int_from_i64"],
                [ir.Constant(_I64, 1)],
                name=self._fresh("math.fact.one"),
            )
            self.builder.store(one, acc_slot)
            i_slot = self._alloca_in_entry(_I64, name="math.fact.i.addr")
            self.builder.store(ir.Constant(_I64, 2), i_slot)
            cond_bb = fn.append_basic_block(name=self._fresh("math.fact.cond"))
            body_bb = fn.append_basic_block(name=self._fresh("math.fact.body"))
            end_bb = fn.append_basic_block(name=self._fresh("math.fact.end"))
            self.builder.branch(cond_bb)
            self.builder.position_at_end(cond_bb)
            i_cur = self.builder.load(i_slot, name=self._fresh("math.fact.i"))
            keep = self.builder.icmp_signed(
                "<=", i_cur, n, name=self._fresh("math.fact.keep")
            )
            self.builder.cbranch(keep, body_bb, end_bb)
            self.builder.position_at_end(body_bb)
            acc = self.builder.load(acc_slot, name=self._fresh("math.fact.acc"))
            i_box = self.builder.call(
                self.runtime["py_int_from_i64"],
                [i_cur],
                name=self._fresh("math.fact.ibox"),
            )
            new_acc = self.builder.call(
                self.runtime["py_int_mul"],
                [acc, i_box],
                name=self._fresh("math.fact.mul"),
            )
            # py_int_mul borrows both operands and returns a new reference:
            # the previous product and the boxed factor die here, every step.
            self._gc_release(i_box, "math.fact.ibox")
            self._gc_release(acc, "math.fact.acc")
            self.builder.store(new_acc, acc_slot)
            self._emit_post_call_err_check(
                getattr(args[0], "span", None), error_value=new_acc,
            )
            nxt = self.builder.add(
                i_cur, ir.Constant(_I64, 1), name=self._fresh("math.fact.next")
            )
            self.builder.store(nxt, i_slot)
            self.builder.branch(cond_bb)
            self.builder.position_at_end(end_bb)
            result = self.builder.load(acc_slot, name=self._fresh("math.fact.result"))
            # The product is a new reference; consumers take or release it.
            self._note_owned_object_value(result)
            return result
        if kind == "math.isqrt" and self._native_math_operands_are(
            args, kwargs, 1, (IntType,),
        ):
            # isqrt(n): bignum-correct integer square root (floor sqrt) via the
            # py_int_isqrt C helper (integer Newton iteration on boxed ints — it
            # never goes through float, so isqrt((10**30)+1) is exact). The
            # helper raises ValueError for negative n and sets a Python
            # exception; the post-call err-check branches to the error path.
            arg_obj = self._emit_as_object(args[0])
            res = self.builder.call(
                self.runtime["py_int_isqrt"],
                [arg_obj],
                name=self._fresh("math.isqrt"),
            )
            # Hold the new reference across the error edge and the operand's
            # release, then hand it on as the block's last value, as the
            # factorial product does: a consuming output slot accepts only a
            # result its producer defined last.
            res_slot = self._alloca_in_entry(res.type, name="math.isqrt.result.addr")
            self.builder.store(res, res_slot)
            self._emit_post_call_err_check(getattr(args[0], "span", None))
            self._gc_release_if_owned(arg_obj, args[0])
            result = self.builder.load(res_slot, name=self._fresh("math.isqrt.result"))
            self._note_owned_object_value(result)
            return result
        if kind == "math.sqrt" and self._native_math_operands_are(
            args, kwargs, 1, _REAL_OPERAND_TYPES,
        ):
            value = self._emit_native_math_real(args[0])
            result = self.builder.call(
                self._get_sqrt_function(),
                [value],
                name=self._fresh("math.sqrt"),
            )
            negative = self.builder.fcmp_ordered(
                "<",
                value,
                ir.Constant(_DOUBLE, 0.0),
                name=self._fresh("math.sqrt.negative"),
            )
            fn = self.current_function
            error_bb = fn.append_basic_block(name=self._fresh("math.sqrt.domain"))
            done_bb = fn.append_basic_block(name=self._fresh("math.sqrt.done"))
            self.builder.cbranch(negative, error_bb, done_bb)
            self.builder.position_at_end(error_bb)
            self.builder.call(
                self.runtime["py_raise_value_error_float"],
                [
                    self._pooled_cstr_ptr(
                        "expected a nonnegative input, got ",
                        ".math.sqrt.msg",
                    ),
                    value,
                ],
                name=self._fresh("math.sqrt.raise"),
            )
            self._emit_post_call_err_check(getattr(args[0], "span", None))
            self.builder.branch(done_bb)
            self.builder.position_at_end(done_bb)
            return result
        if kind == "math.pow" and self._native_math_operands_are(
            args, kwargs, 2, _REAL_OPERAND_TYPES,
        ):
            base = self._emit_native_math_real(args[0])
            exponent = self._emit_native_math_real(args[1])
            result = self.builder.call(
                self._get_pow_function(),
                [base, exponent],
                name=self._fresh("math.pow"),
            )
            # C99 Annex F gives every non-finite input CPython's value. A
            # non-finite result of finite inputs is CPython's error: NaN or a
            # zero base is a domain error, anything else overflowed.
            finite_inputs = self.builder.and_(
                self._emit_f64_is_finite(base, "math.pow.base"),
                self._emit_f64_is_finite(exponent, "math.pow.exponent"),
                name=self._fresh("math.pow.finite.inputs"),
            )
            result_finite = self._emit_f64_is_finite(result, "math.pow.result")
            failed = self.builder.and_(
                finite_inputs,
                self.builder.not_(result_finite, name=self._fresh("math.pow.nonfinite")),
                name=self._fresh("math.pow.failed"),
            )
            fn = self.current_function
            error_bb = fn.append_basic_block(name=self._fresh("math.pow.error"))
            domain_bb = fn.append_basic_block(name=self._fresh("math.pow.domain"))
            range_bb = fn.append_basic_block(name=self._fresh("math.pow.range"))
            done_bb = fn.append_basic_block(name=self._fresh("math.pow.done"))
            self.builder.cbranch(failed, error_bb, done_bb)
            self.builder.position_at_end(error_bb)
            result_nan = self.builder.icmp_unsigned(
                ">",
                self._emit_f64_magnitude_bits(result, "math.pow.result.nan"),
                ir.Constant(_I64, _INFINITY_BITS),
                name=self._fresh("math.pow.result.isnan"),
            )
            zero_base = self.builder.fcmp_ordered(
                "==",
                base,
                ir.Constant(_DOUBLE, 0.0),
                name=self._fresh("math.pow.zero.base"),
            )
            domain = self.builder.or_(
                result_nan,
                zero_base,
                name=self._fresh("math.pow.is.domain"),
            )
            self.builder.cbranch(domain, domain_bb, range_bb)
            span = getattr(args[0], "span", None)
            self.builder.position_at_end(domain_bb)
            self._emit_builtin_exception_and_branch("ValueError", "math domain error", span)
            self.builder.position_at_end(range_bb)
            self._emit_builtin_exception_and_branch("OverflowError", "math range error", span)
            self.builder.position_at_end(done_bb)
            return result
        return None

    def _emit_i64_abs(self, value: ir.Value, name: str) -> ir.Value:
        zero = ir.Constant(_I64, 0)
        neg = self.builder.icmp_signed("<", value, zero, name=self._fresh(name + ".neg"))
        flipped = self.builder.sub(zero, value, name=self._fresh(name + ".flip"))
        return self.builder.select(neg, flipped, value, name=self._fresh(name))

    def _emit_i64_gcd(self, left: ir.Value, right: ir.Value) -> ir.Value:
        fn = self.current_function
        a_slot = self._alloca_in_entry(_I64, name="math.gcd.a.addr")
        b_slot = self._alloca_in_entry(_I64, name="math.gcd.b.addr")
        self.builder.store(self._emit_i64_abs(left, "math.gcd.a.abs"), a_slot)
        self.builder.store(self._emit_i64_abs(right, "math.gcd.b.abs"), b_slot)

        cond_bb = fn.append_basic_block(name=self._fresh("math.gcd.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("math.gcd.body"))
        end_bb = fn.append_basic_block(name=self._fresh("math.gcd.end"))
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        b_cur = self.builder.load(b_slot, name=self._fresh("math.gcd.b"))
        done = self.builder.icmp_signed(
            "==",
            b_cur,
            ir.Constant(_I64, 0),
            name=self._fresh("math.gcd.done"),
        )
        self.builder.cbranch(done, end_bb, body_bb)

        self.builder.position_at_end(body_bb)
        a_cur = self.builder.load(a_slot, name=self._fresh("math.gcd.a"))
        b_body = self.builder.load(b_slot, name=self._fresh("math.gcd.b.cur"))
        rem = self.builder.srem(a_cur, b_body, name=self._fresh("math.gcd.rem"))
        self.builder.store(b_body, a_slot)
        self.builder.store(rem, b_slot)
        self.builder.branch(cond_bb)

        self.builder.position_at_end(end_bb)
        return self.builder.load(a_slot, name=self._fresh("math.gcd.result"))


__all__ = ["NativeMathLoweringMixin"]
