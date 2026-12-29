"""Read the usual way to the side word of an object's cell.

``python -m pcc.proof.extract_side_slot`` reads ``pcc_allocator_object_side_slot``
of ``pcc/runtime/py/freestanding_allocator.py`` and prints
``pcc/proof/side_slot_source.py``. A test repeats this.

This translator is trusted. The cached span is the one that the general way
finds, which is what the cache promises (``_granule_radix_span_key``), and the
words read of it are given by name. ``reciprocal`` is whatever the table of
reciprocals holds. A slab whose address is above the pointer goes the general
way before the arithmetic, so the offset is not negative.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_allocator_side_cell import SOURCE
from pcc.proof.ways import Unsupported

EXPECTED = '''
address: i64 = ptr_diff(ptr, null())
cached: i64 = atomic_load_i64(global_addr("pcc_allocator_granule_span_cache"), (logical_shift_right_i64(address, 16) & 4095) * 8, "acquire")
if cached != 0:
    span = int_to_ptr(cached)
    slab_offset: i64 = address - load_i64(span, 16)
    if slab_offset >= 0 and slab_offset < 65536 and load_i64(span, 0) == 1:
        carve: i64 = slab_offset - load_i64(span, SPAN_PREFIX_OFFSET)
        stride: i64 = load_i64(span, 8)
        cell: i64 = logical_shift_right_i64(
            carve * load_i64(global_addr("pcc_allocator_stride_reciprocals"), (logical_shift_right_i64(stride, 4) & 255) * 8), 32
        )
        if cell * stride == carve and cell < load_i64(span, 24):
            side: i64 = atomic_load_i64(span, 40, "acquire")
            if side != 0:
                return ptr_add(int_to_ptr(side), cell * 8)
return _object_side_slot_general(ptr, create)
'''


def translate(allocator=SOURCE):
    tree = ast.parse(Path(allocator).read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "pcc_allocator_object_side_slot")
    found = [ast.unparse(node) for node in function.body[1:]]
    wanted = [ast.unparse(node) for node in ast.parse(EXPECTED).body]
    if found != wanted:
        raise Unsupported("the usual way to a side word")
    return TEXT


TEXT = '''"""The usual way to the side word of an object's cell, as the allocator writes it.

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
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
