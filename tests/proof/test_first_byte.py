"""The lowest mark on a word is at the first byte that memchr looks for: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_first_byte, first_byte_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(first_byte_source.__file__).parent
SOURCE = extract_first_byte.SOURCE


def checked_with(source):
    session = Session()
    session._check_source("<first_byte_source>", "pcc.proof.first_byte_source", source)
    session._check_source(str(PROOF / "first_byte.py"), "pcc.proof.first_byte", (PROOF / "first_byte.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "first_byte_source.py").read_text("utf-8") == extract_first_byte.translate(), (
        "run python -m pcc.proof.extract_first_byte > pcc/proof/first_byte_source.py and repair the proof"
    )


#: The theorems as they are to be read, so weaker ones fail here.
CLAIMS = '''
from pcc.proof.first_byte import counted_place, marked_if_there, marks, ones, ones_below, place, same_mark, small, some, targets, unders
from pcc.proof.first_byte_source import counted
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def lowest(word: list[Nat], inside: Eq[small(word), True]) -> Eq[place(marks(word, False)), place(targets(word))]:
    return same_mark(word, inside)


def there(word: list[Nat], inside: Eq[small(word), True]) -> Eq[some(marks(word, False)), some(targets(word))]:
    return marked_if_there(word, inside)


def below(found: list[Bool]) -> Eq[unders(found, True), ones(place(found), found)]:
    return ones_below(found)


def number(count: Nat, inside: Eq[count <= 7, True]) -> Eq[counted(count) == count, True]:
    return counted_place(count, inside)
'''


def test_the_theorems_say_where_the_lowest_mark_is():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new", "count"), [
    # One less in the subtraction marks no byte at all, one more every byte from 128.
    ("-72340172838076674", "-144680345676153347", 4),
    # Another shift, another count.
    ("wrapping_mul_i64(below, 72340172838076673), 56)", "wrapping_mul_i64(below, 72340172838076673), 48)", 1),
    # The marks of a round are not looked at in both words.
    ("if ((marks | marks_next) & -9187201950435737472) != 0:", "if (marks & -9187201950435737472) != 0:", 1),
    # A mark of the second word counts from the second word.
    ("            word = ptr_add(word, 8)\n", "            word = ptr_add(word, 0)\n", 1),
])
def test_another_way_does_not_check(tmp_path, old, new, count):
    text = (Path(RUNTIME) / SOURCE).read_text("utf-8")
    text, found = text.replace(old, new), text.count(old)
    assert found == count, found
    (tmp_path / SOURCE).write_text(text, "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_first_byte.translate(str(tmp_path)))
