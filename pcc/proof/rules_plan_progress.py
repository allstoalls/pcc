"""Why the host's sequence of tower requests cannot get stuck or run forever.

Each move is to a strict subtree, even when the requested height
increases. On the next move the universe level can be chosen afresh.
This avoids a single universe claimed to contain every finite tower.
"""
from __future__ import annotations

from pcc.proof.prelude import Empty, Eq, Exists, Inl, Inr, Just, Or, Pair, Refl, absurd, subst
from pcc.proof.rules_extraction import Groups, State
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_mutual import Group, Typed
from pcc.proof.rules_normal import Halts, Tower
from pcc.proof.rules_schedule import Ask, Done, Plan, answer
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typed_group import Limits, advance, complete, limits, needed
from pcc.proof.runtime import Fn, Level, Nat, Type
from pcc.proof.terminate import Acc, Below


def Next[A: Type](q: Plan[A], p: Plan[A]) -> Type:
    match p:
        case Done(_):
            return Empty
        case Ask(_, t, _, _, _, more):
            return Exists[Halts[t], lambda h: Eq[more(h), q]]


type Finite[A: Type, p: Plan[A]] = Acc[Plan[A], lambda q: lambda r: Next(q, r), p]


def finite[A: Type](p: Plan[A]) -> Finite[A, p]:
    match p:
        case Done(_):
            return Below(lambda q: lambda h: absurd(h))
        case Ask(_, _, _, _, _, more):
            return Below(lambda q: lambda h: subst(
                lambda y: Finite[A, y], h.proof, finite(more(h.witness))
            ))


def progress[u: Level, A: Type](
    p: Plan[A], low: Fn[Nat, Term, Type[u]], tower: Tower[needed(p), low],
) -> Or[Exists[A, lambda x: Eq[complete(p), Just(x)]], Next(advance(p, low, tower), p)]:
    match p:
        case Done(x):
            return Inl(Pair(x, Refl()))
        case Ask(ctx, t, a, v, d, more):
            n = needed(p)
            return Inr(Pair(answer(n, low, tower, ctx, t, a, v, d, small_same(n)), Refl()))


def terminates(gs: Groups, s: State[gs], g: Group, d: Typed[s.ctx, g]) -> Finite[
    Limits[gs, s, g, d], limits(gs, s, g, d)
]:
    return finite(limits(gs, s, g, d))
