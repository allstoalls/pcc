"""Strict positivity is stronger than an even number of sign changes."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_strict as rules
from pcc.proof.prelude import No, Yes
from pcc.proof.rules_strict import Argument, Member, Older, Other, Through, Unused, Variable, accepts, decide
from pcc.proof.session import CheckError, Session

CLAIMS = '''
from pcc.proof.prelude import Dec, Empty, Refl
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_strict import Member, Strict, Through, View, complete, decide, sound


def field(v: View) -> Dec[Strict(v)]:
    return decide(v)


def roll() -> Strict(Member(0, 0, 0, lambda i: True, lambda i: False)):
    return sound(Member(0, 0, 0, lambda i: True, lambda i: False), Refl())


def bad(h: Strict(Through(1, lambda i: True, Member(0, 0, 0, lambda i: True, lambda i: False)))) -> Empty:
    from_false = complete(Through(1, lambda i: True, Member(0, 0, 0, lambda i: True, lambda i: False)), h)
    return contradiction(from_false)
'''


def never(i):
    return False


def always(i):
    return True


REF = Member(0, 0, 0, always, never)


def test_original_contrast_and_both_directions_are_checked():
    Session()._check_source("<fields>", "fields", CLAIMS)


def test_a_decision_that_ignores_parameter_changes_fails_to_check():
    text = Path(rules.__file__).read_text()
    old = "return saturated(p, k, m, xs) and every(p, eq)"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<changed>", "changed", text.replace(old, "return saturated(p, k, m, xs)"))


@pytest.mark.parametrize("v", [
    Unused(), REF, Through(3, never, REF), Variable(True, 2, never),
    Member(2, 3, 5, always, never),
    Older(2, 1, 3, never, lambda i: Unused() if i == 0 else Argument(True, 2, never, True, lambda _: REF)),
])
def test_evidence(v):
    assert accepts(v) and isinstance(decide(v), Yes)


@pytest.mark.parametrize("v", [
    Other(), Through(1, always, REF), Through(5, lambda i: i == 3, Unused()),
    Variable(False, 0, never), Variable(True, 2, lambda i: i == 1),
    Member(2, 0, 1, always, never), Member(2, 1, 3, lambda i: i == 0, never),
    Member(2, 1, 3, always, always), Older(1, 2, 4, never, lambda i: Unused()),
    Older(1, 2, 3, always, lambda i: Unused()),
    Older(2, 0, 2, never, lambda i: Argument(i == 0, 0, never, True, lambda _: REF)),
    Argument(True, 1, always, True, lambda _: REF), Argument(True, 0, never, False, lambda _: REF),
    Argument(True, 0, never, True, lambda _: Through(1, always, REF)),
])
def test_refutation(v):
    assert not accepts(v) and isinstance(decide(v), No)


def test_out_of_range_and_disallowed_slots_are_never_opened():
    def unexpected(_):
        raise AssertionError("outside the inspected telescope")

    assert accepts(Older(0, 0, 0, unexpected, unexpected))
    assert not accepts(Older(2, 1, 2, unexpected, unexpected))
    assert not accepts(Argument(False, 2, unexpected, True, unexpected))
