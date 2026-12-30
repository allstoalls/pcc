"""A rejected file descriptor is private to the input terminal probe."""
from pathlib import Path

import pytest

from pcc.proof import input_fileno as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_input_only_discards_the_original_unsupported_method():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    seen = []
    model.choose(True, 11, seen.append)
    model.choose(False, 12, seen.append)
    assert seen == [12]


@pytest.mark.parametrize("before,after", [
    ("return Just(0)", "return Just(1)"),
    ("return Just(0)", "return Just(2)"),
    ("return call(selected)", "return call(0)"),
])
def test_a_false_terminal_or_a_different_method_is_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
