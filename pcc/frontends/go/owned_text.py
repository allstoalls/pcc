"""Go string results backed by PCC managed byte storage.

A string value remains a pointer and length. Each construction site owns one
handle until the current activation returns. Pointer flow rejects escaping
descriptors and the checker rejects sites that can run again in that frame.
"""
from pcc.ir import stdlib_bindings
from pcc.ir.compat import ir
from pcc.ir.managed import I32, NULL, POINTER, ManagedRuntime, word

from .diagnostics import GoDiagnostic, UnsupportedGo
from .scalar_slice_runtime import ScalarSliceRuntime
from .syntax import SliceSyntax
from .types import SliceType
from .unsafe_ops import panic_unless, store_descriptor


def check(checker, expr, function):
    from .sema import check_array_count, coerce

    binding = function.library_binding
    if len(expr.args) != len(binding.parameters) or expr.spread is not None:
        raise GoDiagnostic(expr.token, "argument count mismatch for " + function.token.text)
    if (checker.function is None or checker.loop_depth or checker.managed_scalar_execution
            or checker.branches.reentered(expr.token)):
        raise UnsupportedGo(expr.token, "go.unsupported.dynamic-string-concatenation",
                            "a managed string result needs a single evaluation site in a function")
    for arg, dtype in zip(expr.args, binding.parameters):
        if isinstance(dtype, SliceType):
            if arg.kind != "composite" or not isinstance(arg.value, SliceSyntax):
                raise UnsupportedGo(arg.token, "go.unsupported.slice-storage",
                                    "Join requires a []string literal")
            if checker.resolve_type(arg.value, signature=True) != dtype:
                raise GoDiagnostic(arg.token, "expected []string")
            # A private list of spans avoids manufacturing a []string value
            # whose backing array or elements could escape the call.
            expr.indices = checker.array_literal_indices(arg)
            check_array_count(arg.token, max(expr.indices, default=-1) + 1)
            for item in arg.args:
                checker.expression(item)
                coerce(item, "string")
            expr.args = [*arg.args, expr.args[1]]
        else:
            checker.expression(arg)
            coerce(arg, dtype)
    expr.kind, expr.type, expr.value = "owned_text", "string", binding.operation
    expr.symbol = expr.callee = None
    checker.function.temporaries.append(expr)


def register(lower, expr):
    if not hasattr(lower, "text_runtime"):
        lower.text_runtime = ManagedRuntime(lower.module, "__pcc_go_text_", {
            "allocation": b"pcc: string allocation failed\n\0",
        })
        lower.text_storage = ScalarSliceRuntime(lower.module).descriptor("uint8")
        lower.module.requires_go_text_owners = True
    slot = lower.builder.alloca(POINTER, name="string.owner")
    lower.builder.store(NULL, slot)
    lower.text_owners[id(expr)] = slot
    if expr.value == "pcc_buffer_join" and expr.indices:
        from .lowering import ir_type
        array = ir.ArrayType(ir_type("string"), max(expr.indices) + 1)
        lower.temps[id(expr), "spans"] = lower.builder.alloca(array, name="join.spans")


def emit(lower, expr):
    b, runtime = lower.builder, lower.text_runtime
    args = []
    operands = expr.args
    if expr.value == "pcc_buffer_join":
        count = max(expr.indices, default=-1) + 1
        data = NULL
        if count:
            slot = lower.temps[id(expr), "spans"]
            if count != len(expr.indices):
                b.store(ir.Constant(slot.type.pointee, None), slot)
            for index, item in zip(expr.indices, operands):
                address = b.gep(slot, [ir.Constant(I32, 0), word(index)])
                b.store(lower.expression(item), address)
            data = b.bitcast(slot, POINTER)
        args.extend([data, word(count)])
        operands = operands[-1:]
    for arg in operands:
        if arg.type == "string":
            args.extend(stdlib_bindings.span_values(b, lower.expression(arg)))
        else:
            args.append(lower.expression(arg))
    limit = word((1 << 63) - 1)
    if expr.value == "pcc_buffer_repeat":
        if len(args) == 2:
            args.append(word(1))  # Clone
        else:
            def negative_count():
                lower.builtin_io.text(b"panic: strings: negative Repeat count\n")
                lower.builtin_io.exit_status(b, 2)
                b.unreachable()
            panic_unless(lower, b.icmp_signed(">=", args[-1], word(0)), "repeat", negative_count)
    elif expr.value == "pcc_utf8_replace":
        if len(args) == 6:
            args.append(limit)
        else:
            args[-1] = b.select(b.icmp_signed("<", args[-1], word(0)), limit, args[-1])

    size = stdlib_bindings.call(lower.module, b, expr.value, [NULL, limit, *args])
    runtime.require(lower.function, b, b.zext(b.icmp_signed("<", size, word(0)), I32))
    owner = runtime.allocate(b, lower.text_storage, size)
    b.store(owner, lower.text_owners[id(expr)])
    data = runtime.payload(b, owner)
    written = stdlib_bindings.call(lower.module, b, expr.value, [data, size, *args])
    runtime.require(lower.function, b, b.zext(b.icmp_unsigned("!=", size, written), I32))
    return store_descriptor(lower, expr, (data, size), ir)
