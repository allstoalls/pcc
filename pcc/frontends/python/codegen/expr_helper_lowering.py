"""Misc expression helper lowering for L1CodeGen."""
from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import BoolLit, BoolType, DynType, Expr, FloatType, IntLit, IntType, Name, StrLit, Subscript, Type
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.comprehension_stop import emit_decision


_I1 = ir.IntType(1)
_I64 = ir.IntType(64)
_I64_MIN = -(1 << 63)
_I64_MAX = (1 << 63) - 1
_DOUBLE = ir.DoubleType()


def _positive_constant(value) -> int:
    """The number that ``value`` is known to be when that is above zero, else 0."""
    number = value.value if isinstance(value, ir.Constant) else 0
    return number if isinstance(number, int) and 0 < number < 1 << (value.type.width - 1) else 0


def emit_python_floordiv_i64_unchecked(
    builder,
    a: ir.Value,
    b: ir.Value,
    name_prefix: str,
) -> ir.Value:
    """Emit Python signed floor division after the caller rejects ``b == 0``.

    Both the regular unboxed-int lowering and the pure low-IR lowering use
    this arithmetic core.  Zero-division handling remains with the caller
    because only the regular path has an exception exit; low IR admits this
    helper only for a divisor already proven to be a non-zero literal.
    """
    divisor = _positive_constant(b)
    if divisor and divisor & (divisor - 1) == 0:
        return builder.ashr(a, ir.Constant(a.type, divisor.bit_length() - 1), name=name_prefix)
    if divisor:
        # ~a // b is ~(a // b), and one of a and ~a is not negative:
        # pcc/proof/constant_division.py.
        sign = builder.ashr(a, ir.Constant(a.type, a.type.width - 1), name=name_prefix + ".sign")
        size = builder.udiv(builder.xor(a, sign, name=name_prefix + ".size"), b, name=name_prefix + ".q")
        return builder.xor(size, sign, name=name_prefix)
    zero = ir.Constant(a.type, 0)
    one = ir.Constant(a.type, 1)
    q = builder.sdiv(a, b, name=name_prefix + ".q")
    # A division takes far longer than a product.
    r = builder.sub(a, builder.mul(q, b, name=name_prefix + ".part"), name=name_prefix + ".r")
    r_nz = builder.icmp_signed("!=", r, zero, name=name_prefix + ".r_nz")
    r_neg = builder.icmp_signed("<", r, zero, name=name_prefix + ".r_neg")
    b_neg = builder.icmp_signed("<", b, zero, name=name_prefix + ".b_neg")
    sign_diff = builder.xor(r_neg, b_neg, name=name_prefix + ".sign_diff")
    need_fix = builder.and_(r_nz, sign_diff, name=name_prefix + ".need_fix")
    q_minus_1 = builder.sub(q, one, name=name_prefix + ".q_fix")
    return builder.select(need_fix, q_minus_1, q, name=name_prefix)


def emit_python_mod_i64_unchecked(builder, a: ir.Value, b: ir.Value, name_prefix: str) -> ir.Value:
    """Python's signed ``a % b`` after the caller rejects ``b == 0``. What is
    left has the sign of the divisor; ``srem`` gives it that of the dividend."""
    divisor = _positive_constant(b)
    if divisor and divisor & (divisor - 1) == 0:
        return builder.and_(a, ir.Constant(a.type, divisor - 1), name=name_prefix)
    if divisor:
        quotient = emit_python_floordiv_i64_unchecked(builder, a, b, name_prefix + ".q")
        return builder.sub(a, builder.mul(quotient, b, name=name_prefix + ".part"), name=name_prefix)
    r = builder.srem(a, b, name=name_prefix + ".r")
    zero = ir.Constant(a.type, 0)
    r_nz = builder.icmp_signed("!=", r, zero, name=name_prefix + ".r_nz")
    sign_xor = builder.xor(r, b, name=name_prefix + ".sign_xor")
    sign_diff = builder.icmp_signed("<", sign_xor, zero, name=name_prefix + ".sign_diff")
    need_fix = builder.and_(r_nz, sign_diff, name=name_prefix + ".need_fix")
    r_plus_b = builder.add(r, b, name=name_prefix + ".r_fix")
    return builder.select(need_fix, r_plus_b, r, name=name_prefix)


class ExprHelperLoweringMixin:
    def _join_reversed_strs(self, parts: list[str]) -> str:
        rev: list[str] = []
        i = len(parts) - 1
        while i >= 0:
            rev.append(parts[i])
            i -= 1
        return ".".join(rev)

    def _tuple_elems_are_uniform(
        self,
        elems: tuple[Type, ...],
        first: Type,
    ) -> bool:
        i = 0
        while i < len(elems):
            if elems[i] != first:
                return False
            i += 1
        return True

    def _lambda_simple_subscript(self, expr, param_name):
        """If ``expr`` is ``Name(param)[IntLit|StrLit]``, return the
        Python literal value. Else None."""
        if not isinstance(expr, Subscript):
            return None
        if not (isinstance(expr.obj, Name) and expr.obj.ident == param_name):
            return None
        if isinstance(expr.idx, IntLit):
            return expr.idx.value
        if isinstance(expr.idx, StrLit):
            return expr.idx.value
        return None


    # -- Comprehensions -----------------------------------------------


    def _emit_comprehension_innermost(
        self,
        kind: str,
        container: ir.Value,
        elt_expr,
        key_expr,
        val_expr,
    ) -> None:
        if kind in ("any", "all"):
            emit_decision(self, kind, elt_expr)
            return
        if kind == "list":
            # The append is all that follows the value, and it is the list's
            # own when nothing else has it.
            value = self._emit_expr_with_cpy_operand_cleanup(elt_expr, (), as_pcc_object=True)
            owned = self._owned_release_needed(value, elt_expr) or (
                self._container_store_temp_needs_release(elt_expr, elt_expr.ty, False)
            )
            self.builder.call(self.runtime["pcc_list_append_take" if owned else "py_list_append"], [container, value])
            self._emit_post_call_err_check(getattr(elt_expr, "span", None))
            if self._comprehension_stop is not None:
                # next() takes the first item only.
                self.builder.store(ir.Constant(_I1, 1), self._comprehension_stop)
            return
        expressions = (key_expr, val_expr) if kind == "dict" else (elt_expr,)
        roots = []
        operands = [container]
        for expression in expressions:
            value = self._emit_expr_with_cpy_operand_cleanup(
                expression, (), as_pcc_object=True,
                rooted_pcc_lifetimes=tuple(roots),
            )
            owned = self._owned_release_needed(value, expression) or (
                self._container_store_temp_needs_release(expression, expression.ty, False)
            )
            root = self._enter_container_temp_root(value, self._fresh("comp.element"))
            roots.append((root, owned))
            operands.append(value)
        # Insertion retains its operands. Balance the expression owners on
        # success and on hash/equality errors; keep a dict key alive while its
        # value is evaluated (which may rebind the key's source or raise).
        old_err = self._current_try_err_block()
        target = old_err if old_err is not None else self._ensure_fn_err_exit()
        self._try_err_block = self._make_cpy_operand_cleanup_block(
            (), (), target, "comp.element.error", rooted_pcc_lifetimes=tuple(roots),
        )
        try:
            self.builder.call(self.runtime["py_dict_set" if kind == "dict" else "py_set_add"], operands)
            self._emit_post_call_err_check(getattr(expressions[0], "span", None))
        finally:
            self._try_err_block = old_err
        self._release_rooted_pcc_lifetimes(tuple(roots))

    def _emit_comprehension_level(
        self,
        kind: str,
        container: ir.Value,
        generators: list,
        tuple_unpacks: list,
        idx: int,
        elt_expr,
        key_expr,
        val_expr,
    ) -> None:
        if idx >= len(generators):
            self._emit_comprehension_innermost(
                kind,
                container,
                elt_expr,
                key_expr,
                val_expr,
            )
            return
        self._emit_comprehension_generator(
            kind,
            container,
            generators,
            tuple_unpacks,
            idx,
            elt_expr,
            key_expr,
            val_expr,
        )













    def _emit_as_object(self, expr: Expr) -> ir.Value:
        """Emit ``expr`` and marshal the result to PyObject*."""
        if isinstance(expr.ty, IntType):
            exact = self._maybe_emit_exact_int_object(expr)
            if exact is not None:
                return exact
        v = self._emit_expr_keeping_object(expr)
        boxed_valueclass = self._emit_valueclass_payload_to_object(v, expr.ty)
        if boxed_valueclass is not None:
            return boxed_valueclass
        boxed = marshal.marshal_to_object(
            self.builder, self.module, self.runtime, v, expr.ty
        )
        if isinstance(expr.ty, (IntType, FloatType)):
            self._note_scalar_box(v, boxed)
        return boxed


    # -- BinOp ---------------------------------------------------------






    def _python_floordiv_i64(self, a: ir.Value, b: ir.Value) -> ir.Value:
        """Python-correct signed floor division on i64."""
        b_is_zero = self.builder.icmp_signed(
            "==", b, ir.Constant(_I64, 0), name=self._fresh("fdiv_bz")
        )
        self._emit_zero_division_check(
            b_is_zero, "division by zero"
        )
        return emit_python_floordiv_i64_unchecked(
            self.builder,
            a,
            b,
            self._fresh("floordiv"),
        )

    def _python_mod_i64(self, a: ir.Value, b: ir.Value) -> ir.Value:
        """Python-correct signed mod on i64; sign follows divisor."""
        b_is_zero = self.builder.icmp_signed(
            "==", b, ir.Constant(_I64, 0), name=self._fresh("mod_bz")
        )
        self._emit_zero_division_check(
            b_is_zero, "division by zero"
        )
        return emit_python_mod_i64_unchecked(self.builder, a, b, self._fresh("mod"))

    def _get_floor_intrinsic(self) -> ir.Function:
        name = "llvm.floor.f64"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_DOUBLE, [_DOUBLE])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "external"
        return fn

    def _get_ceil_intrinsic(self) -> ir.Function:
        name = "llvm.ceil.f64"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_DOUBLE, [_DOUBLE])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "external"
        return fn

    def _get_fabs_intrinsic(self) -> ir.Function:
        name = "llvm.fabs.f64"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_DOUBLE, [_DOUBLE])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "external"
        return fn

    def _get_rint_function(self) -> ir.Function:
        # libm rint(): round to nearest, ties to even (the default FP rounding
        # mode), which matches CPython's round() banker's rounding. Used
        # instead of floor(x + 0.5), which rounds half away from zero.
        name = "rint"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_DOUBLE, [_DOUBLE])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "external"
        return fn

    def _get_fmod_function(self) -> ir.Function:
        name = "fmod"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_DOUBLE, [_DOUBLE, _DOUBLE])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "external"
        return fn

    def _get_pow_function(self) -> ir.Function:
        name = "pow"
        existing = self.module.globals.get(name)
        if isinstance(existing, ir.Function):
            return existing
        fnty = ir.FunctionType(_DOUBLE, [_DOUBLE, _DOUBLE])
        fn = ir.Function(self.module, fnty, name=name)
        fn.linkage = "external"
        return fn

    # -- UnaryOp -------------------------------------------------------

    def _f64_from_emitted(self, value: ir.Value, expr: Expr) -> ir.Value:
        """The ``double`` of an emitted float-typed expression.

        A float result can arrive boxed: a call through a live import binding
        or another object call returns its result object even when the
        callee is typed ``-> float``. Unbox it and release the owned box.
        """
        if not isinstance(value.type, ir.PointerType):
            return value
        unboxed = marshal.marshal_from_object(
            self.builder, self.module, self.runtime, value, FloatType(name="float")
        )
        self._gc_release_if_owned(value, expr)
        return unboxed

    def _emit_range_bound_i64(self, expr: Expr) -> ir.Value:
        """A ``range()`` argument as ``i64`` for a native range loop. An int
        is converted directly; any other value goes through the index
        protocol, as range_new's PyNumber_Index does: ``__index__`` (an int
        subclass's included), or CPython's "'X' object cannot be
        interpreted as an integer". An int too large for the loop's 64-bit
        counter raises OverflowError (py_index_i64 would clamp it, the
        slice-index rule, and the loop would silently count wrong values).
        """
        literal = self._static_literal_int_value(expr)
        if literal is not None and _I64_MIN <= literal <= _I64_MAX:
            return ir.Constant(_I64, literal)
        if isinstance(expr, (IntLit, BoolLit)) or isinstance(expr.ty, (IntType, BoolType)):
            return self._emit_expr_as_i64(expr)
        value = self._emit_expr(expr)
        if value in self._cpy_values:
            return self.builder.call(
                self.runtime["py_cpy_to_i64"], [value], name=self._fresh("cpy.to_i64"),
            )
        if self._ir_type_matches(value.type, _I64):
            # A machine integer already (an explicit i64 projection).
            return value
        boxed = value
        if isinstance(value.type, ir.PointerType):
            owned = (value,) if self._owned_release_needed(value, expr) else ()
        else:
            # An unboxed float: box it for the protocol's TypeError.
            boxed = marshal.marshal_to_object(self.builder, self.module, self.runtime, value, expr.ty)
            owned = (boxed,)
        result = self.builder.call(
            self.runtime["py_range_bound_i64"], [boxed], name=self._fresh("range.bound.index"),
        )
        self._emit_post_call_err_check(getattr(expr, "span", None), release_on_error=owned)
        for held in owned:
            self._gc_release(held)
        return result

    def _range_call_is_native(self, call) -> bool:
        """Whether a loop over this range(...) call counts natively: one to
        three plain positional arguments. Any other call (keywords, a
        wrong count, an unpacked argument) makes the range object, which
        raises range()'s TypeError when the loop starts."""
        return (
            not call.kwargs
            and 1 <= len(call.args) <= 3
            and not self._has_starred_unpack(call.args)
            and self._split_starstar_kwargs_unpack(call.args) is None
        )

    def _emit_range_step_i64(self, expr: Expr) -> ir.Value:
        """range()'s step for a native range loop: the bound, then
        range_new's ValueError when it is 0 (a constant non-zero step needs
        no check)."""
        step = self._emit_range_bound_i64(expr)
        if isinstance(step, ir.Constant) and step.value != 0:
            return step
        checked = self.builder.call(
            self.runtime["py_range_check_step"], [step], name=self._fresh("range.step.checked"),
        )
        self._emit_post_call_err_check(getattr(expr, "span", None))
        return checked

    def _emit_expr_as_i64(self, expr: Expr) -> ir.Value:
        """Emit an expression and coerce the result to ``i64``.

        Accepts native int/bool (fast path) and object-typed integers
        (via ``py_int_to_i64``, for e.g. a ``dict`` value that was typed
        as int but materialised as PyObject*).
        """
        if isinstance(expr, IntLit):
            return ir.Constant(_I64, int(expr.value))
        if isinstance(expr, BoolLit):
            return ir.Constant(_I64, 1 if bool(expr.value) else 0)
        value = self._emit_expr(expr)
        if value in self._cpy_values:
            return self.builder.call(
                self.runtime["py_cpy_to_i64"],
                [value],
                name=self._fresh("cpy.to_i64"),
            )
        # Lowering can resolve a Dyn-typed expression (for example an
        # explicit i64(...) projection) to a machine integer. Its physical
        # ABI already proves the required representation: boxing it here
        # would allocate for wide values only to immediately unbox them.
        # Object and CPython pointers still use their checked conversions.
        if self._ir_type_matches(value.type, _I64):
            return value
        if isinstance(expr.ty, IntType):
            if isinstance(value.type, ir.PointerType):
                return marshal.marshal_from_object(
                    self.builder, self.module, self.runtime, value, expr.ty
                )
            return self.builder.sext(value, _I64, name=self._fresh("sext64"))
        if isinstance(expr.ty, BoolType):
            if self._ir_type_matches(value.type, _I1):
                return self.builder.zext(value, _I64, name=self._fresh("b2i"))
            if isinstance(value.type, ir.PointerType):
                i = marshal.marshal_from_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    value,
                    IntType(name="int"),
                )
                return i
            return self.builder.zext(value, _I64, name=self._fresh("b2i"))
        if isinstance(expr.ty, FloatType):
            return self.builder.fptosi(
                self._f64_from_emitted(value, expr), _I64, name=self._fresh("f2i")
            )
        if isinstance(expr.ty, DynType) or self._is_object(expr.ty):
            # Go through the runtime.
            boxed = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, value, expr.ty
            )
            return marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                boxed,
                IntType(name="int"),
            )
        raise NotImplementedError(
            f"Layer 1 cannot reduce {type(expr.ty).__name__} to i64"
        )
