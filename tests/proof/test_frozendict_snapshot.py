"""Check source updates, entry order and calls that must reach Python."""
from pathlib import Path

import pytest

from pcc.proof import frozendict_snapshot as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_source_mutation_does_not_alias_the_snapshot():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    rows = [4, 7, 8]
    seen = model.choose(True, True, True, 9, rows, [])
    rows.clear()
    assert seen == [9, 0, 4, 7, 8]


@pytest.mark.parametrize("before,after", [
    ("builtin and exact", "exact"),
    ("builtin and exact", "builtin"),
    ("and no_keywords:", ":"),
    ("if source == copy:", "if source != copy:"),
    ("visible(owner, rows)", "visible(owner, [])"),
])
def test_wrong_owner_or_skipped_protocol_is_refused(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
