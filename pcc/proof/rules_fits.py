"""When a term of one type may stand where another type is asked for.

A universe holds the members of the smaller ones, and a function type follows
its result type. The domain of a function type and everything else must have a
common reduct after erasing lambda labels and allowing eta. The type of
numbers fits only its comparison class. Ordinary head reduction for typed
inputs is recovered separately in rules_eta_lift.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Empty, Eq, Exists, Pair, Refl, cong
from pcc.proof.rules_erasure import (
    Ext, apart_num_prod, apart_num_sort, apart_sort_prod, beta, erase, ext_products, ext_rename, ext_sorts, ext_subst,
)
from pcc.proof.rules_extensional import same, through, turn
from pcc.proof.rules_reduction import Alike, alike_rename, alike_subst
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
class Equivalent[a: Term, c: Term](Fits[a, c]):
    equal: Ext[a, c]


@dataclass(frozen=True)
class Grow[a: Term, c: Term](Fits[a, c]):
    n: Nat
    m: Nat
    left: Ext[a, Sort(n)]
    right: Ext[c, Sort(m)]
    small: Small[n, m]


@dataclass(frozen=True)
class Follow[a: Term, c: Term](Fits[a, c]):
    p: Term
    q: Term
    p1: Term
    q1: Term
    left: Ext[a, Prod(p, q)]
    right: Ext[c, Prod(p1, q1)]
    domain: Ext[p, p1]
    result: Fits[q, q1]


def fits_rename(rho: Rename, a: Term, c: Term, e: Fits[a, c]) -> Fits[rename(rho, a), rename(rho, c)]:
    match e:
        case Same(alike):
            return Same(alike_rename(rho, a, c, alike))
        case Equivalent(equal):
            return Equivalent(ext_rename(rho, a, c, equal))
        case Grow(n, m, left, right, small):
            return Grow(n, m, ext_rename(rho, a, Sort(n), left), ext_rename(rho, c, Sort(m), right), small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            return Follow(
                rename(rho, p), rename(lambda x: ext(rho, x), q), rename(rho, p1), rename(lambda x: ext(rho, x), q1),
                ext_rename(rho, a, Prod(p, q), left), ext_rename(rho, c, Prod(p1, q1), right), ext_rename(rho, p, p1, domain),
                fits_rename(lambda x: ext(rho, x), q, q1, result),
            )


def fits_subst(s: Subst, a: Term, c: Term, e: Fits[a, c]) -> Fits[subst(s, a), subst(s, c)]:
    match e:
        case Same(alike):
            return Same(alike_subst(s, a, c, alike))
        case Equivalent(equal):
            return Equivalent(ext_subst(s, a, c, equal))
        case Grow(n, m, left, right, small):
            return Grow(n, m, ext_subst(s, a, Sort(n), left), ext_subst(s, c, Sort(m), right), small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            return Follow(
                subst(s, p), subst(lambda x: exts(s, x), q), subst(s, p1), subst(lambda x: exts(s, x), q1),
                ext_subst(s, a, Prod(p, q), left), ext_subst(s, c, Prod(p1, q1), right), ext_subst(s, p, p1, domain),
                fits_subst(lambda x: exts(s, x), q, q1, result),
            )


# -- fitting is an order -----------------------------------------------------


def ext_fits(a: Term, b: Term, c: Term, one: Ext[a, b], e: Fits[b, c]) -> Fits[a, c]:
    match e:
        case Same(alike):
            return Equivalent(through(erase(b), one, beta(b, c, alike)))
        case Equivalent(equal):
            return Equivalent(through(erase(b), one, equal))
        case Grow(n, m, left, right, small):
            return Grow(n, m, through(erase(b), one, left), right, small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            return Follow(p, q, p1, q1, through(erase(b), one, left), right, domain, result)


def fits_ext(a: Term, b: Term, c: Term, e: Fits[a, b], two: Ext[b, c]) -> Fits[a, c]:
    match e:
        case Same(alike):
            return Equivalent(through(erase(b), beta(a, b, alike), two))
        case Equivalent(equal):
            return Equivalent(through(erase(b), equal, two))
        case Grow(n, m, left, right, small):
            return Grow(n, m, left, through(erase(b), turn(two), right), small)
        case Follow(p, q, p1, q1, left, right, domain, result):
            return Follow(p, q, p1, q1, left, through(erase(b), turn(two), right), domain, result)


def alike_fits(a: Term, b: Term, c: Term, one: Alike[a, b], e: Fits[b, c]) -> Fits[a, c]:
    return ext_fits(a, b, c, beta(a, b, one), e)


def fits_alike(a: Term, b: Term, c: Term, e: Fits[a, b], two: Alike[b, c]) -> Fits[a, c]:
    return fits_ext(a, b, c, e, beta(b, c, two))


def grow_then(a: Term, c: Term, n: Nat, m: Nat, n1: Nat, m1: Nat, left: Ext[a, Sort(n)], right: Ext[c, Sort(m1)], small: Small[n, m], e: Eq[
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
        case (Equivalent(equal), _):
            return ext_fits(a, b, c, equal, two)
        case (_, Equivalent(equal)):
            return fits_ext(a, b, c, one, equal)
        case (Grow(n, m, left, right, small), Grow(n1, m1, left1, right1, small1)):
            return grow_then(a, c, n, m, n1, m1, left, right1, small, ext_sorts(m, n1, through(erase(b), turn(right), left1)), small1)
        case (Grow(_, m, _, right, _), Follow(p, q, _, _, left1, _, _, _)):
            return no_fit(a, c, apart_sort_prod(m, p, q, through(erase(b), turn(right), left1)))
        case (Follow(_, _, p, q, _, right, _, _), Grow(n, _, left1, _, _)):
            return no_fit(a, c, apart_sort_prod(n, p, q, through(erase(b), turn(left1), right)))
        case (Follow(p, q, p1, q1, left, right, domain, result), Follow(p2, q2, p3, q3, left1, right1, domain1, result1)):
            match ext_products(p1, q1, p2, q2, through(erase(b), turn(right), left1)):
                case Both(same_domain, same_result):
                    return Follow(
                        p, q, p3, q3, left, right1, through(erase(p1), domain, through(erase(p2), same_domain, domain1)),
                        fits_then(q, q1, q3, result, ext_fits(q1, q2, q3, same_result, result1)),
                    )


# -- what fits what ----------------------------------------------------------


def no_parts_of(a: Term, b: Term, c: Term, d: Term, e: Empty) -> And[Ext[a, c], Fits[b, d]]:
    return impossible(e)


def prod_fits(a: Term, b: Term, c: Term, d: Term, e: Fits[Prod(a, b), Prod(c, d)]) -> And[Ext[a, c], Fits[b, d]]:
    match e:
        case Same(alike):
            match ext_products(a, b, c, d, beta(Prod(a, b), Prod(c, d), alike)):
                case Both(domain, result):
                    return Both(domain, Equivalent(result))
        case Equivalent(equal):
            match ext_products(a, b, c, d, equal):
                case Both(domain, result):
                    return Both(domain, Equivalent(result))
        case Grow(n, _, left, _, _):
            return no_parts_of(a, b, c, d, apart_sort_prod(n, a, b, turn(left)))
        case Follow(p, q, p1, q1, left, right, domain, result):
            match ext_products(a, b, p, q, left), ext_products(c, d, p1, q1, right):
                case (Both(ap, bq), Both(cp, dq)):
                    return Both(
                        through(erase(p), ap, through(erase(p1), domain, turn(cp))),
                        fits_ext(b, q1, d, ext_fits(b, q, q1, bq, result), turn(dq)),
                    )


type BelowSort[a: Term, n: Nat] = Exists[Nat, lambda m: And[Ext[a, Sort(m)], Small[m, n]]]


def same_small(n: Nat, m: Nat, k: Nat, small: Small[n, m], e: Eq[Sort(m), Sort(k)]) -> Small[n, k]:
    match e:
        case Refl():
            return small


def no_sort_below(a: Term, n: Nat, e: Empty) -> BelowSort[a, n]:
    return impossible(e)


def below_sort(a: Term, n: Nat, e: Fits[a, Sort(n)]) -> BelowSort[a, n]:
    """What fits a universe is equivalent to one that is no larger."""
    match e:
        case Same(alike):
            return Pair(n, Both(beta(a, Sort(n), alike), small_same(n)))
        case Equivalent(equal):
            return Pair(n, Both(equal, small_same(n)))
        case Grow(k, m, left, right, small):
            return Pair(k, Both(left, same_small(k, m, n, small, ext_sorts(m, n, turn(right)))))
        case Follow(_, _, p, q, _, right, _, _):
            return no_sort_below(a, n, apart_sort_prod(n, p, q, right))


def smaller_still(n: Nat, k: Nat, m: Nat, e: Eq[Sort(n), Sort(k)], small: Small[k, m]) -> Small[n, m]:
    match e:
        case Refl():
            return small


def sort_fits(n: Nat, m: Nat, e: Fits[Sort(n), Sort(m)]) -> Small[n, m]:
    match below_sort(Sort(n), m, e):
        case Pair(k, Both(left, small)):
            return smaller_still(n, k, m, ext_sorts(n, k, left), small)


class BelowProd[a: Term, p: Term, q: Term](Data):
    pass


@dataclass(frozen=True)
class IsBelow[a: Term, p: Term, q: Term](BelowProd[a, p, q]):
    p1: Term
    q1: Term
    by: Ext[a, Prod(p1, q1)]
    domain: Ext[p1, p]
    result: Fits[q1, q]


def no_prod_below(a: Term, p: Term, q: Term, e: Empty) -> BelowProd[a, p, q]:
    return impossible(e)


def below_prod(a: Term, p: Term, q: Term, e: Fits[a, Prod(p, q)]) -> BelowProd[a, p, q]:
    """What fits a function type is equivalent to one."""
    match e:
        case Same(alike):
            return IsBelow(p, q, beta(a, Prod(p, q), alike), same(erase(p)), Equivalent(same(erase(q))))
        case Equivalent(equal):
            return IsBelow(p, q, equal, same(erase(p)), Equivalent(same(erase(q))))
        case Grow(_, m, _, right, _):
            return no_prod_below(a, p, q, apart_sort_prod(m, p, q, turn(right)))
        case Follow(p1, q1, p2, q2, left, right, domain, result):
            match ext_products(p, q, p2, q2, right):
                case Both(same_domain, same_result):
                    return IsBelow(p1, q1, left, through(erase(p2), domain, turn(same_domain)), fits_ext(q1, q2, q, result, turn(same_result)))


def sort_fits_no_prod(n: Nat, a: Term, b: Term, e: Fits[Sort(n), Prod(a, b)]) -> Empty:
    match below_prod(Sort(n), a, b, e):
        case IsBelow(p, q, by, _, _):
            return apart_sort_prod(n, p, q, by)


def prod_fits_no_sort(a: Term, b: Term, n: Nat, e: Fits[Prod(a, b), Sort(n)]) -> Empty:
    match below_sort(Prod(a, b), n, e):
        case Pair(m, Both(by, _)):
            return apart_sort_prod(m, a, b, turn(by))


# -- the type of numbers fits only itself ------------------------------------


def no_num_here(a: Term, e: Empty) -> Ext[a, Num()]:
    return impossible(e)


def below_num(a: Term, e: Fits[a, Num()]) -> Ext[a, Num()]:
    """What fits the type of numbers is equivalent to it."""
    match e:
        case Same(alike):
            return beta(a, Num(), alike)
        case Equivalent(equal):
            return equal
        case Grow(_, m, _, right, _):
            return no_num_here(a, apart_num_sort(m, right))
        case Follow(_, _, p, q, _, right, _, _):
            return no_num_here(a, apart_num_prod(p, q, right))


def above_num(c: Term, e: Fits[Num(), c]) -> Ext[c, Num()]:
    """The type of numbers fits only what is equivalent to it."""
    match e:
        case Same(alike):
            return turn(beta(Num(), c, alike))
        case Equivalent(equal):
            return turn(equal)
        case Grow(n, _, left, _, _):
            return no_num_here(c, apart_num_sort(n, left))
        case Follow(p, q, _, _, left, _, _, _):
            return no_num_here(c, apart_num_prod(p, q, left))


def num_fits_no_prod(a: Term, b: Term, e: Fits[Num(), Prod(a, b)]) -> Empty:
    return apart_num_prod(a, b, turn(above_num(Prod(a, b), e)))


def num_fits_no_sort(n: Nat, e: Fits[Num(), Sort(n)]) -> Empty:
    return apart_num_sort(n, turn(above_num(Sort(n), e)))


def sort_fits_no_num(n: Nat, e: Fits[Sort(n), Num()]) -> Empty:
    return apart_num_sort(n, turn(below_num(Sort(n), e)))


def prod_fits_no_num(a: Term, b: Term, e: Fits[Prod(a, b), Num()]) -> Empty:
    return apart_num_prod(a, b, turn(below_num(Prod(a, b), e)))
