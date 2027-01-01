"""Head, arity and uniformity are forced by the normal form."""
from __future__ import annotations

from pcc.proof.prelude import No, Yes
from pcc.proof.rules_mutual import Build, Family
from pcc.proof.rules_raw_result import classify
from pcc.proof.rules_spine import run
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, S, V, Z
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Both, Dec, Eq, Nil
from pcc.proof.rules_mutual import Constructor, Header, Result
from pcc.proof.rules_normal import Halts
from pcc.proof.rules_raw_result import classify, recover, unpack
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_spine import Bare
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Nat


def exact(p: Nat, c: Constructor, h: Header, k: Halts[c.result]) -> Dec[Result[p, c, h]]:
    return classify(p, c, h, k)


def invert(f: Term, xs: Terms, h: Bare(f)) -> Eq[unpack(apply(f, xs), Nil()), Both(f, xs)]:
    return recover(f, xs, h)
'''


def test_checked_inversion_and_refutation():
    Session()._check_source("<raw-result>", "raw_result", CLAIMS)


def test_bare_head_arity_and_parameter_position():
    header = Family(row(N()), 0)
    result = A(A(V(2), V(1)), Z())
    for t in [result, A(L(S(0), V(0)), result)]:
        d = classify(1, Build(0, row(N()), t), header, run(1, t).value)
        assert isinstance(d, Yes)
        assert d.proof.args == row(V(1), Z())
    for t in [A(A(V(3), V(1)), Z()), A(V(2), V(1)), A(A(V(2), V(0)), Z()), A(result, Z())]:
        assert isinstance(classify(1, Build(0, row(N()), t), header, run(0, t).value), No)
