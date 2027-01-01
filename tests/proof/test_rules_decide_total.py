"""Claims about the tower used by the decision of typing."""
from __future__ import annotations

from pcc.proof.session import Session


CLAIMS = '''
from pcc.proof.prelude import List
from pcc.proof.rules_consistent import Less, Within, height
from pcc.proof.rules_decide import in_universes
from pcc.proof.rules_decide_total import Reliable, context_within, height_within, reliable, sort_low
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Tower, ValidWithin, valid_height
from pcc.proof.rules_terms import Sort, Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Fn, Level, Nat, Type, suc


def room_above_a_sort[ctx: List[Term]](n: Nat, i: Nat, a: Term, d: Typed[ctx, Sort(i), a], ok: Within(n, a, d)) -> Less[suc(i), n]:
    return sort_low(n, i, a, d, ok)


def the_height_fits[ctx: List[Term], t: Term](n: Nat, a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d)) -> Small[height(a, d), n]:
    return height_within(n, a, d, ok)


def the_context_fits[ctx: List[Term]](n: Nat, valid: Valid[ctx], fine: ValidWithin(n, valid)) -> Small[valid_height(valid), n]:
    return context_within(n, valid, fine)


def normalization_answers[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low]) -> Reliable(n, in_universes(n, low, tower)):
    return reliable(n, low, tower)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)
