"""The loop model the typed-int certificates rest on: checked, and run by Python."""

from __future__ import annotations

import pytest

from pcc.proof import bounded_loop
from pcc.proof.session import CheckError, Session

_HEADER = """\
from pcc.proof.bounded_loop import Add, Counter, Div, Lit, Mod, Mul, runs_safely
from pcc.proof.prelude import Eq, Refl
"""


def _decided(claim: str, verdict: str) -> str:
    return _HEADER + f"\n\ndef decided() -> Eq[{claim}, {verdict}]:\n    return Refl()\n"


_CASES = (
    ("runs_safely(3, 0, 0, Counter(), False, 3)", True),
    ("runs_safely(3, 0, 0, Counter(), True, 3)", False),
    ("runs_safely(4, 1, 2, Mul(Counter(), Lit(2)), False, 19)", True),
    ("runs_safely(4, 1, 2, Mul(Counter(), Lit(2)), True, 19)", False),
    ("runs_safely(5, 0, 0, Add(Mod(Counter(), 2), Div(Counter(), 1)), False, 9)", True),
    ("runs_safely(2, 0, 9, Lit(0), False, 8)", False),
)


@pytest.mark.parametrize(("claim", "verdict"), _CASES)
def test_the_kernel_and_python_compute_the_same_verdict(claim, verdict):
    namespace = dict(vars(bounded_loop))
    assert eval(claim, namespace) is verdict
    Session().check_source("case", _decided(claim, str(verdict)))
    with pytest.raises(CheckError):
        Session().check_source("case", _decided(claim, str(not verdict)))


def test_the_theorem_is_checked():
    session = Session()
    session.check_source(
        "case",
        "from pcc.proof.bounded_loop import certify\n",
    )
    assert "pcc.proof.bounded_loop" in session.modules
