"""Function expansion at a known dependent product.

Compare two functions at a common product by applying both to a fresh
variable. The first step below uses beta equality of the observations.
It validates eta itself and survives instantiation at any argument.
It does not yet compare nested observations or change the conversion
used for typing. In particular it adds no contraction to raw reduction.
"""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, List, Pair, Refl, sym, trans
from pcc.proof.rules_decide import one_normal
from pcc.proof.rules_normal import NeVar, NfLam, NfNeutral, NfNum, NfSort
from pcc.proof.rules_reduction import (
    Alike, Par, ParBeta, ParLam, ParNum, ParVar, alike_equal, alike_subst, alike_then, alike_turn, par_same,
)
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rename, Sort, Subst, Term, Var, ext, first, ids, put_in, rename, rename_shift, same_app,
    same_lam, shift, shift_put_in, subst, subst_cong, subst_ids, subst_rename, subst_shift,
)
from pcc.proof.rules_typing import (
    Here, OfApp, OfLam, OfVar, ProdPart, Typed, Valid, one_alike, prod_parts, type_sort, typed_shift,
)
from pcc.proof.runtime import Nat, impossible, suc


def observe(f: Term) -> Term:
    return App(shift(f), Var(0))


def expand(a: Term, f: Term) -> Term:
    return Lam(a, observe(f))


def rename_expand(r: Rename, a: Term, f: Term) -> Eq[rename(r, expand(a, f)), expand(rename(r, a), rename(r, f))]:
    return same_lam(Refl(), same_app(rename_shift(r, f), Refl()))


def subst_expand(s: Subst, a: Term, f: Term) -> Eq[subst(s, expand(a, f)), expand(subst(s, a), subst(s, f))]:
    return same_lam(Refl(), same_app(subst_shift(s, f), Refl()))


def fresh_index(x: Nat) -> Eq[first(Var(0), ext(suc, x)), ids(x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def fresh_result(b: Term) -> Eq[put_in(rename(lambda x: ext(suc, x), b), Var(0)), b]:
    """Weakening the telescope and instantiating its last binder cancel."""
    return trans(subst_rename(lambda x: first(Var(0), x), lambda x: ext(suc, x), b), trans(
        subst_cong(lambda x: first(Var(0), ext(suc, x)), ids, fresh_index, b), subst_ids(b)
    ))


def observe_typed(ctx: List[Term], a: Term, b: Term, f: Term, df: Typed[ctx, f, Prod(a, b)]) -> Typed[Cons(a, ctx), observe(f), b]:
    return OfApp(
        shift(a), rename(lambda x: ext(suc, x), b), typed_shift(ctx, a, f, Prod(a, b), df), OfVar(Here(Refl())), sym(fresh_result(b))
    )


def expand_typed(
    ctx: List[Term], a: Term, b: Term, f: Term, valid: Valid[ctx], df: Typed[ctx, f, Prod(a, b)],
) -> Typed[ctx, expand(a, f), Prod(a, b)]:
    match type_sort(ctx, f, Prod(a, b), valid, df):
        case Pair(k, d):
            match prod_parts(ctx, a, b, Sort(k), d):
                case ProdPart(i, j, da, db):
                    return OfLam(b, i, j, da, db, observe_typed(ctx, a, b, f, df), Refl())


def at_argument(f: Term, m: Term) -> Eq[put_in(observe(f), m), App(f, m)]:
    return same_app(shift_put_in(f, m), Refl())


def apply_expansion(a: Term, f: Term, m: Term) -> Alike[App(expand(a, f), m), App(f, m)]:
    return alike_then(
        put_in(observe(f), m), one_alike(App(expand(a, f), m), ParBeta(par_same(observe(f)), par_same(m))),
        alike_equal(put_in(observe(f), m), App(f, m), at_argument(f, m)),
    )


type AtProduct[ctx: List[Term], a: Term, b: Term, f: Term, g: Term] = And[
    Typed[ctx, f, Prod(a, b)], And[Typed[ctx, g, Prod(a, b)], Alike[observe(f), observe(g)]]
]


def eta(ctx: List[Term], a: Term, b: Term, f: Term, valid: Valid[ctx], df: Typed[ctx, f, Prod(a, b)]) -> AtProduct[ctx, a, b, f, expand(a, f)]:
    return Both(df, Both(expand_typed(ctx, a, b, f, valid, df), alike_turn(alike_then(
        App(expand(shift(a), shift(f)), Var(0)),
        alike_equal(observe(expand(a, f)), App(expand(shift(a), shift(f)), Var(0)), same_app(rename_expand(suc, a, f), Refl())),
        apply_expansion(shift(a), shift(f), Var(0)),
    ))))


def instantiate[ctx: List[Term], a: Term, b: Term](
    f: Term, g: Term, m: Term, e: AtProduct[ctx, a, b, f, g],
) -> Alike[App(f, m), App(g, m)]:
    match e:
        case Both(_, Both(_, same)):
            return alike_then(put_in(observe(f), m), alike_turn(alike_equal(put_in(observe(f), m), App(f, m), at_argument(f, m))), alike_then(
                put_in(observe(g), m), alike_subst(lambda x: first(m, x), observe(f), observe(g), same),
                alike_equal(put_in(observe(g), m), App(g, m), at_argument(g, m)),
            ))


# A raw eta contraction here would give the identity on Sort(0).
# Beta inside the lambda gives the identity on Num instead.


def annotation_peak() -> Par[expand(Num(), Lam(Sort(0), Var(0))), Lam(Num(), Var(0))]:
    return ParLam(ParNum(), ParBeta(ParVar(), ParVar()))


def distinct_identities(e: Eq[Lam(Num(), Var(0)), Lam(Sort(0), Var(0))]) -> Empty:
    return impossible(e)


def no_common_reduct(e: Alike[Lam(Num(), Var(0)), Lam(Sort(0), Var(0))]) -> Empty:
    return distinct_identities(one_normal(
        Lam(Num(), Var(0)), Lam(Sort(0), Var(0)),
        NfLam(NfNum(), NfNeutral(NeVar())), NfLam(NfSort(), NfNeutral(NeVar())), e,
    ))
