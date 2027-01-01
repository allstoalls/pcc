"""The checked quotation boundary distinguishes levels and family names."""
from __future__ import annotations

from pcc.proof import rules_machine_quote as q
from pcc.proof.prelude import Just
from pcc.proof.rules_locations import Local, Named, address
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_terms import Rec
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, Su, V, Z

CLAIMS = '''
from pcc.proof.prelude import Eq, Just, bnot
from pcc.proof.rules_locations import address
from pcc.proof.rules_machine_quote import Image, absent, decode, encode, hit, restore, scoped, valid
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Nat


def back(d: Nat, t: Term) -> Eq[decode(d, encode(d, t)), t]:
    return restore(d, t)


def scope(d: Nat, t: Term) -> Eq[scoped(d, encode(d, t)), True]:
    return valid(d, t)


def scan(d: Nat, i: Nat, q: Image, ok: Eq[scoped(d, q), True]) -> Eq[
    bnot(absent(address(d, i), q)), occurrence(i, Just(decode(d, q)))
]:
    return hit(d, i, q, ok)
'''


def test_checked_roundtrip_and_occurrence():
    Session()._check_source("<machine-quote>", "machine_quote", CLAIMS)


def test_compact_literals_and_local_vs_named_slots():
    assert q.encode(0, Z()) == q.Literal(0)
    assert q.encode(0, Su(Su(Z()))) == q.Literal(2)
    assert q.encode(1, Su(V(0))) == q.Successor(q.Reference(Local(0)))
    assert q.encode(1, V(1)) == q.Reference(Named(0))
    for d in range(4):
        for t in [L(S(0), P(V(1), A(V(3), V(0)))), Rec(L(N(), V(2)), Z(), V(1), Su(V(0))), Su(Su(Z()))]:
            encoded = q.encode(d, t)
            assert q.scoped(d, encoded)
            assert q.decode(d, encoded) == t
            for i in range(5):
                assert (not q.absent(address(d, i), encoded)) == occurrence(i, Just(t))


def test_truncated_subtraction_cannot_hide_out_of_scope_levels():
    bad = q.Reference(Local(1))
    assert q.decode(1, bad) == V(0)
    assert not q.scoped(1, bad)
    assert not q.scoped(1, q.Function(bad, q.Numbers()))
    assert q.scoped(1, q.Function(q.Numbers(), bad))
