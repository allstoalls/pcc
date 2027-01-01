"""The two eta overlaps, freshness and the diamond for arbitrary paths."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_extensional as ext
from pcc.proof.prelude import Refl
from pcc.proof.rules_terms import App, Lam, Num, Rec, Succ, Var, Zero, shift
from pcc.proof.session import CheckError, Session

CLAIMS = '''
from pcc.proof.prelude import And, Exists
from pcc.proof.rules_extensional import Moves, Path, Step, confluence, diamond, substitute
from pcc.proof.rules_terms import Subst, Term, subst


def one(t: Term, u: Term, v: Term, x: Step[t, u], y: Step[t, v]) -> Exists[Term, lambda k: And[Step[u, k], Step[v, k]]]:
    return diamond(t, u, v, x, y)


def many(t: Term, u: Term, v: Term, x: Path[t, u], y: Path[t, v]) -> Exists[Term, lambda k: And[Path[u, k], Path[v, k]]]:
    return confluence(t, u, v, x, y)


def parallel(s: Subst, r: Subst, each: Moves[s, r], t: Term, u: Term, e: Step[t, u]) -> Step[subst(s, t), subst(r, u)]:
    return substitute(s, r, each, t, u, e)
'''


def test_diamond_and_confluence():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_capturing_the_variable_is_refused():
    text = Path(ext.__file__).read_text()
    assert text.count("fresh: Eq[h, shift(before)]") == 1
    with pytest.raises(CheckError):
        Session()._check_source("<capture>", "capture", text.replace("fresh: Eq[h, shift(before)]", "fresh: Eq[h, before]"))


def both_orders(t, u, v, x, y, expected):
    for a, b, left, right in ((u, v, x, y), (v, u, y, x)):
        assert ext.diamond(t, a, b, left, right).witness == expected
        assert ext.confluence(t, a, b, ext.Next(a, left, ext.Stop()), ext.Next(b, right, ext.Stop())).witness == expected


def test_beta_below_eta():
    identity = Lam(Num(), Var(0))
    term = Lam(Num(), App(identity, Var(0)))
    inner = ext.EBeta(Var(0), Var(0), ext.EVar(), ext.EVar(), Refl())
    both_orders(term, identity, identity, ext.ELam(ext.ENum(), inner), ext.EEta(identity, Refl(), ext.still(identity)), identity)


def test_eta_below_beta():
    f = Var(0)
    body = App(shift(f), Var(0))
    term = App(Lam(Num(), body), Zero())
    fn = ext.EEta(f, Refl(), ext.EVar())
    beta = ext.EBeta(body, Zero(), ext.still(body), ext.EZero(), Refl())
    answer = App(f, Zero())
    both_orders(term, answer, answer, ext.EApp(fn, ext.EZero()), beta, answer)


def test_recursion_at_a_successor():
    q, y, s, j = Num(), Zero(), Var(0), Zero()
    term = Rec(q, y, s, Succ(j))
    step = ext.EUnfold(q, y, s, j, ext.ENum(), ext.EZero(), ext.EVar(), ext.EZero(), Refl())
    result = ext.unfold(q, y, s, j)
    both_orders(term, term, result, ext.still(term), step, result)
