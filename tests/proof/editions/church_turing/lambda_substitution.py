"""Algebra of renaming and simultaneous substitution.

Python edition of the Agda module ``LambdaSubstitution``.  Functions are
compared pointwise, so no lemma assumes function extensionality.  Renamings,
substitutions and terms that Agda leaves implicit are ordinary parameters
here: the proofs compute with them.
"""

from __future__ import annotations

from church_turing.lambda_de_bruijn import (
    App,
    Lam,
    Rename,
    Subst,
    Term,
    Var,
    ext,
    exts,
    ids,
    rename,
    subst1,
    subst_all,
    subst_zero,
)
from pcc.proof.prelude import Eq, Refl, cong, cong2, sym, trans
from pcc.proof.runtime import Nat, Pi, suc

type SameRename[r1: Rename, r2: Rename] = Pi[Nat, lambda x: Eq[r1(x), r2(x)]]

type SameSubst[s1: Subst, s2: Subst] = Pi[Nat, lambda x: Eq[s1(x), s2(x)]]


def cong_app[f1: Term, f2: Term, a1: Term, a2: Term](
    p: Eq[f1, f2], q: Eq[a1, a2]
) -> Eq[App(f1, a1), App(f2, a2)]:
    return cong2(lambda f: lambda a: App(f, a), p, q)


# -- pointwise equal functions act equally -----------------------------------

def rename_ext_cong(
    r1: Rename, r2: Rename, eq: SameRename[r1, r2], x: Nat
) -> Eq[ext(r1, x), ext(r2, x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return cong(suc, eq(x - 1))


def rename_cong(
    r1: Rename, r2: Rename, eq: SameRename[r1, r2], m: Term
) -> Eq[rename(r1, m), rename(r2, m)]:
    match m:
        case Var(x):
            return cong(Var, eq(x))
        case Lam(b):
            return cong(
                Lam,
                rename_cong(
                    lambda x: ext(r1, x),
                    lambda x: ext(r2, x),
                    lambda x: rename_ext_cong(r1, r2, eq, x),
                    b,
                ),
            )
        case App(f, a):
            return cong_app(rename_cong(r1, r2, eq, f), rename_cong(r1, r2, eq, a))


def exts_cong(
    s1: Subst, s2: Subst, eq: SameSubst[s1, s2], x: Nat
) -> Eq[exts(s1, x), exts(s2, x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return cong(lambda t: rename(suc, t), eq(x - 1))


def subst_cong(
    s1: Subst, s2: Subst, eq: SameSubst[s1, s2], m: Term
) -> Eq[subst_all(s1, m), subst_all(s2, m)]:
    match m:
        case Var(x):
            return eq(x)
        case Lam(b):
            return cong(
                Lam,
                subst_cong(
                    lambda x: exts(s1, x),
                    lambda x: exts(s2, x),
                    lambda x: exts_cong(s1, s2, eq, x),
                    b,
                ),
            )
        case App(f, a):
            return cong_app(subst_cong(s1, s2, eq, f), subst_cong(s1, s2, eq, a))


# -- identity ----------------------------------------------------------------

def ext_id(x: Nat) -> Eq[ext(lambda y: y, x), x]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def exts_ids(x: Nat) -> Eq[exts(ids, x), ids(x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def rename_id(m: Term) -> Eq[rename(lambda x: x, m), m]:
    match m:
        case Var(x):
            return Refl()
        case Lam(b):
            return cong(
                Lam,
                trans(
                    rename_cong(lambda x: ext(lambda y: y, x), lambda x: x, ext_id, b),
                    rename_id(b),
                ),
            )
        case App(f, a):
            return cong_app(rename_id(f), rename_id(a))


def sub_id(m: Term) -> Eq[subst_all(ids, m), m]:
    match m:
        case Var(x):
            return Refl()
        case Lam(b):
            return cong(
                Lam,
                trans(subst_cong(lambda x: exts(ids, x), ids, exts_ids, b), sub_id(b)),
            )
        case App(f, a):
            return cong_app(sub_id(f), sub_id(a))


# -- renaming after renaming -------------------------------------------------

def ext_comp(
    r1: Rename, r2: Rename, x: Nat
) -> Eq[ext(r2, ext(r1, x)), ext(lambda y: r2(r1(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def rename_comp(
    r1: Rename, r2: Rename, m: Term
) -> Eq[rename(r2, rename(r1, m)), rename(lambda x: r2(r1(x)), m)]:
    match m:
        case Var(x):
            return Refl()
        case Lam(b):
            return cong(
                Lam,
                trans(
                    rename_comp(lambda x: ext(r1, x), lambda x: ext(r2, x), b),
                    rename_cong(
                        lambda x: ext(r2, ext(r1, x)),
                        lambda x: ext(lambda y: r2(r1(y)), x),
                        lambda x: ext_comp(r1, r2, x),
                        b,
                    ),
                ),
            )
        case App(f, a):
            return cong_app(rename_comp(r1, r2, f), rename_comp(r1, r2, a))


# -- renaming after substitution ---------------------------------------------

def rename_exts(
    r: Rename, s: Subst, x: Nat
) -> Eq[rename(lambda y: ext(r, y), exts(s, x)), exts(lambda y: rename(r, s(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return trans(
                rename_comp(suc, lambda y: ext(r, y), s(x - 1)),
                sym(rename_comp(r, suc, s(x - 1))),
            )


def rename_subst_dist(
    r: Rename, s: Subst, m: Term
) -> Eq[rename(r, subst_all(s, m)), subst_all(lambda x: rename(r, s(x)), m)]:
    match m:
        case Var(x):
            return Refl()
        case Lam(b):
            return cong(
                Lam,
                trans(
                    rename_subst_dist(lambda x: ext(r, x), lambda x: exts(s, x), b),
                    subst_cong(
                        lambda x: rename(lambda y: ext(r, y), exts(s, x)),
                        lambda x: exts(lambda y: rename(r, s(y)), x),
                        lambda x: rename_exts(r, s, x),
                        b,
                    ),
                ),
            )
        case App(f, a):
            return cong_app(rename_subst_dist(r, s, f), rename_subst_dist(r, s, a))


# -- substitution after renaming ---------------------------------------------

def subst_ext(
    s: Subst, r: Rename, x: Nat
) -> Eq[exts(s, ext(r, x)), exts(lambda y: s(r(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def subst_rename_dist(
    s: Subst, r: Rename, m: Term
) -> Eq[subst_all(s, rename(r, m)), subst_all(lambda x: s(r(x)), m)]:
    match m:
        case Var(x):
            return Refl()
        case Lam(b):
            return cong(
                Lam,
                trans(
                    subst_rename_dist(lambda x: exts(s, x), lambda x: ext(r, x), b),
                    subst_cong(
                        lambda x: exts(s, ext(r, x)),
                        lambda x: exts(lambda y: s(r(y)), x),
                        lambda x: subst_ext(s, r, x),
                        b,
                    ),
                ),
            )
        case App(f, a):
            return cong_app(subst_rename_dist(s, r, f), subst_rename_dist(s, r, a))


# -- substitution after substitution -----------------------------------------

def subst_exts(
    t: Subst, s: Subst, x: Nat
) -> Eq[subst_all(lambda y: exts(t, y), exts(s, x)), exts(lambda y: subst_all(t, s(y)), x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return trans(
                subst_rename_dist(lambda y: exts(t, y), suc, s(x - 1)),
                sym(rename_subst_dist(suc, t, s(x - 1))),
            )


def subst_comp(
    t: Subst, s: Subst, m: Term
) -> Eq[subst_all(t, subst_all(s, m)), subst_all(lambda x: subst_all(t, s(x)), m)]:
    match m:
        case Var(x):
            return Refl()
        case Lam(b):
            return cong(
                Lam,
                trans(
                    subst_comp(lambda x: exts(t, x), lambda x: exts(s, x), b),
                    subst_cong(
                        lambda x: subst_all(lambda y: exts(t, y), exts(s, x)),
                        lambda x: exts(lambda y: subst_all(t, s(y)), x),
                        lambda x: subst_exts(t, s, x),
                        b,
                    ),
                ),
            )
        case App(f, a):
            return cong_app(subst_comp(t, s, f), subst_comp(t, s, a))


# -- both commute with single substitution -----------------------------------

def rename_subst_zero(
    r: Rename, m: Term, x: Nat
) -> Eq[subst_zero(rename(r, m), ext(r, x)), rename(r, subst_zero(m, x))]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def rename_subst_commute(
    r: Rename, n: Term, m: Term
) -> Eq[rename(r, subst1(n, m)), subst1(rename(lambda x: ext(r, x), n), rename(r, m))]:
    return trans(
        rename_subst_dist(r, lambda x: subst_zero(m, x), n),
        sym(
            trans(
                subst_rename_dist(
                    lambda x: subst_zero(rename(r, m), x), lambda x: ext(r, x), n
                ),
                subst_cong(
                    lambda x: subst_zero(rename(r, m), ext(r, x)),
                    lambda x: rename(r, subst_zero(m, x)),
                    lambda x: rename_subst_zero(r, m, x),
                    n,
                ),
            )
        ),
    )


def subst_subst_zero(
    s: Subst, m: Term, x: Nat
) -> Eq[
    subst_all(lambda y: subst_zero(subst_all(s, m), y), exts(s, x)),
    subst_all(s, subst_zero(m, x)),
]:
    match x:
        case 0:
            return Refl()
        case _:
            return trans(
                subst_rename_dist(
                    lambda y: subst_zero(subst_all(s, m), y), suc, s(x - 1)
                ),
                sub_id(s(x - 1)),
            )


def subst_commute(
    s: Subst, n: Term, m: Term
) -> Eq[
    subst_all(s, subst1(n, m)),
    subst1(subst_all(lambda x: exts(s, x), n), subst_all(s, m)),
]:
    return trans(
        subst_comp(s, lambda x: subst_zero(m, x), n),
        sym(
            trans(
                subst_comp(
                    lambda x: subst_zero(subst_all(s, m), x), lambda x: exts(s, x), n
                ),
                subst_cong(
                    lambda x: subst_all(
                        lambda y: subst_zero(subst_all(s, m), y), exts(s, x)
                    ),
                    lambda x: subst_all(s, subst_zero(m, x)),
                    lambda x: subst_subst_zero(s, m, x),
                    n,
                ),
            )
        ),
    )
