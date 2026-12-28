"""The loads that compare a str with a short literal: the code generator against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.frontends.python.codegen.text_test_lowering import TEXT_TEST_LIMIT, text_pieces
from pcc.proof import extract_text_pieces, text_pieces_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(text_pieces_source.__file__).parent
SOURCE = Path(extract_text_pieces.SOURCE)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "text_pieces_source.py").read_text("utf-8") == extract_text_pieces.translate(), (
        "run python -m pcc.proof.extract_text_pieces > pcc/proof/text_pieces_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.prelude import And, Eq
from pcc.proof.runtime import Fn, Nat
from pcc.proof.text_pieces import alike, enough, inside, loads_agree, needed
from pcc.proof.text_pieces_source import second_place, size_of, taken


def agreeing_loads_mean_the_same_bytes(a: Fn[Nat, Nat], b: Fn[Nat, Nat], count: Nat, short: Eq[taken(count), True],
                                       agree: Eq[loads_agree(a, b, count), True]) -> Eq[alike(a, b, 0, count), True]:
    return enough(a, b, count, short, agree)


def the_same_bytes_make_the_loads_agree(a: Fn[Nat, Nat], b: Fn[Nat, Nat], count: Nat, short: Eq[taken(count), True],
                                        same: Eq[alike(a, b, 0, count), True]) -> Eq[loads_agree(a, b, count), True]:
    return needed(a, b, count, short, same)


def no_load_reads_past_the_end(count: Nat, short: Eq[taken(count), True]) -> And[
    Eq[0 + size_of(count) <= count, True], Eq[second_place(count) + size_of(count) <= count, True]
]:
    return inside(count, short)
'''


def test_the_theorems_say_that_the_loads_compare_all_bytes():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_pieces_are_those_of_the_translation():
    for count in range(1, TEXT_TEST_LIMIT + 1):
        size = 8 if 8 <= count else 4 if 4 <= count else 2 if 2 <= count else 1
        assert text_pieces(count) == ([(0, size)] if count == size else [(0, size), (count - size, size)])
        assert {place for at, piece in text_pieces(count) for place in range(at, at + piece)} == set(range(count))


def test_a_longer_literal_is_not_covered():
    source = (PROOF / "text_pieces_source.py").read_text("utf-8")
    session = Session()
    session._check_source("<text_pieces_source>", "pcc.proof.text_pieces_source", source.replace("count <= 16", "count <= 17"))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "text_pieces.py"), "pcc.proof.text_pieces", (PROOF / "text_pieces.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("return [(0, size), (count - size, size)]", "return [(0, size), (size, size)]"),
    ("PYSTROBJECT_DATA_OFFSET + at - len(data)", "PYSTROBJECT_DATA_OFFSET - len(data)"),
    ("if data[at + size - 1] >= 128:", "if data[at] >= 128:"),
    ('">=" if kind in ("startswith", "endswith") else same', '">" if kind in ("startswith", "endswith") else same'),
])
def test_another_generator_is_not_read(tmp_path, old, new):
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / "text_test_lowering.py").write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_text_pieces.translate(tmp_path / "text_test_lowering.py")
