"""Binary operation lowering helpers for L1CodeGen."""
from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    BinOp,
    BoolExpr,
    BoolType,
    ByteArrayType,
    BytesType,
    Call,
    ClassType,
    ComplexType,
    DictType,
    DynType,
    FloatType,
    FuncType,
    IfExpr,
    IntLit,
    IntType,
    ListExpr,
    ListType,
    SetType,
    StrType,
    TupleType,
    Name,
    Type,
    UnaryOp,
)
from pcc.frontends.python.codegen.float_tree_lowering import emit_boxed_float_tree, float_tree_names
from pcc.frontends.python.codegen.numeric_query_lowering import emit_query_tree, query_tree_names
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.call_object_lowering import (
    frame_operand_sources,
    restore_frame_operand_modes,
    set_frame_operand_modes,
)
from pcc.frontends.python.codegen.errors import L1CodegenError


_I1 = ir.IntType(1)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
_CSTR = ir.IntType(8).as_pointer()


def _container_operator(expr, runtime_name):
    # The shape limits speculation. Only runtime selection can establish
    # the method, the concrete operand types and the inherited storage.
    if runtime_name == "py_obj_add" and isinstance(expr.rhs, ListExpr):
        op, guarded = 0, "py_obj_add_list_rhs"
    elif runtime_name == "py_obj_or" and isinstance(expr.rhs, Call) and expr.rhs.is_set_literal:
        op, guarded = 1, "py_obj_or_set_rhs"
    else:
        return runtime_name, ()
    from pcc.ir.eqsat.calls import container_order

    order = container_order(op)
    if order is None:
        return runtime_name, ()
    return guarded, order


def _same_type_kind(a: Type, b: Type) -> bool:
    return type(a) is type(b)


def _raw_int_name(ty: Type) -> str:
    name = getattr(ty, "name", "")
    if name == "pcc.i64" or name == "pcc.u64":
        return name
    return ""


# Slot-call binops whose operator has the inline tagged-int fast path.
_SLOT_TAGGED_FAST_OPS = {
    "py_obj_add": "+",
    "py_obj_sub": "-",
    "py_obj_mul_slots": "*",
    "py_obj_mod": "%",
    "py_obj_and": "&",
    "py_obj_or": "|",
    "py_obj_xor": "^",
}


class BinaryOpLoweringMixin:
    _INLINE_TAGGED_BINOPS = ("+", "-", "*", "&", "|", "^")

    def _slot_call_binary_runtime(self, expr, object_boundary=False):
        """Select an object protocol, never an annotation-derived int kernel.

        A scalar expression retains its usual representation unless its
        consumer requires an object. At that boundary ordinary annotated
        integers/floats use actual runtime tag and dunder dispatch; annotations
        never admit a primitive integer kernel or prove overflow impossible.
        Explicit machine projections retain their own lowering.
        """
        if (expr.op not in ("+", "-", "*", "/", "//", "%", "**", "<<", ">>", "&", "|", "^", "@") or getattr(self, "_freestanding_module", False)
                or getattr(self, "_runtime_port_module", False)):
            return None
        function = self.current_function
        if function is not None and (
                function.name in getattr(self, "_manual_pointer_abi_functions", ())
                or function.name in getattr(self, "_c_abi_export_symbols", ())):
            return None
        # Scaffold-on compiler modules can still perform ordinary Python
        # arithmetic. Only actual manual function/module boundaries exclude
        # this route; a scaffold flag alone is not a machine-value contract.
        for ty in (expr.ty, expr.lhs.ty, expr.rhs.ty):
            if isinstance(ty, IntType) and (
                    ty.name != "int" or ty.width != 64 or not ty.signed):
                return None
            if isinstance(ty, FloatType) and (ty.name != "float" or ty.width != 64):
                return None
            if self._is_valueclass_payload_type(ty):
                return None
        if isinstance(expr.ty, (IntType, BoolType, FloatType)) and not object_boundary:
            return None
        if self._expr_looks_cpython(expr) or self._expr_returns_unsafe_raw_pointer(expr):
            return None
        for operand in (expr.lhs, expr.rhs):
            if self._expr_returns_unsafe_raw_pointer(operand):
                return None
        if expr.op == "**":
            # Preserve the existing exact integer power producer at an object
            # boundary. This is not a generic annotation-derived arithmetic
            # kernel: only the numeric shape already admitted by the exact
            # power path is supported. Its NEW result can also be a float
            # for a negative exponent and must remain an owning object.
            if (object_boundary and isinstance(expr.ty, IntType)
                    and isinstance(expr.lhs.ty, (IntType, BoolType))
                    and isinstance(expr.rhs.ty, (IntType, BoolType))):
                self._guard_integer_power_operand_provenance(expr.lhs, expr.rhs)
                return "py_int_pow"
            if object_boundary:
                # At an object boundary every other power uses the runtime
                # protocol: int, float and complex power by actual tag (a
                # negative float base to a fractional power is complex), user
                # __pow__/__rpow__ with reflected dispatch, and CPython's
                # TypeError for anything else, publishing its NEW result into
                # the consumer's root. With a dynamic peer a visible
                # float-capable integer power still fails closed, as on every
                # other consumer of the same expression.
                if isinstance(expr.lhs.ty, DynType) or isinstance(expr.rhs.ty, DynType):
                    self._guard_integer_power_operand_provenance(expr.lhs, expr.rhs)
                return "py_obj_pow"
            return None
        if expr.op == "@":
            # No builtin type defines matrix multiplication: the user
            # protocol (or its TypeError) publishes the NEW result.
            return "py_user_matmul_dispatch"
        if expr.op in ("&", "|", "^"):
            # Actual runtime tags select arbitrary-precision integer, bool,
            # container or user/reflected protocols. An annotation never
            # proves the integer fast path or permits scalar truncation.
            if expr.op == "&":
                return "py_obj_and"
            if expr.op == "|":
                return "py_obj_or"
            return "py_obj_xor"
        if expr.op == "*":
            # The slot ABI owns both numeric inputs and every repetition
            # snapshot. Ordinary int counts never pass through an i64 lane
            # unless the runtime has checked their actual index value. Away
            # from an object boundary complex keeps its typed route.
            if not object_boundary and any(
                    isinstance(ty, ComplexType) for ty in (expr.ty, expr.lhs.ty, expr.rhs.ty)):
                return None
            return "py_obj_mul_slots"
        if expr.op == "%":
            # An object consumer needs actual runtime dispatch even when
            # inference says int/float. The numeric and formatting branches
            # publish the runtime result without annotation-derived kernels.
            numeric = (IntType, BoolType, FloatType)
            if (not object_boundary and isinstance(expr.lhs.ty, numeric)
                    and isinstance(expr.rhs.ty, numeric)):
                return None
            return "py_obj_mod"
        if expr.op in ("<<", ">>"):
            # Keep arbitrary-precision values and counts boxed. The runtime
            # checks actual types and count sign/size; annotations prove no
            # fixed-width arithmetic property.
            return "py_obj_lshift" if expr.op == "<<" else "py_obj_rshift"
        if expr.op == "//":
            # Preserve the existing generic floor-division runtime route.
            # Its inputs are leased managed objects and its return is NEW;
            # integer zero is the existing NULL-without-TLS caller contract.
            # Ordinary numeric annotations do not prove an integer kernel; a
            # complex operand reaches the protocol's TypeError.
            if object_boundary or any(isinstance(ty, DynType) for ty in (expr.ty, expr.lhs.ty, expr.rhs.ty)):
                return "py_obj_floordiv"
            return None
        if expr.op == "/":
            # Match the existing dynamic division route exactly. Its runtime
            # numeric/dunder dispatch is unchanged; only NEW publication moves
            # ahead of caller error checks and operand cleanup. At an object
            # boundary numeric and complex annotations use the same protocol.
            if object_boundary or any(isinstance(ty, DynType) for ty in (expr.ty, expr.lhs.ty, expr.rhs.ty)):
                return "py_obj_truediv"
            return None
        if expr.op == "-":
            # Complex subtraction keeps its typed ABI away from an object
            # boundary; there py_obj_sub takes complex pairs too.
            if not object_boundary and any(
                    isinstance(ty, ComplexType) for ty in (expr.ty, expr.lhs.ty, expr.rhs.ty)):
                return None
            return "py_obj_sub"
        return "py_obj_add"

    def _slot_call_power_provenance_expr(self, expr):
        """Normalize builtin power syntax inside the literal proof grammar."""
        if isinstance(expr, Call):
            power = self._slot_call_builtin_power_expr(expr)
            if power is None:
                return expr
            expr = power
        if isinstance(expr, BinOp) and expr.op in (
                "+", "-", "*", "//", "%", "**", "&", "|", "^", "<<", ">>"):
            lhs = self._slot_call_power_provenance_expr(expr.lhs)
            rhs = self._slot_call_power_provenance_expr(expr.rhs)
            if lhs is not expr.lhs or rhs is not expr.rhs:
                return BinOp(span=expr.span, ty=expr.ty, op=expr.op, lhs=lhs, rhs=rhs)
        elif isinstance(expr, UnaryOp) and expr.op in ("+", "-", "~"):
            operand = self._slot_call_power_provenance_expr(expr.operand)
            if operand is not expr.operand:
                return UnaryOp(span=expr.span, ty=expr.ty, op=expr.op, operand=operand)
        return expr

    def _guard_integer_power_operand_provenance(self, lhs, rhs):
        """Reject visible float-capable power values before an int kernel.

        Inference keeps int ** int typed as int even when a negative exponent
        returns a float. This bounded value-producer walk reuses the literal
        integer proof; it never evaluates arbitrary powers on the host.
        Names, aliases and arbitrary calls can hide the same provenance and
        still need an actual runtime-tag power dispatcher.
        """
        if (getattr(self, "_freestanding_module", False)
                or getattr(self, "_runtime_port_module", False)):
            return
        function = self.current_function
        if function is not None and (
                function.name in getattr(self, "_manual_pointer_abi_functions", ())
                or function.name in getattr(self, "_c_abi_export_symbols", ())):
            return
        for operand in (lhs, rhs):
            if isinstance(operand.ty, IntType) and (
                    operand.ty.name != "int" or operand.ty.width != 64 or not operand.ty.signed):
                return
        pending = [lhs, rhs]
        while pending:
            operand = pending.pop()
            if isinstance(operand, Call):
                operand = self._slot_call_builtin_power_expr(operand)
                if operand is None:
                    continue
            if isinstance(operand, BinOp):
                if operand.op == "**":
                    if isinstance(operand.ty, DynType):
                        # The result is an object: its own tag selects the power.
                        continue
                    proof = self._slot_call_power_provenance_expr(operand)
                    if not self._slot_call_literal_integer_kind(proof):
                        raise L1CodegenError(
                            "power operand may be non-integer after a nested power; "
                            "generic power dispatch is not yet supported"
                        )
                    continue
                if operand.op in ("+", "-", "*", "//", "%"):
                    pending.extend((operand.lhs, operand.rhs))
            elif isinstance(operand, UnaryOp) and operand.op in ("+", "-"):
                pending.append(operand.operand)
            elif isinstance(operand, IfExpr):
                known = self._static_bool_condition(operand.cond)
                if known is None:
                    pending.extend((operand.then_e, operand.else_e))
                else:
                    pending.append(operand.then_e if known else operand.else_e)
            elif isinstance(operand, BoolExpr):
                known = self._static_bool_condition(operand.left)
                if known is None:
                    pending.extend((operand.left, operand.right))
                elif operand.op == "and":
                    pending.append(operand.right if known else operand.left)
                else:
                    pending.append(operand.left if known else operand.right)

    def _slot_call_in_place_operand(self, operand) -> bool:
        """Whether a binary operand is read where it already lives.

        A small int literal is a tagged word, no managed object; a plain
        local or parameter already owns its value in its rooted slot, and no
        callee can rebind it (closure cells are lowered to explicit cell
        reads). Neither needs a fresh owning root, copy, lease-copy or
        release. Module globals can be rebound by callees and stay staged.
        """
        if isinstance(operand, IntLit):
            return (
                isinstance(operand.ty, IntType)
                and operand.ty.name == "int"
                and -(1 << 62) <= operand.value < (1 << 62)
            )
        if not isinstance(operand, Name):
            return False
        entry = self.env.get(operand.ident)
        if entry is None:
            return False
        slot, ir_ty, declared_ty = entry
        if not self._ir_type_matches(ir_ty, _CSTR):
            return False
        global_entry = self._module_globals.get(operand.ident)
        if global_entry is not None and global_entry[0] is slot:
            return False
        if self._cpy_env_flags.get(operand.ident, False):
            return False
        registry = getattr(self, "_fn_gc_root_slot_registry", {}).get(self.current_function.name, ())
        return any(item[1] is slot for item in registry)

    def _emit_object_binop_call(self, runtime_fn, lhs_obj, rhs_obj, label):
        """``runtime_fn(lhs_obj, rhs_obj)``, or py_obj_inplace_op for the
        operation of an augmented assignment (_binop_inplace_code), whose
        operand TypeError names ``<op>=``. Both return NULL without an
        error for an int zero divisor."""
        if self._binop_inplace_code is not None:
            return self.builder.call(
                self.runtime["py_obj_inplace_op"],
                [lhs_obj, rhs_obj, ir.Constant(_I64, self._binop_inplace_code)],
                name=self._fresh(label),
            )
        return self.builder.call(
            self.runtime[runtime_fn], [lhs_obj, rhs_obj], name=self._fresh(label),
        )

    def _inplace_binop_code(self, expr):
        """py_obj_inplace_op's operator code when ``expr`` is the operation
        of the augmented assignment being lowered as ``x = x <op> y``."""
        marked = self._inplace_binop
        if marked is not None and marked[0] is expr:
            return marked[1]
        return None

    def _emit_slot_call_binary_in_place(self, expr, label, runtime_name, output):
        """``local <op> literal`` and friends without staging their operands.

        The literal's tagged word sits in a scratch word (no managed object,
        so no root); a local is passed in its own rooted slot. Two tagged
        ints are combined inline straight into the output root; otherwise
        the runtime call leases the operand slots as any slot-call does.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            operands = []
            for operand in (expr.lhs, expr.rhs):
                if isinstance(operand, IntLit):
                    word = self._alloca_in_entry(_CSTR, name=self._fresh(label + ".word"))
                    self.builder.store(
                        self.builder.inttoptr(
                            ir.Constant(_I64, (operand.value << 1) | 1), _CSTR,
                            name=self._fresh(label + ".word.tagged"),
                        ),
                        word,
                    )
                    operands.append(word)
                else:
                    source = self._slot_call_name_source(operand)
                    if source is None:
                        raise L1CodegenError("in-place binary operand lost its rooted slot: " + operand.ident)
                    operands.append(source[0])
            left, right = operands
            slow = self.current_function.append_basic_block(name=self._fresh("binary.inplace.slow"))
            join = self.current_function.append_basic_block(name=self._fresh("binary.inplace.join"))
            fast_result = self._emit_tagged_int_fast_path(
                expr.op,
                self.builder.load(left, name=self._fresh("binary.inplace.left")),
                self.builder.load(right, name=self._fresh("binary.inplace.right")),
                slow,
                rhs_expr=expr.rhs,
            )
            self.builder.store(fast_result, output)
            self._slot_call_note_published(output)
            self.builder.branch(join)
            self.builder.position_at_end(slow)
            inplace_code = self._inplace_binop_code(expr)
            if inplace_code is not None:
                self._slot_call_runtime_call(
                    "py_obj_inplace_op", (left, right), result_slot=output,
                    suffix_args=(ir.Constant(_I64, inplace_code),), span=expr.span,
                )
            elif runtime_name == "py_obj_mul_slots":
                status = self.builder.call(
                    self.runtime[runtime_name],
                    [self._as_gc_ptr(left), self._as_gc_ptr(right), self._as_gc_ptr(output)],
                    name=self._fresh("binary.inplace.invoke"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "multiplication", expr.span)
                self._emit_post_call_err_check(expr.span)
            else:
                self._slot_call_runtime_call(
                    runtime_name, (left, right), result_slot=output, span=expr.span,
                )
            self.builder.branch(join)
            self.builder.position_at_end(join)
            current = self.builder.load(output, name=self._fresh("binary.inplace.result"))
            if runtime_name == "py_obj_mod":
                self._emit_zero_division_if_null(current, "division by zero")
            else:
                self._guard_cpy_value_not_null(current)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _emit_slot_call_binary(self, expr, label, runtime_name):
        """The NEW result of a binary operation in a root of its own."""
        names = float_tree_names(self, expr)
        queries = None if names is not None else query_tree_names(self, expr)
        output = self._new_slot_call_root(label + ".result")
        if names is None and queries is None:
            return self._emit_slot_call_binary_general(expr, label, runtime_name, output)
        prefix = "float.tree" if queries is None else "query.tree"
        slow = self.current_function.append_basic_block(name=self._fresh(prefix + ".slow"))
        join = self.current_function.append_basic_block(name=self._fresh(prefix + ".join"))
        previous = self._current_try_err_block()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block(
            (output,), previous if previous is not None else self._ensure_fn_err_exit(),
        )
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            if queries is not None:
                emit_query_tree(self, expr, queries, slow, output)
            else:
                emit_boxed_float_tree(self, expr, names, slow, output)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        self.builder.branch(join)
        self.builder.position_at_end(slow)
        # Do not recursively speculate inside either tree's general arm.
        self._float_tree_general = True
        try:
            self._emit_slot_call_binary_general(expr, label, runtime_name, output)
        finally:
            self._float_tree_general = False
        self.builder.branch(join)
        self.builder.position_at_end(join)
        return output

    def _emit_slot_call_binary_general(self, expr, label, runtime_name, output):
        """Publish the NEW binary result before checking or releasing inputs.

        Both operands are independently rooted in source order. Counted
        foreign leases expose their current pointers only during the runtime
        call; that call's result is immediately stored into its empty output
        root. Nested expressions and later-operand failures use the same
        cleanup chain as calls, defaults and argument containers. Literal and
        local operands of a tagged-int-capable operator are read in place.
        """
        if (_SLOT_TAGGED_FAST_OPS.get(runtime_name) == expr.op
                and self.current_function is not None
                and all(isinstance(ty, (DynType, IntType, BoolType))
                        for ty in (expr.lhs.ty, expr.rhs.ty))
                and self._slot_call_in_place_operand(expr.lhs)
                and self._slot_call_in_place_operand(expr.rhs)):
            return self._emit_slot_call_binary_in_place(expr, label, runtime_name, output)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [output]
        staged_operands = []
        previous_modes = []
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            sources = frame_operand_sources(self, (expr.lhs, expr.rhs))
            if sources is not None:
                left, right = sources[0][0], sources[1][0]
                previous_modes = set_frame_operand_modes(self, sources)
            else:
                left = self._emit_slot_call_operand(expr.lhs, label + ".left", later=(expr.rhs,))
                roots.append(left)
                staged_operands.append(left)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                # Nothing is evaluated after the right operand, and the
                # operation itself cannot rebind a private local.
                last = frame_operand_sources(self, (expr.rhs,))
                if last is not None:
                    right = last[0][0]
                    previous_modes = set_frame_operand_modes(self, last)
                else:
                    right = self._emit_slot_call_operand(expr.rhs, label + ".right")
                    roots.append(right)
                    staged_operands.append(right)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            join = None
            if (_SLOT_TAGGED_FAST_OPS.get(runtime_name) == expr.op
                    and self.current_function is not None
                    and all(isinstance(ty, (DynType, IntType, BoolType))
                            for ty in (expr.lhs.ty, expr.rhs.ty))):
                # Two tagged ints whose result is again a tagged int need no
                # lease, call or owner: the immediate goes straight into the
                # empty output root, as the unrooted binop's fast path does.
                slow = self.current_function.append_basic_block(
                    name=self._fresh("binary.slot.slow"),
                )
                join = self.current_function.append_basic_block(
                    name=self._fresh("binary.slot.join"),
                )
                fast_result = self._emit_tagged_int_fast_path(
                    expr.op,
                    self.builder.load(left, name=self._fresh("binary.slot.left.value")),
                    self.builder.load(right, name=self._fresh("binary.slot.right.value")),
                    slow,
                    rhs_expr=expr.rhs,
                )
                self.builder.store(fast_result, output)
                self._slot_call_note_published(output)
                self.builder.branch(join)
                self.builder.position_at_end(slow)
            inplace_code = self._inplace_binop_code(expr)
            if inplace_code is not None:
                self._slot_call_runtime_call(
                    "py_obj_inplace_op", (left, right), result_slot=output,
                    suffix_args=(ir.Constant(_I64, inplace_code),), span=expr.span,
                )
            elif runtime_name == "py_obj_mul_slots":
                status = self.builder.call(
                    self.runtime[runtime_name],
                    [self._as_gc_ptr(left), self._as_gc_ptr(right), self._as_gc_ptr(output)],
                    name=self._fresh("binary.slot.invoke"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "multiplication", expr.span)
                self._emit_post_call_err_check(expr.span)
            else:
                order = ()
                if isinstance(expr.lhs.ty, ClassType):
                    runtime_name, order = _container_operator(expr, runtime_name)
                self._slot_call_runtime_call(
                    runtime_name, (left, right), result_slot=output, argument_order=order, span=expr.span,
                )
            if join is not None:
                self.builder.branch(join)
                self.builder.position_at_end(join)
            current = self.builder.load(output, name=self._fresh("binary.slot.result"))
            if runtime_name in ("py_obj_mod", "py_obj_floordiv"):
                # The existing integer modulo/floor ABI leaves zero-divisor raising
                # to this caller after the pending-error check. Publication
                # already happened, so both success and error cleanup own it.
                self._emit_zero_division_if_null(current, "division by zero")
            else:
                self._guard_cpy_value_not_null(current)
            # The output and any captured expressions belong to this
            # operation. Reused frame inputs still belong to their caller.
            self._release_slot_call_roots(tuple(staged_operands))
        finally:
            restore_frame_operand_modes(self, previous_modes)
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return output

    def _binop_route_defers_pins(
        self,
        op: str,
        lhs_ty: Type,
        rhs_ty: Type,
        result_ty: Type,
    ) -> bool:
        """True when ``_emit_binop_value`` reaches an inline tagged-int route.

        Those two routes (``_emit_runtime_int_binop_value`` for boxed
        int/bool operands, ``_emit_dyn_tagged_int_object_binop`` for a
        DynType operand) pin operands only inside their slow block, so the
        caller must not pin them up front.  Mirrors the routing order of
        ``_emit_binop_value``: every earlier branch is keyed on a container,
        text, set, float or complex operand type, none of which may appear.
        """
        if op not in self._INLINE_TAGGED_BINOPS:
            return False
        numeric = (IntType, BoolType)
        if (
            self._int_exprs_are_boxed()
            and isinstance(result_ty, IntType)
            and not _raw_int_name(result_ty)
            and isinstance(lhs_ty, numeric)
            and isinstance(rhs_ty, numeric)
        ):
            return True
        if not (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            return False
        for ty in (lhs_ty, rhs_ty, result_ty):
            if not isinstance(ty, (DynType, IntType, BoolType)):
                return False
        return True

    def _emit_binop_value(
        self,
        op: str,
        lhs: ir.Value,
        lhs_ty: Type,
        rhs: ir.Value,
        rhs_ty: Type,
        result_ty: Type,
        pinned_pcc_on_error: tuple[tuple[ir.Value, bool], ...] = (),
        slow_pins: tuple[ir.Value, ...] = (),
    ) -> ir.Value:
        """Lower ``lhs <op> rhs``; ``slow_pins`` are operands the caller left
        unpinned so that an inline tagged route pins them only around its
        slow call.  Any other route pins them around its whole lowering."""
        if not slow_pins or self._binop_route_defers_pins(op, lhs_ty, rhs_ty, result_ty):
            return self._emit_binop_value_routed(
                op, lhs, lhs_ty, rhs, rhs_ty, result_ty,
                pinned_pcc_on_error=pinned_pcc_on_error,
                slow_pins=slow_pins,
            )
        result = self._emit_binop_value_routed(
            op, lhs, lhs_ty, rhs, rhs_ty, result_ty,
            pinned_pcc_on_error=pinned_pcc_on_error,
        )
        return result

    def _emit_binop_value_routed(
        self,
        op: str,
        lhs: ir.Value,
        lhs_ty: Type,
        rhs: ir.Value,
        rhs_ty: Type,
        result_ty: Type,
        pinned_pcc_on_error: tuple[tuple[ir.Value, bool], ...] = (),
        slow_pins: tuple[ir.Value, ...] = (),
    ) -> ir.Value:
        # CPython values (libpython mode): a binary operator where either
        # operand is a CPython object (e.g. numpy arrays, ``a + b``) must
        # dispatch through libpython's PyNumber_* (``py_cpy_binop``); the
        # native/object ops below do not handle real CPython objects and would
        # raise ``TypeError: unsupported operand``. The other operand is
        # marshalled to CPython (a cpy value stays borrowed; a native int/float
        # is boxed). Inert in no-libpython mode (``_cpy_values`` is empty).
        _cpy_vals = self._cpy_values
        if _cpy_vals and (lhs in _cpy_vals or rhs in _cpy_vals):
            _cpy_op = {
                "+": 0, "-": 1, "*": 2, "/": 3, "//": 4, "%": 5, "**": 6,
                "@": 7,
            }.get(op)
            if _cpy_op is not None:
                rhs_original_owned = (
                    rhs in _cpy_vals and self._cpy_value_is_owned(rhs)
                )
                lhs_c, _l = self._marshal_to_cpython(lhs, lhs_ty)
                self._guard_cpy_value_not_null(
                    lhs_c,
                    (rhs,) if rhs_original_owned else (),
                    (),
                    pinned_pcc_on_error,
                )
                rhs_c, _r = self._marshal_to_cpython(rhs, rhs_ty)
                self._guard_cpy_value_not_null(
                    rhs_c,
                    (lhs_c,) if _l else (),
                    (),
                    pinned_pcc_on_error,
                )
                result = self.builder.call(
                    self.runtime["py_cpy_binop"],
                    [ir.Constant(ir.IntType(64), _cpy_op), lhs_c, rhs_c],
                    name=self._fresh("cpy.binop"),
                )
                if _l:
                    self.builder.call(self.runtime["py_cpy_decref"], [lhs_c])
                    self._forget_owned_cpy_value(lhs_c)
                if _r:
                    self.builder.call(self.runtime["py_cpy_decref"], [rhs_c])
                    self._forget_owned_cpy_value(rhs_c)
                self._mark_owned_cpy_value(result)
                self._guard_cpy_value_not_null(
                    result,
                    (),
                    (),
                    pinned_pcc_on_error,
                )
                return result
        # Phase 2 object ops (str concat / repeat, list concat). Keeping
        # the dispatch here lets augassign (``s += "x"``, ``lst += ...``)
        # take the same code path as the value-form expression.
        if op == "+" and isinstance(lhs_ty, StrType) and isinstance(rhs_ty, StrType):
            return self.builder.call(
                self.runtime["py_str_concat"],
                [lhs, rhs],
                name=self._fresh("str.concat"),
            )
        if op == "+" and (
            (
                isinstance(lhs_ty, (BytesType, ByteArrayType))
                and isinstance(rhs_ty, (BytesType, ByteArrayType, DynType))
            )
            or (
                isinstance(rhs_ty, (BytesType, ByteArrayType))
                and isinstance(lhs_ty, DynType)
            )
        ):
            result = self._emit_object_binop_call("py_bytes_concat", lhs, rhs, "bytes.concat")
            # The runtime returns a NEW bytes/bytearray. Register the actual
            # owner so assignment and discarded expressions consume it even
            # when their static result type is more precise than DynType.
            self._note_owned_object_value(result)
            return result
        if op == "%":
            numeric_static = isinstance(lhs_ty, (IntType, BoolType, FloatType)) and isinstance(
                rhs_ty, (IntType, BoolType, FloatType)
            )
            if not numeric_static:
                lhs_obj = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    lhs,
                    lhs_ty,
                )
                rhs_obj = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    rhs,
                    rhs_ty,
                )
                mod_res = self._emit_object_binop_call("py_obj_mod", lhs_obj, rhs_obj, "obj.mod")
                # py_obj_mod sets TypeError on bad operands (err-check branches
                # those away); on an int zero divisor it returns NULL *without*
                # raising, so a surviving NULL → ZeroDivisionError.
                self._emit_post_call_err_check(None)
                self._emit_zero_division_if_null(
                    mod_res, "division by zero"
                )
                return mod_res
        if op == "%" and isinstance(lhs_ty, StrType):
            lhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                lhs_ty,
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                rhs_ty,
            )
            return self.builder.call(
                self.runtime["py_str_mod"],
                [lhs_obj, rhs_obj],
                name=self._fresh("str.mod"),
            )
        if (
            op == "*"
            and isinstance(lhs_ty, StrType)
            and isinstance(rhs_ty, (IntType, BoolType))
        ):
            rhs_obj = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, rhs, rhs_ty
            )
            return self.builder.call(
                self.runtime["py_str_repeat"],
                [lhs, rhs_obj],
                name=self._fresh("str.rep"),
            )
        if (
            op == "*"
            and isinstance(rhs_ty, StrType)
            and isinstance(lhs_ty, (IntType, BoolType))
        ):
            lhs_obj = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, lhs, lhs_ty
            )
            return self.builder.call(
                self.runtime["py_str_repeat"],
                [rhs, lhs_obj],
                name=self._fresh("str.rep"),
            )
        if (
            op == "*"
            and self._binop_inplace_code is not None
            and isinstance(lhs_ty, ByteArrayType)
            and isinstance(rhs_ty, (IntType, BoolType, DynType))
        ):
            rhs_obj = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, rhs, rhs_ty
            )
            result = self._emit_object_binop_call("py_obj_mul", lhs, rhs_obj, "bytearray.repeat")
            if rhs_obj is not rhs:
                self.builder.call(self.runtime["py_decref"], [rhs_obj])
            self._note_owned_object_value(result)
            return result
        if (
            op == "*"
            and isinstance(lhs_ty, (BytesType, ByteArrayType))
            and isinstance(rhs_ty, (IntType, BoolType))
        ):
            return self.builder.call(
                self.runtime["py_bytes_repeat"],
                [lhs, self._to_int64(rhs, rhs_ty)],
                name=self._fresh("bytes.rep"),
            )
        if (
            op == "*"
            and isinstance(rhs_ty, (BytesType, ByteArrayType))
            and isinstance(lhs_ty, (IntType, BoolType))
        ):
            return self.builder.call(
                self.runtime["py_bytes_repeat"],
                [rhs, self._to_int64(lhs, lhs_ty)],
                name=self._fresh("bytes.rep"),
            )
        if (
            op == "*"
            and isinstance(lhs_ty, (BytesType, ByteArrayType))
            and isinstance(rhs_ty, DynType)
        ):
            n_i64 = marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                IntType(name="int"),
            )
            return self.builder.call(
                self.runtime["py_bytes_repeat"],
                [lhs, n_i64],
                name=self._fresh("bytes.rep.dyn"),
            )
        if (
            op == "*"
            and isinstance(rhs_ty, (BytesType, ByteArrayType))
            and isinstance(lhs_ty, DynType)
        ):
            n_i64 = marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                IntType(name="int"),
            )
            return self.builder.call(
                self.runtime["py_bytes_repeat"],
                [rhs, n_i64],
                name=self._fresh("bytes.rep.dyn"),
            )
        if (
            op == "*"
            and isinstance(lhs_ty, ListType)
            and isinstance(rhs_ty, (IntType, BoolType))
        ):
            n_i64 = self._to_int64(rhs, rhs_ty)
            return self.builder.call(
                self.runtime["py_list_repeat"],
                [lhs, n_i64],
                name=self._fresh("list.rep"),
            )
        if (
            op == "*"
            and isinstance(rhs_ty, ListType)
            and isinstance(lhs_ty, (IntType, BoolType))
        ):
            n_i64 = self._to_int64(lhs, lhs_ty)
            return self.builder.call(
                self.runtime["py_list_repeat"],
                [rhs, n_i64],
                name=self._fresh("list.rep"),
            )
        # Narrow fallback: ``ListType * DynType`` where the DynType
        # payload is a runtime integer. Unbox the Dyn to i64 and
        # route through py_list_repeat. Covers ``[x] * some_dyn``
        # where typing didn't pin DynType as IntType.
        if op == "*" and isinstance(lhs_ty, ListType) and isinstance(rhs_ty, DynType):
            n_i64 = marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                IntType(name="int"),
            )
            return self.builder.call(
                self.runtime["py_list_repeat"],
                [lhs, n_i64],
                name=self._fresh("list.rep.dyn"),
            )
        if op == "*" and isinstance(rhs_ty, ListType) and isinstance(lhs_ty, DynType):
            n_i64 = marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                IntType(name="int"),
            )
            return self.builder.call(
                self.runtime["py_list_repeat"],
                [rhs, n_i64],
                name=self._fresh("list.rep.dyn"),
            )
        if (
            op == "*"
            and isinstance(lhs_ty, TupleType)
            and isinstance(rhs_ty, (IntType, BoolType))
        ):
            return self.builder.call(
                self.runtime["py_tuple_repeat"],
                [lhs, self._to_int64(rhs, rhs_ty)],
                name=self._fresh("tup.rep"),
            )
        if (
            op == "*"
            and isinstance(rhs_ty, TupleType)
            and isinstance(lhs_ty, (IntType, BoolType))
        ):
            return self.builder.call(
                self.runtime["py_tuple_repeat"],
                [rhs, self._to_int64(lhs, lhs_ty)],
                name=self._fresh("tup.rep"),
            )
        if op == "*" and isinstance(lhs_ty, TupleType) and isinstance(rhs_ty, DynType):
            n_i64 = marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                IntType(name="int"),
            )
            return self.builder.call(
                self.runtime["py_tuple_repeat"],
                [lhs, n_i64],
                name=self._fresh("tup.rep.dyn"),
            )
        if op == "*" and isinstance(rhs_ty, TupleType) and isinstance(lhs_ty, DynType):
            n_i64 = marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                IntType(name="int"),
            )
            return self.builder.call(
                self.runtime["py_tuple_repeat"],
                [rhs, n_i64],
                name=self._fresh("tup.rep.dyn"),
            )
        if op == "+" and (
            (isinstance(lhs_ty, ListType) and isinstance(rhs_ty, (ListType, DynType)))
            or (isinstance(rhs_ty, ListType) and isinstance(lhs_ty, DynType))
        ):
            # ListType + (ListType | DynType) or DynType + ListType —
            # ``py_list_concat`` accepts any pcc PyObject* and builds a
            # new list. The Dyn side is trusted to be list-shaped at
            # runtime (mirrors CPython's ``+`` which would raise at
            # runtime for a non-list).
            return self.builder.call(
                self.runtime["py_list_concat"],
                [lhs, rhs],
                name=self._fresh("list.concat"),
            )
        if op == "+" and (
            (
                isinstance(lhs_ty, TupleType)
                and isinstance(rhs_ty, (TupleType, DynType, ClassType))
            )
            or (
                isinstance(rhs_ty, TupleType)
                and isinstance(lhs_ty, (DynType, ClassType))
            )
        ):
            # TupleType + (TupleType | DynType) stays native. The DynType
            # side is trusted to be tuple-shaped at runtime, mirroring the
            # existing ListType + DynType fast path above.
            return self.builder.call(
                self.runtime["py_tuple_concat"],
                [lhs, rhs],
                name=self._fresh("tup.concat"),
            )

        if op == "@":
            # Python's matrix-multiply operator is a normal data-model
            # protocol. Keep this generic: lower to ``lhs.__matmul__(rhs)``
            # through pcc-native object getattr/call rather than adding any
            # package-specific array handling.
            lhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                lhs_ty,
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                rhs_ty,
            )
            return self.builder.call(
                self.runtime["py_user_matmul_dispatch"],
                [lhs_obj, rhs_obj],
                name=self._fresh("obj.matmul"),
            )

        if op == "+" and (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            return self._emit_dyn_tagged_int_object_binop(
                op, lhs, lhs_ty, rhs, rhs_ty,
                pinned_pcc_on_error=pinned_pcc_on_error,
                slow_pins=slow_pins,
            )

        if op == "/" and (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            # True division on a dynamically-typed operand: a DynType value may
            # box an int/float at runtime, so it cannot use the static
            # _to_double + fdiv path below. py_obj_truediv divides numeric
            # operands as doubles (always yielding a float) and defers
            # non-numeric operands to the __truediv__ dunder.
            lhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                lhs_ty,
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                rhs_ty,
            )
            td_res = self._emit_object_binop_call("py_obj_truediv", lhs_obj, rhs_obj, "obj.truediv")
            # py_obj_truediv returns NULL + sets ZeroDivisionError on a zero
            # divisor; branch so ``try/except ZeroDivisionError`` can catch it.
            self._emit_post_call_err_check(None)
            return td_res

        if (
            op in ("|", "&", "-", "^")
            and (
                isinstance(lhs_ty, SetType)
                and isinstance(rhs_ty, (SetType, DynType))
                or isinstance(rhs_ty, SetType)
                and isinstance(lhs_ty, (SetType, DynType))
            )
        ):
            lhs_obj = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, lhs, lhs_ty
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, rhs, rhs_ty
            )
            result = self._emit_checked_set_binary_values(
                op, lhs_obj, rhs_obj, None
            )
            # Every set operator creates a fresh set. SetType expressions
            # are not inferred as owned by the generic BinOp classifier.
            # Publish the actual owner so assignments, nesting and discarded
            # expressions consume it instead of retaining the entire set.
            self._note_owned_object_value(result)
            return result

        # Generic DynType `-` / `*`, mirroring the `+` (py_obj_add) and `/`
        # (py_obj_truediv) paths above. Placed AFTER the native-set block so set
        # difference (`set - set`) and the list/tuple repetition paths (handled
        # earlier) still win. py_obj_sub / py_obj_mul dispatch by runtime tag
        # (int->py_int_*, float->py_float_* which coerces the other numeric
        # operand, seq*int->repetition for mul). Without this, a boxed-float
        # DynType operand (e.g. ``obj.attr - n`` / ``obj.attr * n`` where attr
        # is a float) fell to the i64 path and misread the boxed pointer.
        if op == "-" and (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            return self._emit_dyn_tagged_int_object_binop(
                op, lhs, lhs_ty, rhs, rhs_ty,
                pinned_pcc_on_error=pinned_pcc_on_error,
                slow_pins=slow_pins,
            )

        if op == "**" and (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            # A dynamically typed operand can hold a float, complex or user
            # object: the runtime power protocol decides by actual tag (the
            # integer path below would unbox it as an int).
            return self._emit_dyn_tagged_int_object_binop(
                op, lhs, lhs_ty, rhs, rhs_ty,
                pinned_pcc_on_error=pinned_pcc_on_error,
                slow_pins=slow_pins,
            )

        if op == "//" and (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            lhs_obj = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, lhs, lhs_ty
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder, self.module, self.runtime, rhs, rhs_ty
            )
            fdiv_res = self._emit_object_binop_call("py_obj_floordiv", lhs_obj, rhs_obj, "obj.floordiv")
            # py_obj_floordiv raises for every error, a zero divisor
            # included (py_int_floordiv raises ZeroDivisionError). A NULL
            # that survives the error check is still reported as one.
            self._emit_post_call_err_check(None)
            self._emit_zero_division_if_null(fdiv_res, "division by zero")
            return fdiv_res

        if op == "*" and (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            return self._emit_dyn_tagged_int_object_binop(
                op, lhs, lhs_ty, rhs, rhs_ty,
                pinned_pcc_on_error=pinned_pcc_on_error,
                slow_pins=slow_pins,
            )

        if (
            op == "|"
            and (
                isinstance(lhs_ty, (DictType, DynType))
                and isinstance(rhs_ty, (DictType, DynType))
            )
            and (isinstance(lhs_ty, DictType) or isinstance(rhs_ty, DictType))
        ):
            lhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                lhs_ty,
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                rhs_ty,
            )
            out = self.builder.call(
                self.runtime["py_dict_new"],
                [],
                name=self._fresh("dict.union"),
            )
            self.builder.call(
                self.runtime["py_dict_update"],
                [out, lhs_obj],
                name=self._fresh("dict.union.left"),
            )
            self.builder.call(
                self.runtime["py_dict_update"],
                [out, rhs_obj],
                name=self._fresh("dict.union.right"),
            )
            return out

        if op == "|" and (
            isinstance(lhs_ty, (ClassType, FuncType))
            or isinstance(rhs_ty, (ClassType, FuncType))
        ):
            lhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                lhs_ty,
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                rhs_ty,
            )
            out = self.builder.call(
                self.runtime["py_tuple_new"],
                [ir.Constant(_I64, 2)],
                name=self._fresh("type.union"),
            )
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [out, ir.Constant(_I64, 0), lhs_obj],
            )
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [out, ir.Constant(_I64, 1), rhs_obj],
            )
            return out

        if op in ("&", "|", "^", "<<", ">>") and (
            isinstance(result_ty, DynType)
            or isinstance(lhs_ty, DynType)
            or isinstance(rhs_ty, DynType)
        ):
            return self._emit_dyn_tagged_int_object_binop(
                op, lhs, lhs_ty, rhs, rhs_ty,
                pinned_pcc_on_error=pinned_pcc_on_error,
                slow_pins=slow_pins,
            )

        _complex_binop = {
            "+": "py_complex_add",
            "-": "py_complex_sub",
            "*": "py_complex_mul",
            "/": "py_complex_div",
            # ``**`` routes to a dedicated runtime helper that mirrors
            # CPython's ``_Py_c_pow`` (integer fast path + exp/log/cos/sin
            # general path). Without this the complex operand would fall
            # through to ``_to_int64`` below and raise PCC-PY-COMPILE-001
            # "cannot coerce ComplexType to int" at compile time.
            "**": "py_complex_pow",
        }.get(op)
        if _complex_binop is not None and (
            isinstance(lhs_ty, ComplexType)
            or isinstance(rhs_ty, ComplexType)
            or isinstance(result_ty, ComplexType)
        ):
            lhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                lhs_ty,
            )
            rhs_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                rhs_ty,
            )
            result = self.builder.call(
                self.runtime[_complex_binop],
                [lhs_obj, rhs_obj],
                name=self._fresh("complex.binop"),
            )
            # A new object, whatever the operator: its consumer releases it.
            self._note_owned_object_value(result)
            # py_complex_div and py_complex_pow both raise ZeroDivisionError
            # on a zero divisor / zero-to-negative-or-complex-power.
            if op in ("/", "**"):
                self._emit_post_call_err_check(None)
            return result

        if (
            self._int_exprs_are_boxed()
            and isinstance(result_ty, IntType)
            and not _raw_int_name(result_ty)
            and isinstance(lhs_ty, (IntType, BoolType))
            and isinstance(rhs_ty, (IntType, BoolType))
        ):
            return self._emit_runtime_int_binop_value(
                op,
                lhs,
                lhs_ty,
                rhs,
                rhs_ty,
                pinned_pcc_on_error=pinned_pcc_on_error,
                slow_pins=slow_pins,
            )

        if (
            getattr(self, "_freestanding_module", False)
            and isinstance(result_ty, IntType)
            and result_ty.name == "int"
            and isinstance(lhs_ty, (IntType, BoolType))
            and isinstance(rhs_ty, (IntType, BoolType))
        ):
            raise RuntimeError(
                "freestanding ordinary Python int arithmetic cannot preserve "
                "arbitrary precision; annotate the machine boundary with "
                "pcc.i64 or pcc.u64"
            )

        if op in ("&", "|", "^") and isinstance(lhs_ty, BoolType) and isinstance(rhs_ty, BoolType) and (
                isinstance(result_ty, BoolType) and self._ir_type_matches(lhs.type, _I1)
                and self._ir_type_matches(rhs.type, _I1)):
            # Two bools give a bool, held as one bit.
            if op == "&":
                return self.builder.and_(lhs, rhs, name=self._fresh("bool.and"))
            if op == "|":
                return self.builder.or_(lhs, rhs, name=self._fresh("bool.or"))
            return self.builder.xor(lhs, rhs, name=self._fresh("bool.xor"))

        # Shortcut: bitwise ops + shifts are integer-only.
        if op in ("&", "|", "^", "<<", ">>"):
            lv = self._to_int64(lhs, lhs_ty)
            rv = self._to_int64(rhs, rhs_ty)
            if op == "&":
                return self.builder.and_(lv, rv, name=self._fresh("and"))
            if op == "|":
                return self.builder.or_(lv, rv, name=self._fresh("or"))
            if op == "^":
                return self.builder.xor(lv, rv, name=self._fresh("xor"))
            raw_name = _raw_int_name(result_ty)
            if raw_name:
                # Explicit machine lanes use the target's modulo-64 shift
                # count instead of Python's unbounded shift semantics.
                if (
                    isinstance(rv, ir.Constant)
                    and isinstance(rv.value, int)
                ):
                    rv = ir.Constant(_I64, rv.value & 63)
                else:
                    rv = self.builder.and_(
                        rv,
                        ir.Constant(_I64, 63),
                        name=self._fresh("raw.shift.count"),
                    )
            else:
                self._emit_negative_shift_count_check(rv)
            if op == "<<":
                return self.builder.shl(lv, rv, name=self._fresh("shl"))
            if op == ">>":
                if raw_name == "pcc.u64":
                    return self.builder.lshr(
                        lv,
                        rv,
                        name=self._fresh("lshr"),
                    )
                return self.builder.ashr(lv, rv, name=self._fresh("ashr"))

        # Python ``/`` always returns float even if both operands are
        # integers.
        if op == "/":
            ints = (isinstance(lhs_ty, (IntType, BoolType)) and isinstance(rhs_ty, (IntType, BoolType))
                    and not _raw_int_name(lhs_ty) and not _raw_int_name(rhs_ty)
                    and not getattr(self, "_freestanding_module", False)
                    and not getattr(self, "_runtime_port_module", False))
            if ints and (isinstance(lhs.type, ir.PointerType) or isinstance(rhs.type, ir.PointerType)):
                return self._emit_boxed_int_ratio(lhs, lhs_ty, rhs, rhs_ty)
            lf = self._to_double(lhs, lhs_ty)
            rf = self._to_double(rhs, rhs_ty)
            rf_is_zero = self.builder.fcmp_ordered(
                "==", rf, ir.Constant(_DOUBLE, 0.0), name=self._fresh("td_bz")
            )
            self._emit_zero_division_check(rf_is_zero, "division by zero")
            if ints:
                return self._emit_int_ratio(lf, rf, lhs, rhs)
            return self.builder.fdiv(lf, rf, name=self._fresh("fdiv"))

        # Pick the result's IR type: float if either operand is float.
        if isinstance(lhs_ty, FloatType) or isinstance(rhs_ty, FloatType):
            lf = self._to_double(lhs, lhs_ty)
            rf = self._to_double(rhs, rhs_ty)
            return self._emit_binop_float(op, lf, rf)

        # String ops: ``s * n`` / ``n * s`` → ``py_str_repeat``;
        # ``s + t`` → ``py_str_concat``. Any Dyn operand is boxed
        # via the marshal helper so the runtime's py_str_* helpers
        # see PyObject*.
        if op == "*" and (isinstance(lhs_ty, StrType) or isinstance(rhs_ty, StrType)):
            if isinstance(lhs_ty, StrType):
                s_val, s_ty = lhs, lhs_ty
                n_val, n_ty = rhs, rhs_ty
            else:
                s_val, s_ty = rhs, rhs_ty
                n_val, n_ty = lhs, lhs_ty
            s_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                s_val,
                s_ty,
            )
            n_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                n_val,
                n_ty,
            )
            return self.builder.call(
                self.runtime["py_str_repeat"],
                [s_obj, n_obj],
                name=self._fresh("str.repeat"),
            )
        if op == "+" and (
            (isinstance(lhs_ty, StrType) or isinstance(rhs_ty, StrType))
            and (
                isinstance(lhs_ty, (StrType, DynType))
                and isinstance(rhs_ty, (StrType, DynType))
            )
        ):
            l_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                lhs,
                lhs_ty,
            )
            r_obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                rhs,
                rhs_ty,
            )
            return self.builder.call(
                self.runtime["py_str_concat"],
                [l_obj, r_obj],
                name=self._fresh("str.concat"),
            )

        # Integer (and bool-as-int) path.
        lv = self._to_int64(lhs, lhs_ty)
        rv = self._to_int64(rhs, rhs_ty)
        return self._emit_binop_int(op, lv, rv, result_ty)

    def _emit_raw_int_division_guard(
        self,
        lhs: ir.Value,
        rhs: ir.Value,
        *,
        signed: bool,
    ) -> None:
        """Trap deterministic raw divide UB without managed-runtime edges."""
        zero = ir.Constant(_I64, 0)
        invalid = self.builder.icmp_unsigned(
            "==",
            rhs,
            zero,
            name=self._fresh("raw.div.zero"),
        )
        if signed:
            lhs_min = self.builder.icmp_signed(
                "==",
                lhs,
                ir.Constant(_I64, -(1 << 63)),
                name=self._fresh("raw.div.min"),
            )
            rhs_neg_one = self.builder.icmp_signed(
                "==",
                rhs,
                ir.Constant(_I64, -1),
                name=self._fresh("raw.div.negone"),
            )
            overflow = self.builder.and_(
                lhs_min,
                rhs_neg_one,
                name=self._fresh("raw.div.overflow"),
            )
            invalid = self.builder.or_(
                invalid,
                overflow,
                name=self._fresh("raw.div.invalid"),
            )
        trap_bb = self.current_function.append_basic_block(
            name=self._fresh("raw.div.trap")
        )
        cont_bb = self.current_function.append_basic_block(
            name=self._fresh("raw.div.cont")
        )
        self.builder.cbranch(invalid, trap_bb, cont_bb)
        self.builder.position_at_end(trap_bb)
        trap = self.module.globals.get("llvm.trap")
        if not isinstance(trap, ir.Function):
            trap = ir.Function(
                self.module,
                ir.FunctionType(ir.VoidType(), []),
                name="llvm.trap",
            )
        self.builder.call(trap, [])
        self.builder.unreachable()
        self.builder.position_at_end(cont_bb)

    def _emit_binop_int(
        self,
        op: str,
        lv: ir.Value,
        rv: ir.Value,
        result_ty: Type,
    ) -> ir.Value:
        raw_name = _raw_int_name(result_ty)
        if op == "+":
            return self.builder.add(lv, rv, name=self._fresh("add"))
        if op == "-":
            return self.builder.sub(lv, rv, name=self._fresh("sub"))
        if op == "*":
            return self.builder.mul(lv, rv, name=self._fresh("mul"))
        if op == "//":
            if raw_name:
                signed = raw_name == "pcc.i64"
                self._emit_raw_int_division_guard(lv, rv, signed=signed)
                if signed:
                    return self.builder.sdiv(
                        lv,
                        rv,
                        name=self._fresh("raw.sdiv"),
                    )
                return self.builder.udiv(
                    lv,
                    rv,
                    name=self._fresh("raw.udiv"),
                )
            return self._python_floordiv_i64(lv, rv)
        if op == "%":
            if raw_name:
                signed = raw_name == "pcc.i64"
                self._emit_raw_int_division_guard(lv, rv, signed=signed)
                if signed:
                    return self.builder.srem(
                        lv,
                        rv,
                        name=self._fresh("raw.srem"),
                    )
                return self.builder.urem(
                    lv,
                    rv,
                    name=self._fresh("raw.urem"),
                )
            return self._python_mod_i64(lv, rv)
        if op == "**":
            if raw_name:
                raise L1CodegenError(
                    "raw pcc.i64/pcc.u64 exponentiation is not yet supported; "
                    "use an explicit checked machine helper"
                )
            # Route through the runtime ``py_int_pow`` helper. Both
            # operands box first, then unbox the result back to i64.
            lbox = self.builder.call(
                self.runtime["py_int_from_i64"],
                [lv],
                name=self._fresh("pow.l"),
            )
            rbox = self.builder.call(
                self.runtime["py_int_from_i64"],
                [rv],
                name=self._fresh("pow.r"),
            )
            pow_obj = self.builder.call(
                self.runtime["py_int_pow"],
                [lbox, rbox],
                name=self._fresh("int.pow"),
            )
            return marshal.marshal_from_object(
                self.builder,
                self.module,
                self.runtime,
                pow_obj,
                IntType(name="int"),
            )
        raise NotImplementedError(f"Layer 1 int binop {op!r} not supported")
    def _emit_runtime_int_binop_value(
        self,
        op: str,
        lhs: ir.Value,
        lhs_ty: Type,
        rhs: ir.Value,
        rhs_ty: Type,
        *,
        pinned_pcc_on_error: tuple[tuple[ir.Value, bool], ...] = (),
        slow_pins: tuple[ir.Value, ...] = (),
    ) -> ir.Value:
        fn_name = {
            "+": "py_int_add",
            "-": "py_int_sub",
            "*": "py_int_mul",
            "//": "py_int_floordiv",
            "%": "py_int_mod",
            "**": "py_int_pow",
            "&": "py_int_and",
            "|": "py_int_or",
            "^": "py_int_xor",
            "<<": "py_int_shl",
            ">>": "py_int_shr",
        }.get(op)
        if fn_name is None:
            raise NotImplementedError(f"Layer 1 int binop {op!r} not supported")
        # Boxed shift kernels classify the full count, including huge negative
        # counts and positive saturation. Projecting it to i64 here would raise
        # before valid operations such as 0 << (1 << 100) can reach the kernel.
        lhs_obj = marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            lhs,
            lhs_ty,
        )
        rhs_obj = marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            rhs,
            rhs_ty,
        )
        inline = self._emit_inline_tagged_int_binop_or_call(
            op,
            lhs_obj,
            rhs_obj,
            fn_name,
            slow_pins=slow_pins,
            slow_err_check=True,
            slow_err_cleanup=pinned_pcc_on_error,
        )
        if inline is not None:
            return inline
        result = self.builder.call(
            self.runtime[fn_name],
            [lhs_obj, rhs_obj],
            name=self._fresh("int.obj"),
        )
        self._emit_post_call_err_check(
            None,
            pinned_release_on_error=pinned_pcc_on_error,
        )
        if op == "//" or op == "%":
            # py_int_floordiv / py_int_mod raise ZeroDivisionError for a
            # zero divisor; a NULL past the error check is reported as one.
            self._emit_zero_division_if_null(
                result,
                "division by zero",
                pinned_release_on_error=pinned_pcc_on_error,
            )
        else:
            self._guard_cpy_value_not_null(
                result,
                pinned_pcc_on_error=pinned_pcc_on_error,
            )
        return result
    def _emit_negative_shift_count_check(
        self,
        rv: ir.Value,
        *,
        pinned_release_on_error: tuple[tuple[ir.Value, bool], ...] = (),
    ) -> None:
        # A statically non-negative count cannot take Python's ValueError
        # edge.  Besides avoiding dead control flow, this is required by the
        # freestanding subset: fixed ABI bitfield extraction must not acquire
        # a managed exception-runtime dependency merely because Python shifts
        # reject dynamic negative counts.
        if (
            isinstance(rv, ir.Constant)
            and isinstance(rv.type, ir.IntType)
            and isinstance(rv.value, int)
            and rv.value >= 0
        ):
            return
        fn = self.current_function
        if fn is None:
            raise L1CodegenError("shift lowering requires an active function")
        is_negative = self.builder.icmp_signed(
            "<",
            rv,
            ir.Constant(_I64, 0),
            name=self._fresh("shift.neg"),
        )
        ok_bb = fn.append_basic_block(
            name=self._fresh("shift.ok"),
        )
        err_bb = fn.append_basic_block(
            name=self._fresh("shift.err"),
        )
        self.builder.cbranch(is_negative, err_bb, ok_bb)
        self.builder.position_at_end(err_bb)
        for value, release_owned in pinned_release_on_error:
            if release_owned:
                self._gc_release(value)
        self._emit_builtin_exception_and_branch(
            "ValueError",
            "negative shift count",
            None,
        )
        self.builder.position_at_end(ok_bb)
    def _emit_zero_division_check(
        self,
        is_zero: ir.Value,
        msg: str,
        *,
        pinned_release_on_error: tuple[tuple[ir.Value, bool], ...] = (),
    ) -> None:
        """Raise ZeroDivisionError when ``is_zero`` (an i1) is true.

        Python raises ``ZeroDivisionError`` for ``/``, ``//`` and ``%`` with a
        zero divisor; the unboxed ``sdiv``/``srem``/``fdiv`` lowerings have no
        such trap (signed integer division by zero is UB — ARM64 SDIV silently
        yields 0 — and float division yields inf), so the divisor must be
        checked explicitly before the operation.
        """
        fn = self.current_function
        if fn is None:
            raise L1CodegenError("division lowering requires an active function")
        ok_bb = fn.append_basic_block(name=self._fresh("div.ok"))
        err_bb = fn.append_basic_block(name=self._fresh("div.zero"))
        self.builder.cbranch(is_zero, err_bb, ok_bb)
        self.builder.position_at_end(err_bb)
        for value, release_owned in pinned_release_on_error:
            if release_owned:
                self._gc_release(value)
        self._emit_builtin_exception_and_branch(
            "ZeroDivisionError",
            msg,
            None,
        )
        self.builder.position_at_end(ok_bb)
    def _emit_zero_division_if_null(
        self,
        result: ir.Value,
        msg: str,
        *,
        pinned_release_on_error: tuple[tuple[ir.Value, bool], ...] = (),
    ) -> None:
        """Raise ZeroDivisionError when a boxed ``//``/``%`` result is NULL.

        ``py_int_mod`` / ``py_int_floordiv`` (and ``py_obj_mod`` which delegates
        to them) raise ZeroDivisionError themselves, so the usual
        ``py_err_occurred`` check before this one sees every raised case. A
        NULL that still reaches here has no pending exception, and the
        operation's only such outcome was a zero divisor.
        """
        is_null = self.builder.icmp_signed(
            "==",
            result,
            ir.Constant(result.type, None),
            name=self._fresh("divres_null"),
        )
        self._emit_zero_division_check(
            is_null,
            msg,
            pinned_release_on_error=pinned_release_on_error,
        )
    def _emit_dyn_tagged_int_object_binop(
        self,
        op: str,
        lhs: ir.Value,
        lhs_ty: Type,
        rhs: ir.Value,
        rhs_ty: Type,
        *,
        pinned_pcc_on_error: tuple[tuple[ir.Value, bool], ...] = (),
        slow_pins: tuple[ir.Value, ...] = (),
    ) -> ir.Value:
        """Lower a DynType integer/object binop with one fast/slow contract.

        ``slow_pins`` are pinned only around the ``py_obj_*`` slow call (the
        inline tagged fast path cannot move or raise); ``pinned_pcc_on_error``
        is released on the slow call's error edge."""
        runtime_fn = {
            "+": "py_obj_add",
            "-": "py_obj_sub",
            "*": "py_obj_mul",
            "&": "py_obj_and",
            "|": "py_obj_or",
            "^": "py_obj_xor",
            "<<": "py_obj_lshift",
            ">>": "py_obj_rshift",
            "**": "py_obj_pow",
        }.get(op)
        if runtime_fn is None:
            raise L1CodegenError(f"unsupported DynType tagged binop: {op}")

        lhs_obj = marshal.marshal_to_object(
            self.builder, self.module, self.runtime, lhs, lhs_ty
        )
        rhs_obj = marshal.marshal_to_object(
            self.builder, self.module, self.runtime, rhs, rhs_ty
        )
        # The py_obj_* slow paths can raise through user dunders or unsupported
        # operands; the inline tagged fast path cannot, so the check lives in
        # the slow block (an enclosing try/except still observes it).
        # The operation of an augmented assignment: its operand TypeError
        # names the in-place operator (``+=``), as CPython's does.
        inplace_code = self._binop_inplace_code
        result = self._emit_inline_tagged_int_binop_or_call(
            op,
            lhs_obj,
            rhs_obj,
            runtime_fn,
            slow_pins=slow_pins,
            slow_err_check=True,
            slow_err_cleanup=pinned_pcc_on_error,
            inplace_code=inplace_code,
        )
        if result is None and inplace_code is not None:
            result = self.builder.call(
                self.runtime["py_obj_inplace_op"],
                [lhs_obj, rhs_obj, ir.Constant(_I64, inplace_code)],
                name=self._fresh("obj.binop"),
            )
            self._emit_post_call_err_check(
                None,
                pinned_release_on_error=pinned_pcc_on_error,
            )
        elif result is None:
            result = self.builder.call(
                self.runtime[runtime_fn],
                [lhs_obj, rhs_obj],
                name=self._fresh("obj.binop"),
            )
            self._emit_post_call_err_check(
                None,
                pinned_release_on_error=pinned_pcc_on_error,
            )
        return result

    def _emit_inline_tagged_int_binop_or_call(
        self,
        op: str,
        lhs_obj: ir.Value,
        rhs_obj: ir.Value,
        fn_name: str,
        *,
        slow_pins: tuple[ir.Value, ...] = (),
        slow_err_check: bool = False,
        slow_err_cleanup: tuple[tuple[ir.Value, bool], ...] = (),
        inplace_code: int | None = None,
    ) -> ir.Value | None:
        """Inline tagged fast path with the runtime call as the slow path.

        With ``inplace_code`` the slow path is py_obj_inplace_op with that
        operator code: the operation of an augmented assignment.

        ``slow_pins`` are pinned only around the slow call (the fast path
        never leaves this function, so nothing can relocate its operands),
        and with ``slow_err_check`` the ``py_err_occurred`` probe and the
        NULL guard are emitted inside the slow block instead of after the
        join: the fast path cannot raise.  Measured on ``total += i``: the
        join-side check and the unconditional pins were part of a 1288
        instruction loop iteration (CPython: 718).
        """
        if op not in ("+", "-", "*", "&", "|", "^"):
            return None
        fn = self.current_function
        if fn is None:
            return None
        slow_bb = fn.append_basic_block(
            name=self._fresh("int.tag.slow"),
        )
        join_bb = fn.append_basic_block(
            name=self._fresh("int.tag.join"),
        )
        fast_result = self._emit_tagged_int_fast_path(op, lhs_obj, rhs_obj, slow_bb)
        fast_exit = self.builder._block
        self.builder.branch(join_bb)

        self.builder.position_at_end(slow_bb)
        if inplace_code is not None:
            slow_result = self.builder.call(
                self.runtime["py_obj_inplace_op"],
                [lhs_obj, rhs_obj, ir.Constant(_I64, inplace_code)],
                name=self._fresh("int.obj"),
            )
        else:
            slow_result = self.builder.call(
                self.runtime[fn_name],
                [lhs_obj, rhs_obj],
                name=self._fresh("int.obj"),
            )
        if slow_err_check:
            self._emit_post_call_err_check(
                None,
                pinned_release_on_error=slow_err_cleanup,
            )
            self._guard_cpy_value_not_null(
                slow_result,
                pinned_pcc_on_error=slow_err_cleanup,
            )
        slow_exit = self.builder._block
        self.builder.branch(join_bb)

        self.builder.position_at_end(join_bb)
        phi = self.builder.phi(_CSTR, name=self._fresh("int.tag.result"))
        phi.add_incoming(fast_result, fast_exit)
        phi.add_incoming(slow_result, slow_exit)
        return phi

    def _emit_tagged_int_fast_path(
        self,
        op: str,
        lhs_obj: ir.Value,
        rhs_obj: ir.Value,
        slow_bb,
        rhs_expr=None,
    ) -> ir.Value:
        """Branch to ``slow_bb`` unless both operands are tagged ints whose
        ``op`` result is again a tagged int; otherwise compute it inline.

        Returns the tagged result with the builder at the end of the
        (unterminated) fast block. ``op`` is one of ``+ - * % & | ^``.
        """
        fn = self.current_function
        ptr_one = ir.Constant(_I64, 1)
        lhs_bits = self.builder.ptrtoint(
            lhs_obj,
            _I64,
            name=self._fresh("tag.l.bits"),
        )
        lhs_tag = self.builder.icmp_signed(
            "==",
            self.builder.and_(
                lhs_bits,
                ptr_one,
                name=self._fresh("tag.l.low"),
            ),
            ptr_one,
            name=self._fresh("tag.l.ok"),
        )
        fast_bb = fn.append_basic_block(name=self._fresh("int.tag.fast"))
        if op == "%" and isinstance(rhs_expr, IntLit) and 0 < rhs_expr.value < (1 << 62):
            divisor = rhs_expr.value
            if divisor & (divisor - 1) == 0:
                # For d = 2**k Python's remainder is the low k bits, even
                # for negative x. Keep one more bit for the tag in 2*x+1.
                self.builder.cbranch(lhs_tag, fast_bb, slow_bb)
                self.builder.position_at_end(fast_bb)
                bits = self.builder.and_(
                    lhs_bits, ir.Constant(_I64, 2 * divisor - 1), name=self._fresh("tag.mod.mask"),
                )
                return self.builder.inttoptr(bits, _CSTR, name=self._fresh("tag.ptr"))
        rhs_bits = self.builder.ptrtoint(
            rhs_obj,
            _I64,
            name=self._fresh("tag.r.bits"),
        )
        rhs_tag = self.builder.icmp_signed(
            "==",
            self.builder.and_(
                rhs_bits,
                ptr_one,
                name=self._fresh("tag.r.low"),
            ),
            ptr_one,
            name=self._fresh("tag.r.ok"),
        )
        both_tagged = self.builder.and_(
            lhs_tag,
            rhs_tag,
            name=self._fresh("tag.both"),
        )

        self.builder.cbranch(both_tagged, fast_bb, slow_bb)

        self.builder.position_at_end(fast_bb)
        lhs_val = self.builder.ashr(
            lhs_bits,
            ptr_one,
            name=self._fresh("tag.l.val"),
        )
        rhs_val = self.builder.ashr(
            rhs_bits,
            ptr_one,
            name=self._fresh("tag.r.val"),
        )
        if op == "+":
            raw = self.builder.add(
                lhs_val,
                rhs_val,
                name=self._fresh("tag.add"),
            )
        elif op == "-":
            raw = self.builder.sub(
                lhs_val,
                rhs_val,
                name=self._fresh("tag.sub"),
            )
        elif op == "*":
            pair_type = ir.LiteralStructType([_I64, _I1])
            intrinsic_name = "llvm.smul.with.overflow.i64"
            intrinsic = self.module.globals.get(intrinsic_name)
            if intrinsic is None:
                intrinsic = ir.Function(
                    self.module,
                    ir.FunctionType(pair_type, [_I64, _I64]),
                    name=intrinsic_name,
                )
            pair = self.builder.call(
                intrinsic,
                [lhs_val, rhs_val],
                name=self._fresh("tag.mul.ov"),
            )
            raw = self.builder.extract_value(
                pair,
                [0],
                name=self._fresh("tag.mul"),
            )
            mul_overflow = self.builder.extract_value(
                pair,
                [1],
                name=self._fresh("tag.mul.overflow"),
            )
        elif op == "%":
            # Both integers are 63-bit signed. The remainder fits the
            # same range and the signed i64 division cannot overflow.
            raw = self._python_mod_i64(lhs_val, rhs_val)
        elif op == "&":
            raw = self.builder.and_(
                lhs_val,
                rhs_val,
                name=self._fresh("tag.and"),
            )
        elif op == "|":
            raw = self.builder.or_(
                lhs_val,
                rhs_val,
                name=self._fresh("tag.or"),
            )
        else:
            raw = self.builder.xor(
                lhs_val,
                rhs_val,
                name=self._fresh("tag.xor"),
            )
        if op != "*":
            mul_overflow = None

        if op in ("+", "-", "*"):
            min_tagged = ir.Constant(_I64, -(1 << 62))
            max_tagged = ir.Constant(_I64, (1 << 62) - 1)
            ge_min = self.builder.icmp_signed(
                ">=",
                raw,
                min_tagged,
                name=self._fresh("tag.ge_min"),
            )
            le_max = self.builder.icmp_signed(
                "<=",
                raw,
                max_tagged,
                name=self._fresh("tag.le_max"),
            )
            fits = self.builder.and_(
                ge_min,
                le_max,
                name=self._fresh("tag.fits"),
            )
            if mul_overflow is not None:
                no_overflow = self.builder.not_(
                    mul_overflow,
                    name=self._fresh("tag.mul.no_overflow"),
                )
                fits = self.builder.and_(
                    no_overflow,
                    fits,
                    name=self._fresh("tag.mul.fits"),
                )
            tag_bb = fn.append_basic_block(
                name=self._fresh("int.tag.pack"),
            )
            self.builder.cbranch(fits, tag_bb, slow_bb)
            self.builder.position_at_end(tag_bb)

        tag_bits = self.builder.or_(
            self.builder.shl(
                raw,
                ptr_one,
                name=self._fresh("tag.shift"),
            ),
            ptr_one,
            name=self._fresh("tag.bits"),
        )
        return self.builder.inttoptr(
            tag_bits,
            _CSTR,
            name=self._fresh("tag.ptr"),
        )
    def _emit_boxed_int_ratio(self, lhs, lhs_ty, rhs, rhs_ty) -> ir.Value:
        """``lhs / rhs`` of two ints, one of them an object of any size."""
        operands = []
        boxed = []
        for value, ty in ((lhs, lhs_ty), (rhs, rhs_ty)):
            operand = marshal.marshal_to_object(self.builder, self.module, self.runtime, value, ty)
            operands.append(operand)
            if not isinstance(value.type, ir.PointerType):
                boxed.append(operand)
        result = self.builder.call(
            self.runtime["py_int_truediv"], operands, name=self._fresh("ratio.object"),
        )
        for operand in boxed:
            self.builder.call(self.runtime["py_decref"], [operand])
        self._emit_post_call_err_check(None, error_value=result)
        ratio = marshal.marshal_from_object(
            self.builder, self.module, self.runtime, result, FloatType(name="float"),
        )
        self.builder.call(self.runtime["py_decref"], [result])
        return ratio

    def _emit_int_ratio(self, lf, rf, lhs, rhs) -> ir.Value:
        """``lhs / rhs`` of two machine ints whose doubles are ``lf`` and
        ``rf``. Below 2**53 those are exact and one division rounds once; the
        runtime divides anything larger from the exact quotient."""
        exact = None
        for value in (lf, rf):
            if isinstance(value, ir.Constant):
                continue
            for operator, limit in (("<", 9007199254740992.0), (">", -9007199254740992.0)):
                inside = self.builder.fcmp_ordered(
                    operator, value, ir.Constant(_DOUBLE, limit), name=self._fresh("ratio.exact"),
                )
                exact = inside if exact is None else self.builder.and_(
                    exact, inside, name=self._fresh("ratio.exact"),
                )
        if exact is None:
            return self.builder.fdiv(lf, rf, name=self._fresh("fdiv"))
        fast_bb = self.current_function.append_basic_block(name=self._fresh("ratio.fast"))
        wide_bb = self.current_function.append_basic_block(name=self._fresh("ratio.wide"))
        done_bb = self.current_function.append_basic_block(name=self._fresh("ratio.done"))
        self.builder.cbranch(exact, fast_bb, wide_bb)
        self.builder.position_at_end(fast_bb)
        fast = self.builder.fdiv(lf, rf, name=self._fresh("fdiv"))
        self.builder.branch(done_bb)
        self.builder.position_at_end(wide_bb)
        operands = []
        for value in (lhs, rhs):
            operands.append(self.builder.call(
                self.runtime["py_int_from_i64"], [self._to_int64(value, IntType(name="int"))],
                name=self._fresh("ratio.operand"),
            ))
        # Neither is so large that the quotient could leave the float range.
        wide = self.builder.call(
            self.runtime["py_int_ratio"], operands, name=self._fresh("ratio.wide"),
        )
        for operand in operands:
            self.builder.call(self.runtime["py_decref"], [operand])
        wide_end = self.builder.block
        self.builder.branch(done_bb)
        self.builder.position_at_end(done_bb)
        result = self.builder.phi(_DOUBLE, name=self._fresh("ratio"))
        result.add_incoming(fast, fast_bb)
        result.add_incoming(wide, wide_end)
        return result

    def _emit_float_floor_quotient(self, lv: ir.Value, rv: ir.Value) -> ir.Value:
        """``lv // rv`` for a nonzero divisor, by CPython's _float_div_mod.

        The quotient comes from the exact fmod remainder: ``1.0 // 0.1`` is
        9.0, while the rounded ``1.0 / 0.1`` already is 10.0.
        """
        zero = ir.Constant(_DOUBLE, 0.0)
        one = ir.Constant(_DOUBLE, 1.0)
        rest = self.builder.call(
            self._get_fmod_function(), [lv, rv], name=self._fresh("ffloor_rest"))
        quotient = self.builder.fdiv(
            self.builder.fsub(lv, rest, name=self._fresh("ffloor_whole")), rv,
            name=self._fresh("ffloor_div"),
        )
        differs = self.builder.xor(
            self.builder.fcmp_ordered("<", rest, zero, name=self._fresh("ffloor_rest_neg")),
            self.builder.fcmp_ordered("<", rv, zero, name=self._fresh("ffloor_div_neg")),
            name=self._fresh("ffloor_signs"),
        )
        below = self.builder.and_(
            self.builder.fcmp_ordered("!=", rest, zero, name=self._fresh("ffloor_inexact")),
            differs, name=self._fresh("ffloor_below"),
        )
        quotient = self.builder.select(
            below, self.builder.fsub(quotient, one, name=self._fresh("ffloor_less")), quotient,
            name=self._fresh("ffloor_div"),
        )
        floor = self.builder.call(
            self._get_floor_intrinsic(), [quotient], name=self._fresh("ffloor"))
        # The quotient is within rounding of an integer; take the nearest.
        above = self.builder.fcmp_ordered(
            ">", self.builder.fsub(quotient, floor, name=self._fresh("ffloor_left")),
            ir.Constant(_DOUBLE, 0.5), name=self._fresh("ffloor_above"),
        )
        floor = self.builder.select(
            above, self.builder.fadd(floor, one, name=self._fresh("ffloor_next")), floor,
            name=self._fresh("ffloor"),
        )
        # A zero has the sign of the true quotient, which is below one here.
        signed_zero = self.builder.fmul(
            self.builder.fdiv(lv, rv, name=self._fresh("ffloor_true")), zero,
            name=self._fresh("ffloor_zero"),
        )
        return self.builder.select(
            self.builder.fcmp_ordered("==", quotient, zero, name=self._fresh("ffloor_is_zero")),
            signed_zero, floor, name=self._fresh("ffloor"),
        )

    def _emit_binop_float(self, op: str, lv: ir.Value, rv: ir.Value) -> ir.Value:
        if op == "+":
            return self.builder.fadd(lv, rv, name=self._fresh("fadd"))
        if op == "-":
            return self.builder.fsub(lv, rv, name=self._fresh("fsub"))
        if op == "*":
            return self.builder.fmul(lv, rv, name=self._fresh("fmul"))
        if op == "//":
            # Python float-floor div: floor(a / b). ``x // 0.0`` raises
            # ZeroDivisionError (fdiv would otherwise yield inf/nan).
            self._emit_zero_division_check(
                self.builder.fcmp_ordered(
                    "==", rv, ir.Constant(_DOUBLE, 0.0),
                    name=self._fresh("ffloor_bz"),
                ),
                "division by zero",
            )
            return self._emit_float_floor_quotient(lv, rv)
        if op == "%":
            # ``x % 0.0`` raises ZeroDivisionError (fmod would yield nan).
            self._emit_zero_division_check(
                self.builder.fcmp_ordered(
                    "==", rv, ir.Constant(_DOUBLE, 0.0),
                    name=self._fresh("fmod_bz"),
                ),
                "division by zero",
            )
            # Python float mod uses fmod + correction; simplest is to
            # call libc ``fmod`` and adjust sign.
            fmod_fn = self._get_fmod_function()
            r = self.builder.call(fmod_fn, [lv, rv], name=self._fresh("fmod"))
            # Correct sign: if (r != 0) and (sign(r) != sign(b)) → r += b.
            zero_f = ir.Constant(_DOUBLE, 0.0)
            r_nz = self.builder.fcmp_ordered(
                "!=", r, zero_f, name=self._fresh("fmod_nz")
            )
            r_neg = self.builder.fcmp_ordered(
                "<", r, zero_f, name=self._fresh("fmod_r_neg")
            )
            b_neg = self.builder.fcmp_ordered(
                "<", rv, zero_f, name=self._fresh("fmod_b_neg")
            )
            sign_diff = self.builder.xor(
                r_neg, b_neg, name=self._fresh("fmod_sign_diff")
            )
            need_fix = self.builder.and_(r_nz, sign_diff, name=self._fresh("fmod_fix"))
            corrected = self.builder.fadd(r, rv, name=self._fresh("fmod_corr"))
            # A zero remainder takes the divisor's sign, not fmod's dividend
            # sign. Ordered equality leaves a NaN remainder unchanged.
            r_zero = self.builder.fcmp_ordered(
                "==", r, zero_f, name=self._fresh("fmod_zero")
            )
            signed_zero = self.builder.select(
                b_neg,
                ir.Constant(_DOUBLE, -0.0),
                zero_f,
                name=self._fresh("fmod_signed_zero"),
            )
            zero_adjusted = self.builder.select(
                r_zero, signed_zero, r, name=self._fresh("fmod_zero_adjusted")
            )
            return self.builder.select(
                need_fix, corrected, zero_adjusted, name=self._fresh("fmod_res")
            )
        if op == "**":
            pow_fn = self._get_pow_function()
            power = self.builder.call(pow_fn, [lv, rv], name=self._fresh("fpow"))
            if getattr(self, "_freestanding_module", False) or getattr(self, "_runtime_port_module", False):
                return power
            return self._emit_checked_float_power(power, lv, rv)
        raise NotImplementedError(f"Layer 1 float binop {op!r} not supported")

    def _emit_checked_float_power(self, power: ir.Value, lv: ir.Value, rv: ir.Value) -> ir.Value:
        """``power``, or Python's exception where C gives infinity or NaN: an
        overflow, zero to a negative power, a complex result."""
        finite = self.builder.fcmp_ordered(
            "==", self.builder.fsub(power, power, name=self._fresh("fpow.range")),
            ir.Constant(_DOUBLE, 0.0), name=self._fresh("fpow.finite"),
        )
        start = self.builder.block
        special_bb = self.current_function.append_basic_block(name=self._fresh("fpow.special"))
        done_bb = self.current_function.append_basic_block(name=self._fresh("fpow.done"))
        self.builder.cbranch(finite, done_bb, special_bb)
        self.builder.position_at_end(special_bb)
        special = self.builder.call(
            self.runtime["py_float_pow_double"], [lv, rv], name=self._fresh("fpow.value"))
        self._emit_post_call_err_check(None)
        special_end = self.builder.block
        self.builder.branch(done_bb)
        self.builder.position_at_end(done_bb)
        result = self.builder.phi(_DOUBLE, name=self._fresh("fpow"))
        result.add_incoming(power, start)
        result.add_incoming(special, special_end)
        return result
