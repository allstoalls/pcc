"""Registered, scoped constructor applications retain their indexed result."""
from __future__ import annotations

from pcc.proof import rules_instance as inst
from pcc.proof.prelude import Just, Refl
from pcc.proof.rules_extraction import replay
from pcc.proof.rules_mutual import Build, Family, Mutual, at, parameters
from pcc.proof.rules_record import scope
from pcc.proof.rules_record_check import check_fields, check_scope
from pcc.proof.rules_record_open import outside
from pcc.proof.rules_terms import Var
from pcc.proof.session import Session
from tests.proof.test_rules import A, N, S, Su, V, Z
from tests.proof.test_rules_mutual import PARITY, PLAIN
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Exists
from pcc.proof.rules_extraction import Groups, State
from pcc.proof.rules_instance import Instance, instance_head, names, result, result_type
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_open import outside
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_terms import Sort, Var
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Nat


def at_type(gs: Groups, state: State[gs], extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i]) -> Typed[
    scope(names(gs), extra), result(gs, extra, slot, i, a), Sort(a.member.level)
]:
    return result_type(gs, state, extra, slot, i, a)


def head(gs: Groups, state: State[gs], extra: Terms, slot: Nat, i: Nat, a: Instance[gs, extra, slot, i]) -> Exists[
    Terms, lambda xs: Pars[result(gs, extra, slot, i, a), apply(Var(outside(extra, slot)), xs)]
]:
    return instance_head(gs, state, extra, slot, i, a)
'''


def test_claims():
    Session()._check_source("<instance>", "instance", CLAIMS)


def use(gs, extra, g, n, site, i, args, values):
    state = replay(7, 5, gs).value
    ctx = scope(state.ctx, extra)
    valid = check_scope(5, state.ctx, state.valid, extra).value
    cs = g.constructors
    selected = inst.First()
    for _ in range(i):
        cs = cs.tail
        selected = inst.Later(selected)
    c = cs.head
    ds = check_fields(5, ctx, valid, lambda j: Var(outside(extra, j + n)), parameters(g.params, g.headers), args)
    assert isinstance(ds, Just)
    fields = check_fields(5, ctx, valid, lambda j: inst.actual(extra, n, args, j), c.fields, values)
    assert isinstance(fields, Just)
    a = inst.Applied(g, row(), n, site, c, selected, at(g.headers, c.owner).value, Refl(), Refl(), args, ds.value, values, fields.value)
    return state, a


def test_mutual_step_across_a_newer_family_and_an_extra_binder():
    gs = row(Mutual(row(), row(PLAIN), row()), PARITY)
    extra = row(A(V(2), Z()))
    state, a = use(gs, extra, PARITY, 1, inst.Older(0, Refl(), inst.Newest()), 1, row(), row(Z(), V(0)))
    assert inst.result(gs, extra, 1, 1, a) == A(V(2), Su(Z()))
    assert inst.result_type(gs, state, extra, 1, 1, a) is not None
    assert inst.instance_head(gs, state, extra, 1, 1, a).witness == row(Su(Z()))


def test_later_field_and_result_index_use_the_supplied_type():
    g = Mutual(row(), row(Family(row(S(0)), 1)), row(Build(0, row(S(0), V(0)), A(V(2), V(1)))))
    gs = row(g)
    state, a = use(gs, row(), g, 0, inst.Newest(), 0, row(), row(N(), Z()))
    assert inst.result(gs, row(), 0, 0, a) == A(V(0), N())
    assert inst.instance_head(gs, state, row(), 0, 0, a).witness == row(N())
