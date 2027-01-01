"""Why checking an instance cannot establish record eligibility.

With one abstract type R, an identity reader has the requested field
type R. There is no information here about whether the field mentions
the family being declared. A constructor R -> R is strictly positive
but recursive, so its declaration cannot justify record eta.
"""
from __future__ import annotations
from pcc.proof.prelude import Cons, Eq, Nil, Nothing, Refl
from pcc.proof.rules_quick import is_just
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_check import declaration
from pcc.proof.rules_terms import Sort, Term, Var
from pcc.proof.rules_typing import Empty_, More, OfSort, Valid
from pcc.proof.runtime import Nat


BASE: Terms = Cons(Sort(0), Nil())
ONE: Terms = Cons(Var(0), Nil())


def valid() -> Valid[BASE]:
    return More(1, Empty_(), OfSort())


def view_checks() -> Eq[is_just(declaration(0, BASE, valid(), Var(0), ONE, ONE)), True]:
    return Refl()


def empty_view(fuel: Nat, ctx: Terms, h: Valid[ctx], a: Term, readers: Terms) -> Eq[
    declaration(fuel, ctx, h, a, Nil(), readers), Nothing()
]:
    return Refl()
