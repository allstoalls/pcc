"""Construction, elimination and the dependent positions of a field shape."""
from __future__ import annotations

from pcc.proof import rules_field_example as ex
from pcc.proof import rules_field_model as model
from pcc.proof.prelude import Pair
from pcc.proof.rules_extraction import replay
from pcc.proof.rules_mutual import Build, Mutual
from pcc.proof.rules_positive import Again, Plain, Under, With
from pcc.proof.rules_typing import OfZero
from pcc.proof.session import Session
from tests.proof.test_rules import A, N, P, S, V, Z
from tests.proof.test_rules_mutual import PLAIN
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.rules_extraction import Groups
from pcc.proof.rules_field_model import (
    Children, Goal, Legal, Motive, Step, Tree, World, cases, code, constructed, constructor, ctx, induction, tag,
)
from pcc.proof.rules_instance import Instance, result
from pcc.proof.rules_positive import first
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Nat


def sound(gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i], d: Legal[gs, w, slot, i, a]) -> Typed[
    ctx(gs, w), code(gs, w, slot, i, a), result(gs, w.extra, slot, i, a)
]:
    return constructed(gs, w, slot, i, a, d)


def matching(gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i],
             h: Legal[gs, w, slot, i, a], ds: Children[gs, w, slot, i, a]) -> Eq[
    first(cases(gs, w, slot, result(gs, w.extra, slot, i, a), code(gs, w, slot, i, a),
                constructor(gs, w, slot, i, a, h, ds))).index, i
]:
    return tag(gs, w, slot, i, a, h, ds)


def eliminate(gs: Groups, w: World[gs], Q: Motive[gs, w], step: Step[gs, w, Q], i: Goal, v: Tree[gs, w, i]) -> Q(i)(v):
    return induction(gs, w, Q, step, i, v)
'''


def test_checked_introduction_elimination_and_induction():
    Session()._check_source("<model>", "model", CLAIMS)


def test_induction_visits_the_child_and_recovers_the_tag():
    gs, w = ex.GS, ex.world()
    for tree, value, expected in [(ex.zero_tree(), V(1), 0), (ex.one(), A(V(0), V(1)), 1)]:
        goal = model.DataAt(0, V(2), value)
        assert model.cases(gs, w, 0, V(2), value, tree).witness.index == expected
        depth = model.induction(gs, w, None, lambda i: lambda h: lambda ih: ex.height(i, h, ih), goal, tree)
        assert depth == expected


def test_dependent_fields_use_the_actual_preceding_term():
    shape = model.children(V, row(S(0), V(0)), row(N(), Z()))
    assert isinstance(shape, With)
    assert shape.one == Again(model.AtType(S(0), N()))
    assert shape.two.one == Again(model.AtType(N(), Z()))


def test_function_obligations_are_at_the_instantiated_result():
    shape = model.demand(ex.GS, ex.world(), P(N(), A(V(3), V(0))), V(0))
    assert isinstance(shape, Under)
    assert shape.to(Pair(Z(), OfZero())) == Again(model.AtType(A(V(2), Z()), A(V(0), Z())))


def test_nested_reference_reenters_the_older_family_at_the_specialized_type():
    box = Mutual(row(S(0)), row(PLAIN), row(Build(0, row(V(0)), A(V(2), V(1)))))
    rose = Mutual(row(), row(PLAIN), row(Build(0, row(A(V(1), V(0))), V(1))))
    gs = row(rose, box)
    s = replay(5, 3, gs).value
    w = model.Model(s, row(), s.valid, lambda slot: lambda i: V(i))
    assert model.demand(gs, w, A(V(1), V(0)), V(2)) == Again(model.DataAt(1, A(V(1), V(0)), V(2)))
    assert isinstance(model.demand(gs, w, N(), Z()), Plain)
