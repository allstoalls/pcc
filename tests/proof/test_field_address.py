"""The address of a field is not null: the optimizer against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_field_address, field_address_source
from pcc.proof.session import CheckError, Session

PROOF = Path(field_address_source.__file__).parent

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.address_sum_source import word
from pcc.proof.field_address import not_null
from pcc.proof.field_address_source import of_a_field
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def above_zero(pointer: Nat, offset: Nat, field: Eq[of_a_field(offset), True], low: Eq[pointer + 4294967296 <= 18446744073709551616, True]) -> Eq[
        0 < word(pointer + offset), True]:
    return not_null(pointer, offset, field, low)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "field_address_source.py").read_text("utf-8") == extract_field_address.translate(), (
        "run python -m pcc.proof.extract_field_address > pcc/proof/field_address_source.py and repair the proof"
    )


def test_the_theorem_says_that_such_an_address_is_not_null():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    ("0 < offset and", "0 <= offset and"),
    ("offset < 4294967296", "offset <= 4294967296"),
])
def test_more_offsets_are_not_proved(old, new):
    source = (PROOF / "field_address_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<field_address_source>", "pcc.proof.field_address_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "field_address.py"), "pcc.proof.field_address", (PROOF / "field_address.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("_FIELDS = 1 << 32\n", "_FIELDS = 1 << 64\n"),
    ("0 < int(field.group(\"offset\")) < _FIELDS", "int(field.group(\"offset\")) < _FIELDS"),
])
def test_another_test_is_not_read(old, new):
    text = extract_field_address.SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(extract_field_address.Unsupported):
        extract_field_address.translate(text.replace(old, new))
