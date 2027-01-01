"""No finished term proves falsity.

Falsity is ``(A : Sort(0)) -> A``: a proof of everything. A closed term without
a redex never has this type. A proof of falsity in the core would therefore
have to be a term whose reduction never ends. That such terms do not exist is
not proved here.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Both, Cons, Empty, Eq, List, Nil, Refl
from pcc.proof.rules_check import is_type, num_type, sort_type, succ_type, var_type, zero_type
from pcc.proof.rules_fits import (
    Fits, Follow, Grow, Same, above_num, alike_fits, fits_then, larger, num_fits_no_prod, prod_fits, sort_fits_no_prod,
)
from pcc.proof.rules_reduction import (
    Alike, Go, Meet, Pars, Parts, ParVar, Stay, alike_rename, alike_turn, num_stays, prod_stays, sort_stays,
)
from pcc.proof.rules_terms import App, Lam, Num, Prod, Sort, Succ, Term, Var, Zero, shift
from pcc.proof.rules_typing import At, Convert, Here, LamPart, OfApp, OfProd, OfVar, There, Typed, lam_parts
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
        case Num():
            return True
        case Zero():
            return True
        case Succ(n):
            return finished(n)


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


def prod_no_var(a: Term, b: Term, x: Nat, e: Eq[Prod(a, b), Var(x)]) -> Empty:
    return impossible(e)


def prod_is_no_var(a: Term, b: Term, x: Nat, e: Alike[Prod(a, b), Var(x)]) -> Empty:
    match e:
        case Meet(k, left, right):
            match var_stays(x, right):
                case Refl():
                    return no_var_parts(a, b, x, prod_stays(a, b, left))


def sort_fits_no_var(n: Nat, x: Nat, e: Fits[Sort(n), Var(x)]) -> Empty:
    match e:
        case Same(alike):
            return sort_is_no_var(n, x, alike)
        case Grow(_, m, _, right, _):
            return sort_no_var(m, x, var_stays(x, right))
        case Follow(_, _, p, q, _, right, _, _):
            return prod_no_var(p, q, x, var_stays(x, right))


def prod_fits_no_var(a: Term, b: Term, x: Nat, e: Fits[Prod(a, b), Var(x)]) -> Empty:
    match e:
        case Same(alike):
            return prod_is_no_var(a, b, x, alike)
        case Grow(_, m, _, right, _):
            return sort_no_var(m, x, var_stays(x, right))
        case Follow(_, _, p, q, _, right, _, _):
            return prod_no_var(p, q, x, var_stays(x, right))


def num_no_var(x: Nat, e: Eq[Num(), Var(x)]) -> Empty:
    return impossible(e)


def num_is_no_var(x: Nat, e: Alike[Num(), Var(x)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match num_stays(left):
                case Refl():
                    return num_no_var(x, var_stays(x, right))


def num_fits_no_var(x: Nat, e: Fits[Num(), Var(x)]) -> Empty:
    return num_no_var(x, var_stays(x, above_num(Var(x), e)))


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


class SomeSort[c: Term](Data):
    pass


@dataclass(frozen=True)
class IsSort[c: Term](SomeSort[c]):
    n: Nat
    fits: Fits[Sort(n), c]


def prod_type(ctx: List[Term], a: Term, b: Term, c: Term, d: Typed[ctx, Prod(a, b), c]) -> SomeSort[c]:
    match d:
        case OfProd(i, j, _, _, e):
            return IsSort(larger(i, j), is_type(Sort(larger(i, j)), c, e))
        case Convert(old, _, d1, fits, _):
            match prod_type(ctx, a, b, old, d1):
                case IsSort(n, one):
                    return IsSort(n, fits_then(Sort(n), old, c, one, fits))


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
            return sort_fits_no_prod(suc(n), a, b, sort_type(Nil(), n, Prod(a, b), d))
        case Prod(x, y):
            match prod_type(Nil(), x, y, Prod(a, b), d):
                case IsSort(n, fits):
                    return sort_fits_no_prod(n, a, b, fits)
        case Lam(_, _):
            return impossible(plain)
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Nil(), f, m, Prod(a, b), d):
                case AppPart(p, q, df):
                    return none_applied(f, p, q, df, one_of(finished(f), finished(m), done), Refl())
        case Num():
            return sort_fits_no_prod(0, a, b, num_type(Nil(), Prod(a, b), d))
        case Zero():
            return num_fits_no_prod(a, b, zero_type(Nil(), Prod(a, b), d))
        case Succ(n):
            return num_fits_no_prod(a, b, succ_type(Nil(), n, Prod(a, b), d))


# -- with one type as the only variable, neither ------------------------------


def the_variable(k: Term, small: Alike[k, Sort(0)], x: Nat, c: Term, d: Typed[Cons(k, Nil()), Var(x), c]) -> Fits[Sort(0), c]:
    match x, var_place(Cons(k, Nil()), x, c, d):
        case (0, IsAt(_, _)):
            return alike_fits(Sort(0), shift(k), c, alike_turn(alike_rename(suc, k, Sort(0), small)), var_type(Cons(k, Nil()), 0, shift(k), Here(Refl()), c, d))
        case (_, IsAt(_, There(_, at, _))):
            return impossible(at)


def one_applied(
    k: Term, small: Alike[k, Sort(0)], t: Term, a: Term, b: Term, d: Typed[Cons(k, Nil()), t, Prod(a, b)], done: Eq[finished(t), True],
    plain: Eq[is_lam(t), False],
) -> Empty:
    match t:
        case Var(x):
            return sort_fits_no_prod(0, a, b, the_variable(k, small, x, Prod(a, b), d))
        case Sort(n):
            return sort_fits_no_prod(suc(n), a, b, sort_type(Cons(k, Nil()), n, Prod(a, b), d))
        case Prod(x, y):
            match prod_type(Cons(k, Nil()), x, y, Prod(a, b), d):
                case IsSort(n, fits):
                    return sort_fits_no_prod(n, a, b, fits)
        case Lam(_, _):
            return impossible(plain)
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Cons(k, Nil()), f, m, Prod(a, b), d):
                case AppPart(p, q, df):
                    return one_applied(k, small, f, p, q, df, one_of(finished(f), finished(m), done), Refl())
        case Num():
            return sort_fits_no_prod(0, a, b, num_type(Cons(k, Nil()), Prod(a, b), d))
        case Zero():
            return num_fits_no_prod(a, b, zero_type(Cons(k, Nil()), Prod(a, b), d))
        case Succ(n):
            return num_fits_no_prod(a, b, succ_type(Cons(k, Nil()), n, Prod(a, b), d))


def none_of_it(
    k: Term, small: Alike[k, Sort(0)], t: Term, c: Term, is_: Fits[c, Var(0)], d: Typed[Cons(k, Nil()), t, c], done: Eq[finished(t), True],
) -> Empty:
    """Nothing finished is a member of an unknown type."""
    match t:
        case Var(x):
            return sort_fits_no_var(0, 0, fits_then(Sort(0), c, Var(0), the_variable(k, small, x, c, d), is_))
        case Sort(n):
            return sort_fits_no_var(suc(n), 0, fits_then(Sort(suc(n)), c, Var(0), sort_type(Cons(k, Nil()), n, c, d), is_))
        case Prod(x, y):
            match prod_type(Cons(k, Nil()), x, y, c, d):
                case IsSort(n, fits):
                    return sort_fits_no_var(n, 0, fits_then(Sort(n), c, Var(0), fits, is_))
        case Lam(x, y):
            match lam_parts(Cons(k, Nil()), x, y, c, d):
                case LamPart(r, _, _, _, _, _, fits):
                    return prod_fits_no_var(x, r, 0, fits_then(Prod(x, r), c, Var(0), fits, is_))
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Cons(k, Nil()), f, m, c, d):
                case AppPart(p, q, df):
                    return one_applied(k, small, f, p, q, df, one_of(finished(f), finished(m), done), Refl())
        case Num():
            return sort_fits_no_var(0, 0, fits_then(Sort(0), c, Var(0), num_type(Cons(k, Nil()), c, d), is_))
        case Zero():
            return num_fits_no_var(0, fits_then(Num(), c, Var(0), zero_type(Cons(k, Nil()), c, d), is_))
        case Succ(n):
            return num_fits_no_var(0, fits_then(Num(), c, Var(0), succ_type(Cons(k, Nil()), n, c, d), is_))


def no_finished_proof(t: Term, d: Typed[Nil(), t, Prod(Sort(0), Var(0))], done: Eq[finished(t), True]) -> Empty:
    match t:
        case Var(x):
            return nothing_there(x, var_place(Nil(), x, Prod(Sort(0), Var(0)), d))
        case Sort(n):
            return sort_fits_no_prod(suc(n), Sort(0), Var(0), sort_type(Nil(), n, Prod(Sort(0), Var(0)), d))
        case Prod(x, y):
            match prod_type(Nil(), x, y, Prod(Sort(0), Var(0)), d):
                case IsSort(n, fits):
                    return sort_fits_no_prod(n, Sort(0), Var(0), fits)
        case Lam(k, b):
            match lam_parts(Nil(), k, b, Prod(Sort(0), Var(0)), d):
                case LamPart(r, _, _, _, _, db, fits):
                    match prod_fits(k, r, Sort(0), Var(0), fits):
                        case Both(small, is_):
                            return none_of_it(k, small, b, r, is_, db, other_of(finished(k), finished(b), done))
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Nil(), f, m, Prod(Sort(0), Var(0)), d):
                case AppPart(p, q, df):
                    return none_applied(f, p, q, df, one_of(finished(f), finished(m), done), Refl())
        case Num():
            return sort_fits_no_prod(0, Sort(0), Var(0), num_type(Nil(), Prod(Sort(0), Var(0)), d))
        case Zero():
            return num_fits_no_prod(Sort(0), Var(0), zero_type(Nil(), Prod(Sort(0), Var(0)), d))
        case Succ(n):
            return num_fits_no_prod(Sort(0), Var(0), succ_type(Nil(), n, Prod(Sort(0), Var(0)), d))
