"""The typing rules of the kernel's core, and that reduction keeps types.

A context lists the types of the free variables, the innermost first. The
universes form an endless row: ``Sort(n)`` is a member of ``Sort(n + 1)``, and
each holds the members of the ones before it. The type of numbers is a member of
the first universe. A recursion over a number has the type that its motive gives
for the number: the first case has the type for zero, and the step leads from a
number and a result for it to a result for its successor.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Both, Cons, Eq, Exists, List, Nil, Pair, Refl, cong, sym, trans
from pcc.proof.rules_extensional import turn
from pcc.proof.rules_fits import Equivalent, Fits, Same, fits_alike, fits_rename, fits_subst, fits_then, larger, prod_fits, small_same
from pcc.proof.rules_reduction import (
    Alike, Go, Par, ParApp, ParBeta, ParLam, ParNum, ParProd, ParRec, ParRecSucc, ParRecZero, Pars, ParSort, ParSucc, ParVar, ParZero, Stay,
    alike_reduct, alike_rename, alike_same, alike_turn, par_put_in, par_same, par_step_type, target,
)
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Rename, Sort, Subst, Succ, Term, Var, Zero, ext, exts, first, ids, put_in, rename, rename_put_in, rename_shift,
    rename_step_type, shift, shift_put_in, step_at, step_body, step_done, step_end, step_type, subst, subst_ids, subst_put_in, subst_shift,
    subst_step_type,
)
from pcc.proof.runtime import Data, Fn, Nat, Pi, Type, suc


class At[ctx: List[Term], x: Nat, a: Term](Data):
    """Variable ``x`` has type ``a``."""


@dataclass(frozen=True)
class Here[b: Term, rest: List[Term], a: Term](At[Cons(b, rest), 0, a]):
    is_: Eq[a, shift(b)]


@dataclass(frozen=True)
class There[b: Term, rest: List[Term], x: Nat, a: Term](At[Cons(b, rest), suc(x), a]):
    below: Term
    at: At[rest, x, below]
    is_: Eq[a, shift(below)]


class Typed[ctx: List[Term], t: Term, a: Term](Data):
    """``t`` has type ``a``."""


@dataclass(frozen=True)
class OfVar[ctx: List[Term], x: Nat, a: Term](Typed[ctx, Var(x), a]):
    at: At[ctx, x, a]


@dataclass(frozen=True)
class OfSort[ctx: List[Term], n: Nat](Typed[ctx, Sort(n), Sort(suc(n))]):
    pass


@dataclass(frozen=True)
class OfProd[ctx: List[Term], a: Term, b: Term, c: Term](Typed[ctx, Prod(a, b), c]):
    i: Nat
    j: Nat
    domain: Typed[ctx, a, Sort(i)]
    codomain: Typed[Cons(a, ctx), b, Sort(j)]
    is_: Eq[c, Sort(larger(i, j))]


@dataclass(frozen=True)
class OfLam[ctx: List[Term], a: Term, b: Term, c: Term](Typed[ctx, Lam(a, b), c]):
    result: Term
    i: Nat
    j: Nat
    domain: Typed[ctx, a, Sort(i)]
    codomain: Typed[Cons(a, ctx), result, Sort(j)]
    body: Typed[Cons(a, ctx), b, result]
    is_: Eq[c, Prod(a, result)]


@dataclass(frozen=True)
class OfApp[ctx: List[Term], f: Term, a: Term, c: Term](Typed[ctx, App(f, a), c]):
    domain: Term
    codomain: Term
    fn: Typed[ctx, f, Prod(domain, codomain)]
    arg: Typed[ctx, a, domain]
    is_: Eq[c, put_in(codomain, a)]


@dataclass(frozen=True)
class OfNum[ctx: List[Term]](Typed[ctx, Num(), Sort(0)]):
    pass


@dataclass(frozen=True)
class OfZero[ctx: List[Term]](Typed[ctx, Zero(), Num()]):
    pass


@dataclass(frozen=True)
class OfSucc[ctx: List[Term], t: Term](Typed[ctx, Succ(t), Num()]):
    before: Typed[ctx, t, Num()]


@dataclass(frozen=True)
class OfRec[ctx: List[Term], p: Term, z: Term, s: Term, n: Term, c: Term](Typed[ctx, Rec(p, z, s, n), c]):
    """Recursion over ``n``. ``motive`` is ``p`` again, for what is said of a derivation without its term."""
    level: Nat
    motive: Term
    family: Typed[ctx, p, Prod(Num(), Sort(level))]
    zero: Typed[ctx, z, App(motive, Zero())]
    step: Typed[ctx, s, step_type(motive)]
    number: Typed[ctx, n, Num()]
    same: Eq[motive, p]
    is_: Eq[c, App(p, n)]


@dataclass(frozen=True)
class Convert[ctx: List[Term], t: Term, c: Term](Typed[ctx, t, c]):
    """A term has every type that its type fits."""
    old: Term
    n: Nat
    typed: Typed[ctx, t, old]
    fits: Fits[old, c]
    sort: Typed[ctx, c, Sort(n)]


class Valid[ctx: List[Term]](Data):
    """Each type in the context is one, over the types outside it."""


@dataclass(frozen=True)
class Empty_(Valid[Nil()]):
    pass


@dataclass(frozen=True)
class More[a: Term, rest: List[Term]](Valid[Cons(a, rest)]):
    n: Nat
    outer: Valid[rest]
    type_: Typed[rest, a, Sort(n)]


def as_type[ctx: List[Term], t: Term, a: Term, b: Term](e: Eq[b, a], d: Typed[ctx, t, a]) -> Typed[ctx, t, b]:
    match e:
        case Refl():
            return d


def in_place[ctx: List[Term], t: Term, u: Term, a: Term](e: Eq[u, t], d: Typed[ctx, t, a]) -> Typed[ctx, u, a]:
    match e:
        case Refl():
            return d


# -- renaming ----------------------------------------------------------------


def Renames(ctx: List[Term], new: List[Term], rho: Rename) -> Type:
    return Pi[Nat, lambda x: Pi[Term, lambda a: Fn[At[ctx, x, a], At[new, rho(x), rename(rho, a)]]]]


def shifted(rho: Rename, a: Term, b: Term, e: Eq[a, shift(b)]) -> Eq[rename(lambda x: ext(rho, x), a), shift(rename(rho, b))]:
    match e:
        case Refl():
            return rename_shift(rho, b)


def renames_ext(ctx: List[Term], new: List[Term], rho: Rename, ok: Renames(ctx, new, rho), b: Term, x: Nat, a: Term, at: At[Cons(b, ctx), x, a]) -> At[
    Cons(rename(rho, b), new), ext(rho, x), rename(lambda y: ext(rho, y), a)
]:
    match x, at:
        case (0, Here(e)):
            return Here(shifted(rho, a, b, e))
        case (_, There(below, at1, e)):
            return There(rename(rho, below), ok(x - 1)(below)(at1), shifted(rho, a, below, e))


def rename_result(rho: Rename, c: Term, n: Term, m: Term, e: Eq[c, put_in(n, m)]) -> Eq[
    rename(rho, c), put_in(rename(lambda x: ext(rho, x), n), rename(rho, m))
]:
    match e:
        case Refl():
            return rename_put_in(rho, n, m)


def rename_same(rho: Rename, a: Term, b: Term, e: Eq[a, b]) -> Eq[rename(rho, a), rename(rho, b)]:
    match e:
        case Refl():
            return Refl()


def typed_rename(ctx: List[Term], new: List[Term], rho: Rename, ok: Renames(ctx, new, rho), t: Term, c: Term, d: Typed[ctx, t, c]) -> Typed[
    new, rename(rho, t), rename(rho, c)
]:
    match t, d:
        case (Var(x), OfVar(at)):
            return OfVar(ok(x)(c)(at))
        case (Sort(_), OfSort()):
            return OfSort()
        case (Prod(a, b), OfProd(i, j, da, db, e)):
            return OfProd(i, j, typed_rename(ctx, new, rho, ok, a, Sort(i), da), typed_rename(
                Cons(a, ctx), Cons(rename(rho, a), new), lambda x: ext(rho, x),
                lambda x: lambda u: lambda at: renames_ext(ctx, new, rho, ok, a, x, u, at), b, Sort(j), db,
            ), rename_same(rho, c, Sort(larger(i, j)), e))
        case (Lam(a, b), OfLam(result, i, j, da, dc, db, e)):
            return OfLam(
                rename(lambda x: ext(rho, x), result), i, j, typed_rename(ctx, new, rho, ok, a, Sort(i), da), typed_rename(
                    Cons(a, ctx), Cons(rename(rho, a), new), lambda x: ext(rho, x),
                    lambda x: lambda u: lambda at: renames_ext(ctx, new, rho, ok, a, x, u, at), result, Sort(j), dc,
                ), typed_rename(
                    Cons(a, ctx), Cons(rename(rho, a), new), lambda x: ext(rho, x),
                    lambda x: lambda u: lambda at: renames_ext(ctx, new, rho, ok, a, x, u, at), b, result, db,
                ), rename_same(rho, c, Prod(a, result), e),
            )
        case (App(f, a), OfApp(domain, codomain, df, da, e)):
            return OfApp(
                rename(rho, domain), rename(lambda x: ext(rho, x), codomain), typed_rename(ctx, new, rho, ok, f, Prod(domain, codomain), df),
                typed_rename(ctx, new, rho, ok, a, domain, da), rename_result(rho, c, codomain, a, e),
            )
        case (Num(), OfNum()):
            return OfNum()
        case (Zero(), OfZero()):
            return OfZero()
        case (Succ(k), OfSucc(dk)):
            return OfSucc(typed_rename(ctx, new, rho, ok, k, Num(), dk))
        case (Rec(p, z, s, n), OfRec(level, _, dp, dz, ds, dn, Refl(), e)):
            return OfRec(
                level, rename(rho, p), typed_rename(ctx, new, rho, ok, p, Prod(Num(), Sort(level)), dp),
                typed_rename(ctx, new, rho, ok, z, App(p, Zero()), dz),
                as_type(sym(rename_step_type(rho, p)), typed_rename(ctx, new, rho, ok, s, step_type(p), ds)),
                typed_rename(ctx, new, rho, ok, n, Num(), dn), Refl(), rename_same(rho, c, App(p, n), e),
            )
        case (_, Convert(old, n, d1, fits, ds)):
            return Convert(
                rename(rho, old), n, typed_rename(ctx, new, rho, ok, t, old, d1), fits_rename(rho, old, c, fits),
                typed_rename(ctx, new, rho, ok, c, Sort(n), ds),
            )


def typed_shift(ctx: List[Term], b: Term, t: Term, a: Term, d: Typed[ctx, t, a]) -> Typed[Cons(b, ctx), shift(t), shift(a)]:
    return typed_rename(ctx, Cons(b, ctx), suc, lambda x: lambda u: lambda at: There(u, at, Refl()), t, a, d)


# -- substitution ------------------------------------------------------------


def Fills(ctx: List[Term], new: List[Term], s: Subst) -> Type:
    return Pi[Nat, lambda x: Pi[Term, lambda a: Fn[At[ctx, x, a], Typed[new, s(x), subst(s, a)]]]]


def subst_same(s: Subst, a: Term, b: Term, e: Eq[a, b]) -> Eq[subst(s, a), subst(s, b)]:
    match e:
        case Refl():
            return Refl()


def shifted_in(s: Subst, a: Term, b: Term, e: Eq[a, shift(b)]) -> Eq[subst(lambda x: exts(s, x), a), shift(subst(s, b))]:
    return trans(subst_same(lambda x: exts(s, x), a, shift(b), e), subst_shift(s, b))


def fills_exts(ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), b: Term, x: Nat, a: Term, at: At[Cons(b, ctx), x, a]) -> Typed[
    Cons(subst(s, b), new), exts(s, x), subst(lambda y: exts(s, y), a)
]:
    match x, at:
        case (0, Here(e)):
            return OfVar(Here(shifted_in(s, a, b, e)))
        case (_, There(below, at1, e)):
            return as_type(shifted_in(s, a, below, e), typed_shift(new, subst(s, b), s(x - 1), subst(s, below), ok(x - 1)(below)(at1)))


def subst_result(s: Subst, c: Term, n: Term, m: Term, e: Eq[c, put_in(n, m)]) -> Eq[subst(s, c), put_in(subst(lambda x: exts(s, x), n), subst(s, m))]:
    return trans(subst_same(s, c, put_in(n, m), e), subst_put_in(s, n, m))


def typed_subst(ctx: List[Term], new: List[Term], s: Subst, ok: Fills(ctx, new, s), t: Term, c: Term, d: Typed[ctx, t, c]) -> Typed[
    new, subst(s, t), subst(s, c)
]:
    match t, d:
        case (Var(x), OfVar(at)):
            return ok(x)(c)(at)
        case (Sort(_), OfSort()):
            return OfSort()
        case (Prod(a, b), OfProd(i, j, da, db, e)):
            return OfProd(i, j, typed_subst(ctx, new, s, ok, a, Sort(i), da), typed_subst(
                Cons(a, ctx), Cons(subst(s, a), new), lambda x: exts(s, x),
                lambda x: lambda u: lambda at: fills_exts(ctx, new, s, ok, a, x, u, at), b, Sort(j), db,
            ), subst_same(s, c, Sort(larger(i, j)), e))
        case (Lam(a, b), OfLam(result, i, j, da, dc, db, e)):
            return OfLam(
                subst(lambda x: exts(s, x), result), i, j, typed_subst(ctx, new, s, ok, a, Sort(i), da), typed_subst(
                    Cons(a, ctx), Cons(subst(s, a), new), lambda x: exts(s, x),
                    lambda x: lambda u: lambda at: fills_exts(ctx, new, s, ok, a, x, u, at), result, Sort(j), dc,
                ), typed_subst(
                    Cons(a, ctx), Cons(subst(s, a), new), lambda x: exts(s, x),
                    lambda x: lambda u: lambda at: fills_exts(ctx, new, s, ok, a, x, u, at), b, result, db,
                ), subst_same(s, c, Prod(a, result), e),
            )
        case (App(f, a), OfApp(domain, codomain, df, da, e)):
            return OfApp(
                subst(s, domain), subst(lambda x: exts(s, x), codomain), typed_subst(ctx, new, s, ok, f, Prod(domain, codomain), df),
                typed_subst(ctx, new, s, ok, a, domain, da), subst_result(s, c, codomain, a, e),
            )
        case (Num(), OfNum()):
            return OfNum()
        case (Zero(), OfZero()):
            return OfZero()
        case (Succ(k), OfSucc(dk)):
            return OfSucc(typed_subst(ctx, new, s, ok, k, Num(), dk))
        case (Rec(p, z, f, n), OfRec(level, _, dp, dz, df, dn, Refl(), e)):
            return OfRec(
                level, subst(s, p), typed_subst(ctx, new, s, ok, p, Prod(Num(), Sort(level)), dp),
                typed_subst(ctx, new, s, ok, z, App(p, Zero()), dz),
                as_type(sym(subst_step_type(s, p)), typed_subst(ctx, new, s, ok, f, step_type(p), df)),
                typed_subst(ctx, new, s, ok, n, Num(), dn), Refl(), subst_same(s, c, App(p, n), e),
            )
        case (_, Convert(old, n, d1, fits, ds)):
            return Convert(
                subst(s, old), n, typed_subst(ctx, new, s, ok, t, old, d1), fits_subst(s, old, c, fits),
                typed_subst(ctx, new, s, ok, c, Sort(n), ds),
            )


def unshifted(m: Term, a: Term, b: Term, e: Eq[a, shift(b)]) -> Eq[subst(lambda x: first(m, x), a), b]:
    return trans(subst_same(lambda x: first(m, x), a, shift(b), e), shift_put_in(b, m))


def fills_first(ctx: List[Term], m: Term, b: Term, dm: Typed[ctx, m, b], x: Nat, a: Term, at: At[Cons(b, ctx), x, a]) -> Typed[
    ctx, first(m, x), subst(lambda y: first(m, y), a)
]:
    match x, at:
        case (0, Here(e)):
            return as_type(unshifted(m, a, b, e), dm)
        case (_, There(below, at1, e)):
            return as_type(unshifted(m, a, below, e), OfVar(at1))


def typed_put_in(ctx: List[Term], b: Term, t: Term, a: Term, m: Term, d: Typed[Cons(b, ctx), t, a], dm: Typed[ctx, m, b]) -> Typed[
    ctx, put_in(t, m), put_in(a, m)
]:
    return typed_subst(Cons(b, ctx), ctx, lambda x: first(m, x), lambda x: lambda u: lambda at: fills_first(ctx, m, b, dm, x, u, at), t, a, d)


def fills_alike(ctx: List[Term], a: Term, a1: Term, n: Nat, alike: Alike[a1, a], da: Typed[ctx, a, Sort(n)], x: Nat, u: Term, at: At[Cons(a, ctx), x, u]) -> Typed[
    Cons(a1, ctx), Var(x), subst(ids, u)
]:
    match x, at:
        case (0, Here(e)):
            return as_type(trans(subst_ids(u), e), Convert(
                shift(a1), n, OfVar(Here(Refl())), Same(alike_rename(suc, a1, a, alike)), typed_shift(ctx, a1, a, Sort(n), da)
            ))
        case (_, There(below, at1, e)):
            return OfVar(There(below, at1, trans(subst_ids(u), e)))


def other_domain(
    ctx: List[Term], a: Term, a1: Term, n: Nat, alike: Alike[a1, a], da: Typed[ctx, a, Sort(n)], t: Term, c: Term, d: Typed[Cons(a, ctx), t, c],
) -> Typed[Cons(a1, ctx), t, c]:
    """The type of a variable may be replaced by one with a common reduct."""
    return in_place(sym(subst_ids(t)), as_type(sym(subst_ids(c)), typed_subst(
        Cons(a, ctx), Cons(a1, ctx), ids, lambda x: lambda u: lambda at: fills_alike(ctx, a, a1, n, alike, da, x, u, at), t, c, d
    )))


# -- what a derivation says about the parts ----------------------------------


class ProdParts[ctx: List[Term], a: Term, b: Term](Data):
    pass


@dataclass(frozen=True)
class ProdPart[ctx: List[Term], a: Term, b: Term](ProdParts[ctx, a, b]):
    i: Nat
    j: Nat
    domain: Typed[ctx, a, Sort(i)]
    codomain: Typed[Cons(a, ctx), b, Sort(j)]


def prod_parts(ctx: List[Term], a: Term, b: Term, c: Term, d: Typed[ctx, Prod(a, b), c]) -> ProdParts[ctx, a, b]:
    match d:
        case OfProd(i, j, da, db, _):
            return ProdPart(i, j, da, db)
        case Convert(old, _, d1, _, _):
            return prod_parts(ctx, a, b, old, d1)


class LamParts[ctx: List[Term], a: Term, b: Term, c: Term](Data):
    pass


@dataclass(frozen=True)
class LamPart[ctx: List[Term], a: Term, b: Term, c: Term](LamParts[ctx, a, b, c]):
    result: Term
    i: Nat
    j: Nat
    domain: Typed[ctx, a, Sort(i)]
    codomain: Typed[Cons(a, ctx), result, Sort(j)]
    body: Typed[Cons(a, ctx), b, result]
    fits: Fits[Prod(a, result), c]


def alike_is(a: Term, c: Term, e: Eq[c, a]) -> Alike[a, c]:
    match e:
        case Refl():
            return alike_same(a)


def lam_parts(ctx: List[Term], a: Term, b: Term, c: Term, d: Typed[ctx, Lam(a, b), c]) -> LamParts[ctx, a, b, c]:
    match d:
        case OfLam(result, i, j, da, dc, db, e):
            return LamPart(result, i, j, da, dc, db, Same(alike_is(Prod(a, result), c, e)))
        case Convert(old, _, d1, fits, _):
            match lam_parts(ctx, a, b, old, d1):
                case LamPart(result, i, j, da, dc, db, one):
                    return LamPart(result, i, j, da, dc, db, fits_then(Prod(a, result), old, c, one, fits))


def succ_part(ctx: List[Term], m: Term, c: Term, d: Typed[ctx, Succ(m), c]) -> Typed[ctx, m, Num()]:
    match d:
        case OfSucc(dm):
            return dm
        case Convert(old, _, d1, _, _):
            return succ_part(ctx, m, old, d1)


class RecParts[ctx: List[Term], p: Term, z: Term, s: Term, n: Term](Data):
    pass


@dataclass(frozen=True)
class RecPart[ctx: List[Term], p: Term, z: Term, s: Term, n: Term](RecParts[ctx, p, z, s, n]):
    level: Nat
    motive: Typed[ctx, p, Prod(Num(), Sort(level))]
    zero: Typed[ctx, z, App(p, Zero())]
    step: Typed[ctx, s, step_type(p)]
    number: Typed[ctx, n, Num()]


def rec_parts(ctx: List[Term], p: Term, z: Term, s: Term, n: Term, c: Term, d: Typed[ctx, Rec(p, z, s, n), c]) -> RecParts[ctx, p, z, s, n]:
    match d:
        case OfRec(level, _, dp, dz, ds, dn, Refl(), _):
            return RecPart(level, dp, dz, ds, dn)
        case Convert(old, _, d1, _, _):
            return rec_parts(ctx, p, z, s, n, old, d1)


# -- every type has a universe -----------------------------------------------


type HasSort[ctx: List[Term], a: Term] = Exists[Nat, lambda n: Typed[ctx, a, Sort(n)]]


def var_sort(ctx: List[Term], x: Nat, a: Term, valid: Valid[ctx], at: At[ctx, x, a]) -> HasSort[ctx, a]:
    match ctx, x, valid, at:
        case (Cons(b, rest), 0, More(n, _, db), Here(e)):
            return Pair(n, in_place(e, typed_shift(rest, b, b, Sort(n), db)))
        case (Cons(b, rest), _, More(_, outer, _), There(below, at1, e)):
            match var_sort(rest, x - 1, below, outer, at1):
                case Pair(n, d):
                    return Pair(n, in_place(e, typed_shift(rest, b, below, Sort(n), d)))


def motive_at(ctx: List[Term], p: Term, m: Term, level: Nat, dp: Typed[ctx, p, Prod(Num(), Sort(level))], dm: Typed[ctx, m, Num()]) -> Typed[
    ctx, App(p, m), Sort(level)
]:
    """What a motive gives for a number is a type."""
    return OfApp(Num(), Sort(level), dp, dm, Refl())


def step_typed(ctx: List[Term], p: Term, level: Nat, dp: Typed[ctx, p, Prod(Num(), Sort(level))]) -> Typed[ctx, step_type(p), Sort(level)]:
    """The type of the step of a recursion is a type."""
    return OfProd(0, level, OfNum(), OfProd(
        level, level, motive_at(Cons(Num(), ctx), shift(p), Var(0), level, typed_shift(ctx, Num(), p, Prod(Num(), Sort(level)), dp), OfVar(Here(Refl()))),
        motive_at(
            Cons(App(shift(p), Var(0)), Cons(Num(), ctx)), shift(shift(p)), Succ(Var(1)), level, typed_shift(
                Cons(Num(), ctx), App(shift(p), Var(0)), shift(p), Prod(Num(), Sort(level)), typed_shift(ctx, Num(), p, Prod(Num(), Sort(level)), dp)
            ), OfSucc(OfVar(There(Num(), Here(Refl()), Refl()))),
        ), cong(Sort, sym(small_same(level))),
    ), Refl())


def type_sort(ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], d: Typed[ctx, t, c]) -> HasSort[ctx, c]:
    match t, d:
        case (Var(x), OfVar(at)):
            return var_sort(ctx, x, c, valid, at)
        case (Sort(n), OfSort()):
            return Pair(suc(suc(n)), OfSort())
        case (Prod(_, _), OfProd(i, j, _, _, e)):
            return Pair(suc(larger(i, j)), in_place(e, OfSort()))
        case (Lam(_, _), OfLam(_, i, j, da, dc, _, e)):
            return Pair(larger(i, j), in_place(e, OfProd(i, j, da, dc, Refl())))
        case (App(f, a), OfApp(domain, codomain, df, da, e)):
            match type_sort(ctx, f, Prod(domain, codomain), valid, df):
                case Pair(n, dp):
                    match prod_parts(ctx, domain, codomain, Sort(n), dp):
                        case ProdPart(_, j, _, dc):
                            return Pair(j, in_place(e, typed_put_in(ctx, domain, codomain, Sort(j), a, dc, da)))
        case (Num(), OfNum()):
            return Pair(suc(0), OfSort())
        case (Zero(), OfZero()):
            return Pair(0, OfNum())
        case (Succ(_), OfSucc(_)):
            return Pair(0, OfNum())
        case (Rec(p, _, _, n), OfRec(level, _, dp, _, _, dn, Refl(), e)):
            return Pair(level, in_place(e, motive_at(ctx, p, n, level, dp, dn)))
        case (_, Convert(_, n, _, _, ds)):
            return Pair(n, ds)


# -- reduction keeps types ---------------------------------------------------


def one_pars[t: Term, u: Term](r: Par[t, u]) -> Pars[t, u]:
    return Go(r, Stay())


def one_alike[u: Term](t: Term, r: Par[t, u]) -> Alike[t, u]:
    return alike_reduct(t, one_pars(r))


def contracted(
    ctx: List[Term], d0: Term, b1: Term, a: Term, a1: Term, domain: Term, codomain: Term, n: Nat, ra: Par[a, a1],
    ds: Typed[ctx, put_in(codomain, a), Sort(n)], da: Typed[ctx, a1, domain], parts: LamParts[ctx, d0, b1, Prod(domain, codomain)],
) -> Typed[ctx, put_in(b1, a1), put_in(codomain, a)]:
    match parts:
        case LamPart(result, i, _, dd, _, db, fits):
            match prod_fits(d0, result, domain, codomain, fits):
                case Both(same_domain, result_fits):
                    return Convert(
                        put_in(result, a1), n, typed_put_in(ctx, d0, b1, result, a1, db, Convert(domain, i, da, Equivalent(turn(same_domain)), dd)),
                        fits_alike(
                            put_in(result, a1), put_in(codomain, a1), put_in(codomain, a),
                            fits_subst(lambda x: first(a1, x), result, codomain, result_fits),
                            alike_turn(one_alike(put_in(codomain, a), par_put_in(codomain, a, a1, par_same(codomain), ra))),
                        ), ds,
                    )


def rec_reduced(
    ctx: List[Term], p: Term, n: Term, p1: Term, z1: Term, s1: Term, n1: Term, level: Nat, rp: Par[p, p1], rn: Par[n, n1],
    dp: Typed[ctx, p, Prod(Num(), Sort(level))], dn: Typed[ctx, n, Num()], dp1: Typed[ctx, p1, Prod(Num(), Sort(level))],
    dz1: Typed[ctx, z1, App(p, Zero())], ds1: Typed[ctx, s1, step_type(p)], dn1: Typed[ctx, n1, Num()],
) -> Typed[ctx, Rec(p1, z1, s1, n1), App(p, n)]:
    """A recursion whose parts were reduced keeps its type."""
    return Convert(
        App(p1, n1), level, OfRec(
            level, p1, dp1, Convert(
                App(p, Zero()), level, dz1, Same(one_alike(App(p, Zero()), ParApp(rp, ParZero()))), motive_at(ctx, p1, Zero(), level, dp1, OfZero())
            ), Convert(step_type(p), level, ds1, Same(one_alike(step_type(p), par_step_type(p, rp))), step_typed(ctx, p1, level, dp1)),
            dn1, Refl(), Refl(),
        ), Same(alike_turn(one_alike(App(p, n), ParApp(rp, rn)))), motive_at(ctx, p, n, level, dp, dn),
    )


def rec_unfolded(
    ctx: List[Term], p: Term, n: Term, p1: Term, z1: Term, s1: Term, n1: Term, level: Nat, rn: Par[n, n1],
    dp: Typed[ctx, p, Prod(Num(), Sort(level))], dn: Typed[ctx, n, Num()], ds1: Typed[ctx, s1, step_type(p)], dn1: Typed[ctx, n1, Num()],
    rec: Typed[ctx, Rec(p1, z1, s1, n1), App(p, n)],
) -> Typed[ctx, App(App(s1, n1), Rec(p1, z1, s1, n1)), App(p, Succ(n))]:
    """The step, applied to a number and to the recursion over it, has the type for the successor."""
    return Convert(
        App(p, Succ(n1)), level, OfApp(
            App(p, n1), step_end(p, n1), OfApp(Num(), step_body(p), ds1, dn1, sym(step_at(p, n1))), Convert(
                App(p, n), level, rec, Same(one_alike(App(p, n), ParApp(par_same(p), rn))), motive_at(ctx, p, n1, level, dp, dn1)
            ), sym(step_done(p, n1, Rec(p1, z1, s1, n1))),
        ), Same(alike_turn(one_alike(App(p, Succ(n)), ParApp(par_same(p), ParSucc(rn))))), motive_at(ctx, p, Succ(n), level, dp, OfSucc(dn)),
    )


def typed_par[u: Term](ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], d: Typed[ctx, t, c], r: Par[t, u]) -> Typed[ctx, u, c]:
    """Name the recursive derivations before inspecting the reducts.

    Their calls then stay in this function. The cases on the reducts can
    compute separately, including when the reductions are still unknown.
    """
    match t, d, r:
        case (Var(_), OfVar(at), ParVar()):
            return OfVar(at)
        case (Sort(_), OfSort(), ParSort()):
            return OfSort()
        case (Prod(a, b), OfProd(i, j, da, db, e), ParProd(ra, rb)):
            match (
                typed_par(ctx, a, Sort(i), valid, da, ra),
                typed_par(Cons(a, ctx), b, Sort(j), More(i, valid, da), db, rb),
                target(a, ra), target(b, rb),
            ):
                case (da1, db1, Pair(a1, Refl()), Pair(b1, Refl())):
                    return OfProd(i, j, da1, other_domain(
                        ctx, a, a1, i, alike_turn(one_alike(a, ra)), da, b1, Sort(j), db1,
                    ), e)
        case (Lam(a, b), OfLam(result, i, j, da, dc, db, e), ParLam(ra, rb)):
            match (
                typed_par(ctx, a, Sort(i), valid, da, ra),
                typed_par(Cons(a, ctx), b, result, More(i, valid, da), db, rb),
                target(a, ra), target(b, rb),
            ):
                case (da1, db1, Pair(a1, Refl()), Pair(b1, Refl())):
                    return as_type(e, Convert(
                        Prod(a1, result), larger(i, j), OfLam(
                            result, i, j, da1,
                            other_domain(ctx, a, a1, i, alike_turn(one_alike(a, ra)), da, result, Sort(j), dc),
                            other_domain(
                                ctx, a, a1, i, alike_turn(one_alike(a, ra)), da, b1, result, db1,
                            ), Refl(),
                        ), Same(alike_turn(one_alike(Prod(a, result), ParProd(ra, par_same(result))))), OfProd(i, j, da, dc, Refl()),
                    ))
        case (App(f, a), OfApp(domain, codomain, df, da, e), ParApp(rf, ra)):
            match (
                typed_par(ctx, f, Prod(domain, codomain), valid, df, rf),
                typed_par(ctx, a, domain, valid, da, ra),
                target(a, ra), type_sort(ctx, App(f, a), put_in(codomain, a), valid, OfApp(domain, codomain, df, da, Refl())),
            ):
                case (df1, da1, Pair(a1, Refl()), Pair(n, ds)):
                    return as_type(e, Convert(
                        put_in(codomain, a1), n, OfApp(domain, codomain, df1, da1, Refl()),
                        Same(alike_turn(one_alike(put_in(codomain, a), par_put_in(codomain, a, a1, par_same(codomain), ra)))), ds,
                    ))
        case (App(Lam(d0, b), a), OfApp(domain, codomain, df, da, e), ParBeta(rb, ra)):
            match (
                typed_par(ctx, a, domain, valid, da, ra),
                typed_par(ctx, Lam(d0, b), Prod(domain, codomain), valid, df, ParLam(par_same(d0), rb)),
                target(b, rb), target(a, ra), type_sort(ctx, App(Lam(d0, b), a), put_in(codomain, a), valid, OfApp(domain, codomain, df, da, Refl())),
            ):
                case (da1, df1, Pair(b1, Refl()), Pair(a1, Refl()), Pair(n, ds)):
                    return as_type(e, contracted(
                        ctx, d0, b1, a, a1, domain, codomain, n, ra, ds, da1,
                        lam_parts(ctx, d0, b1, Prod(domain, codomain), df1),
                    ))
        case (Num(), OfNum(), ParNum()):
            return OfNum()
        case (Zero(), OfZero(), ParZero()):
            return OfZero()
        case (Succ(k), OfSucc(dk), ParSucc(rk)):
            return OfSucc(typed_par(ctx, k, Num(), valid, dk, rk))
        case (Rec(p, z, _, Zero()), OfRec(_, _, _, dz, _, _, Refl(), e), ParRecZero(rz)):
            return as_type(e, typed_par(ctx, z, App(p, Zero()), valid, dz, rz))
        case (Rec(p, z, s, Succ(n)), OfRec(level, _, dp, dz, ds, dn, Refl(), e), ParRecSucc(rp, rz, rs, rn)):
            match (
                typed_par(ctx, s, step_type(p), valid, ds, rs),
                typed_par(ctx, n, Num(), valid, succ_part(ctx, n, Num(), dn), rn),
                typed_par(ctx, p, Prod(Num(), Sort(level)), valid, dp, rp),
                typed_par(ctx, z, App(p, Zero()), valid, dz, rz),
                target(p, rp), target(z, rz), target(s, rs), target(n, rn),
            ):
                case (ds1, dn1, dp1, dz1, Pair(p1, Refl()), Pair(z1, Refl()), Pair(s1, Refl()), Pair(n1, Refl())):
                    return as_type(e, rec_unfolded(
                        ctx, p, n, p1, z1, s1, n1, level, rn, dp, succ_part(ctx, n, Num(), dn), ds1, dn1,
                        rec_reduced(
                            ctx, p, n, p1, z1, s1, n1, level, rp, rn, dp, succ_part(ctx, n, Num(), dn),
                            dp1, dz1, ds1, dn1,
                        ),
                    ))
        case (Rec(p, z, s, n), OfRec(level, _, dp, dz, ds, dn, Refl(), e), ParRec(rp, rz, rs, rn)):
            match (
                typed_par(ctx, p, Prod(Num(), Sort(level)), valid, dp, rp),
                typed_par(ctx, z, App(p, Zero()), valid, dz, rz),
                typed_par(ctx, s, step_type(p), valid, ds, rs),
                typed_par(ctx, n, Num(), valid, dn, rn),
                target(p, rp), target(z, rz), target(s, rs), target(n, rn),
            ):
                case (dp1, dz1, ds1, dn1, Pair(p1, Refl()), Pair(z1, Refl()), Pair(s1, Refl()), Pair(n1, Refl())):
                    return as_type(e, rec_reduced(
                        ctx, p, n, p1, z1, s1, n1, level, rp, rn, dp, dn, dp1, dz1, ds1, dn1,
                    ))
        case (_, Convert(old, n, d1, fits, ds), _):
            return Convert(old, n, typed_par(ctx, t, old, valid, d1, r), fits, ds)


def typed_pars[u: Term](ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], d: Typed[ctx, t, c], r: Pars[t, u]) -> Typed[ctx, u, c]:
    """A reduct has every type of the term."""
    match r:
        case Stay():
            return d
        case Go(head, tail):
            match target(t, head):
                case Pair(k, Refl()):
                    return typed_pars(ctx, k, c, valid, typed_par(ctx, t, c, valid, d, head), tail)
