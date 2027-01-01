"""The terms of the kernel's core, and how renaming and substitution act on them.

A variable counts the binders between it and its own. ``Prod`` is the type of
functions and ``Sort(n)`` a universe. ``Num`` is the type of numbers, which are
``Zero`` and ``Succ`` of a number. ``Rec`` is recursion over a number: its parts
are the type of the result for each number, the result for zero, the step from
a number and its result to the result for the successor, and the number.
Functions between terms are compared point by point, so no lemma assumes
function extensionality.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, cong, cong2, sym, trans
from pcc.proof.runtime import Data, Fn, Nat, Pi, suc


class Term(Data):
    pass


@dataclass(frozen=True)
class Var(Term):
    index: Nat


@dataclass(frozen=True)
class Sort(Term):
    level: Nat


@dataclass(frozen=True)
class Prod(Term):
    domain: Term
    codomain: Term


@dataclass(frozen=True)
class Lam(Term):
    domain: Term
    body: Term


@dataclass(frozen=True)
class App(Term):
    fn: Term
    arg: Term


@dataclass(frozen=True)
class Num(Term):
    pass


@dataclass(frozen=True)
class Zero(Term):
    pass


@dataclass(frozen=True)
class Succ(Term):
    before: Term


@dataclass(frozen=True)
class Rec(Term):
    motive: Term
    zero: Term
    step: Term
    number: Term


type Rename = Fn[Nat, Nat]

type Subst = Fn[Nat, Term]


def ext(rho: Rename, x: Nat) -> Nat:
    """A renaming under one more binder."""
    match x:
        case 0:
            return 0
        case _:
            return suc(rho(x - 1))


def rename(rho: Rename, t: Term) -> Term:
    match t:
        case Var(x):
            return Var(rho(x))
        case Sort(n):
            return Sort(n)
        case Prod(a, b):
            return Prod(rename(rho, a), rename(lambda x: ext(rho, x), b))
        case Lam(a, b):
            return Lam(rename(rho, a), rename(lambda x: ext(rho, x), b))
        case App(f, a):
            return App(rename(rho, f), rename(rho, a))
        case Num():
            return Num()
        case Zero():
            return Zero()
        case Succ(k):
            return Succ(rename(rho, k))
        case Rec(a, b, c, d):
            return Rec(rename(rho, a), rename(rho, b), rename(rho, c), rename(rho, d))


def exts(sigma: Subst, x: Nat) -> Term:
    """A substitution under one more binder."""
    match x:
        case 0:
            return Var(0)
        case _:
            return rename(suc, sigma(x - 1))


def subst(sigma: Subst, t: Term) -> Term:
    match t:
        case Var(x):
            return sigma(x)
        case Sort(n):
            return Sort(n)
        case Prod(a, b):
            return Prod(subst(sigma, a), subst(lambda x: exts(sigma, x), b))
        case Lam(a, b):
            return Lam(subst(sigma, a), subst(lambda x: exts(sigma, x), b))
        case App(f, a):
            return App(subst(sigma, f), subst(sigma, a))
        case Num():
            return Num()
        case Zero():
            return Zero()
        case Succ(k):
            return Succ(subst(sigma, k))
        case Rec(a, b, c, d):
            return Rec(subst(sigma, a), subst(sigma, b), subst(sigma, c), subst(sigma, d))


def ids(x: Nat) -> Term:
    return Var(x)


def first(m: Term, x: Nat) -> Term:
    """Variable zero becomes ``m`` and the others move down."""
    match x:
        case 0:
            return m
        case _:
            return Var(x - 1)


def put_in(n: Term, m: Term) -> Term:
    """``n`` with variable zero replaced by ``m``."""
    return subst(lambda x: first(m, x), n)


def shift(t: Term) -> Term:
    """``t`` under one more binder, which it does not mention."""
    return rename(suc, t)


type SameRename[r1: Rename, r2: Rename] = Pi[Nat, lambda x: Eq[r1(x), r2(x)]]

type SameSubst[s1: Subst, s2: Subst] = Pi[Nat, lambda x: Eq[s1(x), s2(x)]]


def same_prod[a1: Term, a2: Term, b1: Term, b2: Term](p: Eq[a1, a2], q: Eq[b1, b2]) -> Eq[Prod(a1, b1), Prod(a2, b2)]:
    return cong2(lambda a: lambda b: Prod(a, b), p, q)


def same_lam[a1: Term, a2: Term, b1: Term, b2: Term](p: Eq[a1, a2], q: Eq[b1, b2]) -> Eq[Lam(a1, b1), Lam(a2, b2)]:
    return cong2(lambda a: lambda b: Lam(a, b), p, q)


def same_app[a1: Term, a2: Term, b1: Term, b2: Term](p: Eq[a1, a2], q: Eq[b1, b2]) -> Eq[App(a1, b1), App(a2, b2)]:
    return cong2(lambda a: lambda b: App(a, b), p, q)


def same_rec[a1: Term, a2: Term, b1: Term, b2: Term, c1: Term, c2: Term, d1: Term, d2: Term](
    p: Eq[a1, a2], q: Eq[b1, b2], r: Eq[c1, c2], s: Eq[d1, d2],
) -> Eq[Rec(a1, b1, c1, d1), Rec(a2, b2, c2, d2)]:
    match p, q, r, s:
        case (Refl(), Refl(), Refl(), Refl()):
            return Refl()


# -- functions that agree at each point act alike -----------------------------

def ext_cong(r1: Rename, r2: Rename, same: SameRename[r1, r2], x: Nat) -> Eq[ext(r1, x), ext(r2, x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return cong(suc, same(x - 1))


def rename_cong(r1: Rename, r2: Rename, same: SameRename[r1, r2], t: Term) -> Eq[rename(r1, t), rename(r2, t)]:
    match t:
        case Var(x):
            return cong(Var, same(x))
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(rename_cong(r1, r2, same, a), rename_cong(
                lambda x: ext(r1, x), lambda x: ext(r2, x), lambda x: ext_cong(r1, r2, same, x), b
            ))
        case Lam(a, b):
            return same_lam(rename_cong(r1, r2, same, a), rename_cong(
                lambda x: ext(r1, x), lambda x: ext(r2, x), lambda x: ext_cong(r1, r2, same, x), b
            ))
        case App(f, a):
            return same_app(rename_cong(r1, r2, same, f), rename_cong(r1, r2, same, a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, rename_cong(r1, r2, same, k))
        case Rec(a, b, c, d):
            return same_rec(rename_cong(r1, r2, same, a), rename_cong(r1, r2, same, b), rename_cong(r1, r2, same, c), rename_cong(r1, r2, same, d))


def exts_cong(s1: Subst, s2: Subst, same: SameSubst[s1, s2], x: Nat) -> Eq[exts(s1, x), exts(s2, x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return cong(lambda t: rename(suc, t), same(x - 1))


def subst_cong(s1: Subst, s2: Subst, same: SameSubst[s1, s2], t: Term) -> Eq[subst(s1, t), subst(s2, t)]:
    match t:
        case Var(x):
            return same(x)
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(subst_cong(s1, s2, same, a), subst_cong(
                lambda x: exts(s1, x), lambda x: exts(s2, x), lambda x: exts_cong(s1, s2, same, x), b
            ))
        case Lam(a, b):
            return same_lam(subst_cong(s1, s2, same, a), subst_cong(
                lambda x: exts(s1, x), lambda x: exts(s2, x), lambda x: exts_cong(s1, s2, same, x), b
            ))
        case App(f, a):
            return same_app(subst_cong(s1, s2, same, f), subst_cong(s1, s2, same, a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, subst_cong(s1, s2, same, k))
        case Rec(a, b, c, d):
            return same_rec(subst_cong(s1, s2, same, a), subst_cong(s1, s2, same, b), subst_cong(s1, s2, same, c), subst_cong(s1, s2, same, d))


def exts_ids(x: Nat) -> Eq[exts(ids, x), ids(x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def subst_ids(t: Term) -> Eq[subst(ids, t), t]:
    match t:
        case Var(_):
            return Refl()
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(subst_ids(a), trans(subst_cong(lambda x: exts(ids, x), ids, exts_ids, b), subst_ids(b)))
        case Lam(a, b):
            return same_lam(subst_ids(a), trans(subst_cong(lambda x: exts(ids, x), ids, exts_ids, b), subst_ids(b)))
        case App(f, a):
            return same_app(subst_ids(f), subst_ids(a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, subst_ids(k))
        case Rec(a, b, c, d):
            return same_rec(subst_ids(a), subst_ids(b), subst_ids(c), subst_ids(d))


# -- one after the other -----------------------------------------------------

def ext_ext(r1: Rename, r2: Rename, x: Nat) -> Eq[ext(r2, ext(r1, x)), ext(lambda y: r2(r1(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def rename_body(r1: Rename, r2: Rename, b: Term, e: Eq[
    rename(lambda x: ext(r2, x), rename(lambda x: ext(r1, x), b)), rename(lambda x: ext(r2, ext(r1, x)), b)
]) -> Eq[rename(lambda x: ext(r2, x), rename(lambda x: ext(r1, x), b)), rename(lambda x: ext(lambda y: r2(r1(y)), x), b)]:
    return trans(e, rename_cong(lambda x: ext(r2, ext(r1, x)), lambda x: ext(lambda y: r2(r1(y)), x), lambda x: ext_ext(r1, r2, x), b))


def rename_rename(r1: Rename, r2: Rename, t: Term) -> Eq[rename(r2, rename(r1, t)), rename(lambda x: r2(r1(x)), t)]:
    match t:
        case Var(_):
            return Refl()
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(rename_rename(r1, r2, a), rename_body(r1, r2, b, rename_rename(lambda x: ext(r1, x), lambda x: ext(r2, x), b)))
        case Lam(a, b):
            return same_lam(rename_rename(r1, r2, a), rename_body(r1, r2, b, rename_rename(lambda x: ext(r1, x), lambda x: ext(r2, x), b)))
        case App(f, a):
            return same_app(rename_rename(r1, r2, f), rename_rename(r1, r2, a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, rename_rename(r1, r2, k))
        case Rec(a, b, c, d):
            return same_rec(rename_rename(r1, r2, a), rename_rename(r1, r2, b), rename_rename(r1, r2, c), rename_rename(r1, r2, d))


def rename_exts(r: Rename, s: Subst, x: Nat) -> Eq[rename(lambda y: ext(r, y), exts(s, x)), exts(lambda y: rename(r, s(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return trans(rename_rename(suc, lambda y: ext(r, y), s(x - 1)), sym(rename_rename(r, suc, s(x - 1))))


def rename_subst_body(r: Rename, s: Subst, b: Term, e: Eq[
    rename(lambda x: ext(r, x), subst(lambda x: exts(s, x), b)), subst(lambda x: rename(lambda y: ext(r, y), exts(s, x)), b)
]) -> Eq[rename(lambda x: ext(r, x), subst(lambda x: exts(s, x), b)), subst(lambda x: exts(lambda y: rename(r, s(y)), x), b)]:
    return trans(e, subst_cong(
        lambda x: rename(lambda y: ext(r, y), exts(s, x)), lambda x: exts(lambda y: rename(r, s(y)), x), lambda x: rename_exts(r, s, x), b
    ))


def rename_subst(r: Rename, s: Subst, t: Term) -> Eq[rename(r, subst(s, t)), subst(lambda x: rename(r, s(x)), t)]:
    match t:
        case Var(_):
            return Refl()
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(rename_subst(r, s, a), rename_subst_body(r, s, b, rename_subst(lambda x: ext(r, x), lambda x: exts(s, x), b)))
        case Lam(a, b):
            return same_lam(rename_subst(r, s, a), rename_subst_body(r, s, b, rename_subst(lambda x: ext(r, x), lambda x: exts(s, x), b)))
        case App(f, a):
            return same_app(rename_subst(r, s, f), rename_subst(r, s, a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, rename_subst(r, s, k))
        case Rec(a, b, c, d):
            return same_rec(rename_subst(r, s, a), rename_subst(r, s, b), rename_subst(r, s, c), rename_subst(r, s, d))


def exts_ext(s: Subst, r: Rename, x: Nat) -> Eq[exts(s, ext(r, x)), exts(lambda y: s(r(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def subst_rename_body(s: Subst, r: Rename, b: Term, e: Eq[
    subst(lambda x: exts(s, x), rename(lambda x: ext(r, x), b)), subst(lambda x: exts(s, ext(r, x)), b)
]) -> Eq[subst(lambda x: exts(s, x), rename(lambda x: ext(r, x), b)), subst(lambda x: exts(lambda y: s(r(y)), x), b)]:
    return trans(e, subst_cong(lambda x: exts(s, ext(r, x)), lambda x: exts(lambda y: s(r(y)), x), lambda x: exts_ext(s, r, x), b))


def subst_rename(s: Subst, r: Rename, t: Term) -> Eq[subst(s, rename(r, t)), subst(lambda x: s(r(x)), t)]:
    match t:
        case Var(_):
            return Refl()
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(subst_rename(s, r, a), subst_rename_body(s, r, b, subst_rename(lambda x: exts(s, x), lambda x: ext(r, x), b)))
        case Lam(a, b):
            return same_lam(subst_rename(s, r, a), subst_rename_body(s, r, b, subst_rename(lambda x: exts(s, x), lambda x: ext(r, x), b)))
        case App(f, a):
            return same_app(subst_rename(s, r, f), subst_rename(s, r, a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, subst_rename(s, r, k))
        case Rec(a, b, c, d):
            return same_rec(subst_rename(s, r, a), subst_rename(s, r, b), subst_rename(s, r, c), subst_rename(s, r, d))


def exts_exts(t: Subst, s: Subst, x: Nat) -> Eq[subst(lambda y: exts(t, y), exts(s, x)), exts(lambda y: subst(t, s(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return trans(subst_rename(lambda y: exts(t, y), suc, s(x - 1)), sym(rename_subst(suc, t, s(x - 1))))


def subst_body(t: Subst, s: Subst, b: Term, e: Eq[
    subst(lambda x: exts(t, x), subst(lambda x: exts(s, x), b)), subst(lambda x: subst(lambda y: exts(t, y), exts(s, x)), b)
]) -> Eq[subst(lambda x: exts(t, x), subst(lambda x: exts(s, x), b)), subst(lambda x: exts(lambda y: subst(t, s(y)), x), b)]:
    return trans(e, subst_cong(
        lambda x: subst(lambda y: exts(t, y), exts(s, x)), lambda x: exts(lambda y: subst(t, s(y)), x), lambda x: exts_exts(t, s, x), b
    ))


def subst_subst(t: Subst, s: Subst, m: Term) -> Eq[subst(t, subst(s, m)), subst(lambda x: subst(t, s(x)), m)]:
    match m:
        case Var(_):
            return Refl()
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(subst_subst(t, s, a), subst_body(t, s, b, subst_subst(lambda x: exts(t, x), lambda x: exts(s, x), b)))
        case Lam(a, b):
            return same_lam(subst_subst(t, s, a), subst_body(t, s, b, subst_subst(lambda x: exts(t, x), lambda x: exts(s, x), b)))
        case App(f, a):
            return same_app(subst_subst(t, s, f), subst_subst(t, s, a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, subst_subst(t, s, k))
        case Rec(a, b, c, d):
            return same_rec(subst_subst(t, s, a), subst_subst(t, s, b), subst_subst(t, s, c), subst_subst(t, s, d))


# -- replacing one variable --------------------------------------------------

def rename_first(r: Rename, m: Term, x: Nat) -> Eq[first(rename(r, m), ext(r, x)), rename(r, first(m, x))]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def rename_put_in(r: Rename, n: Term, m: Term) -> Eq[rename(r, put_in(n, m)), put_in(rename(lambda x: ext(r, x), n), rename(r, m))]:
    return trans(rename_subst(r, lambda x: first(m, x), n), sym(trans(
        subst_rename(lambda x: first(rename(r, m), x), lambda x: ext(r, x), n),
        subst_cong(lambda x: first(rename(r, m), ext(r, x)), lambda x: rename(r, first(m, x)), lambda x: rename_first(r, m, x), n),
    )))


def shift_put_in(t: Term, m: Term) -> Eq[put_in(shift(t), m), t]:
    """A term that does not mention the variable stays as it is."""
    return trans(subst_rename(lambda x: first(m, x), suc, t), subst_ids(t))


def subst_first(s: Subst, m: Term, x: Nat) -> Eq[subst(lambda y: first(subst(s, m), y), exts(s, x)), subst(s, first(m, x))]:
    match x:
        case 0:
            return Refl()
        case _:
            return shift_put_in(s(x - 1), subst(s, m))


def subst_put_in(s: Subst, n: Term, m: Term) -> Eq[subst(s, put_in(n, m)), put_in(subst(lambda x: exts(s, x), n), subst(s, m))]:
    return trans(subst_subst(s, lambda x: first(m, x), n), sym(trans(
        subst_subst(lambda x: first(subst(s, m), x), lambda x: exts(s, x), n),
        subst_cong(
            lambda x: subst(lambda y: first(subst(s, m), y), exts(s, x)), lambda x: subst(s, first(m, x)), lambda x: subst_first(s, m, x), n
        ),
    )))


def rename_shift(r: Rename, t: Term) -> Eq[rename(lambda x: ext(r, x), shift(t)), shift(rename(r, t))]:
    return trans(rename_rename(suc, lambda x: ext(r, x), t), sym(rename_rename(r, suc, t)))


def subst_shift(s: Subst, t: Term) -> Eq[subst(lambda x: exts(s, x), shift(t)), shift(subst(s, t))]:
    return trans(subst_rename(lambda x: exts(s, x), suc, t), sym(rename_subst(suc, s, t)))


# -- the type of the step of a recursion --------------------------------------

def step_body(p: Term) -> Term:
    """Under a number: from the result for it to the result for its successor."""
    return Prod(App(shift(p), Var(0)), App(shift(shift(p)), Succ(Var(1))))


def step_type(p: Term) -> Term:
    """The type of the step of a recursion whose results have the types that ``p`` gives."""
    return Prod(Num(), step_body(p))


def step_end(p: Term, m: Term) -> Term:
    """Under the result for ``m``: the type of the result for its successor."""
    return App(shift(p), Succ(shift(m)))


def rename_step_type(r: Rename, p: Term) -> Eq[rename(r, step_type(p)), step_type(rename(r, p))]:
    return cong2(
        lambda a: lambda b: Prod(Num(), Prod(App(a, Var(0)), App(b, Succ(Var(1))))), rename_shift(r, p),
        trans(rename_shift(lambda x: ext(r, x), shift(p)), cong(shift, rename_shift(r, p))),
    )


def subst_step_type(s: Subst, p: Term) -> Eq[subst(s, step_type(p)), step_type(subst(s, p))]:
    return cong2(
        lambda a: lambda b: Prod(Num(), Prod(App(a, Var(0)), App(b, Succ(Var(1))))), subst_shift(s, p),
        trans(subst_shift(lambda x: exts(s, x), shift(p)), cong(shift, subst_shift(s, p))),
    )


def step_at(p: Term, m: Term) -> Eq[put_in(step_body(p), m), Prod(App(p, m), step_end(p, m))]:
    """The step applied to a number takes the result for it to the result for its successor."""
    return cong2(
        lambda a: lambda b: Prod(App(a, m), App(b, Succ(shift(m)))), shift_put_in(p, m),
        trans(subst_shift(lambda x: first(m, x), shift(p)), cong(shift, shift_put_in(p, m))),
    )


def step_done(p: Term, m: Term, r: Term) -> Eq[put_in(step_end(p, m), r), App(p, Succ(m))]:
    return cong2(lambda a: lambda b: App(a, Succ(b)), shift_put_in(p, r), shift_put_in(m, r))
