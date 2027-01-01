"""Claims about the tower used by the decision of typing."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_decide_total as total
from pcc.proof.prelude import Cons, Nil, No, Yes
from pcc.proof.rules_decide import Declined, Has, HasNone, decide, in_universes
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_normal import ground, taller
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Var, Zero
from pcc.proof.rules_typing import Empty_, More, OfSort
from pcc.proof.session import CheckError, Session


CLAIMS = '''
from pcc.proof.prelude import Dec, Empty, List, Tt, Unit
from pcc.proof.rules_check import Found
from pcc.proof.rules_consistent import Less, Within, height
from pcc.proof.rules_decide import Answer, Declined, Has, HasNone, decide, in_universes
from pcc.proof.rules_decide_total import Reliable, below_tower, bound, context_within, height_within, reliable, sort_low, total
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Tower, ValidWithin, valid_height
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type, suc


def room_above_a_sort[ctx: List[Term]](n: Nat, i: Nat, a: Term, d: Typed[ctx, Sort(i), a], ok: Within(n, a, d)) -> Less[suc(i), n]:
    return sort_low(n, i, a, d, ok)


def the_height_fits[ctx: List[Term], t: Term](n: Nat, a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Small[height(a, d), n]:
    return height_within(n, a, d, ok)


def the_context_fits[ctx: List[Term]](n: Nat, valid: Valid[ctx], fine: ValidWithin(n, valid)) -> Small[valid_height(valid), n]:
    return context_within(n, valid, fine)


def normalization_answers[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low]) -> Reliable(n, in_universes(n, low, tower)):
    return reliable(n, low, tower)


def Responded[X: Type, ctx: List[Term], t: Term](answer: Answer[X, ctx, t]) -> Type:
    match answer:
        case Has(_, _, _):
            return Unit
        case HasNone(_):
            return Unit
        case Declined(_):
            return Empty


def cannot_decline[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, valid: Valid[ctx], ok: Small[bound(valid, t), n],
) -> Responded(decide(in_universes(n, low, tower), ctx, t, valid)):
    match total(n, low, tower, ctx, t, valid, ok), decide(in_universes(n, low, tower), ctx, t, valid):
        case (_, Has(_, _, _)):
            return Tt()
        case (_, HasNone(_)):
            return Tt()
        case (bad, Declined(_)):
            return bad


def typing_is_decided[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, valid: Valid[ctx], ok: Small[bound(valid, t), n],
) -> Dec[Found[ctx, t]]:
    return below_tower(n, low, tower, ctx, t, valid, ok)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_omitting_one_level_from_the_invariant_is_refused():
    text = Path(total.__file__).read_text("utf-8")
    old = "return suc(suc(suc(i)))"
    assert text.count(old) == 1
    with pytest.raises(CheckError, match="required|cannot decide"):
        Session()._check_source("<mutant>", "mutant", text.replace(old, "return suc(suc(i))"))


def tower_at(n):
    tower = ground()
    for i in range(n):
        tower = taller(i, None, tower)
    return tower


MOTIVE = Lam(Num(), Num())
STEP = Lam(Num(), Lam(Num(), Succ(Var(0))))


@pytest.mark.parametrize(("term", "height", "expected"), [
    (Var(0), 2, None),
    (Sort(3), 6, Sort(4)),
    (Prod(Sort(2), Sort(1)), 5, Sort(3)),
    (App(Lam(Sort(1), Var(0)), Sort(0)), 4, Sort(1)),
    (App(Sort(0), Sort(0)), 3, None),
    (Succ(Zero()), 2, Num()),
    (Rec(MOTIVE, Zero(), STEP, Succ(Zero())), 2, App(MOTIVE, Succ(Zero()))),
    (Rec(MOTIVE, Zero(), STEP, Num()), 2, None),
])
def test_decide_at_the_computed_bound(term, height, expected):
    n = total.bound(Empty_(), term)
    assert n == height
    tower = tower_at(n)
    answer = decide(in_universes(n, None, tower), Nil(), term, Empty_())
    decision = total.below_tower(n, None, tower, Nil(), term, Empty_(), small_same(n))
    if expected is None:
        assert isinstance(answer, HasNone)
        assert isinstance(decision, No) and callable(decision.refutation)
    else:
        assert isinstance(answer, Has) and answer.type_ == expected
        assert isinstance(decision, Yes) and decision.proof.witness == expected


def test_a_free_variable_can_require_more_than_the_written_universes():
    ctx, valid = Cons(Sort(3), Nil()), More(4, Empty_(), OfSort())
    term = Var(0)
    n = total.bound(valid, term)
    assert n == 5
    decision = total.below_tower(n, None, tower_at(n), ctx, term, valid, small_same(n))
    assert isinstance(decision, Yes) and decision.proof.witness == Sort(3)
    # Force normalization in the same context, one level below its height.
    answer = decide(in_universes(n - 1, None, tower_at(n - 1)), ctx, Succ(term), valid)
    assert isinstance(answer, Declined)
    assert isinstance(decide(in_universes(n, None, tower_at(n)), ctx, Succ(term), valid), HasNone)
