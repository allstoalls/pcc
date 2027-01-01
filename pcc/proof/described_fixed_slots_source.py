"""FIXED validator, private binding and callback trace from the described-layout source.

Written by ``python -m pcc.proof.extract_described_fixed``. Do not edit.
Premises and limits are in that extractor; this is not a GC lifetime proof.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import At, Cell, Count, Field, Link, Ptr, Slot, is_null
from pcc.proof.division import div, mod
from pcc.proof.integer import pos
from pcc.proof.prelude import Cons, List, Nil, monus
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, nonneg, negsuc


def described_counted_branch(version: Nat) -> Bool:
    return version == 2


def described_deferred_branch(version: Nat) -> Bool:
    return version == 3


def fixed_visit(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat) -> List[Slot]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(owner, read(40 + cursor * 8)), nonneg(1)), fixed_visit(read, owner, total, cursor + 1, budget - 1)) if cursor < total else Nil()


def fixed_header_sizes(descriptor_bytes: Nat, prefix: Nat, fixed_refs: Nat) -> Bool:
    available = div(monus(descriptor_bytes, 40), 8)
    return 40 <= descriptor_bytes and (mod(descriptor_bytes, 8) == 0 and (
        32 <= prefix and (fixed_refs <= available and (monus(available, fixed_refs) == 0 and
            fixed_refs <= div(monus(prefix, 32), 8)))))


def fixed_header_ok(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                    fixed_refs: Nat, element_refs: Nat, repeats: Nat) -> Bool:
    return (not missing) and (version == 1 and (stride == 0 and (element_refs == 0 and (repeats == 0 and
        fixed_header_sizes(descriptor_bytes, prefix, fixed_refs)))))


def fixed_inputs_nonnegative(descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                            fixed_refs: Int, element_refs: Int, repeats: Int) -> Bool:
    return nonneg(0) <= descriptor_bytes and (nonneg(0) <= version and (nonneg(0) <= prefix and (
        nonneg(0) <= stride and (nonneg(0) <= fixed_refs and (nonneg(0) <= element_refs and nonneg(0) <= repeats)))))


def fixed_word_nat_ok(prefix: Nat, previous: Nat, offset: Nat) -> Bool:
    return 32 <= offset and (offset <= monus(prefix, 8) and (mod(offset, 8) == 0 and previous < offset))


def fixed_word_ok(prefix: Nat, previous: Nat, offset: Int) -> Bool:
    return nonneg(0) <= offset and fixed_word_nat_ok(prefix, previous, pos(offset))


def fixed_table_ok(read: Fn[Nat, Int], prefix: Nat, previous: Nat, index: Nat, count: Nat) -> Bool:
    match count:
        case 0:
            return True
        case _:
            offset = read(40 + index * 8)
            return fixed_word_ok(prefix, previous, offset) and fixed_table_ok(read, prefix, pos(offset), index + 1, count - 1)


def fixed_descriptor_ok(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                        fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Bool:
    return fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats) and (
        fixed_header_ok(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats)) and
        fixed_table_ok(read, pos(prefix), 24, 0, pos(fixed_refs)))


def fixed_extent_projection(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                            fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]) -> Int:
    return prefix if fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read) else negsuc(0)


class MetadataWrite(Data):
    pass


@dataclass(frozen=True)
class Write(MetadataWrite):
    offset: Nat
    value: Cell


def fixed_bind_ok(owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int) -> Bool:
    return (not is_null(owner)) and (nonneg(32) <= allocated and (validated == allocated and
        (is_null(current_descriptor) and current_repeats == nonneg(0))))


def fixed_bind_trace(owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int,
                     descriptor: Ptr) -> List[MetadataWrite]:
    return Cons(Write(24, Count(nonneg(0))), Cons(Write(16, Link(descriptor)), Nil())) if fixed_bind_ok(owner, allocated, validated, current_descriptor, current_repeats) else Nil()
