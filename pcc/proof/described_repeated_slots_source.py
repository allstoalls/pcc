"""Bounded described callback trace, extracted from the actual visitor.

Written by python -m pcc.proof.extract_described_fixed repeated. Do not edit.
See that extractor for trusted-owner and immutable validated-geometry premises.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, List, Nil, monus
from pcc.proof.runtime import Bool, Fn, Int, Nat, nonneg, negsuc
from pcc.proof.division import div, mod
from pcc.proof.integer import pos
from pcc.proof.described_fixed_slots_source import fixed_inputs_nonnegative, fixed_table_ok


def described_extent(prefix: Nat, stride: Nat, repeats: Nat) -> Nat:
    return prefix + stride * repeats


def described_total(fixed_refs: Nat, element_refs: Nat, repeats: Nat) -> Nat:
    return fixed_refs + element_refs * repeats


def described_offset(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat,
                     element_refs: Nat, cursor: Nat) -> Nat:
    if cursor < fixed_refs:
        return read(40 + cursor * 8)
    remaining = monus(cursor, fixed_refs)
    element = div(remaining, element_refs)
    ref = mod(remaining, element_refs)
    return prefix + element * stride + read(40 + (fixed_refs + ref) * 8)


def described_visit(read: Fn[Nat, Nat], owner: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                    element_refs: Nat, repeats: Nat, cursor: Nat, budget: Nat) -> List[Slot]:
    total = described_total(fixed_refs, element_refs, repeats)
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(owner, described_offset(read, prefix, stride, fixed_refs, element_refs, cursor)),
                nonneg(1)), described_visit(read, owner, prefix, stride, fixed_refs, element_refs,
                repeats, cursor + 1, budget - 1)) if cursor < total else Nil()


def described_examined(total: Nat, cursor: Nat, budget: Nat) -> Nat:
    match budget:
        case 0:
            return 0
        case _:
            return 1 + described_examined(total, cursor + 1, budget - 1) if cursor < total else 0


def described_next(total: Nat, cursor: Nat, budget: Nat) -> Int:
    next_cursor = cursor + described_examined(total, cursor, budget)
    return nonneg(next_cursor) if next_cursor < total else negsuc(0)


# The exact recognized header tests, with signed nonnegative inputs
# projected to naturals. prefix <= MAX_I64 follows from the i64 premise.
def described_header_sizes(descriptor_bytes: Nat, prefix: Nat, stride: Nat,
                           fixed_refs: Nat, element_refs: Nat) -> Bool:
    available = div(monus(descriptor_bytes, 40), 8)
    return 40 <= descriptor_bytes and (mod(descriptor_bytes, 8) == 0 and (
        32 <= prefix and (fixed_refs <= available and (element_refs == monus(available, fixed_refs) and
            (fixed_refs <= div(monus(prefix, 32), 8) and element_refs <= div(stride, 8))))))


def described_repeat_guard(prefix: Nat, stride: Nat, element_refs: Nat, repeats: Nat) -> Bool:
    if stride == 0:
        return repeats == 0 and element_refs == 0
    return repeats <= div(monus(9223372036854775807, prefix), stride)


def described_alignment_guard(prefix: Nat, stride: Nat, element_refs: Nat) -> Bool:
    return True if element_refs == 0 else mod(prefix, 8) == 0 and mod(stride, 8) == 0


def described_header_ok(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                        fixed_refs: Nat, element_refs: Nat, repeats: Nat) -> Bool:
    return (not missing) and (version == 1 and (described_header_sizes(descriptor_bytes, prefix, stride, fixed_refs, element_refs) and
        (described_repeat_guard(prefix, stride, element_refs, repeats) and described_alignment_guard(prefix, stride, element_refs))))


def element_word_ok(stride: Nat, previous: Int, offset: Int) -> Bool:
    return nonneg(0) <= offset and (8 <= stride and (pos(offset) <= monus(stride, 8) and
        (mod(pos(offset), 8) == 0 and previous < offset)))


def element_table_ok(read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, previous: Int, index: Nat, count: Nat) -> Bool:
    match count:
        case 0:
            return True
        case _:
            offset = read(40 + (fixed_refs + index) * 8)
            return element_word_ok(stride, previous, offset) and element_table_ok(read, stride, fixed_refs, offset, index + 1, count - 1)


def described_descriptor_ok(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                            fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Bool:
    return fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats) and (
        described_header_ok(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats)) and
        (fixed_table_ok(read, pos(prefix), 24, 0, pos(fixed_refs)) and element_table_ok(read, pos(stride), pos(fixed_refs), negsuc(7), 0, pos(element_refs))))


def described_extent_projection(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                                fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Int:
    return nonneg(described_extent(pos(prefix), pos(stride), pos(repeats))) if described_descriptor_ok(
        missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read) else negsuc(0)
