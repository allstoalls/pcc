"""Typed index comparison for a neutral family and its semantic boundary.

The decision compares the indices of a given family at its domain.
Both applications are types. While the head stays neutral they denote
the same collection of terms. A substitution can remove that premise.
The expansion now fits by conversion, while beta alone still cannot do it.
"""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Eq, List, Nil, No, Pair, Refl, Yes
from pcc.proof.rules_check import argument
from pcc.proof.rules_consistent import Within, second_part
from pcc.proof.rules_decide import one_normal
from pcc.proof.rules_erasure import contract, erase, ext_argument
from pcc.proof.rules_extensional import along
from pcc.proof.rules_eta import expand
from pcc.proof.rules_eta_results import AtType, decide_at_type, eta_at_type
from pcc.proof.rules_fits import Equivalent, Fits
from pcc.proof.rules_normal import (
    Halts, Means, MeansNeutral, NeApp, NeVar, NfLam, NfNeutral, NfNum, NfProd, Normal, Stuck, Tower, ValidWithin, neutral_in,
    neutral_is_no_num, same_meaning, stuck_app, stuck_terms, stuck_var,
)
from pcc.proof.rules_reduction import Alike, ParBeta, ParNum, Stay, par_same, alike_reduct, alike_same, alike_then, alike_turn
from pcc.proof.rules_terms import App, Lam, Num, Prod, Sort, Term, Var, put_in
from pcc.proof.rules_typing import Empty_, Here, More, OfApp, OfLam, OfNum, OfProd, OfSort, OfVar, There, Typed, Valid, one_alike
from pcc.proof.runtime import Fn, Level, Nat, Type, impossible


type IndexAgreement[ctx: List[Term], q: Term, c: Term, i: Nat, f: Term, g: Term] = And[
    Typed[ctx, q, Prod(c, Sort(i))], And[Stuck[q], AtType[ctx, c, f, g]]
]


def indices[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    q: Term, c: Term, i: Nat, dq: Typed[ctx, q, Prod(c, Sort(i))], stuck: Stuck[q], f: Term, g: Term,
    df: Typed[ctx, f, c], dg: Typed[ctx, g, c], one: Within(n, c, df), two: Within(n, c, dg),
) -> Dec[IndexAgreement[ctx, q, c, i, f, g]]:
    match decide_at_type(n, low, tower, ctx, valid, fine, c, f, g, df, dg, one, two):
        case Yes(e):
            return Yes(Both(dq, Both(stuck, e)))
        case No(apart):
            return No(lambda e: apart(second_part(second_part(e))))


def endpoints[ctx: List[Term], q: Term, f: Term, g: Term](
    c: Term, i: Nat, e: IndexAgreement[ctx, q, c, i, f, g],
) -> And[Typed[ctx, App(q, f), Sort(i)], Typed[ctx, App(q, g), Sort(i)]]:
    match e:
        case Both(dq, Both(_, Both(df, Both(dg, _)))):
            return Both(OfApp(c, Sort(i), dq, df, Refl()), OfApp(c, Sort(i), dq, dg, Refl()))


def member_stuck[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], r: Means[n, low, a, P], h: Stuck[a], t: Term, m: P(t),
) -> Stuck[t]:
    match h:
        case Pair(k, Both(run, neutral)):
            return same_meaning(
                n, low, a, a, P, stuck_terms, alike_same(a), r,
                MeansNeutral(k, neutral, alike_reduct(a, run), lambda x: lambda y: y, lambda x: lambda y: y), t, m,
            )


def transport[u: Level, ctx: List[Term], c: Term, i: Nat](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], q: Term, f: Term, g: Term, e: IndexAgreement[ctx, q, c, i, f, g],
    hf: Halts[f], P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], r: Means[n, low, App(q, f), P], s: Means[n, low, App(q, g), Q],
    t: Term, m: P(t),
) -> Q(t):
    """The neutral reading is coarse. Agreement of the indices still has to be checked syntactically."""
    match e:
        case Both(_, Both(stuck, _)):
            return neutral_in(n, low, tower, App(q, g), Q, s, t, member_stuck(n, low, App(q, f), P, r, stuck_app(q, f, stuck, hf), t, m))


# -- two obstructions to changing conversion ---------------------------------


FUN: Term = Prod(Num(), Num())
FAMILY: Term = Prod(FUN, Sort(0))
CONTEXT: List[Term] = Cons(FUN, Cons(FAMILY, Nil()))


def example_valid() -> Valid[CONTEXT]:
    return More(0, More(1, Empty_(), OfProd(0, 1, OfProd(0, 0, OfNum(), OfNum(), Refl()), OfSort(), Refl())),
                OfProd(0, 0, OfNum(), OfNum(), Refl()))


def expanded_index() -> IndexAgreement[CONTEXT, Var(1), FUN, 0, Var(0), expand(Num(), Var(0))]:
    """The indices agree in a valid context."""
    return Both(OfVar(There(FAMILY, Here(Refl()), Refl())), Both(stuck_var(1), eta_at_type(
        CONTEXT, Num(), Num(), Var(0), example_valid(), OfVar(Here(Refl())), Pair(FUN, Both(Stay(), NfProd(NfNum(), NfNum())))
    )))


def distinct_indices(q: Nat, x: Nat, a: Term, e: Eq[App(Var(q), expand(a, Var(x))), App(Var(q), Var(x))]) -> Empty:
    return impossible(e)


def beta_fitting_fails(
    q: Nat, x: Nat, a: Term, normal: Normal[a], e: Alike[App(Var(q), expand(a, Var(x))), App(Var(q), Var(x))],
) -> Empty:
    """The former equality check on these normal applications still fails."""
    return distinct_indices(q, x, a, one_normal(
        App(Var(q), expand(a, Var(x))), App(Var(q), Var(x)),
        NfNeutral(NeApp(NeVar(), NfLam(normal, NfNeutral(NeApp(NeVar(), NfNeutral(NeVar())))))),
        NfNeutral(NeApp(NeVar(), NfNeutral(NeVar()))), e,
    ))


def expanded_fits(q: Term, a: Term, f: Term) -> Fits[App(q, expand(a, f)), App(q, f)]:
    return Equivalent(ext_argument(q, expand(a, f), f, along(erase(f), contract(f))))


def apply_at_expansion(
    ctx: List[Term], valid: Valid[ctx], q: Term, a: Term, f: Term, g: Term, m: Term, b: Term,
    dg: Typed[ctx, g, Prod(App(q, f), b)], dm: Typed[ctx, m, App(q, expand(a, f))],
) -> Typed[ctx, App(g, m), put_in(b, m)]:
    """Convert the argument, retaining the original dependent result."""
    return OfApp(App(q, f), b, dg, argument(
        ctx, g, m, App(q, f), b, App(q, expand(a, f)), valid, dg, dm, expanded_fits(q, a, f)
    ), Refl())


CONSTANT: Term = Lam(FUN, Num())


def replacement_typed() -> Typed[Nil(), CONSTANT, FAMILY]:
    """A legal replacement for the variable of type FAMILY."""
    return OfLam(Sort(0), 0, 1, OfProd(0, 0, OfNum(), OfNum(), Refl()), OfSort(), OfNum(), Refl())


def before_replacement() -> And[
    Typed[Cons(FAMILY, Nil()), App(Var(0), Lam(Num(), Var(0))), Sort(0)], Stuck[App(Var(0), Lam(Num(), Var(0)))]
]:
    return Both(
        OfApp(FUN, Sort(0), OfVar(Here(Refl())), OfLam(Num(), 0, 0, OfNum(), OfNum(), OfVar(Here(Refl())), Refl()), Refl()),
        stuck_app(Var(0), Lam(Num(), Var(0)), stuck_var(0), Pair(Lam(Num(), Var(0)), Both(Stay(), NfLam(NfNum(), NfNeutral(NeVar()))))),
    )


def replacement_computes(h: Stuck[put_in(App(Var(0), Lam(Num(), Var(0))), CONSTANT)]) -> Empty:
    """The formerly neutral application computes to Num after replacing its head."""
    match h:
        case Pair(k, Both(run, neutral)):
            return neutral_is_no_num(k, neutral, alike_then(
                App(CONSTANT, Lam(Num(), Var(0))), alike_turn(alike_reduct(App(CONSTANT, Lam(Num(), Var(0))), run)),
                one_alike(App(CONSTANT, Lam(Num(), Var(0))), ParBeta(ParNum(), par_same(Lam(Num(), Var(0))))),
            ))
