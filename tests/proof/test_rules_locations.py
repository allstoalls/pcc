"""Compare named signature entries and levels with the evaluator's actual quotation."""
from __future__ import annotations

from pcc.proof import rules_locations as loc
from pcc.proof.kernel import Context, Kernel
from pcc.proof.prelude import Just
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_terms import exts, subst
from pcc.proof.session import Session
from pcc.proof.terms import free_levels, mentions_const, var
from tests.proof.test_rules import A, L, P, S, V, to_core
from tests.proof.test_rules_extraction import close

CLAIMS = '''
from pcc.proof.prelude import Eq, Just, bnot
from pcc.proof.rules_locations import address, clear, closure, enter, mentions, quote, read_body, roundtrip
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_terms import Subst, Term, Var, exts, put_in, shift, subst
from pcc.proof.runtime import Nat


def key(d: Nat, x: Nat) -> Eq[quote(d, address(d, x)), x]:
    return roundtrip(d, x)


def hit(d: Nat, i: Nat, t: Term) -> Eq[bnot(clear(d, address(d, i), t)), occurrence(i, Just(t))]:
    return mentions(d, i, t)


def fresh(s: Subst, t: Term) -> Eq[closure(lambda i: shift(s(i)), t, Var(0)), subst(lambda j: exts(s, j), t)]:
    return enter(s, t)


def closure_result(s: Subst, t: Term, a: Term, v: Term, k: Term, run: Pars[closure(s, t, a), v], nv: Normal[v],
                   path: Pars[put_in(subst(lambda j: exts(s, j), t), a), k], nk: Normal[k]) -> Eq[v, k]:
    return read_body(s, t, a, v, k, run, nv, path, nk)
'''


def test_checked_locations_and_closures():
    Session()._check_source("<locations>", "locations", CLAIMS)


def test_the_actual_named_and_neutral_scans():
    names = ["D", "E", "Old"]
    for d in range(5):
        for x in range(d + len(names)):
            target = loc.address(d, x)
            assert loc.quote(d, target) == x and loc.address(d + 1, x + 1) == target
            for i in range(d + len(names)):
                for t in (V(i), L(S(0), V(i + 1)), P(V(i), L(S(0), A(V(i + 2), V(0)))), P(S(0), V(0))):
                    raw = close(to_core(t), names, d)
                    kernel = target.level in free_levels(raw, d) if isinstance(target, loc.Local) else mentions_const(raw, names[target.slot])
                    assert kernel == (not loc.clear(d, target, t)) == occurrence(x, Just(t))


def test_fresh_opening_in_the_machine_keeps_the_captured_level():
    m = Kernel().machine(Context())
    body = P(V(1), V(1))
    fn = m.evaluate(to_core(L(S(0), body)), (var(0),))
    opened = m.apply_closure(fn.closure, var(1))
    assert m.quote(opened, 2) == to_core(subst(lambda j: exts(V, j), body))
    assert m.quote(m.apply_closure(fn.closure, var(0)), 1) == to_core(loc.closure(V, body, V(0)))
