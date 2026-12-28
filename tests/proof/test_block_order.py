"""The order of a function's blocks in memory: the x86-64 backend against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import block_order_source, extract_block_order
from pcc.proof.session import CheckError, Session

PROOF = Path(block_order_source.__file__).parent

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.block_order import at_most_once, each_one_tried, first_stays, oldest, times, tried
from pcc.proof.block_order_source import placed, put
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat


def one_place(tries: list[Nat], block: Nat) -> Eq[times(put([], tries), block) <= 1, True]:
    return at_most_once([], tries, block, Refl())


def a_place_for_each(tries: list[Nat], block: Nat, asked: Eq[tried(tries, block), True]) -> Eq[placed(put([], tries), block), True]:
    return each_one_tried([], tries, block, asked)


def the_entry_first(entry: Nat, tries: list[Nat]) -> Eq[oldest(put([], [entry, *tries])), entry]:
    return first_stays(entry, tries)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "block_order_source.py").read_text("utf-8") == extract_block_order.translate(), (
        "run python -m pcc.proof.extract_block_order > pcc/proof/block_order_source.py and repair the proof"
    )


def test_the_theorems_say_that_each_block_has_one_place():
    Session()._check_source("<claim>", "claim", CLAIM)


def test_another_rule_is_not_proved():
    source = (PROOF / "block_order_source.py").read_text("utf-8")
    old, new = "put(order, more) if placed(order, block) else put([block, *order], more)", "put([block, *order], more)"
    assert source.count(old) == 1
    session = Session()
    session._check_source("<block_order_source>", "pcc.proof.block_order_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "block_order.py"), "pcc.proof.block_order", (PROOF / "block_order.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("        while not placed[block_id]:\n", "        while block_id >= 0:\n"),
    ("            placed[block_id] = True\n", ""),
    ("            block_id = following\n", "            placed[block_id] = False\n            block_id = following\n"),
    ("            block_id = following\n", "            order.append(block)\n            block_id = following\n"),
    ("        if not placed[block.block_id]:\n            _follow(", "        if not placed[block.block_id] and not unlikely[block.block_id]:\n            _follow("),
    ("        _follow(blocks, 0, unlikely", "        _follow(blocks, 1, unlikely"),
])
def test_another_way_to_place_blocks_is_not_read(old, new):
    text = extract_block_order.SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(extract_block_order.Unsupported):
        extract_block_order.translate(text.replace(old, new))
