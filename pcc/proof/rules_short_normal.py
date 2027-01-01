"""On beta-normal terms the comparison copy has a unique eta-short form."""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Dec, Empty, Eq, No, Pair, Refl, Tt, Yes, absurd, cong, sym, trans
from pcc.proof.rules_erasure import Blocked, Ext, erase
from pcc.proof.rules_extensional import (
    EApp, EBase, EBeta, EEta, ELam, ENum, EProd, ERec, ESort, ESucc, EUnfold, EVar, EZero, Next, Path, Related, Step, Stop,
    cancel_shift, change_source, drop, left, rename_step, right, still,
)
from pcc.proof.rules_normal import NeApp, NeRec, NeVar, Neutral, NfLam, NfNeutral, NfNum, NfProd, NfSort, NfSucc, NfZero, Normal
from pcc.proof.rules_short import clean, cut, same_short, short, short_join
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, same_app, same_lam, same_prod, same_rec, shift, shift_put_in,
)
from pcc.proof.runtime import Fn, Pi, Type, impossible, suc


type Stable[t: Term] = Pi[Term, lambda u: Fn[Step[t, u], Eq[u, t]]]
type Canonical[t: Term] = And[Eq[erase(t), t], Stable[t]]


def stable_path(t: Term, u: Term, h: Stable[t], p: Path[t, u]) -> Eq[u, t]:
    match p:
        case Stop():
            return Refl()
        case Next(k, x, y):
            match h(k)(x):
                case Refl():
                    return stable_path(t, u, h, y)


def unique(t: Term, u: Term, ht: Stable[t], hu: Stable[u], e: Related[t, u]) -> Eq[t, u]:
    match e:
        case Pair(k, Both(l, r)):
            return trans(sym(stable_path(t, k, ht, l)), stable_path(u, k, hu, r))


def factor(h: Term, f: Term, e: Eq[h, shift(f)]) -> Eq[h, shift(drop(h))]:
    match e:
        case Refl():
            return sym(cong(shift, shift_put_in(f, Var(0))))


def Redex(b: Term) -> Type:
    match b:
        case App(h, Var(0)):
            return Eq[h, shift(drop(h))]
        case _:
            return Empty


def stable_lambda(b: Term, fixed: Stable[b], no: Fn[Redex(b), Empty], u: Term, e: Step[Lam(Num(), b), u]) -> Eq[u, Lam(Num(), b)]:
    match e, u:
        case (ELam(ENum(), r), Lam(_, d)):
            return same_lam(Refl(), fixed(d)(r))
        case (EEta(f, eq, _), _):
            match b:
                case App(h, _):
                    return absurd(no(factor(h, f, eq)))


def stable_drop(h: Term, fixed: Stable[App(h, Var(0))], fresh: Eq[h, shift(drop(h))], u: Term, e: Step[drop(h), u]) -> Eq[u, drop(h)]:
    return cancel_shift(u, drop(h), trans(cong(left, fixed(App(shift(u), Var(0)))(
        EApp(change_source(sym(fresh), rename_step(suc, drop(h), u, e)), EVar())
    )), fresh))


def stable_cut(b: Term, fixed: Stable[b]) -> Stable[cut(b)]:
    match b:
        case App(h, Var(0)):
            match same_term(h, shift(drop(h))):
                case Yes(eq):
                    return lambda u: lambda e: stable_drop(h, fixed, eq, u, e)
                case No(apart):
                    return lambda u: lambda e: stable_lambda(b, fixed, apart, u, e)
        case _:
            return lambda u: lambda e: stable_lambda(b, fixed, lambda x: x, u, e)


def blocked_short(t: Term, h: Neutral[t]) -> Blocked(short(t)):
    match t, h:
        case (Var(_), NeVar()):
            return Tt()
        case (App(f, _), NeApp(hf, _)):
            return blocked_short(f, hf)
        case (Rec(_, _, _, n), NeRec(_, _, _, hn)):
            return blocked_short(n, hn)


def stable_app(f: Term, a: Term, block: Blocked(f), fn: Stable[f], arg: Stable[a], u: Term, e: Step[App(f, a), u]) -> Eq[u, App(f, a)]:
    match e, u:
        case (EApp(x, y), App(g, b)):
            return same_app(fn(g)(x), arg(b)(y))
        case (EBeta(_, _, _, _, _), _):
            return impossible(block)


def stable_rec(
    p: Term, z: Term, s: Term, k: Term, block: Blocked(k), a: Stable[p], b: Stable[z], c: Stable[s], d: Stable[k],
    u: Term, e: Step[Rec(p, z, s, k), u],
) -> Eq[u, Rec(p, z, s, k)]:
    match e, u:
        case (ERec(w, x, y, v), Rec(q, l, r, j)):
            return same_rec(a(q)(w), b(l)(x), c(r)(y), d(j)(v))
        case (EBase(_), _):
            return impossible(block)
        case (EUnfold(_, _, _, _, _, _, _, _, _), _):
            return impossible(block)


def neutral_fixed(t: Term, h: Neutral[t], u: Term, e: Step[short(t), u]) -> Eq[u, short(t)]:
    match t, h:
        case (Var(_), NeVar()):
            match e:
                case EVar():
                    return Refl()
        case (App(f, a), NeApp(hf, ha)):
            return stable_app(
                short(f), short(a), blocked_short(f, hf), lambda g: lambda x: neutral_fixed(f, hf, g, x),
                lambda b: lambda y: normal_fixed(a, ha, b, y), u, e,
            )
        case (Rec(p, z, s, k), NeRec(hp, hz, hs, hk)):
            return stable_rec(
                short(p), short(z), short(s), short(k), blocked_short(k, hk),
                lambda q: lambda w: normal_fixed(p, hp, q, w), lambda l: lambda x: normal_fixed(z, hz, l, x),
                lambda r: lambda y: normal_fixed(s, hs, r, y), lambda j: lambda v: neutral_fixed(k, hk, j, v), u, e,
            )


def normal_fixed(t: Term, h: Normal[t], u: Term, e: Step[short(t), u]) -> Eq[u, short(t)]:
    match t, h:
        case (_, NfNeutral(ne)):
            return neutral_fixed(t, ne, u, e)
        case (Sort(_), NfSort()):
            match e:
                case ESort():
                    return Refl()
        case (Prod(a, b), NfProd(ha, hb)):
            match e, u:
                case (EProd(x, y), Prod(c, d)):
                    return same_prod(normal_fixed(a, ha, c, x), normal_fixed(b, hb, d, y))
        case (Lam(_, b), NfLam(_, hb)):
            return stable_cut(short(b), lambda d: lambda r: normal_fixed(b, hb, d, r))(u)(e)
        case (Num(), NfNum()):
            match e:
                case ENum():
                    return Refl()
        case (Zero(), NfZero()):
            match e:
                case EZero():
                    return Refl()
        case (Succ(k), NfSucc(hk)):
            match e, u:
                case (ESucc(x), Succ(j)):
                    return cong(Succ, normal_fixed(k, hk, j, x))


def canonical(t: Term, h: Normal[t]) -> Canonical[short(t)]:
    return Both(clean(t), lambda u: lambda r: normal_fixed(t, h, u, r))


def one_short(t: Term, u: Term, ht: Normal[t], hu: Normal[u], e: Ext[t, u]) -> Eq[short(t), short(u)]:
    return unique(short(t), short(u), lambda v: lambda x: normal_fixed(t, ht, v, x),
                  lambda v: lambda y: normal_fixed(u, hu, v, y), short_join(t, u, e))


def ext_decided(t: Term, u: Term, ht: Normal[t], hu: Normal[u]) -> Dec[Ext[t, u]]:
    match same_term(short(t), short(u)):
        case Yes(e):
            return Yes(same_short(t, u, e))
        case No(apart):
            return No(lambda e: apart(one_short(t, u, ht, hu, e)))


def from_erased[t: Term, u: Term, v: Term](e: Eq[t, u], p: Path[t, v]) -> Path[u, v]:
    match e:
        case Refl():
            return p


def canonical_path(t: Term, u: Term, h: Canonical[t], p: Path[erase(t), u]) -> Eq[u, t]:
    match h:
        case Both(e, fixed):
            return stable_path(t, u, fixed, from_erased(e, p))


def canonical_eq(t: Term, u: Term, ht: Canonical[t], hu: Canonical[u], e: Ext[t, u]) -> Eq[t, u]:
    match e:
        case Pair(k, Both(l, r)):
            return trans(sym(canonical_path(t, k, ht, l)), canonical_path(u, k, hu, r))


def canonical_parts(a: Term, b: Term, h: Canonical[Prod(a, b)]) -> And[Canonical[a], Canonical[b]]:
    match h:
        case Both(e, fixed):
            return Both(
                Both(cong(left, e), lambda c: lambda x: cong(left, fixed(Prod(c, b))(EProd(x, still(b))))),
                Both(cong(right, e), lambda d: lambda y: cong(right, fixed(Prod(a, d))(EProd(still(a), y)))),
            )
