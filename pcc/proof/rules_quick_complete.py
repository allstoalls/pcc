"""How many rounds suffice for the quick checker.

A complete development takes at least the redexes of any one parallel
step. On normal forms the Boolean comparison recognizes exactly Fits.
"""
from __future__ import annotations
from pcc.proof.prelude import Both, Eq, Pair, Refl, cong, subst, sym, trans
from pcc.proof.rules_check import find_fits, settle, settles
from pcc.proof.rules_decide import one_normal, prod_normal
from pcc.proof.rules_fits import Fits, Follow, Grow, Same, Small, larger, one_less, small_same
from pcc.proof.rules_normal import Normal, normal_par, normal_pars
from pcc.proof.rules_quick import bands, does_fit, does_fit_is, from_just, nat_same, term_same
from pcc.proof.rules_reduction import Go, Par, Pars, Stay, develop, target, triangle
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero
from pcc.proof.runtime import Nat, impossible, suc


def rounds[t: Term, k: Term](run: Pars[t, k]) -> Nat:
    match run:
        case Stay():
            return 0
        case Go(_, tail):
            return suc(rounds(tail))


def settle_par[k: Term](fuel: Nat, t: Term, r: Par[t, k]) -> Par[settle(fuel, t), settle(fuel, k)]:
    match fuel:
        case 0:
            return r
        case _:
            match target(t, r):
                case Pair(j, Refl()):
                    return settle_par(fuel - 1, develop(t), triangle(j, triangle(t, r)))


def settle_enough(t: Term, k: Term, run: Pars[t, k], normal: Normal[k], fuel: Nat, ok: Small[rounds(run), fuel]) -> Eq[settle(fuel, t), k]:
    """Every budget at least the length of the run gives the same normal form."""
    match run, fuel:
        case (Stay(), _):
            return normal_pars(t, normal, settles(fuel, t))
        case (Go(_, _), 0):
            return impossible(ok)
        case (Go(head, tail), _):
            match target(t, head):
                case Pair(j, Refl()):
                    e = settle_enough(j, k, tail, normal, fuel - 1, one_less(larger(rounds(tail), fuel - 1), fuel - 1, ok))
                    return trans(normal_par(
                        settle(fuel - 1, j), subst(lambda x: Normal[x], sym(e), normal), settle_par(fuel - 1, j, triangle(t, head))
                    ), e)


def same_nat_self(n: Nat) -> Eq[nat_same(n, n), True]:
    match n:
        case 0:
            return Refl()
        case _:
            return same_nat_self(n - 1)


def same_term_self(t: Term) -> Eq[term_same(t, t), True]:
    match t:
        case Var(i):
            return same_nat_self(i)
        case Sort(i):
            return same_nat_self(i)
        case Prod(a, b):
            return bands(same_term_self(a), same_term_self(b))
        case Lam(a, b):
            return bands(same_term_self(a), same_term_self(b))
        case App(f, a):
            return bands(same_term_self(f), same_term_self(a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(m):
            return same_term_self(m)
        case Rec(p, z, s, n):
            return bands(same_term_self(p), bands(same_term_self(z), bands(same_term_self(s), same_term_self(n))))


def fits_self(t: Term) -> Eq[does_fit(t, t), True]:
    match t:
        case Sort(i):
            return trans(cong(lambda k: nat_same(k, i), small_same(i)), same_nat_self(i))
        case Prod(a, b):
            return bands(same_term_self(a), fits_self(b))
        case _:
            return same_term_self(t)


def normal_fits_yes(k: Term, j: Term, hk: Normal[k], hj: Normal[j], fits: Fits[k, j]) -> Eq[does_fit(k, j), True]:
    match fits:
        case Same(alike):
            match one_normal(k, j, hk, hj, alike):
                case Refl():
                    return fits_self(k)
        case Grow(i, m, left, right, small):
            match normal_pars(k, hk, left), normal_pars(j, hj, right):
                case (Refl(), Refl()):
                    return trans(cong(lambda x: nat_same(x, m), small), same_nat_self(m))
        case Follow(a, b, c, d, left, right, domain, result):
            match normal_pars(k, hk, left), normal_pars(j, hj, right):
                case (Refl(), Refl()):
                    match prod_normal(a, b, hk), prod_normal(c, d, hj):
                        case (Both(ha, hb), Both(hc, hd)):
                            return bands(
                                trans(cong(lambda x: term_same(a, x), sym(one_normal(a, c, ha, hc, domain))), same_term_self(a)),
                                normal_fits_yes(b, d, hb, hd, result),
                            )


def yes_fits(k: Term, j: Term, yes: Eq[does_fit(k, j), True]) -> Fits[k, j]:
    return from_just(find_fits(k, j), trans(does_fit_is(k, j), yes))
