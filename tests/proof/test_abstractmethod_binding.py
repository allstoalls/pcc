"""A setter failure returns no owner. A changed function dict stays live."""
from pathlib import Path

import pytest

from pcc.proof import abstractmethod_binding as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_abstractmethod_argument_owner():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    assert model.via_frame(5, False) == [5, 1, 5]
    assert model.via_frame(5, True) == [5, 0]


@pytest.mark.parametrize("before,after", [
    ("return [value, 0]\n    return", "return [value, 0, value]\n    return"),
    ("access(current)(saved)", "access(0)(saved)"),
])
def test_lost_setter_error_or_old_dictionary_is_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
