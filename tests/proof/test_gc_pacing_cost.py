"""What the automatic full collections meet, against what was tracked: the proof and the runtime's rule."""

from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import gc_pacing_cost, generations_source
from pcc.proof.generations_source import based, due, pended
from pcc.proof.session import CheckError, Session

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.gc_pacing_cost import (
    Poll, Round, a_full_collection_is_paid, a_quarter_has_come, all_paid, all_taken_in, came, collections, come_is_tracked, honest,
    kept_by_young, last, level, made_young_again, met, met_is_paid, rejoined_is_fewer, tracked_since,
)
from pcc.proof.generations_source import Step, due, pended, rejoined
from pcc.proof.lists import length
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Int, Nat


def a_full_one_waits_for_a_quarter(young: Int, middle: Int, pending: Int, quarter: Int, first: Int, second: Int,
                                   full: Eq[due(young, middle, pending, quarter, first, second), 2]) -> Eq[quarter <= pending, True]:
    return a_quarter_has_come(young, middle, pending, quarter, first, second, full)


def five_for_each_that_came(base: Int, after_full: Int, quarter: Int, tracked: Int, below: Eq[base <= after_full, True],
                            floor: Eq[after_full <= 4 * quarter + 3, True], enough: Eq[quarter <= pended(base, tracked), True]) -> Eq[
        tracked <= 5 * pended(base, tracked) + 3, True]:
    return met_is_paid(base, after_full, quarter, tracked, below, floor, enough)


def deaths_add_nothing(base: Int, before: Int, come: Int, polls: list[Poll], so_far: Eq[before - base <= come, True],
                       some: Eq[0 <= come, True], fair: Eq[honest(before, polls), True]) -> Eq[
        last(before, polls) - level(base, polls) <= come + tracked_since(polls), True]:
    return come_is_tracked(base, before, come, polls, so_far, some, fair)


def one_full_collection(
        after_full: Int, quarter: Int, polls: list[Poll], grown: Int, tracked: Int, young: Int, middle: Int, first: Int, second: Int,
        floor: Eq[after_full <= 4 * quarter + 3, True], fair: Eq[honest(after_full, polls), True], some: Eq[0 <= grown, True],
        near: Eq[tracked <= last(after_full, polls) + grown, True],
        full: Eq[due(young, middle, pended(level(after_full, polls), tracked), quarter, first, second), 2]) -> Eq[
        tracked <= 5 * (tracked_since(polls) + grown) + 3, True]:
    return a_full_collection_is_paid(after_full, quarter, polls, grown, tracked, young, middle, first, second, floor, fair, some, near, full)


def the_whole_run(rounds: list[Round]) -> Eq[met(rounds) <= 5 * came(rounds) + 3 * collections(rounds), True]:
    return all_paid(rounds)


def no_more_than_remembered(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], middle: list[Nat]) -> Eq[
        length(rejoined(cell, large, tracked, middle)) <= length(middle), True]:
    return rejoined_is_fewer(cell, large, tracked, middle)


def each_kept_address_once(full: Bool, middle: list[Nat], steps: list[Step]) -> Eq[
        all_taken_in(full, middle, steps) <= length(middle) + kept_by_young(steps), True]:
    return made_young_again(full, middle, steps)
'''


def test_the_theorems_bound_what_the_collections_meet():
    Session()._check_source("<claim>", "claim", CLAIM)


#: Bounds that do not hold, and honesty that is not asked for: the proofs must fail.
MUTANTS = {
    "four for each object that came": ("        tracked <= 5 * pended(base, tracked) + 3, True]:", "        tracked <= 4 * pended(base, tracked) + 3, True]:"),
    "and two besides": ("        tracked <= 5 * pended(base, tracked) + 3, True]:", "        tracked <= 5 * pended(base, tracked) + 2, True]:"),
    "a quarter may lose anything": ("floor: Eq[after_full <= 4 * quarter + 3, True], enough:", "floor: Eq[0 <= quarter, True], enough:"),
    "objects may come unseen": (
        "            return 0 <= grown and (tracked <= before + grown and honest(tracked, rest))",
        "            return 0 <= grown and (0 <= tracked and honest(tracked, rest))",
    ),
    "a middle collection keeps the list": (
        "            return 0 if full else length(middle)", "            return length(middle)",
    ),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_bound_that_does_not_hold_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(gc_pacing_cost.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))


def test_without_the_quarter_the_bound_is_not_proved():
    """A runtime whose full collections wait for the thresholds alone does not inhabit the theorem."""
    text = Path(generations_source.__file__).read_text("utf-8")
    old = "return 2 if threshold2 < middle_runs and quarter <= pending else"
    assert text.count(old) == 1
    session = Session()
    session._check_source("<no quarter>", "pcc.proof.generations_source", text.replace(old, "return 2 if threshold2 < middle_runs else"))
    with pytest.raises(CheckError) as error:
        session.load("pcc.proof.gc_pacing_cost")
    assert Path(error.value.path).name == "gc_pacing_cost.py"


# -- the rule as the runtime applies it --------------------------------------


def collect(changes, threshold0=2000, threshold1=10, threshold2=10, quarter_rule=True):
    """The counters of ``_gc_maybe_auto_collect`` over a run in which a full collection ends where it begins.

    The thresholds are the runtime's own, ``py_gc_threshold0`` to ``2``, which are CPython's.

    ``changes`` are those of the tracked population: above zero for objects
    that were tracked, below for those that died. Returns the populations that
    the full collections met and how many objects were tracked.
    """
    tracked = after_full = base = after_collect = young_runs = middle_runs = came = 0
    met = []
    for change in changes:
        tracked = max(0, tracked + change)
        came += max(change, 0)
        if tracked - after_collect < threshold0:
            continue
        pending, base = pended(base, tracked), based(base, tracked)
        kind = due(young_runs, middle_runs, pending, after_full // 4 if quarter_rule else 0, threshold1, threshold2)
        if kind == 2:
            met.append(tracked)
            young_runs = middle_runs = 0
            after_full = base = tracked
        elif kind == 1:
            young_runs, middle_runs = 0, middle_runs + 1
        else:
            young_runs += 1
        after_collect = tracked
    return met, came


@pytest.mark.parametrize("seed", range(6))
def test_runs_of_the_rule_stay_under_the_bound(seed):
    chance = random.Random(seed)
    changes = []
    for _ in range(4000):
        # bursts of tracking, and now and then deaths, at times of most of what is there
        changes.append(chance.randrange(1, 3000) if chance.random() < 0.8 else -chance.randrange(1, chance.choice((500, 5000, 50_000))))
    met, came = collect(changes, threshold0=chance.choice((1, 50, 700)), threshold1=chance.choice((0, 3)), threshold2=chance.choice((0, 3)))
    assert len(met) > 2 and sum(met) <= 5 * came + 3 * len(met)


def test_five_is_reached():
    """The last full collection left ``4 q + 3`` objects, ``q`` more come and none dies: the next meets ``5 q + 3``."""
    for q in (0, 1, 7, 1000):
        after_full = 4 * q + 3
        tracked = after_full + q
        assert due(0, 11, pended(after_full, tracked), after_full // 4, 10, 10) == 2
        assert due(0, 11, pended(after_full, tracked - 1), after_full // 4, 10, 10) != 2 or q == 0
        assert tracked == 5 * q + 3


#: What ``gc.get_stats()`` of CPython 3.15.3 gave for its oldest generation on five
#: million lists that all live, thresholds (2000, 10, 10), on 2027-01-01.
CPYTHON_FULL_COLLECTIONS = 10
CPYTHON_FULL_CANDIDATES = 18_336_179


def test_the_model_counts_as_cpython_does():
    met, came = collect([2000] * 2500)
    assert came == 5_000_000 and len(met) == CPYTHON_FULL_COLLECTIONS
    assert abs(sum(met) - CPYTHON_FULL_CANDIDATES) * 20 < CPYTHON_FULL_CANDIDATES
    assert CPYTHON_FULL_CANDIDATES <= 5 * came + 3 * CPYTHON_FULL_COLLECTIONS


def test_the_quarter_is_what_keeps_the_work_linear():
    """With the rule a live object is met a few times however large the heap, and without it more often the larger the heap."""
    for objects, without in ((5_000_000, 9), (20_000_000, 37)):
        grow = [2000] * (objects // 2000)
        met, came = collect(grow)
        assert sum(met) <= 5 * came + 3 * len(met) and sum(met) < 5 * came
        always, _ = collect(grow, quarter_rule=False)
        assert sum(always) > without * came and len(always) > len(met)


#: The host's collector follows the same rule and counts what it meets.
HOST = '''
import gc
import json

gc.collect()
before = gc.get_stats()[2]
kept = []
for i in range(800000):
    kept.append([i])
after = gc.get_stats()[2]
print(json.dumps([after["candidates"] - before["candidates"], after["collections"] - before["collections"], len(kept)]))
'''


def test_the_host_collector_stays_under_the_bound():
    ran = subprocess.run([sys.executable, "-c", HOST], capture_output=True, text=True, timeout=120, check=True)
    candidates, collections, tracked = json.loads(ran.stdout)
    # The lists, the list that keeps them and what the two readings made.
    assert collections >= 2 and tracked < candidates <= 5 * (tracked + 100) + 3 * collections
