"""Check the owner, the initial export count and the observable hooks."""
from pathlib import Path

import pytest

from pcc.proof import bytearray_construction as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_one_fresh_owner_per_call():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    source = [97, 98]
    a = model.construct(True, True, False, 4, 5, 6, source, [])
    b = model.construct(True, True, False, 4, 7, 8, source, [])
    a[4] = 33
    assert source == [97, 98]
    assert b == [4, 7, 8, 0, 97, 98]


@pytest.mark.parametrize("before,after", [
    ("return check([cls, epoch])", "return True"),
    ("return check([cls, epoch])", "return check([cls, 0])"),
    ("return check([cls, epoch])", "return check([0, epoch])"),
    ("plain_new and plain_init", "plain_new"),
    ("and not finalizer:", ":"),
    ("instance, owner, 0, *source", "instance, instance, 0, *source"),
    ("owner, 0, *source", "owner, 1, *source"),
])
def test_observable_initialization_changes_are_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
