"""Ordered insertion and single-argument substitution in type aliases."""
from pathlib import Path

import pytest

from pcc.proof import alias_members as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_extension_keeps_order_and_constructs_even_for_a_duplicate():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    calls = []
    for item in (4, 7, 9):
        model.extend(4, 7, item, calls.append)
    assert calls == [[4, 7], [4, 7], [4, 7, 9]]


@pytest.mark.parametrize("before, after", [
    ("if b == x:", "if a == x:"),
    ("[a, b, x]", "[a, x, b]"),
    ("[lookup(parameter)]", "[lookup(0)]"),
])
def test_bad_alias_plans_are_rejected(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
