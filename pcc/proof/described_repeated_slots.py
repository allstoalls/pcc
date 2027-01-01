"""Exact repeated descriptor ordinal geometry and bounded callback trace.

Accepted geometry is derived from the recognized source validator under
readable immutable descriptor storage and signed-i64 input premises. The
visitor proof assumes that accepted owner and immutable metadata remain live.
It does not admit new GC tags, prove compiler type maps, or guarantee lifetime.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import (band_left, band_right, both, le_antisym, le_false_lt, lt_false_le, lt_suc_le, monus_back,
    mul_mono, mul_mono_right, nat_eq_refl, nat_eq_true, not_true, suc_mul, zero_add)
from pcc.proof.described_fixed_slots import (ordinals, only_owned_slots,
    immutable_v1_dispatch, immutable_v1_not_deferred, exact_descriptor_bytes, ValidFixedWord, ValidFixedTable, TableSlot, AlignedWord, accepted_fixed_table)
from pcc.proof.described_repeated_slots_source import (described_extent, described_total, described_offset,
    described_visit, described_examined, described_next, described_header_sizes, described_repeat_guard,
    described_alignment_guard, described_header_ok, element_word_ok, element_table_ok, described_descriptor_ok, described_extent_projection)
from pcc.proof.described_fixed_slots_source import described_counted_branch, described_deferred_branch, fixed_inputs_nonnegative, fixed_table_ok
from pcc.proof.integer import pos
from pcc.proof.division import div, division, mod, mod_less
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, absurd, cong, decided, monus, sym
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, impossible, linear, nonneg, negsuc, rewrite, suc


def remaining_inside(fixed_refs: Nat, element_refs: Nat, repeats: Nat, cursor: Nat,
                     repeated: Eq[cursor < fixed_refs, False],
                     inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True]) -> Eq[monus(cursor, fixed_refs) < element_refs * repeats, True]:
    return linear(monus_back(cursor, fixed_refs, lt_false_le(cursor, fixed_refs, repeated)), inside)


def repeated_divisor_positive(remaining: Nat, element_refs: Nat, repeats: Nat,
                              inside: Eq[remaining < element_refs * repeats, True]) -> Eq[0 < element_refs, True]:
    match element_refs:
        case 0:
            return absurd(linear(inside))
        case _:
            return linear()


def element_index_inside(remaining: Nat, element_refs: Nat, repeats: Nat,
                         inside: Eq[remaining < element_refs * repeats, True]) -> Eq[div(remaining, element_refs) < repeats, True]:
    positive = repeated_divisor_positive(remaining, element_refs, repeats, inside)
    parts = division(remaining, element_refs, positive)
    index = div(remaining, element_refs)
    return decided(index < repeats,
        lambda yes: yes,
        lambda no: absurd(linear(parts, inside, mul_mono_right(element_refs, repeats, index,
            lt_false_le(index, repeats, no)))))


def element_reference_inside(remaining: Nat, element_refs: Nat, repeats: Nat,
                             inside: Eq[remaining < element_refs * repeats, True]) -> Eq[mod(remaining, element_refs) < element_refs, True]:
    return mod_less(remaining, element_refs, repeated_divisor_positive(remaining, element_refs, repeats, inside))


class RepeatedOrdinal[fixed_refs: Nat, element_refs: Nat, repeats: Nat, cursor: Nat](Data):
    """No repeated ordinal reaches the source division with zero divisor."""


@dataclass(frozen=True)
class RepeatedIndex[fixed_refs: Nat, element_refs: Nat, repeats: Nat, cursor: Nat](RepeatedOrdinal[fixed_refs, element_refs, repeats, cursor]):
    divisor: Eq[0 < element_refs, True]
    element: Eq[div(monus(cursor, fixed_refs), element_refs) < repeats, True]
    reference: Eq[mod(monus(cursor, fixed_refs), element_refs) < element_refs, True]
    partition: Eq[cursor, fixed_refs + element_refs * div(monus(cursor, fixed_refs), element_refs) + mod(monus(cursor, fixed_refs), element_refs)]


def repeated_ordinal(fixed_refs: Nat, element_refs: Nat, repeats: Nat, cursor: Nat,
                     repeated: Eq[cursor < fixed_refs, False],
                     inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True]) -> RepeatedOrdinal[fixed_refs, element_refs, repeats, cursor]:
    remaining = monus(cursor, fixed_refs)
    in_elements = remaining_inside(fixed_refs, element_refs, repeats, cursor, repeated, inside)
    positive = repeated_divisor_positive(remaining, element_refs, repeats, in_elements)
    return RepeatedIndex(positive, element_index_inside(remaining, element_refs, repeats, in_elements),
        element_reference_inside(remaining, element_refs, repeats, in_elements),
        linear(monus_back(cursor, fixed_refs, lt_false_le(cursor, fixed_refs, repeated)), division(remaining, element_refs, positive)))


def mapped_described_slots(read: Fn[Nat, Nat], owner: Nat, prefix: Nat, stride: Nat,
                           fixed_refs: Nat, element_refs: Nat, items: List[Nat]) -> List[Slot]:
    match items:
        case Nil():
            return Nil()
        case Cons(i, rest):
            return Cons(Field(At(owner, described_offset(read, prefix, stride, fixed_refs, element_refs, i)), nonneg(1)),
                mapped_described_slots(read, owner, prefix, stride, fixed_refs, element_refs, rest))


def exact_described_trace(read: Fn[Nat, Nat], owner: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                          element_refs: Nat, repeats: Nat, cursor: Nat, budget: Nat) -> Eq[
        described_visit(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor, budget),
        mapped_described_slots(read, owner, prefix, stride, fixed_refs, element_refs,
            ordinals(described_total(fixed_refs, element_refs, repeats), cursor, budget))]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < described_total(fixed_refs, element_refs, repeats),
                lambda inside: rewrite(inside, cong(lambda rest: Cons(Field(At(owner, described_offset(read, prefix, stride, fixed_refs, element_refs, cursor)), nonneg(1)), rest),
                    exact_described_trace(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor + 1, budget - 1))),
                lambda outside: rewrite(outside, Refl()))


def no_scalar_edges_described(read: Fn[Nat, Nat], owner: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                              element_refs: Nat, repeats: Nat, cursor: Nat, budget: Nat, allowed: Fn[Nat, Bool],
                              correspondence: Pi[Nat, lambda i: Fn[
                                  Eq[i < described_total(fixed_refs, element_refs, repeats), True],
                                  Eq[allowed(described_offset(read, prefix, stride, fixed_refs, element_refs, i)), True]]]) -> Eq[
        only_owned_slots(owner, allowed, described_visit(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor, budget)), True]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < described_total(fixed_refs, element_refs, repeats),
                lambda inside: rewrite(inside, both(nat_eq_refl(owner), both(Refl(), both(correspondence(cursor)(inside),
                    no_scalar_edges_described(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor + 1, budget - 1, allowed, correspondence))))),
                lambda outside: rewrite(outside, Refl()))


def examined_within_budget(total: Nat, cursor: Nat, budget: Nat) -> Eq[described_examined(total, cursor, budget) <= budget, True]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda yes: rewrite(yes, linear(examined_within_budget(total, cursor + 1, budget - 1))),
                lambda no: rewrite(no, linear()))


def examined_within_total(total: Nat, cursor: Nat, budget: Nat, start: Eq[cursor <= total, True]) -> Eq[cursor + described_examined(total, cursor, budget) <= total, True]:
    match budget:
        case 0:
            return linear(start)
        case _:
            return decided(cursor < total,
                lambda yes: rewrite(yes, linear(examined_within_total(total, cursor + 1, budget - 1, lt_suc_le(cursor, total, yes)))),
                lambda no: rewrite(no, linear(start)))


def described_remaining_progress(total: Nat, cursor: Nat, budget: Nat,
                                 available: Eq[cursor < total, True], positive: Eq[0 < budget, True]) -> Eq[0 < described_examined(total, cursor, budget), True]:
    match budget:
        case 0:
            return absurd(linear(positive))
        case _:
            return rewrite(available, linear())


# The following table assumptions correspond to the recognized native
# validator's fixed/element loops. They refer to the same immutable read
# function as the visitor; they do not synthesize a second layout.

def repeated_slot_end(prefix: Nat, stride: Nat, repeats: Nat, element: Nat, offset: Nat,
                      inside: Eq[element < repeats, True],
                      word: Eq[offset + 8 <= stride, True]) -> Eq[prefix + element * stride + offset + 8 <= described_extent(prefix, stride, repeats), True]:
    stepped = suc_mul(element, stride)
    scaled = mul_mono(suc(element), repeats, stride, stride,
        lt_suc_le(element, repeats, inside), linear())
    return linear(word, stepped, scaled)


def described_slot_end(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat,
                       repeats: Nat, cursor: Nat,
                       inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True],
                       fixed_words: Pi[Nat, lambda i: Fn[Eq[i < fixed_refs, True], Eq[read(40 + i * 8) + 8 <= prefix, True]]],
                       element_words: Pi[Nat, lambda i: Fn[Eq[i < element_refs, True], Eq[read(40 + (fixed_refs + i) * 8) + 8 <= stride, True]]]) -> Eq[
        described_offset(read, prefix, stride, fixed_refs, element_refs, cursor) + 8 <= described_extent(prefix, stride, repeats), True]:
    return decided(cursor < fixed_refs,
        lambda here: rewrite(here, linear(fixed_words(cursor)(here))),
        lambda there: rewrite(there, repeated_slot_end(prefix, stride, repeats,
            div(monus(cursor, fixed_refs), element_refs), read(40 + (fixed_refs + mod(monus(cursor, fixed_refs), element_refs)) * 8),
            element_index_inside(monus(cursor, fixed_refs), element_refs, repeats, remaining_inside(fixed_refs, element_refs, repeats, cursor, there, inside)),
            element_words(mod(monus(cursor, fixed_refs), element_refs))(
                element_reference_inside(monus(cursor, fixed_refs), element_refs, repeats,
                    remaining_inside(fixed_refs, element_refs, repeats, cursor, there, inside))))))


def described_slot_payload(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat,
                           cursor: Nat, minimum: Eq[32 <= prefix, True],
                           fixed_words: Pi[Nat, lambda i: Fn[Eq[i < fixed_refs, True], Eq[32 <= read(40 + i * 8), True]]]) -> Eq[
        32 <= described_offset(read, prefix, stride, fixed_refs, element_refs, cursor), True]:
    return decided(cursor < fixed_refs,
        lambda here: rewrite(here, fixed_words(cursor)(here)),
        lambda there: rewrite(there, linear(minimum)))


def fixed_descriptor_read_fits(descriptor_bytes: Nat, fixed_refs: Nat, element_refs: Nat, cursor: Nat,
                               exact: Eq[descriptor_bytes, 40 + (fixed_refs + element_refs) * 8],
                               inside: Eq[cursor < fixed_refs, True]) -> Eq[40 + cursor * 8 + 8 <= descriptor_bytes, True]:
    return linear(exact, inside)


def repeated_descriptor_read_fits(descriptor_bytes: Nat, fixed_refs: Nat, element_refs: Nat, repeats: Nat, cursor: Nat,
                                  exact: Eq[descriptor_bytes, 40 + (fixed_refs + element_refs) * 8],
                                  repeated: Eq[cursor < fixed_refs, False],
                                  inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True]) -> Eq[
        40 + (fixed_refs + mod(monus(cursor, fixed_refs), element_refs)) * 8 + 8 <= descriptor_bytes, True]:
    ref = element_reference_inside(monus(cursor, fixed_refs), element_refs, repeats,
        remaining_inside(fixed_refs, element_refs, repeats, cursor, repeated, inside))
    return linear(exact, ref)


def described_count_capacity(prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat, repeats: Nat,
                             fixed_capacity: Eq[32 + fixed_refs * 8 <= prefix, True],
                             element_capacity: Eq[element_refs * 8 <= stride, True]) -> Eq[
        32 + described_total(fixed_refs, element_refs, repeats) * 8 <= described_extent(prefix, stride, repeats), True]:
    scaled = mul_mono(element_refs * 8, stride, repeats, repeats, element_capacity, linear())
    return linear(fixed_capacity, scaled)


def described_slot_within_i64(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat,
                              repeats: Nat, cursor: Nat,
                              inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True],
                              fixed_words: Pi[Nat, lambda i: Fn[Eq[i < fixed_refs, True], Eq[read(40 + i * 8) + 8 <= prefix, True]]],
                              element_words: Pi[Nat, lambda i: Fn[Eq[i < element_refs, True], Eq[read(40 + (fixed_refs + i) * 8) + 8 <= stride, True]]],
                              safe: Eq[described_extent(prefix, stride, repeats) <= 9223372036854775807, True]) -> Eq[
        described_offset(read, prefix, stride, fixed_refs, element_refs, cursor) + 8 <= 9223372036854775807, True]:
    return linear(described_slot_end(read, prefix, stride, fixed_refs, element_refs, repeats, cursor, inside, fixed_words, element_words), safe)


def distinct_elements_disjoint(prefix: Nat, stride: Nat, left: Nat, right: Nat, lo: Nat, hi: Nat,
                                earlier: Eq[left < right, True], left_word: Eq[lo + 8 <= stride, True]) -> Eq[
        prefix + left * stride + lo + 8 <= prefix + right * stride + hi, True]:
    step = suc_mul(left, stride)
    separation = mul_mono(suc(left), right, stride, stride, lt_suc_le(left, right, earlier), linear())
    return linear(step, separation, left_word)


def quotient_monotone(a: Nat, b: Nat, divisor: Nat, positive: Eq[0 < divisor, True],
                      order: Eq[a < b, True]) -> Eq[div(a, divisor) <= div(b, divisor), True]:
    qa = div(a, divisor)
    qb = div(b, divisor)
    left = division(a, divisor, positive)
    right = division(b, divisor, positive)
    small = mod_less(b, divisor, positive)
    return decided(qa <= qb,
        lambda yes: yes,
        lambda no: absurd(linear(left, right, small, order,
            suc_mul(qb, divisor), mul_mono(suc(qb), qa, divisor, divisor,
                le_false_lt(qa, qb, no), linear()))))


def same_element_ref_order(a: Nat, b: Nat, divisor: Nat, positive: Eq[0 < divisor, True],
                           order: Eq[a < b, True], same: Eq[div(a, divisor), div(b, divisor)]) -> Eq[mod(a, divisor) < mod(b, divisor), True]:
    return linear(order, division(a, divisor, positive), division(b, divisor, positive), cong(lambda q: divisor * q, same))


def repeated_words_disjoint(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat,
                             repeats: Nat, a: Nat, b: Nat, earlier: Eq[a < b, True],
                             left_inside: Eq[a < element_refs * repeats, True],
                             right_inside: Eq[b < element_refs * repeats, True],
                             element_words: Pi[Nat, lambda i: Fn[Eq[i < element_refs, True], Eq[read(40 + (fixed_refs + i) * 8) + 8 <= stride, True]]],
                             element_order: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Eq[i < j, True], Fn[Eq[j < element_refs, True],
                                 Eq[read(40 + (fixed_refs + i) * 8) + 8 <= read(40 + (fixed_refs + j) * 8), True]]]]]) -> Eq[
        prefix + div(a, element_refs) * stride + read(40 + (fixed_refs + mod(a, element_refs)) * 8) + 8 <=
        prefix + div(b, element_refs) * stride + read(40 + (fixed_refs + mod(b, element_refs)) * 8), True]:
    positive = repeated_divisor_positive(a, element_refs, repeats, left_inside)
    qa = div(a, element_refs)
    qb = div(b, element_refs)
    ra = mod(a, element_refs)
    rb = mod(b, element_refs)
    alo = read(40 + (fixed_refs + ra) * 8)
    bhi = read(40 + (fixed_refs + rb) * 8)
    rq = quotient_monotone(a, b, element_refs, positive, earlier)
    return decided(qa < qb,
        lambda different: distinct_elements_disjoint(prefix, stride, qa, qb, alo, bhi, different,
            element_words(ra)(element_reference_inside(a, element_refs, repeats, left_inside))),
        lambda same: linear(cong(lambda q: q * stride, le_antisym(qa, qb, rq, lt_false_le(qa, qb, same))),
            element_order(ra)(rb)(same_element_ref_order(a, b, element_refs, positive, earlier,
                le_antisym(qa, qb, rq, lt_false_le(qa, qb, same))))(element_reference_inside(b, element_refs, repeats, right_inside))))


def described_indices_disjoint(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat,
                                repeats: Nat, i: Nat, j: Nat, earlier: Eq[i < j, True],
                                inside: Eq[j < described_total(fixed_refs, element_refs, repeats), True],
                                fixed_words: Pi[Nat, lambda k: Fn[Eq[k < fixed_refs, True], Eq[read(40 + k * 8) + 8 <= prefix, True]]],
                                fixed_order: Pi[Nat, lambda a: Pi[Nat, lambda b: Fn[Eq[a < b, True], Fn[Eq[b < fixed_refs, True],
                                    Eq[read(40 + a * 8) + 8 <= read(40 + b * 8), True]]]]],
                                element_words: Pi[Nat, lambda k: Fn[Eq[k < element_refs, True], Eq[read(40 + (fixed_refs + k) * 8) + 8 <= stride, True]]],
                                element_order: Pi[Nat, lambda a: Pi[Nat, lambda b: Fn[Eq[a < b, True], Fn[Eq[b < element_refs, True],
                                    Eq[read(40 + (fixed_refs + a) * 8) + 8 <= read(40 + (fixed_refs + b) * 8), True]]]]]) -> Eq[
        described_offset(read, prefix, stride, fixed_refs, element_refs, i) + 8 <= described_offset(read, prefix, stride, fixed_refs, element_refs, j), True]:
    return decided(i < fixed_refs,
        lambda first: decided(j < fixed_refs,
            lambda second: rewrite(first, rewrite(second, fixed_order(i)(j)(earlier)(second))),
            lambda second: rewrite(first, rewrite(second, linear(fixed_words(i)(first))))),
        lambda first: decided(j < fixed_refs,
            lambda second: absurd(linear(earlier, second, lt_false_le(i, fixed_refs, first))),
            lambda second: rewrite(first, rewrite(second, repeated_words_disjoint(read, prefix, stride, fixed_refs, element_refs, repeats,
                monus(i, fixed_refs), monus(j, fixed_refs),
                linear(earlier, monus_back(i, fixed_refs, lt_false_le(i, fixed_refs, first)), monus_back(j, fixed_refs, lt_false_le(j, fixed_refs, second))),
                remaining_inside(fixed_refs, element_refs, repeats, i, first, linear(earlier, inside)),
                remaining_inside(fixed_refs, element_refs, repeats, j, second, inside), element_words, element_order)))))


def aligned_strict_disjoint(lo: Nat, hi: Nat, lo_align: Eq[mod(lo, 8), 0], hi_align: Eq[mod(hi, 8), 0],
                           order: Eq[lo < hi, True]) -> Eq[lo + 8 <= hi, True]:
    a = div(lo, 8)
    b = div(hi, 8)
    left = division(lo, 8, linear())
    right = division(hi, 8, linear())
    return decided(a < b,
        lambda yes: linear(left, right, lo_align, hi_align, yes),
        lambda no: absurd(linear(left, right, lo_align, hi_align, order, lt_false_le(a, b, no))))


def aligned_word_exact(word: Nat, aligned: Eq[mod(word, 8), 0]) -> Eq[word, 8 * div(word, 8)]:
    return linear(division(word, 8, linear()), aligned)


def repeated_word_alignment(prefix: Nat, stride: Nat, element: Nat, offset: Nat,
                            prefix_aligned: Eq[mod(prefix, 8), 0], stride_aligned: Eq[mod(stride, 8), 0],
                            offset_aligned: Eq[mod(offset, 8), 0]) -> Eq[
        prefix + element * stride + offset, 8 * (div(prefix, 8) + element * div(stride, 8) + div(offset, 8))]:
    return linear(aligned_word_exact(prefix, prefix_aligned), aligned_word_exact(offset, offset_aligned),
        cong(lambda s: element * s, aligned_word_exact(stride, stride_aligned)))


def slot_trace_length(items: List[Slot]) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(_, rest):
            return 1 + slot_trace_length(rest)


def examined_is_trace_length(read: Fn[Nat, Nat], owner: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                             element_refs: Nat, repeats: Nat, cursor: Nat, budget: Nat) -> Eq[
        described_examined(described_total(fixed_refs, element_refs, repeats), cursor, budget),
        slot_trace_length(described_visit(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor, budget))]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < described_total(fixed_refs, element_refs, repeats),
                lambda inside: rewrite(inside, cong(lambda n: 1 + n,
                    examined_is_trace_length(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor + 1, budget - 1))),
                lambda outside: rewrite(outside, Refl()))


class DescribedSizes[descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat](Data):
    pass


@dataclass(frozen=True)
class DescribedSized[descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat](DescribedSizes[descriptor_bytes, prefix, stride, fixed_refs, element_refs]):
    exact_bytes: Eq[descriptor_bytes, 40 + (fixed_refs + element_refs) * 8]
    minimum_prefix: Eq[32 <= prefix, True]
    fixed_capacity: Eq[32 + fixed_refs * 8 <= prefix, True]
    element_capacity: Eq[element_refs * 8 <= stride, True]


def accepted_described_sizes(descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat,
                             accepted: Eq[described_header_sizes(descriptor_bytes, prefix, stride, fixed_refs, element_refs), True]) -> DescribedSizes[descriptor_bytes, prefix, stride, fixed_refs, element_refs]:
    available = div(monus(descriptor_bytes, 40), 8)
    capacity = fixed_refs <= div(monus(prefix, 32), 8) and element_refs <= div(stride, 8)
    balance = element_refs == monus(available, fixed_refs) and capacity
    refs = fixed_refs <= available and balance
    geometry = 32 <= prefix and refs
    bytes_fit = mod(descriptor_bytes, 8) == 0 and geometry
    minimum = band_left(40 <= descriptor_bytes, bytes_fit, accepted)
    b = band_right(40 <= descriptor_bytes, bytes_fit, accepted)
    aligned = nat_eq_true(mod(descriptor_bytes, 8), 0, band_left(mod(descriptor_bytes, 8) == 0, geometry, b))
    c = band_right(mod(descriptor_bytes, 8) == 0, geometry, b)
    min_prefix = band_left(32 <= prefix, refs, c)
    d = band_right(32 <= prefix, refs, c)
    enough = band_left(fixed_refs <= available, balance, d)
    e = band_right(fixed_refs <= available, balance, d)
    elements = nat_eq_true(element_refs, monus(available, fixed_refs), band_left(element_refs == monus(available, fixed_refs), capacity, e))
    f = band_right(element_refs == monus(available, fixed_refs), capacity, e)
    fixed_cap = band_left(fixed_refs <= div(monus(prefix, 32), 8), element_refs <= div(stride, 8), f)
    element_cap = band_right(fixed_refs <= div(monus(prefix, 32), 8), element_refs <= div(stride, 8), f)
    return DescribedSized(exact_descriptor_bytes(descriptor_bytes, fixed_refs + element_refs, minimum, aligned,
        linear(elements, monus_back(available, fixed_refs, enough))), min_prefix,
        linear(fixed_cap, division(monus(prefix, 32), 8, linear()), monus_back(prefix, 32, min_prefix)),
        linear(element_cap, division(stride, 8, linear())))


def accepted_repeat_guard(prefix: Nat, stride: Nat, element_refs: Nat, repeats: Nat,
                          i64_prefix: Eq[prefix <= 9223372036854775807, True],
                          accepted: Eq[described_repeat_guard(prefix, stride, element_refs, repeats), True]) -> Eq[
        described_extent(prefix, stride, repeats) <= 9223372036854775807, True]:
    match stride:
        case 0:
            return linear(i64_prefix)
        case _:
            available = monus(9223372036854775807, prefix)
            parts = division(available, stride, linear())
            scaled = mul_mono_right(stride, repeats, div(available, stride), accepted)
            return linear(parts, scaled, monus_back(9223372036854775807, prefix, i64_prefix))


def accepted_prefix_alignment(prefix: Nat, stride: Nat, element_refs: Nat,
                              positive: Eq[0 < element_refs, True],
                              accepted: Eq[described_alignment_guard(prefix, stride, element_refs), True]) -> Eq[mod(prefix, 8), 0]:
    match element_refs:
        case 0:
            return impossible(positive)
        case _:
            return nat_eq_true(mod(prefix, 8), 0, band_left(mod(prefix, 8) == 0, mod(stride, 8) == 0, accepted))


def accepted_stride_alignment(prefix: Nat, stride: Nat, element_refs: Nat,
                              positive: Eq[0 < element_refs, True],
                              accepted: Eq[described_alignment_guard(prefix, stride, element_refs), True]) -> Eq[mod(stride, 8), 0]:
    match element_refs:
        case 0:
            return impossible(positive)
        case _:
            return nat_eq_true(mod(stride, 8), 0, band_right(mod(prefix, 8) == 0, mod(stride, 8) == 0, accepted))


class DescribedHeader[missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                      fixed_refs: Nat, element_refs: Nat, repeats: Nat](Data):
    pass


@dataclass(frozen=True)
class DescribedHeaderChecked[missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                             fixed_refs: Nat, element_refs: Nat, repeats: Nat](DescribedHeader[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats]):
    present: Eq[missing, False]
    version_one: Eq[version, 1]
    sizes: DescribedSizes[descriptor_bytes, prefix, stride, fixed_refs, element_refs]
    extent_safe: Eq[described_extent(prefix, stride, repeats) <= 9223372036854775807, True]
    alignment: Eq[described_alignment_guard(prefix, stride, element_refs), True]


def accepted_described_header(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                              fixed_refs: Nat, element_refs: Nat, repeats: Nat,
                              i64_prefix: Eq[prefix <= 9223372036854775807, True],
                              accepted: Eq[described_header_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True]) -> DescribedHeader[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats]:
    alignment = described_alignment_guard(prefix, stride, element_refs)
    repeat = described_repeat_guard(prefix, stride, element_refs, repeats)
    sizes = described_header_sizes(descriptor_bytes, prefix, stride, fixed_refs, element_refs)
    tail = repeat and alignment
    geometry = sizes and tail
    rest = version == 1 and geometry
    present = not_true(missing, band_left(not missing, rest, accepted))
    a = band_right(not missing, rest, accepted)
    ver = nat_eq_true(version, 1, band_left(version == 1, geometry, a))
    b = band_right(version == 1, geometry, a)
    size = accepted_described_sizes(descriptor_bytes, prefix, stride, fixed_refs, element_refs, band_left(sizes, tail, b))
    c = band_right(sizes, tail, b)
    return DescribedHeaderChecked(present, ver, size, accepted_repeat_guard(prefix, stride, element_refs, repeats, i64_prefix,
        band_left(repeat, alignment, c)), band_right(repeat, alignment, c))


class ValidElementWord[stride: Nat, previous: Int, value: Int](Data):
    pass


@dataclass(frozen=True)
class ElementWord[stride: Nat, previous: Int, offset: Nat](ValidElementWord[stride, previous, nonneg(offset)]):
    within: Eq[offset + 8 <= stride, True]
    alignment: Eq[mod(offset, 8), 0]
    increasing: Eq[previous < nonneg(offset), True]


def accepted_repeated_dispatch(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                               fixed_refs: Nat, element_refs: Nat, repeats: Nat, i64_prefix: Eq[prefix <= 9223372036854775807, True],
                               accepted: Eq[described_header_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True],
                               visitor_version: Nat, immutable: Eq[visitor_version, version]) -> Eq[described_counted_branch(visitor_version), False]:
    checked = accepted_described_header(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, i64_prefix, accepted)
    match checked:
        case DescribedHeaderChecked(_, version_one, _, _, _):
            return immutable_v1_dispatch(version, version_one, visitor_version, immutable)


def accepted_repeated_not_deferred(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                                   fixed_refs: Nat, element_refs: Nat, repeats: Nat, i64_prefix: Eq[prefix <= 9223372036854775807, True],
                                   accepted: Eq[described_header_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True],
                                   visitor_version: Nat, immutable: Eq[visitor_version, version]) -> Eq[described_deferred_branch(visitor_version), False]:
    checked = accepted_described_header(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, i64_prefix, accepted)
    match checked:
        case DescribedHeaderChecked(_, version_one, _, _, _):
            return immutable_v1_not_deferred(version, version_one, visitor_version, immutable)


def accepted_element_word(stride: Nat, previous: Int, value: Int,
                           accepted: Eq[element_word_ok(stride, previous, value), True]) -> ValidElementWord[stride, previous, value]:
    match value:
        case nonneg(offset):
            checks = mod(offset, 8) == 0 and previous < nonneg(offset)
            bound = offset <= monus(stride, 8) and checks
            geometry = 8 <= stride and bound
            a = band_right(nonneg(0) <= nonneg(offset), geometry, accepted)
            minimum = band_left(8 <= stride, bound, a)
            b = band_right(8 <= stride, bound, a)
            end = band_left(offset <= monus(stride, 8), checks, b)
            c = band_right(offset <= monus(stride, 8), checks, b)
            return ElementWord(linear(end, monus_back(stride, 8, minimum)),
                nat_eq_true(mod(offset, 8), 0, band_left(mod(offset, 8) == 0, previous < nonneg(offset), c)),
                band_right(mod(offset, 8) == 0, previous < nonneg(offset), c))
        case _:
            return impossible(accepted)


class ValidElementTable[read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, previous: Int, index: Nat, count: Nat](Data):
    pass


@dataclass(frozen=True)
class ElementEnd[read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, previous: Int, index: Nat](ValidElementTable[read, stride, fixed_refs, previous, index, 0]):
    pass


@dataclass(frozen=True)
class ElementSlot[read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, previous: Int, index: Nat, rest: Nat](ValidElementTable[read, stride, fixed_refs, previous, index, suc(rest)]):
    word: ValidElementWord[stride, previous, read(40 + (fixed_refs + index) * 8)]
    tail: ValidElementTable[read, stride, fixed_refs, read(40 + (fixed_refs + index) * 8), index + 1, rest]


def accepted_element_table(read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, previous: Int, index: Nat, count: Nat,
                           accepted: Eq[element_table_ok(read, stride, fixed_refs, previous, index, count), True]) -> ValidElementTable[read, stride, fixed_refs, previous, index, count]:
    match count:
        case 0:
            return ElementEnd()
        case _:
            value = read(40 + (fixed_refs + index) * 8)
            head = element_word_ok(stride, previous, value)
            tail = element_table_ok(read, stride, fixed_refs, value, index + 1, count - 1)
            return ElementSlot(accepted_element_word(stride, previous, value, band_left(head, tail, accepted)),
                accepted_element_table(read, stride, fixed_refs, value, index + 1, count - 1, band_right(head, tail, accepted)))


class DescribedValidation[missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int, fixed_refs: Int,
                          element_refs: Int, repeats: Int, read: Fn[Nat, Int]](Data):
    pass


@dataclass(frozen=True)
class DescribedValidated[missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int, fixed_refs: Int,
                         element_refs: Int, repeats: Int, read: Fn[Nat, Int]](DescribedValidation[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read]):
    nonnegative: Eq[fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True]
    header: DescribedHeader[missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats)]
    fixed: ValidFixedTable[read, pos(prefix), 24, 0, pos(fixed_refs)]
    elements: ValidElementTable[read, pos(stride), pos(fixed_refs), negsuc(7), 0, pos(element_refs)]
    extent: Eq[described_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read),
               nonneg(described_extent(pos(prefix), pos(stride), pos(repeats)))]


def accepted_described_descriptor(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                                  fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                                  i64_prefix: Eq[pos(prefix) <= 9223372036854775807, True],
                                  accepted: Eq[described_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), True]) -> DescribedValidation[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read]:
    domain = fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats)
    header = described_header_ok(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats))
    fixed = fixed_table_ok(read, pos(prefix), 24, 0, pos(fixed_refs))
    elements = element_table_ok(read, pos(stride), pos(fixed_refs), negsuc(7), 0, pos(element_refs))
    good_input = band_left(domain, header and (fixed and elements), accepted)
    rest = band_right(domain, header and (fixed and elements), accepted)
    h = accepted_described_header(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats), i64_prefix,
        band_left(header, fixed and elements, rest))
    tables = band_right(header, fixed and elements, rest)
    match h:
        case DescribedHeaderChecked(_, _, sizes, _, _):
            match sizes:
                case DescribedSized(_, minimum, _, _):
                    return DescribedValidated(good_input, h, accepted_fixed_table(read, pos(prefix), 24, 0, pos(fixed_refs), minimum, band_left(fixed, elements, tables)),
                        accepted_element_table(read, pos(stride), pos(fixed_refs), negsuc(7), 0, pos(element_refs), band_right(fixed, elements, tables)), rewrite(accepted, Refl()))


# Normalize the actual accepted loops into one ordered table certificate,
# preserving the exact descriptor address. The lower bound advances by a
# full word: strict monotonicity + both 8-byte alignments proves the gap.
class CheckedTable[read: Fn[Nat, Nat], base: Nat, lower: Nat, limit: Nat, index: Nat, count: Nat](Data):
    pass


@dataclass(frozen=True)
class CheckedEnd[read: Fn[Nat, Nat], base: Nat, lower: Nat, limit: Nat, index: Nat](CheckedTable[read, base, lower, limit, index, 0]):
    pass


@dataclass(frozen=True)
class CheckedSlot[read: Fn[Nat, Nat], base: Nat, lower: Nat, limit: Nat, index: Nat, rest: Nat](CheckedTable[read, base, lower, limit, index, suc(rest)]):
    lower_bound: Eq[lower <= read(40 + (base + index) * 8), True]
    upper_bound: Eq[read(40 + (base + index) * 8) + 8 <= limit, True]
    aligned: Eq[mod(read(40 + (base + index) * 8), 8), 0]
    following: CheckedTable[read, base, read(40 + (base + index) * 8) + 8, limit, index + 1, rest]


class CheckedWord[value: Nat, lower: Nat, limit: Nat](Data):
    pass


@dataclass(frozen=True)
class WordInTable[value: Nat, lower: Nat, limit: Nat](CheckedWord[value, lower, limit]):
    minimum: Eq[lower <= value, True]
    maximum: Eq[value + 8 <= limit, True]
    aligned: Eq[mod(value, 8), 0]



def checked_fixed_word(prefix: Nat, previous: Nat, value: Int,
                       word: ValidFixedWord[prefix, previous, value],
                       aligned_previous: Eq[mod(previous, 8), 0]) -> CheckedWord[pos(value), previous + 8, prefix]:
    match value:
        case nonneg(offset):
            match word:
                case AlignedWord(_, inside, aligned, order):
                    return WordInTable(aligned_strict_disjoint(previous, offset, aligned_previous, aligned, order), inside, aligned)
        case _:
            return impossible(word)


def checked_element_word(stride: Nat, previous: Nat, value: Int,
                         word: ValidElementWord[stride, nonneg(previous), value],
                         aligned_previous: Eq[mod(previous, 8), 0]) -> CheckedWord[pos(value), previous + 8, stride]:
    match value:
        case nonneg(offset):
            match word:
                case ElementWord(inside, aligned, order):
                    return WordInTable(aligned_strict_disjoint(previous, offset, aligned_previous, aligned, linear(order)), inside, aligned)
        case _:
            return impossible(word)


def checked_first_element_word(stride: Nat, value: Int,
                               word: ValidElementWord[stride, negsuc(7), value]) -> CheckedWord[pos(value), 0, stride]:
    match value:
        case nonneg(offset):
            match word:
                case ElementWord(inside, aligned, _):
                    return WordInTable(linear(), inside, aligned)
        case _:
            return impossible(word)


def checked_fixed_table(read: Fn[Nat, Int], prefix: Nat, previous: Nat, index: Nat, count: Nat,
                        table: ValidFixedTable[read, prefix, previous, index, count],
                        aligned_previous: Eq[mod(previous, 8), 0]) -> CheckedTable[lambda address: pos(read(address)), 0, previous + 8, prefix, index, count]:
    match count:
        case 0:
            return CheckedEnd()
        case _:
            match table:
                case TableSlot(word, tail):
                    raw = read(40 + index * 8)
                    match checked_fixed_word(prefix, previous, raw, word, aligned_previous):
                        case WordInTable(minimum, inside, aligned):
                            return CheckedSlot(rewrite(zero_add(index), minimum), rewrite(zero_add(index), inside), rewrite(zero_add(index), aligned),
                                rewrite(zero_add(index), checked_fixed_table(read, prefix, pos(raw), index + 1, count - 1, tail, aligned)))


def checked_element_nonnegative(stride: Nat, previous: Int, value: Int,
                                word: ValidElementWord[stride, previous, value]) -> Eq[value, nonneg(pos(value))]:
    match value:
        case nonneg(offset):
            return Refl()
        case _:
            return impossible(word)


def checked_element_tail(read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, previous: Nat, index: Nat, count: Nat,
                         table: ValidElementTable[read, stride, fixed_refs, nonneg(previous), index, count],
                         aligned_previous: Eq[mod(previous, 8), 0]) -> CheckedTable[lambda address: pos(read(address)), fixed_refs, previous + 8, stride, index, count]:
    match count:
        case 0:
            return CheckedEnd()
        case _:
            match table:
                case ElementSlot(word, tail):
                    raw = read(40 + (fixed_refs + index) * 8)
                    nonnegative = checked_element_nonnegative(stride, nonneg(previous), raw, word)
                    match checked_element_word(stride, previous, raw, word, aligned_previous):
                        case WordInTable(minimum, inside, aligned):
                            return CheckedSlot(minimum, inside, aligned,
                                checked_element_tail(read, stride, fixed_refs, pos(raw), index + 1, count - 1,
                                    rewrite(sym(nonnegative), tail), aligned))


def checked_element_table(read: Fn[Nat, Int], stride: Nat, fixed_refs: Nat, count: Nat,
                          table: ValidElementTable[read, stride, fixed_refs, negsuc(7), 0, count]) -> CheckedTable[lambda address: pos(read(address)), fixed_refs, 0, stride, 0, count]:
    match count:
        case 0:
            return CheckedEnd()
        case _:
            match table:
                case ElementSlot(word, tail):
                    raw = read(40 + (fixed_refs + 0) * 8)
                    nonnegative = checked_element_nonnegative(stride, negsuc(7), raw, word)
                    match checked_first_element_word(stride, raw, word):
                        case WordInTable(minimum, inside, aligned):
                            return CheckedSlot(minimum, inside, aligned,
                                checked_element_tail(read, stride, fixed_refs, pos(raw), 1, count - 1,
                                    rewrite(sym(nonnegative), tail), aligned))


def checked_word_later(value: Nat, lower: Nat, previous: Nat, limit: Nat,
                       head: Eq[lower <= previous, True], word: CheckedWord[value, previous + 8, limit]) -> CheckedWord[value, lower, limit]:
    match word:
        case WordInTable(minimum, maximum, aligned):
            return WordInTable(linear(head, minimum), maximum, aligned)


def checked_word_at(read: Fn[Nat, Nat], base: Nat, lower: Nat, limit: Nat, index: Nat, count: Nat,
                    table: CheckedTable[read, base, lower, limit, index, count], ordinal: Nat,
                    after: Eq[index <= ordinal, True], inside: Eq[ordinal < index + count, True]) -> CheckedWord[read(40 + (base + ordinal) * 8), lower, limit]:
    match count:
        case 0:
            return absurd(linear(after, inside))
        case _:
            match table:
                case CheckedSlot(first, last, aligned, following):
                    return decided(index < ordinal,
                        lambda later: checked_word_later(read(40 + (base + ordinal) * 8), lower, read(40 + (base + index) * 8), limit, first,
                            checked_word_at(read, base, read(40 + (base + index) * 8) + 8, limit, index + 1, count - 1, following,
                                ordinal, lt_suc_le(index, ordinal, later), linear(inside))),
                        lambda here: rewrite(le_antisym(ordinal, index, lt_false_le(index, ordinal, here), after),
                            WordInTable(first, last, aligned)))


def word_lower(value: Nat, lower: Nat, limit: Nat, word: CheckedWord[value, lower, limit]) -> Eq[lower <= value, True]:
    match word:
        case WordInTable(minimum, _, _):
            return minimum


def word_upper(value: Nat, lower: Nat, limit: Nat, word: CheckedWord[value, lower, limit]) -> Eq[value + 8 <= limit, True]:
    match word:
        case WordInTable(_, maximum, _):
            return maximum


def word_aligned(value: Nat, lower: Nat, limit: Nat, word: CheckedWord[value, lower, limit]) -> Eq[mod(value, 8), 0]:
    match word:
        case WordInTable(_, _, aligned):
            return aligned


def checked_table_pair_order(read: Fn[Nat, Nat], base: Nat, lower: Nat, limit: Nat, index: Nat, count: Nat,
                             table: CheckedTable[read, base, lower, limit, index, count], i: Nat, j: Nat,
                             after: Eq[index <= i, True], earlier: Eq[i < j, True],
                             inside: Eq[j < index + count, True]) -> Eq[
        read(40 + (base + i) * 8) + 8 <= read(40 + (base + j) * 8), True]:
    match count:
        case 0:
            return absurd(linear(after, earlier, inside))
        case _:
            match table:
                case CheckedSlot(_, _, _, following):
                    return decided(index < i,
                        lambda later: checked_table_pair_order(read, base, read(40 + (base + index) * 8) + 8, limit, index + 1, count - 1,
                            following, i, j, lt_suc_le(index, i, later), earlier, linear(inside)),
                        lambda here: rewrite(le_antisym(i, index, lt_false_le(index, i, here), after),
                            word_lower(read(40 + (base + j) * 8), read(40 + (base + index) * 8) + 8, limit,
                                checked_word_at(read, base, read(40 + (base + index) * 8) + 8, limit, index + 1, count - 1,
                                    following, j, linear(after, earlier), linear(inside)))))


def table_word_at(read: Fn[Nat, Nat], base: Nat, lower: Nat, limit: Nat, count: Nat,
                  table: CheckedTable[read, base, lower, limit, 0, count], i: Nat,
                  inside: Eq[i < count, True]) -> CheckedWord[read(40 + (base + i) * 8), lower, limit]:
    return checked_word_at(read, base, lower, limit, 0, count, table, i, linear(), rewrite(zero_add(count), inside))


def fixed_table_word_at(read: Fn[Nat, Nat], prefix: Nat, fixed_refs: Nat,
                        table: CheckedTable[read, 0, 32, prefix, 0, fixed_refs], i: Nat,
                        inside: Eq[i < fixed_refs, True]) -> CheckedWord[read(40 + i * 8), 32, prefix]:
    return rewrite(sym(zero_add(i)), table_word_at(read, 0, 32, prefix, fixed_refs, table, i, inside))


def fixed_table_pair_order(read: Fn[Nat, Nat], prefix: Nat, fixed_refs: Nat,
                           table: CheckedTable[read, 0, 32, prefix, 0, fixed_refs], i: Nat, j: Nat,
                           order: Eq[i < j, True], inside: Eq[j < fixed_refs, True]) -> Eq[
        read(40 + i * 8) + 8 <= read(40 + j * 8), True]:
    return rewrite(sym(zero_add(i)), rewrite(sym(zero_add(j)),
        checked_table_pair_order(read, 0, 32, prefix, 0, fixed_refs, table, i, j, linear(), order,
            rewrite(zero_add(fixed_refs), inside))))


class AdmittedGeometry[read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                       element_refs: Nat, repeats: Nat](Data):
    pass


@dataclass(frozen=True)
class AdmittedLayout[read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                     element_refs: Nat, repeats: Nat](AdmittedGeometry[read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats]):
    exact_bytes: Eq[descriptor_bytes, 40 + (fixed_refs + element_refs) * 8]
    prefix_minimum: Eq[32 <= prefix, True]
    fixed_capacity: Eq[32 + fixed_refs * 8 <= prefix, True]
    element_capacity: Eq[element_refs * 8 <= stride, True]
    safe_extent: Eq[described_extent(prefix, stride, repeats) <= 9223372036854775807, True]
    alignment: Eq[described_alignment_guard(prefix, stride, element_refs), True]
    fixed_table: CheckedTable[read, 0, 32, prefix, 0, fixed_refs]
    element_table: CheckedTable[read, fixed_refs, 0, stride, 0, element_refs]


def admitted_geometry(read: Fn[Nat, Int], missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int,
                       stride: Int, fixed_refs: Int, element_refs: Int, repeats: Int,
                       i64_prefix: Eq[pos(prefix) <= 9223372036854775807, True],
                       accepted: Eq[described_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), True]) -> AdmittedGeometry[
        lambda address: pos(read(address)), pos(descriptor_bytes), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats)]:
    validated = accepted_described_descriptor(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read, i64_prefix, accepted)
    match validated:
        case DescribedValidated(_, header, fixed, elements, _):
            match header:
                case DescribedHeaderChecked(_, _, sizes, safe, alignment):
                    match sizes:
                        case DescribedSized(exact, minimum, fixed_cap, element_cap):
                            return AdmittedLayout(exact, minimum, fixed_cap, element_cap, safe, alignment,
                                checked_fixed_table(read, pos(prefix), 24, 0, pos(fixed_refs), fixed, Refl()),
                                checked_element_table(read, pos(stride), pos(fixed_refs), pos(element_refs), elements))


def admitted_slot_end(read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                       element_refs: Nat, repeats: Nat, geometry: AdmittedGeometry[read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats],
                       cursor: Nat, inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True]) -> Eq[
        described_offset(read, prefix, stride, fixed_refs, element_refs, cursor) + 8 <= described_extent(prefix, stride, repeats), True]:
    match geometry:
        case AdmittedLayout(_, _, _, _, _, _, fixed, elements):
            return described_slot_end(read, prefix, stride, fixed_refs, element_refs, repeats, cursor, inside,
                lambda i: lambda p: word_upper(read(40 + i * 8), 32, prefix, fixed_table_word_at(read, prefix, fixed_refs, fixed, i, p)),
                lambda i: lambda p: word_upper(read(40 + (fixed_refs + i) * 8), 0, stride, table_word_at(read, fixed_refs, 0, stride, element_refs, elements, i, p)))


def admitted_slot_payload(read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                           element_refs: Nat, repeats: Nat, geometry: AdmittedGeometry[read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats],
                           cursor: Nat) -> Eq[32 <= described_offset(read, prefix, stride, fixed_refs, element_refs, cursor), True]:
    match geometry:
        case AdmittedLayout(_, minimum, _, _, _, _, fixed, _):
            return described_slot_payload(read, prefix, stride, fixed_refs, element_refs, cursor, minimum,
                lambda i: lambda p: word_lower(read(40 + i * 8), 32, prefix, fixed_table_word_at(read, prefix, fixed_refs, fixed, i, p)))


def admitted_indices_disjoint(read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                               element_refs: Nat, repeats: Nat, geometry: AdmittedGeometry[read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats],
                               i: Nat, j: Nat, earlier: Eq[i < j, True], inside: Eq[j < described_total(fixed_refs, element_refs, repeats), True]) -> Eq[
        described_offset(read, prefix, stride, fixed_refs, element_refs, i) + 8 <= described_offset(read, prefix, stride, fixed_refs, element_refs, j), True]:
    match geometry:
        case AdmittedLayout(_, _, _, _, _, _, fixed, elements):
            return described_indices_disjoint(read, prefix, stride, fixed_refs, element_refs, repeats, i, j, earlier, inside,
                lambda k: lambda p: word_upper(read(40 + k * 8), 32, prefix, fixed_table_word_at(read, prefix, fixed_refs, fixed, k, p)),
                lambda a: lambda b: lambda order: lambda bound: fixed_table_pair_order(read, prefix, fixed_refs, fixed, a, b, order, bound),
                lambda k: lambda p: word_upper(read(40 + (fixed_refs + k) * 8), 0, stride, table_word_at(read, fixed_refs, 0, stride, element_refs, elements, k, p)),
                lambda a: lambda b: lambda order: lambda bound: checked_table_pair_order(read, fixed_refs, 0, stride, 0, element_refs, elements, a, b, linear(), order, rewrite(zero_add(element_refs), bound)))


def admitted_total_within_i64(read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                              element_refs: Nat, repeats: Nat, geometry: AdmittedGeometry[read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats]) -> Eq[
        described_total(fixed_refs, element_refs, repeats) <= 9223372036854775807, True]:
    match geometry:
        case AdmittedLayout(_, _, fixed_cap, elem_cap, safe, _, _, _):
            return linear(described_count_capacity(prefix, stride, fixed_refs, element_refs, repeats, fixed_cap, elem_cap), safe)


class AlignedAddress[offset: Nat](Data):
    pass


@dataclass(frozen=True)
class AlignedAddressWord[offset: Nat, word: Nat](AlignedAddress[offset]):
    exact: Eq[offset, 8 * word]


def aligned_repeated_address(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat, repeats: Nat,
                             alignment: Eq[described_alignment_guard(prefix, stride, element_refs), True],
                             elements: CheckedTable[read, fixed_refs, 0, stride, 0, element_refs], remaining: Nat,
                             inside: Eq[remaining < element_refs * repeats, True]) -> AlignedAddress[
        prefix + div(remaining, element_refs) * stride + read(40 + (fixed_refs + mod(remaining, element_refs)) * 8)]:
    positive = repeated_divisor_positive(remaining, element_refs, repeats, inside)
    r = mod(remaining, element_refs)
    word = read(40 + (fixed_refs + r) * 8)
    return AlignedAddressWord(repeated_word_alignment(prefix, stride, div(remaining, element_refs), word,
        accepted_prefix_alignment(prefix, stride, element_refs, positive, alignment),
        accepted_stride_alignment(prefix, stride, element_refs, positive, alignment),
        word_aligned(word, 0, stride, table_word_at(read, fixed_refs, 0, stride, element_refs, elements, r,
            element_reference_inside(remaining, element_refs, repeats, inside)))))



def admitted_slot_alignment(read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                             element_refs: Nat, repeats: Nat, geometry: AdmittedGeometry[read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats],
                             cursor: Nat, inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True]) -> AlignedAddress[
        described_offset(read, prefix, stride, fixed_refs, element_refs, cursor)]:
    match geometry:
        case AdmittedLayout(_, _, _, _, _, alignment, fixed, elements):
            return decided(cursor < fixed_refs,
                lambda first: rewrite(first, AlignedAddressWord(aligned_word_exact(read(40 + cursor * 8),
                    word_aligned(read(40 + cursor * 8), 32, prefix, fixed_table_word_at(read, prefix, fixed_refs, fixed, cursor, first))))),
                lambda second: rewrite(second, aligned_repeated_address(read, prefix, stride, fixed_refs, element_refs, repeats, alignment, elements,
                    monus(cursor, fixed_refs), remaining_inside(fixed_refs, element_refs, repeats, cursor, second, inside))))


def admitted_slot_i64(read: Fn[Nat, Nat], descriptor_bytes: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                       element_refs: Nat, repeats: Nat, geometry: AdmittedGeometry[read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats],
                       cursor: Nat, inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True]) -> Eq[
        described_offset(read, prefix, stride, fixed_refs, element_refs, cursor) + 8 <= 9223372036854775807, True]:
    match geometry:
        case AdmittedLayout(_, _, _, _, safe, _, _, _):
            return linear(admitted_slot_end(read, descriptor_bytes, prefix, stride, fixed_refs, element_refs, repeats, geometry, cursor, inside), safe)


def rejected_described_descriptor(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                                  fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                                  rejected: Eq[described_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), False]) -> Eq[
        described_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), negsuc(0)]:
    return rewrite(rejected, Refl())


def described_allowed_slot(read: Fn[Nat, Nat], prefix: Nat, stride: Nat, fixed_refs: Nat, element_refs: Nat,
                            repeats: Nat, cursor: Nat, allowed: Fn[Nat, Bool],
                            inside: Eq[cursor < described_total(fixed_refs, element_refs, repeats), True],
                            fixed_map: Pi[Nat, lambda i: Fn[Eq[i < fixed_refs, True], Eq[allowed(read(40 + i * 8)), True]]],
                            element_map: Pi[Nat, lambda e: Fn[Eq[e < repeats, True], Pi[Nat, lambda r: Fn[Eq[r < element_refs, True],
                                Eq[allowed(prefix + e * stride + read(40 + (fixed_refs + r) * 8)), True]]]]]) -> Eq[
        allowed(described_offset(read, prefix, stride, fixed_refs, element_refs, cursor)), True]:
    return decided(cursor < fixed_refs,
        lambda first: rewrite(first, fixed_map(cursor)(first)),
        lambda second: rewrite(second, element_map(div(monus(cursor, fixed_refs), element_refs))(
            element_index_inside(monus(cursor, fixed_refs), element_refs, repeats,
                remaining_inside(fixed_refs, element_refs, repeats, cursor, second, inside)))(mod(monus(cursor, fixed_refs), element_refs))(
            element_reference_inside(monus(cursor, fixed_refs), element_refs, repeats,
                remaining_inside(fixed_refs, element_refs, repeats, cursor, second, inside)))))


def no_scalar_edges_from_tables(read: Fn[Nat, Nat], owner: Nat, prefix: Nat, stride: Nat, fixed_refs: Nat,
                               element_refs: Nat, repeats: Nat, cursor: Nat, budget: Nat, allowed: Fn[Nat, Bool],
                               fixed_map: Pi[Nat, lambda i: Fn[Eq[i < fixed_refs, True], Eq[allowed(read(40 + i * 8)), True]]],
                               element_map: Pi[Nat, lambda e: Fn[Eq[e < repeats, True], Pi[Nat, lambda r: Fn[Eq[r < element_refs, True],
                                   Eq[allowed(prefix + e * stride + read(40 + (fixed_refs + r) * 8)), True]]]]]) -> Eq[
        only_owned_slots(owner, allowed, described_visit(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor, budget)), True]:
    return no_scalar_edges_described(read, owner, prefix, stride, fixed_refs, element_refs, repeats, cursor, budget, allowed,
        lambda i: lambda inside: described_allowed_slot(read, prefix, stride, fixed_refs, element_refs, repeats, i, allowed, inside, fixed_map, element_map))


def described_next_terminal(total: Nat, cursor: Nat, budget: Nat,
                            finished: Eq[cursor + described_examined(total, cursor, budget) < total, False]) -> Eq[described_next(total, cursor, budget), negsuc(0)]:
    return rewrite(finished, Refl())


def described_next_continues(total: Nat, cursor: Nat, budget: Nat,
                             pending: Eq[cursor + described_examined(total, cursor, budget) < total, True]) -> Eq[
        described_next(total, cursor, budget), nonneg(cursor + described_examined(total, cursor, budget))]:
    return rewrite(pending, Refl())
