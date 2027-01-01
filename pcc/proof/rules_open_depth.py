"""A decreasing measure for inspecting higher-order arguments.

Fresh variables cost no additional descent. An argument containing the
target costs strictly more than inspecting its opened body. The measure
ignores the domain of a product because occurrence there is a scan.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, suc_add
from pcc.proof.prelude import (
    And, Both, Cons, Dec, Eq, Exists, Just, Nil, No, Pair, Refl, Yes, absurd, cong, cong2, subst as transport, sym, trans,
)
from pcc.proof.rules_check import num_type, sort_type, succ_type, zero_type
from pcc.proof.rules_consistent import pars_app
from pcc.proof.rules_falsity import IsSort, prod_type
from pcc.proof.rules_fits import Small, larger, small_left, small_right, small_same, small_then, num_fits_no_prod, sort_fits_no_prod
from pcc.proof.rules_normal import NeApp, NeRec, NeVar, Neutral, NfLam, NfNeutral, NfNum, NfProd, NfSort, NfSucc, NfZero, Normal
from pcc.proof.rules_observe import domains, opened
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import occurrence, unmentioned
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_reduction import Go, ParBeta, ParVar, Pars, Stay, par_same, pars_rename, pars_then
from pcc.proof.rules_run_total import fresh, opened_body
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Rename, Sort, Succ, Term, Var, Zero, ext, rename, shift
from pcc.proof.rules_typing import Typed, typed_pars, Valid, type_sort, prod_parts, More, ProdPart
from pcc.proof.runtime import Nat, Pi, suc
from pcc.proof.terminate import same_number


def charge(i: Nat, x: Term, n: Nat) -> Nat:
    match x:
        case Var(j):
            return suc(n) if j == i else 0
        case _:
            return suc(n)


def cost(i: Nat, t: Term) -> Nat:
    match t:
        case Prod(_, b):
            return suc(cost(suc(i), b))
        case Lam(_, b):
            return cost(suc(i), b)
        case App(f, x):
            return larger(cost(i, f), charge(i, x, cost(i, x)))
        case _:
            return 0


def variable(i: Nat, j: Nat, d: Dec[Eq[j, i]], h: Eq[occurrence(i, Just(Var(j))), True]) -> Eq[charge(i, Var(j), 0), 1]:
    match d:
        case Yes(e):
            return cong(lambda b: 1 if b else 0, trans(cong(lambda a: a == i, e), nat_eq_refl(i)))
        case No(apart):
            return absurd(contradiction(trans(sym(unmentioned(i, Just(Var(j)), lambda s: lambda u: lambda off: off(j)(apart))), h)))


def charged(i: Nat, x: Term, h: Eq[occurrence(i, Just(x)), True]) -> Eq[charge(i, x, cost(i, x)), suc(cost(i, x))]:
    match x:
        case Var(j):
            return variable(i, j, same_number(j, i), h)
        case _:
            return Refl()


type Keeps[r: Rename, i: Nat, j: Nat] = Pi[Nat, lambda k: Eq[r(k) == j, k == i]]


def extended(r: Rename, i: Nat, j: Nat, keep: Keeps[r, i, j], x: Nat) -> Eq[ext(r, x) == suc(j), x == suc(i)]:
    match x:
        case 0:
            return Refl()
        case _:
            return keep(x - 1)


def renamed_charge(r: Rename, i: Nat, j: Nat, keep: Keeps[r, i, j], t: Term, n: Nat) -> Eq[
    charge(j, rename(r, t), n), charge(i, t, n)
]:
    match t:
        case Var(k):
            return cong(lambda b: suc(n) if b else 0, keep(k))
        case _:
            return Refl()


def renamed(r: Rename, i: Nat, j: Nat, keep: Keeps[r, i, j], t: Term) -> Eq[cost(j, rename(r, t)), cost(i, t)]:
    match t:
        case Prod(_, b):
            return cong(suc, renamed(lambda x: ext(r, x), suc(i), suc(j), lambda x: extended(r, i, j, keep, x), b))
        case Lam(_, b):
            return renamed(lambda x: ext(r, x), suc(i), suc(j), lambda x: extended(r, i, j, keep, x), b)
        case App(f, x):
            return cong2(lambda a: lambda b: larger(a, b), renamed(r, i, j, keep, f), trans(
                cong(lambda n: charge(j, rename(r, x), n), renamed(r, i, j, keep, x)),
                renamed_charge(r, i, j, keep, x, cost(i, x)),
            ))
        case _:
            return Refl()


def normal_rename(r: Rename, t: Term, nf: Normal[t]) -> Normal[rename(r, t)]:
    match t, nf:
        case (_, NfNeutral(ne)):
            return NfNeutral(neutral_rename(r, t, ne))
        case (Sort(_), NfSort()):
            return NfSort()
        case (Num(), NfNum()):
            return NfNum()
        case (Zero(), NfZero()):
            return NfZero()
        case (Succ(n), NfSucc(h)):
            return NfSucc(normal_rename(r, n, h))
        case (Prod(a, b), NfProd(x, y)):
            return NfProd(normal_rename(r, a, x), normal_rename(lambda z: ext(r, z), b, y))
        case (Lam(a, b), NfLam(x, y)):
            return NfLam(normal_rename(r, a, x), normal_rename(lambda z: ext(r, z), b, y))


def neutral_rename(r: Rename, t: Term, ne: Neutral[t]) -> Neutral[rename(r, t)]:
    match t, ne:
        case (Var(_), NeVar()):
            return NeVar()
        case (App(f, x), NeApp(fn, arg)):
            return NeApp(neutral_rename(r, f, fn), normal_rename(r, x, arg))
        case (Rec(p, z, s, n), NeRec(a, b, c, d)):
            return NeRec(normal_rename(r, p, a), normal_rename(r, z, b), normal_rename(r, s, c), neutral_rename(r, n, d))


type Next[i: Nat, x: Term] = Exists[Term, lambda y: And[
    Pars[App(shift(x), Var(0)), y], And[Normal[y], Eq[cost(suc(i), y), cost(i, x)]]
]]


def beta(a: Term, b: Term) -> Pars[App(shift(Lam(a, b)), Var(0)), b]:
    body = rename(lambda j: ext(suc, j), b)
    return transport(lambda t: Pars[App(shift(Lam(a, b)), Var(0)), t], opened_body(b),
                     Go(ParBeta(par_same(body), ParVar()), Stay()))


def right_zero(n: Nat) -> Eq[larger(n, 0), n]:
    match n:
        case 0:
            return Refl()
        case _:
            return Refl()


def advance(
    ctx: Terms, i: Nat, a: Term, b: Term, x: Term, nf: Normal[x], d: Typed[ctx, x, Prod(a, b)],
) -> Next[i, x]:
    match x, nf:
        case (_, NfNeutral(ne)):
            return Pair(App(shift(x), Var(0)), Both(Stay(), Both(
                NfNeutral(NeApp(neutral_rename(suc, x, ne), NfNeutral(NeVar()))),
                trans(right_zero(cost(suc(i), shift(x))), renamed(suc, i, suc(i), lambda j: Refl(), x)),
            )))
        case (Lam(c, y), NfLam(_, h)):
            return Pair(y, Both(beta(c, y), Both(h, Refl())))
        case (Sort(n), NfSort()):
            return absurd(sort_fits_no_prod(suc(n), a, b, sort_type(ctx, n, Prod(a, b), d)))
        case (Prod(c, e), NfProd(_, _)):
            match prod_type(ctx, c, e, Prod(a, b), d):
                case IsSort(n, fits):
                    return absurd(sort_fits_no_prod(n, a, b, fits))
        case (Num(), NfNum()):
            return absurd(sort_fits_no_prod(0, a, b, num_type(ctx, Prod(a, b), d)))
        case (Zero(), NfZero()):
            return absurd(num_fits_no_prod(a, b, zero_type(ctx, Prod(a, b), d)))
        case (Succ(n), NfSucc(_)):
            return absurd(num_fits_no_prod(a, b, succ_type(ctx, n, Prod(a, b), d)))


def lift_path(k: Term, x: Term, y: Term, p: Pars[x, y]) -> Pars[opened(k, x), opened(k, y)]:
    match k:
        case Prod(a, b):
            return lift_path(b, App(shift(x), Var(0)), App(shift(y), Var(0)), pars_app(Var(0), pars_rename(suc, x, p)))
        case _:
            return p


type Opened[i: Nat, k: Term, x: Term] = Exists[Term, lambda y: And[
    Pars[opened(k, x), y], And[Normal[y], Eq[cost(i + width(domains(k)), y), cost(i, x)]]
]]


def open_normal(ctx: Terms, i: Nat, k: Term, x: Term, nf: Normal[x], valid: Valid[ctx], d: Typed[ctx, x, k]) -> Opened[i, k, x]:
    match k:
        case Prod(a, b):
            match advance(ctx, i, a, b, x, nf, d), type_sort(ctx, x, k, valid, d):
                case (Pair(y, Both(path, Both(h, same))), Pair(n, dk)):
                    match prod_parts(ctx, a, b, Sort(n), dk):
                        case ProdPart(l, _, da, _):
                            inner = More(l, valid, da)
                            dy = typed_pars(Cons(a, ctx), App(shift(x), Var(0)), b, inner, fresh(ctx, a, b, x, d), path)
                            match open_normal(Cons(a, ctx), suc(i), b, y, h, inner, dy):
                                case Pair(z, Both(more, Both(done, eq))):
                                    return Pair(z, Both(pars_then(lift_path(b, App(shift(x), Var(0)), y, path), more),
                                                        Both(done, trans(cong(lambda j: cost(j, z), sym(suc_add(i, width(domains(b))))),
                                                                         trans(eq, same)))))
        case _:
            return Pair(x, Both(Stay(), Both(nf, Refl())))


def prefix(i: Nat, f: Term, xs: Terms) -> Small[cost(i, f), cost(i, apply(f, xs))]:
    match xs:
        case Nil():
            return small_same(cost(i, f))
        case Cons(x, rest):
            return small_then(cost(i, f), cost(i, App(f, x)), cost(i, apply(f, xs)),
                              small_left(cost(i, f), charge(i, x, cost(i, x))), prefix(i, App(f, x), rest))


def smaller(i: Nat, f: Term, x: Term, rest: Terms, hit: Eq[occurrence(i, Just(x)), True]) -> Small[
    suc(cost(i, x)), cost(i, apply(App(f, x), rest))
]:
    return transport(lambda n: Small[n, cost(i, apply(App(f, x), rest))], charged(i, x, hit),
                     small_then(charge(i, x, cost(i, x)), cost(i, App(f, x)), cost(i, apply(App(f, x), rest)),
                                small_right(cost(i, f), charge(i, x, cost(i, x))), prefix(i, App(f, x), rest)))
