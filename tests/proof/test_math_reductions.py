"""The scalar path must preserve reduction order and both bounds."""
from pathlib import Path

import pytest

from pcc.proof import math_reductions as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_reduction_in_the_original_order():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    assert model.direct([3, 4, 5], 1, lambda x: x + 2, lambda x: lambda acc: acc * 10 + x) == 1567


@pytest.mark.parametrize("before,after", [
    ("3458764513820540928", "3458764513820540927"),
    ("processed < 32", "processed <= 32"),
    ("return direct(rest, step(value(x))(state)", "return direct(rest, step(state)(value(x))"),
])
def test_overflow_overrun_or_wrong_order_is_rejected(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
