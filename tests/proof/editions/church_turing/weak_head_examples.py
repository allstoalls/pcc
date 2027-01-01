"""Three terms that tell weak head evaluation from normalization.

Python edition of the Agda module ``WeakHeadExamples``.  ``OMEGA`` takes a
weak head step back to itself, so it has no normal form under any strategy.
Under a lambda it is a weak head normal form all the same.  And a term that
throws ``OMEGA`` away has a normal form, which a strategy must find without
asking ``OMEGA`` to end first.
"""

from __future__ import annotations

from church_turing.lambda_de_bruijn import App, Lam, Term, Var
from church_turing.lambda_standardization import eval_from_normal_reduct, loop_no_normal_form
from church_turing.lambda_untyped import Beta, BetaRefl, BetaStep, Normal, Step, Steps, Under
from church_turing.lambda_weak_head import HasWhnfEval, WhBeta, WhStep, has_whnf_eval_from_whnf, whnf_lam
from pcc.proof.prelude import And, Both, Empty, Exists, Pair
from pcc.proof.runtime import Nat, impossible

IDENTITY: Term = Lam(Var(0))
SELF_APP: Term = Lam(App(Var(0), Var(0)))
OMEGA: Term = App(SELF_APP, SELF_APP)


def omega_pass(k: Nat) -> Exists[Term, lambda z: And[WhStep[OMEGA, z], Steps[z, OMEGA]]]:
    """One weak head step takes ``OMEGA`` to itself."""
    return Pair(OMEGA, Both(WhBeta(), BetaRefl()))


def omega_no_normal_form(e: Exists[Term, lambda v: And[Steps[OMEGA, v], Normal(v)]]) -> Empty:
    """The loop uses a weak head step on every pass, so no order of steps reaches a normal form."""
    return loop_no_normal_form(lambda k: OMEGA, lambda k: omega_pass(k), e)


def lambda_omega_terminates_at_head() -> HasWhnfEval(Lam(OMEGA)):
    """A weak head normal form need not be normal."""
    return has_whnf_eval_from_whnf(Lam(OMEGA), whnf_lam(OMEGA))


def lambda_omega_not_normal(nf: Normal(Lam(OMEGA))) -> Empty:
    return nf(Pair(Lam(OMEGA), Under(Beta())))


ERASING_TERM: Term = App(Lam(IDENTITY), OMEGA)


def erasing_term_normalizes() -> Steps[ERASING_TERM, IDENTITY]:
    """The argument that does not end is thrown away."""
    return BetaStep(Beta(), BetaRefl())


def identity_steps(p: Exists[Term, lambda tp: Step[Lam(Var(0)), tp]]) -> Empty:
    match p:
        case Pair(_, Under(r)):
            return impossible(r)


def identity_normal() -> Normal(IDENTITY):
    return lambda p: identity_steps(p)


def erasing_term_head_terminates() -> HasWhnfEval(ERASING_TERM):
    return eval_from_normal_reduct(ERASING_TERM, IDENTITY, erasing_term_normalizes(), identity_normal())
