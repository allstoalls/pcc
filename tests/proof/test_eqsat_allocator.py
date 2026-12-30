"""The allocator borrows the same ordered words that its binder receives."""

from pathlib import Path

import pytest

from pcc.proof import eqsat_allocator as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_positional_transport_and_numeric_payload_agree_with_binding():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("old, new", [
    ("same(original, order) and count == length(original)", "count == length(original)"),
    ("same(original, order) and count == length(original)", "same(original, order)"),
    ("return build(cls)(copy(value))", "return build(cls)(value)"),
    ("return build(cls)(value)", "return build(value)(cls)"),
    ("(1, [method, cls, value])", "(1, [method, value, cls])"),
    ("if receiver == 0:", "if receiver == 1:"),
    ("chosen = select(receiver)", "chosen = select(cls)"),
    ("(4, [chosen, result, value])", "(4, [chosen, cls, value])"),
])
def test_invalid_allocator_transform_is_not_proved(old, new):
    source = PROOF.read_text()
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source(str(PROOF), model.__name__, source.replace(old, new))
    assert error.value.line > source[:source.index("def supplied(")].count("\n")
