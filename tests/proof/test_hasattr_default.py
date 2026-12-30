"""The missing marker is never a value supplied from Python."""
from pathlib import Path

import pytest

from pcc.proof import hasattr_default as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_only_the_checked_default_reports_absence():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    assert model.probe(0, 1)
    assert not model.probe(1, 1)


def test_a_public_default_is_not_proved():
    source = PROOF.read_text()
    assert source.count("answer == default") == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace("answer == default", "answer == 0"))


def test_using_an_unrelated_field_is_rejected():
    source = PROOF.read_text()
    assert source.count("return lookup(text)") == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace("return lookup(text)", "return lookup(field)"))
