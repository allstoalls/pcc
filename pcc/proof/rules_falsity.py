"""No finished term proves falsity.

Falsity is ``(A : Sort(0)) -> A``: a proof of everything. A closed term without
a redex never has this type. A proof of falsity in the core would therefore
have to be a term whose reduction never ends. That such terms do not exist is
not proved here.

A term without a redex is stuck when it is a variable, an application or a
recursion: it waits for a function or a number that is not there. A closed term
is never stuck, and with one type as the only variable the stuck terms are that
variable alone.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, Tt, absurd
from pcc.proof.rules_check import is_type, num_type, sort_type, succ_type, var_type, zero_type
from pcc.proof.rules_erasure import Ext, blocked_num, blocked_prod, blocked_sort, ext_rename
from pcc.proof.rules_extensional import turn
from pcc.proof.rules_fits import (
    Equivalent, Fits, Follow, Grow, Same, above_num, ext_fits, fits_then, larger, num_fits_no_prod, prod_fits, prod_fits_no_num, sort_fits_no_num,
    sort_fits_no_prod,
)
from pcc.proof.rules_reduction import (
    Alike, Go, Meet, Pars, Parts, ParVar, Stay, num_stays, prod_stays, sort_stays,
)
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, shift
from pcc.proof.rules_typing import At, Convert, Here, LamPart, OfApp, OfProd, OfVar, RecPart, There, Typed, lam_parts, rec_parts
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
        case Rec(_, _, _, Zero()):
            return False
        case Rec(_, _, _, Succ(_)):
            return False
        case Rec(p, z, s, n):
            return finished(n) if (finished(s) if (finished(z) if finished(p) else False) else False) else False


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
        case Equivalent(equal):
            return blocked_sort(Var(x), n, Tt(), turn(equal))
        case Grow(_, m, _, right, _):
            return blocked_sort(Var(x), m, Tt(), right)
        case Follow(_, _, p, q, _, right, _, _):
            return blocked_prod(Var(x), p, q, Tt(), right)


def prod_fits_no_var(a: Term, b: Term, x: Nat, e: Fits[Prod(a, b), Var(x)]) -> Empty:
    match e:
        case Same(alike):
            return prod_is_no_var(a, b, x, alike)
        case Equivalent(equal):
            return blocked_prod(Var(x), a, b, Tt(), turn(equal))
        case Grow(_, m, _, right, _):
            return blocked_sort(Var(x), m, Tt(), right)
        case Follow(_, _, p, q, _, right, _, _):
            return blocked_prod(Var(x), p, q, Tt(), right)


def num_no_var(x: Nat, e: Eq[Num(), Var(x)]) -> Empty:
    return impossible(e)


def num_is_no_var(x: Nat, e: Alike[Num(), Var(x)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match num_stays(left):
                case Refl():
                    return num_no_var(x, var_stays(x, right))


def num_fits_no_var(x: Nat, e: Fits[Num(), Var(x)]) -> Empty:
    return blocked_num(Var(x), Tt(), above_num(Var(x), e))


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


# -- what is stuck, and what is built ------------------------------------------


def is_stuck(t: Term) -> Bool:
    """A variable, an application or a recursion."""
    match t:
        case Var(_):
            return True
        case App(_, _):
            return True
        case Rec(_, _, _, _):
            return True
        case _:
            return False


def is_count(t: Term) -> Bool:
    match t:
        case Zero():
            return True
        case Succ(_):
            return True
        case _:
            return False


def whether(b: Bool) -> Or[Eq[b, True], Eq[b, False]]:
    match b:
        case True:
            return Inl(Refl())
        case False:
            return Inr(Refl())


def not_function(ctx: List[Term], t: Term, a: Term, b: Term, d: Typed[ctx, t, Prod(a, b)], plain: Eq[is_lam(t), False], built: Eq[is_stuck(t), False]) -> Empty:
    """What is built and has a function type is a function."""
    match t:
        case Var(_):
            return impossible(built)
        case Sort(n):
            return sort_fits_no_prod(suc(n), a, b, sort_type(ctx, n, Prod(a, b), d))
        case Prod(x, y):
            match prod_type(ctx, x, y, Prod(a, b), d):
                case IsSort(n, fits):
                    return sort_fits_no_prod(n, a, b, fits)
        case Lam(_, _):
            return impossible(plain)
        case App(_, _):
            return impossible(built)
        case Num():
            return sort_fits_no_prod(0, a, b, num_type(ctx, Prod(a, b), d))
        case Zero():
            return num_fits_no_prod(a, b, zero_type(ctx, Prod(a, b), d))
        case Succ(n):
            return num_fits_no_prod(a, b, succ_type(ctx, n, Prod(a, b), d))
        case Rec(_, _, _, _):
            return impossible(built)


def not_number(ctx: List[Term], t: Term, d: Typed[ctx, t, Num()], plain: Eq[is_count(t), False], built: Eq[is_stuck(t), False]) -> Empty:
    """What is built and is a number is zero or a successor."""
    match t:
        case Var(_):
            return impossible(built)
        case Sort(n):
            return sort_fits_no_num(suc(n), sort_type(ctx, n, Num(), d))
        case Prod(x, y):
            match prod_type(ctx, x, y, Num(), d):
                case IsSort(n, fits):
                    return sort_fits_no_num(n, fits)
        case Lam(x, y):
            match lam_parts(ctx, x, y, Num(), d):
                case LamPart(r, _, _, _, _, _, fits):
                    return prod_fits_no_num(x, r, fits)
        case App(_, _):
            return impossible(built)
        case Num():
            return sort_fits_no_num(0, num_type(ctx, Num(), d))
        case Zero():
            return impossible(plain)
        case Succ(_):
            return impossible(plain)
        case Rec(_, _, _, _):
            return impossible(built)


# -- with no variable, nothing finished is stuck -----------------------------


def nothing_there(x: Nat, p: Place[Nil(), x]) -> Empty:
    match p:
        case IsAt(_, at):
            return impossible(at)


def none_stuck(t: Term, c: Term, d: Typed[Nil(), t, c], done: Eq[finished(t), True], stuck: Eq[is_stuck(t), True]) -> Empty:
    """A closed term without a redex waits for nothing."""
    match t:
        case Var(x):
            return nothing_there(x, var_place(Nil(), x, c, d))
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Nil(), f, m, c, d), whether(is_stuck(f)):
                case (AppPart(p, q, df), Inl(yes)):
                    return none_stuck(f, Prod(p, q), df, one_of(finished(f), finished(m), done), yes)
                case (AppPart(p, q, df), Inr(no)):
                    return not_function(Nil(), f, p, q, df, Refl(), no)
        case Rec(_, _, _, Zero()):
            return impossible(done)
        case Rec(_, _, _, Succ(_)):
            return impossible(done)
        case Rec(p, z, s, n):
            match rec_parts(Nil(), p, z, s, n, c, d), whether(is_stuck(n)):
                case (RecPart(_, _, _, _, dn), Inl(yes)):
                    return none_stuck(n, Num(), dn, other_of(finished(s) if (finished(z) if finished(p) else False) else False, finished(n), done), yes)
                case (RecPart(_, _, _, _, dn), Inr(no)):
                    return not_number(Nil(), n, dn, Refl(), no)
        case Sort(_):
            return impossible(stuck)
        case Prod(_, _):
            return impossible(stuck)
        case Lam(_, _):
            return impossible(stuck)
        case Num():
            return impossible(stuck)
        case Zero():
            return impossible(stuck)
        case Succ(_):
            return impossible(stuck)


def none_applied(t: Term, a: Term, b: Term, d: Typed[Nil(), t, Prod(a, b)], done: Eq[finished(t), True], plain: Eq[is_lam(t), False]) -> Empty:
    """With no variable, nothing finished but a function has a function type."""
    match whether(is_stuck(t)):
        case Inl(yes):
            return none_stuck(t, Prod(a, b), d, done, yes)
        case Inr(no):
            return not_function(Nil(), t, a, b, d, plain, no)


# -- with one type as the only variable, only the variable is stuck -----------


def the_variable(k: Term, small: Ext[k, Sort(0)], x: Nat, c: Term, d: Typed[Cons(k, Nil()), Var(x), c]) -> Fits[Sort(0), c]:
    match x, var_place(Cons(k, Nil()), x, c, d):
        case (0, IsAt(_, _)):
            return ext_fits(Sort(0), shift(k), c, turn(ext_rename(suc, k, Sort(0), small)), var_type(Cons(k, Nil()), 0, shift(k), Here(Refl()), c, d))
        case (_, IsAt(_, There(_, at, _))):
            return impossible(at)


def one_stuck(
    k: Term, small: Ext[k, Sort(0)], t: Term, c: Term, d: Typed[Cons(k, Nil()), t, c], done: Eq[finished(t), True], stuck: Eq[is_stuck(t), True],
) -> Fits[Sort(0), c]:
    """What is stuck is the variable, whose type is the first universe."""
    match t:
        case Var(x):
            return the_variable(k, small, x, c, d)
        case App(Lam(_, _), _):
            return impossible(done)
        case App(f, m):
            match app_parts(Cons(k, Nil()), f, m, c, d), whether(is_stuck(f)):
                case (AppPart(p, q, df), Inl(yes)):
                    return absurd(sort_fits_no_prod(0, p, q, one_stuck(k, small, f, Prod(p, q), df, one_of(finished(f), finished(m), done), yes)))
                case (AppPart(p, q, df), Inr(no)):
                    return absurd(not_function(Cons(k, Nil()), f, p, q, df, Refl(), no))
        case Rec(_, _, _, Zero()):
            return impossible(done)
        case Rec(_, _, _, Succ(_)):
            return impossible(done)
        case Rec(p, z, s, n):
            match rec_parts(Cons(k, Nil()), p, z, s, n, c, d), whether(is_stuck(n)):
                case (RecPart(_, _, _, _, dn), Inl(yes)):
                    return absurd(sort_fits_no_num(0, one_stuck(
                        k, small, n, Num(), dn, other_of(finished(s) if (finished(z) if finished(p) else False) else False, finished(n), done), yes
                    )))
                case (RecPart(_, _, _, _, dn), Inr(no)):
                    return absurd(not_number(Cons(k, Nil()), n, dn, Refl(), no))
        case Sort(_):
            return impossible(stuck)
        case Prod(_, _):
            return impossible(stuck)
        case Lam(_, _):
            return impossible(stuck)
        case Num():
            return impossible(stuck)
        case Zero():
            return impossible(stuck)
        case Succ(_):
            return impossible(stuck)


def one_applied(
    k: Term, small: Ext[k, Sort(0)], t: Term, a: Term, b: Term, d: Typed[Cons(k, Nil()), t, Prod(a, b)], done: Eq[finished(t), True],
    plain: Eq[is_lam(t), False],
) -> Empty:
    match whether(is_stuck(t)):
        case Inl(yes):
            return sort_fits_no_prod(0, a, b, one_stuck(k, small, t, Prod(a, b), d, done, yes))
        case Inr(no):
            return not_function(Cons(k, Nil()), t, a, b, d, plain, no)


def none_of_it(
    k: Term, small: Ext[k, Sort(0)], t: Term, c: Term, is_: Fits[c, Var(0)], d: Typed[Cons(k, Nil()), t, c], done: Eq[finished(t), True],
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
        case Rec(_, _, _, Zero()):
            return impossible(done)
        case Rec(_, _, _, Succ(_)):
            return impossible(done)
        case Rec(p, z, s, n):
            return sort_fits_no_var(0, 0, fits_then(Sort(0), c, Var(0), one_stuck(k, small, Rec(p, z, s, n), c, d, done, Refl()), is_))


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
        case Rec(_, _, _, Zero()):
            return impossible(done)
        case Rec(_, _, _, Succ(_)):
            return impossible(done)
        case Rec(p, z, s, n):
            return none_stuck(Rec(p, z, s, n), Prod(Sort(0), Var(0)), d, done, Refl())
