"""Jump threading past a block whose values are used further on: the pass against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import behind_successor_source, extract_behind_successor
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(behind_successor_source.__file__).parent
SOURCE = Path(extract_behind_successor.SOURCE)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "behind_successor_source.py").read_text("utf-8") == extract_behind_successor.translate(), (
        "run python -m pcc.proof.extract_behind_successor > pcc/proof/behind_successor_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.behind_successor import Walk, before_change, end, left_for, still_there, taken, the_same_last_time
from pcc.proof.behind_successor_source import Blocks, Name, NoName, before, is_behind
from pcc.proof.prelude import Eq, trans
from pcc.proof.runtime import Nat


def the_use_has_its_value(
    blocks: Blocks, walk: Walk, entry: Nat, pred: Nat, block: Nat, successor: Nat, other: Nat,
    ways: Eq[taken(blocks, walk, entry, pred, block, other), True], start: Eq[before(blocks, entry), NoName()],
    sole: Eq[before(blocks, successor), Name(block, NoName())], different: Eq[other == successor, False], apart: Eq[block == successor, False],
    there: Eq[is_behind(blocks, end(walk, entry), block, successor), True],
) -> Eq[left_for(walk, block, successor), True]:
    return still_there(blocks, walk, entry, pred, block, successor, other, 64, ways, start, sole, different, apart, there)


def and_it_is_the_one_from_before(
    blocks: Blocks, walk: Walk, entry: Nat, pred: Nat, block: Nat, successor: Nat, other: Nat,
    ways: Eq[taken(blocks, walk, entry, pred, block, other), True], start: Eq[before(blocks, entry), NoName()],
    sole: Eq[before(blocks, successor), Name(block, NoName())], different: Eq[other == successor, False], apart: Eq[block == successor, False],
    there: Eq[is_behind(blocks, end(walk, entry), block, successor), True],
) -> Eq[left_for(before_change(walk, block), block, successor), True]:
    return trans(the_same_last_time(blocks, walk, entry, pred, block, successor, other, ways, different),
                 the_use_has_its_value(blocks, walk, entry, pred, block, successor, other, ways, start, sole, different, apart, there))
'''


def test_the_theorems_say_that_a_use_keeps_its_value():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_a_place_that_two_ways_lead_to_is_not_behind():
    """With any predecessor instead of the only one the proof does not go through."""
    source = (PROOF / "behind_successor_source.py").read_text("utf-8")
    weaker = source.replace("alone(before(blocks, place)) and behind(", "True and behind(")
    assert weaker != source
    session = Session()
    session._check_source("<behind_successor_source>", "pcc.proof.behind_successor_source", weaker)
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "behind_successor.py"), "pcc.proof.behind_successor", (PROOF / "behind_successor.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("            if place == block or len(before) != 1:", "            if len(before) != 1:"),
    ("            if place == block or len(before) != 1:", "            if place == block or not before:"),
    ("target_name == used_in or ", ""),
    ("self.preds[successor] == [block.name] and ", ""),
    ("if not self.behind(home, block.name, successor):", "if not self.behind(home, home, successor):"),
])
def test_another_pass_is_not_read(tmp_path, old, new):
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / "jump_thread.py").write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_behind_successor.translate(tmp_path / "jump_thread.py")
