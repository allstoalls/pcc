"""One comparison asks whether an integer is in a range: the optimizer against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_range_test, range_test_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(range_test_source.__file__).parent
SOURCE = extract_range_test.SOURCE


def checked_with(source):
    session = Session()
    session._check_source("<range_test_source>", "pcc.proof.range_test_source", source)
    session._check_source(str(PROOF / "range_test.py"), "pcc.proof.range_test", (PROOF / "range_test.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "range_test_source.py").read_text("utf-8") == extract_range_test.translate(), (
        "run python -m pcc.proof.extract_range_test > pcc/proof/range_test_source.py and repair the proof"
    )


#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.range_test import same_answer
from pcc.proof.range_test_source import asks
from pcc.proof.runtime import Nat


def in_the_range(
    size: Nat, positive: Eq[0 < size, True], x: Nat, low: Nat, high: Nat, x_is: Eq[x < size, True], some: Eq[low <= high, True],
    high_is: Eq[high < size, True],
) -> Eq[asks(size, positive, x, low, high), low <= x and x <= high]:
    return same_answer(size, positive, x, low, high, x_is, some, high_is)
'''


def test_the_theorem_says_which_integers_get_a_yes():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new"), [
    ('return low, "ult", high - low + 1', 'return low, "ult", high - low'),
    ('return low, "ult", high - low + 1', 'return 0, "ult", high - low + 1'),
    ('        return 0, "sle", high', '        return 0, "sge", high'),
    ("    if high == most:\n", "    if low == most:\n"),
])
def test_another_comparison_does_not_check(tmp_path, old, new):
    text = (Path(extract_range_test.FOLDER) / SOURCE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (tmp_path / SOURCE).write_text(text.replace(old, new), "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_range_test.translate(str(tmp_path)))
