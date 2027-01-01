"""Normal forms found by repeated full development.

Python edition of the Agda module ``LambdaNormalization``: a normal term does
not move, full development is monotone for parallel reduction, and a term that
reduces to a normal form reaches it by developing often enough (the theorem of
Gross and Knuth).  The second half decides whether a term is normal and turns
the theorem into a program: ``normal_form_at(n, m)`` is the normal form of
``m`` if ``n`` developments reach it.

The Agda module is adapted from ``Start/GrossKnuth.lean`` of lambda-computability.
SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

from church_turing.lambda_de_bruijn import App, Lam, Term, Var, subst1
from church_turing.lambda_parallel import (
    Par,
    Pars,
    ParsRefl,
    ParsStep,
    develop,
    par_refl,
    par_target,
    par_to_steps,
    par_triangle,
    step_target,
    steps_to_pars,
)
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
    trans_steps,
)
from church_turing.lambda_weak_head import NotLam, app_not_lam, var_not_lam
from pcc.proof.prelude import (
    And,
    Both,
    Dec,
    Empty,
    Eq,
    Exists,
    Just,
    Maybe,
    No,
    Not,
    Nothing,
    Pair,
    Refl,
    Yes,
    absurd,
    cong,
    subst,
    sym,
    trans,
)
from pcc.proof.runtime import Nat, impossible, suc


# -- a normal term does not move ---------------------------------------------

def normal_reduction_identity[n: Term](m: Term, nf: Normal(m), r: Steps[m, n]) -> Eq[m, n]:
    match r:
        case BetaRefl():
            return Refl()
        case BetaStep(step, _):
            match step_target(m, step):
                case Pair(k, Refl()):
                    return absurd(nf(Pair(k, step)))


def normal_parallel_identity[n: Term](m: Term, nf: Normal(m), r: Par[m, n]) -> Eq[m, n]:
    return normal_reduction_identity(m, nf, par_to_steps(r))


# -- developing again and again ----------------------------------------------

def development_monotone[n: Term](m: Term, r: Par[m, n]) -> Par[develop(m), develop(n)]:
    match par_target(m, r):
        case Pair(k, Refl()):
            return par_triangle(k, par_triangle(m, r))


def develop_iter(n: Nat, m: Term) -> Term:
    """``m`` developed ``n`` times."""
    match n:
        case 0:
            return m
        case _:
            return develop_iter(n - 1, develop(m))


def iterate_monotone[k: Term](n: Nat, m: Term, r: Par[m, k]) -> Par[develop_iter(n, m), develop_iter(n, k)]:
    match n:
        case 0:
            return r
        case _:
            return iterate_monotone(n - 1, develop(m), development_monotone(m, r))


def development_reduces(m: Term) -> Steps[m, develop(m)]:
    return par_to_steps(par_triangle(m, par_refl(m)))


def normal_development_fixed(m: Term, nf: Normal(m)) -> Eq[develop(m), m]:
    return sym(normal_parallel_identity(m, nf, par_triangle(m, par_refl(m))))


def iterate_reduces(n: Nat, m: Term) -> Steps[m, develop_iter(n, m)]:
    match n:
        case 0:
            return BetaRefl()
        case _:
            return trans_steps(development_reduces(m), iterate_reduces(n - 1, develop(m)))


def parallel_normalization[v: Term](m: Term, s: Pars[m, v], nf: Normal(v)) -> Exists[Nat, lambda n: Eq[develop_iter(n, m), v]]:
    """A normal form that parallel reduction reaches is reached by developing."""
    match s:
        case ParsRefl():
            return Pair(0, Refl())
        case ParsStep(r, rest):
            match par_target(m, r):
                case Pair(k, Refl()):
                    match parallel_normalization(k, rest, nf):
                        case Pair(n, eq):
                            return Pair(suc(n), trans(sym(normal_parallel_identity(
                                develop_iter(n, k), subst(lambda x: Normal(x), sym(eq), nf), iterate_monotone(n, k, par_triangle(m, r))
                            )), eq))


def development_normalizes[v: Term](m: Term, r: Steps[m, v], nf: Normal(v)) -> Exists[Nat, lambda n: Eq[develop_iter(n, m), v]]:
    """A normal form that beta reduction reaches is reached by developing."""
    return parallel_normalization(m, steps_to_pars(m, r), nf)


# -- whether a term is normal -------------------------------------------------
# Comparing ``develop(m)`` with ``m`` would not do: the redex of Omega develops
# to itself.  This test looks for a redex, under every lambda.

def no_step_from_var(x: Nat, p: Exists[Term, lambda tp: Step[Var(x), tp]]) -> Empty:
    match p:
        case Pair(_, r):
            return impossible(r)


def lam_steps(m: Term, nf: Normal(m), p: Exists[Term, lambda tp: Step[Lam(m), tp]]) -> Empty:
    match p:
        case Pair(_, Under(r)):
            match step_target(m, r):
                case Pair(k, Refl()):
                    return nf(Pair(k, r))


def normal_lam(m: Term, nf: Normal(m)) -> Normal(Lam(m)):
    return lambda p: lam_steps(m, nf, p)


def lam_body_steps(m: Term, nf: Normal(Lam(m)), p: Exists[Term, lambda tp: Step[m, tp]]) -> Empty:
    match p:
        case Pair(n, r):
            return nf(Pair(Lam(n), Under(r)))


def normal_lam_body(m: Term, nf: Normal(Lam(m))) -> Normal(m):
    return lambda p: lam_body_steps(m, nf, p)


def app_function_steps(m: Term, n: Term, nf: Normal(App(m, n)), p: Exists[Term, lambda tp: Step[m, tp]]) -> Empty:
    match p:
        case Pair(mp, r):
            return nf(Pair(App(mp, n), App1(r)))


def normal_app_function(m: Term, n: Term, nf: Normal(App(m, n))) -> Normal(m):
    return lambda p: app_function_steps(m, n, nf, p)


def app_argument_steps(m: Term, n: Term, nf: Normal(App(m, n)), p: Exists[Term, lambda tp: Step[n, tp]]) -> Empty:
    match p:
        case Pair(np, r):
            return nf(Pair(App(m, np), App2(r)))


def normal_app_argument(m: Term, n: Term, nf: Normal(App(m, n))) -> Normal(n):
    return lambda p: app_argument_steps(m, n, nf, p)


def neutral_app_steps(
    m: Term, n: Term, not_lam: NotLam(m), nf_m: Normal(m), nf_n: Normal(n), p: Exists[Term, lambda tp: Step[App(m, n), tp]]
) -> Empty:
    match m, p:
        case (Lam(b), Pair(_, Beta())):
            return not_lam(b)(Refl())
        case (_, Pair(_, App1(r))):
            match step_target(m, r):
                case Pair(k, Refl()):
                    return nf_m(Pair(k, r))
        case (_, Pair(_, App2(r))):
            match step_target(n, r):
                case Pair(k, Refl()):
                    return nf_n(Pair(k, r))


def normal_neutral_app(m: Term, n: Term, not_lam: NotLam(m), nf_m: Normal(m), nf_n: Normal(n)) -> Normal(App(m, n)):
    """An application of a normal term that is not a function to a normal term is normal."""
    return lambda p: neutral_app_steps(m, n, not_lam, nf_m, nf_n, p)


def is_normal(m: Term) -> Dec[Normal(m)]:
    """Whether ``m`` has no redex, with the proof either way."""
    match m:
        case Var(x):
            return Yes(lambda p: no_step_from_var(x, p))
        case Lam(b):
            match is_normal(b):
                case Yes(nf):
                    return Yes(normal_lam(b, nf))
                case No(moves):
                    return No(lambda nf: moves(normal_lam_body(b, nf)))
        case App(Lam(b), a):
            return No(lambda nf: nf(Pair(subst1(b, a), Beta())))
        case App(Var(x), a):
            match is_normal(a):
                case Yes(nf):
                    return Yes(normal_neutral_app(
                        Var(x), a, lambda p: lambda e: var_not_lam(x, p, e), lambda p: no_step_from_var(x, p), nf
                    ))
                case No(moves):
                    return No(lambda nf: moves(normal_app_argument(Var(x), a, nf)))
        case App(App(g, b), a):
            match is_normal(App(g, b)), is_normal(a):
                case (Yes(nf_f), Yes(nf_a)):
                    return Yes(normal_neutral_app(App(g, b), a, lambda p: lambda e: app_not_lam(g, b, p, e), nf_f, nf_a))
                case (No(moves), _):
                    return No(lambda nf: moves(normal_app_function(App(g, b), a, nf)))
                case (Yes(_), No(moves)):
                    return No(lambda nf: moves(normal_app_argument(App(g, b), a, nf)))


def normal_form_at(n: Nat, m: Term) -> Maybe[Term]:
    """``m`` developed ``n`` times, if that is normal."""
    match is_normal(develop_iter(n, m)):
        case Yes(_):
            return Just(develop_iter(n, m))
        case No(_):
            return Nothing()


def normal_form_at_sound(n: Nat, m: Term, v: Term, e: Eq[normal_form_at(n, m), Just(v)]) -> And[Steps[m, v], Normal(v)]:
    """An answer is a normal form of the term."""
    match is_normal(develop_iter(n, m)):
        case Yes(nf):
            match e:
                case Refl():
                    return Both(iterate_reduces(n, m), nf)
        case No(_):
            return impossible(e)


def normal_form_at_success(n: Nat, m: Term, nf: Normal(develop_iter(n, m))) -> Eq[normal_form_at(n, m), Just(develop_iter(n, m))]:
    match is_normal(develop_iter(n, m)):
        case Yes(_):
            return Refl()
        case No(moves):
            return absurd(moves(nf))


def normal_form_at_reject(n: Nat, m: Term, moves: Not[Normal(develop_iter(n, m))]) -> Eq[normal_form_at(n, m), Nothing()]:
    match is_normal(develop_iter(n, m)):
        case Yes(nf):
            return absurd(moves(nf))
        case No(_):
            return Refl()


def normal_form_at_complete(m: Term, v: Term, r: Steps[m, v], nf: Normal(v)) -> Exists[Nat, lambda n: Eq[normal_form_at(n, m), Just(v)]]:
    """A term with a normal form: some number of developments answers with it."""
    match development_normalizes(m, r, nf):
        case Pair(n, eq):
            return Pair(n, trans(normal_form_at_success(n, m, subst(lambda x: Normal(x), sym(eq), nf)), cong(Just, eq)))
