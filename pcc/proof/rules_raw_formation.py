"""A terminating decision of mutual formation from raw syntax.

Every leaf contains evidence for Typed or its negation. A request
receives a decidable typing reply at the syntax-derived tower height.
No continuation can produce an inconclusive leaf.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import (
    And, Both, Cons, Dec, Empty, Eq, Exists, Inl, Inr, Just, Maybe, Nil, No, Nothing, Or, Pair,
    Refl, Tt, Yes, absurd, subst,
)
from pcc.proof.rules_check import Universe
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_mutual import (
    Checked, Constructor, Constructors, Group, Header, Headers, Indices, Mutual, One, Result, Results,
    ReturnsTo, Typed, TypedGroup, at, context, kind, parameters, signature,
)
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_raw_query import IllTyped, Inferred, Reply, at_level, query, universe
from pcc.proof.rules_raw_result import classify, contradiction
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_declaration import FieldsAt
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import append
from pcc.proof.rules_record_specialize import outer_valid
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typing import More, Valid
from pcc.proof.runtime import Data, Fn, Level, Nat, Type
from pcc.proof.terminate import Acc, Below


class Search[P: Type](Data):
    pass


@dataclass(frozen=True)
class Finished[P: Type](Search[P]):
    decision: Dec[P]


@dataclass(frozen=True)
class Request[P: Type](Search[P]):
    ctx: Terms
    valid: Valid[ctx]
    term: Term
    more: Fn[Reply[ctx, term], Search[P]]


def require[A: Type, B: Type](p: Search[A], necessary: Fn[B, A], more: Fn[A, Search[B]]) -> Search[B]:
    """A premise can be used only with its projection from the final goal."""
    match p:
        case Finished(Yes(a)):
            return more(a)
        case Finished(No(no)):
            return Finished(No(lambda b: no(necessary(b))))
        case Request(ctx, v, t, rest):
            return Request(ctx, v, t, lambda r: require(rest(r), necessary, more))


def together[A: Type, B: Type](p: Search[A], q: Fn[A, Search[B]]) -> Search[And[A, B]]:
    return require(p, lambda x: x.left, lambda a: require(q(a), lambda x: x.right, lambda b: Finished(Yes(Both(a, b)))))


def Next[P: Type](q: Search[P], p: Search[P]) -> Type:
    match p:
        case Finished(_):
            return Empty
        case Request(ctx, _, t, more):
            return Exists[Reply[ctx, t], lambda r: Eq[more(r), q]]


type Finite[P: Type, p: Search[P]] = Acc[Search[P], lambda q: lambda r: Next(q, r), p]


def finite[P: Type](p: Search[P]) -> Finite[P, p]:
    match p:
        case Finished(_):
            return Below(lambda q: lambda h: absurd(h))
        case Request(_, _, _, more):
            return Below(lambda q: lambda h: subst(
                lambda y: Finite[P, y], h.proof, finite(more(h.witness))
            ))


def needed[P: Type](p: Search[P]) -> Nat:
    match p:
        case Finished(_):
            return 0
        case Request(_, v, t, _):
            return bound(v, t)


def advance[u: Level, P: Type](
    p: Search[P], low: Fn[Nat, Term, Type[u]], tower: Tower[needed(p), low],
) -> Search[P]:
    match p:
        case Finished(d):
            return Finished(d)
        case Request(ctx, v, t, more):
            return more(query(ctx, v, t, low, tower))


def progress[u: Level, P: Type](
    p: Search[P], low: Fn[Nat, Term, Type[u]], tower: Tower[needed(p), low],
) -> Or[Exists[Dec[P], lambda d: Eq[p, Finished(d)]], Next(advance(p, low, tower), p)]:
    match p:
        case Finished(d):
            return Inl(Pair(d, Refl()))
        case Request(ctx, v, t, more):
            return Inr(Pair(query(ctx, v, t, low, tower), Refl()))


def last(ctx: Terms, a: Term, e: Valid[Cons(a, ctx)]) -> Universe[ctx, a]:
    match e:
        case More(i, _, d):
            return Pair(i, d)


def before(ctx: Terms, a: Term, e: Valid[Cons(a, ctx)]) -> Valid[ctx]:
    match e:
        case More(_, v, _):
            return v


def extend(ctx: Terms, v: Valid[ctx], a: Term) -> Search[Valid[Cons(a, ctx)]]:
    return Request(ctx, v, a, lambda r: require(
        Finished(universe(ctx, v, a, r)), lambda e: last(ctx, a, e),
        lambda u: Finished(Yes(More(u.witness, v, u.proof))),
    ))


def telescope(ctx: Terms, v: Valid[ctx], ts: Terms) -> Search[Valid[scope(ctx, ts)]]:
    match ts:
        case Nil():
            return Finished(Yes(v))
        case Cons(a, rest):
            return require(extend(ctx, v, a), lambda e: outer_valid(Cons(a, ctx), rest, e),
                           lambda w: telescope(Cons(a, ctx), w, rest))


def names(ctx: Terms, v: Valid[ctx], ps: Terms, hs: Headers) -> Search[Valid[signature(ctx, ps, hs)]]:
    match hs:
        case Nil():
            return Finished(Yes(v))
        case Cons(h, rest):
            return require(names(ctx, v, ps, rest), lambda e: before(signature(ctx, ps, rest), kind(ps, h, rest), e),
                           lambda w: extend(signature(ctx, ps, rest), w, kind(ps, h, rest)))


def fields(ctx: Terms, v: Valid[ctx], ts: Terms, i: Nat) -> Search[FieldsAt(ctx, ts, i)]:
    match ts:
        case Nil():
            return Finished(Yes(Tt()))
        case Cons(a, rest):
            return Request(ctx, v, a, lambda r: together(
                Finished(at_level(ctx, a, i, r)),
                lambda d: fields(Cons(a, ctx), More(i, v, d), rest, i),
            ))


def indices(ctx: Terms, v: Valid[ctx], hs: Headers) -> Search[Indices(ctx, hs)]:
    match hs:
        case Nil():
            return Finished(Yes(Tt()))
        case Cons(h, rest):
            return together(fields(ctx, v, h.indices, h.level), lambda _: indices(ctx, v, rest))


def transform[A: Type, B: Type](p: Search[A], unpack: Fn[B, A], pack: Fn[A, B]) -> Search[B]:
    return require(p, unpack, lambda a: Finished(Yes(pack(a))))


def last_domain(ctx: Terms, p: Nat, c: Constructor, h: Header, r: Reply[ctx, c.result]) -> Search[
    And[FieldsAt(ctx, Cons(c.result, Nil()), h.level), Result[p, c, h]]
]:
    match r:
        case IllTyped(none):
            return Finished(No(lambda x: none(Sort(h.level))(x.left.left)))
        case Inferred(_, _, _, k, _):
            return together(
                together(Finished(at_level(ctx, c.result, h.level, r)), lambda _: Finished(Yes(Tt()))),
                lambda _: Finished(classify(p, c, h, k)),
            )


def constructor(ctx: Terms, v: Valid[ctx], p: Nat, c: Constructor, h: Header, ts: Terms) -> Search[
    And[FieldsAt(ctx, append(ts, Cons(c.result, Nil())), h.level), Result[p, c, h]]
]:
    match ts:
        case Nil():
            return Request(ctx, v, c.result, lambda r: last_domain(ctx, p, c, h, r))
        case Cons(a, rest):
            return Request(ctx, v, a, lambda r: transform(
                together(Finished(at_level(ctx, a, h.level, r)), lambda d:
                         constructor(Cons(a, ctx), More(h.level, v, d), p, c, h, rest)),
                lambda x: Both(x.left.left, Both(x.left.right, x.right)),
                lambda x: Both(Both(x.left, x.right.left), x.right.right),
            ))


def one(ctx: Terms, v: Valid[ctx], p: Nat, c: Constructor, h: Maybe[Header]) -> Search[
    And[One(ctx, c, h), ReturnsTo(p, c, h)]
]:
    match h:
        case Nothing():
            return Finished(No(lambda x: x.left))
        case Just(family):
            return constructor(ctx, v, p, c, family, c.fields)


def constructors(ctx: Terms, v: Valid[ctx], p: Nat, hs: Headers, cs: Constructors) -> Search[
    And[Checked(ctx, hs, cs), Results(p, hs, cs)]
]:
    match cs:
        case Nil():
            return Finished(Yes(Both(Tt(), Tt())))
        case Cons(c, more):
            return transform(
                together(one(ctx, v, p, c, at(hs, c.owner)), lambda _: constructors(ctx, v, p, hs, more)),
                lambda x: Both(Both(x.left.left, x.right.left), Both(x.left.right, x.right.right)),
                lambda x: Both(Both(x.left.left, x.right.left), Both(x.left.right, x.right.right)),
            )


def formation(ctx: Terms, v: Valid[ctx], g: Group) -> Search[Typed[ctx, g]]:
    match g:
        case Mutual(_, Nil(), _):
            return Finished(No(lambda d: contradiction(d.left.nonempty)))
        case Mutual(ps, Cons(h, rest), cs):
            hs = Cons(h, rest)
            sig = signature(ctx, ps, hs)
            return require(telescope(ctx, v, ps), lambda d: d.left.params, lambda dp: require(
                indices(scope(ctx, ps), dp, hs), lambda d: d.left.indices, lambda di: require(
                    names(ctx, v, ps, hs), lambda d: d.left.names, lambda dn: require(
                        telescope(sig, dn, parameters(ps, hs)), lambda d: d.left.binders, lambda db: transform(
                            constructors(context(ctx, ps, hs), db, width(ps), hs, cs),
                            lambda d: Both(d.left.constructors, d.right),
                            lambda ds: Both(TypedGroup(Refl(), dp, di, dn, db, ds.left), ds.right),
                        )
                    )
                )
            ))


def terminates(ctx: Terms, v: Valid[ctx], g: Group) -> Finite[Typed[ctx, g], formation(ctx, v, g)]:
    return finite(formation(ctx, v, g))
