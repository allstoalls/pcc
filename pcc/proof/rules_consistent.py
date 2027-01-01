"""That the kernel's core proves no falsehood.

Every type is read as the terms that belong to it. A free variable that stands
for a type is read as a type without members. Reduction does not change what a
type is read as, and each typing rule leads from terms that belong to their types
to a term that belongs to its type. A closed proof of everything would therefore
belong to a type without members. The type of numbers is read as the terms that
compute to zero or to the successor of such a term, and a recursion belongs to
its type by induction on how its number is read.

How the types of one universe are read is said by a family in a larger universe
of this language, so the argument is made anew for each number of universes. No
single proof can cover all of them, for this language would then prove its own
consistency.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Eq, Exists, List, Nil, No, Pair, Refl, Unit, Tt, Yes, absurd, cong, sym, trans
from pcc.proof.rules_falsity import num_is_no_var, prod_is_no_var, sort_is_no_var
from pcc.proof.rules_erasure import (
    Ext, across, apart_num_prod, apart_num_sort, apart_sort_prod, beta, blocked_num, blocked_prod, blocked_sort, erase,
    ext_products, ext_sorts, ext_subst,
)
from pcc.proof.rules_extensional import same, through, turn
from pcc.proof.rules_fits import (
    Equivalent, ext_fits, fits_ext,
    Fits, Follow, Grow, Same, Small, one_less, fits_subst, larger, small_both, small_left, small_right, small_same, small_then,
)
from pcc.proof.rules_reduction import (
    Alike, Go, Meet, ParApp, ParBeta, Pars, Stay, alike_arg, alike_equal, alike_reduct, alike_same, alike_subst, alike_then, alike_turn,
    num_is_no_prod, num_is_no_sort, par_same, prod_alike, rec_at_succ, rec_at_zero, sort_is_no_prod,
)
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Sort, Subst, Succ, Term, Var, Zero, exts, first, ids, put_in, shift, shift_put_in, step_at, step_body, step_done,
    step_end, step_type, subst, subst_cong, subst_put_in, subst_rename, subst_step_type, subst_subst,
)
from pcc.proof.rules_typing import At, Convert, Here, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, There, Typed
from pcc.proof.runtime import Data, Fn, Level, Nat, Pi, Type, impossible, suc
from pcc.proof.terminate import same_number


# -- reading a type ----------------------------------------------------------


type Less[i: Nat, n: Nat] = Small[suc(i), n]


class Number[t: Term](Data):
    """``t`` computes to a numeral."""


@dataclass(frozen=True)
class IsZero[t: Term](Number[t]):
    is_: Alike[t, Zero()]


@dataclass(frozen=True)
class IsSucc[t: Term](Number[t]):
    before: Term
    is_: Alike[t, Succ(before)]
    number: Number[before]


def number_alike(t: Term, t1: Term, e: Alike[t, t1], h: Number[t]) -> Number[t1]:
    match h:
        case IsZero(is_):
            return IsZero(alike_then(t, alike_turn(e), is_))
        case IsSucc(k, is_, number):
            return IsSucc(k, alike_then(t, alike_turn(e), is_), number)


class Reads[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Data):
    """The terms of type ``a`` are those of ``P``; ``low`` says what the first ``n`` universes hold."""


@dataclass(frozen=True)
class AsVar[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Reads[n, low, a, P]):
    x: Nat
    is_: Alike[a, Var(x)]
    none: Pi[Term, lambda t: Fn[P(t), Empty]]


@dataclass(frozen=True)
class AsSort[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Reads[n, low, a, P]):
    i: Nat
    less: Less[i, n]
    is_: Alike[a, Sort(i)]
    there: Pi[Term, lambda t: Fn[P(t), low(i)(t)]]
    back: Pi[Term, lambda t: Fn[low(i)(t), P(t)]]


@dataclass(frozen=True)
class AsProd[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Reads[n, low, a, P]):
    d: Term
    b: Term
    D: Fn[Term, Type[u]]
    B: Pi[Term, lambda m: Fn[D(m), Term, Type[u]]]
    is_: Alike[a, Prod(d, b)]
    domain: Reads[n, low, d, D]
    result: Pi[Term, lambda m: Pi[D(m), lambda h: Reads[n, low, put_in(b, m), B(m)(h)]]]
    there: Pi[Term, lambda t: Fn[P(t), Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(t, m))]]]]
    back: Pi[Term, lambda t: Fn[Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(t, m))]], P(t)]]


@dataclass(frozen=True)
class AsNum[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Reads[n, low, a, P]):
    is_: Alike[a, Num()]
    there: Pi[Term, lambda t: Fn[P(t), Number[t]]]
    back: Pi[Term, lambda t: Fn[Number[t], P(t)]]


def reads_alike[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, a1: Term, P: Fn[Term, Type[u]], e: Alike[a1, a], r: Reads[n, low, a, P]) -> Reads[n, low, a1, P]:
    match r:
        case AsVar(x, is_, none):
            return AsVar(x, alike_then(a, e, is_), none)
        case AsSort(i, less, is_, there, back):
            return AsSort(i, less, alike_then(a, e, is_), there, back)
        case AsProd(d, b, D, B, is_, domain, result, there, back):
            return AsProd(d, b, D, B, alike_then(a, e, is_), domain, result, there, back)
        case AsNum(is_, there, back):
            return AsNum(alike_then(a, e, is_), there, back)


# -- a type is read in one way -----------------------------------------------


def between(a: Term, a1: Term, p: Term, q: Term, one: Alike[a, p], e: Alike[a, a1], two: Alike[a1, q]) -> Alike[p, q]:
    return alike_then(a, alike_turn(one), alike_then(a1, e, two))


def member_of[u: Level](low: Fn[Nat, Term, Type[u]], i: Nat, j: Nat, t: Term, e: Eq[Sort(i), Sort(j)], m: low(i)(t)) -> low(j)(t):
    match e:
        case Refl():
            return m


def ext_reading[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, a1: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Ext[a, a1], r: Reads[n, low, a, P],
    s: Reads[n, low, a1, Q], t: Term, m: P(t),
) -> Q(t):
    match r, s:
        case (AsVar(_, _, none), _):
            return absurd(none(t)(m))
        case (AsSort(i, _, is1, there, _), AsSort(j, _, is2, _, back)):
            return back(t)(member_of(low, i, j, t, ext_sorts(i, j, across(a, a1, Sort(i), Sort(j), is1, e, is2)), there(t)(m)))
        case (AsSort(i, _, is1, _, _), AsVar(x, is2, _)):
            return absurd(blocked_sort(Var(x), i, Tt(), turn(across(a, a1, Sort(i), Var(x), is1, e, is2))))
        case (AsSort(i, _, is1, _, _), AsProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(apart_sort_prod(i, d, b, across(a, a1, Sort(i), Prod(d, b), is1, e, is2)))
        case (AsProd(d, b, _, _, is1, _, _, _, _), AsVar(x, is2, _)):
            return absurd(blocked_prod(Var(x), d, b, Tt(), turn(across(a, a1, Prod(d, b), Var(x), is1, e, is2))))
        case (AsProd(d, b, _, _, is1, _, _, _, _), AsSort(i, _, is2, _, _)):
            return absurd(apart_sort_prod(i, d, b, turn(across(a, a1, Prod(d, b), Sort(i), is1, e, is2))))
        case (AsProd(d, b, D, B, is1, domain, result, there, _), AsProd(d1, b1, D1, B1, is2, domain1, result1, _, back)):
            match ext_products(d, b, d1, b1, across(a, a1, Prod(d, b), Prod(d1, b1), is1, e, is2)):
                case Both(same_d, same_b):
                    return back(t)(lambda x: lambda h: ext_reading(
                        n, low, put_in(b, x), put_in(b1, x), B(x)(ext_reading(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)),
                        B1(x)(h), ext_subst(lambda y: first(x, y), b, b1, same_b),
                        result(x)(ext_reading(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)), result1(x)(h), App(t, x),
                        there(t)(m)(x)(ext_reading(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)),
                    ))
        case (AsSort(i, _, is1, _, _), AsNum(is2, _, _)):
            return absurd(apart_num_sort(i, turn(across(a, a1, Sort(i), Num(), is1, e, is2))))
        case (AsProd(d, b, _, _, is1, _, _, _, _), AsNum(is2, _, _)):
            return absurd(apart_num_prod(d, b, turn(across(a, a1, Prod(d, b), Num(), is1, e, is2))))
        case (AsNum(is1, _, _), AsVar(x, is2, _)):
            return absurd(blocked_num(Var(x), Tt(), turn(across(a, a1, Num(), Var(x), is1, e, is2))))
        case (AsNum(is1, _, _), AsSort(i, _, is2, _, _)):
            return absurd(apart_num_sort(i, across(a, a1, Num(), Sort(i), is1, e, is2)))
        case (AsNum(is1, _, _), AsProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(apart_num_prod(d, b, across(a, a1, Num(), Prod(d, b), is1, e, is2)))
        case (AsNum(_, there, _), AsNum(_, _, back)):
            return back(t)(there(t)(m))


def same_reading[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, a1: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Alike[a, a1], r: Reads[n, low, a, P],
    s: Reads[n, low, a1, Q], t: Term, m: P(t),
) -> Q(t):
    return ext_reading(n, low, a, a1, P, Q, beta(a, a1, e), r, s, t, m)


# -- what is asked of the smaller universes ----------------------------------


class Stage[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]]](Data):
    """The first ``n`` universes, with what each of them holds."""


@dataclass(frozen=True)
class IsStage[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]]](Stage[n, low]):
    alike: Pi[Nat, lambda i: Pi[Term, lambda a: Pi[Term, lambda a1: Fn[Alike[a, a1], low(i)(a), low(i)(a1)]]]]
    grows: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Small[i, j], Less[j, n], Pi[Term, lambda a: Fn[low(i)(a), low(j)(a)]]]]]
    reads: Pi[Nat, lambda i: Fn[Less[i, n], Pi[Term, lambda a: Fn[low(i)(a), Exists[Fn[Term, Type[u]], lambda P: Reads[n, low, a, P]]]]]]
    variable: Pi[Nat, lambda i: Fn[Less[i, n], Pi[Nat, lambda x: low(i)(Var(x))]]]
    sort: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Less[i, j], Less[j, n], low(j)(Sort(i))]]]
    prod: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Less[i, n], Less[j, n], Pi[Term, lambda d: Pi[Term, lambda b: Pi[
        Fn[Term, Type[u]], lambda D: Fn[
            low(i)(d), Reads[n, low, d, D], Pi[Term, lambda m: Fn[D(m), low(j)(put_in(b, m))]], low(larger(i, j))(Prod(d, b))
        ]
    ]]]]]]
    num: Fn[Less[0, n], low(0)(Num())]


def pars_app[f: Term, f1: Term](m: Term, r: Pars[f, f1]) -> Pars[App(f, m), App(f1, m)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParApp(head, par_same(m)), pars_app(m, tail))


def alike_app[f: Term, f1: Term](m: Term, e: Alike[f, f1]) -> Alike[App(f, m), App(f1, m)]:
    match e:
        case Meet(k, left, right):
            return Meet(App(k, m), pars_app(m, left), pars_app(m, right))


def member_alike[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], a: Term, P: Fn[Term, Type[u]], r: Reads[n, low, a, P], t: Term, t1: Term,
    e: Alike[t, t1], m: P(t),
) -> P(t1):
    """Reduction keeps a term in its type."""
    match r:
        case AsVar(_, _, none):
            return absurd(none(t)(m))
        case AsSort(i, _, _, there, back):
            return back(t1)(stage.alike(i)(t)(t1)(e)(there(t)(m)))
        case AsProd(_, b, _, B, _, _, result, there, back):
            return back(t1)(lambda x: lambda h: member_alike(
                n, low, stage, put_in(b, x), B(x)(h), result(x)(h), App(t, x), App(t1, x), alike_app(x, e), there(t)(m)(x)(h)
            ))
        case AsNum(_, there, back):
            return back(t1)(number_alike(t, t1, e, there(t)(m)))


class AtSort[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, P: Fn[Term, Type[u]]](Data):
    pass


@dataclass(frozen=True)
class IsAtSort[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, P: Fn[Term, Type[u]]](AtSort[n, low, i, P]):
    less: Less[i, n]
    there: Pi[Term, lambda t: Fn[P(t), low(i)(t)]]
    back: Pi[Term, lambda t: Fn[low(i)(t), P(t)]]


def same_sort[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, j: Nat, P: Fn[Term, Type[u]], e: Eq[Sort(i), Sort(j)], less: Less[i, n],
    there: Pi[Term, lambda t: Fn[P(t), low(i)(t)]], back: Pi[Term, lambda t: Fn[low(i)(t), P(t)]],
) -> AtSort[n, low, j, P]:
    match e:
        case Refl():
            return IsAtSort(less, there, back)


def at_sort[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], j: Nat, e: Ext[a, Sort(j)], r: Reads[n, low, a, P]) -> AtSort[
    n, low, j, P
]:
    match r:
        case AsVar(x, is_, _):
            return absurd(blocked_sort(Var(x), j, Tt(), through(erase(a), turn(beta(a, Var(x), is_)), e)))
        case AsSort(i, less, is_, there, back):
            return same_sort(n, low, i, j, P, ext_sorts(i, j, through(erase(a), turn(beta(a, Sort(i), is_)), e)), less, there, back)
        case AsProd(d, b, _, _, is_, _, _, _, _):
            return absurd(apart_sort_prod(j, d, b, through(erase(a), turn(e), beta(a, Prod(d, b), is_))))
        case AsNum(is_, _, _):
            return absurd(apart_num_sort(j, through(erase(a), turn(beta(a, Num(), is_)), e)))


def fits_in[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], a: Term, c: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Fits[a, c],
    r: Reads[n, low, a, P], s: Reads[n, low, c, Q], t: Term, m: P(t),
) -> Q(t):
    """A type that fits another has its members in it."""
    match e, r, s:
        case (Same(alike), _, _):
            return same_reading(n, low, a, c, P, Q, alike, r, s, t, m)
        case (Equivalent(equal), _, _):
            return ext_reading(n, low, a, c, P, Q, equal, r, s, t, m)
        case (Grow(i, j, left, right, small), _, _):
            match at_sort(n, low, a, P, i, left, r), at_sort(n, low, c, Q, j, right, s):
                case (IsAtSort(_, there, _), IsAtSort(less, _, back)):
                    return back(t)(stage.grows(i)(j)(small)(less)(t)(there(t)(m)))
        case (Follow(_, _, _, _, _, _, _, _), AsVar(_, _, none), _):
            return absurd(none(t)(m))
        case (Follow(p, q, _, _, left, _, _, _), AsSort(i, _, is_, _, _), _):
            return absurd(apart_sort_prod(i, p, q, through(erase(a), turn(beta(a, Sort(i), is_)), left)))
        case (Follow(p, q, _, _, left, _, _, _), AsNum(is_, _, _), _):
            return absurd(apart_num_prod(p, q, through(erase(a), turn(beta(a, Num(), is_)), left)))
        case (Follow(_, _, p1, q1, _, right, _, _), AsProd(_, _, _, _, _, _, _, _, _), AsVar(x, is_, _)):
            return absurd(blocked_prod(Var(x), p1, q1, Tt(), through(erase(c), turn(beta(c, Var(x), is_)), right)))
        case (Follow(_, _, p1, q1, _, right, _, _), AsProd(_, _, _, _, _, _, _, _, _), AsSort(i, _, is_, _, _)):
            return absurd(apart_sort_prod(i, p1, q1, through(erase(c), turn(beta(c, Sort(i), is_)), right)))
        case (Follow(_, _, p1, q1, _, right, _, _), AsProd(_, _, _, _, _, _, _, _, _), AsNum(is_, _, _)):
            return absurd(apart_num_prod(p1, q1, through(erase(c), turn(beta(c, Num(), is_)), right)))
        case (
            Follow(p, q, p1, q1, left, right, same_d, more), AsProd(d, b, D, B, is1, domain, result, there, _),
            AsProd(d1, b1, D1, B1, is2, domain1, result1, _, back),
        ):
            match (
                ext_products(d, b, p, q, through(erase(a), turn(beta(a, Prod(d, b), is1)), left)),
                ext_products(p1, q1, d1, b1, through(erase(c), turn(right), beta(c, Prod(d1, b1), is2))),
            ):
                case (Both(one_d, one_b), Both(two_d, two_b)):
                    return back(t)(lambda x: lambda h: fits_in(
                        n, low, stage, put_in(b, x), put_in(b1, x), B(x)(ext_reading(
                            n, low, d1, d, D1, D, turn(through(erase(p), one_d, through(erase(p1), same_d, two_d))), domain1, domain, x, h
                        )), B1(x)(h), fits_subst(lambda y: first(x, y), b, b1, ext_fits(b, q, b1, one_b, fits_ext(q, q1, b1, more, two_b))),
                        result(x)(ext_reading(
                            n, low, d1, d, D1, D, turn(through(erase(p), one_d, through(erase(p1), same_d, two_d))), domain1, domain, x, h
                        )), result1(x)(h), App(t, x), there(t)(m)(x)(ext_reading(
                            n, low, d1, d, D1, D, turn(through(erase(p), one_d, through(erase(p1), same_d, two_d))), domain1, domain, x, h
                        )),
                    ))


# -- the variables given terms -----------------------------------------------


def give(s: Subst, m: Term, x: Nat) -> Term:
    match x:
        case 0:
            return m
        case _:
            return s(x - 1)


def give_step(s: Subst, m: Term, x: Nat) -> Eq[put_in(exts(s, x), m), give(s, m, x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return shift_put_in(s(x - 1), m)


def give_body(s: Subst, m: Term, t: Term) -> Eq[put_in(subst(lambda x: exts(s, x), t), m), subst(lambda x: give(s, m, x), t)]:
    return trans(
        subst_subst(lambda x: first(m, x), lambda x: exts(s, x), t),
        subst_cong(lambda x: put_in(exts(s, x), m), lambda x: give(s, m, x), lambda x: give_step(s, m, x), t),
    )


def give_shifted(s: Subst, m: Term, a: Term, b: Term, e: Eq[a, shift(b)]) -> Eq[subst(lambda x: give(s, m, x), a), subst(s, b)]:
    match e:
        case Refl():
            return subst_rename(lambda x: give(s, m, x), suc, b)


type Member[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, t: Term] = Exists[Fn[Term, Type[u]], lambda P: And[Reads[n, low, a, P], P(t)]]
type Fine[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], ctx: List[Term], s: Subst] = Pi[Nat, lambda x: Pi[Term, lambda a: Fn[
    At[ctx, x, a], Member[n, low, subst(s, a), s(x)]
]]]


def moved[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, b: Term, t: Term, e: Eq[a, b], m: Member[n, low, b, t]) -> Member[n, low, a, t]:
    match e:
        case Refl():
            return m


def fine_more[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], ctx: List[Term], s: Subst, fine: Fine[n, low, ctx, s], d: Term, m: Term, D: Fn[Term, Type[u]],
    r: Reads[n, low, subst(s, d), D], h: D(m), x: Nat, a: Term, at: At[Cons(d, ctx), x, a],
) -> Member[n, low, subst(lambda y: give(s, m, y), a), give(s, m, x)]:
    match x, at:
        case (0, Here(e)):
            return moved(n, low, subst(lambda y: give(s, m, y), a), subst(s, d), m, give_shifted(s, m, a, d, e), Pair(D, Both(r, h)))
        case (_, There(below, at1, e)):
            return moved(
                n, low, subst(lambda y: give(s, m, y), a), subst(s, below), s(x - 1), give_shifted(s, m, a, below, e), fine(x - 1)(below)(at1)
            )


# -- each rule keeps terms in their types ------------------------------------


def AboveSort(n: Nat, a: Term) -> Type:
    match a:
        case Sort(i):
            return Less[i, n]
        case _:
            return Unit


def Within[ctx: List[Term], t: Term](n: Nat, a: Term, d: Typed[ctx, t, a]) -> Type:
    """The derivation speaks of the first ``n`` universes only."""
    match d:
        case OfVar(_):
            return Unit
        case OfSort():
            return AboveSort(n, a)
        case OfProd(i, j, d1, d2, _):
            return And[Less[j, n], And[Within(n, Sort(i), d1), Within(n, Sort(j), d2)]]
        case OfLam(result, i, j, d1, d2, d3, _):
            return And[Within(n, Sort(i), d1), And[Within(n, Sort(j), d2), Within(n, result, d3)]]
        case OfApp(domain, codomain, d1, d2, _):
            return And[Within(n, Prod(domain, codomain), d1), Within(n, domain, d2)]
        case Convert(old, i, d1, _, d2):
            return And[Within(n, old, d1), Within(n, Sort(i), d2)]
        case OfNum():
            return Less[0, n]
        case OfZero():
            return Unit
        case OfSucc(d1):
            return Within(n, Num(), d1)
        case OfRec(level, motive, d1, d2, d3, d4, _, _):
            return And[Within(n, Prod(Num(), Sort(level)), d1), And[Within(n, App(motive, Zero()), d2), And[
                Within(n, step_type(motive), d3), Within(n, Num(), d4)
            ]]]


type InSort[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, t: Term] = And[Less[i, n], low(i)(t)]


def in_sort[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, t: Term, m: Member[n, low, Sort(i), t]) -> InSort[n, low, i, t]:
    match m:
        case Pair(P, Both(r, h)):
            match at_sort(n, low, Sort(i), P, i, same(Sort(i)), r):
                case IsAtSort(less, there, _):
                    return Both(less, there(t)(h))


def less_larger(i: Nat, j: Nat, n: Nat, one: Less[i, n], two: Less[j, n]) -> Less[larger(i, j), n]:
    return small_both(suc(i), suc(j), n, one, two)


def sort_member[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, t: Term, less: Less[i, n], h: low(i)(t)) -> Member[n, low, Sort(i), t]:
    return Pair(lambda x: low(i)(x), Both(AsSort(i, less, alike_same(Sort(i)), lambda x: lambda y: y, lambda x: lambda y: y), h))


def under_give[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], s: Subst, b: Term, j: Nat, m: Term, h: low(j)(subst(lambda x: give(s, m, x), b)),
) -> low(j)(put_in(subst(lambda x: exts(s, x), b), m)):
    return stage.alike(j)(subst(lambda x: give(s, m, x), b))(put_in(subst(lambda x: exts(s, x), b), m))(
        alike_equal(subst(lambda x: give(s, m, x), b), put_in(subst(lambda x: exts(s, x), b), m), sym(give_body(s, m, b)))
    )(h)


def second_part[u: Level, v: Level, A: Type[u], B: Type[v]](x: And[A, B]) -> B:
    match x:
        case Both(_, b):
            return b


def prod_rule[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], s: Subst, a: Term, b: Term, c: Term, i: Nat, j: Nat,
    da: InSort[n, low, i, subst(s, a)],
    db: Pi[Term, lambda m: Pi[Fn[Term, Type[u]], lambda D: Pi[Reads[n, low, subst(s, a), D], lambda r: Pi[D(m), lambda h: InSort[
        n, low, j, subst(lambda x: give(s, m, x), b)
    ]]]]],
    less_j: Less[j, n], e: Eq[c, Sort(larger(i, j))],
) -> Member[n, low, subst(s, c), subst(s, Prod(a, b))]:
    match da, e:
        case (Both(less_i, h), Refl()):
            match stage.reads(i)(less_i)(subst(s, a))(h):
                case Pair(D, r):
                    return sort_member(n, low, larger(i, j), subst(s, Prod(a, b)), less_larger(i, j, n, less_i, less_j), stage.prod(i)(j)(less_i)(less_j)(
                        subst(s, a)
                    )(subst(lambda x: exts(s, x), b))(D)(h)(r)(lambda m: lambda x: under_give(
                        n, low, stage, s, b, j, m, second_part(db(m)(D)(r)(x))
                    )))


def lam_result[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], s: Subst, b: Term, j: Nat, m: Term,
    h: InSort[n, low, j, subst(lambda x: give(s, m, x), b)],
) -> Exists[Fn[Term, Type[u]], lambda P: Reads[n, low, put_in(subst(lambda x: exts(s, x), b), m), P]]:
    match h:
        case Both(less, k):
            return stage.reads(j)(less)(put_in(subst(lambda x: exts(s, x), b), m))(under_give(n, low, stage, s, b, j, m, k))


def the_family[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term](x: Exists[Fn[Term, Type[u]], lambda P: Reads[n, low, a, P]]) -> Fn[Term, Type[u]]:
    match x:
        case Pair(P, _):
            return P


def the_reading[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term](x: Exists[Fn[Term, Type[u]], lambda P: Reads[n, low, a, P]]) -> Reads[
    n, low, a, the_family(x)
]:
    match x:
        case Pair(_, r):
            return r


def beta_back(d: Term, b: Term, s: Subst, m: Term) -> Alike[subst(lambda x: give(s, m, x), b), App(Lam(d, subst(lambda x: exts(s, x), b)), m)]:
    return alike_turn(alike_then(
        put_in(subst(lambda x: exts(s, x), b), m), alike_reduct(App(Lam(d, subst(lambda x: exts(s, x), b)), m), Go(
            ParBeta(par_same(subst(lambda x: exts(s, x), b)), par_same(m)), Stay()
        )), alike_equal(put_in(subst(lambda x: exts(s, x), b), m), subst(lambda x: give(s, m, x), b), give_body(s, m, b)),
    ))


def lam_member[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], s: Subst, a: Term, b: Term, result: Term, m: Term, P: Fn[Term, Type[u]],
    r: Reads[n, low, put_in(subst(lambda x: exts(s, x), result), m), P],
    body: Member[n, low, subst(lambda x: give(s, m, x), result), subst(lambda x: give(s, m, x), b)],
) -> P(App(Lam(subst(s, a), subst(lambda x: exts(s, x), b)), m)):
    match body:
        case Pair(Q, Both(q, h)):
            return member_alike(
                n, low, stage, put_in(subst(lambda x: exts(s, x), result), m), P, r, subst(lambda x: give(s, m, x), b),
                App(Lam(subst(s, a), subst(lambda x: exts(s, x), b)), m), beta_back(subst(s, a), b, s, m), same_reading(
                    n, low, subst(lambda x: give(s, m, x), result), put_in(subst(lambda x: exts(s, x), result), m), Q, P,
                    alike_equal(
                        subst(lambda x: give(s, m, x), result), put_in(subst(lambda x: exts(s, x), result), m), sym(give_body(s, m, result))
                    ), q, r, subst(lambda x: give(s, m, x), b), h,
                ),
            )


def lam_rule[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], s: Subst, a: Term, b: Term, c: Term, result: Term, i: Nat, j: Nat,
    da: InSort[n, low, i, subst(s, a)], e: Eq[c, Prod(a, result)],
    db: Pi[Term, lambda m: Pi[Fn[Term, Type[u]], lambda D: Pi[Reads[n, low, subst(s, a), D], lambda r: Fn[D(m), InSort[
        n, low, j, subst(lambda x: give(s, m, x), result)
    ]]]]],
    body: Pi[Term, lambda m: Pi[Fn[Term, Type[u]], lambda D: Pi[Reads[n, low, subst(s, a), D], lambda r: Fn[D(m), Member[
        n, low, subst(lambda x: give(s, m, x), result), subst(lambda x: give(s, m, x), b)
    ]]]]],
) -> Member[n, low, subst(s, c), subst(s, Lam(a, b))]:
    match da, e:
        case (Both(less, h), Refl()):
            match stage.reads(i)(less)(subst(s, a))(h):
                case Pair(D, r):
                    return Pair(
                        lambda t: Pi[Term, lambda m: Pi[D(m), lambda x: the_family(lam_result(n, low, stage, s, result, j, m, db(m)(D)(r)(x)))(App(t, m))]],
                        Both(AsProd(
                            subst(s, a), subst(lambda x: exts(s, x), result), D,
                            lambda m: lambda x: the_family(lam_result(n, low, stage, s, result, j, m, db(m)(D)(r)(x))), alike_same(subst(s, Prod(a, result))),
                            r, lambda m: lambda x: the_reading(lam_result(n, low, stage, s, result, j, m, db(m)(D)(r)(x))),
                            lambda t: lambda y: y, lambda t: lambda y: y,
                        ), lambda m: lambda x: lam_member(
                            n, low, stage, s, a, b, result, m, the_family(lam_result(n, low, stage, s, result, j, m, db(m)(D)(r)(x))),
                            the_reading(lam_result(n, low, stage, s, result, j, m, db(m)(D)(r)(x))), body(m)(D)(r)(x),
                        )),
                    )


class AtProd[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], d: Term, b: Term, P: Fn[Term, Type[u]]](Data):
    pass


@dataclass(frozen=True)
class IsAtProd[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], d: Term, b: Term, P: Fn[Term, Type[u]]](AtProd[n, low, d, b, P]):
    D: Fn[Term, Type[u]]
    B: Pi[Term, lambda m: Fn[D(m), Term, Type[u]]]
    domain: Reads[n, low, d, D]
    result: Pi[Term, lambda m: Pi[D(m), lambda h: Reads[n, low, put_in(b, m), B(m)(h)]]]
    there: Pi[Term, lambda t: Fn[P(t), Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(t, m))]]]]


def at_prod[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], d: Term, b: Term, e: Alike[a, Prod(d, b)], r: Reads[n, low, a, P],
) -> AtProd[n, low, d, b, P]:
    match r:
        case AsVar(x, is_, _):
            return absurd(prod_is_no_var(d, b, x, alike_then(a, alike_turn(e), is_)))
        case AsSort(i, _, is_, _, _):
            return absurd(sort_is_no_prod(i, d, b, alike_then(a, alike_turn(is_), e)))
        case AsProd(d1, b1, D, B, is_, domain, result, there, _):
            match prod_alike(d1, b1, d, b, alike_then(a, alike_turn(is_), e)):
                case Both(same_d, same_b):
                    return IsAtProd(
                        D, B, reads_alike(n, low, d1, d, D, alike_turn(same_d), domain), lambda m: lambda h: reads_alike(
                            n, low, put_in(b1, m), put_in(b, m), B(m)(h), alike_turn(alike_subst(lambda x: first(m, x), b1, b, same_b)), result(m)(h)
                        ), there,
                    )
        case AsNum(is_, _, _):
            return absurd(num_is_no_prod(d, b, alike_then(a, alike_turn(is_), e)))


def app_rule[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], s: Subst, f: Term, m: Term, c: Term, d: Term, b: Term, e: Eq[c, put_in(b, m)],
    fn: Member[n, low, subst(s, Prod(d, b)), subst(s, f)], arg: Member[n, low, subst(s, d), subst(s, m)],
) -> Member[n, low, subst(s, c), subst(s, App(f, m))]:
    match e, fn, arg:
        case (Refl(), Pair(P, Both(r, h)), Pair(Q, Both(q, k))):
            match at_prod(n, low, subst(s, Prod(d, b)), P, subst(s, d), subst(lambda x: exts(s, x), b), alike_same(subst(s, Prod(d, b))), r):
                case IsAtProd(D, B, domain, result, there):
                    return moved(
                        n, low, subst(s, put_in(b, m)), put_in(subst(lambda x: exts(s, x), b), subst(s, m)), App(subst(s, f), subst(s, m)),
                        subst_put_in(s, b, m), Pair(
                            B(subst(s, m))(same_reading(n, low, subst(s, d), subst(s, d), Q, D, alike_same(subst(s, d)), q, domain, subst(s, m), k)), Both(
                                result(subst(s, m))(same_reading(
                                    n, low, subst(s, d), subst(s, d), Q, D, alike_same(subst(s, d)), q, domain, subst(s, m), k
                                )), there(subst(s, f))(h)(subst(s, m))(same_reading(
                                    n, low, subst(s, d), subst(s, d), Q, D, alike_same(subst(s, d)), q, domain, subst(s, m), k
                                )),
                            )
                        ),
                    )


def convert_rule[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], s: Subst, t: Term, old: Term, c: Term, i: Nat, fits: Fits[old, c],
    typed: Member[n, low, subst(s, old), subst(s, t)], sort: InSort[n, low, i, subst(s, c)],
) -> Member[n, low, subst(s, c), subst(s, t)]:
    match typed, sort:
        case (Pair(P, Both(r, h)), Both(less, k)):
            match stage.reads(i)(less)(subst(s, c))(k):
                case Pair(Q, q):
                    return Pair(Q, Both(q, fits_in(n, low, stage, subst(s, old), subst(s, c), P, Q, fits_subst(s, old, c, fits), r, q, subst(s, t), h)))


class AtNum[u: Level, P: Fn[Term, Type[u]]](Data):
    pass


@dataclass(frozen=True)
class IsAtNum[u: Level, P: Fn[Term, Type[u]]](AtNum[P]):
    there: Pi[Term, lambda t: Fn[P(t), Number[t]]]
    back: Pi[Term, lambda t: Fn[Number[t], P(t)]]


def at_num[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], e: Alike[a, Num()], r: Reads[n, low, a, P]) -> AtNum[P]:
    match r:
        case AsVar(x, is_, _):
            return absurd(num_is_no_var(x, alike_then(a, alike_turn(e), is_)))
        case AsSort(i, _, is_, _, _):
            return absurd(num_is_no_sort(i, alike_then(a, alike_turn(e), is_)))
        case AsProd(d, b, _, _, is_, _, _, _, _):
            return absurd(num_is_no_prod(d, b, alike_then(a, alike_turn(e), is_)))
        case AsNum(_, there, back):
            return IsAtNum(there, back)


def num_member[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], t: Term, h: Number[t]) -> Member[n, low, Num(), t]:
    return Pair(lambda x: Number[x], Both(AsNum(alike_same(Num()), lambda x: lambda y: y, lambda x: lambda y: y), h))


def succ_rule[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], t: Term, m: Member[n, low, Num(), t]) -> Member[n, low, Num(), Succ(t)]:
    match m:
        case Pair(P, Both(r, h)):
            match at_num(n, low, Num(), P, alike_same(Num()), r):
                case IsAtNum(there, _):
                    return num_member(n, low, Succ(t), IsSucc(t, alike_same(Succ(t)), there(t)(h)))


def rec_first[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], p: Term, z: Term, st: Term, t: Term, is_: Alike[t, Zero()],
    zero: Member[n, low, App(p, Zero()), z],
) -> Member[n, low, App(p, t), Rec(p, z, st, t)]:
    match zero:
        case Pair(P, Both(r, h)):
            return Pair(P, Both(
                reads_alike(n, low, App(p, Zero()), App(p, t), P, alike_arg(p, is_), r),
                member_alike(n, low, stage, App(p, Zero()), P, r, z, Rec(p, z, st, t), alike_turn(rec_at_zero(p, z, st, t, is_)), h),
            ))


def rec_result[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], p: Term, z: Term, st: Term, t: Term, before: Term, is_: Alike[t, Succ(before)],
    D: Fn[Term, Type[u]], B: Pi[Term, lambda m: Fn[D(m), Term, Type[u]]],
    result: Pi[Term, lambda m: Pi[D(m), lambda h: Reads[n, low, put_in(step_end(p, before), m), B(m)(h)]]],
    apply: Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(App(st, before), m))]], arg: D(Rec(p, z, st, before)),
) -> Member[n, low, App(p, t), Rec(p, z, st, t)]:
    return Pair(B(Rec(p, z, st, before))(arg), Both(
        reads_alike(
            n, low, put_in(step_end(p, before), Rec(p, z, st, before)), App(p, t), B(Rec(p, z, st, before))(arg),
            alike_then(App(p, Succ(before)), alike_arg(p, is_), alike_equal(
                App(p, Succ(before)), put_in(step_end(p, before), Rec(p, z, st, before)), sym(step_done(p, before, Rec(p, z, st, before)))
            )), result(Rec(p, z, st, before))(arg),
        ),
        member_alike(
            n, low, stage, put_in(step_end(p, before), Rec(p, z, st, before)), B(Rec(p, z, st, before))(arg), result(Rec(p, z, st, before))(arg),
            App(App(st, before), Rec(p, z, st, before)), Rec(p, z, st, t), alike_turn(rec_at_succ(p, z, st, t, before, is_)),
            apply(Rec(p, z, st, before))(arg),
        ),
    ))


def rec_apply[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], p: Term, z: Term, st: Term, t: Term, before: Term, is_: Alike[t, Succ(before)],
    P: Fn[Term, Type[u]], r: Reads[n, low, Prod(App(p, before), step_end(p, before)), P], h: P(App(st, before)),
    rec: Member[n, low, App(p, before), Rec(p, z, st, before)],
) -> Member[n, low, App(p, t), Rec(p, z, st, t)]:
    match rec:
        case Pair(Q, Both(q, k)):
            match at_prod(
                n, low, Prod(App(p, before), step_end(p, before)), P, App(p, before), step_end(p, before),
                alike_same(Prod(App(p, before), step_end(p, before))), r,
            ):
                case IsAtProd(D, B, domain, result, there):
                    return rec_result(
                        n, low, stage, p, z, st, t, before, is_, D, B, result, there(App(st, before))(h),
                        same_reading(n, low, App(p, before), App(p, before), Q, D, alike_same(App(p, before)), q, domain, Rec(p, z, st, before), k),
                    )


def rec_next[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], p: Term, z: Term, st: Term, t: Term, before: Term, is_: Alike[t, Succ(before)],
    step: Member[n, low, step_type(p), st], number: Number[before], rec: Member[n, low, App(p, before), Rec(p, z, st, before)],
) -> Member[n, low, App(p, t), Rec(p, z, st, t)]:
    """The step takes the recursion over a number to the recursion over its successor."""
    match step:
        case Pair(P, Both(r, h)):
            match at_prod(n, low, step_type(p), P, Num(), step_body(p), alike_same(step_type(p)), r):
                case IsAtProd(D, B, domain, result, there):
                    match at_num(n, low, Num(), D, alike_same(Num()), domain):
                        case IsAtNum(_, back):
                            return rec_apply(
                                n, low, stage, p, z, st, t, before, is_, B(before)(back(before)(number)), reads_alike(
                                    n, low, put_in(step_body(p), before), Prod(App(p, before), step_end(p, before)), B(before)(back(before)(number)),
                                    alike_equal(Prod(App(p, before), step_end(p, before)), put_in(step_body(p), before), sym(step_at(p, before))),
                                    result(before)(back(before)(number)),
                                ), there(st)(h)(before)(back(before)(number)), rec,
                            )


def rec_member[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], p: Term, z: Term, st: Term, t: Term, zero: Member[n, low, App(p, Zero()), z],
    step: Member[n, low, step_type(p), st], number: Number[t],
) -> Member[n, low, App(p, t), Rec(p, z, st, t)]:
    """A recursion belongs to what its motive gives for the number, by induction on how the number is read."""
    match number:
        case IsZero(is_):
            return rec_first(n, low, stage, p, z, st, t, is_, zero)
        case IsSucc(before, is_, more):
            return rec_next(n, low, stage, p, z, st, t, before, is_, step, more, rec_member(n, low, stage, p, z, st, before, zero, step, more))


def rec_rule[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], s: Subst, p: Term, z: Term, st: Term, k: Term, c: Term, e: Eq[c, App(p, k)],
    zero: Member[n, low, App(subst(s, p), Zero()), subst(s, z)], step: Member[n, low, subst(s, step_type(p)), subst(s, st)],
    number: Member[n, low, Num(), subst(s, k)],
) -> Member[n, low, subst(s, c), subst(s, Rec(p, z, st, k))]:
    match e, number:
        case (Refl(), Pair(P, Both(r, h))):
            match at_num(n, low, Num(), P, alike_same(Num()), r):
                case IsAtNum(there, _):
                    return rec_member(
                        n, low, stage, subst(s, p), subst(s, z), subst(s, st), subst(s, k), zero,
                        moved(n, low, step_type(subst(s, p)), subst(s, step_type(p)), subst(s, st), sym(subst_step_type(s, p)), step),
                        there(subst(s, k))(h),
                    )


def sound[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], ctx: List[Term], t: Term, a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d), s: Subst,
    fine: Fine[n, low, ctx, s],
) -> Member[n, low, subst(s, a), subst(s, t)]:
    """A typed term belongs to its type, whatever fitting terms its variables stand for."""
    match t, d, ok:
        case (Var(x), OfVar(at), _):
            return fine(x)(a)(at)
        case (Sort(i), OfSort(), _):
            return sort_member(n, low, suc(i), Sort(i), ok, stage.sort(i)(suc(i))(small_same(suc(i)))(ok))
        case (Prod(x, b), OfProd(i, j, d1, d2, e), Both(less, Both(ok1, ok2))):
            return prod_rule(
                n, low, stage, s, x, b, a, i, j, in_sort(n, low, i, subst(s, x), sound(n, low, stage, ctx, x, Sort(i), d1, ok1, s, fine)),
                lambda m: lambda D: lambda r: lambda h: in_sort(n, low, j, subst(lambda y: give(s, m, y), b), sound(
                    n, low, stage, Cons(x, ctx), b, Sort(j), d2, ok2, lambda y: give(s, m, y), lambda k: lambda v: lambda at: fine_more(n, low, ctx, s, fine, x, m, D, r, h, k, v, at)
                )), less, e,
            )
        case (Lam(x, b), OfLam(result, i, j, d1, d2, d3, e), Both(ok1, Both(ok2, ok3))):
            return lam_rule(
                n, low, stage, s, x, b, a, result, i, j,
                in_sort(n, low, i, subst(s, x), sound(n, low, stage, ctx, x, Sort(i), d1, ok1, s, fine)), e,
                lambda m: lambda D: lambda r: lambda h: in_sort(n, low, j, subst(lambda y: give(s, m, y), result), sound(
                    n, low, stage, Cons(x, ctx), result, Sort(j), d2, ok2, lambda y: give(s, m, y), lambda k: lambda v: lambda at: fine_more(n, low, ctx, s, fine, x, m, D, r, h, k, v, at)
                )), lambda m: lambda D: lambda r: lambda h: sound(
                    n, low, stage, Cons(x, ctx), b, result, d3, ok3, lambda y: give(s, m, y), lambda k: lambda v: lambda at: fine_more(n, low, ctx, s, fine, x, m, D, r, h, k, v, at)
                ),
            )
        case (App(f, m), OfApp(x, b, d1, d2, e), Both(ok1, ok2)):
            return app_rule(
                n, low, s, f, m, a, x, b, e, sound(n, low, stage, ctx, f, Prod(x, b), d1, ok1, s, fine), sound(n, low, stage, ctx, m, x, d2, ok2, s, fine)
            )
        case (_, Convert(old, i, d1, fits, d2), Both(ok1, ok2)):
            return convert_rule(
                n, low, stage, s, t, old, a, i, fits, sound(n, low, stage, ctx, t, old, d1, ok1, s, fine),
                in_sort(n, low, i, subst(s, a), sound(n, low, stage, ctx, a, Sort(i), d2, ok2, s, fine)),
            )
        case (Num(), OfNum(), _):
            return sort_member(n, low, 0, Num(), ok, stage.num(ok))
        case (Zero(), OfZero(), _):
            return num_member(n, low, Zero(), IsZero(alike_same(Zero())))
        case (Succ(k), OfSucc(d1), _):
            return succ_rule(n, low, subst(s, k), sound(n, low, stage, ctx, k, Num(), d1, ok, s, fine))
        case (Rec(p, z, st, k), OfRec(_, _, _, d2, d3, d4, Refl(), e), Both(_, Both(ok2, Both(ok3, ok4)))):
            return rec_rule(
                n, low, stage, s, p, z, st, k, a, e, sound(n, low, stage, ctx, z, App(p, Zero()), d2, ok2, s, fine),
                sound(n, low, stage, ctx, st, step_type(p), d3, ok3, s, fine), sound(n, low, stage, ctx, k, Num(), d4, ok4, s, fine),
            )


# -- one universe more -------------------------------------------------------


def none_less(i: Nat, e: Less[i, 0]) -> Empty:
    return impossible(e)


def less_apart(i: Nat, n: Nat, less: Less[i, suc(n)], apart: Fn[Eq[i, n], Empty]) -> Less[i, n]:
    match i, n:
        case (0, 0):
            return absurd(apart(Refl()))
        case (0, _):
            return Refl()
        case (_, 0):
            return absurd(none_less(i - 1, one_less(i, 0, less)))
        case (_, _):
            return cong(suc, less_apart(i - 1, n - 1, one_less(larger(i, n), n, less), lambda e: apart(cong(suc, e))))


def small_next(n: Nat) -> Small[n, suc(n)]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong(suc, small_next(n - 1))


def less_more(i: Nat, n: Nat, less: Less[i, n]) -> Less[i, suc(n)]:
    return small_then(suc(i), n, suc(n), less, small_next(n))


def less_not_same(n: Nat, less: Less[n, n]) -> Empty:
    match n:
        case 0:
            return none_less(0, less)
        case _:
            return less_not_same(n - 1, one_less(larger(n, n - 1), n - 1, less))


type Readable[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term] = Exists[Fn[Term, Type[u]], lambda P: Reads[n, low, a, P]]


def raised_at[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term, d: Dec[Eq[i, n]]) -> Type[u + 1]:
    match d:
        case Yes(_):
            return Readable[n, low, a]
        case No(_):
            return low(i)(a)


def raised[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term) -> Type[u + 1]:
    """The next universe holds every type that can be read with those before it."""
    return raised_at(n, low, i, a, same_number(i, n))


def top_in[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term, e: Eq[i, n], h: Readable[n, low, a]) -> raised(n, low, i, a):
    match same_number(i, n):
        case Yes(_):
            return h
        case No(apart):
            return absurd(apart(e))


def low_in[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term, apart: Fn[Eq[i, n], Empty], h: low(i)(a)) -> raised(n, low, i, a):
    match same_number(i, n):
        case Yes(e):
            return absurd(apart(e))
        case No(_):
            return h


def low_out[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term, apart: Fn[Eq[i, n], Empty], h: raised(n, low, i, a)) -> low(i)(a):
    match same_number(i, n):
        case Yes(e):
            return absurd(apart(e))
        case No(_):
            return h


def not_top(i: Nat, n: Nat, less: Less[i, n], e: Eq[i, n]) -> Empty:
    match e:
        case Refl():
            return less_not_same(i, less)


def readable[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], i: Nat, a: Term, less: Less[i, suc(n)], h: raised(n, low, i, a)) -> Readable[
    n, low, a
]:
    match same_number(i, n):
        case Yes(_):
            return h
        case No(apart):
            return stage.reads(i)(less_apart(i, n, less, apart))(a)(h)


def lifted[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], r: Reads[n, low, a, P]) -> Reads[
    suc(n), lambda i: lambda t: raised(n, low, i, t), a, P
]:
    match r:
        case AsVar(x, is_, none):
            return AsVar(x, is_, none)
        case AsSort(i, less, is_, there, back):
            return AsSort(
                i, less_more(i, n, less), is_, lambda t: lambda h: low_in(n, low, i, t, lambda e: not_top(i, n, less, e), there(t)(h)),
                lambda t: lambda h: back(t)(low_out(n, low, i, t, lambda e: not_top(i, n, less, e), h)),
            )
        case AsProd(d, b, D, B, is_, domain, result, there, back):
            return AsProd(
                d, b, D, B, is_, lifted(n, low, d, D, domain), lambda m: lambda h: lifted(n, low, put_in(b, m), B(m)(h), result(m)(h)), there, back
            )
        case AsNum(is_, there, back):
            return AsNum(is_, there, back)


# -- the next stage ----------------------------------------------------------


def next_alike[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], i: Nat, a: Term, a1: Term, e: Alike[a, a1], h: raised(n, low, i, a),
) -> raised(n, low, i, a1):
    match same_number(i, n):
        case Yes(_):
            match h:
                case Pair(P, r):
                    return Pair(P, reads_alike(n, low, a, a1, P, alike_turn(e), r))
        case No(_):
            return stage.alike(i)(a)(a1)(e)(h)


def next_grows[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], i: Nat, j: Nat, small: Small[i, j], less: Less[j, suc(n)], a: Term,
    h: raised(n, low, i, a),
) -> raised(n, low, j, a):
    match same_number(j, n):
        case Yes(_):
            return readable(n, low, stage, i, a, small_then(suc(i), suc(j), suc(n), cong(suc, small), less), h)
        case No(apart):
            return stage.grows(i)(j)(small)(less_apart(j, n, less, apart))(a)(low_out(n, low, i, a, lambda e: not_top(
                i, n, small_then(suc(i), suc(j), n, cong(suc, small), less_apart(j, n, less, apart)), e
            ), h))


def next_reads[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], i: Nat, less: Less[i, suc(n)], a: Term, h: raised(n, low, i, a),
) -> Readable[suc(n), lambda k: lambda t: raised(n, low, k, t), a]:
    match readable(n, low, stage, i, a, less, h):
        case Pair(P, r):
            return Pair(P, lifted(n, low, a, P, r))


def nobody(t: Term) -> Type:
    return Empty


def next_variable[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], i: Nat, less: Less[i, suc(n)], x: Nat) -> raised(
    n, low, i, Var(x)
):
    match same_number(i, n):
        case Yes(_):
            return Pair(lambda t: nobody(t), AsVar(x, alike_same(Var(x)), lambda t: lambda h: h))
        case No(apart):
            return stage.variable(i)(less_apart(i, n, less, apart))(x)


def less_equal(i: Nat, j: Nat, n: Nat, less: Less[i, j], e: Eq[j, n]) -> Less[i, n]:
    match e:
        case Refl():
            return less


def next_sort[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], i: Nat, j: Nat, less: Less[i, j], top: Less[j, suc(n)],
) -> raised(n, low, j, Sort(i)):
    match same_number(j, n):
        case Yes(e):
            return Pair(lambda t: low(i)(t), AsSort(i, less_equal(i, j, n, less, e), alike_same(Sort(i)), lambda t: lambda h: h, lambda t: lambda h: h))
        case No(apart):
            return stage.sort(i)(j)(less)(less_apart(j, n, top, apart))


def larger_turn(i: Nat, j: Nat) -> Eq[larger(i, j), larger(j, i)]:
    match i, j:
        case (0, 0):
            return Refl()
        case (0, _):
            return Refl()
        case (_, 0):
            return Refl()
        case (_, _):
            return cong(suc, larger_turn(i - 1, j - 1))


def left_top(i: Nat, j: Nat, n: Nat, less: Less[j, suc(n)], e: Eq[i, n]) -> Eq[larger(i, j), n]:
    match e:
        case Refl():
            return trans(larger_turn(i, j), one_less(larger(j, i), i, less))


def right_top(i: Nat, j: Nat, n: Nat, less: Less[i, suc(n)], e: Eq[j, n]) -> Eq[larger(i, j), n]:
    match e:
        case Refl():
            return one_less(larger(i, j), j, less)


def into[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], d: Term, D: Fn[Term, Type[u + 1]], D0: Fn[Term, Type[u]],
    r: Reads[suc(n), lambda k: lambda t: raised(n, low, k, t), d, D], r0: Reads[n, low, d, D0], m: Term, h: D0(m),
) -> D(m):
    return same_reading(suc(n), lambda k: lambda t: raised(n, low, k, t), d, d, lambda t: D0(t), D, alike_same(d), lifted(n, low, d, D0, r0), r, m, h)


def next_prod[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], i: Nat, j: Nat, less_i: Less[i, suc(n)], less_j: Less[j, suc(n)], d: Term, b: Term,
    D: Fn[Term, Type[u + 1]], hd: raised(n, low, i, d), r: Reads[suc(n), lambda k: lambda t: raised(n, low, k, t), d, D],
    hb: Pi[Term, lambda m: Fn[D(m), raised(n, low, j, put_in(b, m))]],
) -> raised(n, low, larger(i, j), Prod(d, b)):
    match same_number(larger(i, j), n):
        case Yes(_):
            match readable(n, low, stage, i, d, less_i, hd):
                case Pair(D0, r0):
                    return Pair(
                        lambda t: Pi[Term, lambda m: Pi[D0(m), lambda h: the_family(
                            readable(n, low, stage, j, put_in(b, m), less_j, hb(m)(into(n, low, d, D, D0, r, r0, m, h)))
                        )(App(t, m))]], AsProd(
                            d, b, D0, lambda m: lambda h: the_family(
                                readable(n, low, stage, j, put_in(b, m), less_j, hb(m)(into(n, low, d, D, D0, r, r0, m, h)))
                            ), alike_same(Prod(d, b)), r0, lambda m: lambda h: the_reading(
                                readable(n, low, stage, j, put_in(b, m), less_j, hb(m)(into(n, low, d, D, D0, r, r0, m, h)))
                            ), lambda t: lambda y: y, lambda t: lambda y: y,
                        )
                    )
        case No(apart):
            match stage.reads(i)(less_apart(i, n, less_i, lambda e: apart(left_top(i, j, n, less_j, e))))(d)(
                low_out(n, low, i, d, lambda e: apart(left_top(i, j, n, less_j, e)), hd)
            ):
                case Pair(D0, r0):
                    return stage.prod(i)(j)(less_apart(i, n, less_i, lambda e: apart(left_top(i, j, n, less_j, e))))(
                        less_apart(j, n, less_j, lambda e: apart(right_top(i, j, n, less_i, e)))
                    )(d)(b)(D0)(low_out(n, low, i, d, lambda e: apart(left_top(i, j, n, less_j, e)), hd))(r0)(lambda m: lambda h: low_out(
                        n, low, j, put_in(b, m), lambda e: apart(right_top(i, j, n, less_i, e)), hb(m)(into(n, low, d, D, D0, r, r0, m, h))
                    ))


def next_num[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], less: Less[0, suc(n)]) -> raised(n, low, 0, Num()):
    match same_number(0, n):
        case Yes(_):
            return Pair(lambda t: Number[t], AsNum(alike_same(Num()), lambda t: lambda h: h, lambda t: lambda h: h))
        case No(apart):
            return stage.num(less_apart(0, n, less, apart))


def next_stage[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low]) -> Stage[suc(n), lambda i: lambda a: raised(n, low, i, a)]:
    return IsStage(
        lambda i: lambda a: lambda a1: lambda e: lambda h: next_alike(n, low, stage, i, a, a1, e, h),
        lambda i: lambda j: lambda small: lambda less: lambda a: lambda h: next_grows(n, low, stage, i, j, small, less, a, h),
        lambda i: lambda less: lambda a: lambda h: next_reads(n, low, stage, i, less, a, h),
        lambda i: lambda less: lambda x: next_variable(n, low, stage, i, less, x),
        lambda i: lambda j: lambda less: lambda top: next_sort(n, low, stage, i, j, less, top),
        lambda i: lambda j: lambda less_i: lambda less_j: lambda d: lambda b: lambda D: lambda hd: lambda r: lambda hb: next_prod(
            n, low, stage, i, j, less_i, less_j, d, b, D, hd, r, hb
        ),
        lambda less: next_num(n, low, stage, less),
    )


def holds_nothing(i: Nat, a: Term) -> Type:
    return Empty


def stage_0() -> Stage[0, lambda i: lambda a: holds_nothing(i, a)]:
    return IsStage(
        lambda i: lambda a: lambda a1: lambda e: lambda h: h, lambda i: lambda j: lambda small: lambda less: lambda a: lambda h: h,
        lambda i: lambda less: absurd(none_less(i, less)), lambda i: lambda less: absurd(none_less(i, less)),
        lambda i: lambda j: lambda less: lambda top: absurd(none_less(j, top)), lambda i: lambda j: lambda less: absurd(none_less(i, less)),
        lambda less: absurd(none_less(0, less)),
    )


# -- consistency -------------------------------------------------------------


def var_is_empty[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], x: Nat, e: Alike[a, Var(x)], r: Reads[n, low, a, P], t: Term, h: P(t),
) -> Empty:
    match r:
        case AsVar(_, _, none):
            return none(t)(h)
        case AsSort(i, _, is_, _, _):
            return sort_is_no_var(i, x, alike_then(a, alike_turn(is_), e))
        case AsProd(d, b, _, _, is_, _, _, _, _):
            return prod_is_no_var(d, b, x, alike_then(a, alike_turn(is_), e))
        case AsNum(is_, _, _):
            return num_is_no_var(x, alike_then(a, alike_turn(is_), e))


def no_variables[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], x: Nat, a: Term, at: At[Nil(), x, a]) -> Member[n, low, subst(ids, a), Var(x)]:
    return impossible(at)


def nothing_proves_all[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], less: Less[0, n], t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))],
    ok: Within(n, Prod(Sort(0), Var(0)), d),
) -> Empty:
    """No closed term belongs to every type."""
    match sound(n, low, stage, Nil(), t, Prod(Sort(0), Var(0)), d, ok, ids, lambda x: lambda a: lambda at: no_variables(n, low, x, a, at)):
        case Pair(P, Both(r, h)):
            match at_prod(n, low, Prod(Sort(0), Var(0)), P, Sort(0), Var(0), alike_same(Prod(Sort(0), Var(0))), r):
                case IsAtProd(D, B, domain, result, there):
                    match at_sort(n, low, Sort(0), D, 0, same(Sort(0)), domain):
                        case IsAtSort(_, _, back):
                            return var_is_empty(
                                n, low, Var(0), B(Var(0))(back(Var(0))(stage.variable(0)(less)(0))), 0, alike_same(Var(0)),
                                result(Var(0))(back(Var(0))(stage.variable(0)(less)(0))), App(subst(ids, t), Var(0)),
                                there(subst(ids, t))(h)(Var(0))(back(Var(0))(stage.variable(0)(less)(0))),
                            )


# -- every derivation speaks of finitely many universes ----------------------


def above_more(n: Nat, m: Nat, small: Small[n, m], a: Term, ok: AboveSort(n, a)) -> AboveSort(m, a):
    match a:
        case Sort(i):
            return small_then(suc(i), n, m, ok, small)
        case Var(_):
            return Tt()
        case Prod(_, _):
            return Tt()
        case Lam(_, _):
            return Tt()
        case App(_, _):
            return Tt()
        case Num():
            return Tt()
        case Zero():
            return Tt()
        case Succ(_):
            return Tt()
        case Rec(_, _, _, _):
            return Tt()


def within_more[ctx: List[Term], t: Term](n: Nat, m: Nat, small: Small[n, m], a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Within(m, a, d):
    match d, ok:
        case (OfVar(_), _):
            return Tt()
        case (OfSort(), _):
            return above_more(n, m, small, a, ok)
        case (OfProd(i, j, d1, d2, _), Both(less, Both(ok1, ok2))):
            return Both(small_then(suc(j), n, m, less, small), Both(within_more(n, m, small, Sort(i), d1, ok1), within_more(n, m, small, Sort(j), d2, ok2)))
        case (OfLam(result, i, j, d1, d2, d3, _), Both(ok1, Both(ok2, ok3))):
            return Both(within_more(n, m, small, Sort(i), d1, ok1), Both(
                within_more(n, m, small, Sort(j), d2, ok2), within_more(n, m, small, result, d3, ok3)
            ))
        case (OfApp(domain, codomain, d1, d2, _), Both(ok1, ok2)):
            return Both(within_more(n, m, small, Prod(domain, codomain), d1, ok1), within_more(n, m, small, domain, d2, ok2))
        case (Convert(old, i, d1, _, d2), Both(ok1, ok2)):
            return Both(within_more(n, m, small, old, d1, ok1), within_more(n, m, small, Sort(i), d2, ok2))
        case (OfNum(), _):
            return small_then(suc(0), n, m, ok, small)
        case (OfZero(), _):
            return Tt()
        case (OfSucc(d1), _):
            return within_more(n, m, small, Num(), d1, ok)
        case (OfRec(level, motive, d1, d2, d3, d4, _, _), Both(ok1, Both(ok2, Both(ok3, ok4)))):
            return Both(within_more(n, m, small, Prod(Num(), Sort(level)), d1, ok1), Both(
                within_more(n, m, small, App(motive, Zero()), d2, ok2),
                Both(within_more(n, m, small, step_type(motive), d3, ok3), within_more(n, m, small, Num(), d4, ok4)),
            ))


def sort_height(a: Term) -> Nat:
    match a:
        case Sort(i):
            return suc(i)
        case _:
            return 0


def height[ctx: List[Term], t: Term](a: Term, d: Typed[ctx, t, a]) -> Nat:
    """How many universes the derivation speaks of."""
    match d:
        case OfVar(_):
            return 0
        case OfSort():
            return sort_height(a)
        case OfProd(i, j, d1, d2, _):
            return larger(suc(j), larger(height(Sort(i), d1), height(Sort(j), d2)))
        case OfLam(result, i, j, d1, d2, d3, _):
            return larger(height(Sort(i), d1), larger(height(Sort(j), d2), height(result, d3)))
        case OfApp(domain, codomain, d1, d2, _):
            return larger(height(Prod(domain, codomain), d1), height(domain, d2))
        case Convert(old, i, d1, _, d2):
            return larger(height(old, d1), height(Sort(i), d2))
        case OfNum():
            return suc(0)
        case OfZero():
            return 0
        case OfSucc(d1):
            return height(Num(), d1)
        case OfRec(level, motive, d1, d2, d3, d4, _, _):
            return larger(height(Prod(Num(), Sort(level)), d1), larger(height(App(motive, Zero()), d2), larger(
                height(step_type(motive), d3), height(Num(), d4)
            )))


def above_height(a: Term) -> AboveSort(sort_height(a), a):
    match a:
        case Sort(i):
            return small_same(suc(i))
        case Var(_):
            return Tt()
        case Prod(_, _):
            return Tt()
        case Lam(_, _):
            return Tt()
        case App(_, _):
            return Tt()
        case Num():
            return Tt()
        case Zero():
            return Tt()
        case Succ(_):
            return Tt()
        case Rec(_, _, _, _):
            return Tt()


def in_left[ctx: List[Term], t: Term](k: Nat, a: Term, d: Typed[ctx, t, a], ok: Within(height(a, d), a, d)) -> Within(larger(height(a, d), k), a, d):
    return within_more(height(a, d), larger(height(a, d), k), small_left(height(a, d), k), a, d, ok)


def in_right[ctx: List[Term], t: Term](k: Nat, n: Nat, a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Within(larger(k, n), a, d):
    return within_more(n, larger(k, n), small_right(k, n), a, d, ok)


def within_height[ctx: List[Term], t: Term](a: Term, d: Typed[ctx, t, a]) -> Within(height(a, d), a, d):
    match d:
        case OfVar(_):
            return Tt()
        case OfSort():
            return above_height(a)
        case OfProd(i, j, d1, d2, _):
            return Both(small_left(suc(j), larger(height(Sort(i), d1), height(Sort(j), d2))), Both(
                in_right(suc(j), larger(height(Sort(i), d1), height(Sort(j), d2)), Sort(i), d1, in_left(
                    height(Sort(j), d2), Sort(i), d1, within_height(Sort(i), d1)
                )), in_right(suc(j), larger(height(Sort(i), d1), height(Sort(j), d2)), Sort(j), d2, in_right(
                    height(Sort(i), d1), height(Sort(j), d2), Sort(j), d2, within_height(Sort(j), d2)
                )),
            ))
        case OfLam(result, i, j, d1, d2, d3, _):
            return Both(in_left(larger(height(Sort(j), d2), height(result, d3)), Sort(i), d1, within_height(Sort(i), d1)), Both(
                in_right(height(Sort(i), d1), larger(height(Sort(j), d2), height(result, d3)), Sort(j), d2, in_left(
                    height(result, d3), Sort(j), d2, within_height(Sort(j), d2)
                )), in_right(height(Sort(i), d1), larger(height(Sort(j), d2), height(result, d3)), result, d3, in_right(
                    height(Sort(j), d2), height(result, d3), result, d3, within_height(result, d3)
                )),
            ))
        case OfApp(domain, codomain, d1, d2, _):
            return Both(
                in_left(height(domain, d2), Prod(domain, codomain), d1, within_height(Prod(domain, codomain), d1)),
                in_right(height(Prod(domain, codomain), d1), height(domain, d2), domain, d2, within_height(domain, d2)),
            )
        case Convert(old, i, d1, _, d2):
            return Both(
                in_left(height(Sort(i), d2), old, d1, within_height(old, d1)),
                in_right(height(old, d1), height(Sort(i), d2), Sort(i), d2, within_height(Sort(i), d2)),
            )
        case OfNum():
            return small_same(suc(0))
        case OfZero():
            return Tt()
        case OfSucc(d1):
            return within_height(Num(), d1)
        case OfRec(level, motive, d1, d2, d3, d4, _, _):
            return Both(
                in_left(
                    larger(height(App(motive, Zero()), d2), larger(height(step_type(motive), d3), height(Num(), d4))), Prod(Num(), Sort(level)), d1,
                    within_height(Prod(Num(), Sort(level)), d1),
                ), Both(
                    in_right(
                        height(Prod(Num(), Sort(level)), d1),
                        larger(height(App(motive, Zero()), d2), larger(height(step_type(motive), d3), height(Num(), d4))), App(motive, Zero()), d2,
                        in_left(larger(height(step_type(motive), d3), height(Num(), d4)), App(motive, Zero()), d2, within_height(App(motive, Zero()), d2)),
                    ), Both(
                        in_right(
                            height(Prod(Num(), Sort(level)), d1),
                            larger(height(App(motive, Zero()), d2), larger(height(step_type(motive), d3), height(Num(), d4))), step_type(motive), d3,
                            in_right(
                                height(App(motive, Zero()), d2), larger(height(step_type(motive), d3), height(Num(), d4)), step_type(motive), d3,
                                in_left(height(Num(), d4), step_type(motive), d3, within_height(step_type(motive), d3)),
                            ),
                        ), in_right(
                            height(Prod(Num(), Sort(level)), d1),
                            larger(height(App(motive, Zero()), d2), larger(height(step_type(motive), d3), height(Num(), d4))), Num(), d4,
                            in_right(
                                height(App(motive, Zero()), d2), larger(height(step_type(motive), d3), height(Num(), d4)), Num(), d4,
                                in_right(height(step_type(motive), d3), height(Num(), d4), Num(), d4, within_height(Num(), d4)),
                            ),
                        ),
                    ),
                ),
            )


def none_so_high[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], stage: Stage[n, low], less: Less[0, n], t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))],
    small: Small[height(Prod(Sort(0), Var(0)), d), n],
) -> Empty:
    """A stage rules out every proof of everything that is not higher than it."""
    return nothing_proves_all(n, low, stage, less, t, d, within_more(
        height(Prod(Sort(0), Var(0)), d), n, small, Prod(Sort(0), Var(0)), d, within_height(Prod(Sort(0), Var(0)), d)
    ))
