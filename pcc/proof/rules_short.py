"""Executable eta shortening and its comparison certificate.

The input need not be normal to shorten it. On non-normal inputs there
can still be computational redexes after this pass.
"""
from __future__ import annotations
from pcc.proof.prelude import Both, Eq, No, Pair, Refl, Yes, cong, trans
from pcc.proof.rules_erasure import Ext, erase, erase_put, path_arg, path_fn, path_lam
from pcc.proof.rules_extensional import (
    EProd, ERec, ESucc, EEta, Next, Path, Related, Stop, change, drop, left, still, then, through,
)
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Succ, Term, Var, same_app, same_lam, same_prod, same_rec, shift


def cut(b: Term) -> Term:
    match b:
        case App(h, Var(0)):
            match same_term(h, shift(drop(h))):
                case Yes(_):
                    return drop(h)
                case No(_):
                    return Lam(Num(), b)
        case _:
            return Lam(Num(), b)


def short(t: Term) -> Term:
    match t:
        case Prod(a, b):
            return Prod(short(a), short(b))
        case Lam(_, b):
            return cut(short(b))
        case App(f, m):
            return App(short(f), short(m))
        case Succ(k):
            return Succ(short(k))
        case Rec(p, z, s, k):
            return Rec(short(p), short(z), short(s), short(k))
        case _:
            return t


def cut_path(b: Term) -> Path[Lam(Num(), b), cut(b)]:
    match b:
        case App(h, Var(0)):
            match same_term(h, shift(drop(h))):
                case Yes(e):
                    return Next(drop(h), EEta(drop(h), e, change(e, still(h))), Stop())
                case No(_):
                    return Stop()
        case _:
            return Stop()


def domain_path[a: Term, c: Term](b: Term, p: Path[a, c]) -> Path[Prod(a, b), Prod(c, b)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, f, r):
            return Next(Prod(k, b), EProd(f, still(b)), domain_path(b, r))


def result_path[b: Term, d: Term](a: Term, p: Path[b, d]) -> Path[Prod(a, b), Prod(a, d)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, f, r):
            return Next(Prod(a, k), EProd(still(a), f), result_path(a, r))


def succ_path[a: Term, b: Term](p: Path[a, b]) -> Path[Succ(a), Succ(b)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, f, r):
            return Next(Succ(k), ESucc(f), succ_path(r))



def motive_path[a: Term, b: Term](z: Term, s: Term, n: Term, p: Path[a, b]) -> Path[Rec(a, z, s, n), Rec(b, z, s, n)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, f, r):
            return Next(Rec(k, z, s, n), ERec(f, still(z), still(s), still(n)), motive_path(z, s, n, r))


def base_path[a: Term, b: Term](m: Term, s: Term, n: Term, p: Path[a, b]) -> Path[Rec(m, a, s, n), Rec(m, b, s, n)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, f, r):
            return Next(Rec(m, k, s, n), ERec(still(m), f, still(s), still(n)), base_path(m, s, n, r))


def step_path[a: Term, b: Term](m: Term, z: Term, n: Term, p: Path[a, b]) -> Path[Rec(m, z, a, n), Rec(m, z, b, n)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, f, r):
            return Next(Rec(m, z, k, n), ERec(still(m), still(z), f, still(n)), step_path(m, z, n, r))


def number_path[a: Term, b: Term](m: Term, z: Term, s: Term, p: Path[a, b]) -> Path[Rec(m, z, s, a), Rec(m, z, s, b)]:
    match p:
        case Stop():
            return Stop()
        case Next(k, f, r):
            return Next(Rec(m, z, s, k), ERec(still(m), still(z), still(s), f), number_path(m, z, s, r))


def short_path(t: Term) -> Path[erase(t), short(t)]:
    match t:
        case Prod(a, b):
            return then(domain_path(erase(b), short_path(a)), result_path(short(a), short_path(b)))
        case Lam(_, b):
            return then(path_lam(short_path(b)), cut_path(short(b)))
        case App(f, m):
            return then(path_fn(erase(m), short_path(f)), path_arg(short(f), short_path(m)))
        case Succ(k):
            return succ_path(short_path(k))
        case Rec(p, z, s, k):
            return then(motive_path(erase(z), erase(s), erase(k), short_path(p)), then(
                base_path(short(p), erase(s), erase(k), short_path(z)), then(
                    step_path(short(p), short(z), erase(k), short_path(s)), number_path(short(p), short(z), short(s), short_path(k))
                )
            ))
        case _:
            return Stop()


def cut_clean(b: Term, e: Eq[erase(b), b]) -> Eq[erase(cut(b)), cut(b)]:
    match b:
        case App(h, Var(0)):
            match same_term(h, shift(drop(h))):
                case Yes(_):
                    return trans(erase_put(h, Var(0)), cong(drop, cong(left, e)))
                case No(_):
                    return same_lam(Refl(), e)
        case _:
            return same_lam(Refl(), e)


def clean(t: Term) -> Eq[erase(short(t)), short(t)]:
    match t:
        case Prod(a, b):
            return same_prod(clean(a), clean(b))
        case Lam(_, b):
            return cut_clean(short(b), clean(b))
        case App(f, m):
            return same_app(clean(f), clean(m))
        case Succ(k):
            return cong(Succ, clean(k))
        case Rec(p, z, s, k):
            return same_rec(clean(p), clean(z), clean(s), clean(k))
        case _:
            return Refl()


def same_path[t: Term, u: Term](e: Eq[t, u]) -> Path[t, u]:
    match e:
        case Refl():
            return Stop()


def shorter(t: Term) -> Ext[t, short(t)]:
    return Pair(short(t), Both(short_path(t), same_path(clean(t))))


def same_short(t: Term, u: Term, e: Eq[short(t), short(u)]) -> Ext[t, u]:
    return Pair(short(u), Both(then(short_path(t), same_path(e)), short_path(u)))


def short_join(t: Term, u: Term, e: Ext[t, u]) -> Related[short(t), short(u)]:
    return through(erase(t), Pair(short(t), Both(Stop(), short_path(t))), through(
        erase(u), e, Pair(short(u), Both(short_path(u), Stop()))
    ))
