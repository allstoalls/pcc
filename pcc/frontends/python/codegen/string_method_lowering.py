"""String method lowering helpers for L1CodeGen."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir
from pcc.frontends.python.codegen.clinic_arguments import clinic_keywords_error

from pcc.frontends.python.py_ast import (
    Attr,
    BoolLit,
    NoneLit,
    ByteArrayType,
    BytesType,
    Call,
    DynType,
    Expr,
    IntLit,
    IntType,
    StrLit,
    StrType,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.text_method_contract import (
    text_method_operands_proven,
)
from pcc.frontends.python.codegen.freestanding_abi_constants import (
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_NONE,
    PY_TYPE_STR,
)

_I1 = ir.IntType(1)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()


def str_receiver_proven_exact(expr) -> bool:
    """Whether ``expr`` is certainly an exact ``str``, not a subclass instance.

    A ``str`` annotation admits subclass instances (docs/python-howto.md), so
    a statically typed receiver takes its native route only after a run-time
    type check. A literal needs none.
    """
    return isinstance(expr, StrLit)

_STR_METHOD_NATIVE = frozenset(
    {
        "upper",
        "lower",
        "capitalize",
        "swapcase",
        "title",
        "casefold",
        "strip",
        "lstrip",
        "rstrip",
        "split",
        "rsplit",
        "partition",
        "rpartition",
        "translate",
        "removeprefix",
        "removesuffix",
        "rjust",
        "ljust",
        "center",
        "zfill",
        "expandtabs",
        "join",
        "replace",
        "find",
        "rfind",
        "count",
        "encode",
        "startswith",
        "endswith",
        "splitlines",
        "isdigit",
        "isalpha",
        "isspace",
        "isalnum",
        "isupper",
        "islower",
        "isascii",
        "isidentifier",
        "isprintable",
        "isnumeric",
        "isdecimal",
        "istitle",
        "index",
        "rindex",
    }
)
_BYTES_METHOD_NATIVE = frozenset(
    {
        "decode",
        "hex",
        "upper",
        "translate",
        "replace",
    }
)
# ASCII predicates whose py_str_* helpers read str, bytes and bytearray
# payloads alike; the bytes methods of these names are the same tests.
_STRINGLIKE_PREDICATES = frozenset(
    {
        "isdigit",
        "isalpha",
        "isspace",
        "isalnum",
        "isupper",
        "islower",
        "isascii",
        "istitle",
    }
)


def _str_method_arg(host, e: Expr) -> ir.Value:
    v = host._emit_expr(e)
    return marshal.marshal_to_object(
        host.builder,
        host.module,
        host.runtime,
        v,
        e.ty,
    )


def _str_i32_to_i1(host, v: ir.Value, nm: str) -> ir.Value:
    return host.builder.icmp_signed(
        "!=",
        v,
        ir.Constant(_I32, 0),
        name=host._fresh(nm),
    )


# CPython uses PY_SSIZE_T_MAX as the default ``end`` for
# str.find/rfind/index/rindex; the runtime *_range helpers clamp any
# end > cp_len down to cp_len, so this sentinel reproduces "no end given".
_STR_FIND_END_DEFAULT = ((0x7FFFFFFF << 32) | 0xFFFFFFFF)


def _str_find_range_bounds(host, expr: Call):
    """Return the (start, end) i64 codepoint bounds for a 2- or 3-arg
    ``find``/``rfind``/``index``/``rindex`` call. ``start`` is
    ``expr.args[1]``; ``end`` is ``expr.args[2]`` if present, else the
    PY_SSIZE_T_MAX sentinel that the runtime clamps to cp_len."""
    start = host._emit_expr_as_i64(expr.args[1])
    if len(expr.args) >= 3:
        end = host._emit_expr_as_i64(expr.args[2])
    else:
        end = ir.Constant(_I64, _STR_FIND_END_DEFAULT)
    return start, end


class StringMethodLoweringMixin:
    def _encode_acquire_root_leases(self, roots, target, span, leases=(), start=0):
        # Roots follow relocation during argument evaluation. Counted leases
        # additionally stabilize each raw ABI address even if a callback or
        # overlapping alias clears the object's legacy Boolean pin flag.
        acquired_leases = list(leases)
        for root in roots[start:]:
            # One collector: an address lease is token 0 and its release answers 0.
            acquired = ir.Constant(_I64, 0)
            failed = self.builder.icmp_signed("<", acquired, ir.Constant(_I64, 0))
            error = self.current_function.append_basic_block(self._fresh("encode.lease.error"))
            ready = self.current_function.append_basic_block(self._fresh("encode.lease.ready"))
            self.builder.cbranch(failed, error, ready)
            self.builder.position_at_end(error)
            cleanup = self._extern_cleanup_block(tuple(roots), target, tuple(acquired_leases))
            self._try_err_block = cleanup
            self._cpy_operand_cleanup_block = cleanup
            overflow = self.current_function.append_basic_block(self._fresh("encode.lease.overflow"))
            invalid = self.current_function.append_basic_block(self._fresh("encode.lease.invalid"))
            self.builder.cbranch(
                self.builder.icmp_signed("==", acquired, ir.Constant(_I64, -2)), overflow, invalid,
            )
            self.builder.position_at_end(overflow)
            self._emit_builtin_exception_and_branch(
                "OverflowError", "string encoding address lease overflow", span,
            )
            self.builder.position_at_end(invalid)
            self._emit_builtin_exception_and_branch(
                "RuntimeError", "string encoding requires a stable managed owner", span,
            )
            self.builder.position_at_end(ready)
            acquired_leases.append((root, acquired))
        cleanup = self._extern_cleanup_block(tuple(roots), target, tuple(acquired_leases))
        self._try_err_block = cleanup
        self._cpy_operand_cleanup_block = cleanup
        return acquired_leases

    def _encode_capture_result_root(self, result, label):
        # The one collector pins nothing, so an aliased result needs no prior
        # pin state from its operands (item 2 (d)).
        return self._extern_enter_root(result, True, label)

    def _emit_str_encode_call(self, expr: Call, recv: ir.Value):
        # Source-order evaluation and conversion are separate. Reloadable roots
        # retain borrowed values when an argument runs user code, mutates the
        # receiver binding, or aliases an earlier argument. The shared root
        # helper owns exactly one transfer.
        receiver = self._extern_enter_root(
            recv, self._owned_release_needed(recv, expr.func.obj), "encode.receiver"
        )
        roots = [receiver]
        encoding_root = None
        errors_root = None
        operands = []
        for index, operand in enumerate(expr.args):
            operands.append(("encoding" if index == 0 else "errors", operand))
        operands.extend(expr.kwargs)
        binding_error = clinic_keywords_error(
            "encode", ("encoding", "errors"), (), 0, 0, len(expr.args),
            [keyword for keyword, _operand in expr.kwargs],
        )
        previous = self._current_try_err_block()
        previous_cpy = getattr(self, "_cpy_operand_cleanup_block", None)
        target = previous if previous is not None else self._ensure_fn_err_exit()
        leases = []
        try:
            for key, operand in operands:
                cleanup = self._extern_cleanup_block(tuple(roots), target)
                self._try_err_block = cleanup
                self._cpy_operand_cleanup_block = cleanup
                value = self._emit_expr_with_cpy_operand_cleanup(
                    operand, (), as_pcc_object=True,
                )
                root = self._extern_enter_root(
                    value, self._owned_release_needed(value, operand), "encode.argument"
                )
                roots.append(root)
                if key == "encoding":
                    encoding_root = root
                elif key == "errors":
                    errors_root = root
            self._try_err_block = self._extern_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if binding_error:
                message = self._pooled_cstr_ptr(binding_error, ".encode.binding_error")
                exc = self.builder.call(
                    self.runtime["py_exc_new"], [ir.Constant(_I64, 3), message],
                    name=self._fresh("encode.binding.exc"),
                )
                self.builder.call(self.runtime["py_raise"], [exc])
                self._gc_release(exc)
                self._emit_post_call_err_check(expr.span)
                self._extern_release_roots(tuple(roots))
                return self._emit_none_literal()
            leases = self._encode_acquire_root_leases(roots, target, expr.span)
            encoding = ir.Constant(_CSTR, None)
            errors = ir.Constant(_CSTR, None)
            if encoding_root is not None:
                encoding = self._extern_load_root(encoding_root)
            if errors_root is not None:
                errors = self._extern_load_root(errors_root)
            result = self.builder.call(
                self.runtime["py_str_encode_with_encoding"],
                [self._extern_load_root(receiver), encoding, errors],
                name=self._fresh("str.encode"),
            )
            self._emit_post_call_err_check(expr.span)
            result_root = self._encode_capture_result_root(result, "encode.result")
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = previous_cpy
        release_failed = self._extern_release_foreign_leases(tuple(leases))
        self._extern_check_lease_cleanup(release_failed, tuple(roots) + (result_root,))
        self._extern_release_roots(tuple(roots))
        result = self._extern_take_root(result_root)
        self._note_owned_object_value(result)
        return result

    def _emit_owned_bytes_decode(self, expr, dynamic):
        """Keep decoder inputs owned and publish either branch before cleanup."""
        if self._has_unpacked_operands(expr.args, expr.kwargs):
            return None
        operands = []
        seen = set()
        if len(expr.args) > 2:
            raise NotImplementedError("bytes.decode() accepts at most encoding and errors")
        for index, operand in enumerate(expr.args):
            key = "encoding" if index == 0 else "errors"
            operands.append((key, operand))
            seen.add(key)
        for key, operand in expr.kwargs:
            if key not in ("encoding", "errors") or key in seen:
                raise NotImplementedError("bytes.decode() accepts at most encoding and errors")
            operands.append((key, operand))
            seen.add(key)
        return self._emit_owned_decode(expr, expr.func.obj, operands, dynamic)

    def _emit_owned_decode(self, expr, receiver_expr, operands, dynamic):
        """Decode ``receiver_expr`` with owned inputs into expr's output root.

        ``bytes.decode(...)`` and ``str(object, encoding[, errors])`` share it;
        only the method call has a dynamic receiver (``dynamic``).
        """
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("decode.result")
            roots.append(output)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(
                receiver_expr, "decode.receiver", later=tuple(operand for _, operand in operands))
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            generic_block = None
            done_block = None
            if dynamic:
                tag = self._slot_call_runtime_call("py_obj_type_tag", (receiver,), span=expr.span)
                is_bytes = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_BYTES))
                is_bytearray = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_BYTEARRAY))
                is_native = self.builder.or_(is_bytes, is_bytearray, name=self._fresh("decode.is_native"))
                native_block = self.current_function.append_basic_block(self._fresh("decode.native"))
                generic_block = self._append_unlikely_block("decode.generic")
                done_block = self.current_function.append_basic_block(self._fresh("decode.done"))
                self.builder.cbranch(is_native, native_block, generic_block)
                self.builder.position_at_end(native_block)

            branch_roots = list(roots)
            encoding = None
            errors = None
            for index, (key, operand) in enumerate(operands):
                value = self._emit_slot_call_read_operand(
                    operand, "decode." + key, tuple(later for _, later in operands[index + 1:]))
                branch_roots.append(value)
                self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                if key == "encoding":
                    encoding = value
                else:
                    errors = value
            if encoding is None:
                default_encoding = StrLit(span=expr.span, ty=StrType(name="str"), value="utf-8")
                encoding = self._emit_slot_call_read_operand(default_encoding, "decode.encoding.default")
                branch_roots.append(encoding)
                self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            if errors is None:
                default_errors = StrLit(span=expr.span, ty=StrType(name="str"), value="strict")
                errors = self._emit_slot_call_read_operand(default_errors, "decode.errors.default")
                branch_roots.append(errors)
                self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                "py_bytes_decode_with_encoding", (receiver, encoding, errors),
                result_slot=output, span=expr.span,
            )
            self._release_slot_call_roots(tuple(branch_roots[len(roots):]))
            if dynamic:
                self.builder.branch(done_block)
                self.builder.position_at_end(generic_block)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                positional, keywords = self._slot_call_split_operands(expr)
                self._release_slot_call_roots(self._emit_slot_generic_method_call(
                    receiver, "decode", expr.func.span, positional, keywords, output,
                    roots, target, "decode", expr.span,
                ))
                self.builder.branch(done_block)
                self.builder.position_at_end(done_block)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:] if sink is None else roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("decode.output"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _emit_bytes_decode_call(self, recv, receiver_expr, operands, span):
        if not self._owned_release_needed(recv, receiver_expr):
            recv = self._gc_retain(recv, name=self._fresh("decode.receiver.retain"))
        pinned = [(recv, True)]
        encoding = self._emit_str_literal("utf-8")
        errors = self._emit_str_literal("strict")
        for key, operand in operands:
            value = self._emit_expr_with_cpy_operand_cleanup(
                operand, (), pinned_pcc=tuple(pinned), as_pcc_object=True,
            )
            if not self._owned_release_needed(value, operand):
                value = self._gc_retain(value, name=self._fresh("decode.argument.retain"))
            pinned.append((value, True))
            if key == "encoding":
                encoding = value
            else:
                errors = value
        old_target = self._current_try_err_block()
        target = old_target if old_target is not None else self._ensure_fn_err_exit()
        self._try_err_block = self._make_cpy_operand_cleanup_block(
            (), (), target, "decode.error.cleanup", tuple(pinned),
        )
        try:
            result = self.builder.call(
                self.runtime["py_bytes_decode_with_encoding"],
                [recv, encoding, errors], name=self._fresh("bytes.decode"),
            )
            self._emit_post_call_err_check(span)
        finally:
            self._try_err_block = old_target
        self._note_owned_object_value(result)
        for value, _owned in pinned:
            self._gc_release(value)
        return result

    def _emit_str_tailmatch_range(self, expr: Call, recv: ir.Value):
        # Bounds invoke __index__ only after all call arguments are evaluated.
        arguments = []
        pinned = []
        for arg in expr.args:
            value = self._emit_expr_with_cpy_operand_cleanup(
                arg, (), pinned_pcc=tuple(pinned), as_object=True,
            )
            if not self._owned_release_needed(value, arg):
                value = self._gc_retain(value, name=self._fresh("str.tailmatch.retain"))
            arguments.append(value)
            pinned.append((value, True))
        old_target = self._current_try_err_block()
        target = old_target if old_target is not None else self._ensure_fn_err_exit()
        self._try_err_block = self._make_cpy_operand_cleanup_block(
            (), (), target, "str.tailmatch.cleanup", tuple(pinned),
        )
        try:
            start = self.builder.call(
                self.runtime["py_slice_index_i64"],
                [arguments[1], ir.Constant(_I64, 0)],
                name=self._fresh("str.tailmatch.start"),
            )
            self._emit_post_call_err_check(expr.span)
            end = ir.Constant(_I64, _STR_FIND_END_DEFAULT)
            if len(arguments) == 3:
                end = self.builder.call(self.runtime["py_slice_index_i64"],
                                        [arguments[2], end],
                                        name=self._fresh("str.tailmatch.end"))
                self._emit_post_call_err_check(expr.span)
            result = self.builder.call(
                self.runtime["py_str_tailmatch_range"],
                [recv, arguments[0], start, end,
                 ir.Constant(_I64, int(expr.func.name == "endswith"))],
                name=self._fresh("str.tailmatch.range"),
            )
            self._emit_post_call_err_check(expr.span)
        finally:
            self._try_err_block = old_target
        for value in arguments:
            self._gc_release(value)
        return self.builder.icmp_signed("!=", result, ir.Constant(_I64, 0),
                                        name=self._fresh("str.tailmatch.bit"))

    def _emit_owned_native_join_call(self, expr: Call):
        """Publish a native join result before releasing either input owner."""
        binary = isinstance(expr.func.obj.ty, (BytesType, ByteArrayType))
        runtime_name = "py_bytes_join" if binary else "py_str_join"
        label = "bytes.join" if binary else "str.join"
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(label + ".result")
            roots.append(output)
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            separator = self._emit_slot_call_operand(expr.func.obj, label + ".separator", later=expr.args)
            roots.append(separator)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            guard = None
            if not binary and not str_receiver_proven_exact(expr.func.obj):
                guard = self._slot_call_receiver_guard(
                    separator, (PY_TYPE_STR,), label, expr.span,
                )
            items = self._emit_slot_call_operand(expr.args[0], label + ".items", later=())
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots) + (items,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                runtime_name, (separator, items), result_slot=output, span=expr.span,
            )
            self._release_slot_call_roots((items,))
            if guard is not None:
                self._slot_call_receiver_generic_arm(
                    expr, guard, separator, output, roots, target, label,
                )
                self._slot_call_note_published(output)
            self._release_slot_call_roots((separator,))
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh(label + ".current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_native_str_join(self, recv: ir.Value, arg_expr: Expr, prefix: str):
        """Call ``py_str_join`` while its temporary sequence stays rooted.

        A list literal is unpinned when literal construction finishes.  The
        join runtime allocates the result before reading the elements again,
        so a sufficiently large result can run GC in that gap.  Keep the
        sequence pinned across the call, and keep the result pinned while the
        owned argument is released.
        """
        items = _str_method_arg(self, arg_expr)
        result = self.builder.call(
            self.runtime["py_str_join"],
            [recv, items],
            name=self._fresh(prefix + ".join"),
        )
        self._note_owned_object_value(result)
        self._gc_release_if_owned(items, arg_expr)
        return result

    def _emit_native_bytes_join(self, recv: ir.Value, arg_expr: Expr, prefix: str):
        """Call ``py_bytes_join`` with the same rooting discipline as str.join.

        Only statically typed bytes/bytearray receivers reach this helper;
        a DynType ``.join`` stays on the str path because the two names
        overlap and a runtime tag split is not owned here.
        """
        items = _str_method_arg(self, arg_expr)
        result = self.builder.call(
            self.runtime["py_bytes_join"],
            [recv, items],
            name=self._fresh(prefix + ".join"),
        )
        self._note_owned_object_value(result)
        self._gc_release_if_owned(items, arg_expr)
        self._emit_post_call_err_check(getattr(arg_expr, "span", None))
        return result

    def _native_dynamic_splitlines_operand(self, expr: Call):
        """A single native keepends argument which actually needs evaluation."""
        if expr.func.name != "splitlines" or self._has_unpacked_operands(expr.args, expr.kwargs):
            return None
        if len(expr.args) == 1 and not expr.kwargs:
            operand = expr.args[0]
        elif not expr.args and len(expr.kwargs) == 1 and expr.kwargs[0][0] == "keepends":
            operand = expr.kwargs[0][1]
        else:
            return None
        if (isinstance(operand, (BoolLit, IntLit))
                or self._expr_looks_cpython(expr.func.obj)
                or self._expr_looks_cpython(operand)):
            return None
        return operand

    def _emit_owned_splitlines_keepends(self, expr: Call, operand):
        """Capture receiver then argument once, and check its Python truth.

        Truth conversion can run arbitrary user code or raise. Retain both
        authoritative roots through conversion and the real splitlines call,
        publish the result before cleanup, and keep the selecting exception
        through error-path retirement. Constant/no-argument forms retain
        their existing fast lowering.
        """
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("str.splitlines.result")
            roots.append(output)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(
                expr.func.obj, "str.splitlines.receiver", later=(operand,))
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            guard = None
            if not str_receiver_proven_exact(expr.func.obj):
                guard = self._slot_call_receiver_guard(
                    receiver, (PY_TYPE_STR,), "str.splitlines", expr.span,
                )
            keepends = self._emit_slot_call_read_operand(operand, "str.splitlines.keepends")
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots) + (keepends,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            truth = self._slot_call_runtime_call("py_obj_truthy", (keepends,), span=operand.span)
            flag = self.builder.zext(
                self.builder.icmp_signed("!=", truth, ir.Constant(_I64, 0)),
                _I32, name=self._fresh("str.splitlines.flag"),
            )
            self._slot_call_runtime_call(
                "py_str_splitlines_keepends", (receiver,), result_slot=output,
                suffix_args=(flag,), span=expr.span,
            )
            self._release_slot_call_roots((keepends,))
            if guard is not None:
                self._slot_call_receiver_generic_arm(
                    expr, guard, receiver, output, roots, target, "str.splitlines",
                )
                self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:] if sink is None else roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("str.splitlines.output"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _extract_splitlines_keepends(self, expr: Call):
        """Return the ``keepends`` constant bool for a
        ``splitlines(True)`` / ``splitlines(keepends=…)`` call, or ``None``
        if the caller passed neither (the bare ``splitlines()`` form)."""
        # Positional: splitlines(True) / splitlines(0).
        if expr.args:
            v = expr.args[0]
            if isinstance(v, BoolLit):
                return bool(v.value)
            if isinstance(v, IntLit):
                return bool(v.value)
            # Valid single native nonconstant arguments were handled by the
            # owned evaluator before entering this legacy fallback.
            return True
        for key, v in expr.kwargs or ():
            if key == "keepends":
                if isinstance(v, BoolLit):
                    return bool(v.value)
                if isinstance(v, IntLit):
                    return bool(v.value)
                # Valid single native nonconstant arguments use the owned
                # evaluator before this legacy fallback.
                return True
        return None

    def _emit_owned_padding_method(self, expr):
        """Publish text/byte padding before retiring any input owner.

        Dynamic receivers need an actual type check: encode() and imported
        returns can lose their static bytes type, while user methods sharing
        these names must retain ordinary attribute lookup and call binding.
        """
        attr = expr.func
        if (attr.name not in ("ljust", "rjust") or len(expr.args) not in (1, 2)
                or expr.kwargs or self._has_unpacked_operands(expr.args, expr.kwargs)
                or self._expr_looks_cpython(attr.obj)):
            return None
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("padding.result")
            roots.append(output)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(attr.obj, "padding.receiver", later=expr.args)
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            # A str annotation admits a subclass instance, which binds its
            # own member like any non-text receiver.
            dynamic = isinstance(attr.obj.ty, DynType) or (
                isinstance(attr.obj.ty, StrType) and not str_receiver_proven_exact(attr.obj)
            )
            generic_block = None
            done_block = None
            byte_family = isinstance(attr.obj.ty, (BytesType, ByteArrayType))
            if dynamic:
                tag = self._slot_call_runtime_call("py_obj_type_tag", (receiver,), span=expr.span)
                is_bytes = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_BYTES))
                is_bytearray = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_BYTEARRAY))
                byte_family = self.builder.or_(is_bytes, is_bytearray)
                is_string = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_STR))
                is_native = self.builder.or_(byte_family, is_string)
                if len(expr.args) == 2:
                    # py_bytes_ljust/rjust do not validate a fill byte; the
                    # bytes type's own member does (py_bytes_members).
                    is_native = is_string
                    byte_family = ir.Constant(ir.IntType(1), 0)
                native_block = self.current_function.append_basic_block(self._fresh("padding.native"))
                generic_block = self._append_unlikely_block("padding.generic")
                done_block = self.current_function.append_basic_block(self._fresh("padding.done"))
                self.builder.cbranch(is_native, native_block, generic_block)
                self.builder.position_at_end(native_block)

            branch_roots = list(roots)
            operands = []
            for index, argument in enumerate(expr.args):
                operand = self._emit_slot_call_read_operand(argument, "padding.argument", expr.args[index + 1:])
                operands.append(operand)
                branch_roots.append(operand)
                self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            # Evaluate fill before __index__, just as ordinary Python calls do.
            # Each argument and the receiver remain independent owning roots.
            width = self.builder.call(
                self.runtime["py_index_i64_checked_slots"],
                [self._as_gc_ptr(operands[0])], name=self._fresh("padding.width"),
            )
            self._emit_post_call_err_check(expr.span)
            arguments = (receiver,)
            suffix = (width, ir.Constant(_CSTR, None))
            order = ()
            if len(operands) == 2:
                arguments = (receiver, operands[1])
                suffix = (width,)
                order = (0, 2, 1)
            if dynamic:
                bytes_block = self.current_function.append_basic_block(self._fresh("padding.bytes"))
                text_block = self.current_function.append_basic_block(self._fresh("padding.text"))
                ready_block = self.current_function.append_basic_block(self._fresh("padding.ready"))
                self.builder.cbranch(byte_family, bytes_block, text_block)
                self.builder.position_at_end(bytes_block)
                self._slot_call_runtime_call(
                    "py_bytes_" + attr.name, arguments, result_slot=output,
                    suffix_args=suffix, argument_order=order, span=expr.span,
                )
                self.builder.branch(ready_block)
                self.builder.position_at_end(text_block)
                self._slot_call_runtime_call(
                    "py_str_" + attr.name, arguments, result_slot=output,
                    suffix_args=suffix, argument_order=order, span=expr.span,
                )
                self.builder.branch(ready_block)
                self.builder.position_at_end(ready_block)
            else:
                self._slot_call_runtime_call(
                    ("py_bytes_" if byte_family else "py_str_") + attr.name,
                    arguments, result_slot=output, suffix_args=suffix,
                    argument_order=order, span=expr.span,
                )
            self._release_slot_call_roots(tuple(operands))
            if dynamic:
                self.builder.branch(done_block)
                self.builder.position_at_end(generic_block)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                positional, keywords = self._slot_call_split_operands(expr)
                self._release_slot_call_roots(self._emit_slot_generic_method_call(
                    receiver, attr.name, attr.span, positional, keywords, output,
                    roots, target, "padding", expr.span,
                ))
                self.builder.branch(done_block)
                self.builder.position_at_end(done_block)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:] if sink is None else roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("padding.output"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _emit_owned_strip_method(self, expr):
        """Dispatch strip through the actual text/byte family with rooted inputs.

        A dynamic binary read must retain its bytes result. Other receivers keep
        ordinary method lookup before argument evaluation, and None selects
        whitespace stripping without reading it as a character buffer.
        """
        attr = expr.func
        if (attr.name not in ("strip", "lstrip", "rstrip") or len(expr.args) > 1
                or expr.kwargs or self._has_unpacked_operands(expr.args, expr.kwargs)
                or self._expr_looks_cpython(attr.obj)):
            return None
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("strip.result")
            roots.append(output)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(attr.obj, "strip.receiver", later=expr.args)
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            dynamic = isinstance(attr.obj.ty, DynType) or (
                isinstance(attr.obj.ty, StrType) and not str_receiver_proven_exact(attr.obj)
            )
            generic_block = None
            done_block = None
            byte_family = isinstance(attr.obj.ty, (BytesType, ByteArrayType))
            if dynamic:
                tag = self._slot_call_runtime_call("py_obj_type_tag", (receiver,), span=expr.span)
                is_bytes = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_BYTES))
                is_bytearray = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_BYTEARRAY))
                byte_family = self.builder.or_(is_bytes, is_bytearray)
                is_string = self.builder.icmp_signed("==", tag, ir.Constant(_I64, PY_TYPE_STR))
                # Each family's helper runs only for operands its contract
                # proves; any other receiver binds its own member.
                if not text_method_operands_proven(expr, "bytes"):
                    byte_family = ir.Constant(_I1, 0)
                if not text_method_operands_proven(expr, "str"):
                    is_string = ir.Constant(_I1, 0)
                is_native = self.builder.or_(byte_family, is_string)
                native_block = self.current_function.append_basic_block(self._fresh("strip.native"))
                generic_block = self._append_unlikely_block("strip.generic")
                done_block = self.current_function.append_basic_block(self._fresh("strip.done"))
                self.builder.cbranch(is_native, native_block, generic_block)
                self.builder.position_at_end(native_block)

            branch_roots = list(roots)
            operands = []
            for index, argument in enumerate(expr.args):
                operand = self._emit_slot_call_read_operand(argument, "strip.argument", expr.args[index + 1:])
                operands.append(operand)
                branch_roots.append(operand)
                self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            if dynamic:
                bytes_block = self.current_function.append_basic_block(self._fresh("strip.bytes"))
                text_block = self.current_function.append_basic_block(self._fresh("strip.text"))
                ready_block = self.current_function.append_basic_block(self._fresh("strip.ready"))
                self.builder.cbranch(byte_family, bytes_block, text_block)
                native_branches = ((bytes_block, "py_bytes_"), (text_block, "py_str_"))
            else:
                native_branches = ((None, "py_bytes_" if byte_family else "py_str_"),)
            for native_block, prefix in native_branches:
                if native_block is not None:
                    self.builder.position_at_end(native_block)
                runtime_name = prefix + attr.name
                if not operands:
                    self._slot_call_runtime_call(
                        runtime_name, (receiver,), result_slot=output, span=expr.span,
                    )
                else:
                    chars = operands[0]
                    chars_tag = self._slot_call_runtime_call("py_obj_type_tag", (chars,), span=expr.span)
                    default_block = self.current_function.append_basic_block(self._fresh("strip.default"))
                    chars_block = self.current_function.append_basic_block(self._fresh("strip.chars"))
                    result_block = self.current_function.append_basic_block(self._fresh("strip.result"))
                    is_none = self.builder.icmp_signed("==", chars_tag, ir.Constant(_I64, PY_TYPE_NONE))
                    self.builder.cbranch(is_none, default_block, chars_block)
                    self.builder.position_at_end(default_block)
                    self._slot_call_runtime_call(
                        runtime_name, (receiver,), result_slot=output, span=expr.span,
                    )
                    self.builder.branch(result_block)
                    self.builder.position_at_end(chars_block)
                    if prefix == "py_bytes_":
                        valid_chars = self.builder.icmp_signed("==", chars_tag, ir.Constant(_I64, PY_TYPE_BYTES))
                        for tag_value in (PY_TYPE_BYTEARRAY, PY_TYPE_MEMORYVIEW):
                            matches = self.builder.icmp_signed("==", chars_tag, ir.Constant(_I64, tag_value))
                            valid_chars = self.builder.or_(valid_chars, matches)
                        message = "strip argument must be a bytes-like object or None"
                    else:
                        valid_chars = self.builder.icmp_signed("==", chars_tag, ir.Constant(_I64, PY_TYPE_STR))
                        message = "strip argument must be str or None"
                    valid_block = self.current_function.append_basic_block(self._fresh("strip.valid"))
                    invalid_block = self.current_function.append_basic_block(self._fresh("strip.invalid"))
                    self.builder.cbranch(valid_chars, valid_block, invalid_block)
                    self.builder.position_at_end(invalid_block)
                    self._emit_builtin_exception_and_branch("TypeError", message, expr.span)
                    self.builder.position_at_end(valid_block)
                    self._slot_call_runtime_call(
                        runtime_name + "_chars", (receiver, chars), result_slot=output, span=expr.span,
                    )
                    self.builder.branch(result_block)
                    self.builder.position_at_end(result_block)
                if dynamic:
                    self.builder.branch(ready_block)
            if dynamic:
                self.builder.position_at_end(ready_block)
            self._release_slot_call_roots(tuple(operands))
            if dynamic:
                self.builder.branch(done_block)
                self.builder.position_at_end(generic_block)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                positional, keywords = self._slot_call_split_operands(expr)
                self._release_slot_call_roots(self._emit_slot_generic_method_call(
                    receiver, attr.name, attr.span, positional, keywords, output,
                    roots, target, "strip", expr.span,
                ))
                self.builder.branch(done_block)
                self.builder.position_at_end(done_block)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:] if sink is None else roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("strip.output"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _maybe_emit_owned_str_result(self, expr):
        """Evaluate native string operands in roots and publish before cleanup.

        Only the explicit object-returning shapes below enter this producer.
        Scalar-returning, encoding, formatting, foreign and keyword binding
        routes keep their separate contracts.
        """
        attr = expr.func
        if expr.kwargs or self._has_unpacked_operands(expr.args, expr.kwargs):
            return None
        if self._expr_looks_cpython(attr.obj):
            return None
        name = attr.name
        if name in ("ljust", "rjust"):
            return self._emit_owned_padding_method(expr)
        if name in ("strip", "lstrip", "rstrip"):
            return self._emit_owned_strip_method(expr)
        runtime_name = None
        object_count = len(expr.args)
        scalar_index = -1
        null_separator = False
        if name in ("upper", "lower", "capitalize", "swapcase", "title", "casefold"):
            if expr.args:
                return None
            runtime_name = "py_str_" + name
        elif name == "zfill":
            if len(expr.args) != 1:
                return None
            runtime_name = "py_str_zfill"
            scalar_index = 0
            object_count = 0
        elif name in ("split", "rsplit"):
            if len(expr.args) > 2:
                return None
            runtime_name = "py_str_split"
            null_separator = not expr.args
            if name == "rsplit" and len(expr.args) == 1:
                # Overlapping matches depend on direction even without a limit.
                runtime_name = "py_str_rsplit_maxsplit"
            elif len(expr.args) == 2:
                runtime_name = "py_str_" + name + "_maxsplit"
                scalar_index = 1
                object_count = 1
        elif name == "replace":
            if len(expr.args) not in (2, 3):
                return None
            runtime_name = "py_str_replace"
            if len(expr.args) == 3:
                runtime_name += "_count"
                scalar_index = 2
                object_count = 2
        elif name in ("partition", "rpartition", "removeprefix", "removesuffix", "translate"):
            if len(expr.args) != 1:
                return None
            runtime_name = "py_str_" + name
        else:
            return None

        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("str.method.result")
            roots.append(output)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(attr.obj, "str.method.receiver", later=expr.args)
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            guard = None
            if not str_receiver_proven_exact(attr.obj):
                guard = self._slot_call_receiver_guard(
                    receiver, (PY_TYPE_STR,), "str.method", expr.span,
                )
            branch_roots = list(roots)
            arguments = [receiver]
            for index, argument in enumerate(expr.args):
                operand = self._emit_slot_call_read_operand(
                    argument, "str.method.argument", expr.args[index + 1:])
                branch_roots.append(operand)
                self._try_err_block = self._slot_call_cleanup_block(tuple(branch_roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                if index < object_count:
                    arguments.append(operand)
            suffix = ()
            if null_separator:
                suffix = (ir.Constant(_CSTR, None),)
            elif name == "rsplit" and scalar_index < 0:
                suffix = (ir.Constant(_I64, -1),)
            if scalar_index >= 0:
                # The checked conversion receives the actual owning argument
                # slot. Other arguments stay rooted while __index__ executes.
                scalar = self.builder.call(
                    self.runtime["py_index_i64_checked_slots"],
                    [self._as_gc_ptr(branch_roots[-1])],
                    name=self._fresh("str.method.index"),
                )
                self._emit_post_call_err_check(expr.span)
                suffix = (scalar,)
            self._slot_call_runtime_call(
                runtime_name, tuple(arguments), result_slot=output,
                suffix_args=suffix, span=expr.span,
            )
            self._release_slot_call_roots(tuple(branch_roots[len(roots):]))
            if guard is not None:
                self._slot_call_receiver_generic_arm(
                    expr, guard, receiver, output, roots, target, "str.method",
                )
                self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:] if sink is None else roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("str.method.output"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _emit_str_method_with_receiver(
        self, expr: Call, recv: ir.Value, dynamic: bool, keep_receiver_on_decline=False,
    ):
        """Call the native str method on an evaluated receiver, consuming it.

        Returns None for a call shape the native helpers do not take; no
        argument has been evaluated then. With ``keep_receiver_on_decline``
        the caller keeps the receiver's ownership for its own call."""
        if expr.func.name == "encode":
            return self._emit_str_encode_call(expr, recv)
        receiver_expr = expr.func.obj
        owned = self._owned_release_needed(recv, receiver_expr)
        retained = False
        # Borrowed locals need an independent owner when a later argument can
        # run user code and replace the original binding.
        if not owned and any(
            not isinstance(arg, (StrLit, IntLit, BoolLit, NoneLit))
            for arg in expr.args
        ):
            recv = self._gc_retain(recv, name=self._fresh("str.receiver.retain"))
            owned = True
            retained = True
        if not self._pcc_pointer_source_needs_pin(receiver_expr):
            owned = False
        old_pcc = self._current_try_err_block()
        old_cpy = getattr(self, "_cpy_operand_cleanup_block", None)
        if owned:
            pcc_target = old_pcc if old_pcc is not None else self._ensure_fn_err_exit()
            cpy_target = old_cpy if old_cpy is not None else pcc_target
            pcc_cleanup = self._make_cpy_operand_cleanup_block(
                (), (), pcc_target, "str.receiver.pcc.cleanup", ((recv, True),),
            )
            cpy_cleanup = pcc_cleanup
            if cpy_target is not pcc_target:
                cpy_cleanup = self._make_cpy_operand_cleanup_block(
                    (), (), cpy_target, "str.receiver.cpy.cleanup", ((recv, True),),
                )
            self._try_err_block = pcc_cleanup
            self._cpy_operand_cleanup_block = cpy_cleanup
        try:
            if dynamic:
                result = self._emit_dyn_str_method_body(expr, recv)
            else:
                result = self._emit_str_method_body(expr, recv)
        finally:
            self._try_err_block = old_pcc
            self._cpy_operand_cleanup_block = old_cpy
        if result is None and keep_receiver_on_decline:
            if retained and owned:
                self._gc_release(recv)
            return None
        result_is_object = result is not None and isinstance(result.type, ir.PointerType)
        root = None
        if result_is_object:
            self._note_owned_object_value(result)
            if owned:
                root = self._enter_container_temp_root(result, self._fresh("str.result"))
        if owned:
            self._gc_release(recv)
        if root is not None:
            result = self.builder.call(
                self.runtime["pcc_gc_load_ptr"],
                [ir.Constant(_CSTR, None), self._as_gc_ptr(root)],
                name=self._fresh("str.result.current"),
            )
            self._leave_container_temp_root(root)
            self._note_owned_object_value(result)
        return result

    def _maybe_emit_str_method_via_dyn(
        self,
        expr: Call,
    ) -> Optional[ir.Value]:
        """DynType receiver whose method name matches one of the
        pcc-native str helpers — dispatch through the same runtime
        entries used by the StrType fast path when the receiver is a str
        at run time. The name is no evidence of the type: a user class
        defines ``encode`` or ``join`` too, so every other receiver calls
        its own attribute."""
        attr = expr.func
        assert isinstance(attr, Attr)
        if attr.name not in _STR_METHOD_NATIVE:
            return None
        if attr.name == "find":
            # A dynamic receiver may be bytes/bytearray, a str subtype, or an
            # ordinary user object. Let normal method lookup bind its callable;
            # a method name alone is not evidence for the raw str layout.
            return None
        if self._has_unpacked_operands(expr.args, expr.kwargs):
            # The helpers take fixed operands; the generic method call binds
            # an unpacked argument list (``module.join(*parts)``).
            return None
        if not text_method_operands_proven(expr, "str"):
            # The helpers trust their operands. A call whose operands are not
            # proven binds the receiver's own member, which validates them.
            return None
        if isinstance(attr.obj.ty, (BytesType, ByteArrayType)):
            # A statically bytes/bytearray receiver must NOT be forced onto the
            # StrType fast path: py_str_upper on a bytearray reads the raw bytes
            # as a string (e.g. ``bytearray(b"abz").upper()`` -> garbage). Bail
            # so the precise bytes branch (py_bytes_*) in
            # method_call_expression_lowering handles it.
            return None
        # Encode owns encoding/errors binding, including invalid keywords.
        # Other string helpers keep their established keyword contracts.
        if expr.kwargs and not (
            (attr.name == "splitlines" and self._kwargs_are_only_keepends(expr.kwargs))
            or attr.name == "encode"
        ):
            return None
        dynamic_keepends = self._native_dynamic_splitlines_operand(expr)
        if dynamic_keepends is not None:
            return self._emit_owned_splitlines_keepends(expr, dynamic_keepends)
        owned_result = self._maybe_emit_owned_str_result(expr)
        if owned_result is not None:
            return owned_result
        if (attr.name == "join" and len(expr.args) == 1
                and not self._expr_looks_cpython(attr.obj)):
            return self._emit_owned_native_join_call(expr)
        # Re-use the StrType fast path by recovering the StrType
        # marshal for the receiver. The dyn value is already a
        # PyObject*; marshal_to_object is a no-op when it already
        # is.
        # Build an expr clone whose obj.ty is StrType so the
        # existing helper's type checks line up. Because ``expr`` is
        # a frozen dataclass we go directly to the dispatch using
        # the same implementation inlined here.
        name = attr.name
        recv = self._emit_expr(attr.obj)
        if recv in self._cpy_values:
            recv = self.builder.call(
                self.runtime["py_cpy_to_pcc_obj"],
                [recv],
                name=self._fresh(f"cpy.str.{name}.recv"),
            )
            self._note_owned_object_value(recv)
        # Guard against a native-scalar Dyn payload (i1 from a short-
        # circuit ``or``, i64 from an unboxed attribute read, etc.).
        # Box to PyObject* before passing to the py_str_* helpers
        # which all expect a pointer operand.
        if not isinstance(recv.type, ir.PointerType):
            recv = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                recv,
                attr.obj.ty,
            )

        if isinstance(attr.obj.ty, StrType):
            if str_receiver_proven_exact(attr.obj):
                return self._emit_str_method_with_receiver(expr, recv, True)
            return self._emit_typed_method_with_receiver_guard(
                expr, recv, (PY_TYPE_STR,),
                lambda value: self._emit_str_method_with_receiver(expr, value, True, True),
                "str." + name,
            )
        receiver_tags = (PY_TYPE_STR,)
        if name in _STRINGLIKE_PREDICATES and not expr.args:
            # These runtime helpers read bytes and bytearray payloads too.
            # startswith/endswith do not check a bytes receiver's prefix
            # type; its type's own member does (py_bytes_members).
            receiver_tags = (PY_TYPE_STR, PY_TYPE_BYTES, PY_TYPE_BYTEARRAY)
        return self._emit_dyn_method_with_receiver_guard(
            expr, recv, receiver_tags,
            lambda value: self._emit_str_method_with_receiver(expr, value, True, True),
            "dyn.str." + name,
        )

    def _emit_dyn_str_method_body(self, expr: Call, recv: ir.Value):
        attr = expr.func
        name = attr.name
        if (
            name
            in (
                "upper",
                "lower",
                "capitalize",
                "swapcase",
                "title",
                "casefold",
                "strip",
                "lstrip",
                "rstrip",
            )
            and not expr.args
        ):
            fn = {
                "upper": "py_str_upper",
                "lower": "py_str_lower",
                "capitalize": "py_str_capitalize",
                "swapcase": "py_str_swapcase",
                "title": "py_str_title",
                "casefold": "py_str_casefold",
                "strip": "py_str_strip",
                "lstrip": "py_str_lstrip",
                "rstrip": "py_str_rstrip",
            }[name]
            return self.builder.call(
                self.runtime[fn],
                [recv],
                name=self._fresh(f"dyn.str.{name}"),
            )
        if name in ("strip", "lstrip", "rstrip") and len(expr.args) == 1:
            fn = {
                "strip": "py_str_strip_chars",
                "lstrip": "py_str_lstrip_chars",
                "rstrip": "py_str_rstrip_chars",
            }[name]
            return self.builder.call(
                self.runtime[fn],
                [recv, _str_method_arg(self, expr.args[0])],
                name=self._fresh(f"dyn.str.{name}.chars"),
            )
        if name == "count" and 1 <= len(expr.args) <= 3:
            if len(expr.args) >= 2:
                start_obj = self._emit_as_object(expr.args[1])
                end_obj = (
                    self._emit_as_object(expr.args[2])
                    if len(expr.args) == 3
                    else self._emit_none_literal()
                )
                return self.builder.call(
                    self.runtime["py_str_count_range"],
                    [recv, _str_method_arg(self, expr.args[0]), start_obj, end_obj],
                    name=self._fresh("dyn.str.count.range"),
                )
            return self.builder.call(
                self.runtime["py_str_count"],
                [recv, _str_method_arg(self, expr.args[0])],
                name=self._fresh("dyn.str.count"),
            )
        if (
            name
            in (
                "isdigit",
                "isalpha",
                "isspace",
                "isalnum",
                "isupper",
                "islower",
                "isascii",
                "isidentifier",
                "isprintable",
                "isnumeric",
                "isdecimal",
                "istitle",
            )
            and not expr.args
        ):
            fn = {
                "isdigit": "py_str_isdigit",
                "isalpha": "py_str_isalpha",
                "isspace": "py_str_isspace",
                "isalnum": "py_str_isalnum",
                "isupper": "py_str_isupper",
                "islower": "py_str_islower",
                "isascii": "py_str_isascii",
                "isidentifier": "py_str_isidentifier",
                "isprintable": "py_str_isprintable",
                "isnumeric": "py_str_isnumeric",
                "isdecimal": "py_str_isdecimal",
                "istitle": "py_str_istitle",
            }[name]
            i64v = self.builder.call(
                self.runtime[fn],
                [recv],
                name=self._fresh(f"dyn.str.{name}"),
            )
            return self.builder.icmp_signed(
                "!=",
                i64v,
                ir.Constant(_I64, 0),
                name=self._fresh(f"dyn.str.{name}.i1"),
            )
        if name == "splitlines" and len(expr.args) <= 1:
            keepends = self._extract_splitlines_keepends(expr)
            if keepends is None:
                return self.builder.call(
                    self.runtime["py_str_splitlines"],
                    [recv],
                    name=self._fresh("dyn.str.splitlines"),
                )
            return self.builder.call(
                self.runtime["py_str_splitlines_keepends"],
                [recv, ir.Constant(_I32, 1 if keepends else 0)],
                name=self._fresh("dyn.str.splitlines.keepends"),
            )
        if name == "split" and len(expr.args) <= 2:
            # ``split()`` with no args splits on whitespace — pass
            # NULL PyObject* to the runtime sep arg, which switches
            # py_str_split to the whitespace path.
            if expr.args:
                sep = _str_method_arg(self, expr.args[0])
            else:
                sep = ir.Constant(_CSTR, None)
            if len(expr.args) == 2:
                maxsplit = self._emit_expr_as_i64(expr.args[1])
                return self.builder.call(
                    self.runtime["py_str_split_maxsplit"],
                    [recv, sep, maxsplit],
                    name=self._fresh("dyn.str.split.maxsplit"),
                )
            return self.builder.call(
                self.runtime["py_str_split"],
                [recv, sep],
                name=self._fresh("dyn.str.split"),
            )
        if name == "rsplit" and len(expr.args) <= 2:
            if not expr.args:
                # rsplit() with no args == split() with no args: whitespace
                # split, no limit -> identical parts in identical order.
                return self.builder.call(
                    self.runtime["py_str_split"],
                    [recv, ir.Constant(_CSTR, None)],
                    name=self._fresh("dyn.str.rsplit.ws"),
                )
            sep = _str_method_arg(self, expr.args[0])
            maxsplit = (self._emit_expr_as_i64(expr.args[1]) if len(expr.args) == 2
                        else ir.Constant(_I64, -1))
            return self.builder.call(
                self.runtime["py_str_rsplit_maxsplit"],
                [recv, sep, maxsplit],
                name=self._fresh("dyn.str.rsplit"),
            )
        if name in ("removeprefix", "removesuffix") and len(expr.args) == 1:
            arg = _str_method_arg(self, expr.args[0])
            fn = (
                "py_str_removeprefix"
                if name == "removeprefix"
                else "py_str_removesuffix"
            )
            return self.builder.call(
                self.runtime[fn],
                [recv, arg],
                name=self._fresh("dyn.str." + name),
            )
        if name == "partition" and len(expr.args) == 1:
            sep = _str_method_arg(self, expr.args[0])
            return self.builder.call(
                self.runtime["py_str_partition"],
                [recv, sep],
                name=self._fresh("dyn.str.partition"),
            )
        if name == "rpartition" and len(expr.args) == 1:
            sep = _str_method_arg(self, expr.args[0])
            return self.builder.call(
                self.runtime["py_str_rpartition"],
                [recv, sep],
                name=self._fresh("dyn.str.rpartition"),
            )
        if name == "translate" and len(expr.args) == 1:
            table = self._emit_as_object(expr.args[0])
            return self.builder.call(
                self.runtime["py_str_translate"],
                [recv, table],
                name=self._fresh("dyn.str.translate"),
            )
        if name in ("rjust", "ljust", "center") and 1 <= len(expr.args) <= 2:
            width = self._emit_expr_as_i64(expr.args[0])
            if len(expr.args) == 2:
                fill = _str_method_arg(self, expr.args[1])
            else:
                fill = ir.Constant(_CSTR, None)
            justfn = {
                "rjust": "py_str_rjust",
                "ljust": "py_str_ljust",
                "center": "py_str_center",
            }[name]
            return self.builder.call(
                self.runtime[justfn],
                [recv, width, fill],
                name=self._fresh("dyn.str." + name),
            )
        if name == "zfill" and len(expr.args) == 1:
            width = self._emit_expr_as_i64(expr.args[0])
            return self.builder.call(
                self.runtime["py_str_zfill"],
                [recv, width],
                name=self._fresh("dyn.str.zfill"),
            )
        if name == "expandtabs" and len(expr.args) <= 1 and not expr.kwargs:
            if expr.args:
                tabsize = self._emit_expr_as_i64(expr.args[0])
            else:
                tabsize = ir.Constant(_I64, 8)
            return self.builder.call(
                self.runtime["py_str_expandtabs"],
                [recv, tabsize],
                name=self._fresh("dyn.str.expandtabs"),
            )
        if name == "join" and len(expr.args) == 1:
            return self._emit_native_str_join(recv, expr.args[0], "dyn.str")
        if name == "replace" and len(expr.args) == 2:
            return self.builder.call(
                self.runtime["py_str_replace"],
                [
                    recv,
                    _str_method_arg(self, expr.args[0]),
                    _str_method_arg(self, expr.args[1]),
                ],
                name=self._fresh("dyn.str.replace"),
            )
        if name == "replace" and len(expr.args) == 3:
            maxreplace = self._emit_expr_as_i64(expr.args[2])
            return self.builder.call(
                self.runtime["py_str_replace_count"],
                [
                    recv,
                    _str_method_arg(self, expr.args[0]),
                    _str_method_arg(self, expr.args[1]),
                    maxreplace,
                ],
                name=self._fresh("dyn.str.replace.count"),
            )
        if name == "find" and len(expr.args) == 1:
            return self.builder.call(
                self.runtime["py_str_find"],
                [recv, _str_method_arg(self, expr.args[0])],
                name=self._fresh("dyn.str.find"),
            )
        if name in ("find", "rfind") and 2 <= len(expr.args) <= 3 and not expr.kwargs:
            fn = "py_str_find_range" if name == "find" else "py_str_rfind_range"
            needle = _str_method_arg(self, expr.args[0])
            start, end = _str_find_range_bounds(self, expr)
            return self.builder.call(
                self.runtime[fn],
                [recv, needle, start, end],
                name=self._fresh(f"dyn.str.{name}.range"),
            )
        if name in ("index", "rindex") and len(expr.args) == 1:
            idx_fn = "py_str_index_of" if name == "index" else "py_str_rindex_of"
            res = self.builder.call(
                self.runtime[idx_fn],
                [recv, _str_method_arg(self, expr.args[0])],
                name=self._fresh(f"dyn.str.{name}"),
            )
            # index/rindex raise ValueError when the substring is absent;
            # emit the post-call error check so a surrounding try/except can
            # catch it (mirrors subscript_lowering).
            self._emit_post_call_err_check(getattr(expr, "span", None))
            return res
        if name in ("index", "rindex") and 2 <= len(expr.args) <= 3 and not expr.kwargs:
            idx_fn = (
                "py_str_index_of_range" if name == "index" else "py_str_rindex_of_range"
            )
            needle = _str_method_arg(self, expr.args[0])
            start, end = _str_find_range_bounds(self, expr)
            res = self.builder.call(
                self.runtime[idx_fn],
                [recv, needle, start, end],
                name=self._fresh(f"dyn.str.{name}.range"),
            )
            self._emit_post_call_err_check(getattr(expr, "span", None))
            return res
        if name == "rfind" and len(expr.args) == 1:
            return self.builder.call(
                self.runtime["py_str_rfind"],
                [recv, _str_method_arg(self, expr.args[0])],
                name=self._fresh("dyn.str.rfind"),
            )
        if name in ("startswith", "endswith") and 2 <= len(expr.args) <= 3:
            return self._emit_str_tailmatch_range(expr, recv)
        if name in ("startswith", "endswith") and len(expr.args) == 1:
            fn = {"startswith": "py_str_startswith", "endswith": "py_str_endswith"}[
                name
            ]
            prefix = _str_method_arg(self, expr.args[0])
            i32v = self.builder.call(
                self.runtime[fn],
                [recv, prefix],
                name=self._fresh(f"dyn.str.{name}"),
            )
            if not isinstance(expr.args[0], StrLit):
                self._gc_release_if_owned(prefix, expr.args[0])
            return self.builder.icmp_signed(
                "!=",
                i32v,
                ir.Constant(_I32, 0),
                name=self._fresh(f"dyn.str.{name}.i1"),
            )
        return None

    def _maybe_emit_bytes_method_via_dyn(
        self,
        expr: Call,
    ) -> Optional[ir.Value]:
        """DynType receiver whose method name matches a pcc-native bytes
        helper. This is the bytes analogue of ``_maybe_emit_str_method_via_dyn``:
        it keeps common call chains like ``subprocess.check_output(...).decode()``
        on the no-libpython path after the producer returns a PyObject*."""
        attr = expr.func
        assert isinstance(attr, Attr)
        name = attr.name
        if name not in _BYTES_METHOD_NATIVE:
            return None
        if self._has_unpacked_operands(expr.args, expr.kwargs):
            # As for str: an unpacked argument list needs the generic call.
            return None
        if not text_method_operands_proven(expr, "bytes"):
            # As for str: unproven operands bind the receiver's own member.
            return None
        if name in ("replace", "translate", "upper"):
            # These names overlap with str helpers. With a DynType
            # receiver, choosing the bytes helper first sends ordinary
            # dynamic strings such as parser token text into
            # py_bytes_replace/upper/translate and raises a bogus
            # bytes-like TypeError. Statically typed bytes/bytearray
            # calls still use the precise bytes branch in
            # method_call_expression_lowering.
            return None
        if name == "decode":
            # bytes.decode binds encoding and errors. Any other call shape on
            # a receiver of unknown type is that receiver's own method, such
            # as ``tokenizer.decode(prev, token)`` with three arguments.
            bound = len(expr.args) <= 2
            seen = ("encoding", "errors")[:len(expr.args)]
            for key, _value in expr.kwargs:
                if key not in ("encoding", "errors") or key in seen:
                    bound = False
                seen = seen + (key,)
            if not bound:
                return None
        if name == "hex" and (expr.args or expr.kwargs or self._expr_looks_cpython(attr.obj)):
            # Nothing is evaluated yet; the receiver's own attribute answers.
            return None
        if name == "decode" and not self._expr_looks_cpython(attr.obj):
            owned = self._emit_owned_bytes_decode(expr, True)
            if owned is not None:
                return owned
        if name == "hex":
            receiver_tags = ()
            if not isinstance(attr.obj.ty, (BytesType, ByteArrayType)):
                receiver_tags = (PY_TYPE_BYTES, PY_TYPE_BYTEARRAY)
            return self._emit_owned_unary_runtime_call(expr, "py_bytes_hex", receiver_tags)
        recv = self._emit_expr(attr.obj)
        if recv in self._cpy_values:
            recv = self.builder.call(
                self.runtime["py_cpy_to_pcc_obj"],
                [recv],
                name=self._fresh(f"cpy.bytes.{name}.recv"),
            )
        if not isinstance(recv.type, ir.PointerType):
            recv = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                recv,
                attr.obj.ty,
            )
        if name == "decode":
            encoding_arg = None
            errors_arg = None
            ok = True
            if len(expr.args) >= 1:
                encoding_arg = expr.args[0]
            if len(expr.args) >= 2:
                errors_arg = expr.args[1]
            if len(expr.args) > 2:
                ok = False
            for kname, kval in expr.kwargs or ():
                if kname == "encoding" and encoding_arg is None:
                    encoding_arg = kval
                elif kname == "errors" and errors_arg is None:
                    errors_arg = kval
                else:
                    ok = False
            if not ok:
                raise NotImplementedError(
                    "bytes.decode() accepts at most encoding and errors"
                )
            # A DynType receiver is not proof of bytes. Method names overlap
            # user classes (notably JSONDecoder.decode), so preserve Python
            # dispatch with a runtime tag guard and a generic getattr/call
            # slow path. Statically typed bytes still use the direct branch in
            # MethodCallExpressionLoweringMixin.
            tag = self.builder.call(
                self.runtime["py_obj_type_tag"],
                [recv],
                name=self._fresh("dyn.bytes.decode.tag"),
            )
            is_bytes = self.builder.icmp_signed(
                "==",
                tag,
                ir.Constant(_I64, PY_TYPE_BYTES),
                name=self._fresh("dyn.bytes.decode.is_bytes"),
            )
            is_bytearray = self.builder.icmp_signed(
                "==",
                tag,
                ir.Constant(_I64, PY_TYPE_BYTEARRAY),
                name=self._fresh("dyn.bytes.decode.is_bytearray"),
            )
            is_bytes_like = self.builder.or_(
                is_bytes,
                is_bytearray,
                name=self._fresh("dyn.bytes.decode.is_bytes_like"),
            )
            parent_fn = self.current_function
            bytes_bb = parent_fn.append_basic_block(
                name=self._fresh("dyn.bytes.decode.bytes")
            )
            object_bb = parent_fn.append_basic_block(
                name=self._fresh("dyn.bytes.decode.object")
            )
            end_bb = parent_fn.append_basic_block(
                name=self._fresh("dyn.bytes.decode.end")
            )
            self.builder.cbranch(is_bytes_like, bytes_bb, object_bb)

            self.builder.position_at_end(bytes_bb)
            operands = []
            if expr.args:
                operands.append(("encoding", expr.args[0]))
            if len(expr.args) == 2:
                operands.append(("errors", expr.args[1]))
            operands.extend(expr.kwargs)
            bytes_result = self._emit_bytes_decode_call(recv, attr.obj, operands, expr.span)
            self.builder.branch(end_bb)
            bytes_exit = self.builder.block

            self.builder.position_at_end(object_bb)
            # Any other receiver takes the attribute protocol: a missing
            # attribute raises AttributeError, and a plain class function is
            # loaded with the receiver as its self rather than bound.
            object_result = self._emit_generic_dyn_method_call_on_value(
                recv, "decode", expr,
            )
            self.builder.branch(end_bb)
            object_exit = self.builder.block

            self.builder.position_at_end(end_bb)
            result = self.builder.phi(
                _CSTR,
                name=self._fresh("dyn.decode.result"),
            )
            result.add_incoming(bytes_result, bytes_exit)
            result.add_incoming(object_result, object_exit)
            self._note_owned_object_value(result)
            return result
        if name == "hex" and not expr.args and not expr.kwargs:
            return self.builder.call(
                self.runtime["py_bytes_hex"],
                [recv],
                name=self._fresh("dyn.bytes.hex"),
            )
        if name == "upper" and not expr.args and not expr.kwargs:
            return self.builder.call(
                self.runtime["py_bytes_upper"],
                [recv],
                name=self._fresh("dyn.bytes.upper"),
            )
        if name == "translate" and len(expr.args) == 1 and not expr.kwargs:
            table = self._emit_as_object(expr.args[0])
            result = self.builder.call(
                self.runtime["py_bytes_translate"],
                [recv, table],
                name=self._fresh("dyn.bytes.translate"),
            )
            self._emit_post_call_err_check(getattr(expr, "span", None))
            return result
        if name == "replace" and len(expr.args) == 2 and not expr.kwargs:
            old_obj = self._emit_as_object(expr.args[0])
            new_obj = self._emit_as_object(expr.args[1])
            result = self.builder.call(
                self.runtime["py_bytes_replace"],
                [recv, old_obj, new_obj],
                name=self._fresh("dyn.bytes.replace"),
            )
            self._emit_post_call_err_check(getattr(expr, "span", None))
            return result
        return None

    def _maybe_emit_str_method(
        self,
        expr: Call,
    ) -> Optional[ir.Value]:
        """Dispatch selected ``str`` methods via the pcc str runtime."""
        attr = expr.func
        assert isinstance(attr, Attr)
        if attr.name == "encode" and self._has_unpacked_operands(expr.args, expr.kwargs):
            return None
        if expr.kwargs and not (
            (attr.name == "splitlines" and self._kwargs_are_only_keepends(expr.kwargs))
            or attr.name in ("format", "encode")
        ):
            return None
        dynamic_keepends = self._native_dynamic_splitlines_operand(expr)
        if dynamic_keepends is not None:
            return self._emit_owned_splitlines_keepends(expr, dynamic_keepends)
        owned_result = self._maybe_emit_owned_str_result(expr)
        if owned_result is not None:
            return owned_result
        if (attr.name == "join" and len(expr.args) == 1
                and not self._expr_looks_cpython(attr.obj)):
            return self._emit_owned_native_join_call(expr)
        name = attr.name
        recv = self._emit_expr(attr.obj)
        if recv in self._cpy_values:
            recv = self.builder.call(
                self.runtime["py_cpy_to_pcc_obj"],
                [recv],
                name=self._fresh(f"cpy.str.{name}.recv"),
            )
            self._note_owned_object_value(recv)
        # Receiver may be a non-pointer when it came from an ``or``
        # / ``and`` phi that ended at i1 / i64. Box to PyObject* so
        # the py_str_* runtime sees a proper pcc string.
        if not isinstance(recv.type, ir.PointerType):
            recv = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                recv,
                attr.obj.ty,
            )

        if str_receiver_proven_exact(attr.obj):
            return self._emit_str_method_with_receiver(expr, recv, False)
        return self._emit_typed_method_with_receiver_guard(
            expr, recv, (PY_TYPE_STR,),
            lambda value: self._emit_str_method_with_receiver(expr, value, False, True),
            "str." + name,
        )

    def _emit_str_method_body(self, expr: Call, recv: ir.Value):
        attr = expr.func
        name = attr.name
        if name in ("format", "format_map"):
            return self._maybe_emit_literal_str_format(expr)
        if (
            name
            in (
                "upper",
                "lower",
                "capitalize",
                "swapcase",
                "title",
                "casefold",
                "strip",
                "lstrip",
                "rstrip",
            )
            and not expr.args
        ):
            fn = {
                "upper": "py_str_upper",
                "lower": "py_str_lower",
                "capitalize": "py_str_capitalize",
                "swapcase": "py_str_swapcase",
                "title": "py_str_title",
                "casefold": "py_str_casefold",
                "strip": "py_str_strip",
                "lstrip": "py_str_lstrip",
                "rstrip": "py_str_rstrip",
            }[name]
            return self.builder.call(
                self.runtime[fn],
                [recv],
                name=self._fresh(f"str.{name}"),
            )
        if name in ("strip", "lstrip", "rstrip") and len(expr.args) == 1:
            fn = {
                "strip": "py_str_strip_chars",
                "lstrip": "py_str_lstrip_chars",
                "rstrip": "py_str_rstrip_chars",
            }[name]
            return self.builder.call(
                self.runtime[fn],
                [recv, _str_method_arg(self, expr.args[0])],
                name=self._fresh(f"str.{name}.chars"),
            )
        if name == "count" and 1 <= len(expr.args) <= 3:
            if len(expr.args) >= 2:
                start_obj = self._emit_as_object(expr.args[1])
                end_obj = (
                    self._emit_as_object(expr.args[2])
                    if len(expr.args) == 3
                    else self._emit_none_literal()
                )
                return self.builder.call(
                    self.runtime["py_str_count_range"],
                    [recv, _str_method_arg(self, expr.args[0]), start_obj, end_obj],
                    name=self._fresh("str.count.range"),
                )
            return self.builder.call(
                self.runtime["py_str_count"],
                [recv, _str_method_arg(self, expr.args[0])],
                name=self._fresh("str.count"),
            )
        if (
            name
            in (
                "isdigit",
                "isalpha",
                "isspace",
                "isalnum",
                "isupper",
                "islower",
                "isascii",
                "isidentifier",
                "isprintable",
                "isnumeric",
                "isdecimal",
                "istitle",
            )
            and not expr.args
        ):
            fn = {
                "isdigit": "py_str_isdigit",
                "isalpha": "py_str_isalpha",
                "isspace": "py_str_isspace",
                "isalnum": "py_str_isalnum",
                "isupper": "py_str_isupper",
                "islower": "py_str_islower",
                "isascii": "py_str_isascii",
                "isidentifier": "py_str_isidentifier",
                "isprintable": "py_str_isprintable",
                "isnumeric": "py_str_isnumeric",
                "isdecimal": "py_str_isdecimal",
                "istitle": "py_str_istitle",
            }[name]
            i64v = self.builder.call(
                self.runtime[fn],
                [recv],
                name=self._fresh(f"str.{name}"),
            )
            return self.builder.icmp_signed(
                "!=",
                i64v,
                ir.Constant(_I64, 0),
                name=self._fresh(f"str.{name}.i1"),
            )
        if name == "splitlines" and len(expr.args) <= 1:
            keepends = self._extract_splitlines_keepends(expr)
            if keepends is None:
                return self.builder.call(
                    self.runtime["py_str_splitlines"],
                    [recv],
                    name=self._fresh("str.splitlines"),
                )
            return self.builder.call(
                self.runtime["py_str_splitlines_keepends"],
                [recv, ir.Constant(_I32, 1 if keepends else 0)],
                name=self._fresh("str.splitlines.keepends"),
            )
        if name == "split":
            if len(expr.args) > 2:
                return None
            if expr.args:
                sep = _str_method_arg(self, expr.args[0])
            else:
                sep = ir.Constant(_CSTR, None)
            if len(expr.args) == 2:
                maxsplit = self._emit_expr_as_i64(expr.args[1])
                return self.builder.call(
                    self.runtime["py_str_split_maxsplit"],
                    [recv, sep, maxsplit],
                    name=self._fresh("str.split.maxsplit"),
                )
            return self.builder.call(
                self.runtime["py_str_split"],
                [recv, sep],
                name=self._fresh("str.split"),
            )
        if name == "rsplit" and len(expr.args) <= 2:
            if not expr.args:
                # rsplit() with no args == split() with no args: whitespace
                # split, no limit -> identical parts in identical order.
                return self.builder.call(
                    self.runtime["py_str_split"],
                    [recv, ir.Constant(_CSTR, None)],
                    name=self._fresh("str.rsplit.ws"),
                )
            sep = _str_method_arg(self, expr.args[0])
            maxsplit = (self._emit_expr_as_i64(expr.args[1]) if len(expr.args) == 2
                        else ir.Constant(_I64, -1))
            return self.builder.call(
                self.runtime["py_str_rsplit_maxsplit"],
                [recv, sep, maxsplit],
                name=self._fresh("str.rsplit"),
            )
        if name in ("removeprefix", "removesuffix") and len(expr.args) == 1:
            arg = _str_method_arg(self, expr.args[0])
            fn = (
                "py_str_removeprefix"
                if name == "removeprefix"
                else "py_str_removesuffix"
            )
            return self.builder.call(
                self.runtime[fn],
                [recv, arg],
                name=self._fresh("str." + name),
            )
        if name == "partition" and len(expr.args) == 1:
            sep = _str_method_arg(self, expr.args[0])
            return self.builder.call(
                self.runtime["py_str_partition"],
                [recv, sep],
                name=self._fresh("str.partition"),
            )
        if name == "rpartition" and len(expr.args) == 1:
            sep = _str_method_arg(self, expr.args[0])
            return self.builder.call(
                self.runtime["py_str_rpartition"],
                [recv, sep],
                name=self._fresh("str.rpartition"),
            )
        if name == "translate" and len(expr.args) == 1:
            table = self._emit_as_object(expr.args[0])
            return self.builder.call(
                self.runtime["py_str_translate"],
                [recv, table],
                name=self._fresh("str.translate"),
            )
        if name in ("rjust", "ljust", "center") and 1 <= len(expr.args) <= 2:
            width = self._emit_expr_as_i64(expr.args[0])
            if len(expr.args) == 2:
                fill = _str_method_arg(self, expr.args[1])
            else:
                fill = ir.Constant(_CSTR, None)
            justfn = {
                "rjust": "py_str_rjust",
                "ljust": "py_str_ljust",
                "center": "py_str_center",
            }[name]
            return self.builder.call(
                self.runtime[justfn],
                [recv, width, fill],
                name=self._fresh("str." + name),
            )
        if name == "zfill" and len(expr.args) == 1:
            width = self._emit_expr_as_i64(expr.args[0])
            return self.builder.call(
                self.runtime["py_str_zfill"],
                [recv, width],
                name=self._fresh("str.zfill"),
            )
        if name == "expandtabs" and len(expr.args) <= 1 and not expr.kwargs:
            if expr.args:
                tabsize = self._emit_expr_as_i64(expr.args[0])
            else:
                tabsize = ir.Constant(_I64, 8)
            return self.builder.call(
                self.runtime["py_str_expandtabs"],
                [recv, tabsize],
                name=self._fresh("str.expandtabs"),
            )
        if name == "join":
            if len(expr.args) != 1:
                return None
            return self._emit_native_str_join(recv, expr.args[0], "str")
        if name == "replace":
            if len(expr.args) == 2:
                return self.builder.call(
                    self.runtime["py_str_replace"],
                    [
                        recv,
                        _str_method_arg(self, expr.args[0]),
                        _str_method_arg(self, expr.args[1]),
                    ],
                    name=self._fresh("str.replace"),
                )
            if len(expr.args) == 3:
                maxreplace = self._emit_expr_as_i64(expr.args[2])
                return self.builder.call(
                    self.runtime["py_str_replace_count"],
                    [
                        recv,
                        _str_method_arg(self, expr.args[0]),
                        _str_method_arg(self, expr.args[1]),
                        maxreplace,
                    ],
                    name=self._fresh("str.replace.count"),
                )
            return None
        if name in ("find", "rfind"):
            if expr.kwargs or not (1 <= len(expr.args) <= 3):
                return None
            if len(expr.args) == 1:
                fn = "py_str_find" if name == "find" else "py_str_rfind"
                return self.builder.call(
                    self.runtime[fn],
                    [recv, _str_method_arg(self, expr.args[0])],
                    name=self._fresh(f"str.{name}"),
                )
            fn = "py_str_find_range" if name == "find" else "py_str_rfind_range"
            needle = _str_method_arg(self, expr.args[0])
            start, end = _str_find_range_bounds(self, expr)
            return self.builder.call(
                self.runtime[fn],
                [recv, needle, start, end],
                name=self._fresh(f"str.{name}.range"),
            )
        if name in ("index", "rindex"):
            if expr.kwargs or not (1 <= len(expr.args) <= 3):
                return None
            if len(expr.args) == 1:
                idx_fn = "py_str_index_of" if name == "index" else "py_str_rindex_of"
                res = self.builder.call(
                    self.runtime[idx_fn],
                    [recv, _str_method_arg(self, expr.args[0])],
                    name=self._fresh(f"str.{name}"),
                )
            else:
                idx_fn = (
                    "py_str_index_of_range"
                    if name == "index"
                    else "py_str_rindex_of_range"
                )
                needle = _str_method_arg(self, expr.args[0])
                start, end = _str_find_range_bounds(self, expr)
                res = self.builder.call(
                    self.runtime[idx_fn],
                    [recv, needle, start, end],
                    name=self._fresh(f"str.{name}.range"),
                )
            # ValueError on absent substring -> emit err check so try/except
            # can catch it (mirrors subscript_lowering).
            self._emit_post_call_err_check(getattr(expr, "span", None))
            return res
        if name in ("startswith", "endswith"):
            if 2 <= len(expr.args) <= 3:
                return self._emit_str_tailmatch_range(expr, recv)
            if len(expr.args) != 1:
                return None
            fn = {"startswith": "py_str_startswith", "endswith": "py_str_endswith"}[
                name
            ]
            prefix = _str_method_arg(self, expr.args[0])
            i32v = self.builder.call(
                self.runtime[fn],
                [recv, prefix],
                name=self._fresh(f"str.{name}"),
            )
            if not isinstance(expr.args[0], StrLit):
                self._gc_release_if_owned(prefix, expr.args[0])
            return _str_i32_to_i1(self, i32v, f"str.{name}.i1")
        return None
