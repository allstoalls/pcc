from pathlib import Path

import pytest

from pcc.proof import async_method_selection as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_async_decline_is_not_an_error_or_a_retry():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    assert model.calls(42, 17, False, False) == [42, 17]
    assert not model.calls(42, 17, True, False)
    assert not model.calls(42, 17, False, True)


@pytest.mark.parametrize("before,after", [
    ("selected or pending", "selected"),
    ("selected or pending", "pending"),
    ("return [method, receiver]", "return [receiver, method]"),
])
def test_changed_receiver_or_second_dispatch_is_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
