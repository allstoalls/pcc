"""More pairs have to make a real gain easier to show, and a false one no easier."""
from fractions import Fraction
import random
from statistics import median

import pytest

from scripts import paired_verdict as rule
from scripts.pcc_optimization_trials import _score


def share(verdict, pairs, change, policy, *, noise=.02, trials=1500):
    """How often a true change earns this verdict when every launch varies."""
    rng = random.Random(pairs)
    found = 0
    for _ in range(trials):
        rows = [dict(base=dict(s=rng.gauss(1, noise)), control=dict(s=rng.gauss(1, noise)),
                     trial=dict(s=(1 + change) * rng.gauss(1, noise))) for _ in range(pairs)]
        found += _score(rows, "s", policy)["verdict"] == verdict
    return found / trials


def test_five_pairs_decide_exactly_as_before():
    rng = random.Random(1)
    for pairs in range(1, 6):
        assert rule.required_wins(pairs) == rule.required_wins(pairs, rule.WORST_PAIR)
        for _ in range(50):
            changes = [rng.gauss(0, 3) for _ in range(pairs)]
            shift = median(changes)
            assert rule.noise_floor(shift, changes) == max(map(abs, changes)) == rule.noise_floor(
                shift, changes, rule.WORST_PAIR)


def test_more_pairs_find_a_real_gain_that_the_worst_pair_hides():
    counts = (5, 7, 10, 20, 40)
    now = [share("gain", n, -.05, rule.POLICY) for n in counts]
    before = [share("gain", n, -.05, rule.WORST_PAIR) for n in counts]
    assert now[0] == before[0] and .55 < now[0] < .70
    assert now == sorted(now) and now[2] > .88 and now[-1] > .99
    assert before == sorted(before, reverse=True) and before[-1] < .12
    # A gain within one launch's noise is out of reach for five pairs, never for many.
    assert share("gain", 5, -.02, rule.POLICY) < .2 < .7 < share("gain", 60, -.02, rule.POLICY, trials=400)


@pytest.mark.parametrize("verdict", ["gain", "loss"])
def test_unchanged_code_is_called_changed_no_more_often_than_with_five_pairs(verdict):
    for pairs in (5, 6, 9, 20, 40):
        assert share(verdict, pairs, 0, rule.POLICY, trials=6000) < .013


def test_every_pair_count_keeps_the_risks_of_five():
    for pairs in range(5, 200):
        rank, step = rule._rank(pairs)
        assert rule._at_most(pairs, rank - 1) <= Fraction(1, 32) < rule._at_most(pairs, rank)
        assert 0 <= step < 1 and 2 * rank < pairs
        wins = rule.required_wins(pairs)
        assert rule._at_most(pairs, pairs - wins) <= Fraction(3, 16) < rule._at_most(pairs, pairs - wins + 1)
        assert pairs < 2 * wins <= 2 * rule.required_wins(pairs, rule.WORST_PAIR)
    assert [rule.required_wins(n) for n in (5, 6, 9, 10, 20, 40)] == [4, 5, 7, 7, 13, 24]


def test_one_wild_pair_of_many_no_longer_sets_the_floor():
    calm = [-1, 1, -2, 2, 0, 1, -1, 2, -2, 0, 1, -1]
    assert rule.noise_floor(0, [*calm, 60]) < 3
    assert rule.noise_floor(0, [*calm, 60], rule.WORST_PAIR) == 60
    # A control that really moved still does.
    assert rule.noise_floor(9, [9 + x for x in calm]) >= 9


def test_ties_support_neither_side():
    assert rule.decide(5, 1, 5, 4, 0) == "gain"
    assert rule.decide(-5, 1, 5, 0, 4) == "loss"
    assert rule.decide(5, 1, 5, 3, 0) == rule.decide(1, 1, 5, 5, 0) == "inconclusive"


def test_an_unknown_policy_is_not_guessed():
    assert rule.policy_of({}) is rule.WORST_PAIR
    assert rule.policy_of(dict(verdict_policy=rule.POLICY)) == rule.POLICY
    with pytest.raises(ValueError, match="policy"):
        rule.policy_of(dict(verdict_policy="best-pair"))
