"""A checker for the core rules that returns the derivation it found.

``infer`` answers with a type and the proof that the term has it, so an answer
cannot be wrong. ``least_type`` says that every term has one type that fits all
its others, so there is a best answer. The search is bounded by
``fuel``; ``Nothing`` says that no type was found within it.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Eq, Exists, Just, List, Maybe, Nil, Nothing, Pair, Refl, cong
from pcc.proof.rules_erasure import Ext, beta, erase
from pcc.proof.rules_eta_lift import reaches_product, reaches_sort
from pcc.proof.rules_extensional import same, turn
from pcc.proof.rules_fits import (
    Equivalent, ext_fits, fits_ext,
    Fits, Follow, Grow, IsBelow, Same, Small, alike_fits, below_prod, below_sort, fits_alike, fits_subst, fits_then, larger, prod_fits, small_larger,
    sort_fits,
)
from pcc.proof.rules_reduction import (
    Go, Pars, Stay, alike_equal, alike_reduct, alike_same, alike_turn, develop, par_same, triangle,
)
from pcc.proof.rules_short import short, shorter
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, first, put_in, same_app, same_lam, same_prod, same_rec, shift, step_type,
)
from pcc.proof.rules_typing import (
    At, Convert, Here, LamPart, More, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, ProdPart, There, Typed, Valid,
    lam_parts, motive_at, prod_parts, step_typed, type_sort, typed_pars,
)
from pcc.proof.runtime import Data, Fn, Nat, Pi, suc


# -- a term has a least type -------------------------------------------------


def equal_shift(a: Term, b: Term, k: Term, one: Eq[a, shift(k)], two: Eq[b, shift(k)]) -> Eq[a, b]:
    match one, two:
        case (Refl(), Refl()):
            return Refl()


def one_place(ctx: List[Term], x: Nat, a: Term, b: Term, one: At[ctx, x, a], two: At[ctx, x, b]) -> Eq[a, b]:
    match ctx, x, one, two:
        case (Cons(k, _), 0, Here(e1), Here(e2)):
            return equal_shift(a, b, k, e1, e2)
        case (Cons(_, rest), _, There(k1, at1, e1), There(k2, at2, e2)):
            match one_place(rest, x - 1, k1, k2, at1, at2):
                case Refl():
                    return equal_shift(a, b, k1, e1, e2)


def var_type(ctx: List[Term], x: Nat, a: Term, at: At[ctx, x, a], c: Term, d: Typed[ctx, Var(x), c]) -> Fits[a, c]:
    match d:
        case OfVar(at1):
            return Same(alike_equal(a, c, one_place(ctx, x, a, c, at, at1)))
        case Convert(old, _, d1, fits, _):
            return fits_then(a, old, c, var_type(ctx, x, a, at, old, d1), fits)


def sort_type(ctx: List[Term], n: Nat, c: Term, d: Typed[ctx, Sort(n), c]) -> Fits[Sort(suc(n)), c]:
    match d:
        case OfSort():
            return Same(alike_same(Sort(suc(n))))
        case Convert(old, _, d1, fits, _):
            return fits_then(Sort(suc(n)), old, c, sort_type(ctx, n, old, d1), fits)


def num_type(ctx: List[Term], c: Term, d: Typed[ctx, Num(), c]) -> Fits[Sort(0), c]:
    match d:
        case OfNum():
            return Same(alike_same(Sort(0)))
        case Convert(old, _, d1, fits, _):
            return fits_then(Sort(0), old, c, num_type(ctx, old, d1), fits)


def zero_type(ctx: List[Term], c: Term, d: Typed[ctx, Zero(), c]) -> Fits[Num(), c]:
    match d:
        case OfZero():
            return Same(alike_same(Num()))
        case Convert(old, _, d1, fits, _):
            return fits_then(Num(), old, c, zero_type(ctx, old, d1), fits)


def succ_type(ctx: List[Term], t: Term, c: Term, d: Typed[ctx, Succ(t), c]) -> Fits[Num(), c]:
    match d:
        case OfSucc(_):
            return Same(alike_same(Num()))
        case Convert(old, _, d1, fits, _):
            return fits_then(Num(), old, c, succ_type(ctx, t, old, d1), fits)


def is_type(a: Term, c: Term, e: Eq[c, a]) -> Fits[a, c]:
    match e:
        case Refl():
            return Same(alike_same(a))


def rec_type(ctx: List[Term], p: Term, z: Term, s: Term, n: Term, c: Term, d: Typed[ctx, Rec(p, z, s, n), c]) -> Fits[App(p, n), c]:
    """Every type of a recursion is fitted by what its motive gives for the number."""
    match d:
        case OfRec(_, _, _, _, _, _, _, e):
            return is_type(App(p, n), c, e)
        case Convert(old, _, d1, fits, _):
            return fits_then(App(p, n), old, c, rec_type(ctx, p, z, s, n, old, d1), fits)


type Least[ctx: List[Term], t: Term, p: Term] = Pi[Term, lambda c: Fn[Typed[ctx, t, c], Fits[p, c]]]


class HasLeast[ctx: List[Term], t: Term](Data):
    pass


@dataclass(frozen=True)
class IsLeast[ctx: List[Term], t: Term](HasLeast[ctx, t]):
    """A type of ``t`` that fits every other."""
    type_: Term
    typed: Typed[ctx, t, type_]
    least: Least[ctx, t, type_]


def in_universe(ctx: List[Term], t: Term, p: Term, n: Nat, d: Typed[ctx, t, p], r: Pars[p, Sort(n)]) -> Typed[ctx, t, Sort(n)]:
    return Convert(p, suc(n), d, Same(alike_reduct(p, r)), OfSort())


def universe_least(ctx: List[Term], t: Term, p: Term, i: Nat, n: Nat, r: Pars[p, Sort(i)], least: Least[ctx, t, p], d: Typed[ctx, t, Sort(n)]) -> Small[i, n]:
    return sort_fits(i, n, alike_fits(Sort(i), p, Sort(n), alike_turn(alike_reduct(p, r)), least(Sort(n))(d)))


def grow(n: Nat, m: Nat, h: Small[n, m]) -> Fits[Sort(n), Sort(m)]:
    return Grow(n, m, same(Sort(n)), same(Sort(m)), h)


def follow(a: Term, b: Term, c: Term, d: Term, h: Ext[a, c], e: Fits[b, d]) -> Fits[Prod(a, b), Prod(c, d)]:
    return Follow(a, b, c, d, same(erase(Prod(a, b))), same(erase(Prod(c, d))), h, e)


def prod_least(
    ctx: List[Term], a: Term, b: Term, i: Nat, j: Nat, left: Pi[Nat, lambda n: Fn[Typed[ctx, a, Sort(n)], Small[i, n]]],
    right: Pi[Nat, lambda n: Fn[Typed[Cons(a, ctx), b, Sort(n)], Small[j, n]]], c: Term, d: Typed[ctx, Prod(a, b), c],
) -> Fits[Sort(larger(i, j)), c]:
    match d:
        case OfProd(i1, j1, da, db, e):
            return fits_then(
                Sort(larger(i, j)), Sort(larger(i1, j1)), c,
                grow(larger(i, j), larger(i1, j1), small_larger(i, j, i1, j1, left(i1)(da), right(j1)(db))),
                is_type(Sort(larger(i1, j1)), c, e),
            )
        case Convert(old, _, d1, fits, _):
            return fits_then(Sort(larger(i, j)), old, c, prod_least(ctx, a, b, i, j, left, right, old, d1), fits)


def lam_least(ctx: List[Term], a: Term, b: Term, r: Term, least: Least[Cons(a, ctx), b, r], c: Term, d: Typed[ctx, Lam(a, b), c]) -> Fits[Prod(a, r), c]:
    match lam_parts(ctx, a, b, c, d):
        case LamPart(r1, _, _, _, _, db, fits):
            return fits_then(Prod(a, r), Prod(a, r1), c, follow(a, r, a, r1, same(erase(a)), least(r1)(db)), fits)


def app_least(
    ctx: List[Term], f: Term, m: Term, p: Term, a: Term, b: Term, r: Pars[p, Prod(a, b)], least: Least[ctx, f, p], c: Term, d: Typed[ctx, App(f, m), c],
) -> Fits[put_in(b, m), c]:
    match d:
        case OfApp(a1, b1, df, _, e):
            match prod_fits(a, b, a1, b1, alike_fits(Prod(a, b), p, Prod(a1, b1), alike_turn(alike_reduct(p, r)), least(Prod(a1, b1))(df))):
                case Both(_, fits):
                    return fits_then(put_in(b, m), put_in(b1, m), c, fits_subst(lambda x: first(m, x), b, b1, fits), is_type(put_in(b1, m), c, e))
        case Convert(old, _, d1, fits, _):
            return fits_then(put_in(b, m), old, c, app_least(ctx, f, m, p, a, b, r, least, old, d1), fits)


def as_function_type(ctx: List[Term], f: Term, p: Term, a: Term, b: Term, valid: Valid[ctx], d: Typed[ctx, f, p], r: Pars[p, Prod(a, b)]) -> Typed[ctx, f, Prod(a, b)]:
    match type_sort(ctx, f, p, valid, d):
        case Pair(n, dp):
            return Convert(p, n, d, Same(alike_reduct(p, r)), typed_pars(ctx, p, Sort(n), valid, dp, r))


def argument(
    ctx: List[Term], f: Term, m: Term, a: Term, b: Term, c: Term, valid: Valid[ctx], df: Typed[ctx, f, Prod(a, b)], dm: Typed[ctx, m, c], fits: Fits[c, a],
) -> Typed[ctx, m, a]:
    match type_sort(ctx, f, Prod(a, b), valid, df):
        case Pair(n, dp):
            match prod_parts(ctx, a, b, Sort(n), dp):
                case ProdPart(i, _, da, _):
                    return Convert(c, i, dm, fits, da)


def expose_sort(
    ctx: List[Term], valid: Valid[ctx], t: Term, p: Term, dp: Typed[ctx, t, p], n: Nat, fits: Fits[p, Sort(n)],
) -> Exists[Nat, lambda m: And[Pars[p, Sort(m)], Small[m, n]]]:
    match type_sort(ctx, t, p, valid, dp), below_sort(p, n, fits):
        case (Pair(i, d), Pair(m, Both(e, small))):
            return Pair(m, Both(reaches_sort(ctx, valid, p, i, d, m, e), small))


class ProductBelow[p: Term, a: Term, b: Term](Data):
    pass


@dataclass(frozen=True)
class Exposed[p: Term, a: Term, b: Term](ProductBelow[p, a, b]):
    domain: Term
    result: Term
    by: Pars[p, Prod(domain, result)]
    equal: Ext[domain, a]
    fits: Fits[result, b]


def expose_prod(
    ctx: List[Term], valid: Valid[ctx], t: Term, p: Term, dp: Typed[ctx, t, p], a: Term, b: Term, fits: Fits[p, Prod(a, b)],
) -> ProductBelow[p, a, b]:
    match type_sort(ctx, t, p, valid, dp), below_prod(p, a, b, fits):
        case (Pair(i, d), IsBelow(c, r, e, _, _)):
            match reaches_product(ctx, valid, p, i, d, c, r, e):
                case Pair(x, Pair(y, by)):
                    match prod_fits(x, y, a, b, alike_fits(Prod(x, y), p, Prod(a, b), alike_turn(alike_reduct(p, by)), fits)):
                        case Both(equal, result):
                            return Exposed(x, y, by, equal, result)


def least_type(ctx: List[Term], t: Term, c: Term, valid: Valid[ctx], d: Typed[ctx, t, c]) -> HasLeast[ctx, t]:
    """Every typed term has a type that fits all of its types."""
    match t, d:
        case (_, Convert(old, _, d1, _, _)):
            return least_type(ctx, t, old, valid, d1)
        case (Var(x), OfVar(at)):
            return IsLeast(c, OfVar(at), lambda k: lambda dk: var_type(ctx, x, c, at, k, dk))
        case (Sort(n), OfSort()):
            return IsLeast(Sort(suc(n)), OfSort(), lambda k: lambda dk: sort_type(ctx, n, k, dk))
        case (Prod(a, b), OfProd(i, j, da, db, _)):
            match least_type(ctx, a, Sort(i), valid, da), least_type(Cons(a, ctx), b, Sort(j), More(i, valid, da), db):
                case (IsLeast(p, dp, left), IsLeast(q, dq, right)):
                    match expose_sort(ctx, valid, a, p, dp, i, left(Sort(i))(da)), expose_sort(
                        Cons(a, ctx), More(i, valid, da), b, q, dq, j, right(Sort(j))(db)
                    ):
                        case (Pair(i1, Both(r, _)), Pair(j1, Both(s, _))):
                            return IsLeast(
                                Sort(larger(i1, j1)), OfProd(
                                    i1, j1, in_universe(ctx, a, p, i1, dp, r), in_universe(Cons(a, ctx), b, q, j1, dq, s), Refl()
                                ), lambda k: lambda dk: prod_least(
                                    ctx, a, b, i1, j1, lambda n: lambda dn: universe_least(ctx, a, p, i1, n, r, left, dn),
                                    lambda n: lambda dn: universe_least(Cons(a, ctx), b, q, j1, n, s, right, dn), k, dk
                                ),
                            )
        case (Lam(a, b), OfLam(r, i, _, da, _, db, _)):
            match least_type(Cons(a, ctx), b, r, More(i, valid, da), db):
                case IsLeast(q, dq, least):
                    match type_sort(Cons(a, ctx), b, q, More(i, valid, da), dq):
                        case Pair(j, ds):
                            return IsLeast(Prod(a, q), OfLam(q, i, j, da, ds, dq, Refl()), lambda k: lambda dk: lam_least(ctx, a, b, q, least, k, dk))
        case (App(f, m), OfApp(a, b, df, dm, _)):
            match least_type(ctx, f, Prod(a, b), valid, df):
                case IsLeast(p, dp, least):
                    match expose_prod(ctx, valid, f, p, dp, a, b, least(Prod(a, b))(df)):
                        case Exposed(a1, b1, r, domain, _):
                            return IsLeast(put_in(b1, m), OfApp(
                                a1, b1, as_function_type(ctx, f, p, a1, b1, valid, dp, r),
                                argument(ctx, f, m, a1, b1, a, valid, as_function_type(ctx, f, p, a1, b1, valid, dp, r), dm, Equivalent(turn(domain))),
                                Refl(),
                            ), lambda k: lambda dk: app_least(ctx, f, m, p, a1, b1, r, least, k, dk))
        case (Num(), OfNum()):
            return IsLeast(Sort(0), OfNum(), lambda k: lambda dk: num_type(ctx, k, dk))
        case (Zero(), OfZero()):
            return IsLeast(Num(), OfZero(), lambda k: lambda dk: zero_type(ctx, k, dk))
        case (Succ(n), OfSucc(dn)):
            return IsLeast(Num(), OfSucc(dn), lambda k: lambda dk: succ_type(ctx, n, k, dk))
        case (Rec(p, z, s, n), OfRec(level, _, dp, dz, ds, dn, Refl(), _)):
            return IsLeast(App(p, n), OfRec(level, p, dp, dz, ds, dn, Refl(), Refl()), lambda k: lambda dk: rec_type(ctx, p, z, s, n, k, dk))


# -- deciding with bounded work ----------------------------------------------


def settle(fuel: Nat, t: Term) -> Term:
    """``fuel`` times, contract every redex of the term."""
    match fuel:
        case 0:
            return t
        case _:
            return settle(fuel - 1, develop(t))


def settles(fuel: Nat, t: Term) -> Pars[t, settle(fuel, t)]:
    match fuel:
        case 0:
            return Stay()
        case _:
            return Go(triangle(t, par_same(t)), settles(fuel - 1, develop(t)))


def same_nat(n: Nat, m: Nat) -> Maybe[Eq[n, m]]:
    match n, m:
        case (0, 0):
            return Just(Refl())
        case (0, _):
            return Nothing()
        case (_, 0):
            return Nothing()
        case (_, _):
            match same_nat(n - 1, m - 1):
                case Just(e):
                    return Just(cong(suc, e))
                case Nothing():
                    return Nothing()


def same_term(t: Term, u: Term) -> Maybe[Eq[t, u]]:
    match t, u:
        case (Var(x), Var(y)):
            match same_nat(x, y):
                case Just(e):
                    return Just(cong(Var, e))
                case Nothing():
                    return Nothing()
        case (Sort(x), Sort(y)):
            match same_nat(x, y):
                case Just(e):
                    return Just(cong(Sort, e))
                case Nothing():
                    return Nothing()
        case (Prod(a, b), Prod(c, d)):
            match same_term(a, c), same_term(b, d):
                case (Just(p), Just(q)):
                    return Just(same_prod(p, q))
                case (_, _):
                    return Nothing()
        case (Lam(a, b), Lam(c, d)):
            match same_term(a, c), same_term(b, d):
                case (Just(p), Just(q)):
                    return Just(same_lam(p, q))
                case (_, _):
                    return Nothing()
        case (App(a, b), App(c, d)):
            match same_term(a, c), same_term(b, d):
                case (Just(p), Just(q)):
                    return Just(same_app(p, q))
                case (_, _):
                    return Nothing()
        case (Num(), Num()):
            return Just(Refl())
        case (Zero(), Zero()):
            return Just(Refl())
        case (Succ(a), Succ(b)):
            match same_term(a, b):
                case Just(e):
                    return Just(cong(Succ, e))
                case Nothing():
                    return Nothing()
        case (Rec(a, b, c, d), Rec(a1, b1, c1, d1)):
            match same_term(a, a1), same_term(b, b1), same_term(c, c1), same_term(d, d1):
                case (Just(p), Just(q), Just(r), Just(s)):
                    return Just(same_rec(p, q, r, s))
                case (_, _, _, _):
                    return Nothing()
        case (_, _):
            return Nothing()


def same_small_nat(n: Nat, m: Nat) -> Maybe[Small[n, m]]:
    return same_nat(larger(n, m), m)


def fits_equal(t: Term, u: Term, same: Maybe[Eq[t, u]]) -> Maybe[Fits[t, u]]:
    match same:
        case Just(e):
            return Just(Same(alike_equal(t, u, e)))
        case Nothing():
            return Nothing()


def find_short(t: Term, u: Term) -> Maybe[Fits[t, u]]:
    """Compare already shortened types, recursively checking result cumulativity."""
    match t, u:
        case (Sort(n), Sort(m)):
            match same_small_nat(n, m):
                case Just(small):
                    return Just(grow(n, m, small))
                case Nothing():
                    return Nothing()
        case (Prod(a, b), Prod(c, d)):
            match same_term(a, c), find_short(b, d):
                case (Just(e), Just(fits)):
                    return Just(follow(a, b, c, d, beta(a, c, alike_equal(a, c, e)), fits))
                case (_, _):
                    return Nothing()
        case (_, _):
            return fits_equal(t, u, same_term(t, u))


def unshorten(t: Term, u: Term, fits: Fits[short(t), short(u)]) -> Fits[t, u]:
    return ext_fits(t, short(t), u, shorter(t), fits_ext(short(t), short(u), u, fits, turn(shorter(u))))


def find_fits(t: Term, u: Term) -> Maybe[Fits[t, u]]:
    match find_short(short(t), short(u)):
        case Just(fits):
            return Just(unshorten(t, u, fits))
        case Nothing():
            return Nothing()


def settled_fits(t: Term, u: Term, k: Term, j: Term, left: Pars[t, k], right: Pars[u, j], found: Maybe[Fits[k, j]]) -> Maybe[Fits[t, u]]:
    match found:
        case Just(fits):
            return Just(alike_fits(t, k, u, alike_reduct(t, left), fits_alike(k, j, u, fits, alike_turn(alike_reduct(u, right)))))
        case Nothing():
            return Nothing()


type Found[ctx: List[Term], t: Term] = Exists[Term, lambda a: Typed[ctx, t, a]]
type Universe[ctx: List[Term], t: Term] = Exists[Nat, lambda n: Typed[ctx, t, Sort(n)]]


class Function[ctx: List[Term], t: Term](Data):
    pass


@dataclass(frozen=True)
class IsFunction[ctx: List[Term], t: Term](Function[ctx, t]):
    domain: Term
    codomain: Term
    typed: Typed[ctx, t, Prod(domain, codomain)]


def read_universe(ctx: List[Term], t: Term, c: Term, k: Term, r: Pars[c, k], d: Typed[ctx, t, c]) -> Maybe[Universe[ctx, t]]:
    match k:
        case Sort(n):
            return Just(Pair(n, in_universe(ctx, t, c, n, d, r)))
        case _:
            return Nothing()


def read_function(ctx: List[Term], t: Term, c: Term, k: Term, valid: Valid[ctx], r: Pars[c, k], d: Typed[ctx, t, c]) -> Maybe[Function[ctx, t]]:
    match k:
        case Prod(a, b):
            return Just(IsFunction(a, b, as_function_type(ctx, t, c, a, b, valid, d, r)))
        case _:
            return Nothing()


def as_universe(fuel: Nat, ctx: List[Term], t: Term, found: Maybe[Found[ctx, t]]) -> Maybe[Universe[ctx, t]]:
    match found:
        case Just(Pair(c, d)):
            return read_universe(ctx, t, c, settle(fuel, c), settles(fuel, c), d)
        case Nothing():
            return Nothing()


def as_function(fuel: Nat, ctx: List[Term], t: Term, valid: Valid[ctx], found: Maybe[Found[ctx, t]]) -> Maybe[Function[ctx, t]]:
    match found:
        case Just(Pair(c, d)):
            return read_function(ctx, t, c, settle(fuel, c), valid, settles(fuel, c), d)
        case Nothing():
            return Nothing()


def lookup(ctx: List[Term], x: Nat) -> Maybe[Exists[Term, lambda a: At[ctx, x, a]]]:
    match ctx, x:
        case (Nil(), _):
            return Nothing()
        case (Cons(b, _), 0):
            return Just(Pair(shift(b), Here(Refl())))
        case (Cons(_, rest), _):
            match lookup(rest, x - 1):
                case Just(Pair(b, at)):
                    return Just(Pair(shift(b), There(b, at, Refl())))
                case Nothing():
                    return Nothing()


def apply_to(fuel: Nat, ctx: List[Term], f: Term, m: Term, valid: Valid[ctx], fn: Maybe[Function[ctx, f]], arg: Maybe[Found[ctx, m]]) -> Maybe[Found[ctx, App(f, m)]]:
    match fn, arg:
        case (Just(IsFunction(a, b, df)), Just(Pair(c, dm))):
            match settled_fits(c, a, settle(fuel, c), settle(fuel, a), settles(fuel, c), settles(fuel, a), find_fits(settle(fuel, c), settle(fuel, a))):
                case Just(fits):
                    return Just(Pair(put_in(b, m), OfApp(a, b, df, argument(ctx, f, m, a, b, c, valid, df, dm, fits), Refl())))
                case Nothing():
                    return Nothing()
        case (_, _):
            return Nothing()


def close_lam(ctx: List[Term], a: Term, b: Term, i: Nat, valid: Valid[ctx], da: Typed[ctx, a, Sort(i)], body: Maybe[Found[Cons(a, ctx), b]]) -> Maybe[Found[ctx, Lam(a, b)]]:
    match body:
        case Just(Pair(c, db)):
            match type_sort(Cons(a, ctx), b, c, More(i, valid, da), db):
                case Pair(j, dc):
                    return Just(Pair(Prod(a, c), OfLam(c, i, j, da, dc, db, Refl())))
        case Nothing():
            return Nothing()


def close_prod(ctx: List[Term], a: Term, b: Term, i: Nat, da: Typed[ctx, a, Sort(i)], body: Maybe[Universe[Cons(a, ctx), b]]) -> Maybe[Found[ctx, Prod(a, b)]]:
    match body:
        case Just(Pair(j, db)):
            return Just(Pair(Sort(larger(i, j)), OfProd(i, j, da, db, Refl())))
        case Nothing():
            return Nothing()


def read_number(ctx: List[Term], t: Term, c: Term, k: Term, r: Pars[c, k], d: Typed[ctx, t, c]) -> Maybe[Typed[ctx, t, Num()]]:
    match k:
        case Num():
            return Just(Convert(c, 0, d, Same(alike_reduct(c, r)), OfNum()))
        case _:
            return Nothing()


def close_succ(fuel: Nat, ctx: List[Term], n: Term, found: Maybe[Found[ctx, n]]) -> Maybe[Found[ctx, Succ(n)]]:
    match found:
        case Just(Pair(c, d)):
            match read_number(ctx, n, c, settle(fuel, c), settles(fuel, c), d):
                case Just(dn):
                    return Just(Pair(Num(), OfSucc(dn)))
                case Nothing():
                    return Nothing()
        case Nothing():
            return Nothing()


type Motive[ctx: List[Term], p: Term] = Exists[Nat, lambda level: Typed[ctx, p, Prod(Num(), Sort(level))]]


def read_motive(ctx: List[Term], p: Term, c: Term, k: Term, valid: Valid[ctx], r: Pars[c, k], d: Typed[ctx, p, c]) -> Maybe[Motive[ctx, p]]:
    match k:
        case Prod(Num(), Sort(level)):
            return Just(Pair(level, as_function_type(ctx, p, c, Num(), Sort(level), valid, d, r)))
        case _:
            return Nothing()


def as_motive(fuel: Nat, ctx: List[Term], p: Term, valid: Valid[ctx], found: Maybe[Found[ctx, p]]) -> Maybe[Motive[ctx, p]]:
    match found:
        case Just(Pair(c, d)):
            return read_motive(ctx, p, c, settle(fuel, c), valid, settles(fuel, c), d)
        case Nothing():
            return Nothing()


def has_type(fuel: Nat, ctx: List[Term], t: Term, a: Term, n: Nat, da: Typed[ctx, a, Sort(n)], found: Maybe[Found[ctx, t]]) -> Maybe[Typed[ctx, t, a]]:
    """Whether the type that was found for a term fits the one that is asked for."""
    match found:
        case Just(Pair(c, d)):
            match settled_fits(c, a, settle(fuel, c), settle(fuel, a), settles(fuel, c), settles(fuel, a), find_fits(settle(fuel, c), settle(fuel, a))):
                case Just(fits):
                    return Just(Convert(c, n, d, fits, da))
                case Nothing():
                    return Nothing()
        case Nothing():
            return Nothing()


def close_rec(
    ctx: List[Term], p: Term, z: Term, s: Term, n: Term, level: Nat, dp: Typed[ctx, p, Prod(Num(), Sort(level))],
    zero: Maybe[Typed[ctx, z, App(p, Zero())]], step: Maybe[Typed[ctx, s, step_type(p)]], number: Maybe[Typed[ctx, n, Num()]],
) -> Maybe[Found[ctx, Rec(p, z, s, n)]]:
    match zero, step, number:
        case (Just(dz), Just(ds), Just(dn)):
            return Just(Pair(App(p, n), OfRec(level, p, dp, dz, ds, dn, Refl(), Refl())))
        case (_, _, _):
            return Nothing()


def infer(fuel: Nat, ctx: List[Term], t: Term, valid: Valid[ctx]) -> Maybe[Found[ctx, t]]:
    """A type of ``t`` with its derivation, if ``fuel`` rounds of reduction show one."""
    match t:
        case Var(x):
            match lookup(ctx, x):
                case Just(Pair(a, at)):
                    return Just(Pair(a, OfVar(at)))
                case Nothing():
                    return Nothing()
        case Sort(n):
            return Just(Pair(Sort(suc(n)), OfSort()))
        case Prod(a, b):
            match as_universe(fuel, ctx, a, infer(fuel, ctx, a, valid)):
                case Just(Pair(i, da)):
                    return close_prod(ctx, a, b, i, da, as_universe(fuel, Cons(a, ctx), b, infer(fuel, Cons(a, ctx), b, More(i, valid, da))))
                case Nothing():
                    return Nothing()
        case Lam(a, b):
            match as_universe(fuel, ctx, a, infer(fuel, ctx, a, valid)):
                case Just(Pair(i, da)):
                    return close_lam(ctx, a, b, i, valid, da, infer(fuel, Cons(a, ctx), b, More(i, valid, da)))
                case Nothing():
                    return Nothing()
        case App(f, a):
            return apply_to(fuel, ctx, f, a, valid, as_function(fuel, ctx, f, valid, infer(fuel, ctx, f, valid)), infer(fuel, ctx, a, valid))
        case Num():
            return Just(Pair(Sort(0), OfNum()))
        case Zero():
            return Just(Pair(Num(), OfZero()))
        case Succ(n):
            return close_succ(fuel, ctx, n, infer(fuel, ctx, n, valid))
        case Rec(p, z, s, n):
            match as_motive(fuel, ctx, p, valid, infer(fuel, ctx, p, valid)):
                case Just(Pair(level, dp)):
                    return close_rec(
                        ctx, p, z, s, n, level, dp,
                        has_type(fuel, ctx, z, App(p, Zero()), level, motive_at(ctx, p, Zero(), level, dp, OfZero()), infer(fuel, ctx, z, valid)),
                        has_type(fuel, ctx, s, step_type(p), level, step_typed(ctx, p, level, dp), infer(fuel, ctx, s, valid)),
                        has_type(fuel, ctx, n, Num(), 0, OfNum(), infer(fuel, ctx, n, valid)),
                    )
                case Nothing():
                    return Nothing()
