"""The tagged test and its no-allocation premise are kernel-checked."""

from pathlib import Path

import pytest

from pcc.proof import eqsat_tagged as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively


PROOF = Path(model.__file__)


def test_tagged_truth_is_proved():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


def test_using_the_tag_bit_as_data_is_rejected():
    text = PROOF.read_text()
    changed = text.replace("shifted == 2 * mask", "shifted == 2 * mask + 1")
    with pytest.raises(CheckError) as failure:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat_tagged", changed)
    assert failure.value.line > text[:text.index("def same_truth(")].count("\n")


def test_full_width_tags_and_negative_payloads():
    for mask in (0, 1, 3, 255, 1 << 61, (1 << 62) - 1):
        assert model.accepts(mask, mask << 1)
        for value in (-(1 << 62), -13, -1, 0, 1, 5, 1 << 61, (1 << 62) - 1):
            tagged = ((value << 1) | 1) % (1 << 64)
            assert model.boxed_test(tagged, mask, 63) == model.word_test(tagged, mask * 2, 63)
            assert model.word_test(tagged, mask * 2, 63) == bool(value & mask)
    assert not model.accepts(1 << 62, 1 << 63)
