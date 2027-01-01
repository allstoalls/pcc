"""Deciding equality after one fresh application at a common product.

The observations are typed in an extended context. Its new domain and
the two observations fit in the same tower as the given derivations.
This comparison uses beta equality at the result, so it is only one
step of extensional comparison.
"""
from __future__ import annotations
from pcc.proof.prelude import Both, Cons, Dec, Eq, List, No, Pair, Refl, Tt, Yes
from pcc.proof.rules_consistent import Within, height, second_part, within_height, within_more
from pcc.proof.rules_decide import alike_decided
from pcc.proof.rules_eta import AtProduct, observe, observe_typed
from pcc.proof.rules_fits import larger, small_left, small_right, small_then
from pcc.proof.rules_normal import Halts, Tower, ValidWithin, first_part, typed_halts, valid_height, valid_more, valid_within_height
from pcc.proof.rules_reduction import Alike, alike_equal, alike_rename, alike_same, alike_subst, alike_then, alike_turn
from pcc.proof.rules_terms import (
    Prod, Rename, Sort, Subst, Term, ext, exts, rename, rename_shift, same_app, subst, subst_shift,
)
from pcc.proof.rules_total import fn_room, prod_parts_within, shift_within, sort_within
from pcc.proof.rules_typing import (
    Fills, More, ProdPart, Renames, Typed, Valid, prod_parts, type_sort, typed_rename, typed_subst,
)
from pcc.proof.runtime import Fn, Level, Nat, Type


def reflexive[ctx: List[Term], a: Term, b: Term](f: Term, d: Typed[ctx, f, Prod(a, b)]) -> AtProduct[ctx, a, b, f, f]:
    return Both(d, Both(d, alike_same(observe(f))))


def symmetric[ctx: List[Term], a: Term, b: Term, f: Term, g: Term](e: AtProduct[ctx, a, b, f, g]) -> AtProduct[ctx, a, b, g, f]:
    match e:
        case Both(df, Both(dg, same)):
            return Both(dg, Both(df, alike_turn(same)))


def transitive[ctx: List[Term], a: Term, b: Term, f: Term, h: Term](
    g: Term, one: AtProduct[ctx, a, b, f, g], two: AtProduct[ctx, a, b, g, h],
) -> AtProduct[ctx, a, b, f, h]:
    match one, two:
        case (Both(df, Both(_, left)), Both(_, Both(dh, right))):
            return Both(df, Both(dh, alike_then(observe(g), left, right)))


def transport(f: Term, g: Term, x: Term, y: Term, left: Eq[x, observe(f)], right: Eq[y, observe(g)], e: Alike[x, y]) -> Alike[
    observe(f), observe(g)
]:
    return alike_then(x, alike_turn(alike_equal(x, observe(f), left)), alike_then(y, e, alike_equal(y, observe(g), right)))


def renamed(
    ctx: List[Term], new: List[Term], r: Rename, ok: Renames(ctx, new, r), a: Term, b: Term, f: Term, g: Term, e: AtProduct[ctx, a, b, f, g],
) -> AtProduct[new, rename(r, a), rename(lambda x: ext(r, x), b), rename(r, f), rename(r, g)]:
    match e:
        case Both(df, Both(dg, same)):
            return Both(typed_rename(ctx, new, r, ok, f, Prod(a, b), df), Both(
                typed_rename(ctx, new, r, ok, g, Prod(a, b), dg), transport(
                    rename(r, f), rename(r, g), rename(lambda x: ext(r, x), observe(f)), rename(lambda x: ext(r, x), observe(g)),
                    same_app(rename_shift(r, f), Refl()), same_app(rename_shift(r, g), Refl()),
                    alike_rename(lambda x: ext(r, x), observe(f), observe(g), same),
                ),
            ))


def substituted(
    ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), a: Term, b: Term, f: Term, g: Term, e: AtProduct[ctx, a, b, f, g],
) -> AtProduct[new, subst(s, a), subst(lambda x: exts(s, x), b), subst(s, f), subst(s, g)]:
    match e:
        case Both(df, Both(dg, same)):
            return Both(typed_subst(ctx, new, s, ok, f, Prod(a, b), df), Both(
                typed_subst(ctx, new, s, ok, g, Prod(a, b), dg), transport(
                    subst(s, f), subst(s, g), subst(lambda x: exts(s, x), observe(f)), subst(lambda x: exts(s, x), observe(g)),
                    same_app(subst_shift(s, f), Refl()), same_app(subst_shift(s, g), Refl()),
                    alike_subst(lambda x: exts(s, x), observe(f), observe(g), same),
                ),
            ))


def observation_halts[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    a: Term, b: Term, f: Term, df: Typed[ctx, f, Prod(a, b)], ok: Within(n, Prod(a, b), df),
) -> Halts[observe(f)]:
    match sort_within(
        n, low, tower, ctx, f, Prod(a, b), valid, fine, df, ok, fn_room(n, ctx, f, a, b, df)
    ), type_sort(ctx, f, Prod(a, b), valid, df):
        case (inside, Pair(k, dp)):
            match prod_parts_within(n, ctx, a, b, Sort(k), dp, inside), prod_parts(ctx, a, b, Sort(k), dp):
                case (parts, ProdPart(i, _, da, _)):
                    return first_part(typed_halts(
                        n, low, tower, Cons(a, ctx), observe(f), b, More(i, valid, da), Both(first_part(second_part(parts)), fine),
                        observe_typed(ctx, a, b, f, df), Both(shift_within(n, ctx, a, f, Prod(a, b), df, ok), Tt()),
                    ))


def compare[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], fine: ValidWithin(n, valid),
    a: Term, b: Term, f: Term, g: Term, df: Typed[ctx, f, Prod(a, b)], dg: Typed[ctx, g, Prod(a, b)],
    one: Within(n, Prod(a, b), df), two: Within(n, Prod(a, b), dg),
) -> Dec[AtProduct[ctx, a, b, f, g]]:
    """Decide this relation for supplied functions without raising the tower."""
    match alike_decided(
        observe(f), observe(g), observation_halts(n, low, tower, ctx, valid, fine, a, b, f, df, one),
        observation_halts(n, low, tower, ctx, valid, fine, a, b, g, dg, two),
    ):
        case Yes(same):
            return Yes(Both(df, Both(dg, same)))
        case No(apart):
            return No(lambda e: apart(second_part(second_part(e))))


def comparison_height[ctx: List[Term], f: Term, g: Term](
    valid: Valid[ctx], a: Term, b: Term, df: Typed[ctx, f, Prod(a, b)], dg: Typed[ctx, g, Prod(a, b)],
) -> Nat:
    return larger(valid_height(valid), larger(height(Prod(a, b), df), height(Prod(a, b), dg)))


def at_height[u: Level](
    ctx: List[Term], valid: Valid[ctx], a: Term, b: Term, f: Term, g: Term, df: Typed[ctx, f, Prod(a, b)], dg: Typed[ctx, g, Prod(a, b)],
    low: Fn[Nat, Term, Type[u]], tower: Tower[comparison_height(valid, a, b, df, dg), low],
) -> Dec[AtProduct[ctx, a, b, f, g]]:
    i = height(Prod(a, b), df)
    j = height(Prod(a, b), dg)
    k = valid_height(valid)
    n = comparison_height(valid, a, b, df, dg)
    return compare(
        n, low, tower, ctx, valid, valid_more(k, n, small_left(k, larger(i, j)), valid, valid_within_height(valid)),
        a, b, f, g, df, dg,
        within_more(i, n, small_then(i, larger(i, j), n, small_left(i, j), small_right(k, larger(i, j))),
                    Prod(a, b), df, within_height(Prod(a, b), df)),
        within_more(j, n, small_then(j, larger(i, j), n, small_right(i, j), small_right(k, larger(i, j))),
                    Prod(a, b), dg, within_height(Prod(a, b), dg)),
    )
