"""Exact bit queries on tagged Python integers and arithmetic on their answers.

The inputs are ordinary Python objects. A low bit of one proves an exact
signed 63-bit int. All other inputs retain the descriptor, payload and
exception handling of the general path.
"""

from __future__ import annotations

from pcc.ir.compat import ir
from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple, is_aarch64_linux_triple
from pcc.frontends.python.codegen.call_object_lowering import name_keeps_operand
from pcc.frontends.python.codegen.definite_assignment import load_key
from pcc.frontends.python.codegen.local_bound_lowering import local_bound_flag
from pcc.frontends.python.py_ast import Attr, BinOp, BoolLit, Call, FloatLit, IntLit, Name

_I1 = ir.IntType(1)
_I64 = ir.IntType(64)
_PTR = ir.IntType(8).as_pointer()


def native_bit_queries(host):
    """AArch64 lowers these to CLZ and vector CNT. x86 still uses loops."""
    triple = host._target_triple
    return is_aarch64_darwin_triple(triple) or is_aarch64_linux_triple(triple)


def _tagged_parts(host, slot, slow):
    """Read a private or captured root without consuming it. A null is a miss."""
    b = host.builder
    word = b.ptrtoint(b.load(slot), _I64, name=host._fresh("query.word"))
    one = ir.Constant(_I64, 1)
    tagged = b.icmp_unsigned("==", b.and_(word, one), one)
    fast = host.current_function.append_basic_block(host._fresh("query.tagged"))
    b.cbranch(tagged, fast, slow)
    b.position_at_end(fast)
    # The most negative tagged int is -2**62. Its magnitude fits an i64.
    value = b.ashr(word, one)
    sign = b.ashr(word, ir.Constant(_I64, 63))
    return b.sub(b.xor(value, sign), sign, name=host._fresh("query.magnitude")), sign


def tagged_magnitude(host, slot, slow):
    return _tagged_parts(host, slot, slow)[0]


def bit_query(host, name, magnitude):
    """The exact count, in [0, 63], without a per-bit loop in the runtime."""
    if name == "bit_count":
        count = host._declare_external_function("llvm.ctpop.i64", _I64, [_I64])
        return host.builder.call(count, [magnitude], name=host._fresh("query.ones"))
    zeros = host._declare_external_function("llvm.ctlz.i64", _I64, [_I64, _I1])
    # false defines ctlz(0) as the word width. Hence (0).bit_length() == 0.
    leading = host.builder.call(zeros, [magnitude, ir.Constant(_I1, 0)], name=host._fresh("query.zeros"))
    return host.builder.sub(ir.Constant(_I64, 64), leading, name=host._fresh("query.length"))


def radix_length(host, expr):
    """Length of non-escaping bin, oct or hex text on an exact local integer.

    No user lookup, conversion hook or second read may occur on this path.
    A non-tagged value takes the original expression, including __index__.
    """
    call = expr.args[0]
    if type(call) is not Call or type(call.func) is not Name or expr.kwargs:
        return None
    name = call.func.ident
    if (name not in ("bin", "oct", "hex") or len(call.args) != 1 or call.kwargs
            or not native_bit_queries(host) or host._iterator_builtin_is_shadowed("len")
            or host._iterator_builtin_is_shadowed(name)):
        return None
    value = call.args[0]
    if type(value) is not Name or not name_keeps_operand(host, value, ()):
        return None
    if local_bound_flag(host, value.ident) is not None and load_key(value) not in host._definitely_bound_loads:
        return None

    b = host.builder
    slow = host._append_unlikely_block("radix.convert")
    done = host.current_function.append_basic_block(host._fresh("radix.done"))
    magnitude, sign = _tagged_parts(host, host.env[value.ident][0], slow)
    # OR with 1 leaves the leading bit alone and gives zero its one digit.
    bits = bit_query(host, "bit_length", b.or_(magnitude, ir.Constant(_I64, 1)))
    width = 1 if name == "bin" else 3 if name == "oct" else 4
    digits = bits
    if width != 1:
        digits = b.udiv(b.add(bits, ir.Constant(_I64, width - 1)), ir.Constant(_I64, width))
    length = b.add(digits, b.sub(ir.Constant(_I64, 2), sign))
    fast_end = b.block
    b.branch(done)
    b.position_at_end(slow)
    ordinary = host._emit_general_len(expr)
    slow_end = b.block
    b.branch(done)
    b.position_at_end(done)
    result = b.phi(_I64, name=host._fresh("radix.length"))
    result.add_incoming(length, fast_end)
    result.add_incoming(ordinary, slow_end)
    return result


def publish_tagged(host, value, output):
    """Publish a proven signed 63-bit value without allocating an owner."""
    one = ir.Constant(_I64, 1)
    bits = host.builder.or_(host.builder.shl(value, one), one)
    result = host.builder.inttoptr(bits, _PTR, name=host._fresh("query.result"))
    host._publish_slot_call_owned(output, result, label="numeric query")


def numeric_descriptor(host, expr):
    """A canonical int or float descriptor taking just its receiver."""
    if type(expr) is not Call or type(expr.func) is not Attr or type(expr.func.obj) is not Name:
        return None
    attr = expr.func
    owner = attr.obj.ident
    if not (owner == "int" and attr.name in ("bit_length", "bit_count")
            or owner == "float" and attr.name == "is_integer"):
        return None
    if (len(expr.args) != 1 or expr.kwargs or host._has_unpacked_operands(expr.args, expr.kwargs)
            or host._iterator_builtin_is_shadowed(owner)
            or host._native_builtin_value_for_name(owner) != "builtins." + owner
            or host._expr_returns_unsafe_raw_pointer(expr.args[0])):
        return None
    return owner


def _width(host, expr, names, depth):
    """An upper bound on magnitude bits at every node, or zero to decline."""
    if depth > 6:
        return 0
    if type(expr) is BinOp and expr.op in ("+", "-", "*"):
        left = _width(host, expr.lhs, names, depth + 1)
        if not left:
            return 0
        right = _width(host, expr.rhs, names, depth + 1)
        if not right:
            return 0
        # Both addition and subtraction can increase magnitude by one bit.
        width = left + right if expr.op == "*" else max(left, right) + 1
        return width if width <= 62 else 0
    if type(expr) is IntLit and host._slot_call_in_place_operand(expr):
        return max(1, expr.value.bit_length())
    if type(expr) is BoolLit:
        return 1
    owner = numeric_descriptor(host, expr)
    if owner == "float" and type(expr.args[0]) is FloatLit:
        return 1
    if owner != "int":
        return 0
    value = expr.args[0]
    if type(value) is not Name or not name_keeps_operand(host, value, ()):
        return 0
    if local_bound_flag(host, value.ident) is not None and load_key(value) not in host._definitely_bound_loads:
        return 0
    names[value.ident] = host.env[value.ident][0]
    return 6


def query_tree_names(host, expr):
    """Only stable local reads, exact queries and bounded integer arithmetic.

    No argument may run user code or raise before another argument is read.
    A failed tag test can then resume at the original expression, preserving
    descriptor lookup, evaluation order and the actual exception source.
    """
    if (host._float_tree_general or type(expr) is not BinOp or expr.op not in ("+", "-", "*")
            or host.current_function is None
            or not isinstance(expr.lhs, (Call, BinOp)) and not isinstance(expr.rhs, (Call, BinOp))):
        return None
    names = {}
    if _width(host, expr, names, 0) == 0 or not names or not native_bit_queries(host):
        return None
    return names


def _emit_value(host, expr, magnitudes):
    if type(expr) is BinOp:
        left = _emit_value(host, expr.lhs, magnitudes)
        right = _emit_value(host, expr.rhs, magnitudes)
        if expr.op == "+":
            return host.builder.add(left, right)
        if expr.op == "-":
            return host.builder.sub(left, right)
        return host.builder.mul(left, right)
    if type(expr) is IntLit or type(expr) is BoolLit:
        return ir.Constant(_I64, int(expr.value))
    if expr.func.name == "is_integer":
        return ir.Constant(_I64, int(expr.args[0].value.is_integer()))
    return bit_query(host, expr.func.name, magnitudes[expr.args[0].ident])


def emit_query_tree(host, expr, names, slow, output):
    magnitudes = {}
    for name, slot in names.items():
        magnitudes[name] = tagged_magnitude(host, slot, slow)
    publish_tagged(host, _emit_value(host, expr, magnitudes), output)
