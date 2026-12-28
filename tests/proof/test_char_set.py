"""The set of a string's ASCII characters: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import char_set_source, extract_char_set
from pcc.proof.session import CheckError, Session

PROOF = Path(char_set_source.__file__).parent

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.char_set import as_searched
from pcc.proof.char_set_source import cleared, filled
from pcc.proof.generations import member
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def one_look_is_a_search(text: list[Nat], c: Nat, ascii: Eq[c < 128, True]) -> Eq[filled(text, cleared)(c), member(c, text)]:
    return as_searched(text, c, ascii)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "char_set_source.py").read_text("utf-8") == extract_char_set.translate(), (
        "run python -m pcc.proof.extract_char_set > pcc/proof/char_set_source.py and repair the proof"
    )


def test_the_theorem_says_that_the_set_answers_as_a_search():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    ("return False", "return True"),
    ("True if place == byte else bits(place)", "True if place == byte else False"),
    ("if byte < 128 else bits", "if byte < 127 else bits"),
])
def test_another_set_is_not_proved(old, new):
    source = (PROOF / "char_set_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<source>", "pcc.proof.char_set_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "char_set.py"), "pcc.proof.char_set", (PROOF / "char_set.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("        if b < 128:\n            store_i8(entry, 8 + b, 1)\n", "        store_i8(entry, 8 + b, 1)\n"),
    ("& PY_FLAG_IMMORTAL) != 0):\n            entry", "& PY_FLAG_IMMORTAL) == 0):\n            entry"),
    ('define_global_null_ptr_array("pcc_str_char_sets", 136)', 'define_global_null_ptr_array("pcc_str_char_sets", 135)'),
])
def test_another_runtime_is_not_read(old, new):
    text = extract_char_set.SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(extract_char_set.Unsupported):
        extract_char_set.translate(text.replace(old, new))
