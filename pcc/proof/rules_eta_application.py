"""The function-index regression, including validity of the whole context.

B : Sort 0, Q : (B -> B) -> Sort 0, f : B -> B, q : Q (lambda x: f x),
g : Q f -> B. All inputs are already normal, so no development is needed.
"""
from __future__ import annotations
from pcc.proof.prelude import Cons, Eq, Just, List, Nil, Nothing, Refl, trans
from pcc.proof.rules_check import infer
from pcc.proof.rules_quick import declines, erased, in_a_universe, kind, sound
from pcc.proof.rules_terms import App, Lam, Prod, Sort, Term, Var
from pcc.proof.rules_typing import Empty_, More, OfSort, Typed, Valid


BASE: List[Term] = Cons(Sort(0), Nil())
FAMILY: Term = Prod(Prod(Var(0), Var(1)), Sort(0))
WITH_Q: List[Term] = Cons(FAMILY, BASE)
FUNCTION: Term = Prod(Var(1), Var(2))
WITH_F: List[Term] = Cons(FUNCTION, WITH_Q)
EXPANDED: Term = App(Var(1), Lam(Var(2), App(Var(1), Var(0))))
IDENTITY: Term = App(Var(1), Lam(Var(2), Var(0)))
CONSUMER: Term = Prod(App(Var(2), Var(1)), Var(4))
CONTEXT: List[Term] = Cons(CONSUMER, Cons(EXPANDED, WITH_F))
CONTROL: List[Term] = Cons(CONSUMER, Cons(IDENTITY, WITH_F))
TERM: Term = App(Var(0), Var(1))


def with_f() -> Valid[WITH_F]:
    base = More(1, Empty_(), OfSort())
    family = More(1, base, in_a_universe(0, BASE, FAMILY, 1, base, Refl()))
    return More(0, family, in_a_universe(0, WITH_Q, FUNCTION, 0, family, Refl()))


def context() -> Valid[CONTEXT]:
    q = More(0, with_f(), in_a_universe(0, WITH_F, EXPANDED, 0, with_f(), Refl()))
    return More(0, q, in_a_universe(0, Cons(EXPANDED, WITH_F), CONSUMER, 0, q, Refl()))


def control() -> Valid[CONTROL]:
    q = More(0, with_f(), in_a_universe(0, WITH_F, IDENTITY, 0, with_f(), Refl()))
    return More(0, q, in_a_universe(0, Cons(IDENTITY, WITH_F), CONSUMER, 0, q, Refl()))


def application() -> Typed[CONTEXT, TERM, Var(4)]:
    return sound(0, CONTEXT, TERM, Var(4), context(), Refl())


def inferred() -> Eq[kind(infer(0, CONTEXT, TERM, context())), Just(Var(4))]:
    return trans(erased(0, CONTEXT, TERM, context()), Refl())


def different_index() -> Eq[kind(infer(0, CONTROL, TERM, control())), Nothing()]:
    return declines(0, CONTROL, TERM, control(), Refl())
