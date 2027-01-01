"""FIXED validator acceptance, private binding and exact callback trace."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import At, Cell, Count, Field, Link, Ptr, Slot, is_null
from pcc.proof.arithmetic import band_left, band_right, both, monus_back, nat_eq_refl, nat_eq_true, not_true
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, absurd, cong, decided, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, nonneg, negsuc, rewrite, linear, impossible, suc
from pcc.proof.described_fixed_slots_source import (described_counted_branch, described_deferred_branch, fixed_visit, fixed_header_sizes, fixed_header_ok, fixed_word_nat_ok, fixed_word_ok, fixed_table_ok, fixed_inputs_nonnegative, fixed_descriptor_ok, fixed_extent_projection, fixed_bind_ok, fixed_bind_trace, MetadataWrite, Write)
from pcc.proof.division import div, division, mod, mod_less
from pcc.proof.integer import int_eq_true, pos


def ordinals(total: Nat, cursor: Nat, budget: Nat) -> List[Nat]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(cursor, ordinals(total, cursor + 1, budget - 1)) if cursor < total else Nil()


def mapped_slots(read: Fn[Nat, Nat], owner: Nat, items: List[Nat]) -> List[Slot]:
    match items:
        case Nil():
            return Nil()
        case Cons(i, rest):
            return Cons(Field(At(owner, read(40 + i * 8)), nonneg(1)), mapped_slots(read, owner, rest))


def exact_trace(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat) -> Eq[fixed_visit(read, owner, total, cursor, budget), mapped_slots(read, owner, ordinals(total, cursor, budget))]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda yes: rewrite(yes, cong(lambda rest: Cons(Field(At(owner, read(40 + cursor * 8)), nonneg(1)), rest), exact_trace(read, owner, total, cursor + 1, budget - 1))),
                lambda no: rewrite(no, Refl()))


def bounded_ordinals(items: List[Nat], first: Nat, total: Nat) -> Bool:
    match items:
        case Nil():
            return True
        case Cons(i, rest):
            return first <= i and (i < total and bounded_ordinals(rest, first, total))


def ordinals_in_range(total: Nat, cursor: Nat, budget: Nat, first: Nat, before: Eq[first <= cursor, True]) -> Eq[bounded_ordinals(ordinals(total, cursor, budget), first, total), True]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda inside: rewrite(inside, both(before, both(inside, ordinals_in_range(total, cursor + 1, budget - 1, first, linear(before))))),
                lambda outside: rewrite(outside, Refl()))


def only_owned_slots(owner: Nat, allowed: Fn[Nat, Bool], visits: List[Slot]) -> Bool:
    match visits:
        case Nil():
            return True
        case Cons(Field(At(base, offset), role), rest):
            return base == owner and (role == nonneg(1) and (allowed(offset) and only_owned_slots(owner, allowed, rest)))
        case Cons(_, _):
            return False


def no_scalar_edges(read: Fn[Nat, Nat], owner: Nat, total: Nat, cursor: Nat, budget: Nat, allowed: Fn[Nat, Bool],
                    descriptor: Pi[Nat, lambda i: Fn[Eq[i < total, True], Eq[allowed(read(40 + i * 8)), True]]]) -> Eq[only_owned_slots(owner, allowed, fixed_visit(read, owner, total, cursor, budget)), True]:
    match budget:
        case 0:
            return Refl()
        case _:
            return decided(cursor < total,
                lambda inside: rewrite(inside, both(nat_eq_refl(owner), both(Refl(), both(descriptor(cursor)(inside), no_scalar_edges(read, owner, total, cursor + 1, budget - 1, allowed, descriptor))))),
                lambda outside: rewrite(outside, Refl()))


# Concrete payload maps from the unchanged Go 1.27.3 internal/abi RegArgs
# compiler type metadata. The shared described header is 32 bytes; the
# descriptor table begins at byte 40. The fixed trace proof is independent
# of whether the language's eventual representation uses this shape.


def amd64_offset_at(address: Nat) -> Nat:
    return address + 184


def amd64_owned_offsets(offset: Nat) -> Bool:
    return (
        offset == 224 or offset == 232 or offset == 240 or offset == 248 or
        offset == 256 or offset == 264 or offset == 272 or offset == 280 or
        offset == 288
    )


def amd64_actual_slots(owner: Nat) -> List[Slot]:
    return Cons(Field(At(owner, 224), nonneg(1)), Cons(Field(At(owner, 232), nonneg(1)), Cons(Field(At(owner, 240), nonneg(1)), Cons(Field(At(owner, 248), nonneg(1)), Cons(Field(At(owner, 256), nonneg(1)), Cons(Field(At(owner, 264), nonneg(1)), Cons(Field(At(owner, 272), nonneg(1)), Cons(Field(At(owner, 280), nonneg(1)), Cons(Field(At(owner, 288), nonneg(1)), Nil())))))))))


def amd64_exact_offsets(owner: Nat) -> Eq[fixed_visit(amd64_offset_at, owner, 9, 0, 9), amd64_actual_slots(owner)]:
    return Refl()


def amd64_no_scalar_edges(owner: Nat) -> Eq[only_owned_slots(owner, amd64_owned_offsets, fixed_visit(amd64_offset_at, owner, 9, 0, 9)), True]:
    return rewrite(nat_eq_refl(owner), Refl())


def arm64_offset_at(address: Nat) -> Nat:
    return address + 248


def arm64_owned_offsets(offset: Nat) -> Bool:
    return (
        offset == 288 or offset == 296 or offset == 304 or offset == 312 or
        offset == 320 or offset == 328 or offset == 336 or offset == 344 or
        offset == 352 or offset == 360 or offset == 368 or offset == 376 or
        offset == 384 or offset == 392 or offset == 400 or offset == 408
    )


def arm64_actual_slots(owner: Nat) -> List[Slot]:
    return Cons(Field(At(owner, 288), nonneg(1)), Cons(Field(At(owner, 296), nonneg(1)), Cons(Field(At(owner, 304), nonneg(1)), Cons(Field(At(owner, 312), nonneg(1)), Cons(Field(At(owner, 320), nonneg(1)), Cons(Field(At(owner, 328), nonneg(1)), Cons(Field(At(owner, 336), nonneg(1)), Cons(Field(At(owner, 344), nonneg(1)), Cons(Field(At(owner, 352), nonneg(1)), Cons(Field(At(owner, 360), nonneg(1)), Cons(Field(At(owner, 368), nonneg(1)), Cons(Field(At(owner, 376), nonneg(1)), Cons(Field(At(owner, 384), nonneg(1)), Cons(Field(At(owner, 392), nonneg(1)), Cons(Field(At(owner, 400), nonneg(1)), Cons(Field(At(owner, 408), nonneg(1)), Nil()))))))))))))))))


def arm64_exact_offsets(owner: Nat) -> Eq[fixed_visit(arm64_offset_at, owner, 16, 0, 16), arm64_actual_slots(owner)]:
    return Refl()


def arm64_no_scalar_edges(owner: Nat) -> Eq[only_owned_slots(owner, arm64_owned_offsets, fixed_visit(arm64_offset_at, owner, 16, 0, 16)), True]:
    return rewrite(nat_eq_refl(owner), Refl())


class ValidFixedWord[prefix: Nat, previous: Nat, value: Int](Data):
    """An aligned slot wholly inside the payload and strictly after previous."""


@dataclass(frozen=True)
class AlignedWord[prefix: Nat, previous: Nat, offset: Nat](ValidFixedWord[prefix, previous, nonneg(offset)]):
    in_payload: Eq[32 <= offset, True]
    inside_extent: Eq[offset + 8 <= prefix, True]
    alignment: Eq[mod(offset, 8), 0]
    in_order: Eq[previous < offset, True]


def accepted_fixed_word(prefix: Nat, previous: Nat, value: Int, minimum: Eq[32 <= prefix, True],
                        accepted: Eq[fixed_word_ok(prefix, previous, value), True]) -> ValidFixedWord[prefix, previous, value]:
    match value:
        case nonneg(offset):
            good = band_right(nonneg(0) <= nonneg(offset), fixed_word_nat_ok(prefix, previous, offset), accepted)
            lower = band_left(32 <= offset, offset <= monus(prefix, 8) and (mod(offset, 8) == 0 and previous < offset), good)
            inner = band_right(32 <= offset, offset <= monus(prefix, 8) and (mod(offset, 8) == 0 and previous < offset), good)
            upper = band_left(offset <= monus(prefix, 8), mod(offset, 8) == 0 and previous < offset, inner)
            rest = band_right(offset <= monus(prefix, 8), mod(offset, 8) == 0 and previous < offset, inner)
            align = nat_eq_true(mod(offset, 8), 0, band_left(mod(offset, 8) == 0, previous < offset, rest))
            order = band_right(mod(offset, 8) == 0, previous < offset, rest)
            return AlignedWord(lower, linear(upper, monus_back(prefix, 8, linear(minimum))), align, order)
        case _:
            return impossible(accepted)


class ValidFixedTable[read: Fn[Nat, Int], prefix: Nat, previous: Nat, index: Nat, count: Nat](Data):
    """Every word in the accepted fixed descriptor table, in increasing order."""


@dataclass(frozen=True)
class TableEnd[read: Fn[Nat, Int], prefix: Nat, previous: Nat, index: Nat](ValidFixedTable[read, prefix, previous, index, 0]):
    pass


@dataclass(frozen=True)
class TableSlot[read: Fn[Nat, Int], prefix: Nat, previous: Nat, index: Nat, rest: Nat](ValidFixedTable[read, prefix, previous, index, suc(rest)]):
    word: ValidFixedWord[prefix, previous, read(40 + index * 8)]
    tail: ValidFixedTable[read, prefix, pos(read(40 + index * 8)), index + 1, rest]


def accepted_fixed_table(read: Fn[Nat, Int], prefix: Nat, previous: Nat, index: Nat, count: Nat,
                         minimum: Eq[32 <= prefix, True], accepted: Eq[fixed_table_ok(read, prefix, previous, index, count), True]) -> ValidFixedTable[read, prefix, previous, index, count]:
    match count:
        case 0:
            return TableEnd()
        case _:
            offset = read(40 + index * 8)
            here = band_left(fixed_word_ok(prefix, previous, offset), fixed_table_ok(read, prefix, pos(offset), index + 1, count - 1), accepted)
            there = band_right(fixed_word_ok(prefix, previous, offset), fixed_table_ok(read, prefix, pos(offset), index + 1, count - 1), accepted)
            return TableSlot(accepted_fixed_word(prefix, previous, offset, minimum, here),
                accepted_fixed_table(read, prefix, pos(offset), index + 1, count - 1, minimum, there))


def exact_descriptor_bytes(descriptor_bytes: Nat, fixed_refs: Nat, minimum: Eq[40 <= descriptor_bytes, True],
                           aligned: Eq[mod(descriptor_bytes, 8), 0], count: Eq[fixed_refs, div(monus(descriptor_bytes, 40), 8)]) -> Eq[descriptor_bytes, 40 + fixed_refs * 8]:
    payload = monus(descriptor_bytes, 40)
    back = monus_back(descriptor_bytes, 40, minimum)
    parts = division(payload, 8, linear())
    whole = division(descriptor_bytes, 8, linear())
    small = mod_less(payload, 8, linear())
    quotient = div(descriptor_bytes, 8)
    # Linear arithmetic alone works over fractions. Split on the two natural
    # quotients: either strict inequality gives a gap of at least one word,
    # whereas the actual remainder is less than eight bytes.
    return decided(quotient < fixed_refs + 5,
        lambda below: absurd(linear(back, parts, whole, small, aligned, count, below)),
        lambda ge: decided(fixed_refs + 5 < quotient,
            lambda above: absurd(linear(back, parts, whole, small, aligned, count, above)),
            lambda le: linear(whole, aligned, ge, le)))


class FixedSizeGeometry[descriptor_bytes: Nat, prefix: Nat, fixed_refs: Nat](Data):
    pass


@dataclass(frozen=True)
class Sized[descriptor_bytes: Nat, prefix: Nat, fixed_refs: Nat](FixedSizeGeometry[descriptor_bytes, prefix, fixed_refs]):
    header_fits: Eq[40 <= descriptor_bytes, True]
    bytes_aligned: Eq[mod(descriptor_bytes, 8), 0]
    exact_bytes: Eq[descriptor_bytes, 40 + fixed_refs * 8]
    minimum_prefix: Eq[32 <= prefix, True]
    reference_capacity: Eq[32 + fixed_refs * 8 <= prefix, True]


def accepted_fixed_sizes(descriptor_bytes: Nat, prefix: Nat, fixed_refs: Nat,
                         accepted: Eq[fixed_header_sizes(descriptor_bytes, prefix, fixed_refs), True]) -> FixedSizeGeometry[descriptor_bytes, prefix, fixed_refs]:
    available = div(monus(descriptor_bytes, 40), 8)
    last = monus(available, fixed_refs) == 0 and fixed_refs <= div(monus(prefix, 32), 8)
    refs = fixed_refs <= available and last
    sizes = 32 <= prefix and refs
    tail = mod(descriptor_bytes, 8) == 0 and sizes
    minimum = band_left(40 <= descriptor_bytes, tail, accepted)
    a = band_right(40 <= descriptor_bytes, tail, accepted)
    aligned = nat_eq_true(mod(descriptor_bytes, 8), 0, band_left(mod(descriptor_bytes, 8) == 0, sizes, a))
    b = band_right(mod(descriptor_bytes, 8) == 0, sizes, a)
    minprefix = band_left(32 <= prefix, refs, b)
    c = band_right(32 <= prefix, refs, b)
    fit = band_left(fixed_refs <= available, last, c)
    d = band_right(fixed_refs <= available, last, c)
    none = nat_eq_true(monus(available, fixed_refs), 0, band_left(monus(available, fixed_refs) == 0, fixed_refs <= div(monus(prefix, 32), 8), d))
    capacity = band_right(monus(available, fixed_refs) == 0, fixed_refs <= div(monus(prefix, 32), 8), d)
    count: Eq[fixed_refs, available] = linear(monus_back(available, fixed_refs, fit), none)
    extent: Eq[32 + fixed_refs * 8 <= prefix, True] = linear(monus_back(prefix, 32, minprefix), division(monus(prefix, 32), 8, linear()), capacity)
    return Sized(minimum, aligned, exact_descriptor_bytes(descriptor_bytes, fixed_refs, minimum, aligned, count), minprefix, extent)


def table_read_fits(descriptor_bytes: Nat, prefix: Nat, fixed_refs: Nat, geometry: FixedSizeGeometry[descriptor_bytes, prefix, fixed_refs],
                    index: Nat, within: Eq[index < fixed_refs, True]) -> Eq[40 + index * 8 + 8 <= descriptor_bytes, True]:
    match geometry:
        case Sized(_, _, exact, _, _):
            return linear(exact, within)


class FixedHeader[missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                  fixed_refs: Nat, element_refs: Nat, repeats: Nat](Data):
    pass


@dataclass(frozen=True)
class FixedHeaderChecked[missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                         fixed_refs: Nat, element_refs: Nat, repeats: Nat](FixedHeader[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats]):
    present: Eq[missing, False]
    version_one: Eq[version, 1]
    zero_stride: Eq[stride, 0]
    zero_elements: Eq[element_refs, 0]
    zero_repeats: Eq[repeats, 0]
    sizes: FixedSizeGeometry[descriptor_bytes, prefix, fixed_refs]


def accepted_fixed_header(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                          fixed_refs: Nat, element_refs: Nat, repeats: Nat,
                          accepted: Eq[fixed_header_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True]) -> FixedHeader[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats]:
    end = repeats == 0 and fixed_header_sizes(descriptor_bytes, prefix, fixed_refs)
    elements = element_refs == 0 and end
    step = stride == 0 and elements
    versions = version == 1 and step
    present = not_true(missing, band_left(not missing, versions, accepted))
    a = band_right(not missing, versions, accepted)
    ver = nat_eq_true(version, 1, band_left(version == 1, step, a))
    b = band_right(version == 1, step, a)
    zero_step = nat_eq_true(stride, 0, band_left(stride == 0, elements, b))
    c = band_right(stride == 0, elements, b)
    zero_elements = nat_eq_true(element_refs, 0, band_left(element_refs == 0, end, c))
    d = band_right(element_refs == 0, end, c)
    zero_repeats = nat_eq_true(repeats, 0, band_left(repeats == 0, fixed_header_sizes(descriptor_bytes, prefix, fixed_refs), d))
    sizes = accepted_fixed_sizes(descriptor_bytes, prefix, fixed_refs, band_right(repeats == 0, fixed_header_sizes(descriptor_bytes, prefix, fixed_refs), d))
    return FixedHeaderChecked(present, ver, zero_step, zero_elements, zero_repeats, sizes)


def immutable_v1_dispatch(version: Nat, version_one: Eq[version, 1], visitor_version: Nat,
                          immutable: Eq[visitor_version, version]) -> Eq[described_counted_branch(visitor_version), False]:
    """The same immutable validated V1 header cannot select the counted helper."""
    return rewrite(trans(immutable, version_one), Refl())


def immutable_v1_not_deferred(version: Nat, version_one: Eq[version, 1], visitor_version: Nat,
                              immutable: Eq[visitor_version, version]) -> Eq[described_deferred_branch(visitor_version), False]:
    """Nor can it select the visitor of objects whose pointers are addresses."""
    return rewrite(trans(immutable, version_one), Refl())


def accepted_fixed_not_deferred(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                                fixed_refs: Nat, element_refs: Nat, repeats: Nat,
                                accepted: Eq[fixed_header_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True],
                                visitor_version: Nat, immutable: Eq[visitor_version, version]) -> Eq[described_deferred_branch(visitor_version), False]:
    checked = accepted_fixed_header(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, accepted)
    match checked:
        case FixedHeaderChecked(_, version_one, _, _, _, _):
            return immutable_v1_not_deferred(version, version_one, visitor_version, immutable)


def accepted_fixed_dispatch(missing: Bool, descriptor_bytes: Nat, version: Nat, prefix: Nat, stride: Nat,
                            fixed_refs: Nat, element_refs: Nat, repeats: Nat,
                            accepted: Eq[fixed_header_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True],
                            visitor_version: Nat, immutable: Eq[visitor_version, version]) -> Eq[described_counted_branch(visitor_version), False]:
    checked = accepted_fixed_header(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, accepted)
    match checked:
        case FixedHeaderChecked(_, version_one, _, _, _, _):
            return immutable_v1_dispatch(version, version_one, visitor_version, immutable)


def signed_projection(value: Int, accepted: Eq[nonneg(0) <= value, True]) -> Eq[nonneg(pos(value)), value]:
    match value:
        case nonneg(n):
            return Refl()
        case _:
            return impossible(accepted)


class FixedValidation[missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                      fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]](Data):
    pass


@dataclass(frozen=True)
class FixedValidated[missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                     fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int]](FixedValidation[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read]):
    domain: Eq[fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), True]
    header: FixedHeader[missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats)]
    slots: ValidFixedTable[read, pos(prefix), 24, 0, pos(fixed_refs)]
    result: Eq[fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), prefix]


def accepted_fixed_descriptor(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                              fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                              accepted: Eq[fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), True]) -> FixedValidation[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read]:
    header = fixed_header_ok(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats))
    table = fixed_table_ok(read, pos(prefix), 24, 0, pos(fixed_refs))
    domain = band_left(fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), header and table, accepted)
    rest = band_right(fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), header and table, accepted)
    checked = accepted_fixed_header(missing, pos(descriptor_bytes), pos(version), pos(prefix), pos(stride), pos(fixed_refs), pos(element_refs), pos(repeats), band_left(header, table, rest))
    match checked:
        case FixedHeaderChecked(_, _, _, _, _, sizes):
            match sizes:
                case Sized(_, _, _, minimum, _):
                    return FixedValidated(domain, checked, accepted_fixed_table(read, pos(prefix), 24, 0, pos(fixed_refs), minimum, band_right(header, table, rest)), rewrite(accepted, Refl()))


def rejected_fixed_inputs(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                          fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                          bad: Eq[fixed_inputs_nonnegative(descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats), False]) -> Eq[fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), negsuc(0)]:
    return rewrite(bad, Refl())


def fixed_read_within_i64(descriptor_bytes: Nat, prefix: Nat, fixed_refs: Nat, geometry: FixedSizeGeometry[descriptor_bytes, prefix, fixed_refs],
                         index: Nat, within: Eq[index < fixed_refs, True], i64_bytes: Eq[descriptor_bytes <= 9223372036854775807, True]) -> Eq[40 + index * 8 + 8 <= 9223372036854775807, True]:
    return linear(table_read_fits(descriptor_bytes, prefix, fixed_refs, geometry, index, within), i64_bytes)


class FixedBinding[owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int,
                   descriptor: Ptr](Data):
    pass


@dataclass(frozen=True)
class FixedBound[owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int,
                 descriptor: Ptr](FixedBinding[owner, allocated, validated, current_descriptor, current_repeats, descriptor]):
    owner_nonnull: Eq[is_null(owner), False]
    extent_at_least_header: Eq[nonneg(32) <= allocated, True]
    exact_extent: Eq[validated, allocated]
    fresh_metadata: Eq[is_null(current_descriptor), True]
    zero_repeat: Eq[current_repeats, nonneg(0)]
    metadata_writes: Eq[fixed_bind_trace(owner, allocated, validated, current_descriptor, current_repeats, descriptor),
                        Cons(Write(24, Count(nonneg(0))), Cons(Write(16, Link(descriptor)), Nil()))]


def accepted_fixed_binding(owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int,
                           descriptor: Ptr, accepted: Eq[fixed_bind_ok(owner, allocated, validated, current_descriptor, current_repeats), True]) -> FixedBinding[owner, allocated, validated, current_descriptor, current_repeats, descriptor]:
    fresh = is_null(current_descriptor) and current_repeats == nonneg(0)
    exact = validated == allocated and fresh
    enough = nonneg(32) <= allocated and exact
    owner_present = not_true(is_null(owner), band_left(not is_null(owner), enough, accepted))
    a = band_right(not is_null(owner), enough, accepted)
    minimum = band_left(nonneg(32) <= allocated, exact, a)
    b = band_right(nonneg(32) <= allocated, exact, a)
    equality = int_eq_true(validated, allocated, band_left(validated == allocated, fresh, b))
    c = band_right(validated == allocated, fresh, b)
    empty = band_left(is_null(current_descriptor), current_repeats == nonneg(0), c)
    zero = int_eq_true(current_repeats, nonneg(0), band_right(is_null(current_descriptor), current_repeats == nonneg(0), c))
    return FixedBound(owner_present, minimum, equality, empty, zero, rewrite(accepted, Refl()))


def rejected_fixed_binding(owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int,
                           descriptor: Ptr, rejected: Eq[fixed_bind_ok(owner, allocated, validated, current_descriptor, current_repeats), False]) -> Eq[fixed_bind_trace(owner, allocated, validated, current_descriptor, current_repeats, descriptor), Nil()]:
    return rewrite(rejected, Refl())


def only_metadata_writes(writes: List[MetadataWrite]) -> Bool:
    match writes:
        case Nil():
            return True
        case Cons(Write(offset, _), rest):
            return offset + 8 <= 32 and only_metadata_writes(rest)


def binding_preserves_payload(owner: Ptr, allocated: Int, validated: Int, current_descriptor: Ptr, current_repeats: Int,
                              descriptor: Ptr) -> Eq[only_metadata_writes(fixed_bind_trace(owner, allocated, validated, current_descriptor, current_repeats, descriptor)), True]:
    return decided(fixed_bind_ok(owner, allocated, validated, current_descriptor, current_repeats),
        lambda yes: rewrite(yes, Refl()), lambda no: rewrite(no, Refl()))


def rejected_fixed_descriptor(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                              fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                              rejected: Eq[fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), False]) -> Eq[fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), negsuc(0)]:
    return rewrite(rejected, Refl())


def bad_extent_cannot_bind(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                           fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int], allocated: Int,
                           minimum: Eq[nonneg(32) <= allocated, True],
                           extent: Eq[fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), allocated],
                           rejected: Eq[fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), False]) -> Eq[fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), True]:
    failed = rejected_fixed_descriptor(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read, rejected)
    return absurd(linear(minimum, trans(sym(extent), failed)))


def binding_needs_valid_geometry(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                                 fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                                 owner: Ptr, allocated: Int, current_descriptor: Ptr, current_repeats: Int, descriptor: Ptr,
                                 accepted: Eq[fixed_bind_ok(owner, allocated, fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), current_descriptor, current_repeats), True]) -> Eq[fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), True]:
    extent = fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read)
    binding = accepted_fixed_binding(owner, allocated, extent, current_descriptor, current_repeats, descriptor, accepted)
    match binding:
        case FixedBound(_, minimum, exact, _, _, _):
            return decided(fixed_descriptor_ok(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read),
                lambda yes: yes, lambda no: bad_extent_cannot_bind(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read, allocated, minimum, exact, no))


def fixed_binding_has_geometry(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                               fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                               owner: Ptr, allocated: Int, current_descriptor: Ptr, current_repeats: Int, descriptor: Ptr,
                               accepted: Eq[fixed_bind_ok(owner, allocated, fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), current_descriptor, current_repeats), True]) -> FixedValidation[missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read]:
    return accepted_fixed_descriptor(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read,
        binding_needs_valid_geometry(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read, owner, allocated, current_descriptor, current_repeats, descriptor, accepted))


def fixed_word_within_i64(prefix: Nat, previous: Nat, value: Int, geometry: ValidFixedWord[prefix, previous, value],
                          i64_prefix: Eq[prefix <= 9223372036854775807, True]) -> Eq[pos(value) + 8 <= 9223372036854775807, True]:
    match geometry:
        case AlignedWord(_, inside, _, _):
            return linear(inside, i64_prefix)


def fixed_binding_descriptor_present(missing: Bool, descriptor_bytes: Int, version: Int, prefix: Int, stride: Int,
                                     fixed_refs: Int, element_refs: Int, repeats: Int, read: Fn[Nat, Int],
                                     owner: Ptr, allocated: Int, current_descriptor: Ptr, current_repeats: Int, descriptor: Ptr,
                                     nullness: Eq[missing, is_null(descriptor)],
                                     accepted: Eq[fixed_bind_ok(owner, allocated, fixed_extent_projection(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read), current_descriptor, current_repeats), True]) -> Eq[is_null(descriptor), False]:
    geometry = fixed_binding_has_geometry(missing, descriptor_bytes, version, prefix, stride, fixed_refs, element_refs, repeats, read, owner, allocated, current_descriptor, current_repeats, descriptor, accepted)
    match geometry:
        case FixedValidated(_, header, _, _):
            match header:
                case FixedHeaderChecked(present, _, _, _, _, _):
                    return trans(sym(nullness), present)
