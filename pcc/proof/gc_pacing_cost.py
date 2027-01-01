"""What the automatic collections look at, against what was tracked.

A full collection is due only when as much has come to the tracked population
as a quarter of what the last one left: ``due`` and ``pended`` of
``generations_source.py``, the runtime's ``_gc_generation_due`` and
``_gc_full_pending``.

``met_is_paid``: the tracked population that a due full collection meets is at
most five times what has come, and three. ``come_is_tracked``: what has come is
at most what was tracked since the last full collection, whatever died or was
untracked in between. ``a_full_collection_is_paid``: both, for the readings from
one full collection to the next. ``all_paid``: the full collections of a run
meet together at most five objects for each object that was tracked, and three
for each collection.

``rejoined_is_fewer`` and ``made_young_again``: the middle collections make
young again no more addresses than were remembered and the young collections
kept, each of them once, because ``noted`` empties the list.

What is summed is the tracked population that is read when a full collection
becomes due. Premises, not proved here: the readings are those that
``_gc_maybe_auto_collect`` makes, and ``quarter`` is ``after_full // 4``, which
loses at most three.

This is not yet what a full collection admits. The incremental build also
admits objects that were tracked after it began, once a young collection has
looked at them (docs/gc-incremental-cost-proof.md, section 7.1).
``gc_admission_age.py`` counts those: admissions are at most the population at
the start and the tracking events during the build, which with
``a_full_collection_is_paid`` is five times the tracking events before and
during the build, and three. These are counts of objects. Nothing here bounds
time, or what one stop costs.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right
from pcc.proof.generations_source import Begin, Finish, Middle, Step, Young, based, due, noted, pended, rejoined, running
from pcc.proof.lists import length, length_append
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, linear, rewrite


# -- the readings between two full collections -------------------------------


class Poll(Data):
    """One reading of the tracked population by ``_gc_maybe_auto_collect``."""


@dataclass(frozen=True)
class Seen(Poll):
    """``grown`` objects were tracked since the reading before, and ``tracked`` are there now."""

    grown: Int
    tracked: Int


def honest(before: Int, polls: list[Poll]) -> Bool:
    """No population is more than the one before and what was tracked since."""
    match polls:
        case []:
            return True
        case [Seen(grown, tracked), *rest]:
            return 0 <= grown and (tracked <= before + grown and honest(tracked, rest))


def level(base: Int, polls: list[Poll]) -> Int:
    """``pcc_gc_tracked_full_base`` after these readings."""
    match polls:
        case []:
            return base
        case [Seen(_, tracked), *rest]:
            return level(based(base, tracked), rest)


def last(before: Int, polls: list[Poll]) -> Int:
    """The population at the last of these readings."""
    match polls:
        case []:
            return before
        case [Seen(_, tracked), *rest]:
            return last(tracked, rest)


def tracked_since(polls: list[Poll]) -> Int:
    """How many objects were tracked over these readings."""
    match polls:
        case []:
            return 0
        case [Seen(grown, _), *rest]:
            return grown + tracked_since(rest)


# -- what has come is what was tracked ---------------------------------------


def based_below(base: Int, tracked: Int) -> Eq[based(base, tracked) <= base, True]:
    match known(tracked < base):
        case Inl(less):
            return rewrite(less, linear(less))
        case Inr(other):
            return rewrite(other, linear())


def counted_from_level(base: Int, tracked: Int) -> Eq[pended(base, tracked), tracked - based(base, tracked)]:
    """What has come is the population over the level that it is counted from."""
    match known(tracked < base):
        case Inl(less):
            return rewrite(less, linear())
        case Inr(other):
            return rewrite(other, Refl())


def level_falls(base: Int, polls: list[Poll]) -> Eq[level(base, polls) <= base, True]:
    match polls:
        case []:
            return linear()
        case [Seen(_, tracked), *rest]:
            return linear(level_falls(based(base, tracked), rest), based_below(base, tracked))


def since_is_a_count(before: Int, polls: list[Poll], fair: Eq[honest(before, polls), True]) -> Eq[0 <= tracked_since(polls), True]:
    match polls:
        case []:
            return Refl()
        case [Seen(grown, tracked), *rest]:
            some = band_left(0 <= grown, tracked <= before + grown and honest(tracked, rest), fair)
            both = band_right(0 <= grown, tracked <= before + grown and honest(tracked, rest), fair)
            return linear(some, since_is_a_count(tracked, rest, band_right(tracked <= before + grown, honest(tracked, rest), both)))


def one_reading(
        base: Int, before: Int, come: Int, grown: Int, tracked: Int, so_far: Eq[before - base <= come, True],
        some: Eq[0 <= come + grown, True], near: Eq[tracked <= before + grown, True]) -> Eq[
        tracked - based(base, tracked) <= come + grown, True]:
    """Over the level after a reading there is at most what had come and what was tracked since."""
    match known(tracked < base):
        case Inl(less):
            return rewrite(less, linear(some))
        case Inr(other):
            return rewrite(other, linear(so_far, near))


def come_is_tracked(
        base: Int, before: Int, come: Int, polls: list[Poll], so_far: Eq[before - base <= come, True], some: Eq[0 <= come, True],
        fair: Eq[honest(before, polls), True]) -> Eq[last(before, polls) - level(base, polls) <= come + tracked_since(polls), True]:
    """What has come is at most what was tracked since, whatever died in between."""
    match polls:
        case []:
            return linear(so_far)
        case [Seen(grown, tracked), *rest]:
            more = band_left(0 <= grown, tracked <= before + grown and honest(tracked, rest), fair)
            both = band_right(0 <= grown, tracked <= before + grown and honest(tracked, rest), fair)
            near = band_left(tracked <= before + grown, honest(tracked, rest), both)
            later = band_right(tracked <= before + grown, honest(tracked, rest), both)
            return linear(come_is_tracked(
                based(base, tracked), tracked, come + grown, rest,
                one_reading(base, before, come, grown, tracked, so_far, linear(some, more), near), linear(some, more), later,
            ))


# -- a full collection that is due is paid -----------------------------------


def only_two(full: Bool, middle: Bool, it: Eq[2 if full else (1 if middle else 0), 2]) -> Eq[full, True]:
    match full:
        case True:
            return Refl()
        case False:
            match middle:
                case True:
                    return absurd(linear(it))
                case False:
                    return absurd(linear(it))


def a_quarter_has_come(
        young_runs: Int, middle_runs: Int, pending: Int, quarter: Int, threshold1: Int, threshold2: Int,
        full: Eq[due(young_runs, middle_runs, pending, quarter, threshold1, threshold2), 2]) -> Eq[quarter <= pending, True]:
    """A full collection is due only when a quarter of what the last one left has come."""
    return band_right(
        threshold2 < middle_runs, quarter <= pending,
        only_two(threshold2 < middle_runs and quarter <= pending, threshold1 < young_runs, full))


def met_is_paid(
        base: Int, after_full: Int, quarter: Int, tracked: Int, below: Eq[base <= after_full, True],
        floor: Eq[after_full <= 4 * quarter + 3, True], enough: Eq[quarter <= pended(base, tracked), True]) -> Eq[
        tracked <= 5 * pended(base, tracked) + 3, True]:
    """What a due full collection meets is at most five times what has come, and three."""
    return linear(counted_from_level(base, tracked), based_below(base, tracked), below, floor, enough)


def a_full_collection_is_paid(
        after_full: Int, quarter: Int, polls: list[Poll], grown: Int, tracked: Int, young_runs: Int, middle_runs: Int,
        threshold1: Int, threshold2: Int, floor: Eq[after_full <= 4 * quarter + 3, True],
        fair: Eq[honest(after_full, polls), True], some: Eq[0 <= grown, True],
        near: Eq[tracked <= last(after_full, polls) + grown, True],
        full: Eq[due(young_runs, middle_runs, pended(level(after_full, polls), tracked), quarter, threshold1, threshold2), 2]) -> Eq[
        tracked <= 5 * (tracked_since(polls) + grown) + 3, True]:
    """The population that a full collection meets is paid by what was tracked since the one before.

    The one before left ``after_full`` objects. ``polls`` are the readings since,
    and the collection begins at one more reading, of ``tracked`` objects.
    """
    paid = met_is_paid(
        level(after_full, polls), after_full, quarter, tracked, level_falls(after_full, polls), floor,
        a_quarter_has_come(young_runs, middle_runs, pended(level(after_full, polls), tracked), quarter, threshold1, threshold2, full))
    before: Eq[last(after_full, polls) - level(after_full, polls) <= tracked_since(polls), True] = linear(
        come_is_tracked(after_full, after_full, 0, polls, linear(), Refl(), fair))
    come = one_reading(
        level(after_full, polls), last(after_full, polls), tracked_since(polls), grown, tracked, before,
        linear(since_is_a_count(after_full, polls, fair), some), near)
    return linear(paid, come, counted_from_level(level(after_full, polls), tracked))


# -- all the full collections of a run ---------------------------------------


class Round(Data):
    """The readings from one full collection to the next."""


@dataclass(frozen=True)
class Until(Round):
    """What the premises of ``a_full_collection_is_paid`` say, for one full collection."""

    after_full: Int
    quarter: Int
    polls: list[Poll]
    grown: Int
    tracked: Int
    young_runs: Int
    middle_runs: Int
    threshold1: Int
    threshold2: Int
    floor: Eq[after_full <= 4 * quarter + 3, True]
    fair: Eq[honest(after_full, polls), True]
    some: Eq[0 <= grown, True]
    near: Eq[tracked <= last(after_full, polls) + grown, True]
    full: Eq[due(young_runs, middle_runs, pended(level(after_full, polls), tracked), quarter, threshold1, threshold2), 2]


def met(rounds: list[Round]) -> Int:
    """The populations that the full collections met, together."""
    match rounds:
        case []:
            return 0
        case [Until(_, _, _, _, tracked, _, _, _, _, _, _, _, _, _), *rest]:
            return tracked + met(rest)


def came(rounds: list[Round]) -> Int:
    """The objects that were tracked over all the rounds."""
    match rounds:
        case []:
            return 0
        case [Until(_, _, polls, grown, _, _, _, _, _, _, _, _, _, _), *rest]:
            return tracked_since(polls) + grown + came(rest)


def collections(rounds: list[Round]) -> Int:
    match rounds:
        case []:
            return 0
        case [_, *rest]:
            return 1 + collections(rest)


def all_paid(rounds: list[Round]) -> Eq[met(rounds) <= 5 * came(rounds) + 3 * collections(rounds), True]:
    """The full collections meet at most five objects for each tracked one, and three for each collection."""
    match rounds:
        case []:
            return Refl()
        case [Until(after_full, quarter, polls, grown, tracked, young_runs, middle_runs, threshold1, threshold2, floor, fair, some, near, full), *rest]:
            return linear(all_paid(rest), a_full_collection_is_paid(
                after_full, quarter, polls, grown, tracked, young_runs, middle_runs, threshold1, threshold2, floor, fair, some, near, full))


# -- the middle collections --------------------------------------------------


def rejoined_is_fewer(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], middle: list[Nat]) -> Eq[
        length(rejoined(cell, large, tracked, middle)) <= length(middle), True]:
    """A middle collection makes young again no more addresses than are remembered."""
    match middle:
        case []:
            return Refl()
        case [address, *rest]:
            match known((cell(address) or large(address)) and tracked(address)):
                case Inl(also):
                    return rewrite(also, linear(rejoined_is_fewer(cell, large, tracked, rest)))
                case Inr(gone):
                    return rewrite(gone, linear(rejoined_is_fewer(cell, large, tracked, rest)))


def taken_in(full: Bool, middle: list[Nat], step: Step) -> Nat:
    """How many remembered addresses the step hands to a middle collection."""
    match step:
        case Young(_):
            return 0
        case Middle():
            return 0 if full else length(middle)
        case Begin():
            return 0
        case Finish():
            return 0


def all_taken_in(full: Bool, middle: list[Nat], steps: list[Step]) -> Nat:
    match steps:
        case []:
            return 0
        case [step, *rest]:
            return taken_in(full, middle, step) + all_taken_in(running(full, step), noted(full, middle, step), rest)


def kept_by_young(steps: list[Step]) -> Nat:
    """How many objects the young collections of these steps kept."""
    match steps:
        case []:
            return 0
        case [Young(kept), *rest]:
            return length(kept) + kept_by_young(rest)
        case [Middle(), *rest]:
            return kept_by_young(rest)
        case [Begin(), *rest]:
            return kept_by_young(rest)
        case [Finish(), *rest]:
            return kept_by_young(rest)


def made_young_again(full: Bool, middle: list[Nat], steps: list[Step]) -> Eq[
        all_taken_in(full, middle, steps) <= length(middle) + kept_by_young(steps), True]:
    """The middle collections take in what was remembered and what the young ones kept, each address once."""
    match steps:
        case []:
            return Refl()
        case [Young(kept), *rest]:
            match full:
                case True:
                    return linear(made_young_again(True, middle, rest))
                case False:
                    return linear(made_young_again(False, noted(False, middle, Young(kept)), rest), length_append(kept, middle))
        case [Middle(), *rest]:
            match full:
                case True:
                    return linear(made_young_again(True, middle, rest))
                case False:
                    return linear(made_young_again(False, [], rest))
        case [Begin(), *rest]:
            return linear(made_young_again(True, [], rest))
        case [Finish(), *rest]:
            return linear(made_young_again(False, middle, rest))
