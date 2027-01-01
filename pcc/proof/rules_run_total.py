"""Compute an adequate normalization limit from any path to a normal form.

The bounded reader stops on the first normal form. We stabilize its
actual certificate, including its chosen path. No proof irrelevance is
assumed. Opening a higher-order argument at fresh neutrals yields
another typed term to which the same construction applies.
"""
from __future__ import annotations

from pcc.proof.prelude import And, Both, Cons, Eq, Exists, Inl, Inr, Just, Maybe, Nothing, Or, Pair, Refl, cong, cong2, subst as transport, sym, trans
from pcc.proof.rules_check import settle
from pcc.proof.rules_consistent import height
from pcc.proof.rules_fits import Small, larger, one_less, small_same
from pcc.proof.rules_normal import (
    Halts, NeApp, NeRec, NeVar, NfLam, NfNeutral, NfNum, NfProd, NfSort, NfSucc, NfZero, Normal,
    Tower, first_part, halts_so_high, valid_height,
)
from pcc.proof.rules_observe import domains, opened
from pcc.proof.rules_quick_complete import rounds, settle_enough
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_reduction import Go, Stay, develop, par_same, triangle
from pcc.proof.rules_spine import abstraction, application, normal, product, progress, recursion, run, stop, successor
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, ext, first, ids, put_in, rename, shift, subst_cong, subst_ids, subst_rename,
)
from pcc.proof.rules_typing import Here, More, OfApp, OfVar, ProdPart, Typed, Valid, prod_parts, type_sort, typed_shift
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type, impossible, suc


def recognized(t: Term, h: Normal[t]) -> Eq[normal(t), Just(h)]:
    match t, h:
        case (Var(_), NfNeutral(NeVar())):
            return Refl()
        case (Sort(_), NfSort()):
            return Refl()
        case (Num(), NfNum()):
            return Refl()
        case (Zero(), NfZero()):
            return Refl()
        case (Prod(a, b), NfProd(x, y)):
            return cong2(lambda u: lambda v: product(a, b, u, v), recognized(a, x), recognized(b, y))
        case (Lam(a, b), NfLam(x, y)):
            return cong2(lambda u: lambda v: abstraction(a, b, u, v), recognized(a, x), recognized(b, y))
        case (App(f, a), NfNeutral(NeApp(fn, arg))):
            return cong2(lambda u: lambda v: application(f, a, u, v), recognized(f, NfNeutral(fn)), recognized(a, arg))
        case (Succ(m), NfSucc(n)):
            return cong(lambda u: successor(m, u), recognized(m, n))
        case (Rec(p, z, s, n), NfNeutral(NeRec(hp, hz, hs, hn))):
            return trans(
                cong2(lambda u: lambda v: recursion(p, z, s, n, u, v, normal(s), normal(n)), recognized(p, hp), recognized(z, hz)),
                cong2(lambda u: lambda v: recursion(p, z, s, n, Just(hp), Just(hz), u, v),
                      recognized(s, hs), recognized(n, NfNeutral(hn))),
            )


type Stops[n: Nat, t: Term] = Exists[Halts[t], lambda h: Pi[
    Nat, lambda fuel: Fn[Small[n, fuel], Eq[run(fuel, t), Just(h)]]
]]


def done(t: Term, h: Normal[t], fuel: Nat) -> Eq[run(fuel, t), Just(Pair(t, Both(Stay(), h)))]:
    match fuel:
        case 0:
            return cong(lambda x: stop(t, x, lambda u: Nothing()), recognized(t, h))
        case _:
            return cong(lambda x: stop(t, x, lambda u: progress(t, run(fuel - 1, develop(t)))), recognized(t, h))


def more(t: Term, h: Halts[develop(t)]) -> Halts[t]:
    match h:
        case Pair(k, Both(path, nf)):
            return Pair(k, Both(Go(triangle(t, par_same(t)), path), nf))


def step(
    t: Term, no: Eq[normal(t), Nothing()], n: Nat, h: Halts[develop(t)],
    rest: Pi[Nat, lambda m: Fn[Small[n, m], Eq[run(m, develop(t)), Just(h)]]],
    fuel: Nat, enough: Small[suc(n), fuel],
) -> Eq[run(fuel, t), Just(more(t, h))]:
    match fuel:
        case 0:
            return impossible(enough)
        case _:
            match h:
                case Pair(_, Both(_, _)):
                    return trans(
                        cong(lambda x: stop(t, x, lambda u: progress(t, run(fuel - 1, develop(t)))), no),
                        cong(lambda y: progress(t, y), rest(fuel - 1)(one_less(larger(n, fuel - 1), fuel - 1, enough))),
                    )


def seen(t: Term, m: Maybe[Normal[t]], e: Eq[normal(t), m]) -> Or[Normal[t], Eq[normal(t), Nothing()]]:
    match m:
        case Just(h):
            return Inl(h)
        case Nothing():
            return Inr(e)


def reaches(n: Nat, t: Term, nf: Normal[settle(n, t)]) -> Stops[n, t]:
    match n:
        case 0:
            return Pair(Pair(t, Both(Stay(), nf)), lambda fuel: lambda ok: done(t, nf, fuel))
        case _:
            match seen(t, normal(t), Refl()):
                case Inl(h):
                    return Pair(Pair(t, Both(Stay(), h)), lambda fuel: lambda ok: done(t, h, fuel))
                case Inr(no):
                    match reaches(n - 1, develop(t), nf):
                        case Pair(h, rest):
                            return Pair(more(t, h), lambda fuel: lambda ok: step(t, no, n - 1, h, rest, fuel, ok))


type Bound[t: Term] = Exists[Nat, lambda n: Stops[n, t]]


def sufficient(t: Term, h: Halts[t]) -> Bound[t]:
    match h:
        case Pair(k, Both(path, nf)):
            n = rounds(path)
            e = settle_enough(t, k, path, nf, n, small_same(n))
            return Pair(n, reaches(n, t, transport(lambda u: Normal[u], sym(e), nf)))


def local(i: Nat) -> Eq[first(Var(0), ext(suc, i)), ids(i)]:
    match i:
        case 0:
            return Refl()
        case _:
            return Refl()


def opened_body(b: Term) -> Eq[put_in(rename(lambda i: ext(suc, i), b), Var(0)), b]:
    return trans(subst_rename(lambda i: first(Var(0), i), lambda i: ext(suc, i), b),
                 trans(subst_cong(lambda i: first(Var(0), ext(suc, i)), ids, local, b), subst_ids(b)))


def end(k: Term) -> Term:
    match k:
        case Prod(_, b):
            return end(b)
        case _:
            return k


def fresh(ctx: Terms, a: Term, b: Term, x: Term, d: Typed[ctx, x, Prod(a, b)]) -> Typed[Cons(a, ctx), App(shift(x), Var(0)), b]:
    return OfApp(shift(a), rename(lambda i: ext(suc, i), b), typed_shift(ctx, a, x, Prod(a, b), d),
                 OfVar(Here(Refl())), sym(opened_body(b)))


def opening(ctx: Terms, k: Term, x: Term, valid: Valid[ctx], d: Typed[ctx, x, k]) -> And[
    Valid[scope(ctx, domains(k))], Typed[scope(ctx, domains(k)), opened(k, x), end(k)]
]:
    match k:
        case Prod(a, b):
            match type_sort(ctx, x, k, valid, d):
                case Pair(n, dk):
                    match prod_parts(ctx, a, b, Sort(n), dk):
                        case ProdPart(i, _, da, _):
                            return opening(Cons(a, ctx), b, App(shift(x), Var(0)), More(i, valid, da), fresh(ctx, a, b, x, d))
        case _:
            return Both(valid, d)


def required(ctx: Terms, k: Term, x: Term, valid: Valid[ctx], d: Typed[ctx, x, k]) -> Nat:
    h = opening(ctx, k, x, valid, d)
    return larger(valid_height(h.left), height(end(k), h.right))


def opened_bound[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, k: Term, x: Term,
    valid: Valid[ctx], d: Typed[ctx, x, k], enough: Small[required(ctx, k, x, valid, d), n],
) -> Bound[opened(k, x)]:
    h = opening(ctx, k, x, valid, d)
    return sufficient(opened(k, x), first_part(halts_so_high(
        n, low, tower, scope(ctx, domains(k)), opened(k, x), end(k), h.left, h.right, enough,
    )))
