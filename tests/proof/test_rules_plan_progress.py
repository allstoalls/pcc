"""A driver move always makes progress in the well-founded request tree."""
from __future__ import annotations

from pcc.proof import rules_plan_progress as drive
from pcc.proof.prelude import Inl, Inr, Nil
from pcc.proof.rules_extraction import replay
from pcc.proof.rules_extraction_examples import INDEXED
from pcc.proof.rules_mutual import prepare
from pcc.proof.rules_schedule import Ask, Done
from pcc.proof.rules_typed_group import advance, limits, needed
from pcc.proof.session import Session
from pcc.proof.terminate import below
from tests.proof.test_rules_decide_total import tower_at

CLAIMS = '''
from pcc.proof.prelude import Eq, Exists, Just, Or
from pcc.proof.rules_extraction import Groups, State
from pcc.proof.rules_mutual import Group, Typed
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_plan_progress import Next, progress, terminates
from pcc.proof.rules_schedule import Plan
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typed_group import Limits, advance, complete, limits, needed
from pcc.proof.runtime import Fn, Level, Nat, Type
from pcc.proof.terminate import Acc


def finite_limits(gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g]) -> Acc[
    Plan[Limits[gs, s, g, d]], lambda q: lambda p: Next(q, p), limits(gs, s, g, d)
]:
    return terminates(gs, s, g, d)


def step[u: Level, A: Type](p: Plan[A], low: Fn[Nat, Term, Type[u]], tower: Tower[needed(p), low]) -> Or[
    Exists[A, lambda x: Eq[complete(p), Just(x)]], Next(advance(p, low, tower), p)
]:
    return progress(p, low, tower)
'''


def test_progress_and_accessibility():
    Session()._check_source("<progress>", "progress", CLAIMS)


def test_each_advance_has_a_descent_witness():
    s = replay(0, 0, Nil()).value
    g = INDEXED
    d = prepare(4, s.ctx, s.valid, g).value
    p = limits(Nil(), s, g, d)
    acc = drive.terminates(Nil(), s, g, d)
    steps = 0
    while isinstance(p, Ask):
        tower = tower_at(needed(p))
        h = drive.progress(p, None, tower)
        assert isinstance(h, Inr)
        p = advance(p, None, tower)
        acc = below(acc, p, h.right)
        steps += 1
    assert isinstance(p, Done) and steps == p.value.depth == 8
    assert isinstance(drive.progress(p, None, tower_at(0)), Inl)
