"""Compute by structural induction on a zero and a successor in the term model."""
from __future__ import annotations

from pcc.proof.prelude import Both, Cons, Eq, Inl, Nil, Pair, Refl, Tt, Unit
from pcc.proof.rules_extraction import Groups, replay
from pcc.proof.rules_field_model import (
    AtType, Children, DataAt, Goal, Layer, Legal, Model, Motive, Step, Tree, World, cases, children, constructed, constructor, demand, description,
    induction, realize,
)
from pcc.proof.rules_instance import Applied, First, Instance, Later, Newest, actual
from pcc.proof.rules_mutual import Build, Family, Group, Mutual
from pcc.proof.rules_normal import NeVar, NfNeutral
from pcc.proof.rules_positive import Again, Everywhere, Field, Plain, again_in, both_in, box, first, plain_in
from pcc.proof.rules_quick import from_just
from pcc.proof.rules_record import Terms
from pcc.proof.rules_reduction import Stay
from pcc.proof.rules_terms import App, Prod, Sort, Subst, Term, Var
from pcc.proof.rules_typing import Empty_, Here, More, OfProd, OfSort, OfVar, There
from pcc.proof.runtime import Fn, Nat, suc


def eliminate(gs: Groups, w: World[gs], Q: Motive[gs, w], step: Step[gs, w, Q], i: Goal, v: Tree[gs, w, i]) -> Q(i)(v):
    return induction(gs, w, Q, step, i, v)


def op(slot: Nat, index: Nat) -> Term:
    match index:
        case 0:
            return Var(1)
        case _:
            return Var(0)


G: Group = Mutual(Nil(), Cons(Family(Nil(), 0), Nil()), Cons(
    Build(0, Nil(), Var(0)), Cons(Build(0, Cons(Var(0), Nil()), Var(1)), Nil())
))
GS: Groups = Cons(G, Nil())
EXTRA: Terms = Cons(Var(0), Cons(Prod(Var(1), Var(2)), Nil()))


def world() -> World[GS]:
    return Model(from_just(replay(2, 1, GS), Refl()), EXTRA,
                 More(0, More(0, More(1, Empty_(), OfSort()), OfVar(Here(Refl()))),
                      OfProd(0, 0, OfVar(There(Sort(0), Here(Refl()), Refl())),
                             OfVar(There(Sort(0), There(Sort(0), Here(Refl()), Refl()), Refl())), Refl())),
                 lambda slot: lambda i: op(slot, i))


def base() -> Instance[GS, EXTRA, 0, 0]:
    return Applied(G, Nil(), 0, Newest(), Build(0, Nil(), Var(0)), First(), Family(Nil(), 0),
                   Refl(), Refl(), Nil(), Tt(), Nil(), Tt())


def step() -> Instance[GS, EXTRA, 0, 1]:
    return Applied(G, Nil(), 0, Newest(), Build(0, Cons(Var(0), Nil()), Var(1)), Later(First()), Family(Nil(), 0),
                   Refl(), Refl(), Nil(), Tt(), Cons(Var(1), Nil()), Both(OfVar(There(Var(1), Here(Refl()), Refl())), Tt()))


def zero_type() -> Legal[GS, world(), 0, 0, base()]:
    return OfVar(There(Var(1), Here(Refl()), Refl()))


def zero_tree() -> Tree[GS, world(), DataAt(0, Var(2), Var(1))]:
    return constructor(GS, world(), 0, 0, base(), zero_type(), plain_in(lambda j: Tree[GS, world(), j], Unit, Tt()))


def zero_field() -> Tree[GS, world(), AtType(Var(2), Var(1))]:
    return realize(GS, world(), Var(2), Var(1),
                   Both(constructed(GS, world(), 0, 0, base(), zero_type()), Pair(Var(2), Both(Stay(), NfNeutral(NeVar())))),
                   again_in(lambda j: Tree[GS, world(), j], DataAt(0, Var(2), Var(1)), zero_tree()))


def successor_arguments() -> Children[GS, world(), 0, 1, step()]:
    return both_in(lambda j: Tree[GS, world(), j], box(Again(AtType(Var(2), Var(1)))), box(Plain(Unit)),
                   again_in(lambda j: Tree[GS, world(), j], AtType(Var(2), Var(1)), zero_field()),
                   plain_in(lambda j: Tree[GS, world(), j], Unit, Tt()))


def one() -> Tree[GS, world(), DataAt(0, Var(2), App(Var(0), Var(1)))]:
    return constructor(GS, world(), 0, 1, step(), OfVar(Here(Refl())), successor_arguments())


def is_step() -> Eq[first(cases(GS, world(), 0, Var(2), App(Var(0), Var(1)), one())).index, 1]:
    return Refl()


def along(b: Field[Goal], s: box(b).S, ih: Fn[box(b).P(s), Nat]) -> Nat:
    match b:
        case Again(_):
            return ih(Tt())
        case _:
            return 0


def down(s: Subst, ts: Terms, xs: Terms, shape: box(children(s, ts, xs)).S, ih: Fn[box(children(s, ts, xs)).P(shape), Nat]) -> Nat:
    match ts, xs:
        case (Cons(_, _), Cons(_, _)):
            return suc(ih(Inl(Tt())))
        case _:
            return 0


def height(i: Goal, h: Layer[GS, world(), i], ih: Everywhere[
    Goal, lambda j: description(GS, world(), j), lambda j: lambda v: Nat, i, h
]) -> Nat:
    match i, h:
        case (DataAt(_, _, _), Pair(Pair(c, shape), _)):
            a = c.instance
            return down(lambda j: actual(EXTRA, a.offset, a.args, j), a.ctor.fields, a.values, shape, ih)
        case (AtType(_, x), Pair(Pair(d, shape), _)):
            return along(demand(GS, world(), first(d.right), x), shape, ih)


def depth_one() -> Eq[induction(
    GS, world(), lambda j: lambda v: Nat, lambda i: lambda h: lambda ih: height(i, h, ih),
    DataAt(0, Var(2), App(Var(0), Var(1))), one()
), 1]:
    return Refl()
