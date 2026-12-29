"""Check private except* state replacement, including aborted selection."""

from pathlib import Path

import pytest

from pcc.proof import eqsat_star as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_unbox_is_checked_for_every_initial_state_and_clause_sequence():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("before, after", [
    ("same(original, proposed)", "True"),
    ("slots(later, original, left, pending, choose, merge)",
     "slots(later, original, rest, pending, choose, merge)"),
    ("pending = append(raised, outgoing)", "pending = append(outgoing, raised)"),
])
def test_reordering_or_losing_an_exception_invalidates_the_theorem(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat_star", source.replace(before, after))
    assert error.value.line > source[:source.index("def unbox(")].count("\n")


def test_selection_does_not_stop_at_an_empty_remainder():
    events = [model.Hit(2, 3, [10]), model.Miss(4), model.Hit(5, 0, [11]), model.Abort(12)]
    choose = lambda index: lambda rest: events[index]
    merge = lambda original: lambda rest: lambda pending: 100 * pending[0] + pending[1]
    for count, ending in [(3, [1011]), (4, [3, 0, 12])]:
        order = list(range(count))
        expected = [0, 1, 2, 1, 1, 3, 2, 4, 5, 1, *ending]
        assert model.boxed(order, model.State(1, 1, []), choose, merge) == expected
        assert model.slots(order, 1, 1, [], choose, merge) == expected
