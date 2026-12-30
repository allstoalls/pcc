from pathlib import Path

import pytest

from pcc.proof import buffer_factory_call as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_implicit_argument_is_present_only_once():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    assert model.vector(4, 284, True) == [4, 284]
    assert model.vector(4, 284, False) == [284]


@pytest.mark.parametrize("before,after", [
    ("return [receiver, flag]", "return [flag, receiver]"),
    ("return [flag]", "return [receiver, flag]"),
    ("call(method)(vector", "call(0)(vector"),
])
def test_rebinding_or_changing_the_arguments_is_rejected(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
