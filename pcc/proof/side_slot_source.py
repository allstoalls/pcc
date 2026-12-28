"""The usual way to the side word of an object's cell, as the allocator writes it.

Written by ``python -m pcc.proof.extract_side_slot``. Do not edit: change the
allocator and write it again.
"""
from __future__ import annotations

from pcc.proof.allocator_side_cell_source import existing_side_slot
from pcc.proof.memory import At, Ptr
from pcc.proof.prelude import Just, Maybe, monus
from pcc.proof.runtime import Nat


def word(n: Nat) -> Nat:
    return n % 18446744073709551616


def carve_of(prefix: Nat, slab_offset: Nat) -> Nat:
    """The offset less the prefix, in 64 bits."""
    return word(slab_offset + monus(18446744073709551616, prefix))


def cell_of(prefix: Nat, slab_offset: Nat, reciprocal: Nat) -> Nat:
    return word(carve_of(prefix, slab_offset) * reciprocal) // 4294967296


def usual_side_slot(
    stride: Nat, count: Nat, prefix: Nat, slab_offset: Nat, reciprocal: Nat, block: Nat, start: Nat, create: Nat,
) -> Maybe[Ptr]:
    return (
        Just(At(block, start + cell_of(prefix, slab_offset, reciprocal) * 8))
        if slab_offset < 65536 and (word(cell_of(prefix, slab_offset, reciprocal) * stride) == carve_of(prefix, slab_offset)
                                    and cell_of(prefix, slab_offset, reciprocal) < count)
        else existing_side_slot(stride, count, prefix, slab_offset, block, start, create)
    )
