"""Weak head reduction.

Python edition of the Agda module ``LambdaWeakHead``: the weak head step
relation and its determinism, weak head normal forms, the square between an
internal step and a weak head step, and explicit evaluation bounds, which
beta reduction preserves.  A bound is data: no excluded middle or termination
oracle is used.

The Agda module is adapted from ``Start/WeakHead.lean`` of lambda-computability.
SPDX-License-Identifier: Apache-2.0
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
    exts,
    rename,
    subst1,
    subst_all,
    subst_zero,
)
from church_turing.lambda_parallel import (
    beta_to_par,
    par_refl,
    par_to_steps,
    step_target,
    sub_par,
)
from church_turing.lambda_substitution import rename_subst_commute, subst_commute
from church_turing.lambda_untyped import (
    App1,
    App2,
    Beta,
    BetaRefl,
    BetaStep,
    Normal,
    Step,
    Steps,
    Under,
    cong_app_l,
    cong_app_r,
    trans_steps,
)
from pcc.proof.prelude import (
    And,
    Both,
    Empty,
    Eq,
    Exists,
    Inl,
    Inr,
    Not,
    Or,
    Pair,
    Refl,
    absurd,
)
from pcc.proof.runtime import Data, Fn, Nat, Pi, Type, impossible, rewrite, suc


class WhStep[t: Term, u: Term](Data):
    """A weak head step contracts only the function spine of an application."""


@dataclass(frozen=True)
class WhBeta[m: Term, n: Term](WhStep[App(Lam(m), n), subst1(m, n)]):
    pass


@dataclass(frozen=True)
class WhApp[m: Term, mp: Term, n: Term](WhStep[App(m, n), App(mp, n)]):
    step: WhStep[m, mp]


def IsWhnf(m: Term) -> Type:
    """No weak head step leaves ``m``."""
    return Pi[Term, lambda n: Not[WhStep[m, n]]]


def wh_to_beta[m: Term, n: Term](r: WhStep[m, n]) -> Step[m, n]:
    """Every weak head step is a beta step."""
    match r:
        case WhBeta():
            return Beta()
        case WhApp(s):
            return App1(wh_to_beta(s))


def cong_app_function[a: Term, b: Term, c: Term](e: Eq[a, b]) -> Eq[App(a, c), App(b, c)]:
    match e:
        case Refl():
            return Refl()


def wh_deterministic[m: Term, n1: Term, n2: Term](
    r1: WhStep[m, n1], r2: WhStep[m, n2]
) -> Eq[n1, n2]:
    """At most one weak head step leaves a term."""
    match r1, r2:
        case (WhBeta(), WhBeta()):
            return Refl()
        case (WhApp(s1), WhApp(s2)):
            return cong_app_function(wh_deterministic(s1, s2))


def no_step_from_variable(x: Nat, n: Term, r: WhStep[Var(x), n]) -> Empty:
    return impossible(r)


def no_step_from_abstraction(b: Term, n: Term, r: WhStep[Lam(b), n]) -> Empty:
    return impossible(r)


def whnf_var(x: Nat) -> IsWhnf(Var(x)):
    return lambda n: lambda r: no_step_from_variable(x, n, r)


def whnf_lam(b: Term) -> IsWhnf(Lam(b)):
    return lambda n: lambda r: no_step_from_abstraction(b, n, r)


def whnf_app_function(m: Term, n: Term, nf: IsWhnf(App(m, n))) -> IsWhnf(m):
    """If an application is in weak head normal form, so is its function."""
    return lambda mp: lambda r: nf(App(mp, n))(WhApp(r))


def normal_to_whnf(m: Term, nf: Normal(m)) -> IsWhnf(m):
    return lambda n: lambda r: nf(Pair(n, wh_to_beta(r)))


def NotLam(m: Term) -> Type:
    return Pi[Term, lambda p: Not[Eq[m, Lam(p)]]]


def var_not_lam(x: Nat, p: Term, e: Eq[Var(x), Lam(p)]) -> Empty:
    return impossible(e)


def app_not_lam(f: Term, a: Term, p: Term, e: Eq[App(f, a), Lam(p)]) -> Empty:
    return impossible(e)


def lam_applied_steps(m: Term, n: Term, nf: IsWhnf(App(m, n)), p: Term, e: Eq[m, Lam(p)]) -> Empty:
    match e:
        case Refl():
            return nf(subst1(p, n))(WhBeta())


def whnf_app_not_lam(m: Term, n: Term, nf: IsWhnf(App(m, n))) -> NotLam(m):
    return lambda p: lambda e: lam_applied_steps(m, n, nf, p, e)


def no_step_from_stuck_app(
    m: Term, n: Term, nf: IsWhnf(m), other: NotLam(m), k: Term, r: WhStep[App(m, n), k]
) -> Empty:
    match m, r:
        case (Lam(b), WhBeta()):
            return other(b)(Refl())
        case (_, WhApp(s)):
            match k:
                case App(mp, _):
                    return nf(mp)(s)


def whnf_app(m: Term, n: Term, nf: IsWhnf(m), other: NotLam(m)) -> IsWhnf(App(m, n)):
    return lambda k: lambda r: no_step_from_stuck_app(m, n, nf, other, k, r)


def not_lam_after_step(
    m: Term, n: Term, nf: IsWhnf(m), other: NotLam(m), r: Step[m, n]
) -> NotLam(n):
    match m, r:
        case (App(Lam(b), a), Beta()):
            return absurd(nf(subst1(b, a))(WhBeta()))
        case (App(_, _), App1(_)):
            match n:
                case App(f, a):
                    return lambda p: lambda e: app_not_lam(f, a, p, e)
        case (App(_, _), App2(_)):
            match n:
                case App(f, a):
                    return lambda p: lambda e: app_not_lam(f, a, p, e)
        case (Lam(b), Under(_)):
            return absurd(other(b)(Refl()))


def whnf_after_step(m: Term, n: Term, nf: IsWhnf(m), r: Step[m, n]) -> IsWhnf(n):
    """Beta steps keep a weak head normal form."""
    match m, r:
        case (App(Lam(b), a), Beta()):
            return absurd(nf(subst1(b, a))(WhBeta()))
        case (App(f, a), App1(s)):
            match n:
                case App(fp, _):
                    return whnf_app(
                        fp,
                        a,
                        whnf_after_step(f, fp, whnf_app_function(f, a, nf), s),
                        not_lam_after_step(
                            f, fp, whnf_app_function(f, a, nf), whnf_app_not_lam(f, a, nf), s
                        ),
                    )
        case (App(f, a), App2(_)):
            match n:
                case App(_, ap):
                    return whnf_app(
                        f, ap, whnf_app_function(f, a, nf), whnf_app_not_lam(f, a, nf)
                    )
        case (Lam(_), Under(_)):
            match n:
                case Lam(bp):
                    return whnf_lam(bp)


def whnf_after_steps(m: Term, n: Term, nf: IsWhnf(m), rs: Steps[m, n]) -> IsWhnf(n):
    match rs:
        case BetaRefl():
            return nf
        case BetaStep(r, rest):
            match step_target(m, r):
                case Pair(k, Refl()):
                    return whnf_after_steps(k, n, whnf_after_step(m, k, nf, r), rest)


# -- renaming and substitution preserve steps --------------------------------

def wh_rename[n: Term](
    rho: Rename, m: Term, r: WhStep[m, n]
) -> WhStep[rename(rho, m), rename(rho, n)]:
    match m, r:
        case (App(Lam(b), a), WhBeta()):
            return rewrite(rename_subst_commute(rho, b, a), WhBeta())
        case (App(f, _), WhApp(s)):
            return WhApp(wh_rename(rho, f, s))


def wh_subst[n: Term](
    s: Subst, m: Term, r: WhStep[m, n]
) -> WhStep[subst_all(s, m), subst_all(s, n)]:
    match m, r:
        case (App(Lam(b), a), WhBeta()):
            return rewrite(subst_commute(s, b, a), WhBeta())
        case (App(f, _), WhApp(h)):
            return WhApp(wh_subst(s, f, h))


def step_subst[n: Term](
    s: Subst, m: Term, r: Step[m, n]
) -> Step[subst_all(s, m), subst_all(s, n)]:
    match m, r:
        case (App(Lam(b), a), Beta()):
            return rewrite(subst_commute(s, b, a), Beta())
        case (App(f, _), App1(h)):
            return App1(step_subst(s, f, h))
        case (App(_, a), App2(h)):
            return App2(step_subst(s, a, h))
        case (Lam(b), Under(h)):
            return Under(step_subst(lambda x: exts(s, x), b, h))


def steps_subst[n: Term](
    s: Subst, m: Term, rs: Steps[m, n]
) -> Steps[subst_all(s, m), subst_all(s, n)]:
    match rs:
        case BetaRefl():
            return BetaRefl()
        case BetaStep(r, rest):
            match step_target(m, r):
                case Pair(k, Refl()):
                    return BetaStep(step_subst(s, m, r), steps_subst(s, k, rest))


def steps_subst_arg[np: Term](
    m: Term, n: Term, rs: Steps[n, np]
) -> Steps[subst1(m, n), subst1(m, np)]:
    match rs:
        case BetaRefl():
            return BetaRefl()
        case BetaStep(r, rest):
            match step_target(n, r):
                case Pair(k, Refl()):
                    return trans_steps(
                        par_to_steps(sub_par(m, n, k, par_refl(m), beta_to_par(n, r))),
                        steps_subst_arg(m, k, rest),
                    )


def reduces_subst[np: Term](
    m: Term, mp: Term, n: Term, rm: Steps[m, mp], rn: Steps[n, np]
) -> Steps[subst1(m, n), subst1(mp, np)]:
    return trans_steps(
        steps_subst(lambda x: subst_zero(n, x), m, rm), steps_subst_arg(mp, n, rn)
    )


# -- internal steps and their square with a weak head step -------------------

class IntStep[t: Term, u: Term](Data):
    """A beta step that is not a weak head step."""


@dataclass(frozen=True)
class IntLam[m: Term, mp: Term](IntStep[Lam(m), Lam(mp)]):
    step: Step[m, mp]


@dataclass(frozen=True)
class IntAppL[m: Term, mp: Term, n: Term](IntStep[App(m, n), App(mp, n)]):
    step: IntStep[m, mp]


@dataclass(frozen=True)
class IntAppR[m: Term, n: Term, np: Term](IntStep[App(m, n), App(m, np)]):
    step: Step[n, np]


def beta_dichotomy[m: Term, n: Term](r: Step[m, n]) -> Or[WhStep[m, n], IntStep[m, n]]:
    match r:
        case Beta():
            return Inl(WhBeta())
        case App1(s):
            match beta_dichotomy(s):
                case Inl(h):
                    return Inl(WhApp(h))
                case Inr(i):
                    return Inr(IntAppL(i))
        case App2(s):
            return Inr(IntAppR(s))
        case Under(s):
            return Inr(IntLam(s))


def wh_after_internal(
    m: Term, n: Term, mp: Term, i: IntStep[m, n], h: WhStep[m, mp]
) -> Exists[Term, lambda k: And[WhStep[n, k], Steps[mp, k]]]:
    """A weak head step survives an internal step taken before it."""
    match m, i, h:
        case (App(Lam(b), a), IntAppL(IntLam(s)), WhBeta()):
            match n:
                case App(Lam(bp), _):
                    return Pair(
                        subst1(bp, a),
                        Both(
                            WhBeta(),
                            reduces_subst(b, bp, a, BetaStep(s, BetaRefl()), BetaRefl()),
                        ),
                    )
        case (App(f, a), IntAppL(j), WhApp(g)):
            match n, mp:
                case (App(fn, _), App(fp, _)):
                    match wh_after_internal(f, fn, fp, j, g):
                        case Pair(k, Both(hk, rs)):
                            return Pair(App(k, a), Both(WhApp(hk), cong_app_l(rs)))
        case (App(Lam(b), a), IntAppR(s), WhBeta()):
            match n:
                case App(_, ap):
                    return Pair(
                        subst1(b, ap),
                        Both(
                            WhBeta(),
                            reduces_subst(b, b, a, BetaRefl(), BetaStep(s, BetaRefl())),
                        ),
                    )
        case (App(_, _), IntAppR(s), WhApp(g)):
            match n, mp:
                case (App(_, ap), App(fp, _)):
                    return Pair(
                        App(fp, ap), Both(WhApp(g), cong_app_r(BetaStep(s, BetaRefl())))
                    )


# -- an explicit bound on weak head evaluation --------------------------------

def WHNIn(n: Nat, m: Term) -> Type:
    """``m`` reaches a weak head normal form in at most ``n`` weak head steps."""
    match n:
        case 0:
            return IsWhnf(m)
        case _:
            return Or[IsWhnf(m), Exists[Term, lambda k: And[WhStep[m, k], WHNIn(n - 1, k)]]]


def HasWhnfEval(m: Term) -> Type:
    return Exists[Nat, lambda n: WHNIn(n, m)]


def whn_in_from_whnf(n: Nat, m: Term, nf: IsWhnf(m)) -> WHNIn(n, m):
    match n:
        case 0:
            return nf
        case _:
            return Inl(nf)


def whn_in_weaken(n: Nat, m: Term, h: WHNIn(n, m)) -> WHNIn(suc(n), m):
    """A bound can always be raised by one."""
    match n:
        case 0:
            return Inl(h)
        case _:
            match h:
                case Inl(nf):
                    return Inl(nf)
                case Inr(Pair(k, Both(step, rest))):
                    return Inr(Pair(k, Both(step, whn_in_weaken(n - 1, k, rest))))


def has_whnf_eval_from_whnf(m: Term, nf: IsWhnf(m)) -> HasWhnfEval(m):
    return Pair(0, nf)


def has_whnf_eval_prepend[m: Term](k: Term, step: WhStep[m, k], e: HasWhnfEval(k)) -> HasWhnfEval(m):
    """One weak head step before an evaluation is an evaluation."""
    match e:
        case Pair(n, rest):
            return Pair(suc(n), Inr(Pair(k, Both(step, rest))))


def whnf_reduct_from_bound(n: Nat, m: Term, h: WHNIn(n, m)) -> Exists[
    Term, lambda j: And[Steps[m, j], IsWhnf(j)]
]:
    """A bounded evaluation reaches a weak head normal form by beta steps."""
    match n:
        case 0:
            return Pair(m, Both(BetaRefl(), h))
        case _:
            match h:
                case Inl(nf):
                    return Pair(m, Both(BetaRefl(), nf))
                case Inr(Pair(k, Both(step, rest))):
                    match whnf_reduct_from_bound(n - 1, k, rest):
                        case Pair(j, Both(steps, nf)):
                            return Pair(j, Both(BetaStep(wh_to_beta(step), steps), nf))


def whnf_reduct_from_eval(m: Term, e: HasWhnfEval(m)) -> Exists[
    Term, lambda j: And[Steps[m, j], IsWhnf(j)]
]:
    match e:
        case Pair(n, h):
            return whnf_reduct_from_bound(n, m, h)


def whn_in_after_steps(
    n: Nat, m: Term, mp: Term, rs: Steps[m, mp], h: WHNIn(n, m)
) -> WHNIn(n, mp):
    """Beta reduction keeps the bound.

    Agda proves this for one step and for many by mutual recursion; here one
    function decreases the bound first and the reduction second.
    """
    match n:
        case 0:
            return whnf_after_steps(m, mp, h, rs)
        case _:
            match rs:
                case BetaRefl():
                    return h
                case BetaStep(r, rest):
                    match step_target(m, r):
                        case Pair(k, Refl()):
                            match h:
                                case Inl(nf):
                                    return Inl(
                                        whnf_after_steps(
                                            k, mp, whnf_after_step(m, k, nf, r), rest
                                        )
                                    )
                                case Inr(Pair(q, Both(w, tail))):
                                    match beta_dichotomy(r):
                                        case Inl(v):
                                            match wh_deterministic(v, w):
                                                case Refl():
                                                    return whn_in_after_steps(
                                                        n,
                                                        k,
                                                        mp,
                                                        rest,
                                                        whn_in_weaken(n - 1, q, tail),
                                                    )
                                        case Inr(i):
                                            match wh_after_internal(m, k, q, i, w):
                                                case Pair(j, Both(v, across)):
                                                    return whn_in_after_steps(
                                                        n,
                                                        k,
                                                        mp,
                                                        rest,
                                                        Inr(
                                                            Pair(
                                                                j,
                                                                Both(
                                                                    v,
                                                                    whn_in_after_steps(
                                                                        n - 1, q, j, across, tail
                                                                    ),
                                                                ),
                                                            )
                                                        ),
                                                    )


type Loop[t: Fn[Nat, Term]] = Pi[
    Nat, lambda k: Exists[Term, lambda z: And[WhStep[t(k), z], Steps[z, t(k + 1)]]]
]


def loop_exceeds_bound(n: Nat, t: Fn[Nat, Term], loop: Loop[t], h: WHNIn(n, t(0))) -> Empty:
    match loop(0):
        case Pair(z, Both(w, rs)):
            match n:
                case 0:
                    return h(z)(w)
                case _:
                    match h:
                        case Inl(nf):
                            return nf(z)(w)
                        case Inr(Pair(y, Both(v, rest))):
                            match wh_deterministic(v, w):
                                case Refl():
                                    return loop_exceeds_bound(
                                        n - 1,
                                        lambda k: t(k + 1),
                                        lambda k: loop(k + 1),
                                        whn_in_after_steps(n - 1, z, t(1), rs, rest),
                                    )


def loop_no_whnf_eval(t: Fn[Nat, Term], loop: Loop[t], e: HasWhnfEval(t(0))) -> Empty:
    """A term whose every pass takes a weak head step has no evaluation."""
    match e:
        case Pair(n, h):
            return loop_exceeds_bound(n, t, loop, h)
