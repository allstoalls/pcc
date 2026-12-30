"""Use the actual caller dictionaries and preserve the order of lookups."""
from pathlib import Path

import pytest

from pcc.proof import module_entry as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_module_events():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    assert model.direct(10, 11, 12, 13, True) == [1, 2, 3, 12, 13, 10, 11, 11, 4, 5]


@pytest.mark.parametrize("before,after", [
    ("ns, ns, 4, 5", "ns, 0, 4, 5"),
    ("1, 2, *rest", "1, *rest"),
    ("frame, code, ns", "code, frame, ns"),
    ("run([source, namespace])([])", "run([namespace, source])([])"),
    ("case _:\n                return run(positional)(keywords)", "case _:\n                return run(positional)([])"),
])
def test_lost_lookup_or_namespace_is_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
