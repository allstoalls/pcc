"""The smallest record rebuild, with only ordinary functions in its place.

In declaration order the context has R, get : R -> Num, box : Num -> R
and r : R. No equations between get and box follow from those types.
"""
from __future__ import annotations
from pcc.proof.prelude import Cons, Empty, List, Nil, Refl
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_normal import NeApp, NeVar, NfNeutral
from pcc.proof.rules_quick import in_a_universe, sound
from pcc.proof.rules_short_normal import one_short
from pcc.proof.rules_terms import App, Num, Prod, Sort, Term, Var
from pcc.proof.rules_typing import Empty_, More, OfSort, Typed, Valid
from pcc.proof.runtime import impossible


BASE: List[Term] = Cons(Sort(0), Nil())
GET: Term = Prod(Var(0), Num())
WITH_GET: List[Term] = Cons(GET, BASE)
BOX: Term = Prod(Num(), Var(2))
SIGNATURE: List[Term] = Cons(BOX, WITH_GET)
CONTEXT: List[Term] = Cons(Var(2), SIGNATURE)
REBUILT: Term = App(Var(1), App(Var(2), Var(0)))


def valid() -> Valid[CONTEXT]:
    r = More(1, Empty_(), OfSort())
    get = More(0, r, in_a_universe(0, BASE, GET, 0, r, Refl()))
    box = More(0, get, in_a_universe(0, WITH_GET, BOX, 0, get, Refl()))
    return More(0, box, in_a_universe(0, SIGNATURE, Var(2), 0, box, Refl()))


def subject() -> Typed[CONTEXT, Var(0), Var(3)]:
    return sound(0, CONTEXT, Var(0), Var(3), valid(), Refl())


def built() -> Typed[CONTEXT, REBUILT, Var(3)]:
    return sound(0, CONTEXT, REBUILT, Var(3), valid(), Refl())


def unrelated(e: Ext[Var(0), REBUILT]) -> Empty:
    different = one_short(
        Var(0), REBUILT, NfNeutral(NeVar()),
        NfNeutral(NeApp(NeVar(), NfNeutral(NeApp(NeVar(), NfNeutral(NeVar()))))), e,
    )
    return impossible(different)
