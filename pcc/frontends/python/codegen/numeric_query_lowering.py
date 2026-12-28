"""Exact bit queries on tagged Python integers.

The inputs are ordinary Python objects. A low bit of one proves an exact
signed 63-bit int. All other inputs retain the descriptor, payload and
exception handling of the general path.
"""

from __future__ import annotations

from pcc.ir.compat import ir
from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple, is_aarch64_linux_triple

_I1 = ir.IntType(1)
_I64 = ir.IntType(64)
_PTR = ir.IntType(8).as_pointer()


def native_bit_queries(host):
    """AArch64 lowers these to CLZ and vector CNT. x86 still uses loops."""
    triple = host._target_triple
    return is_aarch64_darwin_triple(triple) or is_aarch64_linux_triple(triple)


def tagged_magnitude(host, slot, slow):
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
    return b.sub(b.xor(value, sign), sign, name=host._fresh("query.magnitude"))


def bit_query(host, name, magnitude):
    """The exact count, in [0, 63], without a per-bit loop in the runtime."""
    if name == "bit_count":
        count = host._declare_external_function("llvm.ctpop.i64", _I64, [_I64])
        return host.builder.call(count, [magnitude], name=host._fresh("query.ones"))
    zeros = host._declare_external_function("llvm.ctlz.i64", _I64, [_I64, _I1])
    # false defines ctlz(0) as the word width. Hence (0).bit_length() == 0.
    leading = host.builder.call(zeros, [magnitude, ir.Constant(_I1, 0)], name=host._fresh("query.zeros"))
    return host.builder.sub(ir.Constant(_I64, 64), leading, name=host._fresh("query.length"))


def publish_tagged(host, value, output):
    """Publish a proven signed 63-bit value without allocating an owner."""
    one = ir.Constant(_I64, 1)
    bits = host.builder.or_(host.builder.shl(value, one), one)
    result = host.builder.inttoptr(bits, _PTR, name=host._fresh("query.result"))
    host._publish_slot_call_owned(output, result, label="numeric query")
