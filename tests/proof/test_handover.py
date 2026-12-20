"""The selection discovered earlier cannot override current strong reachability."""

from itertools import product
from pathlib import Path

import pytest

from pcc.proof import handover
from pcc.proof.reachability import Begin, Visit
from pcc.proof.session import CheckError, Session
from pcc.proof.vectors import lookup
from tests.proof.reachability_support import POSITIONS, _bits


def test_both_handover_theorems_check():
    session = Session()
    session.check_source("handover_example",
                         "from pcc.proof.handover import keep_borrowed_path, keep_owned_path\n")
    assert {"pcc.proof.candidate_revalidation", "pcc.proof.reachability",
            "pcc.proof.handover"} <= set(session.modules)


def test_current_counts_and_edge_strength_determine_the_marked_path():
    a, b, c = POSITIONS
    for selected, held, rooted, finalized, owned, strong in product((False, True), repeat=6):
        trace = Visit(Visit(Begin(), a, b, True), b, c, strong)
        total = 1 + int(held) + int(owned)
        live = handover.after_handover(_bits(0), a, trace, selected, total, 1, held, rooted, finalized)
        expected = not selected or owned or rooted
        assert tuple(lookup(live, i) for i in POSITIONS) == (expected, expected, expected and strong)


@pytest.mark.parametrize(("original", "unsafe", "theorem"), [
    ("held, rooted, finalized)),", "held, False, finalized)),", "keep_borrowed_path"),
    ("retain(selected, total, internal,", "retain(selected, internal, internal,", "keep_owned_path"),
    ("publish(marks, root, retain(", "publish(marks, root, not selected and retain(", "keep_borrowed_path"),
    ("internal, held, rooted, finalized)),", "internal, True, rooted, finalized)),", "keep_owned_path"),
])
def test_unsafe_handover_fails_in_the_kernel(original, unsafe, theorem):
    text = Path(handover.__file__).read_text(encoding="utf-8")
    source, rest = text.split("def keep_seeded_path", 1)
    assert source.count(original) == 1
    mutant = source.replace(original, unsafe) + "def keep_seeded_path" + rest
    with pytest.raises(CheckError) as failed:
        Session().check_source("broken", mutant)
    assert failed.value.path == "<source>"
    assert failed.value.line > mutant.count("\n", 0, mutant.index("def " + theorem))
