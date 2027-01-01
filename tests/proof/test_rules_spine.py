"""Ordered applications, evidence for reductions and dependent parameters."""
from __future__ import annotations

from pcc.proof import rules_spine as sp
from pcc.proof.prelude import Just, Nothing
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_strict import accepts
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, R, S, Su, V, Z
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Maybe
from pcc.proof.rules_normal import Halts, Normal
from pcc.proof.rules_record import Terms
from pcc.proof.rules_spine import NormalArgs, Reference, Spine, allowed, member, reference, run, split
from pcc.proof.rules_strict import Strict
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Nat


def normalized(n: Nat, t: Term) -> Maybe[Halts[t]]:
    return run(n, t)


def ordered(t: Term, h: Normal[t]) -> Spine[t]:
    return split(t, h)


def clean(p: Nat, k: Nat, j: Nat, target: Nat, xs: Terms, nf: NormalArgs(xs), ok: Strict(member(p, k, j, target, xs, nf))) -> Reference[p, k, j, target, xs]:
    return reference(p, k, j, target, xs, nf, ok)


def legal(p: Nat, k: Nat, j: Nat, target: Nat, xs: Terms, nf: NormalArgs(xs), h: Reference[p, k, j, target, xs]) -> Strict(member(p, k, j, target, xs, nf)):
    return allowed(p, k, j, target, xs, nf, h)
'''


def test_claims():
    Session()._check_source("<spine>", "spine", CLAIMS)


def opened(t, fuel=2):
    h = sp.run(fuel, t)
    assert isinstance(h, Just)
    match h.value:
        case sp.Pair(k, sp.Both(_, nf)):
            parts = sp.split(k, nf)
            assert apply(parts.root, parts.args) == k
            return parts


def test_reduction_then_decomposition():
    xs = row(V(2), V(1), Su(Z()))
    t = A(L(S(0), V(0)), apply(V(3), xs))
    assert sp.run(0, t) == Nothing()
    assert opened(t).root == V(3) and opened(t).args == xs
    neutral = R(L(N(), N()), Z(), L(N(), L(N(), V(0))), V(0))
    assert opened(neutral).root == neutral
    assert opened(R(L(N(), N()), Z(), L(N(), L(N(), V(0))), Z())).root == Z()


def test_conversion_at_a_binder_and_free_indices():
    def valid(*args):
        got = opened(apply(V(3), row(*args)))
        return accepts(sp.member(2, 1, 1, 3, got.args, got.normals))

    assert valid(V(2), V(1), Z())
    assert valid(L(N(), A(V(3), V(0))), V(1), V(0))
    assert not valid(V(1), V(2), Z())
    assert not valid(V(2), V(1), V(3))
    assert not valid(V(2), V(1))
