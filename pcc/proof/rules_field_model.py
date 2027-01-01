"""A term model for all members of an accepted signature at once.

An index records a type and a term realizing it. A constructor is
interpreted at its full dependent type in an extension of the signature.
Recursive evidence never occurs in that extension. It occurs only in
the positive positions of the construction tree. This lets subsequent
field types depend on the realized value of a previous field.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import (
    And, Cons, Empty, Eq, Exists, Just, Maybe, Nil, Nothing, Pair, Refl, Unit, monus, sym,
)
from pcc.proof.rules_consistent import give, give_body
from pcc.proof.rules_erasure import Ext, erase
from pcc.proof.rules_extensional import same
from pcc.proof.rules_extraction import Groups, State
from pcc.proof.rules_instance import Instance, actual, names, result
from pcc.proof.rules_mutual import parameters
from pcc.proof.rules_normal import Halts
from pcc.proof.rules_positive import (
    Again, Contents, Declared, Everywhere, Field, Holds, Plain, Then, Under, With, box, first,
    induct, make, make_take, second, take, take_make, then_in, then_out,
)
from pcc.proof.rules_record import Supplied, Terms, bind, scope
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_open import outside
from pcc.proof.rules_terms import App, Prod, Subst, Term, Var, exts, put_in, subst
from pcc.proof.rules_typing import OfApp, Typed, Valid
from pcc.proof.runtime import Data, Fn, Nat, Pi, Type, impossible


def arrows(ts: Terms, result: Term) -> Term:
    match ts:
        case Nil():
            return result
        case Cons(t, more):
            return Prod(t, arrows(more, result))


def applied(
    ctx: Terms, s: Subst, ts: Terms, xs: Terms, t: Term, op: Term,
    d: Typed[ctx, op, subst(s, arrows(ts, t))], ds: Supplied(ctx, s, ts, xs),
) -> Typed[ctx, apply(op, xs), subst(lambda i: bind(s, xs, i), t)]:
    match ts, xs:
        case (Nil(), Nil()):
            return d
        case (Cons(a, more), Cons(x, rest)):
            b = arrows(more, t)
            return applied(ctx, lambda i: give(s, x, i), more, rest, t, App(op, x), OfApp(
                subst(s, a), subst(lambda i: exts(s, i), b), d, ds.left, sym(give_body(s, x, b))
            ), ds.right)
        case _:
            return impossible(ds)


class World[gs: Groups](Data):
    pass


@dataclass(frozen=True)
class Model[gs: Groups](World[gs]):
    state: State[gs]
    extra: Terms
    valid: Valid[scope(names(gs), extra)]
    symbol: Fn[Nat, Nat, Term]


def ctx(gs: Groups, w: World[gs]) -> Terms:
    return scope(names(gs), w.extra)


def signature(gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i]) -> Term:
    return subst(lambda j: Var(outside(w.extra, j + a.offset)), arrows(
        parameters(a.group.params, a.group.headers), arrows(a.ctor.fields, a.ctor.result)
    ))


def code(gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i]) -> Term:
    return apply(apply(w.symbol(slot)(i), a.args), a.values)


type Legal[gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i]] = Typed[
    ctx(gs, w), w.symbol(slot)(i), signature(gs, w, slot, i, a)
]


def constructed(
    gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i], d: Legal[gs, w, slot, i, a],
) -> Typed[ctx(gs, w), code(gs, w, slot, i, a), result(gs, w.extra, slot, i, a)]:
    ps = parameters(a.group.params, a.group.headers)
    op = w.symbol(slot)(i)
    fn = applied(ctx(gs, w), lambda j: Var(outside(w.extra, j + a.offset)), ps, a.args,
                 arrows(a.ctor.fields, a.ctor.result), op, d, a.params)
    return applied(ctx(gs, w), lambda j: actual(w.extra, a.offset, a.args, j), a.ctor.fields, a.values,
                   a.ctor.result, apply(op, a.args), fn, a.fields)


class Goal(Data):
    pass


@dataclass(frozen=True)
class DataAt(Goal):
    slot: Nat
    type_: Term
    value: Term


@dataclass(frozen=True)
class AtType(Goal):
    type_: Term
    value: Term


class Case[gs: Groups, w: World[gs], slot: Nat, t: Term, x: Term](Data):
    pass


@dataclass(frozen=True)
class Branch[gs: Groups, w: World[gs], slot: Nat, t: Term, x: Term](Case[gs, w, slot, t, x]):
    index: Nat
    instance: Instance[gs, w.extra, slot, index]
    legal: Legal[gs, w, slot, index, instance]
    at_type: Ext[result(gs, w.extra, slot, index, instance), t]
    at_value: Ext[code(gs, w, slot, index, instance), x]


def children(s: Subst, ts: Terms, xs: Terms) -> Field[Goal]:
    match ts, xs:
        case (Nil(), Nil()):
            return Plain(Unit)
        case (Cons(t, more), Cons(x, rest)):
            return With(Again(AtType(subst(s, t), x)), children(lambda i: give(s, x, i), more, rest))
        case _:
            return Plain(Empty)


def positions(gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i]) -> Field[Goal]:
    return children(lambda j: actual(w.extra, a.offset, a.args, j), a.ctor.fields, a.values)


def named(gs: Groups, extra: Terms, k: Term) -> Maybe[Nat]:
    match k:
        case App(f, _):
            return named(gs, extra, f)
        case Var(i):
            n = width(extra)
            match n <= i and i < n + width(names(gs)):
                case True:
                    return Just(monus(i, n))
                case False:
                    return Nothing()
        case _:
            return Nothing()


type Argument[ctx: Terms, a: Term] = Exists[Term, lambda x: Typed[ctx, x, a]]


def demand(gs: Groups, w: World[gs], k: Term, x: Term) -> Field[Goal]:
    """The specialized type determines whether to visit an earlier family."""
    match k:
        case Prod(a, b):
            return Under(Argument[ctx(gs, w), a], lambda arg: Again(AtType(put_in(b, first(arg)), App(x, first(arg)))))
        case _:
            match named(gs, w.extra, k):
                case Just(j):
                    return Again(DataAt(j, k, x))
                case Nothing():
                    return Plain(Unit)


type Realized[gs: Groups, w: World[gs], t: Term, x: Term] = And[Typed[ctx(gs, w), x, t], Halts[t]]


def description(gs: Groups, w: World[gs], goal: Goal) -> Field[Goal]:
    match goal:
        case DataAt(slot, t, x):
            return Then(Case[gs, w, slot, t, x], lambda c: positions(gs, w, slot, c.index, c.instance))
        case AtType(t, x):
            return Then(Realized[gs, w, t, x], lambda h: demand(gs, w, first(h.right), x))


type Tree[gs: Groups, w: World[gs], i: Goal] = Declared[Goal, lambda j: description(gs, w, j), i]
type Layer[gs: Groups, w: World[gs], i: Goal] = Contents[
    Goal, lambda j: description(gs, w, j), lambda j: Tree[gs, w, j], i
]
type Children[gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i]] = Holds[
    Goal, box(positions(gs, w, slot, i, a)), lambda j: Tree[gs, w, j]
]


def constructor(
    gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i],
    legal: Legal[gs, w, slot, i, a], kids: Children[gs, w, slot, i, a],
) -> Tree[gs, w, DataAt(slot, result(gs, w.extra, slot, i, a), code(gs, w, slot, i, a))]:
    t = result(gs, w.extra, slot, i, a)
    x = code(gs, w, slot, i, a)
    return make(lambda j: description(gs, w, j), DataAt(slot, t, x), then_in(
        lambda j: Tree[gs, w, j], Case[gs, w, slot, t, x],
        lambda b: box(positions(gs, w, slot, b.index, b.instance)),
        Branch(i, a, legal, same(erase(t)), same(erase(x))), kids,
    ))


def cases(gs: Groups, w: World[gs], slot: Nat, t: Term, x: Term, v: Tree[gs, w, DataAt(slot, t, x)]) -> Exists[
    Case[gs, w, slot, t, x], lambda c: Children[gs, w, slot, c.index, c.instance]
]:
    return then_out(lambda j: Tree[gs, w, j], Case[gs, w, slot, t, x],
                    lambda b: box(positions(gs, w, slot, b.index, b.instance)),
                    take(lambda j: description(gs, w, j), DataAt(slot, t, x), v))


def tag(
    gs: Groups, w: World[gs], slot: Nat, i: Nat, a: Instance[gs, w.extra, slot, i],
    legal: Legal[gs, w, slot, i, a], kids: Children[gs, w, slot, i, a],
) -> Eq[first(cases(gs, w, slot, result(gs, w.extra, slot, i, a), code(gs, w, slot, i, a),
                     constructor(gs, w, slot, i, a, legal, kids))).index, i]:
    return Refl()


def compute(gs: Groups, w: World[gs], i: Goal, layer: Layer[gs, w, i]) -> Eq[
    take(lambda j: description(gs, w, j), i, make(lambda j: description(gs, w, j), i, layer)), layer
]:
    return take_make(lambda j: description(gs, w, j), i, layer)


def reconstruct(gs: Groups, w: World[gs], i: Goal, v: Tree[gs, w, i]) -> Eq[
    make(lambda j: description(gs, w, j), i, take(lambda j: description(gs, w, j), i, v)), v
]:
    return make_take(lambda j: description(gs, w, j), i, v)


type Motive[gs: Groups, w: World[gs]] = Pi[Goal, lambda i: Fn[Tree[gs, w, i], Type]]
type Step[gs: Groups, w: World[gs], Q: Motive[gs, w]] = Pi[Goal, lambda i: Pi[Layer[gs, w, i], lambda h: Fn[
    Everywhere[Goal, lambda j: description(gs, w, j), Q, i, h], Q(i)(make(lambda j: description(gs, w, j), i, h))
]]]


def induction(
    gs: Groups, w: World[gs], Q: Motive[gs, w], step: Step[gs, w, Q], i: Goal, v: Tree[gs, w, i],
) -> Q(i)(v):
    return induct(lambda j: description(gs, w, j), Q, step, i, v)


def induction_step(
    gs: Groups, w: World[gs], Q: Motive[gs, w], step: Step[gs, w, Q], i: Goal, h: Layer[gs, w, i],
) -> Eq[
    induction(gs, w, Q, step, i, make(lambda j: description(gs, w, j), i, h)),
    step(i)(h)(lambda p: induction(gs, w, Q, step, box(description(gs, w, i)).to(first(h))(p), second(h)(p))),
]:
    match h:
        case Pair(_, _):
            return Refl()


def realize(
    gs: Groups, w: World[gs], t: Term, x: Term, h: Realized[gs, w, t, x],
    ds: Holds[Goal, box(demand(gs, w, first(h.right), x)), lambda j: Tree[gs, w, j]],
) -> Tree[gs, w, AtType(t, x)]:
    return make(lambda j: description(gs, w, j), AtType(t, x), then_in(
        lambda j: Tree[gs, w, j], Realized[gs, w, t, x],
        lambda d: box(demand(gs, w, first(d.right), x)), h, ds,
    ))


def application(
    gs: Groups, w: World[gs], a: Term, b: Term, op: Term, fn: Typed[ctx(gs, w), op, Prod(a, b)], x: Argument[ctx(gs, w), a],
) -> Typed[ctx(gs, w), App(op, first(x)), put_in(b, first(x))]:
    return OfApp(a, b, fn, second(x), Refl())
