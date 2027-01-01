"""When a term of one type may stand where another type is asked for.

A universe holds the members of the smaller ones, and a function type follows
its result type. The domain of a function type and everything else must have a
common reduct; the type of numbers fits only itself.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Empty, Eq, Exists, Pair, Refl, cong
from pcc.proof.rules_reduction import (
    Alike, Meet, Part, Pars, Parts, alike_reduct, alike_rename, alike_subst, alike_then, alike_turn, num_is_no_prod,
    num_is_no_sort, num_no_parts, num_not_sort, num_stays, pars_rename, pars_subst, prod_alike, prod_stays, sort_alike, sort_is_no_prod, sort_stays,
)
from pcc.proof.rules_terms import Num, Prod, Rename, Sort, Subst, Term, ext, exts, rename, subst
from pcc.proof.runtime import Data, Nat, impossible, suc


# -- the order of universes --------------------------------------------------


def larger(a: Nat, b: Nat) -> Nat:
    match a, b:
        case (0, _):
            return b
        case (_, 0):
            return a
        case (_, _):
            return suc(larger(a - 1, b - 1))


type Small[a: Nat, b: Nat] = Eq[larger(a, b), b]


def one_less(a: Nat, b: Nat, e: Eq[suc(a), suc(b)]) -> Eq[a, b]:
    match e:
        case Refl():
            return Refl()


def small_same(a: Nat) -> Small[a, a]:
    match a:
        case 0:
            return Refl()
        case _:
            return cong(suc, small_same(a - 1))


def small_then(a: Nat, b: Nat, c: Nat, one: Small[a, b], two: Small[b, c]) -> Small[a, c]:
    match a, b, c:
        case (0, _, _):
            return Refl()
        case (_, 0, _):
            return impossible(one)
        case (_, _, 0):
            return impossible(two)
        case (_, _, _):
            return cong(suc, small_then(a - 1, b - 1, c - 1, one_less(larger(a - 1, b - 1), b - 1, one), one_less(larger(b - 1, c - 1), c - 1, two)))


def small_left(a: Nat, b: Nat) -> Small[a, larger(a, b)]:
    match a, b:
        case (0, _):
            return Refl()
        case (_, 0):
            return small_same(a)
        case (_, _):
            return cong(suc, small_left(a - 1, b - 1))


def small_right(a: Nat, b: Nat) -> Small[b, larger(a, b)]:
    match a, b:
        case (0, _):
            return small_same(b)
        case (_, 0):
            return Refl()
        case (_, _):
            return cong(suc, small_right(a - 1, b - 1))


def small_both(a: Nat, b: Nat, c: Nat, one: Small[a, c], two: Small[b, c]) -> Small[larger(a, b), c]:
    match a, b, c:
        case (0, _, _):
            return two
        case (_, 0, _):
            return one
        case (_, _, 0):
            return impossible(one)
        case (_, _, _):
            return cong(suc, small_both(a - 1, b - 1, c - 1, one_less(larger(a - 1, c - 1), c - 1, one), one_less(larger(b - 1, c - 1), c - 1, two)))


def small_larger(i: Nat, j: Nat, i1: Nat, j1: Nat, one: Small[i, i1], two: Small[j, j1]) -> Small[larger(i, j), larger(i1, j1)]:
    return small_both(
        i, j, larger(i1, j1), small_then(i, i1, larger(i1, j1), one, small_left(i1, j1)), small_then(j, j1, larger(i1, j1), two, small_right(i1, j1))
    )


# -- fitting -----------------------------------------------------------------


class Fits[a: Term, c: Term](Data):
    """Every member of ``a`` is one of ``c``."""


@dataclass(frozen=True)
class Same[a: Term, c: Term](Fits[a, c]):
    alike: Alike[a, c]


@dataclass(frozen=True)
class Grow[a: Term, c: Term](Fits[a, c]):
    n: Nat
    m: Nat
    left: Pars[a, Sort(n)]
    right: Pars[c, Sort(m)]
    small: Small[n, m]


@dataclass(frozen=True)
class Follow[a: Term, c: Term](Fits[a, c]):
    p: Term
    q: Term
    p1: Term
    q1: Term
    left: Pars[a, Prod(p, q)]
    right: Pars[c, Prod(p1, q1)]
    domain: Alike[p, p1]
    result: Fits[q, q1]


def fits_rename(rho: Rename, a: Term, c: Term, e: Fits[a, c]) -> Fits[rename(rho, a), rename(rho, c)]:
    match e:
        case Same(alike):
            return Same(alike_rename(rho, a, c, alike))
        case Grow(n, m, left, right, small):
            return Grow(n, m, pars_rename(rho, a, left), pars_rename(rho, c, right), small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            return Follow(
                rename(rho, p), rename(lambda x: ext(rho, x), q), rename(rho, p1), rename(lambda x: ext(rho, x), q1),
                pars_rename(rho, a, left), pars_rename(rho, c, right), alike_rename(rho, p, p1, domain),
                fits_rename(lambda x: ext(rho, x), q, q1, result),
            )


def fits_subst(s: Subst, a: Term, c: Term, e: Fits[a, c]) -> Fits[subst(s, a), subst(s, c)]:
    match e:
        case Same(alike):
            return Same(alike_subst(s, a, c, alike))
        case Grow(n, m, left, right, small):
            return Grow(n, m, pars_subst(s, a, left), pars_subst(s, c, right), small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            return Follow(
                subst(s, p), subst(lambda x: exts(s, x), q), subst(s, p1), subst(lambda x: exts(s, x), q1),
                pars_subst(s, a, left), pars_subst(s, c, right), alike_subst(s, p, p1, domain),
                fits_subst(lambda x: exts(s, x), q, q1, result),
            )


# -- what a type with a common reduct reduces to -----------------------------


def reaches_sort(a: Term, n: Nat, e: Alike[a, Sort(n)]) -> Pars[a, Sort(n)]:
    match e:
        case Meet(_, left, right):
            match sort_stays(n, right):
                case Refl():
                    return left


class Reaches[a: Term, p: Term, q: Term](Data):
    pass


@dataclass(frozen=True)
class Reach[a: Term, p: Term, q: Term](Reaches[a, p, q]):
    p1: Term
    q1: Term
    by: Pars[a, Prod(p1, q1)]
    domain: Alike[p1, p]
    result: Alike[q1, q]


def reach_at(a: Term, p: Term, q: Term, k: Term, left: Pars[a, k], parts: Parts[p, q, k]) -> Reaches[a, p, q]:
    match k, parts:
        case (Prod(x, y), Part(px, qy)):
            return Reach(x, y, left, alike_turn(alike_reduct(p, px)), alike_turn(alike_reduct(q, qy)))


def reaches_prod(a: Term, p: Term, q: Term, e: Alike[a, Prod(p, q)]) -> Reaches[a, p, q]:
    match e:
        case Meet(k, left, right):
            return reach_at(a, p, q, k, left, prod_stays(p, q, right))


# -- fitting is an order -----------------------------------------------------


def alike_fits(a: Term, b: Term, c: Term, one: Alike[a, b], e: Fits[b, c]) -> Fits[a, c]:
    match e:
        case Same(alike):
            return Same(alike_then(b, one, alike))
        case Grow(n, m, left, right, small):
            return Grow(n, m, reaches_sort(a, n, alike_then(b, one, alike_reduct(b, left))), right, small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            match reaches_prod(a, p, q, alike_then(b, one, alike_reduct(b, left))):
                case Reach(p0, q0, by, same_domain, same_result):
                    return Follow(p0, q0, p1, q1, by, right, alike_then(p, same_domain, domain), alike_fits(q0, q, q1, same_result, result))


def fits_alike(a: Term, b: Term, c: Term, e: Fits[a, b], two: Alike[b, c]) -> Fits[a, c]:
    match e:
        case Same(alike):
            return Same(alike_then(b, alike, two))
        case Grow(n, m, left, right, small):
            return Grow(n, m, left, reaches_sort(c, m, alike_then(b, alike_turn(two), alike_reduct(b, right))), small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            match reaches_prod(c, p1, q1, alike_then(b, alike_turn(two), alike_reduct(b, right))):
                case Reach(p2, q2, by, same_domain, same_result):
                    return Follow(
                        p, q, p2, q2, left, by, alike_then(p1, domain, alike_turn(same_domain)), fits_alike(q, q1, q2, result, alike_turn(same_result))
                    )


def two_reducts(b: Term, u: Term, v: Term, left: Pars[b, u], right: Pars[b, v]) -> Alike[u, v]:
    return alike_then(b, alike_turn(alike_reduct(b, left)), alike_reduct(b, right))


def grow_then(a: Term, c: Term, n: Nat, m: Nat, n1: Nat, m1: Nat, left: Pars[a, Sort(n)], right: Pars[c, Sort(m1)], small: Small[n, m], e: Eq[
    Sort(m), Sort(n1)
], small1: Small[n1, m1]) -> Fits[a, c]:
    match e:
        case Refl():
            return Grow(n, m1, left, right, small_then(n, m, m1, small, small1))


def no_fit(a: Term, c: Term, e: Empty) -> Fits[a, c]:
    return impossible(e)


def fits_then(a: Term, b: Term, c: Term, one: Fits[a, b], two: Fits[b, c]) -> Fits[a, c]:
    match one, two:
        case (Same(alike), _):
            return alike_fits(a, b, c, alike, two)
        case (_, Same(alike)):
            return fits_alike(a, b, c, one, alike)
        case (Grow(n, m, left, right, small), Grow(n1, m1, left1, right1, small1)):
            return grow_then(a, c, n, m, n1, m1, left, right1, small, sort_alike(m, n1, two_reducts(b, Sort(m), Sort(n1), right, left1)), small1)
        case (Grow(_, m, _, right, _), Follow(p, q, _, _, left1, _, _, _)):
            return no_fit(a, c, sort_is_no_prod(m, p, q, two_reducts(b, Sort(m), Prod(p, q), right, left1)))
        case (Follow(_, _, p, q, _, right, _, _), Grow(n, _, left1, _, _)):
            return no_fit(a, c, sort_is_no_prod(n, p, q, two_reducts(b, Sort(n), Prod(p, q), left1, right)))
        case (Follow(p, q, p1, q1, left, right, domain, result), Follow(p2, q2, p3, q3, left1, right1, domain1, result1)):
            match prod_alike(p1, q1, p2, q2, two_reducts(b, Prod(p1, q1), Prod(p2, q2), right, left1)):
                case Both(same_domain, same_result):
                    return Follow(
                        p, q, p3, q3, left, right1, alike_then(p1, domain, alike_then(p2, same_domain, domain1)),
                        fits_then(q, q1, q3, result, alike_fits(q1, q2, q3, same_result, result1)),
                    )


# -- what fits what ----------------------------------------------------------


def no_parts_of(a: Term, b: Term, c: Term, d: Term, e: Empty) -> And[Alike[a, c], Fits[b, d]]:
    return impossible(e)


def prod_fits(a: Term, b: Term, c: Term, d: Term, e: Fits[Prod(a, b), Prod(c, d)]) -> And[Alike[a, c], Fits[b, d]]:
    match e:
        case Same(alike):
            match prod_alike(a, b, c, d, alike):
                case Both(domain, result):
                    return Both(domain, Same(result))
        case Grow(n, _, left, _, _):
            return no_parts_of(a, b, c, d, sort_is_no_prod(n, a, b, alike_turn(alike_reduct(Prod(a, b), left))))
        case Follow(p, q, p1, q1, left, right, domain, result):
            match prod_alike(a, b, p, q, alike_reduct(Prod(a, b), left)), prod_alike(c, d, p1, q1, alike_reduct(Prod(c, d), right)):
                case (Both(ap, bq), Both(cp, dq)):
                    return Both(alike_then(p, ap, alike_then(p1, domain, alike_turn(cp))), fits_alike(b, q1, d, alike_fits(b, q, q1, bq, result), alike_turn(dq)))


def sort_fits_no_prod(n: Nat, a: Term, b: Term, e: Fits[Sort(n), Prod(a, b)]) -> Empty:
    match e:
        case Same(alike):
            return sort_is_no_prod(n, a, b, alike)
        case Grow(_, m, _, right, _):
            return sort_is_no_prod(m, a, b, alike_turn(alike_reduct(Prod(a, b), right)))
        case Follow(p, q, _, _, left, _, _, _):
            return sort_is_no_prod(n, p, q, alike_reduct(Sort(n), left))


type BelowSort[a: Term, n: Nat] = Exists[Nat, lambda m: And[Pars[a, Sort(m)], Small[m, n]]]


def same_small(n: Nat, m: Nat, k: Nat, small: Small[n, m], e: Eq[Sort(m), Sort(k)]) -> Small[n, k]:
    match e:
        case Refl():
            return small


def no_sort_below(a: Term, n: Nat, e: Empty) -> BelowSort[a, n]:
    return impossible(e)


def below_sort(a: Term, n: Nat, e: Fits[a, Sort(n)]) -> BelowSort[a, n]:
    """What fits a universe reduces to one that is no larger."""
    match e:
        case Same(alike):
            return Pair(n, Both(reaches_sort(a, n, alike), small_same(n)))
        case Grow(k, m, left, right, small):
            return Pair(k, Both(left, same_small(k, m, n, small, sort_alike(m, n, alike_turn(alike_reduct(Sort(n), right))))))
        case Follow(_, _, p, q, _, right, _, _):
            return no_sort_below(a, n, sort_is_no_prod(n, p, q, alike_reduct(Sort(n), right)))


def smaller_still(n: Nat, k: Nat, m: Nat, e: Eq[Sort(n), Sort(k)], small: Small[k, m]) -> Small[n, m]:
    match e:
        case Refl():
            return small


def sort_fits(n: Nat, m: Nat, e: Fits[Sort(n), Sort(m)]) -> Small[n, m]:
    match below_sort(Sort(n), m, e):
        case Pair(k, Both(left, small)):
            return smaller_still(n, k, m, sort_alike(n, k, alike_reduct(Sort(n), left)), small)


class BelowProd[a: Term, p: Term, q: Term](Data):
    pass


@dataclass(frozen=True)
class IsBelow[a: Term, p: Term, q: Term](BelowProd[a, p, q]):
    p1: Term
    q1: Term
    by: Pars[a, Prod(p1, q1)]
    domain: Alike[p1, p]
    result: Fits[q1, q]


def no_prod_below(a: Term, p: Term, q: Term, e: Empty) -> BelowProd[a, p, q]:
    return impossible(e)


def below_prod(a: Term, p: Term, q: Term, e: Fits[a, Prod(p, q)]) -> BelowProd[a, p, q]:
    """What fits a function type reduces to one."""
    match e:
        case Same(alike):
            match reaches_prod(a, p, q, alike):
                case Reach(p1, q1, by, domain, result):
                    return IsBelow(p1, q1, by, domain, Same(result))
        case Grow(_, m, _, right, _):
            return no_prod_below(a, p, q, sort_is_no_prod(m, p, q, alike_turn(alike_reduct(Prod(p, q), right))))
        case Follow(p1, q1, p2, q2, left, right, domain, result):
            match prod_alike(p, q, p2, q2, alike_reduct(Prod(p, q), right)):
                case Both(same_domain, same_result):
                    return IsBelow(p1, q1, left, alike_then(p2, domain, alike_turn(same_domain)), fits_alike(q1, q2, q, result, alike_turn(same_result)))


# -- the type of numbers fits only itself ------------------------------------


def reaches_num(a: Term, e: Alike[a, Num()]) -> Pars[a, Num()]:
    match e:
        case Meet(_, left, right):
            match num_stays(right):
                case Refl():
                    return left


def no_num_here(a: Term, e: Empty) -> Pars[a, Num()]:
    return impossible(e)


def below_num(a: Term, e: Fits[a, Num()]) -> Pars[a, Num()]:
    """What fits the type of numbers reduces to it."""
    match e:
        case Same(alike):
            return reaches_num(a, alike)
        case Grow(_, m, _, right, _):
            return no_num_here(a, num_is_no_sort(m, alike_reduct(Num(), right)))
        case Follow(_, _, p, q, _, right, _, _):
            return no_num_here(a, num_is_no_prod(p, q, alike_reduct(Num(), right)))


def above_num(c: Term, e: Fits[Num(), c]) -> Pars[c, Num()]:
    """The type of numbers fits only what reduces to it."""
    match e:
        case Same(alike):
            return reaches_num(c, alike_turn(alike))
        case Grow(n, _, left, _, _):
            return no_num_here(c, num_is_no_sort(n, alike_reduct(Num(), left)))
        case Follow(p, q, _, _, left, _, _, _):
            return no_num_here(c, num_is_no_prod(p, q, alike_reduct(Num(), left)))


def num_fits_no_prod(a: Term, b: Term, e: Fits[Num(), Prod(a, b)]) -> Empty:
    return num_no_parts(a, b, prod_stays(a, b, above_num(Prod(a, b), e)))


def num_fits_no_sort(n: Nat, e: Fits[Num(), Sort(n)]) -> Empty:
    return num_not_sort(n, sort_stays(n, above_num(Sort(n), e)))


def sort_fits_no_num(n: Nat, e: Fits[Sort(n), Num()]) -> Empty:
    return num_not_sort(n, sort_stays(n, below_num(Sort(n), e)))


def prod_fits_no_num(a: Term, b: Term, e: Fits[Prod(a, b), Num()]) -> Empty:
    return num_no_parts(a, b, prod_stays(a, b, below_num(Prod(a, b), e)))
