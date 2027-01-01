"""Compare functions through all the products of their common type.

Normalize the type once, then extend the context along its telescope.
The remaining comparison is beta equality. In particular no equality
under a neutral head is implicit in this relation.
"""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Cons, Dec, Eq, Exists, List, No, Pair, Refl, Tt, Yes
from pcc.proof.rules_consistent import Within, second_part
from pcc.proof.rules_decide import alike_decided, one_normal
from pcc.proof.rules_eta import AtProduct, eta, expand, observe, observe_typed
from pcc.proof.rules_fits import Same
from pcc.proof.rules_normal import Halts, Normal, Tower, ValidWithin, first_part, pars_app_left, pars_normal, typed_halts
from pcc.proof.rules_reduction import (
    Alike, Meet, Pars, Part, alike_reduct, alike_rename, alike_same, alike_subst, alike_then, alike_turn, num_stays,
    pars_rename, pars_subst, prod_stays, sort_stays,
)
from pcc.proof.rules_terms import App, Prod, Rename, Sort, Subst, Term, Var, ext, exts, rename, rename_shift, same_app, subst, subst_shift
from pcc.proof.rules_total import Room, fn_room, pars_within, prod_parts_within, shift_within, sort_within
from pcc.proof.rules_typing import (
    Convert, Fills, More, OfNum, OfProd, OfSort, OfSucc, OfZero, ProdPart, Renames, Typed, Valid, prod_parts, type_sort,
    typed_pars, typed_rename, typed_subst,
)
from pcc.proof.runtime import Fn, Level, Nat, Type, impossible, suc


def observations(c: Term, f: Term) -> Term:
    match c:
        case Prod(_, b):
            return observations(b, observe(f))
        case _:
            return f


def observe_alike(f: Term, g: Term, same: Alike[f, g]) -> Alike[observe(f), observe(g)]:
    match alike_rename(suc, f, g, same):
        case Meet(k, one, two):
            return Meet(App(k, Var(0)), pars_app_left(Var(0), one), pars_app_left(Var(0), two))


def observe_all(c: Term, f: Term, g: Term, same: Alike[f, g]) -> Alike[observations(c, f), observations(c, g)]:
    match c:
        case Prod(_, b):
            return observe_all(b, observe(f), observe(g), observe_alike(f, g, same))
        case _:
            return same


type Seen[c: Term, f: Term, g: Term] = Exists[Term, lambda k: And[
    Pars[c, k], And[Normal[k], Alike[observations(k, f), observations(k, g)]]
]]


type AtType[ctx: List[Term], c: Term, f: Term, g: Term] = And[Typed[ctx, f, c], And[Typed[ctx, g, c], Seen[c, f, g]]]


def from_product[ctx: List[Term]](
    a: Term, b: Term, f: Term, g: Term, h: Halts[Prod(a, b)], same: AtProduct[ctx, a, b, f, g],
) -> AtType[ctx, Prod(a, b), f, g]:
    """Every successful single observation on functions suffices at arbitrary depth."""
    match same, h:
        case (Both(df, Both(dg, e)), Pair(k, Both(run, normal))):
            match prod_stays(a, b, run):
                case Part(_, _):
                    match k:
                        case Prod(_, d):
                            return Both(df, Both(dg, Pair(k, Both(run, Both(normal, observe_all(d, observe(f), observe(g), e))))))


def eta_at_type(
    ctx: List[Term], a: Term, b: Term, f: Term, valid: Valid[ctx], df: Typed[ctx, f, Prod(a, b)], h: Halts[Prod(a, b)],
) -> AtType[ctx, Prod(a, b), f, expand(a, f)]:
    return from_product(a, b, f, expand(a, f), h, eta(ctx, a, b, f, valid, df))


def observations_halt[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    c: Term, f: Term, df: Typed[ctx, f, c], ok: Within(n, c, df),
) -> Halts[observations(c, f)]:
    match c:
        case Prod(a, b):
            match sort_within(
                n, low, tower, ctx, f, c, valid, fine, df, ok, fn_room(n, ctx, f, a, b, df)
            ), type_sort(ctx, f, c, valid, df):
                case (inside, Pair(k, dp)):
                    match prod_parts_within(n, ctx, a, b, Sort(k), dp, inside), prod_parts(ctx, a, b, Sort(k), dp):
                        case (parts, ProdPart(i, _, da, _)):
                            return observations_halt(
                                n, low, tower, Cons(a, ctx), More(i, valid, da), Both(first_part(second_part(parts)), fine),
                                b, observe(f), observe_typed(ctx, a, b, f, df), Both(shift_within(n, ctx, a, f, c, df, ok), Tt()),
                            )
        case _:
            return first_part(typed_halts(n, low, tower, ctx, f, c, valid, fine, df, ok))


def product_room[ctx: List[Term]](
    n: Nat, f: Term, c: Term, a: Term, b: Term, df: Typed[ctx, f, c], r: Pars[c, Prod(a, b)],
) -> Room(n, c, df):
    """The rules that could require another universe cannot give a product, even after reduction."""
    match f, df:
        case (Sort(i), OfSort()):
            bad = sort_stays(suc(i), r)
            return impossible(bad)
        case (_, OfProd(_, _, _, _, Refl())):
            match c:
                case Sort(i):
                    bad = sort_stays(i, r)
                    return impossible(bad)
        case (_, OfNum()):
            bad = sort_stays(0, r)
            return impossible(bad)
        case (_, OfZero()):
            bad = num_stays(r)
            return impossible(bad)
        case (_, OfSucc(_)):
            bad = num_stays(r)
            return impossible(bad)
        case _:
            return Tt()


def at_reduct[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    c: Term, f: Term, df: Typed[ctx, f, c], ok: Within(n, c, df), k: Term, r: Pars[c, k],
) -> Halts[observations(k, f)]:
    match k:
        case Prod(a, b):
            match sort_within(
                n, low, tower, ctx, f, c, valid, fine, df, ok, product_room(n, f, c, a, b, df, r)
            ), type_sort(ctx, f, c, valid, df):
                case (inside, Pair(i, dc)):
                    return observations_halt(
                        n, low, tower, ctx, valid, fine, k, f, Convert(c, i, df, Same(alike_reduct(c, r)), typed_pars(ctx, c, Sort(i), valid, dc, r)),
                        Both(ok, pars_within(n, low, tower, ctx, c, Sort(i), valid, fine, dc, inside, r)),
                    )
        case _:
            return first_part(typed_halts(n, low, tower, ctx, f, c, valid, fine, df, ok))


def at_normal(c: Term, k: Term, f: Term, g: Term, r: Pars[c, k], normal: Normal[k], e: Seen[c, f, g]) -> Alike[
    observations(k, f), observations(k, g)
]:
    """Any other normal form in a proposed proof gives this very comparison."""
    match e:
        case Pair(j, Both(s, Both(hj, same))):
            match one_normal(k, j, normal, hj, alike_then(c, alike_turn(alike_reduct(c, r)), alike_reduct(c, s))):
                case Refl():
                    return same


def decide_at_type[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    c: Term, f: Term, g: Term, df: Typed[ctx, f, c], dg: Typed[ctx, g, c], one: Within(n, c, df), two: Within(n, c, dg),
) -> Dec[AtType[ctx, c, f, g]]:
    match typed_halts(n, low, tower, ctx, f, c, valid, fine, df, one):
        case Both(_, Pair(k, Both(r, normal))):
            match alike_decided(
                observations(k, f), observations(k, g),
                at_reduct(n, low, tower, ctx, valid, fine, c, f, df, one, k, r),
                at_reduct(n, low, tower, ctx, valid, fine, c, g, dg, two, k, r),
            ):
                case Yes(same):
                    return Yes(Both(df, Both(dg, Pair(k, Both(r, Both(normal, same))))))
                case No(apart):
                    return No(lambda e: apart(at_normal(c, k, f, g, r, normal, second_part(second_part(e)))))


# -- changing the context ----------------------------------------------------


def reduced(c: Term, k: Term, f: Term, g: Term, r: Pars[c, k], same: Alike[observations(c, f), observations(c, g)]) -> Alike[
    observations(k, f), observations(k, g)
]:
    """More products can be exposed by reducing a type. They preserve an existing agreement."""
    match c:
        case Prod(a, b):
            match prod_stays(a, b, r):
                case Part(_, tail):
                    match k:
                        case Prod(_, d):
                            return reduced(b, d, observe(f), observe(g), tail, same)
        case _:
            return observe_all(k, f, g, same)


def replace_observations(c: Term, f: Term, g: Term, x: Term, y: Term, one: Eq[f, x], two: Eq[g, y], same: Alike[
    observations(c, f), observations(c, g)
]) -> Alike[observations(c, x), observations(c, y)]:
    match one, two:
        case (Refl(), Refl()):
            return same


def observe_renamed(r: Rename, c: Term, f: Term, g: Term, same: Alike[observations(c, f), observations(c, g)]) -> Alike[
    observations(rename(r, c), rename(r, f)), observations(rename(r, c), rename(r, g))
]:
    match c:
        case Prod(_, b):
            return replace_observations(
                rename(lambda x: ext(r, x), b), rename(lambda x: ext(r, x), observe(f)), rename(lambda x: ext(r, x), observe(g)),
                observe(rename(r, f)), observe(rename(r, g)), same_app(rename_shift(r, f), Refl()), same_app(rename_shift(r, g), Refl()),
                observe_renamed(lambda x: ext(r, x), b, observe(f), observe(g), same),
            )
        case _:
            return observe_all(rename(r, c), rename(r, f), rename(r, g), alike_rename(r, f, g, same))


def observe_substituted(s: Subst, c: Term, f: Term, g: Term, same: Alike[observations(c, f), observations(c, g)]) -> Alike[
    observations(subst(s, c), subst(s, f)), observations(subst(s, c), subst(s, g))
]:
    match c:
        case Prod(_, b):
            return replace_observations(
                subst(lambda x: exts(s, x), b), subst(lambda x: exts(s, x), observe(f)), subst(lambda x: exts(s, x), observe(g)),
                observe(subst(s, f)), observe(subst(s, g)), same_app(subst_shift(s, f), Refl()), same_app(subst_shift(s, g), Refl()),
                observe_substituted(lambda x: exts(s, x), b, observe(f), observe(g), same),
            )
        case _:
            return observe_all(subst(s, c), subst(s, f), subst(s, g), alike_subst(s, f, g, same))


def seen_at_reduct(c: Term, k: Term, f: Term, g: Term, h: Halts[c], r: Pars[c, k], same: Alike[
    observations(k, f), observations(k, g)
]) -> Seen[c, f, g]:
    match h:
        case Pair(j, Both(s, normal)):
            return Pair(j, Both(s, Both(normal, reduced(k, j, f, g, pars_normal(c, k, j, normal, s, r), same))))


def rename_at_type(
    ctx: List[Term], new: List[Term], r: Rename, ok: Renames(ctx, new, r), c: Term, f: Term, g: Term,
    h: Halts[rename(r, c)], e: AtType[ctx, c, f, g],
) -> AtType[new, rename(r, c), rename(r, f), rename(r, g)]:
    match e:
        case Both(df, Both(dg, Pair(k, Both(s, Both(_, same))))):
            return Both(typed_rename(ctx, new, r, ok, f, c, df), Both(typed_rename(ctx, new, r, ok, g, c, dg), seen_at_reduct(
                rename(r, c), rename(r, k), rename(r, f), rename(r, g), h, pars_rename(r, c, s), observe_renamed(r, k, f, g, same)
            )))


def subst_at_type(
    ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), c: Term, f: Term, g: Term,
    h: Halts[subst(s, c)], e: AtType[ctx, c, f, g],
) -> AtType[new, subst(s, c), subst(s, f), subst(s, g)]:
    match e:
        case Both(df, Both(dg, Pair(k, Both(r, Both(_, same))))):
            return Both(typed_subst(ctx, new, s, ok, f, c, df), Both(typed_subst(ctx, new, s, ok, g, c, dg), seen_at_reduct(
                subst(s, c), subst(s, k), subst(s, f), subst(s, g), h, pars_subst(s, c, r), observe_substituted(s, k, f, g, same)
            )))


def reflexive[ctx: List[Term]](c: Term, f: Term, df: Typed[ctx, f, c], h: Halts[c]) -> AtType[ctx, c, f, f]:
    match h:
        case Pair(k, Both(r, normal)):
            return Both(df, Both(df, Pair(k, Both(r, Both(normal, alike_same(observations(k, f)))))))


def symmetric[ctx: List[Term], c: Term, f: Term, g: Term](e: AtType[ctx, c, f, g]) -> AtType[ctx, c, g, f]:
    match e:
        case Both(df, Both(dg, Pair(k, Both(r, Both(normal, same))))):
            return Both(dg, Both(df, Pair(k, Both(r, Both(normal, alike_turn(same))))))


def transitive[ctx: List[Term], f: Term](
    c: Term, g: Term, h: Term, one: AtType[ctx, c, f, g], two: AtType[ctx, c, g, h],
) -> AtType[ctx, c, f, h]:
    match one, two:
        case (Both(df, Both(_, Pair(k, Both(r, Both(normal, left))))), Both(_, Both(dh, right))):
            return Both(df, Both(dh, Pair(k, Both(r, Both(
                normal, alike_then(observations(k, g), left, at_normal(c, k, g, h, r, normal, right))
            )))))
