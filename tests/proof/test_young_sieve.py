"""The sieve before a young collection's verdict: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_young_sieve, young_sieve_source
from pcc.proof.session import CheckError, Session

PROOF = Path(young_sieve_source.__file__).parent

#: The theorems as they are to be read, so weaker ones fail here.
CLAIM = '''
from pcc.proof.generations import member
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Int, Nat, Pi
from pcc.proof.young_sieve import (
    clear, inner, no_garbage_is_missed, room, sieved, size_of, sizes_are_back, stack_of, word_of,
)
from pcc.proof.young_sieve_source import Turn, items, looked, popped, restored, unsaved


def every_size_word_is_back(
    size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat], order: list[Turn],
    sizes: Pi[Nat, lambda x: Eq[0 <= size(x), True]], x: Nat,
) -> Eq[restored(size, items(flags, references, addresses, size), word_of(sieved(size, flags, references, slots, addresses, order)))(x) == size(x), True]:
    return sizes_are_back(size, flags, references, slots, addresses, order, sizes, x)


def garbage_gets_a_node(
    garbage: Fn[Nat, Bool], size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]],
    addresses: list[Nat], order: list[Turn], sizes: Pi[Nat, lambda x: Eq[0 <= size(x), True]],
    closed: Pi[Nat, lambda x: Eq[garbage(x) or clear(garbage, slots(x)), True]],
    its: Pi[Nat, lambda x: Eq[
        ((member(x, addresses) and flags(x)) and ((0 < references(x) and references(x) <= 4294967296)
                                                  and references(x) <= inner(x, slots, items(flags, references, addresses, size))))
        if garbage(x) else True, True]],
    x: Nat, dead: Eq[garbage(x), True],
) -> Eq[member(x, unsaved(items(flags, references, addresses, size), sieved(size, flags, references, slots, addresses, order))), True]:
    return no_garbage_is_missed(garbage, size, flags, references, slots, addresses, order, sizes, closed, its, x, dead)


def the_stack_is_long_enough(
    size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat], order: list[Turn],
    children: list[Nat], sizes: Pi[Nat, lambda x: Eq[0 <= size(x), True]],
) -> Eq[size_of(stack_of(looked(flags, popped(sieved(size, flags, references, slots, addresses, order)), children)))
        <= size_of(items(flags, references, addresses, size)), True]:
    return room(size, flags, references, slots, addresses, order, True, children, sizes)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "young_sieve_source.py").read_text("utf-8") == extract_young_sieve.translate(), (
        "run python -m pcc.proof.extract_young_sieve > pcc/proof/young_sieve_source.py and repair the proof"
    )


def test_the_theorems_say_what_the_sieve_may_be_used_for():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    # A count that starts one too high saves garbage.
    ("references if 0 < references and references <= 4294967296 else 4294967296",
     "references + 1 if 0 < references and references <= 4294967296 else 4294967296"),
    # A second look at a rescued object would count it twice.
    ("put(word, child, -4611686009837453312)", "put(word, child, -4611686018427387904)"),
    # The count of the objects that are left has to be exact.
    ("left + 1 if word(child) == -4611686018427387903 else left", "left"),
    # A word that is no size any more must not look like one.
    ("return -4611686018427387904 + (", "return 4611686018427387904 + ("),
    # An object without references from outside saves nothing.
    ("return -4611686018427387904 < word and", "return -4611686018427387904 <= word and"),
])
def test_another_sieve_is_not_proved(old, new):
    source = (PROOF / "young_sieve_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<young_sieve_source>", "pcc.proof.young_sieve_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "young_sieve.py"), "pcc.proof.young_sieve", (PROOF / "young_sieve.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("    if word >= 0:\n        return\n", "    if word > 0:\n        return\n"),
    ("        if (flags & _TRACKED) == 0 or (rejoin == 0 and (flags & young) == 0):\n", "        if (flags & _TRACKED) == 0:\n"),
    ("    if left == 0:\n        _restore(items, count)\n        return 0\n", "    if left == 0:\n        return 0\n"),
])
def test_another_source_is_not_read(old, new):
    text = extract_young_sieve.SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(extract_young_sieve.Unsupported):
        extract_young_sieve.translate(text.replace(old, new))
