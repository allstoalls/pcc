"""Normal forms and completeness of quick inference."""
from __future__ import annotations

from pcc.proof.session import Session

CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.rules_check import settle
from pcc.proof.rules_fits import Fits, Small
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_quick import does_fit
from pcc.proof.rules_quick_complete import normal_fits_yes, rounds, settle_enough, yes_fits
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Nat


def enough_rounds(t: Term, k: Term, run: Pars[t, k], normal: Normal[k], fuel: Nat, ok: Small[rounds(run), fuel]) -> Eq[settle(fuel, t), k]:
    return settle_enough(t, k, run, normal, fuel, ok)


def accepts_normal(k: Term, j: Term, hk: Normal[k], hj: Normal[j], fits: Fits[k, j]) -> Eq[does_fit(k, j), True]:
    return normal_fits_yes(k, j, hk, hj, fits)


def accepts_only_fits(k: Term, j: Term, yes: Eq[does_fit(k, j), True]) -> Fits[k, j]:
    return yes_fits(k, j, yes)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)
