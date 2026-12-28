"""The usual way to the side word of a cell: the allocator against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_side_slot, side_slot_source
from pcc.proof.session import Session
from pcc.proof.ways import Unsupported

PROOF = Path(side_slot_source.__file__).parent


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "side_slot_source.py").read_text("utf-8") == extract_side_slot.translate(), (
        "run python -m pcc.proof.extract_side_slot > pcc/proof/side_slot_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.allocator_side_cell_source import existing_side_slot
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat
from pcc.proof.side_slot import finds_each_cell, same_slot
from pcc.proof.side_slot_source import cell_of, usual_side_slot


def the_address_is_the_same(
    stride: Nat, count: Nat, prefix: Nat, offset: Nat, anything: Nat, block: Nat, start: Nat, create: Nat,
    positive: Eq[0 < stride, True], sizes: Eq[stride <= 65536, True], front: Eq[prefix == 48 or prefix == 32, True], short: Eq[prefix <= 48, True],
) -> Eq[usual_side_slot(stride, count, prefix, offset, anything, block, start, create),
        existing_side_slot(stride, count, prefix, offset, block, start, create)]:
    return same_slot(stride, count, prefix, offset, anything, block, start, create, positive, sizes, front, short)


def the_stored_reciprocal_finds_the_cell(stride: Nat, prefix: Nat, k: Nat, positive: Eq[0 < stride, True], inside: Eq[prefix + k * stride < 65536, True]) -> Eq[
    cell_of(prefix, prefix + k * stride, (4294967295 + stride) // stride), k
]:
    return finds_each_cell(stride, prefix, k, positive, inside)
'''


def test_the_theorems_say_that_the_ways_agree():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_allocator_stores_that_reciprocal():
    text = extract_side_slot.SOURCE.read_text("utf-8")
    assert text.count('store_i64(global_addr("pcc_allocator_stride_reciprocals"), (logical_shift_right_i64(stride, 4) & 255) * 8, (4294967295 + stride) // stride)') == 1


@pytest.mark.parametrize(("old", "new"), [
    ("if cell * stride == carve and cell < load_i64(span, 24):", "if cell < load_i64(span, 24):"),
    ("if cell * stride == carve and cell < load_i64(span, 24):", "if cell * stride == carve and cell <= load_i64(span, 24):"),
    ("if slab_offset >= 0 and slab_offset < 65536 and load_i64(span, 0) == 1:", "if slab_offset >= 0 and load_i64(span, 0) == 1:"),
    ("            if cell * stride == carve and cell < load_i64(span, 24):\n                side: i64 = atomic_load_i64(span, 40",
     "            if cell * stride == carve and cell < load_i64(span, 24):\n                side: i64 = load_i64(span, 40"),
])
def test_another_way_is_not_read(tmp_path, old, new):
    text = extract_side_slot.SOURCE.read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (tmp_path / "allocator.py").write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_side_slot.translate(tmp_path / "allocator.py")
