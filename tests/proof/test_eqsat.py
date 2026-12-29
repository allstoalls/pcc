"""The fixed-width certificate covers arithmetic at every intermediate node."""

from pathlib import Path

import pytest

from pcc.proof import eqsat
from pcc.proof.ring import At, Num, Plus, Times
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively


PROOF = Path(eqsat.__file__)


def test_the_kernel_accepts_the_checker_and_an_actual_certificate():
    session = Session()
    session.check_file(str(PROOF))
    confirm_natively(str(PROOF))
    session.check_source("factor", """
from pcc.proof.eqsat import accepts, evaluate, sound
from pcc.proof.prelude import Eq, Refl
from pcc.proof.ring import At, Plus, Times
from pcc.proof.runtime import Nat

def factor(env: list[Nat]) -> Eq[
    evaluate(Plus(Times(At(0), At(1)), Times(At(0), At(2))), env, 255),
    evaluate(Times(At(0), Plus(At(1), At(2))), env, 255)
]:
    return sound(Plus(Times(At(0), At(1)), Times(At(0), At(2))),
                 Times(At(0), Plus(At(1), At(2))), env, [(1, [0, 1]), (1, [0, 2])], 255, Refl())
""")


def test_proving_only_the_left_side_is_insufficient():
    source = PROOF.read_text()
    check = "and alike(normal(b, k), cert)"
    assert source.count(check) == 1
    with pytest.raises(CheckError) as failure:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat", source.replace(check, "and alike(normal(a, k), cert)"))
    assert failure.value.line > source[:source.index("def sound(")].count("\n")


@pytest.mark.parametrize("width", [8, 16, 32, 64])
def test_subtraction_after_wrapping_distribution(width):
    k = (1 << width) - 1
    x, y, z = At(0), At(1), At(2)
    # x*(y+z) - x*y. Each intermediate may overflow.
    before = Plus(Times(x, Plus(y, z)), Times(Num(k), Times(x, y)))
    after = Times(x, z)
    cert = eqsat.normal(before, k)
    assert cert == [(1, [0, 2])]
    assert eqsat.accepts(before, after, cert, k)
    assert not eqsat.accepts(before, Times(x, y), cert, k)
    assert not eqsat.accepts(before, after, [(2, [0, 2])], k)
    assert not eqsat.accepts(before, after, cert, k * 2 + 1)
    for a in (0, 1, k >> 1, k - 1, k):
        for b in (0, 1, k):
            for c in (0, 1, k):
                assert eqsat.evaluate(before, [a, b, c], k) == (a * (b + c) - a * b) & k
                assert eqsat.evaluate(after, [a, b, c], k) == (a * c) & k
