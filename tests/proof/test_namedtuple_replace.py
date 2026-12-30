"""Replacement uses the same field owners or the complete original call."""
from pathlib import Path

import pytest

from pcc.proof import namedtuple_replace as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_default_positions_and_repeated_owners():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    observed = []
    old, new = [5, 7, 9].__getitem__, [7, 0, 5].__getitem__
    for ordinary, known in [(False, False), (True, False), (False, True), (True, True)]:
        model.dispatch(ordinary, known, 0, observed.append, [True, False, True], old, new)
    assert observed == [[7, 7, 5]]


@pytest.mark.parametrize("before,after", [
    ("[new(at), *bound", "[old(at), *bound"),
    ("[old(at), *bound", "[old(0), *bound"),
    ("if all_known:", "if True:"),
    ("if ordinary:", "if True:"),
])
def test_wrong_replacements_are_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
