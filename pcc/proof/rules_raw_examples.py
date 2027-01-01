"""Closed reductions for the two formation misses and live primitive checks."""
from __future__ import annotations

from pcc.proof.prelude import Cons, Eq, Nil, Nothing, Refl
from pcc.proof.rules_budget_example import one, three, tower, two
from pcc.proof.rules_consistent import holds_nothing
from pcc.proof.rules_machine_certificate import certify
from pcc.proof.rules_machine_quote import Literal
from pcc.proof.rules_mutual import Build, Family, Group, Mutual, Typed, prepare
from pcc.proof.rules_normal import Tower, ground, taller
from pcc.proof.rules_raw_formation import Finished, Search, advance, formation
from pcc.proof.rules_record_decide import yes
from pcc.proof.rules_terms import App, Lam, Num, Rec, Sort, Succ, Term, Var, Zero
from pcc.proof.rules_typing import Empty_
from pcc.proof.runtime import Bool, Type


def single(t: Term) -> Group:
    return Mutual(Nil(), Cons(Family(Nil(), 0), Nil()), Cons(Build(0, Nil(), t), Nil()))


BETA: Group = single(App(Lam(Sort(0), Var(0)), Var(0)))
ITERATED: Group = single(Rec(Lam(Num(), Sort(0)), Var(0), Lam(Num(), Lam(Sort(0), Var(0))), Succ(Succ(Zero()))))


def bounded_beta() -> Eq[prepare(0, Nil(), Empty_(), BETA), Nothing()]:
    return Refl()


def bounded_iteration() -> Eq[prepare(3, Nil(), Empty_(), ITERATED), Nothing()]:
    return Refl()


def accepts[P: Type](p: Search[P]) -> Bool:
    match p:
        case Finished(d):
            return yes(d)
        case _:
            return False


def beta() -> Search[Typed[Nil(), BETA]]:
    return advance(advance(formation(Nil(), Empty_(), BETA), lambda i: lambda t: three(i, t), tower()),
                   lambda i: lambda t: three(i, t), tower())


def recovered_beta() -> Eq[accepts(beta()), True]:
    return Refl()


def iteration() -> Search[Typed[Nil(), ITERATED]]:
    return advance(advance(formation(Nil(), Empty_(), ITERATED), lambda i: lambda t: three(i, t), tower()),
                   lambda i: lambda t: three(i, t), tower())


def recovered_iteration() -> Eq[accepts(iteration()), True]:
    return Refl()


def small() -> Tower[2, lambda i: lambda t: two(i, t)]:
    return taller(1, lambda i: lambda t: one(i, t), taller(0, lambda i: lambda t: holds_nothing(i, t), ground()))


def compact_zero() -> Eq[yes(certify(Nil(), Empty_(), 0, Zero(), Literal(0), lambda i: lambda t: two(i, t), small())), True]:
    return Refl()


def changed_zero() -> Eq[yes(certify(Nil(), Empty_(), 0, Zero(), Literal(1), lambda i: lambda t: two(i, t), small())), False]:
    return Refl()
