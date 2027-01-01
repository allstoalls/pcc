"""Toward the decision of the core rules answering below its tower: first stage.

``decide`` of ``rules_decide`` asks for the normal form of each type it meets.
With ``in_universes`` the proof that typed terms halt is a tower of ``n``
universes, and it declines a derivation that speaks of more. The derivations
that ``decide`` hands over are its own: the answers for the parts of the term,
and what renaming, substitution, the type of a type and reduction make of them.
That it never declines a term whose universes are among the first ``n`` needs a
bound followed through all of these.

``Within(n, a, d)`` of ``rules_consistent`` says that the derivation ``d`` speaks
of the first ``n`` universes only. Proved here: renaming and shifting keep it,
substitution keeps it where what is put for the variables has it, so does putting
a term for the first variable and changing the type of the first variable for one
alike, and the parts of a derivation of a product or of a successor have it.
``level_low`` is the one fact taken from the model: the universe of a type is one
of the tower's. ``Room`` names the exception: the type of a universe is the next
universe, so the type of a type may speak of one universe more.

Not proved here: the same for the type of a type (``type_sort``) and for
reduction (``typed_par``), and the induction along ``decide``.
"""
from __future__ import annotations
from pcc.proof.prelude import And, Both, Cons, Eq, List, Pair, Refl, Tt, Unit, sym, trans
from pcc.proof.rules_consistent import Less, Within
from pcc.proof.rules_fits import Same, larger
from pcc.proof.rules_normal import Tower, ValidWithin, belongs, filled_up, in_universe, up
from pcc.proof.rules_reduction import Alike, alike_rename
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Rename, Sort, Subst, Succ, Term, Var, Zero, ext, exts, first, ids, rename, rename_step_type, shift, step_type,
    subst, subst_ids, subst_step_type,
)
from pcc.proof.rules_typing import (
    At, Convert, Fills, HasSort, Here, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, ProdPart, ProdParts, Renames, There,
    Typed, Valid, as_type, fills_alike, fills_exts, fills_first, in_place, other_domain, prod_parts, renames_ext, shifted_in, succ_part,
    typed_put_in, typed_rename, typed_shift, typed_subst, unshifted,
)
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type, impossible, suc


# -- a derivation read at another type or term -------------------------------


def within_as_type[ctx: List[Term], t: Term, a: Term, b: Term](n: Nat, e: Eq[b, a], d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Within(
    n, b, as_type(e, d)
):
    match e:
        case Refl():
            return ok


def within_in_place[ctx: List[Term], t: Term, u: Term, a: Term](n: Nat, e: Eq[u, t], d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Within(
    n, a, in_place(e, d)
):
    match e:
        case Refl():
            return ok


# -- renaming ----------------------------------------------------------------


def rename_within(
    n: Nat, ctx: List[Term], new: List[Term], rho: Rename, ok: Renames(ctx, new, rho), t: Term, c: Term, d: Typed[ctx, t, c],
    within: Within(n, c, d),
) -> Within(n, rename(rho, c), typed_rename(ctx, new, rho, ok, t, c, d)):
    match t, d, within:
        case (Var(_), OfVar(_), _):
            return Tt()
        case (Sort(_), OfSort(), _):
            return within
        case (Prod(a, b), OfProd(i, j, da, db, _), Both(less, Both(one, two))):
            return Both(less, Both(rename_within(n, ctx, new, rho, ok, a, Sort(i), da, one), rename_within(
                n, Cons(a, ctx), Cons(rename(rho, a), new), lambda x: ext(rho, x),
                lambda x: lambda u: lambda at: renames_ext(ctx, new, rho, ok, a, x, u, at), b, Sort(j), db, two,
            )))
        case (Lam(a, b), OfLam(result, i, j, da, dc, db, _), Both(one, Both(two, three))):
            return Both(rename_within(n, ctx, new, rho, ok, a, Sort(i), da, one), Both(
                rename_within(
                    n, Cons(a, ctx), Cons(rename(rho, a), new), lambda x: ext(rho, x),
                    lambda x: lambda u: lambda at: renames_ext(ctx, new, rho, ok, a, x, u, at), result, Sort(j), dc, two,
                ),
                rename_within(
                    n, Cons(a, ctx), Cons(rename(rho, a), new), lambda x: ext(rho, x),
                    lambda x: lambda u: lambda at: renames_ext(ctx, new, rho, ok, a, x, u, at), b, result, db, three,
                ),
            ))
        case (App(f, a), OfApp(domain, codomain, df, da, _), Both(one, two)):
            return Both(
                rename_within(n, ctx, new, rho, ok, f, Prod(domain, codomain), df, one), rename_within(n, ctx, new, rho, ok, a, domain, da, two)
            )
        case (Num(), OfNum(), _):
            return within
        case (Zero(), OfZero(), _):
            return Tt()
        case (Succ(k), OfSucc(dk), _):
            return rename_within(n, ctx, new, rho, ok, k, Num(), dk, within)
        case (Rec(p, z, s, k), OfRec(level, _, dp, dz, ds, dk, Refl(), _), Both(one, Both(two, Both(three, four)))):
            return Both(rename_within(n, ctx, new, rho, ok, p, Prod(Num(), Sort(level)), dp, one), Both(
                rename_within(n, ctx, new, rho, ok, z, App(p, Zero()), dz, two), Both(
                    within_as_type(
                        n, sym(rename_step_type(rho, p)), typed_rename(ctx, new, rho, ok, s, step_type(p), ds),
                        rename_within(n, ctx, new, rho, ok, s, step_type(p), ds, three),
                    ),
                    rename_within(n, ctx, new, rho, ok, k, Num(), dk, four),
                ),
            ))
        case (_, Convert(old, k, d1, _, ds), Both(one, two)):
            return Both(rename_within(n, ctx, new, rho, ok, t, old, d1, one), rename_within(n, ctx, new, rho, ok, c, Sort(k), ds, two))


def shift_within(n: Nat, ctx: List[Term], b: Term, t: Term, a: Term, d: Typed[ctx, t, a], within: Within(n, a, d)) -> Within(
    n, shift(a), typed_shift(ctx, b, t, a, d)
):
    return rename_within(n, ctx, Cons(b, ctx), suc, lambda x: lambda u: lambda at: There(u, at, Refl()), t, a, d, within)


# -- substitution ------------------------------------------------------------


def FillsWithin(n: Nat, ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s)) -> Type:
    """What stands for each variable speaks of the first ``n`` universes only."""
    return Pi[Nat, lambda x: Pi[Term, lambda a: Pi[At[ctx, x, a], lambda at: Within(n, subst(s, a), ok(x)(a)(at))]]]


def fills_exts_within(
    n: Nat, ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), fine: FillsWithin(n, ctx, new, s, ok), b: Term, x: Nat, a: Term,
    at: At[Cons(b, ctx), x, a],
) -> Within(n, subst(lambda y: exts(s, y), a), fills_exts(ctx, new, s, ok, b, x, a, at)):
    match x, at:
        case (0, Here(_)):
            return Tt()
        case (_, There(below, at1, e)):
            return within_as_type(
                n, shifted_in(s, a, below, e), typed_shift(new, subst(s, b), s(x - 1), subst(s, below), ok(x - 1)(below)(at1)),
                shift_within(n, new, subst(s, b), s(x - 1), subst(s, below), ok(x - 1)(below)(at1), fine(x - 1)(below)(at1)),
            )


def subst_within(
    n: Nat, ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), fine: FillsWithin(n, ctx, new, s, ok), t: Term, c: Term,
    d: Typed[ctx, t, c], within: Within(n, c, d),
) -> Within(n, subst(s, c), typed_subst(ctx, new, s, ok, t, c, d)):
    match t, d, within:
        case (Var(x), OfVar(at), _):
            return fine(x)(c)(at)
        case (Sort(_), OfSort(), _):
            return within
        case (Prod(a, b), OfProd(i, j, da, db, _), Both(less, Both(one, two))):
            return Both(less, Both(subst_within(n, ctx, new, s, ok, fine, a, Sort(i), da, one), subst_within(
                n, Cons(a, ctx), Cons(subst(s, a), new), lambda x: exts(s, x),
                lambda x: lambda u: lambda at: fills_exts(ctx, new, s, ok, a, x, u, at),
                lambda x: lambda u: lambda at: fills_exts_within(n, ctx, new, s, ok, fine, a, x, u, at), b, Sort(j), db, two,
            )))
        case (Lam(a, b), OfLam(result, i, j, da, dc, db, _), Both(one, Both(two, three))):
            return Both(subst_within(n, ctx, new, s, ok, fine, a, Sort(i), da, one), Both(
                subst_within(
                    n, Cons(a, ctx), Cons(subst(s, a), new), lambda x: exts(s, x),
                    lambda x: lambda u: lambda at: fills_exts(ctx, new, s, ok, a, x, u, at),
                    lambda x: lambda u: lambda at: fills_exts_within(n, ctx, new, s, ok, fine, a, x, u, at), result, Sort(j), dc, two,
                ),
                subst_within(
                    n, Cons(a, ctx), Cons(subst(s, a), new), lambda x: exts(s, x),
                    lambda x: lambda u: lambda at: fills_exts(ctx, new, s, ok, a, x, u, at),
                    lambda x: lambda u: lambda at: fills_exts_within(n, ctx, new, s, ok, fine, a, x, u, at), b, result, db, three,
                ),
            ))
        case (App(f, a), OfApp(domain, codomain, df, da, _), Both(one, two)):
            return Both(
                subst_within(n, ctx, new, s, ok, fine, f, Prod(domain, codomain), df, one),
                subst_within(n, ctx, new, s, ok, fine, a, domain, da, two),
            )
        case (Num(), OfNum(), _):
            return within
        case (Zero(), OfZero(), _):
            return Tt()
        case (Succ(k), OfSucc(dk), _):
            return subst_within(n, ctx, new, s, ok, fine, k, Num(), dk, within)
        case (Rec(p, z, f, k), OfRec(level, _, dp, dz, df, dk, Refl(), _), Both(one, Both(two, Both(three, four)))):
            return Both(subst_within(n, ctx, new, s, ok, fine, p, Prod(Num(), Sort(level)), dp, one), Both(
                subst_within(n, ctx, new, s, ok, fine, z, App(p, Zero()), dz, two), Both(
                    within_as_type(
                        n, sym(subst_step_type(s, p)), typed_subst(ctx, new, s, ok, f, step_type(p), df),
                        subst_within(n, ctx, new, s, ok, fine, f, step_type(p), df, three),
                    ),
                    subst_within(n, ctx, new, s, ok, fine, k, Num(), dk, four),
                ),
            ))
        case (_, Convert(old, k, d1, _, ds), Both(one, two)):
            return Both(subst_within(n, ctx, new, s, ok, fine, t, old, d1, one), subst_within(n, ctx, new, s, ok, fine, c, Sort(k), ds, two))


def fills_first_within(
    n: Nat, ctx: List[Term], m: Term, b: Term, dm: Typed[ctx, m, b], within: Within(n, b, dm), x: Nat, a: Term, at: At[Cons(b, ctx), x, a],
) -> Within(n, subst(lambda y: first(m, y), a), fills_first(ctx, m, b, dm, x, a, at)):
    match x, at:
        case (0, Here(e)):
            return within_as_type(n, unshifted(m, a, b, e), dm, within)
        case (_, There(below, at1, e)):
            return within_as_type(n, unshifted(m, a, below, e), OfVar(at1), Tt())


def put_in_within(
    n: Nat, ctx: List[Term], b: Term, t: Term, a: Term, m: Term, d: Typed[Cons(b, ctx), t, a], dm: Typed[ctx, m, b], one: Within(n, a, d),
    two: Within(n, b, dm),
) -> Within(n, subst(lambda x: first(m, x), a), typed_put_in(ctx, b, t, a, m, d, dm)):
    return subst_within(
        n, Cons(b, ctx), ctx, lambda x: first(m, x), lambda x: lambda u: lambda at: fills_first(ctx, m, b, dm, x, u, at),
        lambda x: lambda u: lambda at: fills_first_within(n, ctx, m, b, dm, two, x, u, at), t, a, d, one,
    )


def fills_alike_within(
    n: Nat, ctx: List[Term], a: Term, a1: Term, k: Nat, alike: Alike[a1, a], da: Typed[ctx, a, Sort(k)], within: Within(n, Sort(k), da),
    x: Nat, u: Term, at: At[Cons(a, ctx), x, u],
) -> Within(n, subst(ids, u), fills_alike(ctx, a, a1, k, alike, da, x, u, at)):
    match x, at:
        case (0, Here(e)):
            return within_as_type(
                n, trans(subst_ids(u), e), Convert(
                    shift(a1), k, OfVar(Here(Refl())), Same(alike_rename(suc, a1, a, alike)), typed_shift(ctx, a1, a, Sort(k), da)
                ), Both(Tt(), shift_within(n, ctx, a1, a, Sort(k), da, within)),
            )
        case (_, There(_, _, _)):
            return Tt()


def other_domain_within(
    n: Nat, ctx: List[Term], a: Term, a1: Term, k: Nat, alike: Alike[a1, a], da: Typed[ctx, a, Sort(k)], one: Within(n, Sort(k), da), t: Term,
    c: Term, d: Typed[Cons(a, ctx), t, c], two: Within(n, c, d),
) -> Within(n, c, other_domain(ctx, a, a1, k, alike, da, t, c, d)):
    return within_in_place(n, sym(subst_ids(t)), as_type(sym(subst_ids(c)), typed_subst(
        Cons(a, ctx), Cons(a1, ctx), ids, lambda x: lambda u: lambda at: fills_alike(ctx, a, a1, k, alike, da, x, u, at), t, c, d
    )), within_as_type(n, sym(subst_ids(c)), typed_subst(
        Cons(a, ctx), Cons(a1, ctx), ids, lambda x: lambda u: lambda at: fills_alike(ctx, a, a1, k, alike, da, x, u, at), t, c, d
    ), subst_within(
        n, Cons(a, ctx), Cons(a1, ctx), ids, lambda x: lambda u: lambda at: fills_alike(ctx, a, a1, k, alike, da, x, u, at),
        lambda x: lambda u: lambda at: fills_alike_within(n, ctx, a, a1, k, alike, da, one, x, u, at), t, c, d, two,
    )))


# -- the parts of a derivation -----------------------------------------------


def ProdWithin[ctx: List[Term], a: Term, b: Term](n: Nat, parts: ProdParts[ctx, a, b]) -> Type:
    match parts:
        case ProdPart(i, j, da, db):
            return And[Less[j, n], And[Within(n, Sort(i), da), Within(n, Sort(j), db)]]


def prod_parts_within(n: Nat, ctx: List[Term], a: Term, b: Term, c: Term, d: Typed[ctx, Prod(a, b), c], within: Within(n, c, d)) -> ProdWithin(
    n, prod_parts(ctx, a, b, c, d)
):
    match d, within:
        case (OfProd(_, _, _, _, _), _):
            return within
        case (Convert(old, _, d1, _, _), Both(one, _)):
            return prod_parts_within(n, ctx, a, b, old, d1, one)


def succ_part_within(n: Nat, ctx: List[Term], m: Term, c: Term, d: Typed[ctx, Succ(m), c], within: Within(n, c, d)) -> Within(
    n, Num(), succ_part(ctx, m, c, d)
):
    match d, within:
        case (OfSucc(_), _):
            return within
        case (Convert(old, _, d1, _, _), Both(one, _)):
            return succ_part_within(n, ctx, m, old, d1, one)


# -- the type of a type ------------------------------------------------------


def SortWithin[ctx: List[Term], a: Term](n: Nat, found: HasSort[ctx, a]) -> Type:
    match found:
        case Pair(i, d):
            return Within(n, Sort(i), d)


def level_low[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], a: Term, i: Nat, valid: Valid[ctx], fine: ValidWithin(n, valid),
    d: Typed[ctx, a, Sort(i)], within: Within(n, Sort(i), d),
) -> Less[i, n]:
    """The universe of a type is one of the tower's: the tower holds the type."""
    match in_universe(n, low, i, subst(lambda y: up(0, y), a), belongs(
        n, low, tower, ctx, a, Sort(i), d, within, lambda y: up(0, y),
        lambda x: lambda c: lambda at: filled_up(n, low, tower, ctx, valid, fine, 0, x, c, at),
    )):
        case Both(less, _):
            return less


def Higher(n: Nat, c: Term) -> Type:
    match c:
        case Sort(i):
            return Less[suc(i), n]
        case _:
            return Unit


def Room[ctx: List[Term], t: Term](n: Nat, c: Term, d: Typed[ctx, t, c]) -> Type:
    """There is room for the type of the type: a universe, a product or the type of numbers has the next universe."""
    match d:
        case OfVar(_):
            return Unit
        case OfSort():
            return Higher(n, c)
        case OfProd(i, j, _, _, _):
            return Less[suc(larger(i, j)), n]
        case OfLam(_, _, _, _, _, _, _):
            return Unit
        case OfApp(_, _, _, _, _):
            return Unit
        case Convert(_, _, _, _, _):
            return Unit
        case OfNum():
            return Less[1, n]
        case OfZero():
            return Less[0, n]
        case OfSucc(_):
            return Less[0, n]
        case OfRec(_, _, _, _, _, _, _, _):
            return Unit


def fn_room(n: Nat, ctx: List[Term], f: Term, a: Term, b: Term, d: Typed[ctx, f, Prod(a, b)]) -> Room(n, Prod(a, b), d):
    """The type of a function is none of the three."""
    match d:
        case OfVar(_):
            return Tt()
        case OfProd(_, _, _, _, e):
            return impossible(e)
        case OfLam(_, _, _, _, _, _, _):
            return Tt()
        case OfApp(_, _, _, _, _):
            return Tt()
        case Convert(_, _, _, _, _):
            return Tt()
        case OfRec(_, _, _, _, _, _, _, _):
            return Tt()
