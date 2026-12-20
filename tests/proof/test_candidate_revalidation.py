"""Check the stopped-world decision that follows approximate discovery."""

from itertools import product
from pathlib import Path

import pytest

from pcc.proof import candidate_revalidation as model
from pcc.proof.session import CheckError, Session


def test_external_reference_theorem_checks_in_the_kernel():
    session = Session()
    session.check_source("case", "from pcc.proof.candidate_revalidation import keep_external\n")
    assert "pcc.proof.candidate_revalidation" in session.modules


def test_current_counts_match_an_independent_edge_count():
    for inside, outside in product(range(7), repeat=2):
        for held, rooted, selected, finalized in product((False, True), repeat=4):
            total = inside + outside + int(held)
            assert model.residual(total, inside, held) == outside
            keep = not selected or rooted or outside > 0 or (total == 0 and not finalized)
            assert model.retain(selected, total, inside, held, rooted, finalized) is keep


@pytest.mark.parametrize(("before", "after", "first_theorem"), (
    ("return monus(adjusted, internal)", "return monus(adjusted, suc(internal))", "cancel_internal"),
    ("positive(residual(total, internal, held))", "False", "keep_external"),
    ("return rooted or", "return False or", "keep_external"),
))
def test_checker_rejects_an_unsafe_revalidation(before, after, first_theorem):
    src = Path(model.__file__).read_text(encoding="utf-8")
    assert src.count(before) == 1
    with pytest.raises(CheckError) as rejected:
        Session().check_source("mutant", src.replace(before, after))
    assert rejected.value.path == "<source>"
    assert rejected.value.line > src.count("\n", 0, src.index("def " + first_theorem))
