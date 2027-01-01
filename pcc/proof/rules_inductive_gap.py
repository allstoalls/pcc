"""Two normal one-field declarations indistinguishable by the record test.

Both mention the family. Only the first can be an inductive constructor.
The variable for D moves from slot zero to slot one under the product.
"""
from __future__ import annotations

from pcc.proof.prelude import Both, Cons, Empty, Eq, Just, Nil, Pair, Refl, Tt, sym, trans
from pcc.proof.rules_normal import NeVar, NfNeutral, NfProd, Normal
from pcc.proof.rules_record_occurrence import Record, occurrence, qualifies
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_reduction import Stay
from pcc.proof.rules_terms import Prod, Term, Var


def recursive(t: Term, nf: Normal[t], hit: Eq[occurrence(0, Just(t)), True], h: Record[
    1, 0, 1, Nil(), Cons(t, Nil())
]) -> Empty:
    match qualifies(1, 0, 1, Nil(), Cons(t, Nil()), Both(Pair(t, Both(Stay(), nf)), Tt()), h):
        case Both(_, Both(_, absent)):
            return contradiction(trans(sym(absent(0)(Refl())), hit))


def roll(h: Record[1, 0, 1, Nil(), Cons(Var(0), Nil())]) -> Empty:
    return recursive(Var(0), NfNeutral(NeVar()), Refl(), h)


def bad(h: Record[1, 0, 1, Nil(), Cons(Prod(Var(0), Var(1)), Nil())]) -> Empty:
    return recursive(Prod(Var(0), Var(1)), NfProd(NfNeutral(NeVar()), NfNeutral(NeVar())), Refl(), h)
