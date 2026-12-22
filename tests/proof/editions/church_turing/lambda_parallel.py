"""Parallel reduction and confluence.

Python edition of the Agda module ``LambdaParallel``: parallel reduction, its
stability under renaming and substitution, the full development of a term, the
triangle and diamond properties, and confluence of beta reduction.

A derivation does not store the terms it relates.  Agda recovers them from
implicit arguments; Python has only the arguments that are passed, so a lemma
that computes with the source term takes it, and ``par_target`` and its
relatives compute the term a derivation leads to.
"""

from __future__ import annotations

from dataclasses import dataclass

from church_turing.lambda_de_bruijn import (
    App,
    Lam,
    Rename,
    Subst,
    Term,
    Var,
    ext,
    exts,
    rename,
    subst1,
    subst_all,
    subst_zero,
)
from church_turing.lambda_substitution import rename_subst_commute, subst_commute
from church_turing.lambda_untyped import (
    App1,
    App2,
    Beta,
    BetaRefl,
    BetaStep,
    Confluence,
    Normal,
    Step,
    Steps,
    Under,
    cong_app_l,
    cong_app_r,
    cong_lam,
    trans_steps,
)
from pcc.proof.prelude import And, Both, Eq, Exists, Pair, Refl, absurd
from pcc.proof.runtime import Data, Nat, Pi, rewrite, suc


class Par[t: Term, u: Term](Data):
    """``t`` reduces to ``u`` by contracting any set of its redexes at once."""


@dataclass(frozen=True)
class ParVar[x: Nat](Par[Var(x), Var(x)]):
    pass


@dataclass(frozen=True)
class ParLam[n: Term, np: Term](Par[Lam(n), Lam(np)]):
    body: Par[n, np]


@dataclass(frozen=True)
class ParApp[l: Term, lp: Term, m: Term, mp: Term](Par[App(l, m), App(lp, mp)]):
    fn: Par[l, lp]
    arg: Par[m, mp]


@dataclass(frozen=True)
class ParBeta[n: Term, np: Term, m: Term, mp: Term](Par[App(Lam(n), m), subst1(np, mp)]):
    body: Par[n, np]
    arg: Par[m, mp]


class Pars[t: Term, u: Term](Data):
    """Zero or more parallel steps."""


@dataclass(frozen=True)
class ParsRefl[t: Term](Pars[t, t]):
    pass


@dataclass(frozen=True)
class ParsStep[l: Term, m: Term, n: Term](Pars[l, n]):
    head: Par[l, m]
    tail: Pars[m, n]


# -- the term a derivation leads to ------------------------------------------

type Known[t: Term] = Exists[Term, lambda k: Eq[t, k]]


def step_target[u: Term](t: Term, r: Step[t, u]) -> Known[u]:
    match t, r:
        case (App(Lam(b), a), Beta()):
            return Pair(subst1(b, a), Refl())
        case (App(f, a), App1(s)):
            match step_target(f, s):
                case Pair(k, Refl()):
                    return Pair(App(k, a), Refl())
        case (App(f, a), App2(s)):
            match step_target(a, s):
                case Pair(k, Refl()):
                    return Pair(App(f, k), Refl())
        case (Lam(b), Under(s)):
            match step_target(b, s):
                case Pair(k, Refl()):
                    return Pair(Lam(k), Refl())


def par_target[u: Term](t: Term, r: Par[t, u]) -> Known[u]:
    match t, r:
        case (Var(x), ParVar()):
            return Pair(Var(x), Refl())
        case (Lam(b), ParLam(rb)):
            match par_target(b, rb):
                case Pair(k, Refl()):
                    return Pair(Lam(k), Refl())
        case (App(f, a), ParApp(rf, ra)):
            match par_target(f, rf), par_target(a, ra):
                case (Pair(k, Refl()), Pair(j, Refl())):
                    return Pair(App(k, j), Refl())
        case (App(Lam(b), a), ParBeta(rb, ra)):
            match par_target(b, rb), par_target(a, ra):
                case (Pair(k, Refl()), Pair(j, Refl())):
                    return Pair(subst1(k, j), Refl())


def pars_target[u: Term](t: Term, s: Pars[t, u]) -> Known[u]:
    match s:
        case ParsRefl():
            return Pair(t, Refl())
        case ParsStep(r, rest):
            match par_target(t, r):
                case Pair(k, Refl()):
                    return pars_target(k, rest)


# -- between beta and parallel reduction -------------------------------------

def par_refl(m: Term) -> Par[m, m]:
    match m:
        case Var(x):
            return ParVar()
        case Lam(b):
            return ParLam(par_refl(b))
        case App(f, a):
            return ParApp(par_refl(f), par_refl(a))


def beta_to_par[n: Term](m: Term, r: Step[m, n]) -> Par[m, n]:
    match m, r:
        case (App(Lam(b), a), Beta()):
            return ParBeta(par_refl(b), par_refl(a))
        case (App(f, a), App1(s)):
            return ParApp(beta_to_par(f, s), par_refl(a))
        case (App(f, a), App2(s)):
            return ParApp(par_refl(f), beta_to_par(a, s))
        case (Lam(b), Under(s)):
            return ParLam(beta_to_par(b, s))


def par_to_steps[m: Term, n: Term](r: Par[m, n]) -> Steps[m, n]:
    match r:
        case ParVar():
            return BetaRefl()
        case ParLam(rb):
            return cong_lam(par_to_steps(rb))
        case ParApp(rf, ra):
            return trans_steps(cong_app_l(par_to_steps(rf)), cong_app_r(par_to_steps(ra)))
        case ParBeta(rb, ra):
            return trans_steps(
                trans_steps(
                    cong_app_l(cong_lam(par_to_steps(rb))), cong_app_r(par_to_steps(ra))
                ),
                BetaStep(Beta(), BetaRefl()),
            )


def steps_to_pars[n: Term](m: Term, s: Steps[m, n]) -> Pars[m, n]:
    match s:
        case BetaRefl():
            return ParsRefl()
        case BetaStep(r, rest):
            match step_target(m, r):
                case Pair(k, Refl()):
                    return ParsStep(beta_to_par(m, r), steps_to_pars(k, rest))


def pars_to_steps[m: Term, n: Term](s: Pars[m, n]) -> Steps[m, n]:
    match s:
        case ParsRefl():
            return BetaRefl()
        case ParsStep(r, rest):
            return trans_steps(par_to_steps(r), pars_to_steps(rest))


# -- renaming and substitution preserve parallel reduction -------------------

def par_rename[n: Term](rho: Rename, m: Term, r: Par[m, n]) -> Par[rename(rho, m), rename(rho, n)]:
    match m, r:
        case (Var(x), ParVar()):
            return ParVar()
        case (Lam(b), ParLam(rb)):
            return ParLam(par_rename(lambda x: ext(rho, x), b, rb))
        case (App(f, a), ParApp(rf, ra)):
            return ParApp(par_rename(rho, f, rf), par_rename(rho, a, ra))
        case (App(Lam(b), a), ParBeta(rb, ra)):
            match par_target(b, rb), par_target(a, ra):
                case (Pair(bp, Refl()), Pair(ap, Refl())):
                    return rewrite(
                        rename_subst_commute(rho, bp, ap),
                        ParBeta(
                            par_rename(lambda x: ext(rho, x), b, rb), par_rename(rho, a, ra)
                        ),
                    )


type ParSubst[s: Subst, t: Subst] = Pi[Nat, lambda x: Par[s(x), t(x)]]


def par_exts(s: Subst, t: Subst, ps: ParSubst[s, t], x: Nat) -> Par[exts(s, x), exts(t, x)]:
    match x:
        case 0:
            return ParVar()
        case _:
            return par_rename(suc, s(x - 1), ps(x - 1))


def par_subst[n: Term](
    s: Subst, t: Subst, ps: ParSubst[s, t], m: Term, r: Par[m, n]
) -> Par[subst_all(s, m), subst_all(t, n)]:
    match m, r:
        case (Var(x), ParVar()):
            return ps(x)
        case (Lam(b), ParLam(rb)):
            return ParLam(
                par_subst(
                    lambda x: exts(s, x),
                    lambda x: exts(t, x),
                    lambda x: par_exts(s, t, ps, x),
                    b,
                    rb,
                )
            )
        case (App(f, a), ParApp(rf, ra)):
            return ParApp(par_subst(s, t, ps, f, rf), par_subst(s, t, ps, a, ra))
        case (App(Lam(b), a), ParBeta(rb, ra)):
            match par_target(b, rb), par_target(a, ra):
                case (Pair(bp, Refl()), Pair(ap, Refl())):
                    return rewrite(
                        subst_commute(t, bp, ap),
                        ParBeta(
                            par_subst(
                                lambda x: exts(s, x),
                                lambda x: exts(t, x),
                                lambda x: par_exts(s, t, ps, x),
                                b,
                                rb,
                            ),
                            par_subst(s, t, ps, a, ra),
                        ),
                    )


def par_subst_zero(
    n: Term, np: Term, rn: Par[n, np], x: Nat
) -> Par[subst_zero(n, x), subst_zero(np, x)]:
    match x:
        case 0:
            return rn
        case _:
            return ParVar()


def sub_par[mp: Term](
    m: Term, n: Term, np: Term, rm: Par[m, mp], rn: Par[n, np]
) -> Par[subst1(m, n), subst1(mp, np)]:
    return par_subst(
        lambda x: subst_zero(n, x),
        lambda x: subst_zero(np, x),
        lambda x: par_subst_zero(n, np, rn, x),
        m,
        rm,
    )


# -- full development, triangle and diamond ----------------------------------

def develop(t: Term) -> Term:
    """Contract every redex of ``t`` at once."""
    match t:
        case Var(x):
            return Var(x)
        case Lam(b):
            return Lam(develop(b))
        case App(Lam(b), a):
            return subst1(develop(b), develop(a))
        case App(f, a):
            return App(develop(f), develop(a))


def par_triangle[n: Term](m: Term, r: Par[m, n]) -> Par[n, develop(m)]:
    """Every parallel reduct of ``m`` reduces to its full development."""
    match m, r:
        case (Var(x), ParVar()):
            return ParVar()
        case (Lam(b), ParLam(rb)):
            return ParLam(par_triangle(b, rb))
        case (App(Lam(b), a), ParApp(ParLam(rb), ra)):
            return ParBeta(par_triangle(b, rb), par_triangle(a, ra))
        case (App(Lam(b), a), ParBeta(rb, ra)):
            match par_target(b, rb), par_target(a, ra):
                case (Pair(bp, Refl()), Pair(ap, Refl())):
                    return sub_par(
                        bp, ap, develop(a), par_triangle(b, rb), par_triangle(a, ra)
                    )
        case (App(f, a), ParApp(rf, ra)):
            return ParApp(par_triangle(f, rf), par_triangle(a, ra))


def par_diamond[n1: Term, n2: Term](
    m: Term, r1: Par[m, n1], r2: Par[m, n2]
) -> Exists[Term, lambda k: And[Par[n1, k], Par[n2, k]]]:
    return Pair(develop(m), Both(par_triangle(m, r1), par_triangle(m, r2)))


# -- confluence --------------------------------------------------------------

def strip[n1: Term, n2: Term](
    m: Term, r: Par[m, n1], s: Pars[m, n2]
) -> Exists[Term, lambda k: And[Pars[n1, k], Par[n2, k]]]:
    match s:
        case ParsRefl():
            match par_target(m, r):
                case Pair(k, Refl()):
                    return Pair(k, Both(ParsRefl(), r))
        case ParsStep(head, tail):
            match par_target(m, head):
                case Pair(mid, Refl()):
                    match par_diamond(m, r, head):
                        case Pair(j, Both(left, right)):
                            match strip(mid, right, tail):
                                case Pair(k, Both(down, across)):
                                    return Pair(k, Both(ParsStep(left, down), across))


def par_confluence[m1: Term, m2: Term](
    l: Term, s1: Pars[l, m1], s2: Pars[l, m2]
) -> Exists[Term, lambda n: And[Pars[m1, n], Pars[m2, n]]]:
    match s1:
        case ParsRefl():
            match pars_target(l, s2):
                case Pair(k, Refl()):
                    return Pair(k, Both(s2, ParsRefl()))
        case ParsStep(head, tail):
            match par_target(l, head):
                case Pair(mid, Refl()):
                    match strip(l, head, s2):
                        case Pair(j, Both(down, across)):
                            match par_confluence(mid, tail, down):
                                case Pair(n, Both(left, right)):
                                    return Pair(n, Both(left, ParsStep(across, right)))


def confluence[m1: Term, m2: Term](
    l: Term, r1: Steps[l, m1], r2: Steps[l, m2]
) -> Exists[Term, lambda n: And[Steps[m1, n], Steps[m2, n]]]:
    """Two reductions of one term can be joined."""
    match par_confluence(l, steps_to_pars(l, r1), steps_to_pars(l, r2)):
        case Pair(n, Both(s1, s2)):
            return Pair(n, Both(pars_to_steps(s1), pars_to_steps(s2)))


CONFLUENCE: Confluence = (
    lambda l: lambda m1: lambda m2: lambda r1: lambda r2: confluence(l, r1, r2)
)


def unique_normal(
    l: Term,
    v1: Term,
    v2: Term,
    r1: Steps[l, v1],
    nf1: Normal(v1),
    r2: Steps[l, v2],
    nf2: Normal(v2),
) -> Eq[v1, v2]:
    """A term has at most one normal form."""
    match confluence(l, r1, r2):
        case Pair(n, Both(s1, s2)):
            match s1, s2:
                case (BetaRefl(), BetaRefl()):
                    return Refl()
                case (BetaStep(step, _), _):
                    match step_target(v1, step):
                        case Pair(k, Refl()):
                            return absurd(nf1(Pair(k, step)))
                case (_, BetaStep(step, _)):
                    match step_target(v2, step):
                        case Pair(k, Refl()):
                            return absurd(nf2(Pair(k, step)))
