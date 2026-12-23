"""No finished term proves falsity.

Falsity is ``(A : Sort(0)) -> A``: a proof of everything. A closed term without
a redex never has this type. A proof of falsity in the core would therefore
have to be a term whose reduction never ends. That such terms do not exist is
not proved here.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Both, Cons, Empty, Eq, List, Nil, Refl
from pcc.proof.rules_check import only_type
from pcc.proof.rules_reduction import (
    Alike, Go, Meet, Pars, Parts, ParVar, Stay, alike_rename, alike_then, alike_turn, prod_alike, prod_stays, sort_is_no_prod,
    sort_stays,
)
from pcc.proof.rules_terms import App, Lam, Prod, Sort, Term, Var, shift
from pcc.proof.rules_typing import (
    At, Convert, Here, LamPart, OfApp, OfProd, OfSort, OfVar, ProdPart, There, Typed, larger, lam_parts, prod_parts,
)
from pcc.proof.runtime import Bool, Data, Nat, impossible, suc


def finished(t: Term) -> Bool:
    """``t`` contains no redex."""
    match t:
        case Var(_):
            return True
        case Sort(_):
            return True
        case Prod(a, b):
            return finished(b) if finished(a) else False
        case Lam(a, b):
            return finished(b) if finished(a) else False
        case App(Lam(_, _), _):
            return False
        case App(f, a):
            return finished(a) if finished(f) else False


def is_lam(t: Term) -> Bool:
    match t:
        case Lam(_, _):
            return True
        case _:
            return False


def one_of(a: Bool, b: Bool, e: Eq[b if a else False, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(e)


def other_of(a: Bool, b: Bool, e: Eq[b if a else False, True]) -> Eq[b, True]:
    match a:
        case True:
            return e
        case False:
            return impossible(e)


# -- what each shape of term can have as its type ----------------------------


def var_stays[u: Term](x: Nat, r: Pars[Var(x), u]) -> Eq[u, Var(x)]:
    match r:
        case Stay():
            return Refl()
        case Go(ParVar(), tail):
            return var_stays(x, tail)


def sort_no_var(n: Nat, x: Nat, e: Eq[Sort(n), Var(x)]) -> Empty:
    return impossible(e)


def sort_is_no_var(n: Nat, x: Nat, e: Alike[Sort(n), Var(x)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match sort_stays(n, left):
                case Refl():
                    return sort_no_var(n, x, var_stays(x, right))


def no_var_parts(a: Term, b: Term, x: Nat, parts: Parts[a, b, Var(x)]) -> Empty:
    return impossible(parts)


def prod_is_no_var(a: Term, b: Term, x: Nat, e: Alike[Prod(a, b), Var(x)]) -> Empty:
    match e:
        case Meet(k, left, right):
            match var_stays(x, right):
                case Refl():
                    return no_var_parts(a, b, x, prod_stays(a, b, left))


class AppParts[ctx: List[Term], f: Term, m: Term](Data):
    pass


@dataclass(frozen=True)
class AppPart[ctx: List[Term], f: Term, m: Term](AppParts[ctx, f, m]):
    domain: Term
    codomain: Term
    fn: Typed[ctx, f, Prod(domain, codomain)]


def app_parts(ctx: List[Term], f: Term, m: Term, c: Term, d: Typed[ctx, App(f, m), c]) -> AppParts[ctx, f, m]:
    match d:
        case OfApp(a, b, df, _, _):
            return AppPart(a, b, df)
        case Convert(old, _, d1, _, _):
            return app_parts(ctx, f, m, old, d1)


class Place[ctx: List[Term], x: Nat](Data):
    pass


@dataclass(frozen=True)
class IsAt[ctx: List[Term], x: Nat](Place[ctx, x]):
    type_: Term
    at: At[ctx, x, type_]


def var_place(ctx: List[Term], x: Nat, c: Term, d: Typed[ctx, Var(x), c]) -> Place[ctx, x]:
    match d:
        case OfVar(at):
            return IsAt(c, at)
        case Convert(old, _, d1, _, _):
            return var_place(ctx, x, old, d1)


def sort_type(ctx: List[Term], n: Nat, c: Term, d: Typed[ctx, Sort(n), c]) -> Alike[Sort(suc(n)), c]:
    return only_type(ctx, Sort(n), Sort(suc(n)), c, OfSort(), d)


class SomeSort[c: Term](Data):
    pass


@dataclass(frozen=True)
class IsSort[c: Term](SomeSort[c]):
    n: Nat
    alike: Alike[Sort(n), c]


def prod_type(ctx: List[Term], a: Term, b: Term, c: Term, d: Typed[ctx, Prod(a, b), c]) -> SomeSort[c]:
    match prod_parts(ctx, a, b, c, d):
        case ProdPart(i, j, da, db):
            return IsSort(larger(i, j), only_type(ctx, Prod(a, b), Sort(larger(i, j)), c, OfProd(i, j, da, db, Refl()), d))


# -- with no variable, nothing finished but a function is applied ------------


def nothing_there(x: Nat, p: Place[Nil(), x]) -> Empty:
    match p:
        case IsAt(_, at):
            return impossible(at)


def none_applied(t: Term, a: Term, b: Term, d: Typed[Nil(), t, Prod(a, b)], done: Eq[finished(t), True], plain: Eq[is_lam(t), False]) -> Empty:
    match t:
        case Var(x):
            return nothing_there(x, var_place(Nil(), x, Prod(a, b), d))
        case Sort(n):
            return sort_is_no_prod(suc(n), a, b, sort_type(Nil(), n, Prod(a, b), d))
        case Prod(x, y):
            match prod_type(Nil(), x, y, Prod(a, b), d):
                case IsSort(n, alike):
                    return sort_is_no_prod(n, a, b, alike)
        case Lam(_, _):
            return impossible(plain)
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Nil(), f, m, Prod(a, b), d):
                case AppPart(p, q, df):
                    return none_applied(f, p, q, df, one_of(finished(f), finished(m), done), Refl())


# -- with one type as the only variable, neither ------------------------------


def the_variable(k: Term, small: Alike[k, Sort(0)], x: Nat, c: Term, d: Typed[Cons(k, Nil()), Var(x), c]) -> Alike[Sort(0), c]:
    match x, var_place(Cons(k, Nil()), x, c, d):
        case (0, IsAt(_, _)):
            return alike_then(
                shift(k), alike_turn(alike_rename(suc, k, Sort(0), small)), only_type(Cons(k, Nil()), Var(0), shift(k), c, OfVar(Here(Refl())), d)
            )
        case (_, IsAt(_, There(_, at, _))):
            return impossible(at)


def one_applied(
    k: Term, small: Alike[k, Sort(0)], t: Term, a: Term, b: Term, d: Typed[Cons(k, Nil()), t, Prod(a, b)], done: Eq[finished(t), True],
    plain: Eq[is_lam(t), False],
) -> Empty:
    match t:
        case Var(x):
            return sort_is_no_prod(0, a, b, the_variable(k, small, x, Prod(a, b), d))
        case Sort(n):
            return sort_is_no_prod(suc(n), a, b, sort_type(Cons(k, Nil()), n, Prod(a, b), d))
        case Prod(x, y):
            match prod_type(Cons(k, Nil()), x, y, Prod(a, b), d):
                case IsSort(n, alike):
                    return sort_is_no_prod(n, a, b, alike)
        case Lam(_, _):
            return impossible(plain)
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Cons(k, Nil()), f, m, Prod(a, b), d):
                case AppPart(p, q, df):
                    return one_applied(k, small, f, p, q, df, one_of(finished(f), finished(m), done), Refl())


def none_of_it(
    k: Term, small: Alike[k, Sort(0)], t: Term, c: Term, is_: Alike[c, Var(0)], d: Typed[Cons(k, Nil()), t, c], done: Eq[finished(t), True],
) -> Empty:
    """Nothing finished is a member of an unknown type."""
    match t:
        case Var(x):
            return sort_is_no_var(0, 0, alike_then(c, the_variable(k, small, x, c, d), is_))
        case Sort(n):
            return sort_is_no_var(suc(n), 0, alike_then(c, sort_type(Cons(k, Nil()), n, c, d), is_))
        case Prod(x, y):
            match prod_type(Cons(k, Nil()), x, y, c, d):
                case IsSort(n, alike):
                    return sort_is_no_var(n, 0, alike_then(c, alike, is_))
        case Lam(x, y):
            match lam_parts(Cons(k, Nil()), x, y, c, d):
                case LamPart(r, _, _, _, _, _, alike):
                    return prod_is_no_var(x, r, 0, alike_then(c, alike, is_))
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Cons(k, Nil()), f, m, c, d):
                case AppPart(p, q, df):
                    return one_applied(k, small, f, p, q, df, one_of(finished(f), finished(m), done), Refl())


def no_finished_proof(t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))], done: Eq[finished(t), True]) -> Empty:
    match t:
        case Var(x):
            return nothing_there(x, var_place(Nil(), x, Prod(Sort(0), Var(0)), d))
        case Sort(n):
            return sort_is_no_prod(suc(n), Sort(0), Var(0), sort_type(Nil(), n, Prod(Sort(0), Var(0)), d))
        case Prod(x, y):
            match prod_type(Nil(), x, y, Prod(Sort(0), Var(0)), d):
                case IsSort(n, alike):
                    return sort_is_no_prod(n, Sort(0), Var(0), alike)
        case Lam(k, b):
            match lam_parts(Nil(), k, b, Prod(Sort(0), Var(0)), d):
                case LamPart(r, _, _, _, _, db, alike):
                    match prod_alike(k, r, Sort(0), Var(0), alike):
                        case Both(small, is_):
                            return none_of_it(k, small, b, r, is_, db, other_of(finished(k), finished(b), done))
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Nil(), f, m, Prod(Sort(0), Var(0)), d):
                case AppPart(p, q, df):
                    return none_applied(f, p, q, df, one_of(finished(f), finished(m), done), Refl())
