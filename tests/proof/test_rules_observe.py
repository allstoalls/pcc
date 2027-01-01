"""The evidence links the actual field to every nested view."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_observe as obs
from pcc.proof.prelude import Just, No, Nothing, Yes
from pcc.proof.rules_mutual import Family
from pcc.proof.rules_strict import Argument, Member, Older, Through
from pcc.proof.session import CheckError, Session
from tests.proof.test_rules import A, L, N, P, S, V, Z
from tests.proof.test_rules_mutual import INDEXED, PLAIN
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import And, Dec, Exists, Maybe
from pcc.proof.rules_observe import Frame, Reading, decide_field
from pcc.proof.rules_strict import Strict, View
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Nat


def from_field(depth: Nat, fuel: Nat, f: Frame, t: Term) -> Maybe[Exists[
    View, lambda v: And[Reading[f, t, v], Dec[Strict(v)]]
]]:
    return decide_field(depth, fuel, f, t)
'''


def test_field_has_evidence_and_a_decision():
    Session()._check_source("<read>", "read", CLAIMS)


def test_failing_to_instantiate_a_later_kind_fails_the_equation():
    s = Path(obs.__file__).read_text()
    needle = "slots(fuel, inspect, f, put_in(b, x), rest"
    assert s.count(needle) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<kinds>", "kinds", s.replace(needle, "slots(fuel, inspect, f, b, rest"))


def observe(frame, term, answer):
    d = obs.decide_field(5, 3, frame, term)
    assert isinstance(d, Just)
    assert isinstance(d.value.proof.right, answer)
    assert isinstance(d.value.proof.left, obs.Reduced)
    return d.value.witness


def test_indexed_recursive_field_and_sibling_in_index():
    f = obs.InScope(row(P(N(), S(0))), 0, row(INDEXED), row(), 0, 0)
    v = observe(f, A(V(0), Z()), Yes)
    assert isinstance(v, Member) and v.indices == 1
    paired = obs.InScope(row(P(S(0), S(1)), S(0)), 0, row(Family(row(S(0)), 1), PLAIN), row(), 0, 1)
    bad = observe(paired, A(V(0), V(1)), No)
    assert bad.hits(0)
    assert isinstance(observe(f, P(N(), A(V(1), V(0))), Yes), Through)


def test_preceding_argument_changes_the_domain_of_a_higher_order_slot():
    kind = P(S(0), P(P(V(0), S(0)), S(0)))
    f = obs.InScope(row(S(0), kind), 0, row(PLAIN), row(obs.Prior(2, 0, lambda i: i == 1)), 0, 0)
    term = A(A(V(1), N()), L(N(), V(1)))
    v = observe(f, term, Yes)
    assert isinstance(v, Older) and isinstance(v.slots(1), Argument)
    assert v.slots(1).count == 1 and not v.slots(1).domains(0)
    # D occurs on the left of the arrow after substituting A := D.
    bad = observe(f, A(A(V(1), V(0)), L(V(0), V(1))), No)
    assert bad.slots(1).domains(0)
    observe(f, A(A(V(1), N()), L(N(), P(V(1), N()))), No)
    assert obs.extract(1, 4, f, term) == Nothing()
    assert obs.extract(4, 0, f, term) == Nothing()


def test_nested_argument_opening_preserves_prior_variables():
    kind = P(N(), P(N(), S(0)))
    assert obs.opened(kind, V(0)) == A(A(V(2), V(1)), V(0))
