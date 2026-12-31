"""Terminal builtin and dynamic method dispatch after known-class resolution."""

from __future__ import annotations

from pcc.ir.compat import ir
from pcc.frontends.python.codegen.clinic_arguments import clinic_keywords_error
from pcc.frontends.python.codegen.numeric_query_lowering import (
    bit_query,
    native_bit_queries,
    publish_tagged,
    tagged_magnitude,
)
from pcc.frontends.python.codegen.static_object_operands import emit_nonmoving_literal_operand
from pcc.frontends.python.codegen.freestanding_abi_constants import (
    PY_TYPE_BOOL,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
)
from pcc.frontends.python.py_ast import (
    Attr,
    BoolLit,
    BoolType,
    ByteArrayType,
    BytesType,
    Call,
    ClassType,
    DictType,
    DynType,
    FloatLit,
    FloatType,
    IntLit,
    IntType,
    ListType,
    Name,
    NoneLit,
    NoneType,
    StrLit,
    StrType,
    TupleType,
)

_I32 = ir.IntType(32)
_I64 = ir.IntType(64)


def _bytes_split_operands(expr: Call):
    """``(role, argument)`` of a bytes ``split``/``rsplit`` call in source
    evaluation order (roles ``sep`` and ``maxsplit``), or None for a shape
    this lowering does not take (more than two arguments, starred or
    unknown keywords, or one argument given twice)."""
    positional = ("sep", "maxsplit")
    if len(expr.args) > len(positional):
        return None
    named = {}
    for name, value in expr.kwargs:
        if name not in positional or name in named:
            return None
        named[name] = value
    roles = list(positional[:len(expr.args)])
    if any(role in named for role in roles):
        return None
    for argument in expr.args:
        # ``*xs`` / ``**m`` arrive as marker calls among the arguments.
        if (isinstance(argument, Call) and isinstance(argument.func, Name)
                and argument.func.ident in ("*", "**", "__starred__")):
            return None
    order = list(expr.operand_order) or (
        [("arg", index) for index in range(len(expr.args))]
        + [("kw", index) for index in range(len(expr.kwargs))]
    )
    result = []
    for kind, index in order:
        if kind == "arg":
            result.append((roles[index], expr.args[index]))
        else:
            name, value = expr.kwargs[index]
            result.append((name, value))
    return result


class MethodCallFallbackLoweringMixin:
    def _emit_guarded_dynamic_numeric_method(self, expr, attr, descriptor=None):
        """Select numeric helpers by the receiver tag, never by name alone.

        For x.method(), an unexpected receiver resolves its own method. For
        int.method(x) or float.method(x), the immutable builtin descriptor
        must check x, ignoring any override on x. Evaluate x just once.
        """
        sink = self._slot_call_result_sink(expr)
        inline = native_bit_queries(self)
        if inline and descriptor == "float" and isinstance(expr.args[0], FloatLit):
            # Preserve the bool singleton even when the result escapes directly.
            answer = BoolLit(span=expr.span, ty=BoolType(name="bool"), value=expr.args[0].value.is_integer())
            value = emit_nonmoving_literal_operand(self, answer)
            if sink is not None:
                self._publish_slot_call_owned(sink, value, label="literal float.is_integer")
            return value
        previous = self._current_try_err_block()
        saved_cpy = self._cpy_operand_cleanup_block
        target = previous if previous is not None else self._ensure_fn_err_exit()
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("numeric.method.result")
            roots.append(output)
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if descriptor is None:
                receiver = self._emit_slot_call_operand(attr.obj, "numeric.method.receiver")
            else:
                receiver = self._emit_slot_call_read_operand(expr.args[0], "numeric.method.receiver")
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            tags = (PY_TYPE_INT, PY_TYPE_BOOL)
            if descriptor == "float":
                tags = (PY_TYPE_FLOAT,)
            elif attr.name == "is_integer":
                tags = (PY_TYPE_INT, PY_TYPE_BOOL, PY_TYPE_FLOAT)
            literal = (descriptor == "int" and isinstance(expr.args[0], (IntLit, BoolLit))
                       or descriptor == "float" and isinstance(expr.args[0], FloatLit))
            tag = None
            if not literal:
                function = self.current_function
                done = function.append_basic_block(self._fresh("numeric.method.done"))
                if inline and not self._float_tree_general and attr.name in ("bit_length", "bit_count"):
                    boxed = self._append_unlikely_block("numeric.method.boxed")
                    magnitude = tagged_magnitude(self, receiver, boxed)
                    publish_tagged(self, bit_query(self, attr.name, magnitude), output)
                    self.builder.branch(done)
                    self.builder.position_at_end(boxed)
                tag = self._slot_call_runtime_call("py_obj_type_tag", (receiver,), span=expr.span)
                matches = self.builder.icmp_signed("==", tag, ir.Constant(_I64, tags[0]))
                for type_tag in tags[1:]:
                    matches = self.builder.or_(matches, self.builder.icmp_signed(
                        "==", tag, ir.Constant(_I64, type_tag)))
                native = function.append_basic_block(self._fresh("numeric.method.native"))
                generic = self._append_unlikely_block("numeric.method.generic")
                self.builder.cbranch(matches, native, generic)

                self.builder.position_at_end(generic)
                if descriptor is None:
                    positional, keywords = self._slot_call_split_operands(expr)
                    self._release_slot_call_roots(self._emit_slot_generic_method_call(
                        receiver, attr.name, attr.span, positional, keywords, output,
                        tuple(roots), target, "numeric.method.custom", expr.span,
                    ))
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                else:
                    # Only canonical, unshadowed builtin descriptors arrive here.
                    # The original receiver root also owns the fallback argument.
                    callee = self._emit_slot_call_operand(attr, "numeric.descriptor")
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots) + (callee,), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    self._emit_borrowed_vector_call(
                        callee, None, (receiver,), output, expr.span, "numeric.descriptor",
                    )
                    self._release_slot_call_roots((callee,))
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                self.builder.branch(done)
                self.builder.position_at_end(native)

            if attr.name == "to_bytes":
                result = self._emit_int_to_bytes_method(expr, attr, receiver_slot=receiver)
                self._publish_slot_call_owned(output, result, label="numeric.to_bytes")
            elif attr.name == "is_integer":
                if descriptor == "float":
                    value = self._slot_call_runtime_call("py_float_is_integer", (receiver,), span=expr.span)
                    truth = self.builder.trunc(value, _I32)
                else:
                    truth = self._emit_numeric_integrality(expr, receiver, tag)
                self._slot_call_runtime_call(
                    "py_bool_from_bit", (), suffix_args=(truth,), result_slot=output, span=expr.span,
                )
            else:
                # The runtime handles bool as well as tagged and arbitrary-precision ints.
                helper = "py_int_bit_length" if attr.name == "bit_length" else "py_int_bit_count"
                value = self._slot_call_runtime_call(helper, (receiver,), span=expr.span)
                self._slot_call_runtime_call(
                    "py_int_from_i64", (), suffix_args=(value,), result_slot=output, span=expr.span,
                )
            if not literal:
                self.builder.branch(done)
                self.builder.position_at_end(done)
            self._release_slot_call_roots((receiver,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("numeric.method.current"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _emit_numeric_integrality(self, expr, receiver, tag):
        # All integers, including arbitrary-precision integers, are integral.
        # Converting them to double could overflow or round.
        function = self.current_function
        floating = function.append_basic_block(self._fresh("numeric.float"))
        integral = function.append_basic_block(self._fresh("numeric.integral"))
        joined = function.append_basic_block(self._fresh("numeric.truth"))
        self.builder.cbranch(self.builder.icmp_signed(
            "==", tag, ir.Constant(_I64, PY_TYPE_FLOAT)), floating, integral)
        self.builder.position_at_end(floating)
        value = self._slot_call_runtime_call("py_float_is_integer", (receiver,), span=expr.span)
        bit = self.builder.trunc(value, _I32)
        float_exit = self.builder.block
        self.builder.branch(joined)
        self.builder.position_at_end(integral)
        self.builder.branch(joined)
        self.builder.position_at_end(joined)
        truth = self.builder.phi(_I32, name=self._fresh("numeric.is_integer"))
        truth.add_incoming(bit, float_exit)
        truth.add_incoming(ir.Constant(_I32, 1), integral)
        return truth

    def _emit_method_call_fallback(self, expr: Call, attr: Attr) -> ir.Value:
        """Finish dispatch without repeating earlier receiver/operand checks."""
        # Last-resort CPython fallback: when the receiver is a DynType
        # value (typical for foreign / imported-module classes whose
        # annotations such as ``llvm.ModuleRef`` resolve to DynType at
        # type-inference time), dispatch the method via
        # ``PyObject_CallMethod``. This unlocks ``module.verify()``
        # and similar idioms without requiring a CPython-class registry
        # on the pcc side.
        #
        # Typed containers (list / dict / tuple / str) deliberately do
        # *not* fall through here: pcc's pure-self-host story requires
        # that typed-collection methods stay on pcc-native runtime paths
        # so the produced binary has no libpython dependency. Missing
        # methods there surface as NotImplementedError so we can add a
        # dedicated fast path rather than silently pulling libpython in.
        obj_ty = attr.obj.ty
        expanded_int_bytes_call = False
        if attr.name == "to_bytes":
            expanded_int_bytes_call = self._has_unpacked_operands(expr.args, expr.kwargs)
        if isinstance(obj_ty, DynType) and (
            attr.name == "to_bytes" and not expanded_int_bytes_call
            or attr.name in ("is_integer", "bit_length", "bit_count")
            and not expr.args and not expr.kwargs
        ):
            return self._emit_guarded_dynamic_numeric_method(expr, attr)
        if (
            attr.name == "to_bytes"
            and isinstance(obj_ty, (IntType, BoolType))
            and not expanded_int_bytes_call
        ):
            return self._emit_int_to_bytes_method(expr, attr)
        if isinstance(obj_ty, DynType):
            if attr.name == "clear" and not expr.args and not expr.kwargs:
                # Any receiver other than list/dict/set/bytearray takes the
                # ordinary method call inside py_obj_clear and may raise.
                receiver = self._emit_as_object(attr.obj)
                self._call_releasing_operands(
                    "py_obj_clear", [receiver], ((receiver, attr.obj),), expr.span,
                )
                return self._emit_none_literal()
            native = self._maybe_emit_dict_method_via_dyn(expr)
            if native is not None:
                return native
            native = self._maybe_emit_list_method_via_dyn(expr)
            if native is not None:
                return native
            native = self._maybe_emit_set_method_via_dyn(expr)
            if native is not None:
                return native
            native = self._maybe_emit_bytes_method_via_dyn(expr)
            if native is not None:
                return native
            # DynType receiver: when the method is a known pcc-native
            # str helper, a receiver that is a str at run time takes the
            # runtime helper and any other receiver calls its own
            # attribute. Keeps the binary libpython-free for the common
            # ``DynType str result`` idiom (function return + splitlines
            # / rstrip / …).
            native = self._maybe_emit_str_method_via_dyn(expr)
            if native is not None:
                return native
            # General dynamic calls need the same operand/result transaction
            # whether a containing expression supplied a sink or not.
            return self._emit_slot_method_call(expr, "method." + attr.name)
        if (
            isinstance(obj_ty, ByteArrayType)
            and attr.name in ("clear", "reverse")
            and not expr.args
            and not expr.kwargs
        ):
            recv = self._emit_expr(attr.obj)
            self.builder.call(self.runtime["py_bytearray_" + attr.name], [recv])
            self._gc_release_if_owned(recv, attr.obj)
            self._emit_post_call_err_check(expr.span)
            return self._emit_none_literal()
        if (
            isinstance(obj_ty, ByteArrayType)
            and attr.name == "pop"
            and len(expr.args) <= 1
            and not expr.kwargs
        ):
            # This exact producer returns a boxed byte (0..255) or sets
            # IndexError. Keep the receiver live while evaluating the index
            # and publish the actual result before retiring either operand.
            index = expr.args[0] if expr.args else NoneLit(span=expr.span, ty=NoneType(name="None"))
            return self._emit_owned_operand_runtime_call(
                expr, "py_bytearray_pop", 2, operand_exprs=(attr.obj, index),
            )
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "rfind"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            recv = self._emit_expr(attr.obj)
            needle = self._emit_as_object(expr.args[0])
            fn = "py_bytes_find" if attr.name == "find" else "py_bytes_rfind"
            result = self.builder.call(
                self.runtime[fn],
                [recv, needle],
                name=self._fresh(f"bytes.{attr.name}"),
            )
            self._gc_release_if_owned(recv, attr.obj)
            self._gc_release_if_owned(needle, expr.args[0])
            return result
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "find"
            and 1 <= len(expr.args) <= 3
            and not expr.kwargs
        ):
            recv = self._emit_expr(attr.obj)
            arguments = [self._emit_as_object(arg) for arg in expr.args]
            live = [(recv, attr.obj)] + list(zip(arguments, expr.args))
            owned = tuple(value for value, source in live if self._owned_release_needed(value, source))
            begin = ir.Constant(_I64, 0)
            end = ir.Constant(_I64, 9223372036854775807)
            # Evaluate every argument before invoking __index__, matching
            # ordinary call evaluation even when a bound has side effects.
            if len(arguments) >= 2:
                begin = self.builder.call(self.runtime["py_slice_index_i64"],
                                          [arguments[1], begin], name=self._fresh("bytes.find.start"))
                self._emit_post_call_err_check(expr.span, release_on_error=owned)
            if len(arguments) == 3:
                end = self.builder.call(self.runtime["py_slice_index_i64"],
                                        [arguments[2], end], name=self._fresh("bytes.find.end"))
                self._emit_post_call_err_check(expr.span, release_on_error=owned)
            result = self.builder.call(
                self.runtime["py_bytes_find_range"],
                [recv, arguments[0], begin, end],
                name=self._fresh("bytes.find.range"),
            )
            for value, source in live:
                self._gc_release_if_owned(value, source)
            self._emit_post_call_err_check(expr.span)
            return result
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "count"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            # bytes/bytearray .count(sub): number of non-overlapping matches of
            # a sub-bytes or single byte value. py_bytes_count reads the
            # receiver + needle via bytes_data()/byte_from_obj() (same as
            # find/rfind) and returns an i64 count without raising, so no
            # py_err_occurred() check is needed. The raw i64 is boxed as an int
            # object by the DynType-width-64 marshal path (expr.ty is DynType),
            # mirroring how bytes .find/.rfind results already flow.
            recv = self._emit_expr(attr.obj)
            needle = self._emit_as_object(expr.args[0])
            result = self.builder.call(
                self.runtime["py_bytes_count"],
                [recv, needle],
                name=self._fresh("bytes.count"),
            )
            self._gc_release_if_owned(recv, attr.obj)
            self._gc_release_if_owned(needle, expr.args[0])
            return result
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name in ("startswith", "endswith")
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            # bytes/bytearray .startswith/.endswith(prefix-or-tuple-of-prefixes).
            # py_str_startswith / py_str_endswith read the receiver and each
            # tuple element via stringlike_bytes() (handles bytes/bytearray) and
            # already implement the tuple-of-prefixes case; they return i64 0/1.
            # Box as a bool object (result type is unmodelled -> object).
            recv = self._emit_expr(attr.obj)
            needle = self._emit_as_object(expr.args[0])
            fn = {
                "startswith": "py_str_startswith",
                "endswith": "py_str_endswith",
            }[attr.name]
            i64v = self.builder.call(
                self.runtime[fn],
                [recv, needle],
                name=self._fresh(f"bytes.{attr.name}"),
            )
            bit = self.builder.icmp_signed(
                "!=",
                i64v,
                ir.Constant(_I64, 0),
                name=self._fresh(f"bytes.{attr.name}.bit"),
            )
            bit32 = self.builder.zext(
                bit,
                _I32,
                name=self._fresh(f"bytes.{attr.name}.i32"),
            )
            self._gc_release_if_owned(recv, attr.obj)
            self._gc_release_if_owned(needle, expr.args[0])
            # The immortal True or False: no owner to publish or release.
            result = self.builder.call(
                self.runtime["py_bool_from_bit"],
                [bit32],
                name=self._fresh(f"bytes.{attr.name}.bool"),
            )
            self._note_never_gc_object(result)
            return result
        if isinstance(obj_ty, (BytesType, ByteArrayType)) and attr.name == "decode":
            if not self._expr_looks_cpython(attr.obj):
                owned = self._emit_owned_bytes_decode(expr, False)
                if owned is not None:
                    return owned
            # decode() defaults to utf-8, and pcc str is utf-8 internally, so an
            # explicit "utf-8" encoding (+ optional supported errors mode) stays
            # in the native runtime. Other encodings / error modes fall back.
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
            recv = self._emit_expr(attr.obj)
            operands = []
            if expr.args:
                operands.append(("encoding", expr.args[0]))
            if len(expr.args) == 2:
                operands.append(("errors", expr.args[1]))
            operands.extend(expr.kwargs)
            return self._emit_bytes_decode_call(recv, attr.obj, operands, expr.span)
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "join"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            # b"sep".join(list_or_tuple_of_bytes) -> one O(n) allocation.
            # Publish into the consumer's root before retiring the input owners.
            if not self._expr_looks_cpython(attr.obj):
                return self._emit_owned_native_join_call(expr)
            recv = self._emit_expr(attr.obj)
            return self._emit_native_bytes_join(recv, expr.args[0], "bytes")
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "hex"
            and not expr.args
            and not expr.kwargs
        ):
            # bytes.hex() -> lowercase two-hex-digits-per-byte string, the
            # receiver an owned operand and the NEW str published before
            # cleanup ("B:" + data.hex()).
            return self._emit_owned_unary_runtime_call(expr, "py_bytes_hex")
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name in ("upper", "lower")
            and not expr.args
            and not expr.kwargs
        ):
            # The receiver an owned operand, the NEW result published.
            fn = "py_bytes_upper" if attr.name == "upper" else "py_bytes_lower"
            return self._emit_owned_unary_runtime_call(expr, fn)
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name in ("ljust", "rjust")
            and len(expr.args) in (1, 2)
            and not expr.kwargs
        ):
            padding = self._emit_owned_padding_method(expr)
            if padding is not None:
                return padding
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and not expr.kwargs
            and (
                (attr.name in ("strip", "lstrip", "rstrip") and len(expr.args) <= 1)
                or (attr.name in ("ljust", "rjust") and len(expr.args) in (1, 2))
            )
        ):
            # These byte-family ABIs return NEW objects, including unchanged
            # values. Keep operands owned across later evaluation and width
            # callbacks; publish the result before releasing those owners.
            sink = self._slot_call_result_sink(expr)
            output = sink
            roots = []
            if output is None:
                output = self._new_slot_call_root("bytes.method.result")
                roots.append(output)
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            operands = []
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                for argument in (attr.obj,) + tuple(expr.args):
                    operand = self._emit_slot_call_operand(argument, "bytes.method.argument")
                    operands.append(operand)
                    roots.append(operand)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                runtime_name = "py_bytes_" + attr.name
                arguments = tuple(operands)
                suffix = ()
                order = ()
                if attr.name in ("ljust", "rjust"):
                    width = self.builder.call(
                        self.runtime["py_index_i64_checked_slots"],
                        [self._as_gc_ptr(operands[1])],
                        name=self._fresh("bytes.method.width"),
                    )
                    self._emit_post_call_err_check(expr.span)
                    arguments = (operands[0],)
                    suffix = (width, ir.Constant(ir.PointerType(ir.IntType(8)), None))
                    if len(expr.args) == 2:
                        arguments = (operands[0], operands[2])
                        suffix = (width,)
                        order = (0, 2, 1)
                elif expr.args:
                    runtime_name += "_chars"
                self._slot_call_runtime_call(
                    runtime_name, arguments, result_slot=output,
                    suffix_args=suffix, argument_order=order, span=expr.span,
                )
                self._release_slot_call_roots(tuple(operands))
                if sink is None:
                    return self._take_slot_call_root(output)
                return self.builder.load(output, name=self._fresh("bytes.method.current"))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
        split_operands = (
            _bytes_split_operands(expr)
            if isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name in ("split", "rsplit") else None
        )
        if split_operands is not None:
            # split/rsplit(sep=None, maxsplit=-1) return a NEW list. Preserve
            # the receiver and each argument (in source order) through later
            # evaluation, then publish the list before lease release,
            # pending-error checks, or operand disposal. An omitted argument
            # is an empty root: the runtime reads NULL as its default.
            sink = self._slot_call_result_sink(expr)
            output = sink
            roots = []
            if output is None:
                output = self._new_slot_call_root("bytes.split.result")
                roots.append(output)
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cleanup = self._cpy_operand_cleanup_block
            operands = []
            roles = []
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                receiver = self._emit_slot_call_operand(attr.obj, "bytes.split.receiver")
                roots.append(receiver)
                operands.append(receiver)
                roles.append("receiver")
                for role, argument in split_operands:
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    operand = self._emit_slot_call_operand(argument, "bytes.split." + role)
                    roots.append(operand)
                    operands.append(operand)
                    roles.append(role)
                for role in ("sep", "maxsplit"):
                    if role not in roles:
                        absent = self._new_slot_call_root("bytes.split." + role + ".default")
                        roots.append(absent)
                        operands.append(absent)
                        roles.append(role)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_runtime_call(
                    "py_bytes_split_full", tuple(operands), result_slot=output,
                    suffix_args=(ir.Constant(_I64, 1 if attr.name == "rsplit" else 0),),
                    argument_order=(roles.index("receiver"), roles.index("sep"),
                                    roles.index("maxsplit"), len(operands)),
                    span=expr.span,
                )
                self._guard_cpy_value_not_null(self.builder.load(output))
                self._release_slot_call_roots(tuple(operands))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cleanup
            if sink is not None:
                return self.builder.load(output, name=self._fresh("bytes.split.output"))
            return self._take_slot_call_root(output)
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "partition"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            # bytes/bytearray .partition(sep) -> (before, sep, after) tuple.
            # Owned operands; the NEW tuple is published before cleanup.
            return self._emit_owned_operand_runtime_call(
                expr, "py_bytes_partition", 2, operand_exprs=(attr.obj, expr.args[0]),
            )
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "translate"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            # Owned operands; the NEW result is published before cleanup, so
            # a chained call (``data.translate(t).decode()``) receives it.
            return self._emit_owned_operand_runtime_call(
                expr, "py_bytes_translate", 2, operand_exprs=(attr.obj, expr.args[0]),
            )
        if (
            isinstance(obj_ty, (BytesType, ByteArrayType))
            and attr.name == "replace"
            and len(expr.args) == 2
            and not expr.kwargs
        ):
            # As translate: owned operands and a published NEW result.
            return self._emit_owned_operand_runtime_call(
                expr, "py_bytes_replace", 3, operand_exprs=(attr.obj, *expr.args),
            )
        if isinstance(obj_ty, StrType):
            # A typed-str receiver whose call has no native helper shape
            # (keyword operands such as ``s.split(maxsplit=1)``, ``format``
            # and the like) binds the str type's own member, which binds
            # and checks the arguments as CPython does.
            native = self._maybe_emit_str_method_via_dyn(expr)
            if native is not None:
                return native
            return self._emit_slot_call_object(expr, "method." + attr.name)
        if isinstance(obj_ty, NoneType):
            # A local can still hold a container on the edge where its
            # None assignment did not run. A registered lexical slot proves
            # native ownership; normal method lookup checks the actual
            # receiver before any argument is evaluated.
            if (
                not getattr(self, "_freestanding_module", False)
                and not getattr(self, "_runtime_port_module", False)
                and not getattr(self, "_generator_ctx_stack", ())
                and self._frame_root_slot_for_operand(attr.obj) is not None
            ):
                return self._emit_slot_method_call(expr, "method." + attr.name)
            # Flow-insensitive inference can label a mutable module global by
            # its initial ``None`` even after a guarded branch has installed a
            # native instance.  The slot, not that stale expression type, owns
            # the runtime value.  Dispatch it through the native object model;
            # an actual None still raises AttributeError there.
            if (
                isinstance(attr.obj, Name)
                and attr.obj.ident in getattr(self, "_module_globals", {})
                and not self._cpy_env_flags.get(
                    attr.obj.ident, False
                )
                and isinstance(
                    self._module_globals[attr.obj.ident][0].value_type,
                    ir.PointerType,
                )
            ):
                return self._emit_callable_attribute_call(
                    attr.obj,
                    attr.name,
                    expr.args,
                    expr.kwargs,
                    expr.span,
                    call_expr=expr,
                )
            # The same holds for any other native receiver expression, such
            # as an instance field this class only initializes to None while
            # another function installs the real object
            # (``self.state = None`` here, ``owner.state = State()`` there).
            # The slot call roots the receiver and looks the method up on the
            # actual object; an actual None raises AttributeError natively.
            if (
                not getattr(self, "_freestanding_module", False)
                and not getattr(self, "_runtime_port_module", False)
                and not self._expr_looks_cpython(attr.obj)
            ):
                if getattr(self, "_generator_ctx_stack", ()):
                    # A resumed generator can see a different value than
                    # the initial None. Keep the resolved callable in a
                    # generator operand slot if any argument suspends.
                    return self._emit_slot_call_object(expr, "method." + attr.name)
                return self._emit_slot_method_call(expr, "method." + attr.name)
            # Flow-insensitive inference can leave a guarded Optional[str]
            # receiver as ``NoneType`` inside branches like
            # ``x.strip() if x is not None else None``. Marshal the
            # runtime value to a CPython object and dispatch there so a
            # real str still works while an actual None preserves
            # CPython's AttributeError behavior.
            raw_val = self._emit_expr(attr.obj)
            cpy_val, owned = self._marshal_to_cpython_consuming_source(
                raw_val,
                obj_ty,
                attr.obj,
            )
            result = self._emit_cpy_method_call_src(
                cpy_val,
                attr.name,
                expr.args,
                kwargs=expr.kwargs,
                operand_order=expr.operand_order,
                receiver_owned=owned,
            )
            return result
        if isinstance(obj_ty, (ListType, DictType, TupleType)):
            # A subclass can supply the callable, including a descriptor for
            # __class__. Load the attribute before evaluating the arguments.
            if (
                (attr.name == "__class__" or not attr.name.startswith("__"))
                and not getattr(self, "_freestanding_module", False)
                and not getattr(self, "_runtime_port_module", False)
                and not self._expr_looks_cpython(attr.obj)
            ):
                return self._emit_slot_call_object(expr, "method." + attr.name)
            # A special method, or a CPython receiver, takes the CPython
            # bridge, which needs libpython for that specific use.
            raw_val = self._emit_expr(attr.obj)
            cpy_val, owned = self._marshal_to_cpython_consuming_source(
                raw_val,
                obj_ty,
                attr.obj,
            )
            result = self._emit_cpy_method_call_src(
                cpy_val,
                attr.name,
                expr.args,
                kwargs=expr.kwargs,
                operand_order=expr.operand_order,
                receiver_owned=owned,
            )
            return result
        if (
            isinstance(obj_ty, FloatType)
            and attr.name == "is_integer"
            and not expr.args
            and not expr.kwargs
        ):
            # Native float.is_integer() returns a bool (i1). Dynamic receivers
            # use the guarded branch above, preserving ordinary user methods.
            obj = self._emit_as_object(attr.obj)
            i64v = self.builder.call(
                self.runtime["py_float_is_integer"],
                [obj],
                name=self._fresh("float.is_integer"),
            )
            self._gc_release_if_owned(obj, attr.obj)
            return self.builder.icmp_signed(
                "!=",
                i64v,
                ir.Constant(_I64, 0),
                name=self._fresh("float.is_integer.i1"),
            )
        if (
            isinstance(obj_ty, IntType)
            and attr.name in ("bit_length", "bit_count")
            and not expr.args
            and not expr.kwargs
        ):
            # Native int.bit_length() and int.bit_count(): no libpython
            # fallback, so they work under --python-libpython=off. Each
            # returns its count as an i64, exact for bignums. Dynamic
            # receivers use the guarded branch above. An int annotation
            # admits subclass instances, so only an exact int or bool takes
            # the helper; another receiver calls its own method.
            obj = self._emit_as_object(attr.obj)
            helper = "py_int_" + attr.name

            def native(value):
                count = self.builder.call(
                    self.runtime[helper], [value], name=self._fresh("int." + attr.name),
                )
                if self._owned_release_needed(value, attr.obj):
                    self._gc_release(value)
                return count

            if isinstance(attr.obj, IntLit):
                return native(obj)
            return self._emit_typed_method_with_receiver_guard(
                expr, obj, (PY_TYPE_INT, PY_TYPE_BOOL), native, "int." + attr.name,
            )
        if (
            isinstance(obj_ty, FloatType)
            and attr.name == "as_integer_ratio"
            and not self._expr_looks_cpython(attr.obj)
        ):
            # The native float object answers as_integer_ratio (py_obj_getattr):
            # call the actual bound method, which also raises CPython's
            # TypeError for arguments, and publish its new tuple.
            return self._emit_slot_call_object(expr, label="float.as_integer_ratio")
        if (isinstance(obj_ty, (IntType, FloatType, BoolType))
                and attr.name != "__getformat__"
                and not self._expr_looks_cpython(attr.obj)):
            # The int (bool through int) or float type namespace or object
            # has the member, or the load raises AttributeError. The name
            # left out is CPython's and not native. A positional call loads
            # the unbound member, so its argument errors name the defining
            # type, as a direct call does.
            return self._emit_slot_method_call(expr, "number." + attr.name)
        if isinstance(obj_ty, (IntType, FloatType, BoolType)):
            # Numeric method call (``int.to_bytes``, ``float.is_integer``,
            # ``bool.conjugate``, etc.) — box to a CPython object and
            # dispatch through the libpython fallback. Pulls libpython
            # for that specific use. The numeric value is marshalled
            # through the appropriate boxer so CPython sees a proper
            # Py_Long / Py_Float.
            raw_val = self._emit_expr(attr.obj)
            cpy_val, owned = self._marshal_to_cpython_consuming_source(
                raw_val,
                obj_ty,
                attr.obj,
            )
            return self._emit_cpy_method_call_src(
                cpy_val,
                attr.name,
                expr.args,
                kwargs=expr.kwargs,
                operand_order=expr.operand_order,
                receiver_owned=owned,
            )
        if isinstance(obj_ty, ClassType):
            receiver_hint = self._class_hint_for_expr(attr.obj)
            if receiver_hint is not None:
                class_info = self.class_lowering.classes.get(receiver_hint)
                if class_info is not None:
                    # A mixin can call a helper supplied only by the runtime
                    # subclass. Its native receiver remains native even when
                    # the lexical class has no declaration for that helper.
                    return self._emit_callable_attribute_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )
            # An unresolved imported annotation shell still uses the explicit
            # compatibility path; it supplies no native class/domain evidence.
            if (self._slot_call_result_sink(expr) is not None
                    and not self._expr_looks_cpython(attr.obj)):
                return self._emit_slot_method_call(expr, "method." + attr.name)
            raw_val = self._emit_expr(attr.obj)
            if raw_val not in self._cpy_values:
                # A native receiver dispatches through the native object
                # model; the CPython bridge below would stub the function.
                return self._emit_callable_attribute_call_on_value(
                    raw_val,
                    attr.name,
                    expr.args,
                    expr.kwargs,
                    expr.span,
                    release_receiver=self._method_receiver_is_owned(attr.obj, raw_val),
                )
            cpy_val, owned = self._marshal_to_cpython_consuming_source(
                raw_val,
                obj_ty,
                attr.obj,
            )
            result = self._emit_cpy_method_call_src(
                cpy_val,
                attr.name,
                expr.args,
                kwargs=expr.kwargs,
                operand_order=expr.operand_order,
                receiver_owned=owned,
            )
            return result

        return self._emit_callable_attribute_call(
            attr.obj,
            attr.name,
            expr.args,
            expr.kwargs,
            expr.span,
            call_expr=expr,
        )

    def _emit_int_to_bytes_method(self, expr, attr, receiver_slot=None):
        # One binder for inferred ints and dynamic integer results. Keep
        # the receiver and all source-order operands owned and pinned while
        # the runtime performs __index__ and signed.__bool__ conversion.
        operands = [attr.obj] + list(expr.args)
        length_index = 1 if expr.args else -1
        order_index = 2 if len(expr.args) >= 2 else -1
        signed_index = -1
        binding_error = clinic_keywords_error(
            "to_bytes", ("length", "byteorder"), ("signed",), 0, 0, len(expr.args),
            [keyword for keyword, _operand in expr.kwargs],
        )
        for keyword, operand in expr.kwargs:
            index = len(operands)
            operands.append(operand)
            if keyword == "length":
                length_index = index
            elif keyword == "byteorder":
                order_index = index
            elif keyword == "signed":
                signed_index = index
        if length_index < 0:
            length_index = len(operands)
            operands.append(IntLit(span=expr.span, ty=IntType(name="int"), value=1))
        if order_index < 0:
            order_index = len(operands)
            operands.append(StrLit(span=expr.span, ty=StrType(name="str"), value="big"))
        if signed_index < 0:
            signed_index = len(operands)
            operands.append(BoolLit(span=expr.span, ty=BoolType(name="bool"), value=False))
        roots = []
        previous = self._current_try_err_block()
        previous_cpy = getattr(self, "_cpy_operand_cleanup_block", None)
        target = previous if previous is not None else self._ensure_fn_err_exit()
        leases = []
        try:
            for index, operand in enumerate(operands):
                cleanup = self._extern_cleanup_block(tuple(roots), target)
                self._try_err_block = cleanup
                self._cpy_operand_cleanup_block = cleanup
                if index == 0 and receiver_slot is not None:
                    value = self.builder.load(receiver_slot, name=self._fresh("to_bytes.receiver.current"))
                    owned = False
                else:
                    value = self._emit_expr_with_cpy_operand_cleanup(
                        operand, (), as_pcc_object=True,
                    )
                    owned = self._owned_release_needed(value, operand)
                roots.append(self._extern_enter_root(
                    value, owned, "to_bytes.argument.root",
                ))
            cleanup = self._extern_cleanup_block(tuple(roots), target)
            self._try_err_block = cleanup
            self._cpy_operand_cleanup_block = cleanup
            if binding_error:
                message = self._pooled_cstr_ptr(binding_error, ".to_bytes.binding_error")
                exc = self.builder.call(
                    self.runtime["py_exc_new"], [ir.Constant(ir.IntType(64), 3), message],
                    name=self._fresh("to_bytes.binding.exc"),
                )
                self.builder.call(self.runtime["py_raise"], [exc])
                self._gc_release(exc)
                self._emit_post_call_err_check(expr.span)
                self._extern_release_roots(tuple(roots))
                return self._emit_none_literal()
            # A traced slot follows moves while evaluating later operands.
            # Counted leases additionally protect raw ABI arguments across
            # callbacks that clear an aliased object's Boolean pin flag.
            for root in roots:
                # One collector: an address lease is token 0 and its release answers 0.
                acquired = ir.Constant(_I64, 0)
                failed = self.builder.icmp_signed("<", acquired, ir.Constant(ir.IntType(64), 0))
                error = self.current_function.append_basic_block(self._fresh("to_bytes.lease.error"))
                ready = self.current_function.append_basic_block(self._fresh("to_bytes.lease.ready"))
                self.builder.cbranch(failed, error, ready)
                self.builder.position_at_end(error)
                cleanup = self._extern_cleanup_block(tuple(roots), target, tuple(leases))
                self._try_err_block = cleanup
                self._cpy_operand_cleanup_block = cleanup
                overflow = self.current_function.append_basic_block(self._fresh("bytes.lease.overflow"))
                invalid = self.current_function.append_basic_block(self._fresh("bytes.lease.invalid"))
                self.builder.cbranch(
                    self.builder.icmp_signed("==", acquired, ir.Constant(ir.IntType(64), -2)), overflow, invalid,
                )
                self.builder.position_at_end(overflow)
                self._emit_builtin_exception_and_branch(
                    "OverflowError", "integer byte conversion address lease overflow", expr.span,
                )
                self.builder.position_at_end(invalid)
                self._emit_builtin_exception_and_branch(
                    "RuntimeError", "integer byte conversion requires a stable managed owner", expr.span,
                )
                self.builder.position_at_end(ready)
                leases.append((root, acquired))
            cleanup = self._extern_cleanup_block(tuple(roots), target, tuple(leases))
            self._try_err_block = cleanup
            self._cpy_operand_cleanup_block = cleanup
            result = self.builder.call(
                self.runtime["py_int_to_bytes_args"],
                [self._extern_load_root(roots[0]), self._extern_load_root(roots[length_index]),
                 self._extern_load_root(roots[order_index]), self._extern_load_root(roots[signed_index])],
                name=self._fresh("int.to_bytes"),
            )
            self._emit_post_call_err_check(expr.span)
            result_root = self._extern_enter_root(result, True, "to_bytes.result.root")
            # Root teardown may call finalizers. The shared take helper consumes
            # the source owner exactly once, then transfers the root owner.
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = previous_cpy
        release_failed = self._extern_release_foreign_leases(tuple(leases))
        self._extern_check_lease_cleanup(release_failed, tuple(roots) + (result_root,))
        self._extern_release_roots(tuple(roots))
        result = self._extern_take_root(result_root)
        self._note_owned_object_value(result)
        return result
