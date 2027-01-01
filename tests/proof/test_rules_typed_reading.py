"""No speculative depth, arity or annotation is needed once the domain is typed."""
from __future__ import annotations

import pytest

from pcc.proof import rules_schedule as schedule
from pcc.proof import rules_typed_reading as read
from pcc.proof.prelude import Just, Nothing
from pcc.proof.rules_extraction import replay
from pcc.proof.rules_group_input import family
from pcc.proof.rules_kind_prefix import history as correct_history, initial
from pcc.proof.rules_mutual import prepare
from pcc.proof.rules_observe import extract
from pcc.proof.rules_strict import accepts
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, V
from tests.proof.test_rules_extraction import BOX, CONTRA, DEPENDENT, nested
from tests.proof.test_rules_record_check import row
from tests.proof.test_rules_schedule import solve

CLAIMS = '''
from pcc.proof.rules_kind_prefix import Correct
from pcc.proof.rules_observe import Frame, Observation
from pcc.proof.rules_schedule import Budget, Plan, bounds
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typed_reading import read
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Nat


def typed(f: Frame, w: Correct[f], v: Valid[f.ctx], t: Term, l: Nat, d: Typed[f.ctx, t, Sort(l)]) -> Plan[Observation[f, t]]:
    return read(f, w, v, t, l, d)


def enough(f: Frame, w: Correct[f], v: Valid[f.ctx], t: Term, l: Nat, d: Typed[f.ctx, t, Sort(l)]) -> Plan[
    Budget[Observation[f, t], read(f, w, v, t, l, d)]
]:
    return bounds(read(f, w, v, t, l, d))
'''


def test_typed_field_has_a_finite_inspection():
    Session()._check_source("<reading>", "reading", CLAIMS)


@pytest.mark.parametrize("earlier,t,expected", [
    ([], V(0), True),
    ([], P(V(0), N()), False),
    ([], P(N(), P(N(), V(2))), True),
    ([BOX], A(V(1), V(0)), True),
    ([CONTRA], A(V(1), V(0)), False),
    ([BOX], A(V(1), A(V(1), V(0))), True),
    ([DEPENDENT], A(A(V(1), N()), L(N(), V(1))), True),
    ([DEPENDENT], A(A(V(1), N()), L(N(), P(V(1), N()))), False),
])
def test_solve_typed_field(earlier, t, expected):
    gs = row(*earlier)
    s = replay(6, 4, gs).value
    g = nested(t)
    formed = prepare(5, s.ctx, s.valid, g).value.left
    f = family(s.ctx, s.library, g, 0)
    previous = correct_history(gs, s.ctx, s.library, s.history)
    well = initial(s.ctx, s.library, previous, g, 0)
    program = read.read(f, well, formed.binders, t, 0, formed.constructors.left.left)
    limit = solve(schedule.bounds(program))
    assert schedule.execute(0, limit.fuel, program) == Nothing()
    for extra in (0, 2):
        answer = schedule.execute(limit.depth + extra, limit.fuel + extra, program)
        assert isinstance(answer, Just)
        assert accepts(answer.value.witness) == accepts(limit.value.witness) == expected
    assert accepts(extract(7, 4, f, t).value.witness) == expected
