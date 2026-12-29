"""A non-final root store cannot observe or replace the active exception."""

from pathlib import Path

import pytest

from pcc.proof import extract_lone_store, lone_store_source, nonfinal_cleanup
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(nonfinal_cleanup.__file__)


def test_uses_the_current_store_projection():
    assert extract_lone_store.translate() == Path(lone_store_source.__file__).read_text()
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("before, after", [
    ("return ordinary and not dying and (lasting or others)", "return ordinary and not dying"),
    ("return ordinary and not dying and (lasting or others)", "return lasting or others"),
    ("if not alone:\n        return False", "if not alone:\n        return True"),
    ("return Both(pending, trace)", "return Both(0, trace)"),
    ("return run(events, pending, callback)", "return run(events, 0, callback)"),
])
def test_last_owner_and_error_mutations_fail(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError) as failure:
        Session()._check_source(str(PROOF), nonfinal_cleanup.__name__, source.replace(before, after))
    assert failure.value.line > source[:source.index("def other_threads(")].count("\n")
