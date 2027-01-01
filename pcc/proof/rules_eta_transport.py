"""Membership transport under arbitrary substitution of the head of a family."""
from __future__ import annotations
from pcc.proof.prelude import Both, List, Pair
from pcc.proof.rules_consistent import Within
from pcc.proof.rules_erasure import Ext, beta, ext_argument, ext_subst, reflect
from pcc.proof.rules_eta import observe
from pcc.proof.rules_eta_index import IndexAgreement
from pcc.proof.rules_eta_results import Seen, observations
from pcc.proof.rules_normal import Belongs, Filled, Tower, belongs, ext_meaning, in_universe, universe_meant
from pcc.proof.rules_reduction import Alike
from pcc.proof.rules_terms import App, Prod, Sort, Subst, Term, subst
from pcc.proof.rules_typing import Typed
from pcc.proof.runtime import Fn, Level, Nat, Type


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
