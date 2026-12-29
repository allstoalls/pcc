"""Async-yield state fields cannot alias an await or a delegated resume."""

from pathlib import Path

import pytest

from pcc.proof import eqsat_yield as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_all_four_fields_survive_packing():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("old, new", [
    ("low + stride * line + tag", "low + stride * line"),
    ("case [low, 0, line, 1]:", "case [low, _, line, 1]:"),
    ("word // 4194304 % 1048576", "word // 2097152 % 1048576"),
])
def test_bad_marker_or_delegate_extraction_invalidates_the_proof(old, new):
    source = PROOF.read_text()
    assert source.count(old) == 1
    with pytest.raises(CheckError) as rejected:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat_yield", source.replace(old, new))
    assert rejected.value.line > source[:source.index("def unpack(")].count("\n")
