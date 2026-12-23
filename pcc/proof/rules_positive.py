"""Why a data type may be declared when it occurs only strictly positively.

The kernel lets a family occur in the arguments of its own constructors as a
result, under functions, and inside other families that treat it the same way.
``Field`` lists these ways. Every declaration made of them is an instance of the
single family ``Made``, so accepting it adds nothing that ``Made`` does not have.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Empty, Eq, Exists, Inl, Inr, Or, Pair, Refl, Tt, Unit, absurd
from pcc.proof.runtime import Data, Fn, Level, Pi, Type


# -- the ways a family may occur ---------------------------------------------


class Field[u: Level, I: Type[u]](Data):
    """The type of a field, where ``I`` numbers the families being declared."""


@dataclass(frozen=True)
class Plain[u: Level, I: Type[u]](Field[I]):
    """A type that mentions none of them."""

    A: Type[u]


@dataclass(frozen=True)
class Again[u: Level, I: Type[u]](Field[I]):
    """One of them."""

    i: I


@dataclass(frozen=True)
class Under[u: Level, I: Type[u]](Field[I]):
    """A function into a field; its domain mentions none of them."""

    A: Type[u]
    to: Fn[A, Field[I]]


@dataclass(frozen=True)
class Then[u: Level, I: Type[u]](Field[I]):
    """A value and a field that depends on it, as in the list of a constructor."""

    A: Type[u]
    rest: Fn[A, Field[I]]


@dataclass(frozen=True)
class With[u: Level, I: Type[u]](Field[I]):
    """Two fields."""

    one: Field[I]
    two: Field[I]


@dataclass(frozen=True)
class Nested[u: Level, I: Type[u]](Field[I]):
    """Another family, numbered by ``J``, that has them as parameters."""

    J: Type[u]
    body: Fn[J, Field[Or[I, J]]]
    j: J


# -- a field is a shape with places for members ------------------------------


class Box[u: Level, I: Type[u]](Data):
    """What is there besides the members, the places for them, and whose member goes where."""


@dataclass(frozen=True)
class IsBox[u: Level, I: Type[u]](Box[I]):
    S: Type[u]
    P: Fn[S, Type[u]]
    to: Pi[S, lambda s: Fn[P(s), I]]


type Holds[u: Level, I: Type[u], b: Box[I], X: Fn[I, Type[u]]] = Exists[b.S, lambda s: Pi[b.P(s), lambda p: X(b.to(s)(p))]]
type Family[u: Level, I: Type[u]] = Fn[I, Type[u]]


def first[u: Level, A: Type[u], B: Fn[A, Type[u]]](x: Exists[A, B]) -> A:
    match x:
        case Pair(a, _):
            return a


def second[u: Level, A: Type[u], B: Fn[A, Type[u]]](x: Exists[A, B]) -> B(first(x)):
    match x:
        case Pair(_, b):
            return b


def plain[u: Level, I: Type[u]](A: Type[u]) -> Box[I]:
    return IsBox(A, lambda a: Empty, lambda a: lambda e: absurd(e))


def again[u: Level, I: Type[u]](i: I) -> Box[I]:
    return IsBox(Unit, lambda s: Unit, lambda s: lambda p: i)


def under[u: Level, I: Type[u]](A: Type[u], b: Fn[A, Box[I]]) -> Box[I]:
    return IsBox(
        Pi[A, lambda a: b(a).S], lambda s: Exists[A, lambda a: b(a).P(s(a))], lambda s: lambda p: b(first(p)).to(s(first(p)))(second(p))
    )


def then[u: Level, I: Type[u]](A: Type[u], b: Fn[A, Box[I]]) -> Box[I]:
    return IsBox(
        Exists[A, lambda a: b(a).S], lambda s: b(first(s)).P(second(s)), lambda s: lambda p: b(first(s)).to(second(s))(p)
    )


def one_or_two[u: Level, A: Type[u], B: Type[u], C: Type[u]](x: Or[A, B], f: Fn[A, C], g: Fn[B, C]) -> C:
    match x:
        case Inl(a):
            return f(a)
        case Inr(b):
            return g(b)


def both[u: Level, I: Type[u]](b: Box[I], c: Box[I]) -> Box[I]:
    return IsBox(
        Exists[b.S, lambda _: c.S], lambda s: Or[b.P(first(s)), c.P(second(s))],
        lambda s: lambda p: one_or_two(p, b.to(first(s)), c.to(second(s))),
    )


class Bones[u: Level, I: Type[u], J: Type[u], body: Fn[J, Box[Or[I, J]]], j: J](Data):
    """A member of a nested family without the outer members in it."""


@dataclass(frozen=True)
class Bone[u: Level, I: Type[u], J: Type[u], body: Fn[J, Box[Or[I, J]]], j: J](Bones[I, J, body, j]):
    s: body(j).S
    inner: Pi[body(j).P(s), lambda p: Pi[J, lambda k: Fn[Eq[body(j).to(s)(p), Inr(k)], Bones[I, J, body, k]]]]


def Spot[u: Level, I: Type[u], J: Type[u], body: Fn[J, Box[Or[I, J]]]](j: J, t: Bones[I, J, body, j]) -> Type[u]:
    """A place for an outer member, at any depth."""
    match t:
        case Bone(s, inner):
            return Exists[body(j).P(s), lambda p: Or[
                Exists[I, lambda i: Eq[body(j).to(s)(p), Inl(i)]],
                Exists[J, lambda k: Exists[Eq[body(j).to(s)(p), Inr(k)], lambda e: Spot(k, inner(p)(k)(e))]],
            ]]


def outer[u: Level, I: Type[u], J: Type[u], body: Fn[J, Box[Or[I, J]]]](j: J, t: Bones[I, J, body, j], p: Spot(j, t)) -> I:
    match t, p:
        case (Bone(_, _), Pair(_, Inl(Pair(i, _)))):
            return i
        case (Bone(_, inner), Pair(q, Inr(Pair(k, Pair(e, deeper))))):
            return outer(k, inner(q)(k)(e), deeper)


def nested[u: Level, I: Type[u]](J: Type[u], body: Fn[J, Box[Or[I, J]]], j: J) -> Box[I]:
    return IsBox(Bones[I, J, body, j], lambda t: Spot(j, t), lambda t: lambda p: outer(j, t, p))


def box[u: Level, I: Type[u]](f: Field[I]) -> Box[I]:
    match f:
        case Plain(A):
            return plain(A)
        case Again(i):
            return again(i)
        case Under(A, to):
            return under(A, lambda a: box(to(a)))
        case Then(A, rest):
            return then(A, lambda a: box(rest(a)))
        case With(one, two):
            return both(box(one), box(two))
        case Nested(J, body, j):
            return nested(J, lambda k: box(body(k)), j)


# -- a box holds just what its field says ------------------------------------


def plain_in[u: Level, I: Type[u]](X: Family[I], A: Type[u], a: A) -> Holds[I, plain(A), X]:
    return Pair(a, lambda p: absurd(p))


def plain_out[u: Level, I: Type[u]](X: Family[I], A: Type[u], h: Holds[I, plain(A), X]) -> A:
    return first(h)


def again_in[u: Level, I: Type[u]](X: Family[I], i: I, x: X(i)) -> Holds[I, again(i), X]:
    return Pair(Tt(), lambda p: x)


def again_out[u: Level, I: Type[u]](X: Family[I], i: I, h: Holds[I, again(i), X]) -> X(i):
    return second(h)(Tt())


def under_in[u: Level, I: Type[u]](X: Family[I], A: Type[u], b: Fn[A, Box[I]], f: Pi[A, lambda a: Holds[I, b(a), X]]) -> Holds[I, under(A, b), X]:
    return Pair(lambda a: first(f(a)), lambda p: second(f(first(p)))(second(p)))


def under_out[u: Level, I: Type[u]](X: Family[I], A: Type[u], b: Fn[A, Box[I]], h: Holds[I, under(A, b), X], a: A) -> Holds[I, b(a), X]:
    return Pair(first(h)(a), lambda p: second(h)(Pair(a, p)))


def then_in[u: Level, I: Type[u]](X: Family[I], A: Type[u], b: Fn[A, Box[I]], a: A, h: Holds[I, b(a), X]) -> Holds[I, then(A, b), X]:
    return Pair(Pair(a, first(h)), lambda p: second(h)(p))


def then_out[u: Level, I: Type[u]](X: Family[I], A: Type[u], b: Fn[A, Box[I]], h: Holds[I, then(A, b), X]) -> Exists[A, lambda a: Holds[I, b(a), X]]:
    return Pair(first(first(h)), Pair(second(first(h)), lambda p: second(h)(p)))


def in_either[u: Level, I: Type[u]](X: Family[I], b: Box[I], c: Box[I], h: Holds[I, b, X], k: Holds[I, c, X], p: Or[b.P(first(h)), c.P(first(k))]) -> X(
    one_or_two(p, b.to(first(h)), c.to(first(k)))
):
    match p:
        case Inl(q):
            return second(h)(q)
        case Inr(q):
            return second(k)(q)


def both_in[u: Level, I: Type[u]](X: Family[I], b: Box[I], c: Box[I], h: Holds[I, b, X], k: Holds[I, c, X]) -> Holds[I, both(b, c), X]:
    return Pair(Pair(first(h), first(k)), lambda p: in_either(X, b, c, h, k, p))


def both_out[u: Level, I: Type[u]](X: Family[I], b: Box[I], c: Box[I], h: Holds[I, both(b, c), X]) -> Exists[Holds[I, b, X], lambda _: Holds[I, c, X]]:
    return Pair(Pair(first(first(h)), lambda p: second(h)(Inl(p))), Pair(second(first(h)), lambda p: second(h)(Inr(p))))


class Members[u: Level, I: Type[u], J: Type[u], body: Fn[J, Box[Or[I, J]]], X: Fn[I, Type[u]], j: J](Data):
    """The nested family itself, with the outer members in place."""


@dataclass(frozen=True)
class Member[u: Level, I: Type[u], J: Type[u], body: Fn[J, Box[Or[I, J]]], X: Fn[I, Type[u]], j: J](Members[I, J, body, X, j]):
    s: body(j).S
    own: Pi[body(j).P(s), lambda p: Pi[I, lambda i: Fn[Eq[body(j).to(s)(p), Inl(i)], X(i)]]]
    inner: Pi[body(j).P(s), lambda p: Pi[J, lambda k: Fn[Eq[body(j).to(s)(p), Inr(k)], Members[I, J, body, X, k]]]]


def Either[u: Level, I: Type[u], J: Type[u]](X: Family[I], Y: Family[J], x: Or[I, J]) -> Type[u]:
    match x:
        case Inl(i):
            return X(i)
        case Inr(j):
            return Y(j)


def in_place[u: Level, I: Type[u], J: Type[u]](
    X: Family[I], Y: Family[J], x: Or[I, J], own: Pi[I, lambda i: Fn[Eq[x, Inl(i)], X(i)]], inner: Pi[J, lambda k: Fn[Eq[x, Inr(k)], Y(k)]],
) -> Either(X, Y, x):
    match x:
        case Inl(i):
            return own(i)(Refl())
        case Inr(k):
            return inner(k)(Refl())


def own_part[u: Level, I: Type[u], J: Type[u]](X: Family[I], Y: Family[J], x: Or[I, J], e: Either(X, Y, x), i: I, same: Eq[x, Inl(i)]) -> X(i):
    match same:
        case Refl():
            return e


def inner_part[u: Level, I: Type[u], J: Type[u]](X: Family[I], Y: Family[J], x: Or[I, J], e: Either(X, Y, x), k: J, same: Eq[x, Inr(k)]) -> Y(k):
    match same:
        case Refl():
            return e


def member_in[u: Level, I: Type[u], J: Type[u]](
    X: Family[I], body: Fn[J, Box[Or[I, J]]], j: J, h: Holds[Or[I, J], body(j), lambda x: Either(X, lambda k: Members[I, J, body, X, k], x)],
) -> Members[I, J, body, X, j]:
    """The nested family has the constructor that ``body`` describes."""
    return Member(
        first(h), lambda p: lambda i: lambda e: own_part(X, lambda k: Members[I, J, body, X, k], body(j).to(first(h))(p), second(h)(p), i, e),
        lambda p: lambda k: lambda e: inner_part(X, lambda k1: Members[I, J, body, X, k1], body(j).to(first(h))(p), second(h)(p), k, e),
    )


def member_out[u: Level, I: Type[u], J: Type[u]](X: Family[I], body: Fn[J, Box[Or[I, J]]], j: J, m: Members[I, J, body, X, j]) -> Holds[
    Or[I, J], body(j), lambda x: Either(X, lambda k: Members[I, J, body, X, k], x)
]:
    match m:
        case Member(s, own, inner):
            return Pair(s, lambda p: in_place(X, lambda k: Members[I, J, body, X, k], body(j).to(s)(p), own(p), inner(p)))


def bones[u: Level, I: Type[u], J: Type[u]](X: Family[I], body: Fn[J, Box[Or[I, J]]], j: J, m: Members[I, J, body, X, j]) -> Bones[I, J, body, j]:
    match m:
        case Member(s, _, inner):
            return Bone(s, lambda p: lambda k: lambda e: bones(X, body, k, inner(p)(k)(e)))


def at_spot[u: Level, I: Type[u], J: Type[u]](
    X: Family[I], body: Fn[J, Box[Or[I, J]]], j: J, m: Members[I, J, body, X, j], p: Spot(j, bones(X, body, j, m)),
) -> X(outer(j, bones(X, body, j, m), p)):
    match m, p:
        case (Member(_, own, _), Pair(q, Inl(Pair(i, e)))):
            return own(q)(i)(e)
        case (Member(_, _, inner), Pair(q, Inr(Pair(k, Pair(e, deeper))))):
            return at_spot(X, body, k, inner(q)(k)(e), deeper)


def nested_in[u: Level, I: Type[u], J: Type[u]](X: Family[I], body: Fn[J, Box[Or[I, J]]], j: J, m: Members[I, J, body, X, j]) -> Holds[I, nested(J, body, j), X]:
    return Pair(bones(X, body, j, m), lambda p: at_spot(X, body, j, m, p))


def rebuilt[u: Level, I: Type[u], J: Type[u]](
    X: Family[I], body: Fn[J, Box[Or[I, J]]], j: J, t: Bones[I, J, body, j], x: Pi[Spot(j, t), lambda p: X(outer(j, t, p))],
) -> Members[I, J, body, X, j]:
    match t:
        case Bone(s, inner):
            return Member(s, lambda p: lambda i: lambda e: x(Pair(p, Inl(Pair(i, e)))), lambda p: lambda k: lambda e: rebuilt(
                X, body, k, inner(p)(k)(e), lambda q: x(Pair(p, Inr(Pair(k, Pair(e, q)))))
            ))


def nested_out[u: Level, I: Type[u], J: Type[u]](X: Family[I], body: Fn[J, Box[Or[I, J]]], j: J, h: Holds[I, nested(J, body, j), X]) -> Members[I, J, body, X, j]:
    return rebuilt(X, body, j, first(h), second(h))


# -- one family for every declaration ----------------------------------------


class Made[u: Level, I: Type[u], d: Fn[I, Box[I]], i: I](Data):
    pass


@dataclass(frozen=True)
class Make[u: Level, I: Type[u], d: Fn[I, Box[I]], i: I](Made[I, d, i]):
    s: d(i).S
    members: Pi[d(i).P(s), lambda p: Made[I, d, d(i).to(s)(p)]]


type Declared[u: Level, I: Type[u], d: Fn[I, Field[I]], i: I] = Made[I, lambda k: box(d(k)), i]
type Contents[u: Level, I: Type[u], d: Fn[I, Field[I]], X: Fn[I, Type[u]], i: I] = Holds[I, box(d(i)), X]


def make[u: Level, I: Type[u]](d: Fn[I, Field[I]], i: I, h: Contents[I, d, lambda k: Declared[I, d, k], i]) -> Declared[I, d, i]:
    """The constructor."""
    return Make(first(h), second(h))


def take[u: Level, I: Type[u]](d: Fn[I, Field[I]], i: I, x: Declared[I, d, i]) -> Contents[I, d, lambda k: Declared[I, d, k], i]:
    """Matching gives back what the constructor was given."""
    match x:
        case Make(s, members):
            return Pair(s, members)


def take_make[u: Level, I: Type[u]](d: Fn[I, Field[I]], i: I, h: Contents[I, d, lambda k: Declared[I, d, k], i]) -> Eq[take(d, i, make(d, i, h)), h]:
    match h:
        case Pair(_, _):
            return Refl()


def make_take[u: Level, I: Type[u]](d: Fn[I, Field[I]], i: I, x: Declared[I, d, i]) -> Eq[make(d, i, take(d, i, x)), x]:
    match x:
        case Make(_, _):
            return Refl()


type Everywhere[u: Level, I: Type[u], d: Fn[I, Field[I]], Q: Pi[I, lambda i: Fn[Declared[I, d, i], Type[u]]], i: I, h: Contents[I, d, lambda k: Declared[I, d, k], i]] = Pi[
    box(d(i)).P(first(h)), lambda p: Q(box(d(i)).to(first(h))(p))(second(h)(p))
]


def induct[u: Level, I: Type[u]](
    d: Fn[I, Field[I]], Q: Pi[I, lambda i: Fn[Declared[I, d, i], Type[u]]],
    step: Pi[I, lambda i: Pi[Contents[I, d, lambda k: Declared[I, d, k], i], lambda h: Fn[Everywhere[I, d, Q, i, h], Q(i)(make(d, i, h))]]],
    i: I, x: Declared[I, d, i],
) -> Q(i)(x):
    """What holds of a value when it holds of the members in it holds of every value."""
    match x:
        case Make(s, members):
            return step(i)(Pair(s, members))(lambda p: induct(d, Q, step, box(d(i)).to(s)(p), members(p)))


# -- why the rule is needed --------------------------------------------------


def no_negative[B: Type](make: Fn[Fn[B, Empty], B], take: Fn[B, B, Empty]) -> Empty:
    """A type that holds the functions from itself to nothing would prove everything."""
    return take(make(lambda b: take(b)(b)))(make(lambda b: take(b)(b)))
