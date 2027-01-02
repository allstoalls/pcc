"""What a performance change has to be worth, before it is tried and after.

A count of instructions resolves a change of a few hundredths of a percent,
and enough pairs resolve almost anything. That shows a change is real, not
that it is worth its code, its review and its share of the machine.
"""
from __future__ import annotations

import math

# The smallest gain that counts, in percent of the declared metric.
OPERATION_PCT = 10  # time of one operation or one algorithm measured alone
PROGRAM_PCT = 3  # time of a whole program, worker or build, where a host is this noisy
COUNT_PCT = 1  # retired instructions of whole programs, the floor of the instruction check


def reaches(before, after, percent):
    """Compare the costs directly. 100 * (1 - 90 / 100) falls just below 10."""
    return 100 * (before - after) >= percent * before


def ceiling(share_pct, removable_pct):
    """The most a change can save: what its owner costs, and how much of that can go."""
    for value in (share_pct, removable_pct):
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= 100:
            raise ValueError("a share and its removable part are percentages above 0")
    return share_pct * removable_pct / 100
