"""Which constructors a match has to cover, and what each of them says.

A match compares the indices a constructor can have with the indices the matched
value does have. ``unify`` settles such equations between patterns: it finds that
they have no solution, or solves them for some of the variables, or gives up.

Values are finite trees here, and a function application inside a pattern may
stand for any tree that depends only on its arguments. Types play no part.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import le_add, le_add_left, le_of_eq, le_step, le_trans, suc_le_self
from pcc.proof.prelude import And, Both, Dec, Empty, Eq, Inl, Inr, Just, Maybe, No, Nothing, Or, Refl, Tt, Unit, Yes, absurd, cong, sym, trans
from pcc.proof.runtime import Data, Fn, Nat, Pi, Type, impossible, suc
from pcc.proof.terminate import same_number


# -- patterns and what they stand for ----------------------------------------


class Pattern(Data):
    pass


class Patterns(Data):
    pass


@dataclass(frozen=True)
class Hole(Pattern):
    x: Nat


@dataclass(frozen=True)
class Made(Pattern):
    """A constructor and its arguments."""

    c: Nat
    parts: Patterns


@dataclass(frozen=True)
class Other(Pattern):
    """Anything else that is computed from ``parts``."""

    k: Nat
    parts: Patterns


@dataclass(frozen=True)
class NoParts(Patterns):
    pass


@dataclass(frozen=True)
class Part(Patterns):
    p: Pattern
    rest: Patterns


class Value(Data):
    pass


class Values(Data):
    pass


@dataclass(frozen=True)
class Tree(Value):
    c: Nat
    kids: Values


@dataclass(frozen=True)
class NoKids(Values):
    pass


@dataclass(frozen=True)
class Kid(Values):
    v: Value
    rest: Values


type Env = Fn[Nat, Value]
type What = Fn[Nat, Values, Value]


def value(what: What, env: Env, p: Pattern) -> Value:
    match p:
        case Hole(x):
            return env(x)
        case Made(c, parts):
            return Tree(c, values(what, env, parts))
        case Other(k, parts):
            return what(k)(values(what, env, parts))


def values(what: What, env: Env, ps: Patterns) -> Values:
    match ps:
        case NoParts():
            return NoKids()
        case Part(p, rest):
            return Kid(value(what, env, p), values(what, env, rest))


def kid[v: Value, w: Value, vs: Values, ws: Values](a: Eq[v, w], b: Eq[vs, ws]) -> Eq[Kid(v, vs), Kid(w, ws)]:
    match a, b:
        case (Refl(), Refl()):
            return Refl()


def first_kid[v: Value, w: Value, vs: Values, ws: Values](e: Eq[Kid(v, vs), Kid(w, ws)]) -> Eq[v, w]:
    match e:
        case Refl():
            return Refl()


def other_kids[v: Value, w: Value, vs: Values, ws: Values](e: Eq[Kid(v, vs), Kid(w, ws)]) -> Eq[vs, ws]:
    match e:
        case Refl():
            return Refl()


def same_head[c: Nat, d: Nat, vs: Values, ws: Values](e: Eq[Tree(c, vs), Tree(d, ws)]) -> Eq[c, d]:
    match e:
        case Refl():
            return Refl()


def same_kids[c: Nat, d: Nat, vs: Values, ws: Values](e: Eq[Tree(c, vs), Tree(d, ws)]) -> Eq[vs, ws]:
    match e:
        case Refl():
            return Refl()


# -- a tree is no part of itself ---------------------------------------------


def size(v: Value) -> Nat:
    match v:
        case Tree(_, kids):
            return suc(sizes(kids))


def sizes(vs: Values) -> Nat:
    match vs:
        case NoKids():
            return 0
        case Kid(v, rest):
            return size(v) + sizes(rest)


def Inside(x: Nat, p: Pattern) -> Type:
    """``x`` occurs in ``p`` with nothing but constructors above it."""
    match p:
        case Hole(y):
            return Eq[x, y]
        case Made(_, parts):
            return InsideAny(x, parts)
        case Other(_, _):
            return Empty


def InsideAny(x: Nat, ps: Patterns) -> Type:
    match ps:
        case NoParts():
            return Empty
        case Part(p, rest):
            return Or[Inside(x, p), InsideAny(x, rest)]


def inside_size(what: What, env: Env, x: Nat, p: Pattern, i: Inside(x, p)) -> Eq[size(env(x)) <= size(value(what, env, p)), True]:
    match p:
        case Hole(y):
            return le_of_eq(size(env(x)), size(env(y)), cong(lambda z: size(env(z)), i))
        case Made(_, parts):
            return le_step(size(env(x)), sizes(values(what, env, parts)), inside_sizes(what, env, x, parts, i))
        case Other(_, _):
            return impossible(i)


def inside_sizes(what: What, env: Env, x: Nat, ps: Patterns, i: InsideAny(x, ps)) -> Eq[size(env(x)) <= sizes(values(what, env, ps)), True]:
    match ps, i:
        case (NoParts(), _):
            return impossible(i)
        case (Part(p, rest), Inl(here)):
            return le_trans(
                size(env(x)), size(value(what, env, p)), sizes(values(what, env, ps)), inside_size(what, env, x, p, here),
                le_add(size(value(what, env, p)), sizes(values(what, env, rest))),
            )
        case (Part(p, rest), Inr(there)):
            return le_trans(
                size(env(x)), sizes(values(what, env, rest)), sizes(values(what, env, ps)), inside_sizes(what, env, x, rest, there),
                le_add_left(size(value(what, env, p)), sizes(values(what, env, rest))),
            )


def true_is_not_false(e: Eq[True, False]) -> Empty:
    return impossible(e)


def no_cycle(what: What, env: Env, x: Nat, c: Nat, parts: Patterns, i: InsideAny(x, parts), e: Eq[env(x), Tree(c, values(what, env, parts))]) -> Empty:
    return true_is_not_false(suc_le_self(sizes(values(what, env, parts)), le_trans(
        suc(sizes(values(what, env, parts))), size(env(x)), sizes(values(what, env, parts)),
        le_of_eq(suc(sizes(values(what, env, parts))), size(env(x)), sym(cong(size, e))), inside_sizes(what, env, x, parts, i),
    )))


# -- where a variable occurs -------------------------------------------------


def NotIn(x: Nat, p: Pattern) -> Type:
    match p:
        case Hole(y):
            return Fn[Eq[x, y], Empty]
        case Made(_, parts):
            return NotInAny(x, parts)
        case Other(_, parts):
            return NotInAny(x, parts)


def NotInAny(x: Nat, ps: Patterns) -> Type:
    match ps:
        case NoParts():
            return Unit
        case Part(p, rest):
            return And[NotIn(x, p), NotInAny(x, rest)]


class Where[A: Type, B: Type](Data):
    pass


@dataclass(frozen=True)
class Absent[A: Type, B: Type](Where[A, B]):
    proof: A


@dataclass(frozen=True)
class Rigid[A: Type, B: Type](Where[A, B]):
    proof: B


@dataclass(frozen=True)
class Hidden[A: Type, B: Type](Where[A, B]):
    pass


def seek(x: Nat, p: Pattern) -> Where[NotIn(x, p), Inside(x, p)]:
    match p:
        case Hole(y):
            match same_number(x, y):
                case Yes(e):
                    return Rigid(e)
                case No(apart):
                    return Absent(apart)
        case Made(_, parts):
            return seek_any(x, parts)
        case Other(_, parts):
            match seek_any(x, parts):
                case Absent(out):
                    return Absent(out)
                case Rigid(_):
                    return Hidden()
                case Hidden():
                    return Hidden()


def seek_any(x: Nat, ps: Patterns) -> Where[NotInAny(x, ps), InsideAny(x, ps)]:
    match ps:
        case NoParts():
            return Absent(Tt())
        case Part(p, rest):
            match seek(x, p), seek_any(x, rest):
                case (Rigid(i), _):
                    return Rigid(Inl(i))
                case (_, Rigid(i)):
                    return Rigid(Inr(i))
                case (Absent(a), Absent(b)):
                    return Absent(Both(a, b))
                case (_, _):
                    return Hidden()


# -- putting a pattern for a variable ----------------------------------------


def one_of[P: Type, A: Type](d: Dec[P], yes: A, no: A) -> A:
    match d:
        case Yes(_):
            return yes
        case No(_):
            return no


def put(x: Nat, p: Pattern, q: Pattern) -> Pattern:
    match q:
        case Hole(y):
            return one_of(same_number(x, y), p, Hole(y))
        case Made(c, parts):
            return Made(c, puts(x, p, parts))
        case Other(k, parts):
            return Other(k, puts(x, p, parts))


def puts(x: Nat, p: Pattern, qs: Patterns) -> Patterns:
    match qs:
        case NoParts():
            return NoParts()
        case Part(q, rest):
            return Part(put(x, p, q), puts(x, p, rest))


def put_value(what: What, env: Env, x: Nat, p: Pattern, e: Eq[env(x), value(what, env, p)], q: Pattern) -> Eq[
    value(what, env, put(x, p, q)), value(what, env, q)
]:
    match q:
        case Hole(y):
            match same_number(x, y):
                case Yes(same):
                    return trans(sym(e), cong(env, same))
                case No(_):
                    return Refl()
        case Made(c, parts):
            return cong(lambda vs: Tree(c, vs), puts_values(what, env, x, p, e, parts))
        case Other(k, parts):
            return cong(lambda vs: what(k)(vs), puts_values(what, env, x, p, e, parts))


def puts_values(what: What, env: Env, x: Nat, p: Pattern, e: Eq[env(x), value(what, env, p)], qs: Patterns) -> Eq[
    values(what, env, puts(x, p, qs)), values(what, env, qs)
]:
    match qs:
        case NoParts():
            return Refl()
        case Part(q, rest):
            return kid(put_value(what, env, x, p, e, q), puts_values(what, env, x, p, e, rest))


def put_out(z: Nat, x: Nat, p: Pattern, a: NotIn(z, p), q: Pattern, b: NotIn(z, q)) -> NotIn(z, put(x, p, q)):
    match q:
        case Hole(y):
            match same_number(x, y):
                case Yes(_):
                    return a
                case No(_):
                    return b
        case Made(_, parts):
            return puts_out(z, x, p, a, parts, b)
        case Other(_, parts):
            return puts_out(z, x, p, a, parts, b)


def puts_out(z: Nat, x: Nat, p: Pattern, a: NotIn(z, p), qs: Patterns, b: NotInAny(z, qs)) -> NotInAny(z, puts(x, p, qs)):
    match qs, b:
        case (NoParts(), _):
            return Tt()
        case (Part(q, rest), Both(here, there)):
            return Both(put_out(z, x, p, a, q, here), puts_out(z, x, p, a, rest, there))


def put_gone(x: Nat, p: Pattern, a: NotIn(x, p), q: Pattern) -> NotIn(x, put(x, p, q)):
    match q:
        case Hole(y):
            match same_number(x, y):
                case Yes(_):
                    return a
                case No(apart):
                    return apart
        case Made(_, parts):
            return puts_gone(x, p, a, parts)
        case Other(_, parts):
            return puts_gone(x, p, a, parts)


def puts_gone(x: Nat, p: Pattern, a: NotIn(x, p), qs: Patterns) -> NotInAny(x, puts(x, p, qs)):
    match qs:
        case NoParts():
            return Tt()
        case Part(q, rest):
            return Both(put_gone(x, p, a, q), puts_gone(x, p, a, rest))


# -- equations and solutions -------------------------------------------------


class Equations(Data):
    pass


@dataclass(frozen=True)
class NoEquations(Equations):
    pass


@dataclass(frozen=True)
class Equation(Equations):
    left: Pattern
    right: Pattern
    rest: Equations


def Solves(what: What, env: Env, eqs: Equations) -> Type:
    match eqs:
        case NoEquations():
            return Unit
        case Equation(left, right, rest):
            return And[Eq[value(what, env, left), value(what, env, right)], Solves(what, env, rest)]


def Unused(z: Nat, eqs: Equations) -> Type:
    match eqs:
        case NoEquations():
            return Unit
        case Equation(left, right, rest):
            return And[And[NotIn(z, left), NotIn(z, right)], Unused(z, rest)]


class Defs(Data):
    """Variables given by patterns; a later one may not mention an earlier one."""


@dataclass(frozen=True)
class NoDefs(Defs):
    pass


@dataclass(frozen=True)
class Def(Defs):
    x: Nat
    p: Pattern
    rest: Defs


def Meets(what: What, env: Env, defs: Defs) -> Type:
    match defs:
        case NoDefs():
            return Unit
        case Def(x, p, rest):
            return And[Eq[env(x), value(what, env, p)], Meets(what, env, rest)]


def Unmentioned(z: Nat, defs: Defs) -> Type:
    match defs:
        case NoDefs():
            return Unit
        case Def(x, p, rest):
            return And[And[Fn[Eq[z, x], Empty], NotIn(z, p)], Unmentioned(z, rest)]


def Ordered(defs: Defs) -> Type:
    match defs:
        case NoDefs():
            return Unit
        case Def(x, p, rest):
            return And[NotIn(x, p), And[Unmentioned(x, rest), Ordered(rest)]]


type Never[eqs: Equations] = Pi[What, lambda what: Pi[Env, lambda env: Fn[Solves(what, env, eqs), Empty]]]
type Gives[eqs: Equations, defs: Defs] = Pi[What, lambda what: Pi[Env, lambda env: Fn[Solves(what, env, eqs), Meets(what, env, defs)]]]
type Enough[eqs: Equations, defs: Defs] = Pi[What, lambda what: Pi[Env, lambda env: Fn[Meets(what, env, defs), Solves(what, env, eqs)]]]
type NothingNew[eqs: Equations, defs: Defs] = Pi[Nat, lambda z: Fn[Unused(z, eqs), Unmentioned(z, defs)]]


class Answer[eqs: Equations](Data):
    pass


@dataclass(frozen=True)
class Clash[eqs: Equations](Answer[eqs]):
    never: Never[eqs]


@dataclass(frozen=True)
class Solved[eqs: Equations](Answer[eqs]):
    defs: Defs
    gives: Gives[eqs, defs]
    enough: Enough[eqs, defs]
    nothing_new: NothingNew[eqs, defs]
    ordered: Ordered(defs)


@dataclass(frozen=True)
class Stuck[eqs: Equations](Answer[eqs]):
    pass


class Follows[new: Equations, old: Equations](Data):
    """The two say the same, and ``new`` has no variable that ``old`` has not."""


@dataclass(frozen=True)
class IsSame[new: Equations, old: Equations](Follows[new, old]):
    there: Pi[What, lambda what: Pi[Env, lambda env: Fn[Solves(what, env, old), Solves(what, env, new)]]]
    back: Pi[What, lambda what: Pi[Env, lambda env: Fn[Solves(what, env, new), Solves(what, env, old)]]]
    unused: Pi[Nat, lambda z: Fn[Unused(z, old), Unused(z, new)]]


def carried[new: Equations, old: Equations](same: Follows[new, old], a: Answer[new]) -> Answer[old]:
    match same, a:
        case (_, Stuck()):
            return Stuck()
        case (IsSame(there, _, _), Clash(never)):
            return Clash(lambda what: lambda env: lambda s: never(what)(env)(there(what)(env)(s)))
        case (IsSame(there, back, unused), Solved(defs, gives, enough, nothing_new, ordered)):
            return Solved(
                defs, lambda what: lambda env: lambda s: gives(what)(env)(there(what)(env)(s)),
                lambda what: lambda env: lambda m: back(what)(env)(enough(what)(env)(m)), lambda z: lambda u: nothing_new(z)(unused(z)(u)), ordered,
            )


# -- the steps ---------------------------------------------------------------


def turn_solves(what: What, env: Env, l: Pattern, r: Pattern, rest: Equations, s: Solves(what, env, Equation(l, r, rest))) -> Solves(
    what, env, Equation(r, l, rest)
):
    match s:
        case Both(e, more):
            return Both(sym(e), more)


def turn_unused(z: Nat, l: Pattern, r: Pattern, rest: Equations, u: Unused(z, Equation(l, r, rest))) -> Unused(z, Equation(r, l, rest)):
    match u:
        case Both(Both(a, b), more):
            return Both(Both(b, a), more)


def turned(l: Pattern, r: Pattern, rest: Equations) -> Follows[Equation(r, l, rest), Equation(l, r, rest)]:
    return IsSame(
        lambda what: lambda env: lambda s: turn_solves(what, env, l, r, rest, s),
        lambda what: lambda env: lambda s: turn_solves(what, env, r, l, rest, s), lambda z: lambda u: turn_unused(z, l, r, rest, u),
    )


def rest_solves(what: What, env: Env, l: Pattern, r: Pattern, rest: Equations, s: Solves(what, env, Equation(l, r, rest))) -> Solves(what, env, rest):
    match s:
        case Both(_, more):
            return more


def rest_unused(z: Nat, l: Pattern, r: Pattern, rest: Equations, u: Unused(z, Equation(l, r, rest))) -> Unused(z, rest):
    match u:
        case Both(_, more):
            return more


def dropped(p: Pattern, rest: Equations) -> Follows[rest, Equation(p, p, rest)]:
    return IsSame(
        lambda what: lambda env: lambda s: rest_solves(what, env, p, p, rest, s), lambda what: lambda env: lambda s: Both(Refl(), s),
        lambda z: lambda u: rest_unused(z, p, p, rest, u),
    )


def uneven_left(what: What, env: Env, q: Pattern, qs: Patterns, e: Eq[NoKids(), values(what, env, Part(q, qs))]) -> Empty:
    return impossible(e)


def uneven_right(what: What, env: Env, q: Pattern, qs: Patterns, e: Eq[values(what, env, Part(q, qs)), NoKids()]) -> Empty:
    return impossible(e)


class Paired[ps: Patterns, qs: Patterns, rest: Equations](Data):
    """The equations between two lists of arguments, before ``rest``."""


@dataclass(frozen=True)
class Uneven[ps: Patterns, qs: Patterns, rest: Equations](Paired[ps, qs, rest]):
    never: Pi[What, lambda what: Pi[Env, lambda env: Fn[Eq[values(what, env, ps), values(what, env, qs)], Empty]]]


@dataclass(frozen=True)
class Even[ps: Patterns, qs: Patterns, rest: Equations](Paired[ps, qs, rest]):
    eqs: Equations
    there: Pi[What, lambda what: Pi[Env, lambda env: Fn[
        Eq[values(what, env, ps), values(what, env, qs)], Solves(what, env, rest), Solves(what, env, eqs)
    ]]]
    back: Pi[What, lambda what: Pi[Env, lambda env: Fn[
        Solves(what, env, eqs), And[Eq[values(what, env, ps), values(what, env, qs)], Solves(what, env, rest)]
    ]]]
    unused: Pi[Nat, lambda z: Fn[NotInAny(z, ps), NotInAny(z, qs), Unused(z, rest), Unused(z, eqs)]]


def nothing_more(what: What, env: Env, rest: Equations, s: Solves(what, env, rest)) -> And[Eq[NoKids(), NoKids()], Solves(what, env, rest)]:
    return Both(Refl(), s)


def pair_back(
    what: What, env: Env, p: Pattern, ps: Patterns, q: Pattern, qs: Patterns, rest: Equations, eqs: Equations,
    back: Fn[Solves(what, env, eqs), And[Eq[values(what, env, ps), values(what, env, qs)], Solves(what, env, rest)]],
    s: Solves(what, env, Equation(p, q, eqs)),
) -> And[Eq[values(what, env, Part(p, ps)), values(what, env, Part(q, qs))], Solves(what, env, rest)]:
    match s:
        case Both(e, more):
            match back(more):
                case Both(es, others):
                    return Both(kid(e, es), others)


def pair_unused(
    z: Nat, p: Pattern, ps: Patterns, q: Pattern, qs: Patterns, rest: Equations, eqs: Equations,
    unused: Fn[NotInAny(z, ps), NotInAny(z, qs), Unused(z, rest), Unused(z, eqs)], a: NotInAny(z, Part(p, ps)), b: NotInAny(z, Part(q, qs)),
    c: Unused(z, rest),
) -> Unused(z, Equation(p, q, eqs)):
    match a, b:
        case (Both(a1, a2), Both(b1, b2)):
            return Both(Both(a1, b1), unused(a2)(b2)(c))


def pair_up(ps: Patterns, qs: Patterns, rest: Equations) -> Paired[ps, qs, rest]:
    match ps, qs:
        case (NoParts(), NoParts()):
            return Even(
                rest, lambda what: lambda env: lambda e: lambda s: s, lambda what: lambda env: lambda s: nothing_more(what, env, rest, s),
                lambda z: lambda a: lambda b: lambda c: c,
            )
        case (NoParts(), Part(q, qs1)):
            return Uneven(lambda what: lambda env: lambda e: uneven_left(what, env, q, qs1, e))
        case (Part(p, ps1), NoParts()):
            return Uneven(lambda what: lambda env: lambda e: uneven_right(what, env, p, ps1, e))
        case (Part(p, ps1), Part(q, qs1)):
            match pair_up(ps1, qs1, rest):
                case Uneven(never):
                    return Uneven(lambda what: lambda env: lambda e: never(what)(env)(other_kids(e)))
                case Even(eqs, there, back, unused):
                    return Even(
                        Equation(p, q, eqs), lambda what: lambda env: lambda e: lambda s: Both(first_kid(e), there(what)(env)(other_kids(e))(s)),
                        lambda what: lambda env: lambda s: pair_back(what, env, p, ps1, q, qs1, rest, eqs, back(what)(env), s),
                        lambda z: lambda a: lambda b: lambda c: pair_unused(z, p, ps1, q, qs1, rest, eqs, unused(z), a, b, c),
                    )


def split_there(
    what: What, env: Env, c: Nat, ps: Patterns, qs: Patterns, rest: Equations, eqs: Equations,
    there: Fn[Eq[values(what, env, ps), values(what, env, qs)], Solves(what, env, rest), Solves(what, env, eqs)],
    s: Solves(what, env, Equation(Made(c, ps), Made(c, qs), rest)),
) -> Solves(what, env, eqs):
    match s:
        case Both(e, more):
            return there(same_kids(e))(more)


def split_back(
    what: What, env: Env, c: Nat, ps: Patterns, qs: Patterns, rest: Equations,
    s: And[Eq[values(what, env, ps), values(what, env, qs)], Solves(what, env, rest)],
) -> Solves(what, env, Equation(Made(c, ps), Made(c, qs), rest)):
    match s:
        case Both(e, more):
            return Both(cong(lambda vs: Tree(c, vs), e), more)


def split_unused(
    z: Nat, c: Nat, ps: Patterns, qs: Patterns, rest: Equations, eqs: Equations,
    unused: Fn[NotInAny(z, ps), NotInAny(z, qs), Unused(z, rest), Unused(z, eqs)], u: Unused(z, Equation(Made(c, ps), Made(c, qs), rest)),
) -> Unused(z, eqs):
    match u:
        case Both(Both(a, b), more):
            return unused(a)(b)(more)


def other_constructor(
    what: What, env: Env, c: Nat, d: Nat, ps: Patterns, qs: Patterns, rest: Equations, apart: Fn[Eq[c, d], Empty],
    s: Solves(what, env, Equation(Made(c, ps), Made(d, qs), rest)),
) -> Empty:
    match s:
        case Both(e, _):
            return apart(same_head(e))


def other_length(
    what: What, env: Env, c: Nat, ps: Patterns, qs: Patterns, rest: Equations, never: Fn[Eq[values(what, env, ps), values(what, env, qs)], Empty],
    s: Solves(what, env, Equation(Made(c, ps), Made(c, qs), rest)),
) -> Empty:
    match s:
        case Both(e, _):
            return never(same_kids(e))


def in_itself(
    what: What, env: Env, x: Nat, c: Nat, parts: Patterns, rest: Equations, i: InsideAny(x, parts),
    s: Solves(what, env, Equation(Hole(x), Made(c, parts), rest)),
) -> Empty:
    match s:
        case Both(e, _):
            return no_cycle(what, env, x, c, parts, i, e)


# -- solving for a variable --------------------------------------------------


def put_all(x: Nat, p: Pattern, eqs: Equations) -> Equations:
    match eqs:
        case NoEquations():
            return NoEquations()
        case Equation(l, r, rest):
            return Equation(put(x, p, l), put(x, p, r), put_all(x, p, rest))


def put_solves(
    what: What, env: Env, x: Nat, p: Pattern, e: Eq[env(x), value(what, env, p)], eqs: Equations, s: Solves(what, env, eqs),
) -> Solves(what, env, put_all(x, p, eqs)):
    match eqs, s:
        case (NoEquations(), _):
            return Tt()
        case (Equation(l, r, rest), Both(here, there)):
            return Both(trans(put_value(what, env, x, p, e, l), trans(here, sym(put_value(what, env, x, p, e, r)))), put_solves(
                what, env, x, p, e, rest, there
            ))


def put_solved(
    what: What, env: Env, x: Nat, p: Pattern, e: Eq[env(x), value(what, env, p)], eqs: Equations, s: Solves(what, env, put_all(x, p, eqs)),
) -> Solves(what, env, eqs):
    match eqs, s:
        case (NoEquations(), _):
            return Tt()
        case (Equation(l, r, rest), Both(here, there)):
            return Both(trans(sym(put_value(what, env, x, p, e, l)), trans(here, put_value(what, env, x, p, e, r))), put_solved(
                what, env, x, p, e, rest, there
            ))


def put_unused(z: Nat, x: Nat, p: Pattern, a: NotIn(z, p), eqs: Equations, u: Unused(z, eqs)) -> Unused(z, put_all(x, p, eqs)):
    match eqs, u:
        case (NoEquations(), _):
            return Tt()
        case (Equation(l, r, rest), Both(Both(b, c), more)):
            return Both(Both(put_out(z, x, p, a, l, b), put_out(z, x, p, a, r, c)), put_unused(z, x, p, a, rest, more))


def put_all_gone(x: Nat, p: Pattern, a: NotIn(x, p), eqs: Equations) -> Unused(x, put_all(x, p, eqs)):
    match eqs:
        case NoEquations():
            return Tt()
        case Equation(l, r, rest):
            return Both(Both(put_gone(x, p, a, l), put_gone(x, p, a, r)), put_all_gone(x, p, a, rest))


def bind_never(
    what: What, env: Env, x: Nat, p: Pattern, rest: Equations, never: Fn[Solves(what, env, put_all(x, p, rest)), Empty],
    s: Solves(what, env, Equation(Hole(x), p, rest)),
) -> Empty:
    match s:
        case Both(e, more):
            return never(put_solves(what, env, x, p, e, rest, more))


def bind_gives(
    what: What, env: Env, x: Nat, p: Pattern, rest: Equations, defs: Defs, gives: Fn[Solves(what, env, put_all(x, p, rest)), Meets(what, env, defs)],
    s: Solves(what, env, Equation(Hole(x), p, rest)),
) -> Meets(what, env, Def(x, p, defs)):
    match s:
        case Both(e, more):
            return Both(e, gives(put_solves(what, env, x, p, e, rest, more)))


def bind_enough(
    what: What, env: Env, x: Nat, p: Pattern, rest: Equations, defs: Defs, enough: Fn[Meets(what, env, defs), Solves(what, env, put_all(x, p, rest))],
    m: Meets(what, env, Def(x, p, defs)),
) -> Solves(what, env, Equation(Hole(x), p, rest)):
    match m:
        case Both(e, more):
            return Both(e, put_solved(what, env, x, p, e, rest, enough(more)))


def bind_new(
    z: Nat, x: Nat, p: Pattern, rest: Equations, defs: Defs, nothing_new: Fn[Unused(z, put_all(x, p, rest)), Unmentioned(z, defs)],
    u: Unused(z, Equation(Hole(x), p, rest)),
) -> Unmentioned(z, Def(x, p, defs)):
    match u:
        case Both(Both(a, b), more):
            return Both(Both(a, b), nothing_new(put_unused(z, x, p, b, rest, more)))


def bound(x: Nat, p: Pattern, rest: Equations, a: NotIn(x, p), then: Answer[put_all(x, p, rest)]) -> Answer[Equation(Hole(x), p, rest)]:
    match then:
        case Stuck():
            return Stuck()
        case Clash(never):
            return Clash(lambda what: lambda env: lambda s: bind_never(what, env, x, p, rest, never(what)(env), s))
        case Solved(defs, gives, enough, nothing_new, ordered):
            return Solved(
                Def(x, p, defs), lambda what: lambda env: lambda s: bind_gives(what, env, x, p, rest, defs, gives(what)(env), s),
                lambda what: lambda env: lambda m: bind_enough(what, env, x, p, rest, defs, enough(what)(env), m),
                lambda z: lambda u: bind_new(z, x, p, rest, defs, nothing_new(z), u),
                Both(a, Both(nothing_new(x)(put_all_gone(x, p, a, rest)), ordered)),
            )


# -- the whole ---------------------------------------------------------------


def same_pattern(p: Pattern, q: Pattern) -> Maybe[Eq[p, q]]:
    match p, q:
        case (Hole(x), Hole(y)):
            match same_number(x, y):
                case Yes(Refl()):
                    return Just(Refl())
                case No(_):
                    return Nothing()
        case (Made(c, ps), Made(d, qs)):
            match same_number(c, d), same_patterns(ps, qs):
                case (Yes(Refl()), Just(Refl())):
                    return Just(Refl())
                case (_, _):
                    return Nothing()
        case (Other(c, ps), Other(d, qs)):
            match same_number(c, d), same_patterns(ps, qs):
                case (Yes(Refl()), Just(Refl())):
                    return Just(Refl())
                case (_, _):
                    return Nothing()
        case (_, _):
            return Nothing()


def same_patterns(ps: Patterns, qs: Patterns) -> Maybe[Eq[ps, qs]]:
    match ps, qs:
        case (NoParts(), NoParts()):
            return Just(Refl())
        case (Part(p, ps1), Part(q, qs1)):
            match same_pattern(p, q), same_patterns(ps1, qs1):
                case (Just(Refl()), Just(Refl())):
                    return Just(Refl())
                case (_, _):
                    return Nothing()
        case (_, _):
            return Nothing()


def equal_computed(
    k: Nat, j: Nat, ps: Patterns, qs: Patterns, rest: Equations, e: Eq[Other(k, ps), Other(j, qs)], then: Answer[rest],
) -> Answer[Equation(Other(k, ps), Other(j, qs), rest)]:
    match e:
        case Refl():
            return carried(dropped(Other(k, ps), rest), then)


def unify(fuel: Nat, eqs: Equations) -> Answer[eqs]:
    """Settle ``eqs`` in at most ``fuel`` steps."""
    match fuel, eqs:
        case (_, NoEquations()):
            return Solved(
                NoDefs(), lambda what: lambda env: lambda s: Tt(), lambda what: lambda env: lambda m: Tt(), lambda z: lambda u: Tt(), Tt()
            )
        case (0, _):
            return Stuck()
        case (_, Equation(Hole(x), Hole(y), rest)):
            match same_number(x, y):
                case Yes(Refl()):
                    return carried(dropped(Hole(x), rest), unify(fuel - 1, rest))
                case No(apart):
                    return bound(x, Hole(y), rest, apart, unify(fuel - 1, put_all(x, Hole(y), rest)))
        case (_, Equation(Hole(x), Made(c, parts), rest)):
            match seek_any(x, parts):
                case Absent(out):
                    return bound(x, Made(c, parts), rest, out, unify(fuel - 1, put_all(x, Made(c, parts), rest)))
                case Rigid(i):
                    return Clash(lambda what: lambda env: lambda s: in_itself(what, env, x, c, parts, rest, i, s))
                case Hidden():
                    return Stuck()
        case (_, Equation(Hole(x), Other(k, parts), rest)):
            match seek_any(x, parts):
                case Absent(out):
                    return bound(x, Other(k, parts), rest, out, unify(fuel - 1, put_all(x, Other(k, parts), rest)))
                case _:
                    return Stuck()
        case (_, Equation(l, Hole(y), rest)):
            return carried(turned(l, Hole(y), rest), unify(fuel - 1, Equation(Hole(y), l, rest)))
        case (_, Equation(Made(c, ps), Made(d, qs), rest)):
            match same_number(c, d):
                case No(apart):
                    return Clash(lambda what: lambda env: lambda s: other_constructor(what, env, c, d, ps, qs, rest, apart, s))
                case Yes(Refl()):
                    match pair_up(ps, qs, rest):
                        case Uneven(never):
                            return Clash(lambda what: lambda env: lambda s: other_length(what, env, c, ps, qs, rest, never(what)(env), s))
                        case Even(eqs1, there, back, unused):
                            return carried(IsSame(
                                lambda what: lambda env: lambda s: split_there(what, env, c, ps, qs, rest, eqs1, there(what)(env), s),
                                lambda what: lambda env: lambda s: split_back(what, env, c, ps, qs, rest, back(what)(env)(s)),
                                lambda z: lambda u: split_unused(z, c, ps, qs, rest, eqs1, unused(z), u),
                            ), unify(fuel - 1, eqs1))
        case (_, Equation(Other(k, ps), Other(j, qs), rest)):
            match same_pattern(Other(k, ps), Other(j, qs)):
                case Just(e):
                    return equal_computed(k, j, ps, qs, rest, e, unify(fuel - 1, rest))
                case Nothing():
                    return Stuck()
        case (_, _):
            return Stuck()


# -- every solution is made from free choices --------------------------------


def set_to(env: Env, x: Nat, v: Value, y: Nat) -> Value:
    return one_of(same_number(x, y), v, env(y))


def fill(what: What, defs: Defs, env: Env, y: Nat) -> Value:
    """``env`` with the defined variables given the values their definitions ask for."""
    match defs:
        case NoDefs():
            return env(y)
        case Def(x, p, rest):
            return set_to(lambda z: fill(what, rest, env, z), x, value(what, lambda z: fill(what, rest, env, z), p), y)


def set_here(env: Env, x: Nat, v: Value) -> Eq[set_to(env, x, v, x), v]:
    match same_number(x, x):
        case Yes(_):
            return Refl()
        case No(apart):
            return absurd(apart(Refl()))


def set_value(what: What, env: Env, x: Nat, v: Value, p: Pattern, out: NotIn(x, p)) -> Eq[
    value(what, lambda y: set_to(env, x, v, y), p), value(what, env, p)
]:
    match p:
        case Hole(y):
            match same_number(x, y):
                case Yes(e):
                    return absurd(out(e))
                case No(_):
                    return Refl()
        case Made(c, parts):
            return cong(lambda vs: Tree(c, vs), set_values(what, env, x, v, parts, out))
        case Other(k, parts):
            return cong(lambda vs: what(k)(vs), set_values(what, env, x, v, parts, out))


def set_values(what: What, env: Env, x: Nat, v: Value, ps: Patterns, out: NotInAny(x, ps)) -> Eq[
    values(what, lambda y: set_to(env, x, v, y), ps), values(what, env, ps)
]:
    match ps, out:
        case (NoParts(), _):
            return Refl()
        case (Part(p, rest), Both(a, b)):
            return kid(set_value(what, env, x, v, p, a), set_values(what, env, x, v, rest, b))


def set_meets(what: What, env: Env, x: Nat, v: Value, defs: Defs, out: Unmentioned(x, defs), m: Meets(what, env, defs)) -> Meets(
    what, lambda y: set_to(env, x, v, y), defs
):
    match defs, out, m:
        case (NoDefs(), _, _):
            return Tt()
        case (Def(y, p, rest), Both(Both(apart, a), more), Both(e, others)):
            return Both(trans(set_value(what, env, x, v, Hole(y), apart), trans(e, sym(set_value(what, env, x, v, p, a)))), set_meets(
                what, env, x, v, rest, more, others
            ))


def fill_meets(what: What, defs: Defs, ordered: Ordered(defs), env: Env) -> Meets(what, lambda y: fill(what, defs, env, y), defs):
    """Whatever the other variables are, the defined ones can be chosen to fit."""
    match defs, ordered:
        case (NoDefs(), _):
            return Tt()
        case (Def(x, p, rest), Both(a, Both(out, more))):
            return Both(trans(
                set_here(lambda z: fill(what, rest, env, z), x, value(what, lambda z: fill(what, rest, env, z), p)),
                sym(set_value(what, lambda z: fill(what, rest, env, z), x, value(what, lambda z: fill(what, rest, env, z), p), p, a)),
            ), set_meets(
                what, lambda z: fill(what, rest, env, z), x, value(what, lambda z: fill(what, rest, env, z), p), rest, out,
                fill_meets(what, rest, more, env),
            ))


def value_same(what: What, e1: Env, e2: Env, same: Pi[Nat, lambda y: Eq[e1(y), e2(y)]], p: Pattern) -> Eq[value(what, e1, p), value(what, e2, p)]:
    match p:
        case Hole(x):
            return same(x)
        case Made(c, parts):
            return cong(lambda vs: Tree(c, vs), values_same(what, e1, e2, same, parts))
        case Other(k, parts):
            return cong(lambda vs: what(k)(vs), values_same(what, e1, e2, same, parts))


def values_same(what: What, e1: Env, e2: Env, same: Pi[Nat, lambda y: Eq[e1(y), e2(y)]], ps: Patterns) -> Eq[values(what, e1, ps), values(what, e2, ps)]:
    match ps:
        case NoParts():
            return Refl()
        case Part(p, rest):
            return kid(value_same(what, e1, e2, same, p), values_same(what, e1, e2, same, rest))


def fill_same(what: What, defs: Defs, env: Env, m: Meets(what, env, defs), y: Nat) -> Eq[fill(what, defs, env, y), env(y)]:
    """A solution is what its own free choices are filled up to."""
    match defs, m:
        case (NoDefs(), _):
            return Refl()
        case (Def(x, p, rest), Both(e, more)):
            match same_number(x, y):
                case Yes(Refl()):
                    return trans(value_same(what, lambda z: fill(what, rest, env, z), env, lambda z: fill_same(what, rest, env, more, z), p), sym(e))
                case No(_):
                    return fill_same(what, rest, env, more, y)
