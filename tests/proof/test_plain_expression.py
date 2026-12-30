"""The direct parser cannot swap operands or include a trailing gap."""

from pathlib import Path

import pytest

from pcc.proof import plain_expression as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_prefix_positions():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("before, after", [
    ("observe(left)(op)(right)", "observe(right)(op)(left)"),
    ("length(append(prefix, right))", "length(append(append(prefix, right), trailing))"),
    ("length(prefix), end, 0, end", "length(left), end, 0, end"),
    ("(op)(right)", "(0)(right)"),
])
def test_changed_tree_or_locations_refused(before, after):
    source = PROOF.read_text()
    assert before in source
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after, 1))
