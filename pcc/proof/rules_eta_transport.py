"""Membership transport under arbitrary substitution of the head of a family."""
from __future__ import annotations
from pcc.proof.prelude import Both, List, Pair, Tt, absurd
from pcc.proof.rules_consistent import Within, member_of, second_part
from pcc.proof.rules_erasure import (
    Blocked, Ext, across, apart_num_prod, apart_num_sort, apart_sort_prod, beta, blocked_num, blocked_prod, blocked_sort, erase,
    ext_argument, ext_products, ext_sorts, ext_subst, reflect,
)
from pcc.proof.rules_eta import observe
from pcc.proof.rules_eta_index import IndexAgreement
from pcc.proof.rules_eta_results import Seen, observations
from pcc.proof.rules_extensional import turn
from pcc.proof.rules_normal import (
    Belongs, Filled, Means, MeansNeutral, MeansNum, MeansProd, MeansSort, NeApp, NeRec, NeVar, Neutral, Tower, belongs, first_part,
    in_universe, universe_meant,
)
from pcc.proof.rules_reduction import Alike
from pcc.proof.rules_terms import App, Num, Prod, Rec, Sort, Subst, Term, first, put_in, subst
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Fn, Level, Nat, Type


def blocked(t: Term, h: Neutral[t]) -> Blocked(erase(t)):
    match t, h:
        case (_, NeVar()):
            return Tt()
        case (App(f, _), NeApp(fn, _)):
            return blocked(f, fn)
        case (Rec(_, _, _, k), NeRec(_, _, _, number)):
            return blocked(k, number)


def ext_meaning[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, a1: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Ext[a, a1], r: Means[n, low, a, P],
    s: Means[n, low, a1, Q], t: Term, m: P(t),
) -> Q(t):
    match r, s:
        case (MeansNeutral(_, _, _, there, _), MeansNeutral(_, _, _, _, back)):
            return back(t)(there(t)(m))
        case (MeansNeutral(k, neutral, is1, _, _), MeansSort(i, _, is2, _, _)):
            return absurd(blocked_sort(k, i, blocked(k, neutral), across(a, a1, k, Sort(i), is1, e, is2)))
        case (MeansNeutral(k, neutral, is1, _, _), MeansProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(blocked_prod(k, d, b, blocked(k, neutral), across(a, a1, k, Prod(d, b), is1, e, is2)))
        case (MeansSort(i, _, is1, _, _), MeansNeutral(k, neutral, is2, _, _)):
            return absurd(blocked_sort(k, i, blocked(k, neutral), turn(across(a, a1, Sort(i), k, is1, e, is2))))
        case (MeansSort(i, _, is1, there, _), MeansSort(j, _, is2, _, back)):
            return back(t)(member_of(low, i, j, t, ext_sorts(i, j, across(a, a1, Sort(i), Sort(j), is1, e, is2)), there(t)(m)))
        case (MeansSort(i, _, is1, _, _), MeansProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(apart_sort_prod(i, d, b, across(a, a1, Sort(i), Prod(d, b), is1, e, is2)))
        case (MeansProd(d, b, _, _, is1, _, _, _, _), MeansNeutral(k, neutral, is2, _, _)):
            return absurd(blocked_prod(k, d, b, blocked(k, neutral), turn(across(a, a1, Prod(d, b), k, is1, e, is2))))
        case (MeansProd(d, b, _, _, is1, _, _, _, _), MeansSort(i, _, is2, _, _)):
            return absurd(apart_sort_prod(i, d, b, turn(across(a, a1, Prod(d, b), Sort(i), is1, e, is2))))
        case (MeansProd(d, b, D, B, is1, domain, result, there, _), MeansProd(d1, b1, D1, B1, is2, domain1, result1, _, back)):
            match ext_products(d, b, d1, b1, across(a, a1, Prod(d, b), Prod(d1, b1), is1, e, is2)):
                case Both(same_d, same_b):
                    return back(t)(Both(first_part(there(t)(m)), lambda x: lambda h: ext_meaning(
                        n, low, put_in(b, x), put_in(b1, x), B(x)(ext_meaning(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)),
                        B1(x)(h), ext_subst(lambda y: first(x, y), b, b1, same_b),
                        result(x)(ext_meaning(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)), result1(x)(h), App(t, x),
                        second_part(there(t)(m))(x)(ext_meaning(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)),
                    )))
        case (MeansNeutral(k, neutral, is1, _, _), MeansNum(is2, _, _)):
            return absurd(blocked_num(k, blocked(k, neutral), across(a, a1, k, Num(), is1, e, is2)))
        case (MeansSort(i, _, is1, _, _), MeansNum(is2, _, _)):
            return absurd(apart_num_sort(i, turn(across(a, a1, Sort(i), Num(), is1, e, is2))))
        case (MeansProd(d, b, _, _, is1, _, _, _, _), MeansNum(is2, _, _)):
            return absurd(apart_num_prod(d, b, turn(across(a, a1, Prod(d, b), Num(), is1, e, is2))))
        case (MeansNum(is1, _, _), MeansNeutral(k, neutral, is2, _, _)):
            return absurd(blocked_num(k, blocked(k, neutral), turn(across(a, a1, Num(), k, is1, e, is2))))
        case (MeansNum(is1, _, _), MeansSort(i, _, is2, _, _)):
            return absurd(apart_num_sort(i, across(a, a1, Num(), Sort(i), is1, e, is2)))
        case (MeansNum(is1, _, _), MeansProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(apart_num_prod(d, b, across(a, a1, Num(), Prod(d, b), is1, e, is2)))
        case (MeansNum(_, there, _), MeansNum(_, _, back)):
            return back(t)(there(t)(m))


def unobserve(k: Term, f: Term, g: Term, e: Alike[observations(k, f), observations(k, g)]) -> Ext[f, g]:
    """Discharge the fresh arguments, innermost first."""
    match k:
        case Prod(_, b):
            return reflect(f, g, unobserve(b, observe(f), observe(g), e))
        case _:
            return beta(f, g, e)


def seen_ext[c: Term](f: Term, g: Term, e: Seen[c, f, g]) -> Ext[f, g]:
    match e:
        case Pair(k, Both(_, Both(_, same))):
            return unobserve(k, f, g, same)


def applications[ctx: List[Term], c: Term, i: Nat](
    q: Term, f: Term, g: Term, e: IndexAgreement[ctx, q, c, i, f, g], s: Subst,
) -> Ext[subst(s, App(q, f)), subst(s, App(q, g))]:
    """No condition on what substitution makes of q."""
    match e:
        case Both(_, Both(_, Both(_, Both(_, seen)))):
            return ext_subst(s, App(q, f), App(q, g), ext_argument(q, f, g, seen_ext(f, g, seen)))


def transfer[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], s: Subst, filled: Filled[n, low, ctx, s],
    a: Term, b: Term, i: Nat, db: Typed[ctx, b, Sort(i)], ok: Within(n, Sort(i), db), e: Ext[a, b], t: Term,
    member: Belongs[n, low, subst(s, a), t],
) -> Belongs[n, low, subst(s, b), t]:
    """Obtain the target reading from its derivation in the supplied environment."""
    match member, universe_meant(n, low, tower, i, subst(s, b), in_universe(
        n, low, i, subst(s, b), belongs(n, low, tower, ctx, b, Sort(i), db, ok, s, filled)
    )):
        case (Pair(P, Both(r, h)), Pair(Q, w)):
            return Pair(Q, Both(w, ext_meaning(n, low, subst(s, a), subst(s, b), P, Q, ext_subst(s, a, b, e), r, w, t, h)))


def transport[u: Level, c: Term](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], s: Subst, filled: Filled[n, low, ctx, s],
    q: Term, f: Term, g: Term, i: Nat, e: IndexAgreement[ctx, q, c, i, f, g],
    d: Typed[ctx, App(q, g), Sort(i)], ok: Within(n, Sort(i), d), t: Term, member: Belongs[n, low, subst(s, App(q, f)), t],
) -> Belongs[n, low, subst(s, App(q, g)), t]:
    match e:
        case Both(_, Both(_, Both(_, Both(_, seen)))):
            return transfer(n, low, tower, ctx, s, filled, App(q, f), App(q, g), i, d, ok, ext_argument(q, f, g, seen_ext(f, g, seen)), t, member)
