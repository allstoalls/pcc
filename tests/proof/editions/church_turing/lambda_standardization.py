"""Standardization of beta reduction.

Python edition of the Agda module ``LambdaStandardization``: every reduction
can be reordered into a standard one, so a term that reaches a weak head
normal form reaches one by a bounded number of weak head steps.

The Agda module is adapted from ``Start/Standardization.lean`` of
lambda-computability.  SPDX-License-Identifier: Apache-2.0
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
from church_turing.lambda_parallel import step_target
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
    cong_lam,
    trans_steps,
)
from church_turing.lambda_weak_head import (
    HasWhnfEval,
    IsWhnf,
    Loop,
    NotLam,
    WhApp,
    WhBeta,
    WhStep,
    app_not_lam,
    has_whnf_eval_from_whnf,
    has_whnf_eval_prepend,
    loop_no_whnf_eval,
    normal_to_whnf,
    var_not_lam,
    wh_rename,
    wh_subst,
    wh_to_beta,
    whnf_app,
    whnf_app_function,
    whnf_app_not_lam,
    whnf_lam,
    whnf_var,
)
from pcc.proof.prelude import And, Both, Empty, Exists, Pair, Refl, absurd
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, suc


class SRed[head: Bool, t: Term, u: Term](Data):
    """A standard reduction.

    ``True`` allows weak head steps before the internal part; ``False`` is
    internal reduction only, at this level of the function spine.
    """


@dataclass(frozen=True)
class SrHead[m: Term, mp: Term, n: Term](SRed[True, m, n]):
    step: WhStep[m, mp]
    rest: SRed[True, mp, n]


@dataclass(frozen=True)
class SrInt[m: Term, n: Term](SRed[True, m, n]):
    internal: SRed[False, m, n]


@dataclass(frozen=True)
class SrVar[x: Nat](SRed[False, Var(x), Var(x)]):
    pass


@dataclass(frozen=True)
class SrLam[m: Term, mp: Term](SRed[False, Lam(m), Lam(mp)]):
    body: SRed[True, m, mp]


@dataclass(frozen=True)
class SrApp[m: Term, mp: Term, n: Term, np: Term](SRed[False, App(m, n), App(mp, np)]):
    fn: SRed[False, m, mp]
    arg: SRed[True, n, np]


def internal_refl(m: Term) -> SRed[False, m, m]:
    match m:
        case Var(_):
            return SrVar()
        case Lam(b):
            return SrLam(SrInt(internal_refl(b)))
        case App(f, a):
            return SrApp(internal_refl(f), SrInt(internal_refl(a)))


def standard_refl(m: Term) -> SRed[True, m, m]:
    return SrInt(internal_refl(m))


def standard_to_steps[head: Bool, m: Term, n: Term](r: SRed[head, m, n]) -> Steps[m, n]:
    match r:
        case SrHead(h, rest):
            return BetaStep(wh_to_beta(h), standard_to_steps(rest))
        case SrInt(i):
            return standard_to_steps(i)
        case SrVar():
            return BetaRefl()
        case SrLam(b):
            return cong_lam(standard_to_steps(b))
        case SrApp(f, a):
            return trans_steps(cong_app_l(standard_to_steps(f)), cong_app_r(standard_to_steps(a)))


def standard_app[m: Term, mp: Term, n: Term, np: Term](
    rm: SRed[True, m, mp], rn: SRed[True, n, np]
) -> SRed[True, App(m, n), App(mp, np)]:
    match rm:
        case SrHead(h, rest):
            return SrHead(WhApp(h), standard_app(rest, rn))
        case SrInt(i):
            return SrInt(SrApp(i, rn))


# -- renaming and substitution preserve standard reductions ------------------

def standard_rename[head: Bool, n: Term](
    rho: Rename, m: Term, r: SRed[head, m, n]
) -> SRed[head, rename(rho, m), rename(rho, n)]:
    match m, r:
        case (_, SrHead(h, rest)):
            match step_target(m, wh_to_beta(h)):
                case Pair(k, Refl()):
                    return SrHead(wh_rename(rho, m, h), standard_rename(rho, k, rest))
        case (_, SrInt(i)):
            return SrInt(standard_rename(rho, m, i))
        case (Var(_), SrVar()):
            return SrVar()
        case (Lam(b), SrLam(rb)):
            return SrLam(standard_rename(lambda x: ext(rho, x), b, rb))
        case (App(f, a), SrApp(rf, ra)):
            return SrApp(standard_rename(rho, f, rf), standard_rename(rho, a, ra))


type StandardSubst[s: Subst, t: Subst] = Pi[Nat, lambda x: SRed[True, s(x), t(x)]]


def standard_exts(
    s: Subst, t: Subst, rs: StandardSubst[s, t], x: Nat
) -> SRed[True, exts(s, x), exts(t, x)]:
    match x:
        case 0:
            return SrInt(SrVar())
        case _:
            return standard_rename(suc, s(x - 1), rs(x - 1))


def standard_subst[head: Bool, n: Term](
    s: Subst, t: Subst, rs: StandardSubst[s, t], m: Term, r: SRed[head, m, n]
) -> SRed[True, subst_all(s, m), subst_all(t, n)]:
    match m, r:
        case (_, SrHead(h, rest)):
            match step_target(m, wh_to_beta(h)):
                case Pair(k, Refl()):
                    return SrHead(wh_subst(s, m, h), standard_subst(s, t, rs, k, rest))
        case (_, SrInt(i)):
            return standard_subst(s, t, rs, m, i)
        case (Var(x), SrVar()):
            return rs(x)
        case (Lam(b), SrLam(rb)):
            return SrInt(
                SrLam(
                    standard_subst(
                        lambda x: exts(s, x),
                        lambda x: exts(t, x),
                        lambda x: standard_exts(s, t, rs, x),
                        b,
                        rb,
                    )
                )
            )
        case (App(f, a), SrApp(rf, ra)):
            return standard_app(
                standard_subst(s, t, rs, f, rf), standard_subst(s, t, rs, a, ra)
            )


def standard_subst_zero(
    n: Term, np: Term, rn: SRed[True, n, np], x: Nat
) -> SRed[True, subst_zero(n, x), subst_zero(np, x)]:
    match x:
        case 0:
            return rn
        case _:
            return SrInt(SrVar())


def standard_single_subst[mp: Term](
    m: Term, n: Term, np: Term, rm: SRed[True, m, mp], rn: SRed[True, n, np]
) -> SRed[True, subst1(m, n), subst1(mp, np)]:
    return standard_subst(
        lambda x: subst_zero(n, x),
        lambda x: subst_zero(np, x),
        lambda x: standard_subst_zero(n, np, rn, x),
        m,
        rm,
    )


# -- a standard reduction absorbs later beta steps ---------------------------

def standard_step[head: Bool, l: Term](
    m: Term, n: Term, r: SRed[head, m, n], step: Step[n, l]
) -> SRed[True, m, l]:
    match r, step:
        case (SrHead(h, rest), _):
            match step_target(m, wh_to_beta(h)):
                case Pair(k, Refl()):
                    return SrHead(h, standard_step(k, n, rest, step))
        case (SrInt(i), _):
            return standard_step(m, n, i, step)
        case (SrLam(rb), Under(s)):
            match m, n:
                case (Lam(b), Lam(bp)):
                    return SrInt(SrLam(standard_step(b, bp, rb, s)))
        case (SrApp(SrLam(rb), ra), Beta()):
            match m, n:
                case (App(Lam(b), a), App(_, ap)):
                    return SrHead(WhBeta(), standard_single_subst(b, a, ap, rb, ra))
        case (SrApp(rf, ra), App1(s)):
            match m, n:
                case (App(f, _), App(fp, _)):
                    return standard_app(standard_step(f, fp, rf, s), ra)
        case (SrApp(rf, ra), App2(s)):
            match m, n:
                case (App(_, a), App(_, ap)):
                    return SrInt(SrApp(rf, standard_step(a, ap, ra, s)))


def standard_steps[l: Term](
    m: Term, n: Term, r: SRed[True, m, n], rs: Steps[n, l]
) -> SRed[True, m, l]:
    match rs:
        case BetaRefl():
            return r
        case BetaStep(step, rest):
            match step_target(n, step):
                case Pair(k, Refl()):
                    return standard_steps(m, k, standard_step(m, n, r, step), rest)


def standardize[n: Term](m: Term, rs: Steps[m, n]) -> SRed[True, m, n]:
    """Every beta reduction has a standard one with the same ends."""
    return standard_steps(m, m, standard_refl(m), rs)


# -- a reachable weak head normal form bounds the strategy -------------------

def internal_preserves_not_lam(
    m: Term, n: Term, r: SRed[False, m, n], other: NotLam(n)
) -> NotLam(m):
    match m, r:
        case (Var(x), SrVar()):
            return lambda p: lambda e: var_not_lam(x, p, e)
        case (Lam(_), SrLam(_)):
            match n:
                case Lam(bp):
                    return absurd(other(bp)(Refl()))
        case (App(f, a), SrApp(_, _)):
            return lambda p: lambda e: app_not_lam(f, a, p, e)


def internal_reflects_whnf(
    m: Term, n: Term, r: SRed[False, m, n], nf: IsWhnf(n)
) -> IsWhnf(m):
    match m, r:
        case (Var(x), SrVar()):
            return whnf_var(x)
        case (Lam(b), SrLam(_)):
            return whnf_lam(b)
        case (App(f, a), SrApp(rf, _)):
            match n:
                case App(fp, ap):
                    return whnf_app(
                        f,
                        a,
                        internal_reflects_whnf(f, fp, rf, whnf_app_function(fp, ap, nf)),
                        internal_preserves_not_lam(f, fp, rf, whnf_app_not_lam(fp, ap, nf)),
                    )


def eval_from_standard(
    m: Term, n: Term, r: SRed[True, m, n], nf: IsWhnf(n)
) -> HasWhnfEval(m):
    match r:
        case SrHead(h, rest):
            match step_target(m, wh_to_beta(h)):
                case Pair(k, Refl()):
                    return has_whnf_eval_prepend(k, h, eval_from_standard(k, n, rest, nf))
        case SrInt(i):
            return has_whnf_eval_from_whnf(m, internal_reflects_whnf(m, n, i, nf))


def eval_from_whnf_reduct(m: Term, n: Term, rs: Steps[m, n], nf: IsWhnf(n)) -> HasWhnfEval(m):
    return eval_from_standard(m, n, standardize(m, rs), nf)


def eval_from_normal_reduct(m: Term, n: Term, rs: Steps[m, n], nf: Normal(n)) -> HasWhnfEval(m):
    return eval_from_whnf_reduct(m, n, rs, normal_to_whnf(n, nf))


def loop_no_normal_form(
    t: Fn[Nat, Term],
    loop: Loop[t],
    e: Exists[Term, lambda v: And[Steps[t(0), v], Normal(v)]],
) -> Empty:
    """A term that loops through weak head steps has no normal form."""
    match e:
        case Pair(v, Both(rs, nf)):
            return loop_no_whnf_eval(t, loop, eval_from_normal_reduct(t(0), v, rs, nf))
