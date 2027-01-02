"""Decide whether paired measurements show a change, for any number of pairs.

Every trial times a base, a byte-identical control and a candidate in each
pair. The control sets the noise floor. Five pairs have always used its worst
single pair, which is the sign test's interval around the control's true
shift: the chance that all five pairs fall on one side is 1/32 for each end.
More pairs keep that risk and read the interval from further inside the
sorted pairs, so the floor narrows as evidence arrives. The worst pair of
many can only grow, and made a real gain harder to establish the longer it
was measured.

The number of pairs that have to agree keeps the chance of four out of five.
At five pairs both rules are exactly the old ones.
"""
from __future__ import annotations

from fractions import Fraction
import functools
import math

# Recorded in every new report. A report without it was decided by the worst
# pair and four fifths of the pairs. Its receipt is checked by those rules.
POLICY = "control-interval-v1"
WORST_PAIR = None
FLOOR_RISK = Fraction(1, 32)
AGREEMENT_RISK = Fraction(3, 16)


def _at_most(pairs, count):
    """The chance that at most count of the pairs fall on a given side by luck."""
    return Fraction(sum(math.comb(pairs, k) for k in range(count + 1)), 2 ** pairs)


def policy_of(report):
    """The rules a saved report was decided by."""
    policy = report.get("verdict_policy", WORST_PAIR)
    if policy not in (POLICY, WORST_PAIR):
        raise ValueError(f"unknown verdict policy {policy}")
    return policy


@functools.cache
def _rank(pairs):
    """Which sorted pair ends the interval, and how far to go towards the next.

    Hettmansperger and Sheather (1986) interpolate between the two whole ranks
    around the wanted risk. Without that the floor would jump, and seven pairs
    would show less than five.
    """
    rank = 1
    while rank < pairs // 2 and _at_most(pairs, rank) <= FLOOR_RISK:
        rank += 1
    outer, inner = _at_most(pairs, rank - 1), _at_most(pairs, rank)
    if outer >= FLOOR_RISK:
        return rank, 0.0
    part = (FLOOR_RISK - outer) / (inner - outer)
    return rank, float((pairs - rank) * part / (rank + (pairs - 2 * rank) * part))


def noise_floor(shift, changes, policy=POLICY):
    """The largest shift of the unchanged control that its pairs still allow.

    shift is the change between the medians, changes holds one per pair.
    """
    ordered = sorted(changes)
    if policy == WORST_PAIR:
        low, high = ordered[0], ordered[-1]
    else:
        rank, step = _rank(len(ordered))
        low, high = ordered[rank - 1], ordered[-rank]
        if step:
            low += step * (ordered[rank] - low)
            high -= step * (high - ordered[-rank - 1])
    return max(abs(shift), abs(low), abs(high))


@functools.cache
def required_wins(pairs, policy=POLICY):
    """How many pairs have to agree. Ties count for neither side."""
    if policy == WORST_PAIR:
        return (4 * pairs + 4) // 5
    wins = pairs
    while wins > 1 and _at_most(pairs, pairs - wins + 1) <= AGREEMENT_RISK:
        wins -= 1
    return wins


def decide(change, floor, pairs, improved, worsened, policy=POLICY):
    """change is positive for an improvement, in the unit of the floor."""
    needed = required_wins(pairs, policy)
    if change > floor and improved >= needed:
        return "gain"
    if change < -floor and worsened >= needed:
        return "loss"
    return "inconclusive"
