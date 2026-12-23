"""A checker for the core rules that returns the derivation it found.

``infer`` answers with a type and the proof that the term has it, so an answer
cannot be wrong. ``only_type`` says that a term has one type up to reduction,
so the answer does not depend on how it was found. The search is bounded by
``fuel``; ``Nothing`` says that no type was found within it.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Both, Cons, Eq, Exists, Just, List, Maybe, Nil, Nothing, Pair, Refl, cong
from pcc.proof.rules_reduction import (
    Alike, Go, Meet, Par, ParProd, Pars, Stay, alike_equal, alike_reduct, alike_same, alike_subst, alike_then, alike_turn, develop, par_same,
    pars_then, prod_alike, sort_alike, target, triangle,
)
from pcc.proof.rules_terms import App, Lam, Prod, Sort, Term, Var, first, put_in, same_app, same_lam, same_prod, shift
from pcc.proof.rules_typing import (
    At, Convert, Here, More, OfApp, OfLam, OfProd, OfSort, OfVar, ProdPart, There, Typed, Valid, larger, prod_parts, type_sort, typed_pars,
)
from pcc.proof.runtime import Data, Nat, suc


# -- a term has one type -----------------------------------------------------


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


def prod_pars[b1: Term](a: Term, b: Term, r: Pars[b, b1]) -> Pars[Prod(a, b), Prod(a, b1)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            match target(b, head):
                case Pair(k, Refl()):
                    return Go(ParProd(par_same(a), head), prod_pars(a, k, tail))


def alike_prod(a: Term, b: Term, c: Term, e: Alike[b, c]) -> Alike[Prod(a, b), Prod(a, c)]:
    match e:
        case Meet(k, left, right):
            return Meet(Prod(a, k), prod_pars(a, b, left), prod_pars(a, c, right))


def between(a: Term, b: Term, c: Term, d: Term, one: Eq[a, c], two: Eq[b, d], e: Alike[c, d]) -> Alike[a, b]:
    match one, two:
        case (Refl(), Refl()):
            return e


def same_universe(i: Nat, j: Nat, i1: Nat, j1: Nat, one: Eq[Sort(i), Sort(i1)], two: Eq[Sort(j), Sort(j1)]) -> Alike[Sort(larger(i, j)), Sort(larger(i1, j1))]:
    match one, two:
        case (Refl(), Refl()):
            return alike_same(Sort(larger(i, j)))


def only_type(ctx: List[Term], t: Term, a: Term, b: Term, one: Typed[ctx, t, a], two: Typed[ctx, t, b]) -> Alike[a, b]:
    match t, one, two:
        case (_, Convert(old, _, d, alike, _), _):
            return alike_then(old, alike_turn(alike), only_type(ctx, t, old, b, d, two))
        case (_, _, Convert(old, _, d, alike, _)):
            return alike_then(old, only_type(ctx, t, a, old, one, d), alike)
        case (Var(x), OfVar(at1), OfVar(at2)):
            return alike_equal(a, b, one_place(ctx, x, a, b, at1, at2))
        case (Sort(n), OfSort(), OfSort()):
            return alike_same(Sort(suc(n)))
        case (Prod(x, y), OfProd(i, j, dx, dy, e1), OfProd(i1, j1, dx1, dy1, e2)):
            return between(a, b, Sort(larger(i, j)), Sort(larger(i1, j1)), e1, e2, same_universe(
                i, j, i1, j1, sort_alike(i, i1, only_type(ctx, x, Sort(i), Sort(i1), dx, dx1)),
                sort_alike(j, j1, only_type(Cons(x, ctx), y, Sort(j), Sort(j1), dy, dy1)),
            ))
        case (Lam(x, y), OfLam(r, _, _, _, _, dy, e1), OfLam(r1, _, _, _, _, dy1, e2)):
            return between(a, b, Prod(x, r), Prod(x, r1), e1, e2, alike_prod(x, r, r1, only_type(Cons(x, ctx), y, r, r1, dy, dy1)))
        case (App(f, m), OfApp(p, q, df, _, e1), OfApp(p1, q1, df1, _, e2)):
            match prod_alike(p, q, p1, q1, only_type(ctx, f, Prod(p, q), Prod(p1, q1), df, df1)):
                case Both(_, same):
                    return between(a, b, put_in(q, m), put_in(q1, m), e1, e2, alike_subst(lambda x: first(m, x), q, q1, same))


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
        case (_, _):
            return Nothing()


def meet_at(t: Term, u: Term, k: Term, j: Term, left: Pars[t, k], right: Pars[u, j], e: Eq[k, j]) -> Alike[t, u]:
    match e:
        case Refl():
            return Meet(k, left, right)


def find_alike(fuel: Nat, t: Term, u: Term) -> Maybe[Alike[t, u]]:
    match same_term(settle(fuel, t), settle(fuel, u)):
        case Just(e):
            return Just(meet_at(t, u, settle(fuel, t), settle(fuel, u), settles(fuel, t), settles(fuel, u), e))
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
            return Just(Pair(n, Convert(c, suc(n), d, alike_reduct(c, r), OfSort())))
        case _:
            return Nothing()


def read_function(ctx: List[Term], t: Term, c: Term, k: Term, valid: Valid[ctx], r: Pars[c, k], d: Typed[ctx, t, c]) -> Maybe[Function[ctx, t]]:
    match k:
        case Prod(a, b):
            match type_sort(ctx, t, c, valid, d):
                case Pair(n, dc):
                    return Just(IsFunction(a, b, Convert(c, n, d, alike_reduct(c, r), typed_pars(ctx, c, Sort(n), valid, dc, r))))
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


def argument(
    ctx: List[Term], f: Term, m: Term, a: Term, b: Term, c: Term, valid: Valid[ctx], df: Typed[ctx, f, Prod(a, b)], dm: Typed[ctx, m, c], alike: Alike[c, a],
) -> Typed[ctx, m, a]:
    match type_sort(ctx, f, Prod(a, b), valid, df):
        case Pair(n, dp):
            match prod_parts(ctx, a, b, Sort(n), dp):
                case ProdPart(i, _, da, _):
                    return Convert(c, i, dm, alike, da)


def apply_to(fuel: Nat, ctx: List[Term], f: Term, m: Term, valid: Valid[ctx], fn: Maybe[Function[ctx, f]], arg: Maybe[Found[ctx, m]]) -> Maybe[Found[ctx, App(f, m)]]:
    match fn, arg:
        case (Just(IsFunction(a, b, df)), Just(Pair(c, dm))):
            match find_alike(fuel, c, a):
                case Just(alike):
                    return Just(Pair(put_in(b, m), OfApp(a, b, df, argument(ctx, f, m, a, b, c, valid, df, dm, alike), Refl())))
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
