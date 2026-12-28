"""The usual way to the side word of a cell gives the address of the general way.

The general way divides the offset in the slab by the size of a cell. The
usual one multiplies by a number from a table and takes the upper half.
``same_slot``: whatever number the table holds, the answer is the same,
because a quotient that gives the offset again when it is multiplied back is
the quotient. ``finds_each_cell``: with the reciprocal that the allocator
stores, the usual way finds every cell of the slab itself.
"""
from __future__ import annotations

from pcc.proof.allocator_side_cell import exact_side_slot
from pcc.proof.allocator_side_cell_source import existing_side_slot
from pcc.proof.arithmetic import band_left, band_right, monus_back, mul_add, mul_assoc, mul_mono, nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.division import division, mod_less
from pcc.proof.memory import At
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Eq, Inl, Inr, Just, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Nat, linear, rewrite
from pcc.proof.side_slot_source import carve_of, cell_of, usual_side_slot, word


def small(n: Nat, p: Eq[n < 18446744073709551616, True]) -> Eq[word(n), n]:
    return division_unique(n, 18446744073709551616, 0, n, linear(), p, Refl()).right


def cell_is_small(prefix: Nat, slab_offset: Nat, reciprocal: Nat) -> Eq[cell_of(prefix, slab_offset, reciprocal) < 4294967296, True]:
    product = carve_of(prefix, slab_offset) * reciprocal
    return linear(mod_less(product, 18446744073709551616, Refl()), division(word(product), 4294967296, Refl()))


def exact(
    stride: Nat, prefix: Nat, slab_offset: Nat, cell: Nat, below: Eq[cell < 4294967296, True], sizes: Eq[stride <= 65536, True],
    front: Eq[prefix <= 48, True], inside: Eq[slab_offset < 65536, True], back: Eq[word(cell * stride), carve_of(prefix, slab_offset)],
) -> Eq[slab_offset, prefix + cell * stride]:
    """A number that gives the offset again is the cell's, and the offset is not before the first cell."""
    room = mul_mono(cell, 4294967295, stride, 65536, linear(below), sizes)
    product = small(cell * stride, linear(room))
    gap = monus_back(18446744073709551616, prefix, linear(front))
    match look(prefix <= slab_offset):
        case Inl(after):
            ahead = monus_back(slab_offset, prefix, after)
            carve: Eq[carve_of(prefix, slab_offset), monus(slab_offset, prefix)] = division_unique(
                slab_offset + monus(18446744073709551616, prefix), 18446744073709551616, 1, monus(slab_offset, prefix),
                linear(gap, ahead), linear(ahead, inside), Refl()).right
            return linear(ahead, product, back, carve)
        case Inr(before):
            carve2: Eq[carve_of(prefix, slab_offset), slab_offset + monus(18446744073709551616, prefix)] = small(
                slab_offset + monus(18446744073709551616, prefix), linear(gap, before))
            return absurd(linear(carve2, back, product, room, gap, front))


def same_slot(
    stride: Nat, count: Nat, prefix: Nat, slab_offset: Nat, reciprocal: Nat, block: Nat, start: Nat, create: Nat,
    positive: Eq[0 < stride, True], sizes: Eq[stride <= 65536, True], front: Eq[prefix == 48 or prefix == 32, True], short: Eq[prefix <= 48, True],
) -> Eq[usual_side_slot(stride, count, prefix, slab_offset, reciprocal, block, start, create),
        existing_side_slot(stride, count, prefix, slab_offset, block, start, create)]:
    cell = cell_of(prefix, slab_offset, reciprocal)
    back = word(cell * stride) == carve_of(prefix, slab_offset)
    match look(slab_offset < 65536 and (back and cell < count)):
        case Inl(taken):
            inside: Eq[slab_offset < 65536, True] = band_left(slab_offset < 65536, back and cell < count, taken)
            rest: Eq[back and cell < count, True] = band_right(slab_offset < 65536, back and cell < count, taken)
            again: Eq[word(cell * stride), carve_of(prefix, slab_offset)] = nat_eq_true(
                word(cell * stride), carve_of(prefix, slab_offset), band_left(back, cell < count, rest))
            place: Eq[slab_offset, prefix + cell * stride] = exact(
                stride, prefix, slab_offset, cell, cell_is_small(prefix, slab_offset, reciprocal), sizes, short, inside, again)
            general: Eq[existing_side_slot(stride, count, prefix, slab_offset, block, start, create), Just(At(block, start + cell * 8))] = (
                exact_side_slot(stride, count, prefix, slab_offset, cell, block, start, create, positive, front, inside, band_right(back, cell < count, rest), place))
            usual: Eq[usual_side_slot(stride, count, prefix, slab_offset, reciprocal, block, start, create), Just(At(block, start + cell * 8))] = rewrite(
                taken, Refl())
            return trans(usual, sym(general))
        case Inr(no):
            return rewrite(no, Refl())


def counted_by(k: Nat, stride: Nat, positive: Eq[0 < stride, True]) -> Eq[k <= k * stride, True]:
    return linear(mul_mono(k, k, 1, stride, linear(), linear(positive)))


def finds_each_cell(stride: Nat, prefix: Nat, k: Nat, positive: Eq[0 < stride, True], inside: Eq[prefix + k * stride < 65536, True]) -> Eq[
    cell_of(prefix, prefix + k * stride, (4294967295 + stride) // stride), k
]:
    """The reciprocal that a new slab stores gives the number of the cell at once."""
    r = (4294967295 + stride) // stride
    parts = division(4294967295 + stride, stride, positive)
    rest = mod_less(4294967295 + stride, stride, positive)
    extra = monus(stride * r, 4294967296)
    over: Eq[stride * r, extra + 4294967296] = monus_back(stride * r, 4294967296, linear(parts, rest))
    gap = monus_back(18446744073709551616, prefix, linear(inside))
    carve: Eq[carve_of(prefix, prefix + k * stride), k * stride] = division_unique(
        prefix + k * stride + monus(18446744073709551616, prefix), 18446744073709551616, 1, k * stride, linear(gap), linear(inside), Refl()).right
    product: Eq[k * stride * r, k * extra + k * 4294967296] = trans(mul_assoc(k, stride, r), trans(
        cong(lambda n: k * n, over), mul_add(k, extra, 4294967296)))
    left: Eq[k * extra <= k * stride, True] = mul_mono(k, k, extra, stride, linear(), linear(over, parts, rest))
    whole: Eq[word(k * stride * r), k * stride * r] = small(k * stride * r, linear(product, left, inside, counted_by(k, stride, positive)))
    number: Eq[k * stride * r // 4294967296, k] = division_unique(k * stride * r, 4294967296, k, k * extra, linear(product), linear(left, inside), Refl()).left
    return trans(cong(lambda n: word(n * r) // 4294967296, carve), trans(cong(lambda n: n // 4294967296, whole), number))
