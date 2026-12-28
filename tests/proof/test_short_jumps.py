"""Short x86-64 jumps reach their targets: the assembler against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_short_jumps, short_jumps_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(short_jumps_source.__file__).parent
SOURCE = extract_short_jumps.SOURCE


def checked_with(source):
    session = Session()
    session._check_source("<short_jumps_source>", "pcc.proof.short_jumps_source", source)
    session._check_source(str(PROOF / "short_jumps.py"), "pcc.proof.short_jumps", (PROOF / "short_jumps.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "short_jumps_source.py").read_text("utf-8") == extract_short_jumps.translate(), (
        "run python -m pcc.proof.extract_short_jumps > pcc/proof/short_jumps_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.prelude import Eq, monus
from pcc.proof.runtime import Nat
from pcc.proof.short_jumps import apart, further, in_order, outside, still_ahead, still_behind
from pcc.proof.short_jumps_source import Jumps, moved, near_ahead, near_behind


def places_keep_their_order(
    jumps: Jumps, low: Nat, high: Nat, order: Eq[apart(jumps, 0), True], ahead: Eq[low <= high, True], first: Eq[outside(jumps, low), True],
    second: Eq[outside(jumps, high), True], start: Eq[0 <= low, True],
) -> Eq[moved(jumps, low) <= moved(jumps, high), True]:
    return in_order(jumps, 0, low, high, order, ahead, first, second, start)


def a_jump_forward_reaches(
    judged: Jumps, last: Jumps, end: Nat, target: Nat, order: Eq[apart(last, 0), True], ahead: Eq[end <= target, True],
    first: Eq[outside(last, end), True], second: Eq[outside(last, target), True], start: Eq[0 <= end, True], more: Eq[further(judged, last), True],
    near: Eq[near_ahead(judged, end, target), True],
) -> Eq[monus(moved(last, target), moved(last, end)) <= 127, True]:
    return still_ahead(judged, last, end, target, 0, order, ahead, first, second, start, more, near)


def a_jump_back_reaches(
    judged: Jumps, last: Jumps, end: Nat, target: Nat, order: Eq[apart(last, 0), True], ahead: Eq[target <= end, True],
    first: Eq[outside(last, target), True], second: Eq[outside(last, end), True], start: Eq[0 <= target, True], more: Eq[further(judged, last), True],
    near: Eq[near_behind(judged, end, target), True],
) -> Eq[monus(moved(last, end), moved(last, target)) <= 128, True]:
    return still_behind(judged, last, end, target, 0, order, ahead, first, second, start, more, near)
'''


def test_the_theorems_say_that_each_short_jump_reaches():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new"), [
    ("if -128 <= away <= 127:", "if -128 <= away <= 128:"),
    ("if -128 <= away <= 127:", "if -129 <= away <= 127:"),
    ("SHORT_LENGTH = 2\n", "SHORT_LENGTH = 1\n"),
    ("(given[reach] - given[index + 1])", "(given[reach] - given[index])"),
    ("                short[index] = 1\n", "                short[index] = 1\n                short[index - 1] = 1\n"),
    ("self.given[bisect_left(self.starts, position)]", "self.given[bisect_left(self.starts, position + 1)]"),
])
def test_another_decision_does_not_check(tmp_path, old, new):
    text = (Path(extract_short_jumps.FOLDER) / SOURCE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (tmp_path / SOURCE).write_text(text.replace(old, new), "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_short_jumps.translate(str(tmp_path)))
