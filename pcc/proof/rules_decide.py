"""That the core rules can be decided where typed terms halt.

Two terms with normal forms have a common reduct exactly when the normal forms
are the same term, and one fits the other exactly when the normal forms do, which
is read off their shape. So neither question needs a bound on the work.

``decide`` finds the least type of a term or shows that the term has none. It
asks for the normal form of each type it meets, and so takes a proof that typed
terms halt. ``rules_normal`` gives that proof for the derivations that speak of
at most ``n`` universes, for each ``n``, and no proof in this language covers all
of them. A proof may therefore decline with a reason, and ``decide`` passes the
reason on: with ``in_universes`` the reason is a typed term that speaks of more
than ``n`` universes, and where nothing is declined the answer is a decision.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Eq, Exists, Inl, Inr, List, Nil, No, Or, Pair, Refl, Tt, Unit, Yes, cong, sym
from pcc.proof.rules_check import (
    Found, Least, app_least, argument, as_function_type, in_universe, lam_least, num_type, prod_least, rec_type, sort_type, succ_type,
    universe_least, var_type, zero_type,
)
from pcc.proof.rules_consistent import height, second_part
from pcc.proof.rules_fits import (
    Fits, Follow, Grow, IsBelow, Same, Small, alike_fits, below_num, below_prod, below_sort, fits_alike, larger, prod_fits, reaches_num,
    sort_fits,
)
from pcc.proof.rules_normal import (
    Halts, NfNeutral, NfProd, Normal, Tower, first_part, halts_so_high, normal_pars, pars_normal, pars_prod_left, pars_prod_right, valid_height,
)
from pcc.proof.rules_reduction import (
    Alike, Meet, Pars, Part, Parts, Stay, alike_equal, alike_reduct, alike_then, alike_turn, num_stays, pars_then, prod_stays, sort_stays,
)
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, put_in, same_app, same_lam, same_prod, same_rec, shift, step_type,
)
from pcc.proof.rules_typing import (
    At, Convert, Here, LamPart, More, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, ProdPart, RecPart, There, Typed, Valid,
    lam_parts, motive_at, prod_parts, rec_parts, step_typed, succ_part, type_sort,
)
from pcc.proof.runtime import Data, Fn, Level, Nat, Pi, Type, impossible, suc
from pcc.proof.terminate import same_number


# -- whether two terms are the same ------------------------------------------


def kind(t: Term) -> Nat:
    match t:
        case Var(_):
            return 0
        case Sort(_):
            return 1
        case Prod(_, _):
            return 2
        case Lam(_, _):
            return 3
        case App(_, _):
            return 4
        case Num():
            return 5
        case Zero():
            return 6
        case Succ(_):
            return 7
        case Rec(_, _, _, _):
            return 8


def in_var(x: Nat, y: Nat, e: Eq[Var(x), Var(y)]) -> Eq[x, y]:
    match e:
        case Refl():
            return Refl()


def in_sort(x: Nat, y: Nat, e: Eq[Sort(x), Sort(y)]) -> Eq[x, y]:
    match e:
        case Refl():
            return Refl()


def prod_left(a: Term, b: Term, c: Term, d: Term, e: Eq[Prod(a, b), Prod(c, d)]) -> Eq[a, c]:
    match e:
        case Refl():
            return Refl()


def prod_right(a: Term, b: Term, c: Term, d: Term, e: Eq[Prod(a, b), Prod(c, d)]) -> Eq[b, d]:
    match e:
        case Refl():
            return Refl()


def lam_left(a: Term, b: Term, c: Term, d: Term, e: Eq[Lam(a, b), Lam(c, d)]) -> Eq[a, c]:
    match e:
        case Refl():
            return Refl()


def lam_right(a: Term, b: Term, c: Term, d: Term, e: Eq[Lam(a, b), Lam(c, d)]) -> Eq[b, d]:
    match e:
        case Refl():
            return Refl()


def app_left(a: Term, b: Term, c: Term, d: Term, e: Eq[App(a, b), App(c, d)]) -> Eq[a, c]:
    match e:
        case Refl():
            return Refl()


def app_right(a: Term, b: Term, c: Term, d: Term, e: Eq[App(a, b), App(c, d)]) -> Eq[b, d]:
    match e:
        case Refl():
            return Refl()


def in_succ(a: Term, b: Term, e: Eq[Succ(a), Succ(b)]) -> Eq[a, b]:
    match e:
        case Refl():
            return Refl()


def rec_first(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[a, a1]:
    match e:
        case Refl():
            return Refl()


def rec_second(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[b, b1]:
    match e:
        case Refl():
            return Refl()


def rec_third(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[c, c1]:
    match e:
        case Refl():
            return Refl()


def rec_fourth(a: Term, b: Term, c: Term, d: Term, a1: Term, b1: Term, c1: Term, d1: Term, e: Eq[Rec(a, b, c, d), Rec(a1, b1, c1, d1)]) -> Eq[d, d1]:
    match e:
        case Refl():
            return Refl()


def same_term(t: Term, u: Term) -> Dec[Eq[t, u]]:
    """Whether two terms are written alike."""
    match same_number(kind(t), kind(u)):
        case Yes(e):
            return same_kind(t, u, e)
        case No(apart):
            return No(lambda e: apart(cong(kind, e)))


def same_kind(t: Term, u: Term, same: Eq[kind(t), kind(u)]) -> Dec[Eq[t, u]]:
    match t, u, same:
        case (Var(x), Var(y), Refl()):
            match same_number(x, y):
                case Yes(e):
                    return Yes(cong(Var, e))
                case No(apart):
                    return No(lambda e: apart(in_var(x, y, e)))
        case (Sort(x), Sort(y), Refl()):
            match same_number(x, y):
                case Yes(e):
                    return Yes(cong(Sort, e))
                case No(apart):
                    return No(lambda e: apart(in_sort(x, y, e)))
        case (Prod(a, b), Prod(c, d), Refl()):
            match same_term(a, c), same_term(b, d):
                case (Yes(p), Yes(q)):
                    return Yes(same_prod(p, q))
                case (No(apart), _):
                    return No(lambda e: apart(prod_left(a, b, c, d, e)))
                case (_, No(apart)):
                    return No(lambda e: apart(prod_right(a, b, c, d, e)))
        case (Lam(a, b), Lam(c, d), Refl()):
            match same_term(a, c), same_term(b, d):
                case (Yes(p), Yes(q)):
                    return Yes(same_lam(p, q))
                case (No(apart), _):
                    return No(lambda e: apart(lam_left(a, b, c, d, e)))
                case (_, No(apart)):
                    return No(lambda e: apart(lam_right(a, b, c, d, e)))
        case (App(a, b), App(c, d), Refl()):
            match same_term(a, c), same_term(b, d):
                case (Yes(p), Yes(q)):
                    return Yes(same_app(p, q))
                case (No(apart), _):
                    return No(lambda e: apart(app_left(a, b, c, d, e)))
                case (_, No(apart)):
                    return No(lambda e: apart(app_right(a, b, c, d, e)))
        case (Num(), Num(), Refl()):
            return Yes(Refl())
        case (Zero(), Zero(), Refl()):
            return Yes(Refl())
        case (Succ(a), Succ(b), Refl()):
            match same_term(a, b):
                case Yes(e):
                    return Yes(cong(Succ, e))
                case No(apart):
                    return No(lambda e: apart(in_succ(a, b, e)))
        case (Rec(a, b, c, d), Rec(a1, b1, c1, d1), Refl()):
            match same_term(a, a1), same_term(b, b1), same_term(c, c1), same_term(d, d1):
                case (Yes(p), Yes(q), Yes(r), Yes(s)):
                    return Yes(same_rec(p, q, r, s))
                case (No(apart), _, _, _):
                    return No(lambda e: apart(rec_first(a, b, c, d, a1, b1, c1, d1, e)))
                case (_, No(apart), _, _):
                    return No(lambda e: apart(rec_second(a, b, c, d, a1, b1, c1, d1, e)))
                case (_, _, No(apart), _):
                    return No(lambda e: apart(rec_third(a, b, c, d, a1, b1, c1, d1, e)))
                case (_, _, _, No(apart)):
                    return No(lambda e: apart(rec_fourth(a, b, c, d, a1, b1, c1, d1, e)))


# -- whether two terms have a common reduct ----------------------------------


def one_normal(k: Term, j: Term, hk: Normal[k], hj: Normal[j], e: Alike[k, j]) -> Eq[k, j]:
    """Normal terms with a common reduct are the same term."""
    match e:
        case Meet(c, left, right):
            match normal_pars(k, hk, left), normal_pars(j, hj, right):
                case (Refl(), Refl()):
                    return Refl()


def alike_decided(a: Term, b: Term, ha: Halts[a], hb: Halts[b]) -> Dec[Alike[a, b]]:
    """Whether two terms that halt have a common reduct."""
    match ha, hb:
        case (Pair(k, Both(ra, nk)), Pair(j, Both(rb, nj))):
            match same_term(k, j):
                case Yes(e):
                    return Yes(alike_then(k, alike_reduct(a, ra), alike_then(j, alike_equal(k, j, e), alike_turn(alike_reduct(b, rb)))))
                case No(apart):
                    return No(lambda e: apart(one_normal(k, j, nk, nj, alike_then(a, alike_turn(alike_reduct(a, ra)), alike_then(
                        b, e, alike_reduct(b, rb)
                    )))))


# -- whether one type fits another -------------------------------------------


def is_sort(t: Term) -> Type:
    match t:
        case Sort(_):
            return Unit
        case _:
            return Empty


def is_prod(t: Term) -> Type:
    match t:
        case Prod(_, _):
            return Unit
        case _:
            return Empty


def sort_is(k: Term, n: Nat, e: Eq[Sort(n), k]) -> is_sort(k):
    match e:
        case Refl():
            return Tt()


def prod_is(k: Term, a: Term, b: Term, e: Eq[Prod(a, b), k]) -> is_prod(k):
    match e:
        case Refl():
            return Tt()


class FitsAs[k: Term, j: Term](Data):
    """How one normal type fits another."""


@dataclass(frozen=True)
class AsSame[k: Term, j: Term](FitsAs[k, j]):
    alike: Alike[k, j]


@dataclass(frozen=True)
class AsSorts[k: Term, j: Term](FitsAs[k, j]):
    left: is_sort(k)
    right: is_sort(j)


@dataclass(frozen=True)
class AsProds[k: Term, j: Term](FitsAs[k, j]):
    left: is_prod(k)
    right: is_prod(j)


def fits_as(k: Term, j: Term, hk: Normal[k], hj: Normal[j], e: Fits[k, j]) -> FitsAs[k, j]:
    match e:
        case Same(alike):
            return AsSame(alike)
        case Grow(n, m, left, right, _):
            return AsSorts(sort_is(k, n, normal_pars(k, hk, left)), sort_is(j, m, normal_pars(j, hj, right)))
        case Follow(p, q, p1, q1, left, right, _, _):
            return AsProds(prod_is(k, p, q, normal_pars(k, hk, left)), prod_is(j, p1, q1, normal_pars(j, hj, right)))


def not_alike(
    k: Term, j: Term, hk: Normal[k], hj: Normal[j], apart: Fn[Eq[k, j], Empty], no_sorts: Fn[is_sort(k), is_sort(j), Empty],
    no_prods: Fn[is_prod(k), is_prod(j), Empty], e: Fits[k, j],
) -> Empty:
    match fits_as(k, j, hk, hj, e):
        case AsSame(alike):
            return apart(one_normal(k, j, hk, hj, alike))
        case AsSorts(left, right):
            return no_sorts(left)(right)
        case AsProds(left, right):
            return no_prods(left)(right)


def only_alike(
    k: Term, j: Term, hk: Normal[k], hj: Normal[j], no_sorts: Fn[is_sort(k), is_sort(j), Empty], no_prods: Fn[is_prod(k), is_prod(j), Empty],
) -> Dec[Fits[k, j]]:
    """Types that are not two universes or two function types fit when they are the same."""
    match same_term(k, j):
        case Yes(e):
            return Yes(Same(alike_equal(k, j, e)))
        case No(apart):
            return No(lambda e: not_alike(k, j, hk, hj, apart, no_sorts, no_prods, e))


def prod_normal(a: Term, b: Term, h: Normal[Prod(a, b)]) -> And[Normal[a], Normal[b]]:
    match h:
        case NfNeutral(ne):
            return impossible(ne)
        case NfProd(ha, hb):
            return Both(ha, hb)


def normal_fits(k: Term, j: Term, hk: Normal[k], hj: Normal[j]) -> Dec[Fits[k, j]]:
    """Whether one normal type fits another."""
    match k, j:
        case (Sort(n), Sort(m)):
            match same_number(larger(n, m), m):
                case Yes(small):
                    return Yes(Grow(n, m, Stay(), Stay(), small))
                case No(apart):
                    return No(lambda e: apart(sort_fits(n, m, e)))
        case (Sort(_), Var(_)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Sort(_), Prod(_, _)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Sort(_), Lam(_, _)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Sort(_), App(_, _)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Sort(_), Num()):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Sort(_), Zero()):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Sort(_), Succ(_)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Sort(_), Rec(_, _, _, _)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: y, lambda x: lambda y: x)
        case (Prod(a, b), Prod(c, d)):
            match prod_normal(a, b, hk), prod_normal(c, d, hj):
                case (Both(ha, hb), Both(hc, hd)):
                    match same_term(a, c), normal_fits(b, d, hb, hd):
                        case (Yes(e), Yes(fits)):
                            return Yes(Follow(a, b, c, d, Stay(), Stay(), alike_equal(a, c, e), fits))
                        case (No(apart), _):
                            return No(lambda e: apart(one_normal(a, c, ha, hc, first_part(prod_fits(a, b, c, d, e)))))
                        case (_, No(apart)):
                            return No(lambda e: apart(second_part(prod_fits(a, b, c, d, e))))
        case (Prod(_, _), Var(_)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Prod(_, _), Sort(_)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Prod(_, _), Lam(_, _)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Prod(_, _), App(_, _)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Prod(_, _), Num()):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Prod(_, _), Zero()):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Prod(_, _), Succ(_)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Prod(_, _), Rec(_, _, _, _)):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: y)
        case (Var(_), _):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: x)
        case (Lam(_, _), _):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: x)
        case (App(_, _), _):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: x)
        case (Num(), _):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: x)
        case (Zero(), _):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: x)
        case (Succ(_), _):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: x)
        case (Rec(_, _, _, _), _):
            return only_alike(k, j, hk, hj, lambda x: lambda y: x, lambda x: lambda y: x)


def fits_decided(a: Term, c: Term, ha: Halts[a], hc: Halts[c]) -> Dec[Fits[a, c]]:
    """Whether one type that halts fits another."""
    match ha, hc:
        case (Pair(k, Both(ra, nk)), Pair(j, Both(rc, nj))):
            match normal_fits(k, j, nk, nj):
                case Yes(fits):
                    return Yes(alike_fits(a, k, c, alike_reduct(a, ra), fits_alike(k, j, c, fits, alike_turn(alike_reduct(c, rc)))))
                case No(apart):
                    return No(lambda e: apart(alike_fits(k, a, j, alike_turn(alike_reduct(a, ra)), fits_alike(a, c, j, e, alike_reduct(c, rc)))))


# -- a proof that typed terms halt, which may decline ------------------------


type Norm[X: Type] = Pi[List[Term], lambda ctx: Pi[Term, lambda t: Pi[Term, lambda a: Fn[
    Valid[ctx], Typed[ctx, t, a], Or[And[Halts[t], Halts[a]], X]
]]]]


class TooHigh[n: Nat](Data):
    """A typed term that speaks of more than ``n`` universes."""


@dataclass(frozen=True)
class IsTooHigh[n: Nat](TooHigh[n]):
    ctx: List[Term]
    t: Term
    a: Term
    valid: Valid[ctx]
    typed: Typed[ctx, t, a]
    high: Fn[Small[larger(valid_height(valid), height(a, typed)), n], Empty]


def halts_within[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, a: Term, valid: Valid[ctx], d: Typed[ctx, t, a],
    small: Dec[Small[larger(valid_height(valid), height(a, d)), n]],
) -> Or[And[Halts[t], Halts[a]], TooHigh[n]]:
    match small:
        case Yes(e):
            return Inl(halts_so_high(n, low, tower, ctx, t, a, valid, d, e))
        case No(apart):
            return Inr(IsTooHigh(ctx, t, a, valid, d, apart))


def in_universes[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low]) -> Norm[TooHigh[n]]:
    """Typed terms halt, by a tower of ``n`` universes, unless they speak of more."""
    return lambda ctx: lambda t: lambda a: lambda valid: lambda d: halts_within(
        n, low, tower, ctx, t, a, valid, d, same_number(larger(larger(valid_height(valid), height(a, d)), n), n)
    )


# -- what a type reduces to --------------------------------------------------


type ToSort[p: Term] = Exists[Nat, lambda n: Pars[p, Sort(n)]]
type NoSort[p: Term] = Pi[Nat, lambda n: Fn[Pars[p, Sort(n)], Empty]]


def sort_form(p: Term, k: Term, run: Pars[p, k], normal: Normal[k]) -> Or[ToSort[p], NoSort[p]]:
    """Whether a type with normal form ``k`` reduces to a universe."""
    match k:
        case Sort(n):
            return Inl(Pair(n, run))
        case Var(_):
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))
        case Prod(_, _):
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))
        case Lam(_, _):
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))
        case App(_, _):
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))
        case Num():
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))
        case Zero():
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))
        case Succ(_):
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))
        case Rec(_, _, _, _):
            return Inr(lambda n: lambda r: sort_is(k, n, sym(sort_stays(n, pars_normal(p, Sort(n), k, normal, run, r)))))


class ProdForm[p: Term](Data):
    pass


@dataclass(frozen=True)
class IsProdForm[p: Term](ProdForm[p]):
    domain: Term
    codomain: Term
    run: Pars[p, Prod(domain, codomain)]
    normal: Normal[domain]


type NoProd[p: Term] = Pi[Term, lambda a: Pi[Term, lambda b: Fn[Pars[p, Prod(a, b)], Empty]]]


def parts_are(a: Term, b: Term, k: Term, parts: Parts[a, b, k]) -> is_prod(k):
    match k, parts:
        case (Prod(_, _), Part(_, _)):
            return Tt()


def prod_form(p: Term, k: Term, run: Pars[p, k], normal: Normal[k]) -> Or[ProdForm[p], NoProd[p]]:
    """Whether a type with normal form ``k`` reduces to a function type."""
    match k:
        case Prod(a, b):
            return Inl(IsProdForm(a, b, run, first_part(prod_normal(a, b, normal))))
        case Var(_):
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))
        case Sort(_):
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))
        case Lam(_, _):
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))
        case App(_, _):
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))
        case Num():
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))
        case Zero():
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))
        case Succ(_):
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))
        case Rec(_, _, _, _):
            return Inr(lambda a: lambda b: lambda r: parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))


def is_num(t: Term) -> Type:
    match t:
        case Num():
            return Unit
        case _:
            return Empty


def num_is(k: Term, e: Eq[Num(), k]) -> is_num(k):
    match e:
        case Refl():
            return Tt()


type NoNum[p: Term] = Fn[Pars[p, Num()], Empty]


def num_form(p: Term, k: Term, run: Pars[p, k], normal: Normal[k]) -> Or[Pars[p, Num()], NoNum[p]]:
    """Whether a type with normal form ``k`` reduces to the type of numbers."""
    match k:
        case Num():
            return Inl(run)
        case Var(_):
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))
        case Sort(_):
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))
        case Prod(_, _):
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))
        case Lam(_, _):
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))
        case App(_, _):
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))
        case Zero():
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))
        case Succ(_):
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))
        case Rec(_, _, _, _):
            return Inr(lambda r: num_is(k, sym(num_stays(pars_normal(p, Num(), k, normal, run, r)))))


class MotiveForm[p: Term](Data):
    pass


@dataclass(frozen=True)
class IsMotiveForm[p: Term](MotiveForm[p]):
    level: Nat
    run: Pars[p, Prod(Num(), Sort(level))]


type NoMotive[p: Term] = Pi[Nat, lambda n: Fn[Fits[p, Prod(Num(), Sort(n))], Empty]]


def never_prod(p: Term, k: Term, run: Pars[p, k], normal: Normal[k], plain: Fn[is_prod(k), Empty]) -> NoProd[p]:
    return lambda a: lambda b: lambda r: plain(parts_are(a, b, k, prod_stays(a, b, pars_normal(p, Prod(a, b), k, normal, run, r))))


def no_motive_prod(p: Term, none: NoProd[p], n: Nat, fits: Fits[p, Prod(Num(), Sort(n))]) -> Empty:
    match below_prod(p, Num(), Sort(n), fits):
        case IsBelow(a1, b1, r, _, _):
            return none(a1)(b1)(r)


def no_motive_domain(p: Term, a: Term, b: Term, run: Pars[p, Prod(a, b)], none: NoNum[a], n: Nat, fits: Fits[p, Prod(Num(), Sort(n))]) -> Empty:
    match prod_fits(a, b, Num(), Sort(n), alike_fits(Prod(a, b), p, Prod(Num(), Sort(n)), alike_turn(alike_reduct(p, run)), fits)):
        case Both(domain, _):
            return none(reaches_num(a, domain))


def no_motive_result(p: Term, a: Term, b: Term, run: Pars[p, Prod(a, b)], none: NoSort[b], n: Nat, fits: Fits[p, Prod(Num(), Sort(n))]) -> Empty:
    match prod_fits(a, b, Num(), Sort(n), alike_fits(Prod(a, b), p, Prod(Num(), Sort(n)), alike_turn(alike_reduct(p, run)), fits)):
        case Both(_, result):
            match below_sort(b, n, result):
                case Pair(m, Both(r, _)):
                    return none(m)(r)


def motive_parts(
    p: Term, a: Term, b: Term, run: Pars[p, Prod(a, b)], domain: Or[Pars[a, Num()], NoNum[a]], result: Or[ToSort[b], NoSort[b]],
) -> Or[MotiveForm[p], NoMotive[p]]:
    match domain, result:
        case (Inl(ra), Inl(Pair(level, rb))):
            return Inl(IsMotiveForm(level, pars_then(run, pars_then(pars_prod_left(b, ra), pars_prod_right(Num(), rb)))))
        case (Inr(none), _):
            return Inr(lambda n: lambda fits: no_motive_domain(p, a, b, run, none, n, fits))
        case (_, Inr(none)):
            return Inr(lambda n: lambda fits: no_motive_result(p, a, b, run, none, n, fits))


def motive_form(p: Term, k: Term, run: Pars[p, k], normal: Normal[k]) -> Or[MotiveForm[p], NoMotive[p]]:
    """Whether a type with normal form ``k`` fits the type of a motive: from numbers to a universe."""
    match k:
        case Prod(a, b):
            match prod_normal(a, b, normal):
                case Both(na, nb):
                    return motive_parts(p, a, b, run, num_form(a, a, Stay(), na), sort_form(b, b, Stay(), nb))
        case _:
            return Inr(lambda n: lambda fits: no_motive_prod(p, never_prod(p, k, run, normal, lambda x: x), n, fits))


# -- what is said of a term --------------------------------------------------


type Untyped[ctx: List[Term], t: Term] = Pi[Term, lambda c: Fn[Typed[ctx, t, c], Empty]]


class Answer[X: Type, ctx: List[Term], t: Term](Data):
    """The least type of a term, or that it has no type, or why this was not found out."""


@dataclass(frozen=True)
class Has[X: Type, ctx: List[Term], t: Term](Answer[X, ctx, t]):
    type_: Term
    typed: Typed[ctx, t, type_]
    least: Least[ctx, t, type_]


@dataclass(frozen=True)
class HasNone[X: Type, ctx: List[Term], t: Term](Answer[X, ctx, t]):
    none: Untyped[ctx, t]


@dataclass(frozen=True)
class Declined[X: Type, ctx: List[Term], t: Term](Answer[X, ctx, t]):
    why: X


class AsType[X: Type, ctx: List[Term], t: Term](Data):
    """Whether a term is a type."""


@dataclass(frozen=True)
class IsType[X: Type, ctx: List[Term], t: Term](AsType[X, ctx, t]):
    type_: Term
    n: Nat
    typed: Typed[ctx, t, type_]
    run: Pars[type_, Sort(n)]
    least: Least[ctx, t, type_]


@dataclass(frozen=True)
class NoType[X: Type, ctx: List[Term], t: Term](AsType[X, ctx, t]):
    none: Pi[Nat, lambda n: Fn[Typed[ctx, t, Sort(n)], Empty]]


@dataclass(frozen=True)
class TypeDeclined[X: Type, ctx: List[Term], t: Term](AsType[X, ctx, t]):
    why: X


def not_sort(ctx: List[Term], t: Term, p: Term, least: Least[ctx, t, p], none: NoSort[p], n: Nat, d: Typed[ctx, t, Sort(n)]) -> Empty:
    match below_sort(p, n, least(Sort(n))(d)):
        case Pair(m, Both(r, _)):
            return none(m)(r)


def as_type[X: Type](norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx], found: Answer[X, ctx, t]) -> AsType[X, ctx, t]:
    match found:
        case Has(p, dp, least):
            match norm(ctx)(t)(p)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    match sort_form(p, k, run, normal):
                        case Inl(Pair(n, r)):
                            return IsType(p, n, dp, r, least)
                        case Inr(none):
                            return NoType(lambda n: lambda d: not_sort(ctx, t, p, least, none, n, d))
                case Inr(why):
                    return TypeDeclined(why)
        case HasNone(none):
            return NoType(lambda n: lambda d: none(Sort(n))(d))
        case Declined(why):
            return TypeDeclined(why)


class AsFunction[X: Type, ctx: List[Term], t: Term](Data):
    """Whether a term is a function."""


@dataclass(frozen=True)
class IsFunctionType[X: Type, ctx: List[Term], t: Term](AsFunction[X, ctx, t]):
    type_: Term
    domain: Term
    codomain: Term
    typed: Typed[ctx, t, type_]
    run: Pars[type_, Prod(domain, codomain)]
    normal: Normal[domain]
    least: Least[ctx, t, type_]


@dataclass(frozen=True)
class NoFunction[X: Type, ctx: List[Term], t: Term](AsFunction[X, ctx, t]):
    none: Pi[Term, lambda a: Pi[Term, lambda b: Fn[Typed[ctx, t, Prod(a, b)], Empty]]]


@dataclass(frozen=True)
class FunctionDeclined[X: Type, ctx: List[Term], t: Term](AsFunction[X, ctx, t]):
    why: X


def not_prod(ctx: List[Term], t: Term, p: Term, least: Least[ctx, t, p], none: NoProd[p], a: Term, b: Term, d: Typed[ctx, t, Prod(a, b)]) -> Empty:
    match below_prod(p, a, b, least(Prod(a, b))(d)):
        case IsBelow(a1, b1, r, _, _):
            return none(a1)(b1)(r)


def as_function[X: Type](norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx], found: Answer[X, ctx, t]) -> AsFunction[X, ctx, t]:
    match found:
        case Has(p, dp, least):
            match norm(ctx)(t)(p)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    match prod_form(p, k, run, normal):
                        case Inl(IsProdForm(a, b, r, na)):
                            return IsFunctionType(p, a, b, dp, r, na, least)
                        case Inr(none):
                            return NoFunction(lambda a: lambda b: lambda d: not_prod(ctx, t, p, least, none, a, b, d))
                case Inr(why):
                    return FunctionDeclined(why)
        case HasNone(none):
            return NoFunction(lambda a: lambda b: lambda d: none(Prod(a, b))(d))
        case Declined(why):
            return FunctionDeclined(why)


class AsMotive[X: Type, ctx: List[Term], t: Term](Data):
    """Whether a term gives a type for each number."""


@dataclass(frozen=True)
class IsMotive[X: Type, ctx: List[Term], t: Term](AsMotive[X, ctx, t]):
    level: Nat
    typed: Typed[ctx, t, Prod(Num(), Sort(level))]


@dataclass(frozen=True)
class NotMotive[X: Type, ctx: List[Term], t: Term](AsMotive[X, ctx, t]):
    none: Pi[Nat, lambda n: Fn[Typed[ctx, t, Prod(Num(), Sort(n))], Empty]]


@dataclass(frozen=True)
class MotiveDeclined[X: Type, ctx: List[Term], t: Term](AsMotive[X, ctx, t]):
    why: X


def as_motive[X: Type](norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx], found: Answer[X, ctx, t]) -> AsMotive[X, ctx, t]:
    match found:
        case Has(p, dp, least):
            match norm(ctx)(t)(p)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    match motive_form(p, k, run, normal):
                        case Inl(IsMotiveForm(level, r)):
                            return IsMotive(level, as_function_type(ctx, t, p, Num(), Sort(level), valid, dp, r))
                        case Inr(none):
                            return NotMotive(lambda n: lambda d: none(n)(least(Prod(Num(), Sort(n)))(d)))
                case Inr(why):
                    return MotiveDeclined(why)
        case HasNone(none):
            return NotMotive(lambda n: lambda d: none(Prod(Num(), Sort(n)))(d))
        case Declined(why):
            return MotiveDeclined(why)


# -- a variable --------------------------------------------------------------


type Place[ctx: List[Term], x: Nat] = Exists[Term, lambda a: At[ctx, x, a]]


def no_place(x: Nat, p: Place[Nil(), x]) -> Empty:
    match p:
        case Pair(_, at):
            return impossible(at)


def place_below(b: Term, rest: List[Term], x: Nat, p: Place[Cons(b, rest), suc(x)]) -> Place[rest, x]:
    match p:
        case Pair(_, There(k, at, _)):
            return Pair(k, at)


def find_place(ctx: List[Term], x: Nat) -> Dec[Place[ctx, x]]:
    match ctx, x:
        case (Nil(), _):
            return No(lambda p: no_place(x, p))
        case (Cons(b, _), 0):
            return Yes(Pair(shift(b), Here(Refl())))
        case (Cons(b, rest), _):
            match find_place(rest, x - 1):
                case Yes(Pair(k, at)):
                    return Yes(Pair(shift(k), There(k, at, Refl())))
                case No(apart):
                    return No(lambda p: apart(place_below(b, rest, x - 1, p)))


def var_place(ctx: List[Term], x: Nat, c: Term, d: Typed[ctx, Var(x), c]) -> Place[ctx, x]:
    match d:
        case OfVar(at):
            return Pair(c, at)
        case Convert(old, _, d1, _, _):
            return var_place(ctx, x, old, d1)


def var_answer[X: Type](ctx: List[Term], x: Nat, found: Dec[Place[ctx, x]]) -> Answer[X, ctx, Var(x)]:
    match found:
        case Yes(Pair(a, at)):
            return Has(a, OfVar(at), lambda k: lambda dk: var_type(ctx, x, a, at, k, dk))
        case No(apart):
            return HasNone(lambda c: lambda d: apart(var_place(ctx, x, c, d)))


# -- the parts of a term have no type ----------------------------------------


def no_prod_left(
    ctx: List[Term], a: Term, b: Term, none: Pi[Nat, lambda n: Fn[Typed[ctx, a, Sort(n)], Empty]], c: Term, d: Typed[ctx, Prod(a, b), c],
) -> Empty:
    match prod_parts(ctx, a, b, c, d):
        case ProdPart(i, _, da, _):
            return none(i)(da)


def no_prod_right(
    ctx: List[Term], a: Term, b: Term, none: Pi[Nat, lambda n: Fn[Typed[Cons(a, ctx), b, Sort(n)], Empty]], c: Term, d: Typed[ctx, Prod(a, b), c],
) -> Empty:
    match prod_parts(ctx, a, b, c, d):
        case ProdPart(_, j, _, db):
            return none(j)(db)


def no_lam_left(
    ctx: List[Term], a: Term, b: Term, none: Pi[Nat, lambda n: Fn[Typed[ctx, a, Sort(n)], Empty]], c: Term, d: Typed[ctx, Lam(a, b), c],
) -> Empty:
    match lam_parts(ctx, a, b, c, d):
        case LamPart(_, i, _, da, _, _, _):
            return none(i)(da)


def no_lam_body(ctx: List[Term], a: Term, b: Term, none: Untyped[Cons(a, ctx), b], c: Term, d: Typed[ctx, Lam(a, b), c]) -> Empty:
    match lam_parts(ctx, a, b, c, d):
        case LamPart(r, _, _, _, _, db, _):
            return none(r)(db)


class AppParts[ctx: List[Term], f: Term, m: Term](Data):
    pass


@dataclass(frozen=True)
class AppPart[ctx: List[Term], f: Term, m: Term](AppParts[ctx, f, m]):
    domain: Term
    codomain: Term
    fn: Typed[ctx, f, Prod(domain, codomain)]
    arg: Typed[ctx, m, domain]


def app_parts(ctx: List[Term], f: Term, m: Term, c: Term, d: Typed[ctx, App(f, m), c]) -> AppParts[ctx, f, m]:
    match d:
        case OfApp(a, b, df, dm, _):
            return AppPart(a, b, df, dm)
        case Convert(old, _, d1, _, _):
            return app_parts(ctx, f, m, old, d1)


def no_app_fn(
    ctx: List[Term], f: Term, m: Term, none: Pi[Term, lambda a: Pi[Term, lambda b: Fn[Typed[ctx, f, Prod(a, b)], Empty]]], c: Term,
    d: Typed[ctx, App(f, m), c],
) -> Empty:
    match app_parts(ctx, f, m, c, d):
        case AppPart(a, b, df, _):
            return none(a)(b)(df)


def no_app_arg(ctx: List[Term], f: Term, m: Term, none: Untyped[ctx, m], c: Term, d: Typed[ctx, App(f, m), c]) -> Empty:
    match app_parts(ctx, f, m, c, d):
        case AppPart(a, _, _, dm):
            return none(a)(dm)


def no_app_fits(
    ctx: List[Term], f: Term, m: Term, p: Term, a1: Term, b1: Term, c1: Term, r: Pars[p, Prod(a1, b1)], least: Least[ctx, f, p],
    least_m: Least[ctx, m, c1], apart: Fn[Fits[c1, a1], Empty], c: Term, d: Typed[ctx, App(f, m), c],
) -> Empty:
    """The argument's least type does not fit the domain, so no type of the argument does."""
    match app_parts(ctx, f, m, c, d):
        case AppPart(a0, b0, df, dm):
            match prod_fits(a1, b1, a0, b0, alike_fits(Prod(a1, b1), p, Prod(a0, b0), alike_turn(alike_reduct(p, r)), least(Prod(a0, b0))(df))):
                case Both(domain, _):
                    return apart(fits_alike(c1, a0, a1, least_m(a0)(dm), alike_turn(domain)))


# -- the least type of a term, or that it has none ---------------------------


def prod_answer[X: Type](
    ctx: List[Term], a: Term, b: Term, p: Term, i: Nat, dp: Typed[ctx, a, p], r: Pars[p, Sort(i)], left: Least[ctx, a, p],
    right: AsType[X, Cons(a, ctx), b],
) -> Answer[X, ctx, Prod(a, b)]:
    match right:
        case IsType(q, j, dq, s, least):
            return Has(
                Sort(larger(i, j)), OfProd(i, j, in_universe(ctx, a, p, i, dp, r), in_universe(Cons(a, ctx), b, q, j, dq, s), Refl()),
                lambda k: lambda dk: prod_least(
                    ctx, a, b, i, j, lambda n: lambda dn: universe_least(ctx, a, p, i, n, r, left, dn),
                    lambda n: lambda dn: universe_least(Cons(a, ctx), b, q, j, n, s, least, dn), k, dk
                ),
            )
        case NoType(none):
            return HasNone(lambda c: lambda d: no_prod_right(ctx, a, b, none, c, d))
        case TypeDeclined(why):
            return Declined(why)


def lam_answer[X: Type](
    ctx: List[Term], a: Term, b: Term, i: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(i)], body: Answer[X, Cons(a, ctx), b],
) -> Answer[X, ctx, Lam(a, b)]:
    match body:
        case Has(q, dq, least):
            match type_sort(Cons(a, ctx), b, q, More(i, valid, da), dq):
                case Pair(j, ds):
                    return Has(Prod(a, q), OfLam(q, i, j, da, ds, dq, Refl()), lambda k: lambda dk: lam_least(ctx, a, b, q, least, k, dk))
        case HasNone(none):
            return HasNone(lambda c: lambda d: no_lam_body(ctx, a, b, none, c, d))
        case Declined(why):
            return Declined(why)


def app_answer[X: Type](
    norm: Norm[X], ctx: List[Term], f: Term, m: Term, valid: Valid[ctx], fn: AsFunction[X, ctx, f], arg: Answer[X, ctx, m],
) -> Answer[X, ctx, App(f, m)]:
    match fn, arg:
        case (FunctionDeclined(why), _):
            return Declined(why)
        case (NoFunction(none), _):
            return HasNone(lambda c: lambda d: no_app_fn(ctx, f, m, none, c, d))
        case (IsFunctionType(_, _, _, _, _, _, _), Declined(why)):
            return Declined(why)
        case (IsFunctionType(_, _, _, _, _, _, _), HasNone(none)):
            return HasNone(lambda c: lambda d: no_app_arg(ctx, f, m, none, c, d))
        case (IsFunctionType(p, a, b, dp, r, na, least), Has(c1, dm, least_m)):
            match norm(ctx)(m)(c1)(valid)(dm):
                case Inl(Both(_, hc)):
                    match fits_decided(c1, a, hc, Pair(a, Both(Stay(), na))):
                        case Yes(fits):
                            return Has(put_in(b, m), OfApp(a, b, as_function_type(ctx, f, p, a, b, valid, dp, r), argument(
                                ctx, f, m, a, b, c1, valid, as_function_type(ctx, f, p, a, b, valid, dp, r), dm, fits
                            ), Refl()), lambda k: lambda dk: app_least(ctx, f, m, p, a, b, r, least, k, dk))
                        case No(apart):
                            return HasNone(lambda c: lambda d: no_app_fits(ctx, f, m, p, a, b, c1, r, least, least_m, apart, c, d))
                case Inr(why):
                    return Declined(why)


def no_succ_part(ctx: List[Term], m: Term, none: Untyped[ctx, m], c: Term, d: Typed[ctx, Succ(m), c]) -> Empty:
    return none(Num())(succ_part(ctx, m, c, d))


def no_succ_num(ctx: List[Term], m: Term, p: Term, least: Least[ctx, m, p], none: NoNum[p], c: Term, d: Typed[ctx, Succ(m), c]) -> Empty:
    """The least type of the term under a successor is not the type of numbers, so none of its types is."""
    return none(below_num(p, least(Num())(succ_part(ctx, m, c, d))))


def succ_answer[X: Type](norm: Norm[X], ctx: List[Term], m: Term, valid: Valid[ctx], found: Answer[X, ctx, m]) -> Answer[X, ctx, Succ(m)]:
    match found:
        case Has(p, dp, least):
            match norm(ctx)(m)(p)(valid)(dp):
                case Inl(Both(_, Pair(k, Both(run, normal)))):
                    match num_form(p, k, run, normal):
                        case Inl(r):
                            return Has(
                                Num(), OfSucc(Convert(p, 0, dp, Same(alike_reduct(p, r)), OfNum())),
                                lambda c: lambda dc: succ_type(ctx, m, c, dc),
                            )
                        case Inr(none):
                            return HasNone(lambda c: lambda d: no_succ_num(ctx, m, p, least, none, c, d))
                case Inr(why):
                    return Declined(why)
        case HasNone(none):
            return HasNone(lambda c: lambda d: no_succ_part(ctx, m, none, c, d))
        case Declined(why):
            return Declined(why)


class Checked[X: Type, ctx: List[Term], t: Term, a: Term](Data):
    """Whether a term has a type, or why this was not found out."""


@dataclass(frozen=True)
class Checks[X: Type, ctx: List[Term], t: Term, a: Term](Checked[X, ctx, t, a]):
    typed: Typed[ctx, t, a]


@dataclass(frozen=True)
class ChecksNot[X: Type, ctx: List[Term], t: Term, a: Term](Checked[X, ctx, t, a]):
    none: Fn[Typed[ctx, t, a], Empty]


@dataclass(frozen=True)
class CheckDeclined[X: Type, ctx: List[Term], t: Term, a: Term](Checked[X, ctx, t, a]):
    why: X


def checked[X: Type](
    norm: Norm[X], ctx: List[Term], t: Term, a: Term, n: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(n)], found: Answer[X, ctx, t],
) -> Checked[X, ctx, t, a]:
    """From what was found out about ``t``, whether it has the type ``a``."""
    match found:
        case Has(p, dp, least):
            match norm(ctx)(t)(p)(valid)(dp), norm(ctx)(a)(Sort(n))(valid)(da):
                case (Inl(Both(_, hp)), Inl(Both(ha, _))):
                    match fits_decided(p, a, hp, ha):
                        case Yes(fits):
                            return Checks(Convert(p, n, dp, fits, da))
                        case No(apart):
                            return ChecksNot(lambda d: apart(least(a)(d)))
                case (Inr(why), _):
                    return CheckDeclined(why)
                case (_, Inr(why)):
                    return CheckDeclined(why)
        case HasNone(none):
            return ChecksNot(lambda d: none(a)(d))
        case Declined(why):
            return CheckDeclined(why)


def no_rec_motive(
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, none: Pi[Nat, lambda k: Fn[Typed[ctx, p, Prod(Num(), Sort(k))], Empty]], c: Term,
    d: Typed[ctx, Rec(p, z, s, n), c],
) -> Empty:
    match rec_parts(ctx, p, z, s, n, c, d):
        case RecPart(level, dp, _, _, _):
            return none(level)(dp)


def no_rec_zero(
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, none: Fn[Typed[ctx, z, App(p, Zero())], Empty], c: Term, d: Typed[ctx, Rec(p, z, s, n), c],
) -> Empty:
    match rec_parts(ctx, p, z, s, n, c, d):
        case RecPart(_, _, dz, _, _):
            return none(dz)


def no_rec_step(
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, none: Fn[Typed[ctx, s, step_type(p)], Empty], c: Term, d: Typed[ctx, Rec(p, z, s, n), c],
) -> Empty:
    match rec_parts(ctx, p, z, s, n, c, d):
        case RecPart(_, _, _, ds, _):
            return none(ds)


def no_rec_number(
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, none: Fn[Typed[ctx, n, Num()], Empty], c: Term, d: Typed[ctx, Rec(p, z, s, n), c],
) -> Empty:
    match rec_parts(ctx, p, z, s, n, c, d):
        case RecPart(_, _, _, _, dn):
            return none(dn)


def rec_checked[X: Type](
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, level: Nat, dp: Typed[ctx, p, Prod(Num(), Sort(level))],
    zero: Checked[X, ctx, z, App(p, Zero())], step: Checked[X, ctx, s, step_type(p)], number: Checked[X, ctx, n, Num()],
) -> Answer[X, ctx, Rec(p, z, s, n)]:
    match zero, step, number:
        case (CheckDeclined(why), _, _):
            return Declined(why)
        case (ChecksNot(none), _, _):
            return HasNone(lambda c: lambda d: no_rec_zero(ctx, p, z, s, n, none, c, d))
        case (Checks(_), CheckDeclined(why), _):
            return Declined(why)
        case (Checks(_), ChecksNot(none), _):
            return HasNone(lambda c: lambda d: no_rec_step(ctx, p, z, s, n, none, c, d))
        case (Checks(_), Checks(_), CheckDeclined(why)):
            return Declined(why)
        case (Checks(_), Checks(_), ChecksNot(none)):
            return HasNone(lambda c: lambda d: no_rec_number(ctx, p, z, s, n, none, c, d))
        case (Checks(dz), Checks(ds), Checks(dn)):
            return Has(App(p, n), OfRec(level, p, dp, dz, ds, dn, Refl(), Refl()), lambda c: lambda dc: rec_type(ctx, p, z, s, n, c, dc))


def rec_answer[X: Type](
    norm: Norm[X], ctx: List[Term], p: Term, z: Term, s: Term, n: Term, valid: Valid[ctx], motive: AsMotive[X, ctx, p], zero: Answer[X, ctx, z],
    step: Answer[X, ctx, s], number: Answer[X, ctx, n],
) -> Answer[X, ctx, Rec(p, z, s, n)]:
    """A recursion: its motive gives types for numbers, and its first case, its step and its number have the types it asks for."""
    match motive:
        case MotiveDeclined(why):
            return Declined(why)
        case NotMotive(none):
            return HasNone(lambda c: lambda d: no_rec_motive(ctx, p, z, s, n, none, c, d))
        case IsMotive(level, dp):
            return rec_checked(
                ctx, p, z, s, n, level, dp, checked(norm, ctx, z, App(p, Zero()), level, valid, motive_at(ctx, p, Zero(), level, dp, OfZero()), zero),
                checked(norm, ctx, s, step_type(p), level, valid, step_typed(ctx, p, level, dp), step),
                checked(norm, ctx, n, Num(), 0, valid, OfNum(), number),
            )


def decide[X: Type](norm: Norm[X], ctx: List[Term], t: Term, valid: Valid[ctx]) -> Answer[X, ctx, t]:
    """The least type of ``t`` with its derivation, or a proof that ``t`` has no type."""
    match t:
        case Var(x):
            return var_answer(ctx, x, find_place(ctx, x))
        case Sort(n):
            return Has(Sort(suc(n)), OfSort(), lambda k: lambda dk: sort_type(ctx, n, k, dk))
        case Prod(a, b):
            match as_type(norm, ctx, a, valid, decide(norm, ctx, a, valid)):
                case IsType(p, i, dp, r, left):
                    return prod_answer(ctx, a, b, p, i, dp, r, left, as_type(
                        norm, Cons(a, ctx), b, More(i, valid, in_universe(ctx, a, p, i, dp, r)),
                        decide(norm, Cons(a, ctx), b, More(i, valid, in_universe(ctx, a, p, i, dp, r))),
                    ))
                case NoType(none):
                    return HasNone(lambda c: lambda d: no_prod_left(ctx, a, b, none, c, d))
                case TypeDeclined(why):
                    return Declined(why)
        case Lam(a, b):
            match as_type(norm, ctx, a, valid, decide(norm, ctx, a, valid)):
                case IsType(p, i, dp, r, _):
                    return lam_answer(
                        ctx, a, b, i, valid, in_universe(ctx, a, p, i, dp, r),
                        decide(norm, Cons(a, ctx), b, More(i, valid, in_universe(ctx, a, p, i, dp, r))),
                    )
                case NoType(none):
                    return HasNone(lambda c: lambda d: no_lam_left(ctx, a, b, none, c, d))
                case TypeDeclined(why):
                    return Declined(why)
        case App(f, m):
            return app_answer(norm, ctx, f, m, valid, as_function(norm, ctx, f, valid, decide(norm, ctx, f, valid)), decide(norm, ctx, m, valid))
        case Num():
            return Has(Sort(0), OfNum(), lambda k: lambda dk: num_type(ctx, k, dk))
        case Zero():
            return Has(Num(), OfZero(), lambda k: lambda dk: zero_type(ctx, k, dk))
        case Succ(m):
            return succ_answer(norm, ctx, m, valid, decide(norm, ctx, m, valid))
        case Rec(p, z, s, n):
            return rec_answer(
                norm, ctx, p, z, s, n, valid, as_motive(norm, ctx, p, valid, decide(norm, ctx, p, valid)), decide(norm, ctx, z, valid),
                decide(norm, ctx, s, valid), decide(norm, ctx, n, valid),
            )


# -- whether a term has a given type -----------------------------------------


def check[X: Type](norm: Norm[X], ctx: List[Term], t: Term, a: Term, n: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(n)]) -> Checked[X, ctx, t, a]:
    """Whether ``t`` has the type ``a``: its least type must fit ``a``."""
    return checked(norm, ctx, t, a, n, valid, da, decide(norm, ctx, t, valid))


# -- where nothing is declined, these are decisions --------------------------


def no_found(ctx: List[Term], t: Term, none: Untyped[ctx, t], p: Found[ctx, t]) -> Empty:
    match p:
        case Pair(a, d):
            return none(a)(d)


def typing_decided(norm: Norm[Empty], ctx: List[Term], t: Term, valid: Valid[ctx]) -> Dec[Found[ctx, t]]:
    """If every typed term halts, whether a term has a type is decided."""
    match decide(norm, ctx, t, valid):
        case Has(a, d, _):
            return Yes(Pair(a, d))
        case HasNone(none):
            return No(lambda p: no_found(ctx, t, none, p))
        case Declined(why):
            return impossible(why)


def checking_decided(norm: Norm[Empty], ctx: List[Term], t: Term, a: Term, n: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(n)]) -> Dec[Typed[ctx, t, a]]:
    """If every typed term halts, whether a term has a given type is decided."""
    match check(norm, ctx, t, a, n, valid, da):
        case Checks(d):
            return Yes(d)
        case ChecksNot(none):
            return No(none)
        case CheckDeclined(why):
            return impossible(why)
