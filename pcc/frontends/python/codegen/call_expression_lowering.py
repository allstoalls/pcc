"""Call expression lowering for L1CodeGen."""

from __future__ import annotations

from pcc.frontends.python.builtin_function_values import (
    BUILTIN_HELPER_PREFIX,
    BUILTIN_SOURCE_FILE,
    module_bound_names,
    star_import_modules,
)
from pcc.frontends.python.codegen.cpy_import_state import (
    live_import_global_slot,
    live_import_name_slot,
    program_may_change_imports,
)

import sys
import os
from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    RawPointerType,
    Arg,
    Assign,
    ExprStmt,
    FuncDef,
    If,
    Pass,
    Attr,
    BinOp,
    BoolLit,
    BoolType,
    Call,
    ClassType,
    DictExpr,
    DynType,
    Expr,
    FloatLit,
    FloatType,
    IntLit,
    IntType,
    Name,
    NoneLit,
    NoneType,
    Return,
    Slice,
    StrLit,
    StrType,
    Subscript,
    TupleExpr,
    UnaryOp,
    ValueArrayType,
)
from pcc.frontends.python.codegen.bootstrap_trace import bootstrap_trace_enabled
from pcc.frontends.python.codegen.raw_pointer_provenance import is_typing_cast, reject_raw_argument_returned_by_callee
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.call_object_lowering import (
    direct_call_argument_is_gate_free,
    direct_call_argument_is_managed,
    direct_call_argument_reads_stable_root,
    pin_rooted_direct_call_arguments,
)
from pcc.frontends.python.codegen.method_call_expression_lowering import _operands_can_lower_twice
from pcc.frontends.python.codegen.method_call_lowering import _method_pointer_provenance
from pcc.frontends.python.codegen.builtin_exceptions import BUILTIN_CLASS_KINDS, ITERATOR_MAKERS
from pcc.frontends.python.codegen.builtin_exceptions import (
    BUILTIN_EXC_TAG as _BUILTIN_EXC_TAG,
    builtin_call_is_rebound,
)
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.exception_lowering import emit_module_not_found
from pcc.frontends.python.codegen.import_lowering import first_missing_module
from pcc.frontends.python.codegen.local_bound_lowering import (
    load_local_bound,
    local_bound_flag,
    module_locals_are_globals,
    snapshot_local_bindings,
)
from pcc.frontends.python.codegen.name_lowering import builtin_type_value_tag
from pcc.frontends.python.codegen.namespace_class_lowering import active_namespace_root
from pcc.frontends.python.assignment_expressions import written_name
from pcc.frontends.python.codegen.return_lowering import (
    boxed_int_direct_forward_has_owner,
    boxed_int_formal_conversion_has_owner,
    boxed_int_instance_field_has_owner,
    boxed_int_native_getitem_has_owner,
    boxed_int_literal_parse_has_owner,
    boxed_int_mixed_return_uses_owner_slot,
)
from pcc.frontends.python.codegen.generator_lowering import emit_generator_may_park_call, emit_generator_may_park_sync, funcdef_has_source_yield
from pcc.frontends.python.codegen.guarded_loop_lowering import emit_guarded_i64_dot, emit_guarded_loop_counter, emit_i64_buffer_constructor

_I1 = ir.IntType(1)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
_CSTR = ir.IntType(8).as_pointer()
_CPY_BUILTIN_FALLBACK = frozenset(
    {
        "open",
        "iter",
        "next",
        "sorted",
        "super",
        "property",
        "classmethod",
        "staticmethod",
        "hasattr",
        "hash",
        "id",
        "repr",
        "ord",
        "chr",
        "vars",
        "locals",
    }
)


def _source_call_with_caller_namespaces(host, expr):
    """Supply omitted namespaces only to a statically resolved builtin.

    Run the source operand first. An optimized function receives a fresh
    PEP 667 snapshot, while module code uses its actual dictionary for
    both globals and locals. Keep the normal wrapper diagnostic when the
    caller frame cannot be represented completely.
    """
    if (not expr.args or len(expr.args) > 3
            or host._has_unpacked_operands(expr.args, expr.kwargs)
            or host._runtime_port_module or host._freestanding_module):
        return expr
    in_class_block = active_namespace_root(host) is not None
    if not in_class_block and getattr(host, "_class_namespace_context", None) is not None:
        return expr
    if (len(expr.args) == 2 and not expr.kwargs and not in_class_block
            and not isinstance(expr.args[1], NoneLit)):
        # The caller proved an unshadowed builtin. Give the two evaluated
        # arguments to a fixed signature while retaining the normal roots,
        # error edges and result publication of a call through slots.
        helper = BUILTIN_HELPER_PREFIX + expr.func.ident + "_explicit"
        if helper in host.functions and helper not in host.env and helper not in host._module_globals:
            return Call(span=expr.span, ty=expr.ty, args=expr.args,
                        func=Name(span=expr.span, ty=DynType(name="dyn"), ident=helper))
        return expr
    for argument in expr.args[1:]:
        if not isinstance(argument, NoneLit):
            return expr
    # Literal None has no side effects and asks for the same defaults as
    # omission. Invalid, duplicate and dynamically valued arguments still
    # go through the wrapper's ordinary argument binding.
    have_globals = len(expr.args) >= 2
    have_locals = len(expr.args) >= 3
    have_closure = False
    for keyword, value in expr.kwargs:
        if not isinstance(value, NoneLit):
            return expr
        if keyword == "globals" and not have_globals:
            have_globals = True
        elif keyword == "locals" and not have_locals:
            have_locals = True
        elif keyword == "closure" and expr.func.ident == "exec" and not have_closure:
            have_closure = True
        else:
            return expr
    if (host.current_func_def is not None and not in_class_block
            and snapshot_local_bindings(host) is None):
        return expr
    dynamic = DynType(name="dyn")
    operands = [expr.args[0]]
    for name in ("globals", "locals"):
        if name == "locals" and host.current_func_def is None and not in_class_block:
            break
        symbol = Name(span=expr.span, ty=dynamic, ident=name)
        operands.append(Call(span=expr.span, ty=dynamic, func=symbol, args=(), builtin_callee=True))
    return Call(span=expr.span, ty=expr.ty, func=expr.func, args=tuple(operands),
                builtin_callee=expr.builtin_callee)


def _runtime_unpack_tuple_block(host, statements, arity: int) -> int:
    """-1 unsupported/ambiguous, 0 may fall through, 1 total tuple return.

    The only admitted return producer is the existing managed tuple literal
    emitter. Restrict control-flow proof to flat statements/if arms: loops,
    finally, hidden nested scopes and all other return shapes stay manual.
    """
    for stmt in statements:
        if isinstance(stmt, Return):
            value = stmt.value
            if not isinstance(value, TupleExpr) or len(value.elems) != arity:
                return -1
            for elem in value.elems:
                if host._is_starred_unpack_expr(elem):
                    return -1
            return 1
        if isinstance(stmt, If):
            left = _runtime_unpack_tuple_block(host, stmt.body, arity)
            right = _runtime_unpack_tuple_block(host, stmt.else_body, arity)
            if left < 0 or right < 0:
                return -1
            if left == 1 and right == 1:
                return 1
        elif not isinstance(stmt, (Assign, ExprStmt, Pass)):
            return -1
    return 0


def _runtime_unpack_direct_result_is_owned(host, expr, fn, fd, result) -> bool:
    if not getattr(host, "_runtime_port_module", False):
        return False
    sinks = host._raw_runtime_unpack_sinks
    if not sinks or sinks[-1][0] is not expr:
        return False
    if (not isinstance(fn, ir.Function)
            or host._native_symbol_funcdefs.get(fn.name) is not fd
            or fd.is_async or fd.decorators
            or fd.name in host._cross_module_func_defs
            or host._func_c_abi_export_symbol(fd) is not None
            or isinstance(fd.return_ty, RawPointerType)
            or funcdef_has_source_yield(fd)
            or not isinstance(result.type, ir.PointerType)):
        return False
    return _runtime_unpack_tuple_block(host, fd.body, sinks[-1][1]) == 1


def _direct_boxed_int_returns_owned(host, fd, fn) -> bool:
    """Recognize only ordinary boxed int returns with a proven producer.

    Binary returns, unary plus and a proven mixed conditional use registered
    output slots in return_lowering. The exact negation/invert kernels and the
    builtin conversion for a string literal, string formal or dynamic formal
    returns one owner. An output annotation or the name `int` is not that proof.
    """
    ty = fd.return_ty
    if (not isinstance(ty, IntType) or ty.name != "int"
            or not isinstance(fn.function_type.return_type, ir.PointerType)
            or fd.is_async or fd.decorators or len(fd.body) != 1
            or not host._funcdef_uses_boxed_int_abi(fd, c_abi_sym=None)):
        return False
    ret = fd.body[0]
    if not isinstance(ret, Return):
        return False
    value = ret.value
    if boxed_int_mixed_return_uses_owner_slot(fd, value):
        return True
    if boxed_int_instance_field_has_owner(host, fd, fn, value):
        return True
    if boxed_int_native_getitem_has_owner(host, fd, fn, value):
        return True
    if isinstance(value, Call):
        return (boxed_int_literal_parse_has_owner(host, fd, value)
                or boxed_int_formal_conversion_has_owner(host, fd, value)
                or boxed_int_direct_forward_has_owner(host, fd, value))
    if isinstance(value, BinOp):
        if value.op not in ("+", "-") or not isinstance(value.lhs, Name):
            return False
        operands = (value.lhs, value.rhs)
    elif isinstance(value, UnaryOp):
        if value.op not in ("+", "-", "~") or not isinstance(value.operand, Name):
            return False
        operands = (value.operand,)
    else:
        return False
    types = (value.ty,) + tuple(operand.ty for operand in operands)
    for item in types:
        if not isinstance(item, IntType) or item.name != "int" or item.width != 64 or not item.signed:
            return False
    for operand in operands:
        if isinstance(operand, IntLit):
            continue
        if not isinstance(operand, Name):
            return False
        if not any(arg.name == operand.ident and arg.annotation == operand.ty for arg in fd.args):
            return False
    return True


def _ascii_decimal_digit(ch: str) -> int:
    c = ord(ch)
    if 48 <= c <= 57:
        return c - 48
    return -1


def _parse_simple_decimal_float(s: str):
    n = len(s)
    if n == 0:
        return None
    i = 0
    sign = 1.0
    if s[i] == "+":
        i += 1
    elif s[i] == "-":
        sign = -1.0
        i += 1
    if i >= n:
        return None

    value = 0.0
    saw_digit = False
    while i < n:
        d = _ascii_decimal_digit(s[i])
        if d < 0:
            break
        saw_digit = True
        value = value * 10.0 + d
        i += 1

    if i < n and s[i] == ".":
        i += 1
        place = 0.1
        while i < n:
            d = _ascii_decimal_digit(s[i])
            if d < 0:
                break
            saw_digit = True
            value = value + d * place
            place = place * 0.1
            i += 1

    if not saw_digit:
        return None

    if i < n and (s[i] == "e" or s[i] == "E"):
        i += 1
        exp_sign = 1
        if i < n and s[i] == "+":
            i += 1
        elif i < n and s[i] == "-":
            exp_sign = -1
            i += 1
        exp = 0
        saw_exp_digit = False
        while i < n:
            d = _ascii_decimal_digit(s[i])
            if d < 0:
                break
            saw_exp_digit = True
            exp = exp * 10 + d
            i += 1
        if not saw_exp_digit:
            return None
        if exp > 400:
            if exp_sign > 0:
                return sign * 1e309
            return sign * 0.0
        while exp > 0:
            if exp_sign > 0:
                value = value * 10.0
            else:
                value = value * 0.1
            exp -= 1

    if i != len(s):
        return None
    return sign * value


def _maybe_fold_str_to_float(s: str):
    stripped = s.strip()
    lowered = stripped.lower()
    if lowered in ("inf", "+inf", "infinity", "+infinity"):
        return 1e309
    if lowered in ("-inf", "-infinity"):
        return -1e309
    if lowered in ("nan", "+nan", "-nan"):
        # Invalid arithmetic can produce a negative NaN on x86.
        # Only the spelling of the literal supplies its sign.
        inf = 1e309
        nan = abs(inf - inf)
        return -nan if lowered == "-nan" else nan
    return _parse_simple_decimal_float(stripped)


def _call_name_ident(expr: object):
    if isinstance(expr, Name):
        return expr.ident
    try:
        return expr.ident
    except AttributeError:
        return None


def _call_attr_name(expr: object):
    if isinstance(expr, Attr):
        return expr.name
    try:
        return expr.name
    except AttributeError:
        return None


def _call_attr_obj(expr: object):
    if isinstance(expr, Attr):
        return expr.obj
    try:
        return expr.obj
    except AttributeError:
        return None


def _call_is_attr(expr: object) -> bool:
    return _call_attr_name(expr) is not None and _call_attr_obj(expr) is not None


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


def _direct_builtin_type_arity(name: str):
    """The positional counts a builtin value type's direct lowering takes,
    as ``(fewest, most)``, or None for a name that is no such type.

    The direct lowerings take positional operands only (dict's keywords are
    its items); every other call shape calls the type object, which parses
    CPython's full signature.
    """
    if name in ("bool", "dict", "list", "set", "tuple"):
        return (0, 1)
    if name in ("bytearray", "bytes", "complex"):
        return (0, 2)
    if name == "float":
        return (1, 1)
    if name == "int":
        return (1, 2)
    if name == "str":
        return (1, 3)
    return None


class CallExpressionLoweringMixin:
    def _expr_span_or_none(self, expr):
        try:
            return expr.span
        except AttributeError:
            return None

    def _maybe_emit_value_array_constructor(self, expr: Call) -> ir.Value | None:
        array_ty = expr.ty
        if not isinstance(array_ty, ValueArrayType):
            return None
        if not isinstance(expr.func, Subscript) or expr.kwargs:
            return None
        payload_ty = self._value_array_payload_ir_type(array_ty)
        if payload_ty is None or len(expr.args) != array_ty.length:
            return None

        payload_slot = self._alloca_in_entry(
            payload_ty,
            name=self._fresh("value.array.tmp"),
        )
        zero = ir.Constant(_I32, 0)
        for index, arg_expr in enumerate(expr.args):
            elem_value = self._maybe_emit_valueclass_constructor_payload(
                array_ty.elem,
                arg_expr,
            )
            if elem_value is None:
                raw_value = self._emit_expr(arg_expr)
                elem_value = self._coerce(raw_value, arg_expr.ty, array_ty.elem)
            elem_ptr = self.builder.gep(
                payload_slot,
                [zero, ir.Constant(_I32, index)],
                inbounds=True,
                name=self._fresh(f"value.array.elem{index}"),
            )
            self.builder.store(elem_value, elem_ptr)
        return self.builder.load(
            payload_slot,
            name=self._fresh("value.array.payload"),
        )

    def _literal_method_dispatch_result_object(self, result, result_ty) -> ir.Value:
        if isinstance(result.type, ir.VoidType):
            return self._emit_none_literal()
        if isinstance(result.type, ir.PointerType):
            return result
        return marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            result,
            result_ty,
        )

    def _maybe_emit_literal_self_method_dict_dispatch_call(
        self,
        expr: Call,
    ) -> ir.Value | None:
        """Fast path for ``d[name](...)`` where ``d`` is a literal self-method map.

        This keeps Python semantics for unknown keys by falling back to the
        original dict lookup + dynamic call. It deliberately only optimizes
        maps whose values are ``self.<method>`` so the bound receiver cannot be
        invalidated by local rebinding.
        """

        if expr.kwargs:
            return None
        if not isinstance(expr.func, Subscript):
            return None
        sub = expr.func
        if not isinstance(sub.obj, Name):
            return None
        literal_map = getattr(self, "_literal_dict_expr_bindings", {}).get(
            sub.obj.ident
        )
        if not isinstance(literal_map, DictExpr) or not literal_map.pairs:
            return None

        receiver_class = self._self_receiver_class_name()
        current_class = getattr(self, "current_class", None)
        if receiver_class is None and current_class is not None:
            receiver_class = current_class.name
        if receiver_class is None or "self" not in self.env:
            return None

        resolved = self._literal_self_method_dispatch_entries(literal_map)
        if not resolved:
            return None

        is_virtual = sub.obj.ident in self._virtual_literal_dict_expr_bindings
        key_obj = self._emit_as_object(sub.idx)
        merge_bb = self.builder.function.append_basic_block(
            name=self._fresh("method.dict.dispatch.end")
        )
        incoming: list[tuple[ir.Value, ir.Block]] = []

        for key, method_info, method_fn, method_name in resolved:
            match_bb = self.builder.function.append_basic_block(
                name=self._fresh(f"method.dict.{method_name}")
            )
            next_bb = self.builder.function.append_basic_block(
                name=self._fresh("method.dict.next")
            )
            key_lit = self._emit_str_literal(key)
            eq = self.builder.call(
                self.runtime["py_str_eq"],
                [key_obj, key_lit],
                name=self._fresh("method.dict.key.eq"),
            )
            cond = self.builder.icmp_unsigned(
                "!=",
                eq,
                ir.Constant(_I64, 0),
                name=self._fresh("method.dict.key.hit"),
            )
            self.builder.cbranch(cond, match_bb, next_bb)

            self.builder.position_at_end(match_bb)
            receiver = Name(span=self._expr_span_or_none(expr), ty=self.env["self"][2], ident="self")
            self_val = self._emit_direct_method_receiver(receiver, method_info, method_name)
            result = self._emit_direct_method_call(
                method_fn,
                self_val,
                method_info,
                method_name,
                expr.args,
                kwargs=(),
            )
            if not self.builder.block.is_terminated:
                method_def = self.class_lowering._find_method_def(
                    method_info.name,
                    method_name,
                )
                result_ty = (
                    method_def.return_ty
                    if method_def is not None
                    else DynType(name="dyn")
                )
                result_obj = self._literal_method_dispatch_result_object(
                    result,
                    result_ty,
                )
                incoming.append((result_obj, self.builder.block))
                self.builder.branch(merge_bb)

            self.builder.position_at_end(next_bb)

        if is_virtual:
            exc = self.builder.call(
                self.runtime["py_exc_new_with_value"],
                [
                    ir.Constant(_I64, _BUILTIN_EXC_TAG["KeyError"]),
                    key_obj,
                ],
                name=self._fresh("method.dict.keyerror"),
            )
            self.builder.call(self.runtime["py_raise"], [exc])
            self._gc_release(exc)
            frame_exc = self.builder.call(
                self.runtime["py_current_exception"],
                [],
                name=self._fresh("method.dict.frame.exc"),
            )
            self._emit_exception_frame(frame_exc, self._expr_span_or_none(expr))
            err_target = self._current_try_err_block()
            if err_target is None:
                err_target = self._ensure_fn_err_exit()
            self.builder.branch(err_target)
        else:
            dict_obj = self.builder.load(
                self.env[sub.obj.ident][0],
                name=self._fresh(f"{sub.obj.ident}.dispatch.dict"),
            )
            fn_val = self.builder.call(
                self.runtime["py_dict_getitem"],
                [dict_obj, key_obj],
                name=self._fresh("method.dict.fallback.fn"),
            )
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            args_tuple = self._emit_dynamic_call_args_tuple(expr.args)
            kwargs_obj = self._emit_dynamic_call_kwargs_object(
                (),
                None,
                self._expr_span_or_none(expr),
            )
            fallback_result = self.builder.call(
                self.runtime["py_obj_call"],
                [fn_val, args_tuple, kwargs_obj],
                name=self._fresh("method.dict.fallback.call"),
            )
            self._gc_release(args_tuple)
            self._gc_release(fn_val)
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            if not self.builder.block.is_terminated:
                incoming.append((fallback_result, self.builder.block))
                self.builder.branch(merge_bb)

        self.builder.position_at_end(merge_bb)
        phi = self.builder.phi(_CSTR, name=self._fresh("method.dict.dispatch.result"))
        for value, block in incoming:
            phi.add_incoming(value, block)
        self._note_owned_dynamic_call_value(phi)
        return phi

    def _emit_names_of_the_scope(self, expr):
        """``dir()``: the sorted names of ``locals()``."""
        dynamic = DynType(name="dyn")
        namespace = Call(span=expr.span, ty=dynamic, func=Name(expr.span, dynamic, "locals"),
                         args=(), builtin_callee=True)
        return self._emit_expr(Call(
            span=expr.span, ty=expr.ty, func=Name(expr.span, dynamic, "sorted"),
            args=(namespace,), builtin_callee=True,
        ))

    def _emit_class_block_namespace(self, expr):
        """``locals()`` and ``vars()`` of a class block: the namespace itself."""
        sink = self._slot_call_result_sink(expr)
        output = sink if sink is not None else self._new_slot_call_root("class.locals")
        self._slot_call_copy_source(output, active_namespace_root(self), False, expr.span)
        if sink is not None:
            self._slot_call_note_published(output)
            return self.builder.load(output, name=self._fresh("class.locals.current"))
        return self._take_slot_call_root(output)

    def _emit_locals_snapshot(self, expr, bindings):
        """Build a fresh dictionary of the currently bound locals (PEP 667)."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink if sink is not None else self._new_slot_call_root("locals.result")
        roots = (output,) if sink is None else ()
        try:
            self._try_err_block = self._slot_call_cleanup_block(roots, target)
            self._cpy_operand_cleanup_block = self._try_err_block
            result = self.builder.call(
                self.runtime["py_dict_new_presized"], [ir.Constant(_I64, len(bindings))],
                name=self._fresh("locals.dict"),
            )
            self._publish_slot_call_owned(output, result, label="locals result")
            for name, boxed in bindings:
                include = self.current_function.append_basic_block(self._fresh("locals.include"))
                resume = self.current_function.append_basic_block(self._fresh("locals.continue"))
                if local_bound_flag(self, name) is None:
                    # A lambda has its parameters and captures on entry.
                    self.builder.branch(include)
                else:
                    self.builder.cbranch(load_local_bound(self, name), include, resume)
                self.builder.position_at_end(include)
                # The same read as a source Name preserves managed identity
                # and roots a fresh box for a scalar until the dict owns it.
                local = Name(span=expr.span, ty=self.env[name][2], ident=name)
                value = self._emit_slot_call_operand(local, "locals.value")
                if boxed:
                    payload = self._new_slot_call_root("locals.cell")
                    self._try_err_block = self._slot_call_cleanup_block(roots + (value, payload), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    self._slot_call_runtime_call(
                        "py_list_getitem", (value,), result_slot=payload,
                        suffix_args=(ir.Constant(_I64, 0),), span=expr.span,
                    )
                    self._try_err_block = self._slot_call_cleanup_block(roots, target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    # An unbound cell holds NULL. Python None is a live object.
                    present = self.builder.icmp_unsigned(
                        "!=", self.builder.load(payload), ir.Constant(_CSTR, None),
                    )
                    publish = self.current_function.append_basic_block(self._fresh("locals.cell.set"))
                    done = self.current_function.append_basic_block(self._fresh("locals.cell.done"))
                    self.builder.cbranch(present, publish, done)
                    self.builder.position_at_end(publish)
                key = self._emit_str_literal(written_name(name))
                self.builder.call(self.runtime["py_dict_set"], [
                    self.builder.load(output), key, self.builder.load(payload if boxed else value),
                ])
                if boxed:
                    self.builder.branch(done)
                    self.builder.position_at_end(done)
                    self._release_slot_call_roots((value, payload))
                else:
                    self._release_slot_call_roots((value,))
                self.builder.branch(resume)
                self.builder.position_at_end(resume)
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh("locals.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_globals_builtin(self) -> ir.Value:
        module_name = self.ast_module.name or "__main__"
        module_name_ptr = self._ptr_to_cstr(
            self._cstr_global(
                module_name,
                self._fresh(".globals.module"),
            )
        )
        globals_dict = self.builder.call(
            self.runtime["py_module_attrs_dict"],
            [module_name_ptr, ir.Constant(_I64, 1)],
            name=self._fresh("globals.dict"),
        )

        for global_name, (gv, declared_ty) in self._module_globals.items():
            if live_import_global_slot(self, global_name) is not None:
                continue
            if global_name.startswith("__pcc_"):
                # The compiler's own, such as a generator expression's function.
                continue
            if getattr(self, "_cpy_module_flags", {}).get(global_name, False):
                continue
            init_flag = self._module_global_init_flags.get(global_name)
            continue_bb = None
            if init_flag is not None:
                initialized = self.builder.load(
                    init_flag,
                    name=self._fresh(f"globals.{global_name}.initialized"),
                )
                publish_bb = self.current_function.append_basic_block(
                    self._fresh(f"globals.{global_name}.publish")
                )
                continue_bb = self.current_function.append_basic_block(
                    self._fresh(f"globals.{global_name}.continue")
                )
                self.builder.cbranch(initialized, publish_bb, continue_bb)
                self.builder.position_at_end(publish_bb)
            raw = self.builder.load(gv, name=self._fresh(f"globals.{global_name}"))
            obj = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                raw,
                declared_ty,
            )
            self.builder.call(
                self.runtime["py_module_attr_set"],
                [module_name_ptr, self._attr_name_ptr(global_name), obj],
                name=self._fresh(f"globals.set.{global_name}"),
            )
            if continue_bb is not None:
                self.builder.branch(continue_bb)
                self.builder.position_at_end(continue_bb)

        # Import statements create ordinary module-namespace bindings too.
        # Native extension and compiled-sibling module objects live in the
        # shared import-object registry rather than ``_module_globals``; publish
        # each binding that actually executed, while leaving untaken
        # conditional imports absent from the namespace.
        for import_name, gv in getattr(
            self,
            "_native_extension_module_env",
            {},
        ).items():
            if live_import_global_slot(self, import_name) is not None:
                continue
            imported = self.builder.load(
                gv,
                name=self._fresh(f"globals.import.{import_name}"),
            )
            is_bound = self.builder.icmp_unsigned(
                "!=",
                imported,
                ir.Constant(imported.type, None),
                name=self._fresh(f"globals.import.{import_name}.bound"),
            )
            publish_bb = self.current_function.append_basic_block(
                self._fresh(f"globals.import.{import_name}.publish")
            )
            continue_bb = self.current_function.append_basic_block(
                self._fresh(f"globals.import.{import_name}.continue")
            )
            self.builder.cbranch(is_bound, publish_bb, continue_bb)
            self.builder.position_at_end(publish_bb)
            self.builder.call(
                self.runtime["py_module_attr_set"],
                [module_name_ptr, self._attr_name_ptr(import_name), imported],
                name=self._fresh(f"globals.set.import.{import_name}"),
            )
            self.builder.branch(continue_bb)
            self.builder.position_at_end(continue_bb)

        bound_names = None
        for class_name, info in self.class_lowering.classes.items():
            if "." in class_name:
                # The class of a base written ``module.Class``; the module
                # binds no name to it.
                continue
            if info.owning_module is not None and info.owning_module != self.ast_module.name:
                # Another module's class. Without an import of its name, the
                # module only uses it, as in ``value = module.Class()``.
                if bound_names is None:
                    bound_names = module_bound_names(self.ast_module.body)
                    for statement in self.ast_module.body:
                        if isinstance(statement, FuncDef):
                            # ``def RLock()`` next to ``_CRLock = _thread.RLock``.
                            bound_names.discard(statement.name)
                if class_name not in bound_names and not self._star_import_may_bind(class_name):
                    continue
            if class_name.startswith("__pcc_"):
                # The compiler's own (rebound_definitions).
                continue
            if live_import_global_slot(self, class_name) is not None:
                continue
            if class_name in getattr(
                self,
                "_hoisted_class_capture_params",
                {},
            ):
                continue
            cls_obj = self.builder.load(
                info.global_var,
                name=self._fresh(f"globals.cls.{class_name}"),
            )
            self.builder.call(
                self.runtime["py_module_attr_set"],
                [module_name_ptr, self._attr_name_ptr(class_name), cls_obj],
                name=self._fresh(f"globals.set.cls.{class_name}"),
            )

        # The module side table owns its dictionary and exposes it here as a
        # borrowed reference.  A Python call result is owned, so retain before
        # handing it to assignment/temporary cleanup.  Without this bridge, a
        # function-local ``namespace = globals()`` releases the side table's
        # sole reference when the local dies and leaves later module lookups
        # pointing at freed memory.
        return self._gc_retain(
            globals_dict,
            name=self._fresh("globals.result.retain"),
        )

    def _star_import_may_bind(self, name: str) -> bool:
        exports = self._native_module_exports or {}
        for module_name in star_import_modules(self.ast_module.body):
            # A relative import has no name here; a module outside the program
            # has no class.
            if not module_name or name in exports.get(module_name, {}):
                return True
        return False

    def _function_arg_ir_type_or_none(self, fn, index: int, ir_arg):
        try:
            return ir_arg.type
        except AttributeError:
            pass
        try:
            fty = fn.function_type
            args = fty.args
            if index < len(args):
                return args[index]
        except AttributeError:
            pass
        try:
            fty = fn.ftype
            args = fty.args
            if index < len(args):
                return args[index]
        except AttributeError:
            pass
        return None

    def _func_has_click_decorator(self, fd) -> bool:
        decorators = self._func_decorators(fd)
        i = 0
        while i < len(decorators):
            d = decorators[i]
            if self._decorator_is_noop_whitelist(d):
                qn = self._decorator_qualname(d) or ""
                if qn.startswith("click."):
                    return True
            i += 1
        return False

    def _materialize_class_init_call_args(self, args: tuple) -> tuple:
        out = []
        pinned = []
        cpy_owned = []
        for arg in args:
            # Evaluate in source order through the normal expression emitter.
            # The constructor's argument slots are borrows; their temporary
            # owners must survive later arguments and __init__, then be freed.
            raw = self._emit_expr_with_cpy_operand_cleanup(
                arg, tuple(cpy_owned), pinned_pcc=tuple(pinned),
                as_pcc_object=isinstance(arg.ty, IntType),
            )
            is_cpy = raw in self._cpy_values
            if is_cpy:
                if not self._cpy_value_is_owned(raw):
                    self.builder.call(self.runtime["py_cpy_incref"], [raw])
                cpy_owned.append(raw)
            else:
                provenance = _method_pointer_provenance(
                    self, raw, arg.ty, source_expr=arg,
                    newly_owned=self._owned_release_needed(raw, arg),
                )
                if provenance[1]:
                    if not provenance[3]:
                        raw = self._gc_retain(raw, name=self._fresh("ctor.arg.retain"))
                    pinned.append((raw, True))
            name = self._fresh("__pcc_ctor_arg")
            alloca = self._alloca_in_entry(
                raw.type, name=name + ".addr",
                init_null=isinstance(raw.type, ir.PointerType),
            )
            self.builder.store(raw, alloca)
            self.env[name] = (alloca, raw.type, arg.ty)
            if is_cpy:
                self._cpy_env_flags[name] = True
            out.append(Name(span=self._expr_span_or_none(arg), ty=arg.ty, ident=name))
        return tuple(out), tuple(pinned), tuple(cpy_owned)

    def _emit_class_init_call(self, class_name: str, args: tuple, kwargs: tuple = ()):
        args, pinned, cpy_owned = self._materialize_class_init_call_args(args)
        old_pcc = self._current_try_err_block()
        old_cpy = getattr(self, "_cpy_operand_cleanup_block", None)
        pcc_target = old_pcc if old_pcc is not None else self._ensure_fn_err_exit()
        cpy_target = old_cpy if old_cpy is not None else pcc_target
        pcc_cleanup = self._make_cpy_operand_cleanup_block(
            cpy_owned, (), pcc_target, "ctor.args.pcc.cleanup", pinned,
        )
        cpy_cleanup = pcc_cleanup
        if cpy_target is not pcc_target:
            cpy_cleanup = self._make_cpy_operand_cleanup_block(
                cpy_owned, (), cpy_target, "ctor.args.cpy.cleanup", pinned,
            )
        self._try_err_block = pcc_cleanup
        self._cpy_operand_cleanup_block = cpy_cleanup
        try:
            result = self.class_lowering.emit_instantiate(class_name, args, self, kwargs=kwargs)
        finally:
            self._try_err_block = old_pcc
            self._cpy_operand_cleanup_block = old_cpy
        # Releasing an argument can run a finalizer that collects. The new
        # instance has not reached its caller's rooted assignment yet.
        for value, _owned in reversed(pinned):
            self._gc_release(value)
        for value in reversed(cpy_owned):
            self.builder.call(self.runtime["py_cpy_decref"], [value])
            self._forget_owned_cpy_value(value)
        return result

    def _maybe_emit_known_dunder_class_constructor(self, expr: Call):
        func = expr.func
        if not isinstance(func, Attr):
            return None
        if func.name != "__class__":
            return None
        try:
            class_name = self._class_hint_for_expr(func.obj)
        except Exception:
            class_name = None
        receiver_is_self = isinstance(func.obj, Name) and func.obj.ident == "self"
        if class_name is None:
            if receiver_is_self:
                class_name = self._self_receiver_class_name()
        if class_name is None:
            return None
        try:
            classes = self.class_lowering.classes
        except AttributeError:
            return None
        if class_name not in classes:
            return None
        # The receiver can be an instance of a subclass, declared in any
        # module or function or made by ``type()``, and its ``__class__`` is
        # that subclass: read the class off the instance and call it. This
        # needs no libpython, which a CPython call would.
        if (self._checked_class_call_fits(expr) and self._names_class(class_name)
                and not getattr(classes[class_name], "valueclass", False)):
            return self._emit_checked_class_call(
                expr, classes[class_name],
                Name(span=func.span, ty=DynType(name="dyn"), ident=class_name),
            )
        return self._emit_callable_attribute_call(
            func.obj, "__class__", expr.args, expr.kwargs, expr.span,
        )

    def _new_and_init_need_class_call(self, expr: Call, class_info) -> bool:
        """Whether direct calls of both ``__new__`` and ``__init__`` could
        differ from the runtime's call of the class.

        They evaluate each operand twice, which a constant or a local does
        not show: a local that another function assigns is a cell by now. And
        they name the ``__init__`` of the class that is called, while
        ``__new__`` may make an instance of a derived class with its own.
        """
        if (getattr(class_info, "valueclass", False) or self._freestanding_module
                or self._runtime_port_module):
            return False
        for name in ("__new__", "__init__"):
            if (self._resolve_method_mro(class_info.name, name) is None
                    and name not in class_info.methods):
                return False
        if self.class_lowering.method_overridden_by_subclass(class_info, "__init__"):
            return True
        for operand in expr.args + tuple([value for _name, value in expr.kwargs]):
            if isinstance(operand, (IntLit, FloatLit, BoolLit, NoneLit, StrLit)):
                continue
            if not isinstance(operand, Name) or operand.ident not in self.env:
                return True
        return False

    def _checked_class_call_fits(self, expr: Call) -> bool:
        """Whether the operands of ``expr`` may be lowered in both arms."""
        return (not self._live_method_dispatch
                and not getattr(self, "_generator_ctx_stack", ())
                and _operands_can_lower_twice(
                    expr.args + tuple(value for _name, value in expr.kwargs)))

    def _emit_checked_class_call(self, expr: Call, class_info, exact_class: Expr) -> ir.Value:
        """Call the class ``expr.func`` reads, most often that of ``class_info``.

        One arm is the direct constructor call of that class, which
        ``exact_class`` names. In the other the class is a subclass, declared
        anywhere or made by ``type()``, and the runtime class call constructs.
        The class is read once; each arm lowers the operands itself.
        """
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        saved_exact = self._exact_class_call
        sinks = self._slot_call_result_sinks
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if sink is None:
            output = self._new_slot_call_root("ctor.checked.result")
            roots.append(output)
        placeholder = self._fresh(".checked.class")
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(expr.func, "ctor.checked.class", True)
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self.env[placeholder] = (receiver, _CSTR, DynType(name="dyn"))
            bound = Name(span=expr.func.span, ty=DynType(name="dyn"), ident=placeholder)
            exact = Call(span=expr.span, ty=expr.ty, func=exact_class, args=expr.args,
                         kwargs=expr.kwargs, operand_order=expr.operand_order)
            live = Call(span=expr.span, ty=expr.ty, func=bound, args=expr.args,
                        kwargs=expr.kwargs, operand_order=expr.operand_order)
            matches = self.builder.icmp_unsigned(
                "==", self.builder.load(receiver, name=self._fresh("ctor.checked.receiver")),
                self.builder.load(class_info.global_var, name=self._fresh("ctor.checked.own")),
                name=self._fresh("ctor.checked.match"),
            )
            function = self.current_function
            exact_bb = function.append_basic_block(self._fresh("ctor.checked.exact"))
            live_bb = function.append_basic_block(self._fresh("ctor.checked.live"))
            done_bb = function.append_basic_block(self._fresh("ctor.checked.done"))
            self.builder.cbranch(matches, exact_bb, live_bb)

            self.builder.position_at_end(exact_bb)
            self._exact_class_call = exact
            try:
                value = self._emit_call(exact)
            finally:
                self._exact_class_call = saved_exact
            self._publish_slot_call_owned(output, value, label="checked class call")
            self.builder.branch(done_bb)

            self.builder.position_at_end(live_bb)
            # Calls in this arm's operands do not split again: lowering both
            # of their arms would double at every level.
            self._live_method_dispatch = True
            sinks.append((live, output, False))
            try:
                self._emit_slot_call_object(live, "ctor.checked.live")
            finally:
                sinks.pop()
                self._live_method_dispatch = False
            self.builder.branch(done_bb)

            self.builder.position_at_end(done_bb)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:]) if sink is None else tuple(roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
            self.env.pop(placeholder, None)
        if sink is not None:
            return self.builder.load(output, name=self._fresh("ctor.checked.output"))
        result = self._take_slot_call_root(output)
        self._note_owned_dynamic_call_value(result)
        return result

    def _has_plain_arguments(self, expr: Call) -> bool:
        """Whether a call gives nothing but positional arguments, none starred."""
        return (not expr.kwargs and self._split_starstar_kwargs_unpack(expr.args) is None
                and not any(self._is_starred_unpack_expr(argument) for argument in expr.args))

    def _emit_range_object_call(self, expr: Call) -> ir.Value:
        """range(...) as a value: the range class called with the call's
        arguments, a lazy range object (loops over range(...) keep their
        native induction lowering and never come here). A call with one to
        three plain arguments makes the range without the class's call."""
        maker = {1: "py_range_to", 2: "py_range_between", 3: "py_range_stepping"}.get(len(expr.args))
        if maker is not None and self._has_plain_arguments(expr):
            return self._emit_owned_operand_runtime_call(expr, maker, len(expr.args))
        return self._emit_builtin_class_call(
            expr, "py_iter_adapter_type",
            (ir.Constant(_I64, BUILTIN_CLASS_KINDS["range"]),), "range",
        )

    def _emit_runtime_bound_user_call(self, expr: Call, name: str, fn, return_type=None, *, loaded_positional_method=False, method_receiver=None,
                                      operation=None) -> ir.Value:
        """Bind once from the original Call, retaining the direct return ABI.

        ``method_receiver`` is the rooted receiver of a method call that takes
        the ordinary attribute call, as one on an unannotated receiver does.
        ``operation`` is done instead of the call, where there is one.

        The callable found at run time can return any object. Where the
        native body returns a machine number, another type raises TypeError.
        """
        def emit_object(label):
            if operation is not None:
                value = self._take_slot_call_root(self._emit_slot_call_operand(operation, label))
                sink = self._slot_call_result_sink(expr)
                if sink is not None:
                    self._publish_slot_call_owned(sink, value, label="operation on self")
                return value
            if method_receiver is not None:
                return self._emit_slot_method_call(expr, label, receiver_slot=method_receiver)
            return self._emit_slot_call_object(expr, label, loaded_positional_method=loaded_positional_method)

        # An enclosing object consumer owns its output slot and deliberately
        # wants the boxed callable ABI, even when the native body is scalar.
        if self._slot_call_result_sink(expr) is not None:
            return emit_object(name + ".bound")
        ret_ty = return_type
        if ret_ty is None:
            ret_ty = fn.function_type.return_type
        scalar_ty = None
        if isinstance(ret_ty, ir.DoubleType):
            scalar_ty = FloatType(name="float")
        elif isinstance(ret_ty, ir.IntType) and ret_ty.width == 1:
            scalar_ty = BoolType(name="bool")
        elif isinstance(ret_ty, ir.IntType):
            scalar_ty = IntType(name="int")
        if scalar_ty is None:
            result = emit_object(name + ".bound")
            self._note_owned_dynamic_call_value(result)
            return result
        output = self._new_slot_call_root(name + ".bound.scalar")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block((output,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        if not hasattr(self, "_slot_call_result_sinks"):
            self._slot_call_result_sinks = []
        self._slot_call_result_sinks.append((expr, output, False))
        try:
            emit_object(name + ".bound")
            if isinstance(scalar_ty, FloatType):
                value = self._slot_call_runtime_call(
                    "py_float_to_f64_checked", (output,), span=expr.span,
                )
            elif isinstance(scalar_ty, BoolType):
                truth = self._slot_call_runtime_call("py_obj_truthy", (output,), span=expr.span)
                value = self.builder.trunc(truth, _I1, name=self._fresh(name + ".bound.bool"))
            else:
                overflow = self._alloca_in_entry(_I64, name=self._fresh(name + ".bound.overflow"))
                value = self._slot_call_runtime_call(
                    "py_int_to_i64_checked", (output,), suffix_args=(overflow,), span=expr.span,
                )
            self._release_slot_call_roots((output,))
            return value
        finally:
            self._slot_call_result_sinks.pop()
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _builtin_type_call_takes_type_object(self, expr, name: str) -> bool:
        """An unshadowed builtin value type called in a shape its direct
        lowering does not take -- ``str(*args)``, ``int(s, base=2)``,
        ``str()``, ``float(1, 2)``: the type object parses the arguments,
        as CPython's type call does."""
        arity = _direct_builtin_type_arity(name)
        if arity is None:
            return False
        if name in self.env or name in self._module_globals or name in self.functions:
            return False
        if name in getattr(getattr(self, "class_lowering", None), "classes", {}):
            return False
        if self._has_unpacked_operands(expr.args, expr.kwargs):
            return True
        if expr.kwargs and name != "dict":
            return True
        return not (arity[0] <= len(expr.args) <= arity[1])

    def _positional_dunder_import(self, expr: Call) -> Call:
        """``__import__`` with its keywords in their positions, without the
        trailing arguments that only repeat the defaults."""
        parameters = ("name", "globals", "locals", "fromlist", "level")
        values = {parameters[index]: argument for index, argument in enumerate(expr.args[:5])}
        given = len(expr.args)
        last = given - 1
        for keyword, argument in expr.kwargs:
            position = parameters.index(keyword) if keyword in parameters else -1
            simple = isinstance(argument, (IntLit, StrLit, NoneLit, Name))
            if position < given or (position < last and not simple):
                raise NotImplementedError("Layer 1 builtin __import__() keywords must follow the parameter order")
            last = max(last, position)
            values[keyword] = argument
        none = NoneLit(span=expr.span, ty=NoneType(name="None"))
        level = values.get("level")
        if isinstance(level, IntLit) and level.value == 0:
            del values["level"]
        count = 0
        for position, parameter in enumerate(parameters):
            if parameter in values and not isinstance(values[parameter], NoneLit):
                count = position + 1
        positional = tuple(values.get(parameter, none) for parameter in parameters[:count])
        return Call(span=expr.span, ty=expr.ty, func=expr.func, args=positional, kwargs=())

    def _dead_dunder_import_value(self):
        """The value of ``__import__("name")`` after its unconditional raise.

        The code that follows is unreachable, but it is still lowered: a
        method call on the result (``__import__("pkg_resources").f()``,
        protobuf's google/__init__.py) publishes it into a call operand
        slot, which accepts only owned or never-collected values.  NULL is
        never a collected object."""
        value = ir.Constant(_CSTR, None)
        self._note_never_gc_object(value)
        return value

    def _emit_builtin_class_call(self, expr: Call, type_runtime, type_args, label):
        """Call a builtin class the runtime owns (slice, range, map, ...)
        with the call's arguments: the class checks them as CPython's
        constructor does, after they are evaluated. The NEW result goes into
        the consumer's operand root, or into a root of its own that the
        caller takes, before any cleanup runs."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = ()
        if output is None:
            output = self._new_slot_call_root(f"{label}.value")
            roots = (output,)
        try:
            self._try_err_block = self._slot_call_cleanup_block(roots, target)
            self._cpy_operand_cleanup_block = self._try_err_block
            cls = self.builder.call(
                self.runtime[type_runtime], list(type_args), name=self._fresh(f"{label}.type"),
            )
            kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
            arg_exprs = expr.args
            kwargs_expr = None
            if kwdict_unpack is not None:
                arg_exprs, kwargs_expr = kwdict_unpack
            args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
            kwargs_obj = self._emit_dynamic_call_kwargs_object(
                expr.kwargs, kwargs_expr, self._expr_span_or_none(expr),
            )
            result = self.builder.call(
                self.runtime["py_obj_call"],
                [cls, args_tuple, kwargs_obj],
                name=self._fresh(f"{label}.obj.call"),
            )
            self._publish_slot_call_owned(output, result, label=f"{label} call")
            self._gc_release(args_tuple)
            if expr.kwargs or kwargs_expr is not None:
                self._gc_release(kwargs_obj)
            self._gc_release(cls)
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(sink, name=self._fresh(f"{label}.call.current"))
        return self._take_slot_call_root(output)

    def _emit_typing_cast(self, expr: Call) -> ir.Value:
        hint, source = expr.args
        # A literal cannot run user code. PCC's ABI type markers have no
        # runtime object. Every other hint is an ordinary Python operand,
        # including a name whose lookup can raise. Hold it until the
        # result has its own reference, even when the value raises.
        hint_owner = None
        if not isinstance(hint, StrLit) and not (
            isinstance(hint, Name) and hint.ident not in self.env
            and self._module_import_origins.get(hint.ident) in (("pcc.extern", "c_ptr"), ("pcc", "i64"))
            and self.class_lowering.module_binding_counts().get(hint.ident) == 1
        ):
            hint_owner = self._emit_slot_call_operand(hint, "cast.hint", borrow_stable=True)
        if hint_owner is None:
            value = self._emit_expr(source)
        else:
            previous = self._current_try_err_block()
            saved_cpy = self._cpy_operand_cleanup_block
            target = previous if previous is not None else self._ensure_fn_err_exit()
            try:
                self._try_err_block = self._slot_call_cleanup_block((hint_owner,), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                value = self._emit_expr(source)
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        if not getattr(self, "_freestanding_module", False):
            # cast preserves the value, but its object result still needs
            # the usual call-result owner. A borrowed alias cannot be
            # transferred to a second owned local without retaining it.
            # Type inference may leave cast(Class, dynamic_value) as Dyn.
            # Its known class target still establishes an object domain;
            # raw-scaffold Dyn alone must not erase this projection.
            # Provenance below continues to reject explicit unsafe and
            # CPython pointers, regardless of the target class hint.
            projected_ty = expr.ty
            if isinstance(projected_ty, DynType):
                class_hint = self._class_object_hint_for_expr(expr.args[0])
                if class_hint is not None:
                    projected_ty = ClassType(
                        name=class_hint, module=self.ast_module.name or "",
                    )
            provenance = _method_pointer_provenance(
                self, value, projected_ty, source_expr=source,
                newly_owned=self._owned_release_needed(value, source),
            )
            if provenance[1]:
                if not provenance[3]:
                    value = self._gc_retain(value, name=self._fresh("cast.retain"))
                self._note_owned_object_value(value)
        if hint_owner is not None:
            self._release_slot_call_roots((hint_owner,))
        return value

    def _emit_call(self, expr: Call) -> ir.Value:
        if expr.is_set_literal:
            # The synthetic callee is syntax, never a lookup of a user name.
            result = self._maybe_emit_set_builtin(expr)
            if result is not None:
                return result
            raise L1CodegenError("invalid set literal representation")
        if bootstrap_trace_enabled(self.module.name):
            import os
            import sys

            if os.environ.get("PCC_DEBUG_BOOTSTRAP_TRACE"):
                try:
                    func_type = type(expr.func).__name__
                except AttributeError:
                    func_type = ""
                try:
                    raw_ident = expr.func.ident
                except AttributeError:
                    raw_ident = "<missing>"
                try:
                    raw_name = expr.func.name
                except AttributeError:
                    raw_name = "<missing>"
                sys.stderr.write(
                    "debug: py_lift_call func_type="
                    + str(func_type)
                    + " ident="
                    + str(raw_ident)
                    + " name="
                    + str(raw_name)
                    + "\n"
                )
        value_array = self._maybe_emit_value_array_constructor(expr)
        if value_array is not None:
            return value_array
        i64_buffer = emit_i64_buffer_constructor(self, expr)
        if i64_buffer is not None:
            return i64_buffer
        func_expr = expr.func
        if builtin_call_is_rebound(self, expr):
            # A binding of the builtin's name is called, never the builtin's
            # own lowering: ``list = f`` then ``list(x)`` calls f, as does
            # ``def len(x)`` or a parameter named ``len``. A module binding
            # calls the builtin only while it is unbound (Language Reference
            # 4.2.2).
            return self._emit_runtime_bound_user_call(
                expr, func_expr.ident, None, self._storage_ir_type(expr.ty),
            )
        func_name = _call_name_ident(func_expr)
        func_attr_name = _call_attr_name(func_expr)
        func_attr_obj = _call_attr_obj(func_expr)
        if (func_attr_name == "fileno" and not expr.args and not expr.kwargs
                and expr.span.file == BUILTIN_SOURCE_FILE
                and self.current_func_def is not None
                and self.current_func_def.name == "__pcc_builtin_input_fd"):
            # Resolve the attribute normally, once. Only input's private
            # terminal check can discard an unsupported descriptor.
            return self._emit_owned_operand_runtime_call(
                expr, "py_input_fileno", 1, operand_exprs=(func_expr,),
            )
        pcc_intrinsic = self._native_builtin_value_kind_for_expr(func_expr)
        if pcc_intrinsic in ("os.fdopen", "os.open", "os.close", "os.mkdir", "os.pwrite", "os.ftruncate"):
            return self._emit_slot_call_object(expr, pcc_intrinsic)
        if pcc_intrinsic == "pcc.guarded_i64_dot":
            return emit_guarded_i64_dot(self, expr)
        if pcc_intrinsic == "pcc.guarded_loop_counter":
            return emit_guarded_loop_counter(self, expr)
        if is_typing_cast(self, expr):
            return self._emit_typing_cast(expr)

        native_sys_exit_call = self._emit_native_sys_exit_call(expr)
        if native_sys_exit_call is not None:
            return native_sys_exit_call
        native_replace_call = self._emit_native_dataclasses_replace_call(expr)
        if native_replace_call is not None:
            return native_replace_call
        if func_attr_name == "__class__":
            dunder_class_ctor = self._maybe_emit_known_dunder_class_constructor(expr)
            if dunder_class_ctor is not None:
                return dunder_class_ctor
        if (
            func_attr_name in ("__setattr__", "__delattr__")
            and _call_name_ident(func_attr_obj) in ("object", "type")
            and _call_name_ident(func_attr_obj) not in self.env
            and len(expr.args) == (3 if func_attr_name == "__setattr__" else 2)
            and not expr.kwargs
        ):
            # ``object.__setattr__`` is the standard frozen-dataclass escape
            # used during ``__post_init__``.  It has the same three-operand
            # object/name/value ABI as builtin ``setattr`` for pcc-native
            # instances, but asks no ``__setattr__`` of the receiver's class;
            # lowering it before generic attribute-call dispatch avoids
            # importing CPython's builtin ``object`` in no-libpython
            # closures.  A user binding named ``object`` remains dynamic.
            # ``type.__setattr__`` is the same escape from a metaclass hook.
            owner = "py_obj_generic" if _call_name_ident(func_attr_obj) == "object" else "py_type_generic"
            if func_attr_name == "__setattr__":
                return self._emit_setattr_builtin(expr, owner + "_setattr")
            return self._emit_delattr_builtin(expr, owner + "_delattr")
        if _call_is_attr(func_expr):
            return self._emit_method_call(expr)
        if func_name is None:
            literal_dispatch = self._maybe_emit_literal_self_method_dict_dispatch_call(
                expr
            )
            if literal_dispatch is not None:
                return literal_dispatch
            current_function = self.current_function
            if (
                not getattr(self, "_freestanding_module", False)
                and not getattr(self, "_runtime_port_module", False)
                and not self._expr_looks_cpython(func_expr)
                and not self._expr_returns_unsafe_raw_pointer(func_expr)
                and not self._is_valueclass_payload_type(func_expr.ty)
                and (current_function is None or (
                    current_function.name not in self._manual_pointer_abi_functions
                    and current_function.name not in self._c_abi_export_symbols
                ))
            ):
                # A computed native callable has the same input/result ABI as
                # a named binding. Retain its owner before arguments execute,
                # and let the runtime publish directly into the caller's sink.
                return self._emit_slot_call_object(expr, "expr.obj.call")
            fn_val = self._emit_expr(func_expr)
            if fn_val in self._cpy_values:
                if expr.kwargs:
                    return self._finish_cpy_call_kw(
                        fn_val,
                        "expr",
                        expr.args,
                        expr.kwargs,
                        expr.operand_order,
                    )
                return self._emit_cpy_func_call(fn_val, "expr", expr.args)
            kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
            arg_exprs = expr.args
            kwargs_expr = None
            if kwdict_unpack is not None:
                arg_exprs, kwargs_expr = kwdict_unpack
            args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
            kwargs_obj = self._emit_dynamic_call_kwargs_object(
                expr.kwargs,
                kwargs_expr,
                self._expr_span_or_none(expr),
            )
            result = self.builder.call(
                self.runtime["py_obj_call"],
                [fn_val, args_tuple, kwargs_obj],
                name=self._fresh("obj.call"),
            )
            self._note_owned_dynamic_call_value(result)
            sink = self._slot_call_result_sink(expr)
            if sink is not None:
                # A waiting slot-call root takes the NEW result before the
                # argument and callee releases (finalizers may run) and the
                # error check. NULL on error is an empty root, as before.
                self._publish_slot_call_owned(sink, result, label="dynamic call")
            self._gc_release(args_tuple)
            if expr.kwargs:
                self._gc_release(kwargs_obj)
            # ``functions[0]()`` / ``make()()`` call a temporary callable: the
            # subscript or call returned a new reference that nothing else
            # owns.  Dropping it leaked the function object and, through its
            # defaults and closure cells, everything it captured.
            self._gc_release_if_owned(fn_val, func_expr)
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            return result
        name = func_name
        # A raw-pointer provider function is called natively below; its
        # import binding has no callable form that could take the operands.
        raw_pointer_import = (
            not expr.builtin_callee
            and name not in self.env
            and live_import_name_slot(self, name) is not None
            and self._import_call_uses_raw_pointer_abi(name)
        )
        if (not expr.builtin_callee and live_import_name_slot(self, name) is not None
                and not raw_pointer_import):
            own = self._emit_imported_threading_call(expr, name)
            if own is not None:
                return own
            parked = self._emit_may_park_import_call(expr, name)
            if parked is not None:
                return parked
            direct = self._emit_slot_call_static_import(expr, name)
            if direct is not None:
                return direct
            return self._emit_slot_call_object(expr, name + ".obj.call")
        if self._builtin_call_takes_wrapper(expr, name):
            if (name in ("min", "max") and self._can_call_unpacked(expr.args, expr.kwargs)
                    and not expr.kwargs and not self._has_starstar_unpack(expr.args, ())):
                return self._emit_min_max_unpacked(expr, name)
            if name == "eval" or name == "exec":
                call = _source_call_with_caller_namespaces(self, expr)
                if call is not expr:
                    return self._emit_slot_call_object(
                        call, name + ".builtin.call", result_slot=self._slot_call_result_sink(expr),
                    )
            return self._emit_slot_call_object(expr, name + ".builtin.call")
        if self._builtin_type_call_takes_type_object(expr, name):
            return self._emit_slot_call_object(expr, name + ".type.call")
        if (self._funcdef_is_continuation_factory(self.current_func_def)
                and name in self._vthread_may_park_func_names):
            raise L1CodegenError("factory methods must defer parking calls with continuation()")
        # A closed-world ``may_park`` callee has a generator ABI even though
        # source code uses an ordinary blocking-looking call.  While lowering
        # its affected caller, transparently drive/delegate that child state
        # machine so the expression resumes with the callee's actual return
        # value instead of exposing a generator object to user code.
        if (
            len(getattr(self, "_generator_ctx_stack", ())) > 0
            and name in getattr(self, "_vthread_may_park_func_names", set())
        ):
            delegated = emit_generator_may_park_call(self, expr, name)
            if delegated is not None:
                return delegated
        unsafe_intrinsic = self._unsafe_intrinsic_for_name(name)
        if unsafe_intrinsic is not None:
            value = self._emit_unsafe_intrinsic_call(unsafe_intrinsic, expr)
            # Pointer-producing intrinsics are typed ``int`` outside
            # runtime-port mode (raw address as integer); project the IR
            # pointer to i64 so the value matches its static type.
            if (
                isinstance(getattr(expr, "ty", None), IntType)
                and isinstance(getattr(value, "type", None), ir.PointerType)
            ):
                value = self.builder.ptrtoint(
                    value, _I64, name=self._fresh("unsafe.addr.int")
                )
            return value
        if name in _BUILTIN_EXC_TAG and name not in self.env:
            return self._build_exception_value(expr)
        if name == "__await__":
            return self._emit_await_expr(expr)
        if name in ("__async_iter__", "__async_next__"):
            return self._emit_owned_unary_runtime_call(
                expr, "py_obj_async_iter" if name == "__async_iter__" else "py_obj_async_next")
        # Comprehension sentinels emitted by the parser. Lowered to an
        # explicit loop that appends into a runtime list/dict/set.
        if name in ("__listcomp__", "_list_comp", "_gen_comp", "__genexpr__"):
            # Generator expressions eagerly materialise to a list —
            # pcc doesn't support lazy generators yet; the common use
            # sites (``sum(x for x in xs)``, ``"".join(s for …)``)
            # iterate the result once so a list works identically.
            return self._emit_comprehension(expr, "list")
        if name in ("__setcomp__", "_set_comp"):
            return self._emit_comprehension(expr, "set")
        if name in ("__dictcomp__", "_dict_comp"):
            return self._emit_comprehension(expr, "dict")
        # print() has a bespoke kwarg parser (sep=, end=) handled inline.
        if name == "print":
            self._emit_print_call(expr)
            # A lambda's body has no inferred types: its value is the object.
            return ir.Constant(_I1, 0) if isinstance(expr.ty, NoneType) else self._emit_none_literal()
        # A consumer's result slot belongs to the call as it was written.
        written = expr
        if name == "__import__" and expr.kwargs:
            expr = self._positional_dunder_import(expr)
        if name == "__import__" and len(expr.args) == 1 and not expr.kwargs:
            asks_program = (isinstance(expr.args[0], StrLit)
                            and self._import_resolves_at_run_time(expr.args[0].value.split("\x00", 1)[0]))
            imported = self._native_literal_dunder_import_module(expr)
            if imported is not None and not (
                    asks_program and imported in getattr(self, "_sibling_module_inits", ())):
                return self._emit_native_module_placeholder(imported)
            # A compiled module imports at run time (the general form below).
            if isinstance(expr.args[0], StrLit) and not asks_program and not self._dunder_import_runs_compiled_module(
                expr.args[0].value
            ):
                if expr.args[0].value == "":
                    self._emit_builtin_exception_and_branch(
                        "ValueError",
                        "Empty module name",
                        self._expr_span_or_none(expr),
                    )
                    return self._dead_dunder_import_value()
                if "\x00" in expr.args[0].value:
                    self._emit_builtin_exception_and_branch(
                        "ValueError",
                        "module name contains a null character",
                        self._expr_span_or_none(expr),
                    )
                    return self._dead_dunder_import_value()
                emit_module_not_found(self, first_missing_module(self, expr.args[0].value),
                                      self._expr_span_or_none(expr))
                return self._dead_dunder_import_value()
        if name == "__import__" and not expr.kwargs and 1 <= len(expr.args) <= 5:
            # Its globals tell a relative import its package, and a program with
            # the module builtins may have replaced the function.
            level = expr.args[4] if len(expr.args) == 5 else None
            whole = (program_may_change_imports(self)
                     or level is not None and not (isinstance(level, IntLit) and level.value == 0))
            sink = self._slot_call_result_sink(written)
            output = sink if sink is not None else self._new_slot_call_root("builtin.import.result")
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            roots = [] if sink is not None else [output]
            arguments = []
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                for argument in expr.args:
                    slot = self._emit_slot_call_operand(argument, "builtin.import.argument")
                    arguments.append(slot)
                    roots.append(slot)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                fromlist = None
                if len(arguments) >= 4:
                    fromlist = arguments[3]
                elif not whole:
                    fromlist = self._emit_slot_call_operand(
                        NoneLit(span=expr.span, ty=NoneType(name="None")), "builtin.import.fromlist",
                    )
                    roots.append(fromlist)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                if whole:
                    self._slot_call_runtime_call(
                        "py_builtin_import_call", tuple(arguments), result_slot=output, span=expr.span,
                        suffix_args=(ir.Constant(_CSTR, None),) * (5 - len(arguments)),
                    )
                else:
                    self._slot_call_runtime_call(
                        "py_builtin_import", (arguments[0], fromlist), result_slot=output, span=expr.span,
                    )
                self._release_slot_call_roots(tuple(roots[1:] if sink is None else roots))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            if sink is not None:
                return self.builder.load(output, name=self._fresh("builtin.import.current"))
            return self._take_slot_call_root(output)
        if name == "open":
            native_open = self._emit_native_open_call(expr)
            if native_open is not None:
                return native_open
        native_fileinput = self._emit_native_fileinput_call(expr)
        if native_fileinput is not None:
            return native_fileinput
        if (name == "super" and len(expr.args) <= 2 and not expr.kwargs
                and not self._has_unpacked_operands(expr.args, expr.kwargs)):
            return self._emit_super_object(expr)
        if name == "slice":
            if (expr.kwargs or len(expr.args) < 1 or len(expr.args) > 3
                    or self._has_starred_unpack(expr.args)):
                # Through the class value: its call checks the arguments as
                # CPython's slice_new does, after they are evaluated.
                return self._emit_builtin_class_call(expr, "py_slice_type", (), "slice")
            # Owned bounds and the NEW slice published before cleanup, as a
            # subscript's slice key: ``f(slice(0, 10, 0))``.
            none = NoneLit(span=expr.span, ty=NoneType(name="None"))
            if len(expr.args) == 1:
                bounds = (none, expr.args[0], none)
            else:
                bounds = (expr.args[0], expr.args[1], expr.args[2] if len(expr.args) == 3 else none)
            return self._emit_owned_operand_runtime_call(expr, "py_slice_new", 3, operand_exprs=bounds)
        # Builtins below don't support kwargs — reject early.
        if expr.kwargs and name in ("len", "str", "isinstance"):
            raise NotImplementedError(
                f"Layer 1 builtin {name}() does not accept keyword args"
            )
        if name in ("range", "xrange"):
            return self._emit_range_object_call(expr)
        if name in ("_walrus", "__walrus__"):
            return self._emit_walrus(expr)
        if name == "__pcc_kwargs_merge__":
            return self._emit_kwargs_merge(expr)
        if name == "__pcc_fstring_concat" and expr.builtin_callee:
            return self._emit_fstring_concat(expr)
        if expr.builtin_callee and name == "__pcc_dataclass_repr__":
            return self._emit_owned_operand_runtime_call(expr, "py_dataclass_repr", 2)
        if expr.builtin_callee and name.startswith("__pcc_match_"):
            return self._emit_match_call(expr, name)
        if name == "__pcc_format_spec":
            result = self._emit_format_spec_builtin(expr)
            if result is not None:
                return result
        builtin_value = self._native_builtin_value_for_name(name)
        if builtin_value == "builtins.int" and 1 <= len(expr.args) <= 2:
            result = self._maybe_emit_int_builtin(expr)
            if result is not None:
                return result
        if builtin_value in (
            "math.floor",
            "math.ceil",
            "math.copysign",
            "math.sqrt",
            "math.pow",
            "math.trunc",
            "math.gcd",
            "math.factorial",
            "math.isqrt",
        ):
            result = self._emit_native_math_value_call(
                builtin_value,
                expr.args,
                expr.kwargs,
            )
            if result is not None:
                return result
        if builtin_value is not None:
            result = self._emit_native_builtin_value_call(
                builtin_value,
                expr.args,
                expr.kwargs,
                expr,
            )
            if result is not None:
                return result
        if builtin_value is not None and builtin_value.startswith("gc."):
            result = self._emit_native_gc_value_call(
                builtin_value,
                expr.args,
                expr.kwargs,
            )
            if result is not None:
                return result
        if builtin_value is not None and builtin_value.startswith("weakref."):
            result = self._emit_native_weakref_value_call(
                builtin_value,
                expr.args,
                expr.kwargs,
            )
            if result is not None:
                return result
        if builtin_value in ("asyncio.run", "asyncio.sleep"):
            result = self._emit_native_asyncio_value_call(
                builtin_value,
                expr.args,
                expr.kwargs,
            )
            if result is not None:
                return result
        if builtin_value is not None and builtin_value.startswith("threading."):
            result = self._emit_native_threading_value_call(
                builtin_value,
                expr.args,
                expr.kwargs,
            )
            if result is not None:
                return result
        if builtin_value is not None and builtin_value.startswith(
            "pcc.virtual_thread."
        ):
            result = self._emit_native_virtual_thread_value_call(
                builtin_value,
                expr.args,
                expr.kwargs,
                expr,
            )
            if result is not None:
                return result
        if name == "len":
            return self._emit_len_call(expr)
        if name == "str":
            return self._emit_str_builtin(expr)
        if name in ("bytes", "bytearray", "memoryview"):
            result = self._emit_bytes_family_builtin(expr, name)
            if result is not None:
                return result
        if name == "object" and not expr.args and not expr.kwargs:
            return self._emit_owned_object_constructor(expr)
        if name == "dict":
            # ``dict(os.environ)`` first: os.environ is a codegen special
            # form with no object behind it, so the generic dict() path
            # cannot read it and the call fell through to CPython -- which
            # stubbed every enclosing function under no-libpython.
            environ_dict = self._maybe_emit_native_os_environ_dict(expr)
            if environ_dict is not None:
                return environ_dict
            return self._emit_dict_builtin(expr)
        if name == "list" and not expr.args and not expr.kwargs:
            return self._maybe_emit_list_builtin(expr)
        if name == "set" and not expr.args and not expr.kwargs:
            return self._emit_owned_set_constructor(expr)
        if name == "tuple" and not expr.args and not expr.kwargs:
            return self._maybe_emit_tuple_builtin(expr)
        if name in BUILTIN_CLASS_KINDS:
            # map, filter, zip, enumerate and reversed make lazy iterators:
            # the runtime class checks the arguments as CPython does. The
            # usual arguments make the iterator without the class's call.
            maker = ITERATOR_MAKERS.get((name, len(expr.args)))
            if maker is not None and self._has_plain_arguments(expr):
                return self._emit_owned_operand_runtime_call(expr, maker, len(expr.args))
            return self._emit_builtin_class_call(
                expr, "py_iter_adapter_type",
                (ir.Constant(_I64, BUILTIN_CLASS_KINDS[name]),), name,
            )
        if name == "isinstance":
            return self._emit_isinstance_call(expr)
        # Dataclass expansion carries its factory semantics explicitly. A
        # remaining ordinary field(...) call resolves the owned provider and
        # produces its FieldSpec object, including in a function default.
        # A classmethod's receiver is a runtime class, possibly a subclass of
        # the lexical owner. No export table shows that there is none: a
        # function or ``type()`` can make one. Its callable binder constructs,
        # except in the arm that found the receiver to be the owner.
        classmethod_receiver = (
            name == "cls"
            and "cls" in self.env
            and self.current_class is not None
            and self.current_method_kind == "classmethod"
        )
        classmethod_constructor = classmethod_receiver and self._exact_class_call is not expr
        if name in ("min", "max") and not expr.kwargs and len(expr.args) == 2:
            return self._emit_min_max_builtin(expr, name)
        if name in ("min", "max") and not expr.kwargs and len(expr.args) >= 3:
            result = self._emit_min_max_variadic(expr, name)
            if result is not None:
                return result
        if name in ("min", "max") and len(expr.args) == 1:
            # Keyword calls (key=, default=) already took the Python wrapper.
            result = self._maybe_emit_min_max_iter(expr, name)
            if result is not None:
                return result
        if name == "pow" and not expr.kwargs and len(expr.args) == 2:
            base_ty = expr.args[0].ty
            exponent_ty = expr.args[1].ty
            # A non-numeric operand (a class with __pow__/__rpow__, complex)
            # types the call dyn; the runtime protocol decides by actual tag.
            dynamic = (isinstance(expr.ty, DynType) or isinstance(base_ty, DynType)
                       or isinstance(exponent_ty, DynType))
            if (not dynamic and not isinstance(expr.ty, FloatType)
                    and (self._int_expr_needs_exact_object_boundary(expr.args[0])
                         or self._int_expr_needs_exact_object_boundary(expr.args[1]))):
                # The ``**`` operator evaluates such operands as objects.
                return self._emit_exact_int_operand_object(BinOp(
                    span=expr.span, ty=expr.ty, op="**", lhs=expr.args[0], rhs=expr.args[1],
                ))
            lhs = self._emit_expr(expr.args[0])
            rhs = self._emit_expr(expr.args[1])
            if dynamic:
                # A dyn argument can hold a float, complex or user object:
                # the runtime power protocol decides by actual tag.
                return self._emit_dyn_tagged_int_object_binop(
                    "**", lhs, base_ty, rhs, exponent_ty,
                )
            if isinstance(expr.ty, FloatType):
                # ``pow(2, 0.5)``: a float result needs both operands as
                # doubles. _emit_binop_float expects doubles, so coerce here
                # (the ``**`` operator path does the same via _to_double); a raw
                # boxed-int operand otherwise emits invalid 'ptr' vs 'double' IR.
                lf = self._to_double(lhs, expr.args[0].ty)
                rf = self._to_double(rhs, expr.args[1].ty)
                return self._emit_binop_float("**", lf, rf)
            # Route through the same object path the ``**`` operator uses
            # (py_int_pow, result kept as an object) rather than _emit_binop_int,
            # which force-unboxes to i64. A NEGATIVE integer exponent makes
            # py_int_pow return a float (pow(2, -2) == 0.25); the i64 unbox
            # truncated that to 0. Non-negative exponents still yield an int.
            return self._emit_runtime_int_binop_value(
                "**",
                lhs,
                expr.args[0].ty,
                rhs,
                expr.args[1].ty,
            )
        if name == "pow" and not expr.kwargs and len(expr.args) == 3:
            # pow(b, e, mod): CPython's ternary nb_power protocol in one owned
            # runtime call. A None modulus is b ** e; three ints reduce every
            # step (b ** e is never materialised) and a negative exponent
            # takes the modular inverse; float/complex refuse a modulus and a
            # Python class's __pow__/__rpow__ receive it. The NEW result
            # object stays exact: an int result is bounded by its modulus.
            return self._emit_owned_operand_runtime_call(expr, "py_obj_ternary_pow", 3)
        if name == "divmod" and not expr.kwargs and len(expr.args) == 2:
            # One protocol call preserves __divmod__'s arbitrary result and
            # identity; both operands stay owned across the callback.
            return self._emit_owned_operand_runtime_call(expr, "py_obj_divmod", 2)
        if name == "abs" and len(expr.args) == 1:
            return self._emit_abs_builtin(expr)
        if (name in ("bin", "hex", "oct") and len(expr.args) == 1 and not expr.kwargs
                and not self._iterator_builtin_is_shadowed(name)):
            if not self._expr_looks_cpython(expr.args[0]):
                # These runtime producers return NEW strings. Publish before
                # checking errors or releasing the rooted argument, just as
                # repr/ascii do, including a caller-supplied result slot.
                return self._emit_owned_text_conversion(expr, "py_builtin_" + name)
            # bin()/hex()/oct() -> base-prefixed string via the runtime; the
            # arg is boxed so int (tagged/heap) and bool all route natively.
            arg_obj = self._emit_as_object(expr.args[0])
            result = self.builder.call(
                self.runtime["py_builtin_" + name],
                [arg_obj],
                name=self._fresh(name),
            )
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            return result
        if name == "callable" and len(expr.args) == 1 and not expr.kwargs:
            # callable(x) -> py_True/py_False. The arg is boxed so any type
            # (tagged int, function, class, instance) routes natively; the
            # runtime classifies callability the same way py_obj_call
            # dispatches. Never raises, so no post-call err check is needed.
            # A bare user-function argument (``callable(f)``) must lower to
            # the NATIVE py_func value (tag PY_TYPE_FUNC), not the
            # ``py_cpy_wrap_pcc_*`` PyCFunction wrap — the cpy wrap drags
            # libpython back in and strict --python-libpython=off rejects
            # the whole compile ("generated IR still calls py_cpy_*").
            # The argument is an owned operand released after the call
            # (``callable(C())`` frees its temporary); the answer goes to the
            # caller's result slot, as a lambda's result needs.
            old_prefer_native = self._prefer_native_callable_values
            self._prefer_native_callable_values = True
            try:
                answer = self._emit_owned_operand_runtime_call(expr, "py_builtin_callable", 1)
            finally:
                self._prefer_native_callable_values = old_prefer_native
            # py_builtin_callable answers py_bool_from_bit's immortal
            # singletons: no release of the answer does anything.
            self._note_never_gc_object(answer)
            return answer
        if name in ("any", "all") and len(expr.args) == 1:
            result = self._maybe_emit_any_all_literal(expr, name)
            if result is not None:
                return result
        if name == "sum" and not expr.kwargs and 1 <= len(expr.args) <= 2:
            # CPython's builtin_sum_impl in the runtime: one pass over the
            # iterator through the exact-int, exact-float (compensated) and
            # exact-complex runs and the generic + loop. The NEW result is
            # whatever those produce, so it is an object of any type.
            if len(expr.args) == 1:
                return self._emit_owned_operand_runtime_call(expr, "py_builtin_sum1", 1)
            return self._emit_owned_operand_runtime_call(expr, "py_builtin_sum", 2)
        if (name == "dir" and not expr.args and not expr.kwargs
                and (expr.builtin_callee or not self._iterator_builtin_is_shadowed(name))):
            return self._emit_names_of_the_scope(expr)
        if (name in ("locals", "vars") and not expr.args and not expr.kwargs
                and active_namespace_root(self) is not None
                and (expr.builtin_callee or not self._iterator_builtin_is_shadowed(name))):
            return self._emit_class_block_namespace(expr)
        if (name in ("locals", "vars") and not expr.args and not expr.kwargs
                and not module_locals_are_globals(self)):
            if not expr.builtin_callee and self._iterator_builtin_is_shadowed(name):
                return self._emit_runtime_bound_user_call(
                    expr, name, None, self._storage_ir_type(expr.ty),
                )
            bindings = snapshot_local_bindings(self)
            if bindings is not None:
                return self._emit_locals_snapshot(expr, bindings)
        if ((name == "globals" or (name in ("locals", "vars") and module_locals_are_globals(self)))
                and not expr.args and not expr.kwargs
                and (expr.builtin_callee or (not self._iterator_builtin_is_shadowed(name)
                                             and name not in self._native_builtin_value_aliases))):
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            sink = self._slot_call_result_sink(expr)
            output = sink if sink is not None else self._new_slot_call_root("globals.result")
            roots = (output,) if sink is None else ()
            try:
                self._try_err_block = self._slot_call_cleanup_block(roots, target)
                self._cpy_operand_cleanup_block = self._try_err_block
                # The namespace cache pins its borrowed dictionary. The last
                # producer below retains one independent Python-call owner.
                # Publish that actual result before TLS checks or any later
                # consumer can park, rather than guessing from the Call AST.
                value = self._emit_globals_builtin()
                self._publish_slot_call_owned(output, value, label="globals result")
                self._emit_post_call_err_check(expr.span)
                current = self.builder.load(output, name=self._fresh("globals.current"))
                self._guard_cpy_value_not_null(current)
                if sink is None:
                    return self._take_slot_call_root(output)
                return self.builder.load(output, name=self._fresh("globals.owned"))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        if (name == "anext" and len(expr.args) == 1 and not expr.kwargs
                and (expr.builtin_callee or not self._iterator_builtin_is_shadowed(name))):
            return self._emit_owned_unary_runtime_call(expr, "py_builtin_anext")
        if name == "iter":
            result = self._maybe_emit_iter_builtin(expr)
            if result is not None:
                return result
        if name == "next":
            result = self._maybe_emit_next_builtin(expr)
            if result is not None:
                return result
        if name == "int" and 1 <= len(expr.args) <= 2:
            result = self._maybe_emit_int_builtin(expr)
            if result is not None:
                return result
        if name == "bool" and len(expr.args) == 1:
            # ``bool(x)`` — the same truth test as ``if x``, which consumes
            # the operand. Zero args (``bool()`` → ``False``) handled trivially.
            return self._emit_condition_value(expr.args[0])
        if name == "bool" and not expr.args:
            return ir.Constant(_I1, 0)
        if name == "format" and not expr.kwargs and 1 <= len(expr.args) <= 2:
            return self._emit_owned_format_call(expr)
        if name == "chr" and len(expr.args) == 1 and not expr.kwargs:
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            sink = self._slot_call_result_sink(expr)
            output = sink
            roots = []
            if output is None:
                output = self._new_slot_call_root("chr.result")
                roots.append(output)
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                argument = self._emit_slot_call_operand(expr.args[0], "chr.argument")
                roots.append(argument)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                # Evaluate the source exactly once. The checked converter
                # owns its __index__ receiver across user callbacks.
                codepoint = self.builder.call(
                    self.runtime["py_index_i64_saturated_slots"],
                    [self._as_gc_ptr(argument)],
                    name=self._fresh("chr.index"),
                )
                self._emit_post_call_err_check(expr.span)
                self._slot_call_runtime_call(
                    "py_chr_from_i64", (), result_slot=output,
                    suffix_args=(codepoint,), span=expr.span,
                )
                self._release_slot_call_roots((argument,))
                if sink is None:
                    return self._take_slot_call_root(output)
                return self.builder.load(output, name=self._fresh("chr.current"))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        if name == "float" and len(expr.args) == 1:
            arg = expr.args[0]
            ty = arg.ty
            if isinstance(ty, FloatType):
                v = self._emit_expr(arg)
                if not isinstance(v.type, ir.PointerType) or v in self._cpy_values:
                    return v
                # An object typed float may be an instance of a float subclass.
                result = self._to_double(v, ty)
                self._gc_release_if_owned(v, arg)
                return result
            if isinstance(ty, (IntType, BoolType)):
                v = self._emit_expr_for_type(arg, DynType(name="dyn"))
                if not isinstance(v.type, ir.PointerType) or v in self._cpy_values:
                    return self._to_double(v, ty)
                # An int too large for a float is an OverflowError.
                result = self.builder.call(
                    self.runtime["py_float_value_of"], [v], name=self._fresh("float.int"),
                )
                self._gc_release_if_owned(v, arg)
                self._emit_post_call_err_check(expr.span)
                return result
            # Issue 11.A.2: ``float("inf")`` / ``float("-inf")`` /
            # ``float("nan")`` and other StrLit args fold to a native
            # constant at codegen time so we don't pull libpython for
            # what should be a compile-time literal.
            if isinstance(arg, StrLit):
                folded = _maybe_fold_str_to_float(arg.value)
                if folded is not None:
                    return ir.Constant(_DOUBLE, folded)
            if (isinstance(ty, (StrType, DynType, ClassType))
                    and not getattr(self, "_runtime_port_module", False)
                    and not getattr(self, "_freestanding_module", False)
                    and not self._expr_looks_cpython(arg)
                    and not self._expr_returns_unsafe_raw_pointer(arg)):
                # Conversion may invoke user code. The receiver must own a
                # root and an address lease until protocol dispatch returns.
                previous = self._current_try_err_block()
                target = previous if previous is not None else self._ensure_fn_err_exit()
                saved_cpy = self._cpy_operand_cleanup_block
                argument = self._emit_slot_call_operand(arg, "float.argument")
                cleanup = self._slot_call_cleanup_block((argument,), target)
                self._try_err_block = cleanup
                self._cpy_operand_cleanup_block = cleanup
                try:
                    result = self._slot_call_runtime_call(
                        "py_float_value_of", (argument,), span=expr.span,
                    )
                    self._release_slot_call_roots((argument,))
                    return result
                finally:
                    self._try_err_block = previous
                    self._cpy_operand_cleanup_block = saved_cpy
            # ``float(<str>)`` (non-literal): parse the string at runtime via the
            # str-aware py_float_value_of (raises ValueError on a bad string).
            # Without this, a str routed through py_float_to_f64 wrongly yielded
            # 0.0.
            if isinstance(ty, StrType):
                arg_obj = self._emit_as_object(arg)
                result = self.builder.call(
                    self.runtime["py_float_value_of"],
                    [arg_obj],
                    name=self._fresh("float.str"),
                )
                self._emit_post_call_err_check(getattr(expr, "span", None))
                return result
            # DynType receiver — unbox via the pcc-native runtime helper.
            # py_float_value_of is str-aware (parses a runtime str, else unboxes
            # int/float/bool); py_cpy_to_f64 handles already-CPython refs.
            if isinstance(ty, DynType):
                v = self._emit_expr(arg)
                if isinstance(v.type, ir.PointerType):
                    if v in self._cpy_values:
                        return self._to_double(v, ty)
                    result = self.builder.call(
                        self.runtime["py_float_value_of"],
                        [v],
                        name=self._fresh("float.value_of"),
                    )
                    self._emit_post_call_err_check(getattr(expr, "span", None))
                    return result
        if name == "complex" and not expr.kwargs and len(expr.args) <= 2:
            # One owner for complex(x) and complex(real, imag), shared with
            # the type object: strings, __complex__, __float__/__index__ and
            # complex parts follow complex_new.
            if not expr.args:
                return self._emit_owned_complex_constant(expr, 0.0, 0.0)
            if len(expr.args) == 1:
                return self._emit_owned_operand_runtime_call(expr, "py_complex_from_object", 1)
            return self._emit_owned_operand_runtime_call(expr, "py_complex_from_parts", 2)
        if name == "round" and not expr.kwargs and 1 <= len(expr.args) <= 2:
            # CPython's builtin_round_impl: the number's type answers through
            # __round__ (float.__round__, int.__round__ or a class's own) and
            # a None ndigits is the one-argument form. The NEW result is an
            # exact int, a float or whatever a class's __round__ returns.
            if len(expr.args) == 1:
                return self._emit_owned_operand_runtime_call(expr, "py_builtin_round1", 1)
            return self._emit_owned_operand_runtime_call(expr, "py_builtin_round", 2)
        if (name == "frozenset" and len(expr.args) <= 1 and not expr.kwargs
                and not self._has_unpacked_operands(expr.args, expr.kwargs)):
            # A set object carrying the frozen bit: its own type, hash and
            # repr, and none of set's mutators. An exact frozenset argument
            # comes back itself, as in CPython.
            if not expr.args:
                return self._emit_owned_operand_runtime_call(expr, "py_frozenset_new", 0)
            return self._emit_owned_operand_runtime_call(expr, "py_frozenset_from_iterable", 1)
        if name == "set" and len(expr.args) <= 1:
            result = self._maybe_emit_set_builtin(expr)
            if result is not None:
                return result
        if name == "list" and len(expr.args) <= 1:
            result = self._maybe_emit_list_builtin(expr)
            if result is not None:
                return result
        if name == "tuple" and len(expr.args) <= 1:
            if bootstrap_trace_enabled(self.module.name):
                import os
                import sys

                if os.environ.get("PCC_DEBUG_BOOTSTRAP_TRACE"):
                    sys.stderr.write(
                        "debug: call_tuple_branch args_len="
                        + str(len(expr.args))
                        + "\n"
                    )
            result = self._maybe_emit_tuple_builtin(expr)
            if bootstrap_trace_enabled(self.module.name):
                import os
                import sys

                if os.environ.get("PCC_DEBUG_BOOTSTRAP_TRACE"):
                    sys.stderr.write(
                        "debug: call_tuple_branch result="
                        + str(result is not None)
                        + "\n"
                    )
            if result is not None:
                return result
        if name == "dict" and len(expr.args) <= 1:
            result = self._maybe_emit_dict_builtin(expr)
            if result is not None:
                return result
        if (name in ("staticmethod", "classmethod") and len(expr.args) == 1 and not expr.kwargs
                and not self._has_unpacked_operands(expr.args, expr.kwargs)):
            return self._emit_owned_descriptor_constructor(
                expr, "py_" + name + "_new", 1,
            )
        if (name == "property" and len(expr.args) <= 3 and not expr.kwargs
                and not self._has_unpacked_operands(expr.args, expr.kwargs)):
            return self._emit_owned_descriptor_constructor(expr, "py_property_new", 3)
        if name == "sorted" and len(expr.args) == 1:
            # Root all keyword values in source order. The runtime converts
            # a dynamic reverse only after taking the iterable snapshot,
            # matching sorted() -> list.sort() callback/exception ordering.
            reverse_const = None
            reverse_expr = None
            key_expr = None
            other_kwarg = False
            for kw_name, kw_val in expr.kwargs or ():
                if kw_name == "reverse" and isinstance(kw_val, BoolLit):
                    reverse_const = bool(kw_val.value)
                elif kw_name == "reverse":
                    reverse_expr = kw_val
                elif kw_name == "key":
                    key_expr = kw_val
                else:
                    other_kwarg = True
            # The key remains a first-class callable; do not drop unsupported
            # keywords or silently fall back to unkeyed sorting.
            if key_expr is not None:
                if not other_kwarg:
                    keyed = self._emit_sorted_with_key_lambda(
                        expr, key_expr, reverse_const, reverse_expr
                    )
                    if keyed is not None:
                        self._note_owned_object_value(keyed)
                        return keyed
            elif not other_kwarg:
                # Custom-class elements with a user __lt__: the runtime
                # comparison primitive (py_obj_cmp_threeway, behind
                # py_obj_sorted) pointer-compares instances and never
                # dispatches a Python __lt__, so sorted() over such a list
                # would return it unordered. Route to the SAME static
                # __lt__ insertion sort that list.sort() uses, on a COPY
                # (sorted() returns a new list). See docs/investigations/
                # sorted-min-max-custom-lt-not-used-no-libpython.md.
                elem_hint = self._list_elem_class_hint_for_expr(expr.args[0])
                if elem_hint is None and isinstance(expr.args[0], Name):
                    elem_hint = self.env_list_elem_class_hint.get(expr.args[0].ident)
                if (
                    elem_hint is not None
                    and self._resolve_method_mro(elem_hint, "__lt__") is not None
                ):
                    result = self._emit_sorted_with_lifetimes(
                        expr, None, None, reverse_const, elem_hint,
                        reverse_expr=reverse_expr,
                    )
                else:
                    result = self._emit_sorted_with_lifetimes(
                        expr, None, None, reverse_const,
                        reverse_expr=reverse_expr,
                    )
                self._note_owned_object_value(result)
                return result
        if name == "repr" and len(expr.args) == 1:
            if not self._expr_looks_cpython(expr.args[0]):
                return self._emit_owned_text_conversion(expr, "py_obj_repr")
            arg_obj = self._emit_expr_as_pcc_object(expr.args[0])
            result = self.builder.call(
                self.runtime["py_obj_repr"], [arg_obj], name=self._fresh("repr"),
            )
            # py_obj_repr returns a NEW reference. Record it: a module on the
            # raw-int scaffold does not infer call ownership from the AST.
            self._note_owned_object_value(result)
            self._gc_release_if_owned(arg_obj, expr.args[0])
            return result
        if name == "ascii" and len(expr.args) == 1:
            if not self._expr_looks_cpython(expr.args[0]):
                return self._emit_owned_text_conversion(expr, "py_obj_ascii")
            arg_obj = self._emit_expr_as_pcc_object(expr.args[0])
            result = self.builder.call(
                self.runtime["py_obj_ascii"], [arg_obj], name=self._fresh("ascii"),
            )
            # A NEW reference, as for repr above.
            self._note_owned_object_value(result)
            self._gc_release_if_owned(arg_obj, expr.args[0])
            return result
        if name == "hash" and len(expr.args) == 1:
            arg_obj = self._emit_expr_as_pcc_object(expr.args[0])
            result = self.builder.call(
                self.runtime["py_obj_hash"],
                [arg_obj],
                name=self._fresh("hash"),
            )
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            # Released after the error check so a raising __hash__ takes the
            # error edge with the operand still live.
            self._gc_release_if_owned(arg_obj, expr.args[0])
            return result
        if name == "id" and len(expr.args) == 1:
            # Not ptrtoint: the forwarding collectors move objects, and id()
            # must stay the same for the object's lifetime.
            v = self._emit_as_object(expr.args[0])
            result = self.builder.call(
                self.runtime["py_obj_id"],
                [v],
                name=self._fresh("id"),
            )
            self._gc_release_if_owned(v, expr.args[0])
            return result
        if name == "hasattr" and len(expr.args) == 2:
            native_module_hasattr = self._maybe_emit_native_module_hasattr(expr)
            if native_module_hasattr is not None:
                return native_module_hasattr
            if self._expr_looks_cpython(expr.args[0]):
                fn_val = self._load_cpython_builtin("hasattr")
                got = self._emit_cpy_func_call(
                    fn_val,
                    "hasattr",
                    tuple(expr.args),
                )
                self._guard_cpy_value_not_null(got)
                as_i32 = self.builder.call(
                    self.runtime["py_cpy_truthy"],
                    [got],
                    name=self._fresh("hasattr.cpy.i32"),
                )
                self._guard_cpy_status_not_negative(as_i32, (got,))
                self.builder.call(self.runtime["py_cpy_decref"], [got])
                self._forget_owned_cpy_value(got)
                return self.builder.icmp_signed(
                    "!=",
                    as_i32,
                    ir.Constant(_I32, 0),
                    name=self._fresh("hasattr.cpy.i1"),
                )
            return self._emit_owned_hasattr_call(expr)
        if name == "dir" and not self._iterator_builtin_is_shadowed(name):
            if len(expr.args) != 1 or expr.kwargs:
                raise L1CodegenError("native dir requires one positional argument")
            if self._expr_looks_cpython(expr.args[0]):
                return self._emit_cpy_func_call(
                    self._load_cpython_builtin(name), name, expr.args,
                )
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            sink = self._slot_call_result_sink(expr)
            output = sink if sink is not None else self._new_slot_call_root("dir.result")
            roots = [output] if sink is None else []
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                source = self._emit_slot_call_operand(expr.args[0], "dir.source")
                roots.append(source)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                status = self.builder.call(
                    self.runtime["py_obj_dir_slots"],
                    [self._as_gc_ptr(source), self._as_gc_ptr(output)],
                    name=self._fresh("dir.status"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "dir", expr.span)
                self._emit_post_call_err_check(expr.span)
                self._release_slot_call_roots((source,))
                if sink is None:
                    return self._take_slot_call_root(output)
                return self.builder.load(output, name=self._fresh("dir.current"))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        if name == "vars" and len(expr.args) == 1 and not expr.kwargs:
            # py_obj_vars returns a NEW reference (as CPython's vars() does).
            # Publish it into the consumer's output root like dir(), so the
            # result can be a call operand (``sorted(vars(obj))``) and the
            # owner is transferred, never retained a second time.
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            sink = self._slot_call_result_sink(expr)
            output = sink if sink is not None else self._new_slot_call_root("vars.result")
            roots = [output] if sink is None else []
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                source = self._emit_slot_call_operand(expr.args[0], "vars.source")
                roots.append(source)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_runtime_call(
                    "py_obj_vars", (source,), result_slot=output, span=expr.span,
                )
                self._release_slot_call_roots((source,))
                if sink is None:
                    return self._take_slot_call_root(output)
                return self.builder.load(output, name=self._fresh("vars.current"))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        if name == "issubclass" and len(expr.args) == 2:
            result = self._maybe_emit_issubclass_builtin(expr)
            if result is not None:
                return result
        if name == "ord" and len(expr.args) == 1:
            # ``ord(s)`` where s is a one-char str. Return the first
            # Unicode codepoint, matching CPython for valid pcc strings.
            ord_arg = expr.args[0]
            if (
                isinstance(ord_arg, Subscript)
                and not isinstance(ord_arg.idx, Slice)
                and isinstance(ord_arg.obj.ty, StrType)
            ):
                s_val = self._emit_expr(ord_arg.obj)
                idx_val = self._emit_expr_as_i64(ord_arg.idx)
                code = self.builder.call(
                    self.runtime["py_builtin_ord_at"],
                    [s_val, idx_val],
                    name=self._fresh("ord.at"),
                )
                self._emit_post_call_err_check(self._expr_span_or_none(expr))
                return code
            # The runtime checks the operand: a one-character str or a
            # one-byte bytes/bytearray, or CPython's TypeError.
            s_val = self._emit_as_object(ord_arg)
            code = self.builder.call(
                self.runtime["py_builtin_ord"],
                [s_val],
                name=self._fresh("ord"),
            )
            self._gc_release_if_owned(s_val, ord_arg)
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            return code
        module_name_for_call = self.module.name or ""
        if (
            module_name_for_call == "pcc.frontends.python.py_lex"
            and name == "_pcc_str_byte_len"
            and len(expr.args) == 1
        ):
            s_val = self._emit_expr(expr.args[0])
            return self.builder.call(
                self.runtime["py_str_byte_len"],
                [s_val],
                name=self._fresh("str.byte_len"),
            )
        if (
            module_name_for_call == "pcc.frontends.python.py_lex"
            and name == "_pcc_str_byte_at"
            and len(expr.args) == 2
        ):
            s_val = self._emit_expr(expr.args[0])
            idx_val = self._emit_expr_as_i64(expr.args[1])
            return self.builder.call(
                self.runtime["py_str_byte_at_i64"],
                [s_val, idx_val],
                name=self._fresh("str.byte_at"),
            )
        if (
            module_name_for_call == "pcc.frontends.python.py_lex"
            and name == "_pcc_str_byte_slice"
            and len(expr.args) == 3
        ):
            s_val = self._emit_expr(expr.args[0])
            lo_val = self._emit_expr_as_i64(expr.args[1])
            hi_val = self._emit_expr_as_i64(expr.args[2])
            return self.builder.call(
                self.runtime["py_str_byte_slice_i64"],
                [s_val, lo_val, hi_val],
                name=self._fresh("str.byte_slice"),
            )
        if name == "setattr" and len(expr.args) == 3:
            return self._emit_setattr_builtin(expr)
        if name == "delattr" and len(expr.args) == 2:
            return self._emit_delattr_builtin(expr)
        if name == "getattr" and 2 <= len(expr.args) <= 3:
            return self._emit_getattr_builtin(expr)
        if name == "type" and len(expr.args) >= 3:
            dynamic_type = self._maybe_emit_dynamic_type_constructor(expr)
            if dynamic_type is not None:
                return dynamic_type
        if (name == "type" and len(expr.args) == 1
                and not self._has_unpacked_operands(expr.args, expr.kwargs) and not expr.kwargs):
            return self._emit_type_builtin(expr)

        # Extern-C direct call (P6C.1): name bound to extern("symbol"...).
        extern_decls = getattr(self, "_extern_decls", {})
        if name in extern_decls and name not in self.env:
            return self._emit_extern_call(extern_decls[name], expr.args, expr)

        # User class instantiation: ``MyClass(args)``.
        class_name = (
            self.current_class.name if classmethod_receiver
            else self._resolve_class_alias(name)
        )
        if (
            hasattr(self, "class_lowering")
            and class_name in self.class_lowering.classes
            and (classmethod_receiver or not self._local_hides_class(name))
        ):
            class_info = self.class_lowering.classes.get(class_name)
            binding_owner = self._resolve_method_mro(class_name, "__init__")
            binding_fd = self._native_class_method_def(binding_owner, "__init__")
            ordinary_constructor_binding = (
                not getattr(class_info, "valueclass", False)
                and not (self._freestanding_module or self._runtime_port_module
                         or self._module_has_c_abi_export)
                and (self._ordinary_call_needs_runtime_binding(expr, binding_fd, True)
                     or binding_fd is None and bool(expr.args or expr.kwargs))
            )
            constructor_kw_unpack = self._split_starstar_kwargs_unpack(expr.args)
            # A closure method of a function-local class (its __init__ among
            # them) takes its captures from the function object the class
            # statement published, so construction goes through the class,
            # as it does when the class body binds __init__ or __new__ by
            # assignment or through a decorator.
            # BaseException.__new__ keeps the positional arguments as ``args``
            # before __init__ runs, so an __init__ that never calls
            # super().__init__ still leaves them; the runtime class call owns
            # that protocol for every exception class. A class whose bases
            # only its class statement's execution knows (dynamic_layout,
            # inherited by its subclasses) may inherit __new__ or __init__
            # from them, so the runtime class call resolves both along the
            # MRO the statement built.
            constructor_unpacks = (
                ordinary_constructor_binding
                or self.class_lowering.class_has_closure_methods(class_name)
                or getattr(class_info, "metaclass_name", None) is not None
                or (class_info is not None
                    and self.class_lowering.may_have_unseen_metaclass(class_info))
                or self._has_starred_unpack(expr.args)
                or constructor_kw_unpack is not None
                or any(key == "**" for key, _value in expr.kwargs)
                or (class_info is not None
                    and self.class_lowering._class_subclasses_exception(class_info))
                or getattr(class_info, "dynamic_layout", False)
                # __init__ or __new__ is whatever the class statement bound.
                or self.class_lowering.class_binds_constructor_attribute(class_name)
                or (class_info is not None
                    and self.class_lowering.constructor_may_be_replaced(class_info))
                # An instance allocated here would hold no value.
                or (class_info is not None
                    and self.class_lowering.class_holds_builtin_value(class_info))
                # Calling a metaclass makes a class (type.__new__), which
                # only the runtime class call builds.
                or (class_info is not None
                    and self.class_lowering.class_derives_builtin_type(class_info))
                or (class_info is not None
                    and self._new_and_init_need_class_call(expr, class_info))
            )
            if (classmethod_constructor and not constructor_unpacks
                    and not getattr(class_info, "valueclass", False)
                    and self._checked_class_call_fits(expr)):
                return self._emit_checked_class_call(expr, class_info, func_expr)
            constructor_unpacks = (
                constructor_unpacks or classmethod_constructor
                or self._slot_call_result_sink(expr) is not None
            )
            constructor_meta_info = None
            if class_info is not None and not classmethod_constructor:
                metaclass_name = getattr(class_info, "metaclass_name", None)
                if metaclass_name is not None:
                    meta_info = self.class_lowering.classes.get(metaclass_name)
                    if meta_info is not None and "__call__" in meta_info.methods:
                        constructor_meta_info = meta_info
                    # Even an ordinary call needs runtime special-method
                    # binding: __call__ may be inherited or a static/class/
                    # custom descriptor rather than a plain instance method.

            if constructor_unpacks:
                # A local of the class's own name hides it from the alias.
                callable_expr = func_expr if classmethod_constructor else Name(
                    span=self._expr_span_or_none(expr), ty=DynType(name="dyn"),
                    ident=name if self._local_hides_class(class_name) else class_name,
                )
                # The base name only selects a transport candidate. Neither
                # class identity nor mutable methods are constant here.
                family = ""
                if len(expr.args) == 1 and class_info is not None and not classmethod_constructor:
                    family = self.class_lowering.checked_constructor_family(class_info)
                if not family and constructor_kw_unpack is None and not self._has_unpacked_operands(expr.args, expr.kwargs):
                    # The class is one more value to call, with its operands
                    # in their roots. It needs no tuple of them.
                    return self._emit_slot_call_object(expr, "ctor", callee=callable_expr)
                # A splat's length and a mapping's keys are runtime facts.
                # Feeding their AST markers into field/direct-init shortcuts
                # evaluates Name("*") instead of binding constructor args.
                # Use the same owned tuple/keyword ABI as callable objects;
                # the class's published initializer owns defaults and errors.
                span = self._expr_span_or_none(expr)
                previous = self._current_try_err_block()
                target = previous if previous is not None else self._ensure_fn_err_exit()
                saved_cpy_error = self._cpy_operand_cleanup_block
                output_sink = self._slot_call_result_sink(expr)
                result_root = output_sink
                roots = []
                if result_root is None:
                    result_root = self._new_slot_call_root("ctor.unpack.result")
                    roots.append(result_root)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                try:
                    callable_root = self._emit_slot_call_operand(callable_expr, "ctor.unpack.class")
                    roots.append(callable_root)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    arg_exprs = expr.args
                    call_kwargs = expr.kwargs
                    if constructor_kw_unpack is not None:
                        arg_exprs, _merged_kwargs = constructor_kw_unpack
                        # The parser's ** markers share the positional array,
                        # but must interleave with explicit keyword operands.
                        # Reconstitute one ordered keyword stream before any
                        # operand is evaluated; never reorder or guess keys.
                        ordered_keywords = []
                        if expr.operand_order:
                            for kind, index in expr.operand_order:
                                if kind == "kw":
                                    ordered_keywords.append(expr.kwargs[index])
                                else:
                                    argument = expr.args[index]
                                    if (isinstance(argument, Call)
                                            and isinstance(argument.func, Name)
                                            and argument.func.ident == "**"):
                                        ordered_keywords.append(("**", argument.args[0]))
                        else:
                            if expr.kwargs:
                                raise L1CodegenError(
                                    "constructor unpack is missing keyword operand-order metadata"
                                )
                            for argument in expr.args:
                                if (isinstance(argument, Call)
                                        and isinstance(argument.func, Name)
                                        and argument.func.ident == "**"):
                                    ordered_keywords.append(("**", argument.args[0]))
                        call_kwargs = tuple(ordered_keywords)
                    if self._can_call_unpacked(arg_exprs, call_kwargs):
                        self._emit_slot_call_unpacked(
                            arg_exprs, call_kwargs, roots, target, "ctor.unpack", span, result_root, callable_root,
                        )
                    elif not family or not self._emit_checked_allocator_call(
                            expr, arg_exprs, call_kwargs, roots, target, family, callable_root, result_root):
                        deferred_star = self._slot_call_deferred_star(arg_exprs)
                        args_root = (self._emit_slot_call_operand(deferred_star, "ctor.unpack.args")
                                     if deferred_star is not None else
                                     self._emit_slot_call_args_tuple(arg_exprs, "ctor.unpack.args"))
                        roots.append(args_root)
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                        self._cpy_operand_cleanup_block = self._try_err_block
                        kwargs_root = self._emit_slot_call_kwargs_object(
                            call_kwargs, None, span, "ctor.unpack.kwargs", callable_root,
                        )
                        roots.append(kwargs_root)
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                        self._cpy_operand_cleanup_block = self._try_err_block
                        if deferred_star is not None:
                            self._finish_slot_call_deferred_star(args_root, span, "ctor.unpack.star")
                        status = self.builder.call(
                            self.runtime["py_obj_call_slots"],
                            [self._as_gc_ptr(callable_root), self._as_gc_ptr(args_root),
                             self._as_gc_ptr(kwargs_root), self._as_gc_ptr(result_root)],
                            name=self._fresh("ctor.unpack.call"),
                        )
                        self._slot_call_note_published(result_root)
                        self._slot_call_check_status(status, "constructor call", span)
                        self._emit_post_call_err_check(span)
                    retained_roots = tuple(roots[1:]) if output_sink is None else tuple(roots)
                    self._release_slot_call_roots(retained_roots)
                finally:
                    self._try_err_block = previous
                    self._cpy_operand_cleanup_block = saved_cpy_error
                if output_sink is not None:
                    return self.builder.load(result_root, name=self._fresh("ctor.unpack.output"))
                result = self._take_slot_call_root(result_root)
                self._note_owned_dynamic_call_value(result)
                return result

            resolved_args = expr.args
            definition_kwargs = ()
            init_fd = self.class_lowering._find_method_def(class_name, "__init__")
            if init_fd is None:
                # Walk MRO for an inherited __init__.
                mro_info = self._resolve_method_mro(class_name, "__init__")
                if mro_info is not None:
                    init_fd = self.class_lowering._find_method_def(
                        mro_info.name,
                        "__init__",
                    )
            if init_fd is None:
                new_info = self._resolve_method_mro(class_name, "__new__")
                if new_info is None and class_info is not None:
                    if "__new__" in class_info.methods:
                        new_info = class_info
                if new_info is not None:
                    new_fn = new_info.methods.get("__new__")
                    if new_fn is not None:
                        cls_ptr = self.class_lowering._load_class_object(
                            class_info,
                            f"cls.{class_name}.__new__",
                        )
                        return self._emit_direct_method_call(
                            new_fn,
                            cls_ptr,
                            new_info,
                            "__new__",
                            expr.args,
                            kwargs=expr.kwargs,
                        )
                if (class_info is not None and (expr.args or expr.kwargs)
                        and self.class_lowering._class_constructs_as_plain_object(class_info, set())):
                    # object's constructor takes no arguments: TypeError.
                    return self.class_lowering.emit_instantiate(
                        class_name, expr.args, self, kwargs=expr.kwargs,
                    )
                inst = self._emit_no_init_field_instance(
                    class_name,
                    expr.args,
                    expr.kwargs,
                    expr=expr,
                )
                if inst is not None:
                    return inst
                if expr.kwargs:
                    inst = self.class_lowering.emit_instantiate(
                        class_name,
                        expr.args,
                        self,
                    )
                    for kw_name, kw_expr in expr.kwargs:
                        raw_v = self._emit_expr(kw_expr)
                        v_obj = marshal.marshal_to_object(
                            self.builder,
                            self.module,
                            self.runtime,
                            raw_v,
                            kw_expr.ty,
                        )
                        self.builder.call(
                            self.runtime["py_obj_setattr"],
                            [inst, self._attr_name_ptr(kw_name), v_obj],
                        )
                    return inst
            else:
                init_owner = self._resolve_method_mro(class_name, "__init__") or class_info
                if init_owner is not None and self.class_lowering.has_definition_defaults(init_owner, "__init__"):
                    definition_kwargs = expr.kwargs
                else:
                    resolved_args = tuple(self._resolve_call_kwargs(expr.args, expr.kwargs, init_fd.args, skip_self=True))
            if (
                class_info is not None
                and getattr(class_info, "owning_module", None)
                == "pcc.frontends.python.py_ast"
                and len(expr.args) + len(expr.kwargs)
                >= len(tuple(class_info.field_names))
            ):
                inst = self._emit_no_init_field_instance(
                    class_name,
                    expr.args,
                    expr.kwargs,
                    force=True,
                    expr=expr,
                )
                if inst is not None:
                    return inst
            construct_new_info = self._resolve_method_mro(class_name, "__new__")
            if construct_new_info is None and class_info is not None:
                if "__new__" in class_info.methods:
                    construct_new_info = class_info
            construct_new_fn = (
                None
                if construct_new_info is None
                else construct_new_info.methods.get("__new__")
            )
            if construct_new_fn is not None and class_info is not None:
                # CPython's construction protocol: ``__new__`` runs first and
                # its return value is the object ``__init__`` is applied to.
                # Consulting ``__new__`` only when a class has no ``__init__``
                # silently dropped every interning/singleton ``__new__`` that
                # also defines one -- ``IntType(8) is IntType(8)`` was False
                # where CPython says True, because pcc/ir/ir.py interns
                # per width in ``__new__`` and defines ``__init__`` as well.
                cls_ptr = self.class_lowering._load_class_object(
                    class_info,
                    "cls." + class_name + ".__new__",
                )
                constructed = self._emit_direct_method_call(
                    construct_new_fn,
                    cls_ptr,
                    construct_new_info,
                    "__new__",
                    expr.args,
                    kwargs=expr.kwargs,
                )
                construct_init_info = self._resolve_method_mro(
                    class_name, "__init__"
                )
                construct_init_fn = (
                    None
                    if construct_init_info is None
                    else construct_init_info.methods.get("__init__")
                )
                if construct_init_fn is not None:
                    # CPython applies ``__init__`` only when ``__new__``
                    # returned an instance of the class being constructed; a
                    # ``__new__`` that hands back a foreign object leaves it
                    # untouched.  The check is a branch rather than an
                    # assumption about this tree's ``__new__`` bodies.
                    construct_is_inst = self.builder.call(
                        self.runtime["py_obj_isinstance"],
                        [constructed, cls_ptr],
                        name=self._fresh("new.isinst"),
                    )
                    construct_cmp = self.builder.icmp_signed(
                        "!=",
                        construct_is_inst,
                        ir.Constant(_I64, 0),
                        name=self._fresh("new.isinst.cmp"),
                    )
                    construct_fn = self.current_function
                    construct_init_bb = construct_fn.append_basic_block(
                        name=self._fresh("new.init")
                    )
                    construct_cont_bb = construct_fn.append_basic_block(
                        name=self._fresh("new.cont")
                    )
                    self.builder.cbranch(
                        construct_cmp, construct_init_bb, construct_cont_bb
                    )
                    self.builder.position_at_end(construct_init_bb)
                    self._emit_direct_method_call(
                        construct_init_fn,
                        constructed,
                        construct_init_info,
                        "__init__",
                        expr.args,
                        kwargs=expr.kwargs,
                    )
                    # ``__init__`` lowering can open its own blocks, so branch
                    # from wherever the builder ended up.
                    if not self._builder_block_is_terminated():
                        self.builder.branch(construct_cont_bb)
                    self.builder.position_at_end(construct_cont_bb)
                return constructed
            return self._emit_class_init_call(class_name, resolved_args, definition_kwargs)

        # Callable instance via ``__call__`` — ``double(5)`` where
        # ``double`` was assigned a class instance that defines
        # ``__call__``.
        if hasattr(self, "env_class_hint"):
            hint = self.env_class_hint.get(name)
            if hint is not None:
                info = self._resolve_method_mro(hint, "__call__")
                if info is not None:
                    # An object operand's consumer takes the result in its own
                    # root; only a direct method ABI that publishes there may
                    # bypass the runtime call (functools.partial's
                    # ``__call__(self, *args, **keywords)`` does not).
                    if (self._slot_call_result_sink(expr) is not None
                            and self._direct_method_result_slot(info, "__call__", expr) is None):
                        result = self._emit_slot_call_object(expr, name + ".__call__")
                        self._note_owned_dynamic_call_value(result)
                        return result
                    receiver = Name(span=self._expr_span_or_none(expr), ty=DynType(name="dyn"), ident=name)
                    obj_val = self._emit_direct_method_receiver(receiver, info, "__call__")
                    method_fn = info.methods["__call__"]
                    return self._emit_direct_method_call(
                        method_fn,
                        obj_val,
                        info,
                        "__call__",
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                        receiver_expr=receiver,
                    )

        # Runtime bindings shadow same-named FuncDefs. This matters for
        # Python patterns such as ``f = obj.f; return f(...)`` inside a
        # function named ``f``.
        # A parameter or local of the same name hides an imported function.
        semantic_cross_module = name in getattr(
            self,
            "_cross_module_semantic_functions",
            {},
        ) and not (self.current_func_def is not None and name in self.env)
        if (
            not raw_pointer_import
            and (
                name in self.env
                or name in getattr(self, "_module_globals", {})
                or semantic_cross_module
            )
        ):
            if (not semantic_cross_module
                    and not self._cpy_env_flags.get(name, False)
                    and not getattr(self, "_cpy_module_flags", {}).get(name, False)):
                return self._emit_slot_call_object(expr, name + ".obj.call")
            if semantic_cross_module:
                semantic_gv = self._native_extension_modules().get(name)
                if semantic_gv is None:
                    raise NotImplementedError(
                        "semantic cross-module function has no runtime binding: " + name
                    )
                fn_val = self.builder.load(
                    semantic_gv,
                    name=self._fresh(f"decorated.import.{name}"),
                )
            else:
                fn_val = self._emit_name(
                    Name(
                        span=self._expr_span_or_none(expr),
                        ty=DynType(name="dyn"),
                        ident=name,
                    ),
                )
            is_cpy_local = (
                fn_val in self._cpy_values
                or self._cpy_env_flags.get(name, False)
                or getattr(self, "_cpy_module_flags", {}).get(name, False)
            )
            if is_cpy_local:
                if expr.kwargs:
                    return self._finish_cpy_call_kw(
                        fn_val,
                        name,
                        expr.args,
                        expr.kwargs,
                        expr.operand_order,
                    )
                return self._emit_cpy_func_call(fn_val, name, expr.args)
            kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
            arg_exprs = expr.args
            kwargs_expr = None
            if kwdict_unpack is not None:
                arg_exprs, kwargs_expr = kwdict_unpack
            args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
            kwargs_obj = self._emit_dynamic_call_kwargs_object(
                expr.kwargs,
                kwargs_expr,
                self._expr_span_or_none(expr),
            )
            result = self.builder.call(
                self.runtime["py_obj_call"],
                [fn_val, args_tuple, kwargs_obj],
                name=self._fresh(f"{name}.obj.call"),
            )
            self._gc_release(args_tuple)
            if expr.kwargs:
                self._gc_release(kwargs_obj)
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            # The native callable ABI returns a new reference even when a
            # parameter's default (for example None) hid its return type
            # from source-level ownership inference.
            self._note_owned_dynamic_call_value(result)
            return result

        fn = self.functions.get(name)
        if fn is None:
            if getattr(self, "_native_extension_star_module_env", {}):
                # A run-time star import may have bound the name: call what
                # the module's global lookup finds.
                result = self._emit_slot_call_object(expr, name + ".star.call")
                self._note_owned_dynamic_call_value(result)
                return result
            # Fallback: route well-known CPython stdlib builtins
            # (``open`` / ``iter`` / ``next`` / ``sorted`` / ``zip`` /
            # ``super`` / ``hasattr`` / etc.) through the libpython
            # fallback. Pulls libpython into the link step but lets
            # the solo-compile survey keep advancing on files that
            # use those callables.
            if name in _CPY_BUILTIN_FALLBACK and (
                    self._builtin_function_wrapper(name) is not None
                    or builtin_type_value_tag(name) is not None):
                # A shape no direct lowering took: CPython's own argument
                # parsing, written in Python, instead of libpython. A type
                # such as property parses its arguments in the runtime.
                return self._emit_slot_call_object(expr, name + ".builtin.call")
            if name in _CPY_BUILTIN_FALLBACK:
                fn_val = self._load_cpython_builtin(name)
                if expr.kwargs:
                    return self._finish_cpy_call_kw(
                        fn_val,
                        name,
                        expr.args,
                        expr.kwargs,
                        expr.operand_order,
                    )
                return self._emit_cpy_func_call(fn_val, name, expr.args)
            # Local variable holding a callable (e.g. ``klass = self.
            # _select_struct_union_class(p[1]); klass(args)``). The
            # binding lives in env / module_globals. CPython-tagged
            # bindings still route through libpython; pcc-native
            # function/class objects dispatch through py_obj_call.
            if name in self.env or name in getattr(self, "_module_globals", {}):
                fn_val = self._emit_name(
                    Name(
                        span=self._expr_span_or_none(expr),
                        ty=DynType(name="dyn"),
                        ident=name,
                    ),
                )
                is_cpy_local = (
                    fn_val in self._cpy_values
                    or self._cpy_env_flags.get(name, False)
                    or getattr(self, "_cpy_module_flags", {}).get(name, False)
                )
                if is_cpy_local:
                    if expr.kwargs:
                        return self._finish_cpy_call_kw(
                            fn_val,
                            name,
                            expr.args,
                            expr.kwargs,
                            expr.operand_order,
                        )
                    return self._emit_cpy_func_call(fn_val, name, expr.args)
                kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
                arg_exprs = expr.args
                kwargs_expr = None
                if kwdict_unpack is not None:
                    arg_exprs, kwargs_expr = kwdict_unpack
                args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
                kwargs_obj = self._emit_dynamic_call_kwargs_object(
                    expr.kwargs,
                    kwargs_expr,
                    self._expr_span_or_none(expr),
                )
                result = self.builder.call(
                    self.runtime["py_obj_call"],
                    [fn_val, args_tuple, kwargs_obj],
                    name=self._fresh(f"{name}.obj.call"),
                )
                self._note_owned_dynamic_call_value(result)
                self._gc_release(args_tuple)
                if expr.kwargs:
                    self._gc_release(kwargs_obj)
                self._emit_post_call_err_check(self._expr_span_or_none(expr))
                return result
            # Python resolves function names at runtime. If the compiler
            # cannot statically bind the callable, emit a normal name load
            # followed by the pcc-native dynamic call path. An actually
            # missing name then raises NameError at runtime instead of being
            # rejected during compilation; names populated by dynamic import
            # machinery can still be called.
            current_function = self.current_function
            if (
                not getattr(self, "_freestanding_module", False)
                and not getattr(self, "_runtime_port_module", False)
                and (current_function is None or (
                    current_function.name not in self._manual_pointer_abi_functions
                    and current_function.name not in self._c_abi_export_symbols
                ))
            ):
                # The live namespace lookup returns an owner. Keep it rooted
                # while options execute, and publish the call result before
                # releasing either the callable or its argument containers.
                return self._emit_slot_call_object(expr, name + ".dyn.call")
            fn_val = self._emit_name(
                Name(
                    span=self._expr_span_or_none(expr),
                    ty=DynType(name="dyn"),
                    ident=name,
                ),
            )
            kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
            arg_exprs = expr.args
            kwargs_expr = None
            if kwdict_unpack is not None:
                arg_exprs, kwargs_expr = kwdict_unpack
            args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
            kwargs_obj = self._emit_dynamic_call_kwargs_object(
                expr.kwargs,
                kwargs_expr,
                self._expr_span_or_none(expr),
            )
            result = self.builder.call(
                self.runtime["py_obj_call"],
                [fn_val, args_tuple, kwargs_obj],
                name=self._fresh(f"{name}.dyn.call"),
            )
            self._note_owned_dynamic_call_value(result)
            self._gc_release(args_tuple)
            if expr.kwargs:
                self._gc_release(kwargs_obj)
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            return result
        return self._emit_static_user_function_call(expr, name, fn)

    def _emit_static_user_function_call(self, expr: Call, name: str, fn, ast_func_def=None) -> ir.Value:
        """Call the user function bound to ``name`` through its native ABI."""
        if ast_func_def is None:
            ast_func_def = self._find_user_funcdef(name)
        if (ast_func_def.is_async and self._hoisted_capture_params.get(name) == ()
                and not ast_func_def.decorators and not expr.kwargs
                and len(expr.args) == len(ast_func_def.args)
                and all(arg.name and arg.kind in ("pos", "pos_only") for arg in ast_func_def.args)
                and all(isinstance(value, Name) for value in expr.args)):
            return self._emit_hoisted_coroutine(expr, name, fn, ast_func_def)
        if self._ordinary_call_needs_runtime_binding(expr, ast_func_def):
            return self._emit_runtime_bound_user_call(expr, name, fn)
        if ast_func_def.is_async:
            return self._emit_async_user_function_call(
                name,
                fn,
                ast_func_def,
                expr.args,
                expr.kwargs,
            )
        if self._decorators_are_native_functions(ast_func_def):
            # The definition applied the decorators once and published the
            # result as the module binding, which can be any object.
            result = self._emit_slot_call_object(expr, name + ".decorated.call")
            self._note_owned_dynamic_call_value(result)
            return result
        # Click-decorated entry functions (``@click.command``,
        # ``@click.pass_context``) expose params like
        # ``main(ctx, path, ...)`` that pcc treats as required, but
        # the module's own ``if __name__ == "__main__": main()`` call
        # invokes with no args because click fills them at runtime.
        # Synthesize NoneLit defaults for missing args when the callee
        # carries a click decorator — the ``main()`` call is compiled
        # but never actually exercised unless the binary is run as a
        # script (and in that case click's runtime wrapper supplies
        # the values).
        has_click_decorator = self._func_has_click_decorator(ast_func_def)
        call_kwargs = expr.kwargs
        hoist_caps = getattr(self, "_hoisted_capture_params", {}).get(name)
        if hoist_caps:
            present_kw = set()
            i = 0
            while i < len(call_kwargs):
                k, _value = call_kwargs[i]
                present_kw.add(k)
                i += 1
            extra_kw_list = []
            i = 0
            while i < len(hoist_caps):
                fv = hoist_caps[i]
                if fv not in present_kw:
                    extra_kw_list.append(
                        (
                            fv,
                            Name(
                                span=self._expr_span_or_none(expr),
                                ty=DynType(name="dyn"),
                                ident=fv,
                            ),
                        )
                    )
                i += 1
            extra_kw = tuple(extra_kw_list)
            if extra_kw:
                call_kwargs = call_kwargs + extra_kw
        if has_click_decorator:

            patched_list = []
            i = 0
            while i < len(ast_func_def.args):
                a = ast_func_def.args[i]
                patched_list.append(
                    a if a.default is not None else _replace_arg_with_none_default(a)
                )
                i += 1
            patched = tuple(patched_list)
            try:
                resolved_args = self._resolve_call_kwargs(
                    expr.args,
                    call_kwargs,
                    patched,
                )
            except L1CodegenError:
                resolved_args = self._resolve_call_kwargs(
                    expr.args,
                    call_kwargs,
                    ast_func_def.args,
                )
        else:
            try:
                resolved_args = self._resolve_call_kwargs(
                    expr.args,
                    call_kwargs,
                    ast_func_def.args,
                )
            except L1CodegenError as exc:
                raise L1CodegenError(
                    str(exc) + " while resolving call to " + repr(name)
                )
        runtime_formals = []
        i = 0
        while i < len(ast_func_def.args):
            a = ast_func_def.args[i]
            if a.name != "":
                runtime_formals.append(a)
            i += 1
        args_ir: list[ir.Value] = []
        pinned_arg_temps: list[tuple[ir.Value, bool]] = []
        # Arguments read from stable roots of this activation, not pinned.
        rooted_arg_values: list[ir.Value] = []
        may_park_callee = id(ast_func_def) in getattr(self, "_vthread_may_park_func_ids", set())
        i = 0
        while i < len(resolved_args) and i < len(runtime_formals) and i < len(fn.args):
            ast_arg = resolved_args[i]
            arg_def = runtime_formals[i]
            ir_arg = fn.args[i]
            target_ty = arg_def.annotation or DynType(name="dyn")
            param_ir_ty = self._function_arg_ir_type_or_none(fn, i, ir_arg)
            if param_ir_ty is None:
                if name in self._cross_module_func_defs:
                    raise L1CodegenError(
                        "missing authoritative imported parameter ABI for " + name
                    )
                param_ir_ty = self._abi_ir_type(
                    target_ty,
                    box_int_abi=self._funcdef_uses_boxed_int_abi(
                        ast_func_def,
                        c_abi_sym=self._func_c_abi_export_symbol(ast_func_def),
                    ),
                )
            if (isinstance(target_ty, DynType)
                    and fn.name not in self._manual_pointer_abi_functions):
                # A manual-ABI callee takes the raw view below. Any other
                # callee only roots it, unless it returns the parameter.
                reject_raw_argument_returned_by_callee(
                    self, ast_arg, fn.name, arg_def.name, name,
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
                (str(name).rsplit(".", 1)[-1], arg_def.name),
                tuple(resolved_args[i + 1:]),
            )
            if direct_call_argument_is_managed(self, ast_arg, v, target_ty):
                owned = getattr(self, "_last_call_arg_owned_temp", False)
                if (not owned and not may_park_callee
                        and direct_call_argument_reads_stable_root(self, ast_arg, target_ty)):
                    rooted_arg_values.append(v)
                else:
                    pinned_arg_temps.append((v, owned))
            args_ir.append(v)
            i += 1
        call_name = (
            ""
            if isinstance(fn.function_type.return_type, ir.VoidType)
            else self._fresh(f"{name}_ret")
        )
        synchronous_park_result = (
            id(ast_func_def) in getattr(self, "_vthread_may_park_func_ids", set())
            and not funcdef_has_source_yield(ast_func_def)
        )
        output_sink = self._slot_call_result_sink(expr)
        if output_sink is not None and (
            isinstance(ast_func_def.return_ty, RawPointerType)
            or fn.name in self._manual_pointer_abi_functions
        ):
            raise L1CodegenError("raw-pointer ABI call cannot publish into a managed operand root: " + name)
        # A function compiled from this module returns NULL exactly when it
        # raises. Runtime modules return NULL as a plain sentinel, C-ABI
        # exports run without error checks, raw-pointer results may be NULL,
        # and parking or CPython-bridged callees keep the thread-state check.
        null_signals_error = (
            not synchronous_park_result
            and not may_park_callee
            and name not in self._cross_module_func_defs
            and self._func_c_abi_export_symbol(ast_func_def) is None
            and not isinstance(ast_func_def.return_ty, RawPointerType)
            and fn.name not in self._manual_pointer_abi_functions
            and not getattr(self, "_module_uses_raw_int_scaffold", False)
            and not getattr(self, "_module_has_c_abi_export", False)
            and not getattr(self, "_runtime_port_module", False)
            and not getattr(self, "_freestanding_module", False)
            and not (self.ast_module.name or "").startswith("pcc.runtime.")
        )
        result = self._call_user(
            fn,
            args_ir,
            call_name,
            span=self._expr_span_or_none(expr),
            root_result=self._is_object(ast_func_def.return_ty)
                        or (null_signals_error and _direct_boxed_int_returns_owned(self, ast_func_def, fn)),
            pinned_arg_temps=tuple(pinned_arg_temps),
            result_slot=(None if synchronous_park_result else output_sink),
            aggregate_result_ty=ast_func_def.return_ty,
            null_signals_error=null_signals_error,
        )
        for arg_value, owned in pinned_arg_temps:
            if owned:
                self._gc_release(
                    arg_value,
                    self._release_context_label("direct_call_arg"),
                )
        if synchronous_park_result:
            # A parking callee this caller could not delegate to (it is not
            # resumable): run the child here rather than hand user code the
            # callee's generator as the call's value.
            return emit_generator_may_park_sync(self, expr, name, result)
        if _runtime_unpack_direct_result_is_owned(self, expr, fn, ast_func_def, result):
            # The temporary tuple owner cannot be consumed by a named
            # manual caller because this exact call is the unpack source.
            # Element reads each acquire their own refs; normal unpack
            # cleanup now consumes the distinct container owner once.
            self._note_owned_object_value(result)
        return result
