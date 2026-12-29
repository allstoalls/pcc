"""Call plans for native and foreign await sends."""

from pathlib import Path

import pytest

from pcc.proof import await_send as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_send_call_events_and_observations_agree():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("original, replacement", [
    ("[owner, value] if bind", "[value, owner] if bind"),
    ("if bind else [value]", "if bind else [owner, value]"),
    ("[Resume(owner, value)]", "[Resume(value, owner)]"),
    ("[Lookup(owner), Fail(error)]\n        case Loaded(method, bind):\n            roots",
     "[Lookup(owner), Lookup(owner), Fail(error)]\n        case Loaded(method, bind):\n            roots"),
])
def test_duplicate_lookup_wrong_argument_or_extra_binding_breaks_the_proof(original, replacement):
    source = PROOF.read_text()
    assert source.count(original) == 1
    with pytest.raises(CheckError) as rejected:
        Session()._check_source(str(PROOF), model.__name__, source.replace(original, replacement))
    assert rejected.value.line > source[:source.index("def same_events(")].count("\n")
