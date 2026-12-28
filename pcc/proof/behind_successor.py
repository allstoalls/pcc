"""A value stays what it was when an edge goes past the block that computes it.

Jump threading sends the edge ``pred -> block`` to ``other``, the successor
that ``block`` would have chosen for it. The values that ``block`` computes
are used behind its other successor only (``behind``). ``still_there``: take
any walk from the entry that uses the old edges and the new one, and ends at
such a use. The last time it was in ``block``, or went past it on the new
edge, it was in ``block`` and left it for that successor. So the value used is
of the last time that the walk before the change was in ``block`` too: that
walk goes through ``block`` where this one goes past it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, nat_eq_refl, nat_eq_true
from pcc.proof.behind_successor_source import Block, Blocks, Name, Names, NoBlock, NoName, alone, before, behind, first, is_behind
from pcc.proof.collector_refinement import look
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Nat, impossible


class Walk(Data):
    """How a run got to a block."""


@dataclass(frozen=True)
class Begin(Walk):
    """At the entry."""


@dataclass(frozen=True)
class Go(Walk):
    """From ``source`` to ``place``, on the new edge if ``past``."""

    earlier: Walk
    source: Nat
    place: Nat
    past: Bool


def end(walk: Walk, entry: Nat) -> Nat:
    match walk:
        case Begin():
            return entry
        case Go(_, _, place, _):
            return place


def has(names: Names, one: Nat) -> Bool:
    match names:
        case NoName():
            return False
        case Name(name, others):
            return True if name == one else has(others, one)


def taken(blocks: Blocks, walk: Walk, entry: Nat, pred: Nat, block: Nat, other: Nat) -> Bool:
    """Each step is an edge of the old graph or the new one."""
    match walk:
        case Begin():
            return True
        case Go(earlier, source, place, past):
            return end(earlier, entry) == source and (
                (source == pred and (place == other and has(before(blocks, place), block)) if past else has(before(blocks, place), source))
                and taken(blocks, earlier, entry, pred, block, other)
            )


def left_for(walk: Walk, block: Nat, successor: Nat) -> Bool:
    """The last time in ``block``, or past it, the walk was in it and went on to ``successor``."""
    match walk:
        case Begin():
            return False
        case Go(earlier, source, place, past):
            return False if past else (place == successor if source == block else left_for(earlier, block, successor))


def the_one(names: Names, one: Nat, sole: Eq[alone(names), True], there: Eq[has(names, one), True]) -> Eq[first(names), one]:
    match names:
        case NoName():
            return impossible(sole)
        case Name(name, others):
            match others:
                case NoName():
                    match look(name == one):
                        case Inl(same):
                            return nat_eq_true(name, one, same)
                        case Inr(no):
                            nothing = subst(lambda b: Eq[True if b else False, True], no, there)
                            return impossible(nothing)
                case Name(_, _):
                    return impossible(sole)


def further_up(blocks: Blocks, place: Nat, block: Nat, successor: Nat, steps: Nat, no: Eq[place == successor, False],
               there: Eq[behind(blocks, place, block, successor, steps), True]) -> And[
    Eq[alone(before(blocks, place)), True], Eq[behind(blocks, first(before(blocks, place)), block, successor, monus(steps, 1)), True]
]:
    match steps:
        case 0:
            return impossible(there)
        case _:
            up = subst(lambda b: Eq[True if b else (
                False if place == block else alone(before(blocks, place)) and behind(blocks, first(before(blocks, place)), block, successor, steps - 1)
            ), True], no, there)
            match look(place == block):
                case Inl(same):
                    nothing = subst(lambda b: Eq[
                        False if b else alone(before(blocks, place)) and behind(blocks, first(before(blocks, place)), block, successor, steps - 1), True
                    ], same, up)
                    return impossible(nothing)
                case Inr(apart):
                    rest = subst(lambda b: Eq[
                        False if b else alone(before(blocks, place)) and behind(blocks, first(before(blocks, place)), block, successor, steps - 1), True
                    ], apart, up)
                    return Both(
                        band_left(alone(before(blocks, place)), behind(blocks, first(before(blocks, place)), block, successor, steps - 1), rest),
                        band_right(alone(before(blocks, place)), behind(blocks, first(before(blocks, place)), block, successor, steps - 1), rest),
                    )


def not_itself(blocks: Blocks, block: Nat, successor: Nat, steps: Nat, apart: Eq[block == successor, False],
               there: Eq[behind(blocks, block, block, successor, steps), True]) -> Eq[True, False]:
    match steps:
        case 0:
            return impossible(there)
        case _:
            up = subst(lambda b: Eq[True if b else (
                False if block == block else alone(before(blocks, block)) and behind(blocks, first(before(blocks, block)), block, successor, steps - 1)
            ), True], apart, there)
            nothing = subst(lambda b: Eq[
                False if b else alone(before(blocks, block)) and behind(blocks, first(before(blocks, block)), block, successor, steps - 1), True
            ], nat_eq_refl(block), up)
            return impossible(nothing)


def still_there(blocks: Blocks, walk: Walk, entry: Nat, pred: Nat, block: Nat, successor: Nat, other: Nat, steps: Nat,
                ways: Eq[taken(blocks, walk, entry, pred, block, other), True], start: Eq[before(blocks, entry), NoName()],
                sole: Eq[before(blocks, successor), Name(block, NoName())], different: Eq[other == successor, False],
                apart: Eq[block == successor, False], there: Eq[behind(blocks, end(walk, entry), block, successor, steps), True]) -> Eq[
    left_for(walk, block, successor), True
]:
    match walk:
        case Begin():
            match look(entry == successor):
                case Inl(same):
                    itself = subst(lambda n: Eq[before(blocks, n), NoName()], nat_eq_true(entry, successor, same), start)
                    clash = trans(sym(itself), sole)
                    return impossible(clash)
                case Inr(no):
                    match further_up(blocks, entry, block, successor, steps, no, there):
                        case Both(one, _):
                            nothing = subst(lambda names: Eq[alone(names), True], start, one)
                            return impossible(nothing)
        case Go(earlier, source, place, past):
            chosen = band_right(end(earlier, entry) == source, ((source == pred and (place == other and has(before(blocks, place), block))) if past else has(before(blocks, place), source)) and taken(blocks, earlier, entry, pred, block, other), ways)
            joined = nat_eq_true(end(earlier, entry), source, band_left(end(earlier, entry) == source, ((source == pred and (place == other and has(before(blocks, place), block))) if past else has(before(blocks, place), source)) and taken(blocks, earlier, entry, pred, block, other), ways))
            edge: Eq[((source == pred and (place == other and has(before(blocks, place), block))) if past else has(before(blocks, place), source)), True] = band_left(((source == pred and (place == other and has(before(blocks, place), block))) if past else has(before(blocks, place), source)), taken(blocks, earlier, entry, pred, block, other), chosen)
            others = band_right(((source == pred and (place == other and has(before(blocks, place), block))) if past else has(before(blocks, place), source)), taken(blocks, earlier, entry, pred, block, other), chosen)
            match look(place == successor):
                case Inl(arrived):
                    here = nat_eq_true(place, successor, arrived)
                    match past:
                        case True:
                            to_other = nat_eq_true(place, other, band_left(place == other, has(before(blocks, place), block),
                                                                          band_right(source == pred, place == other and has(before(blocks, place), block), edge)))
                            nothing = subst(lambda n: Eq[n == successor, False], sym(to_other), different)
                            clash = trans(sym(arrived), nothing)
                            return impossible(clash)
                        case False:
                            from_block = subst(lambda n: Eq[has(before(blocks, n), source), True], here, edge)
                            only = subst(lambda names: Eq[has(names, source), True], sole, from_block)
                            match look(block == source):
                                case Inl(same):
                                    back = nat_eq_true(block, source, same)
                                    itself = subst(lambda n: Eq[n == block, True], back, nat_eq_refl(block))
                                    return subst(lambda b: Eq[place == successor if b else left_for(earlier, block, successor), True], sym(itself), arrived)
                                case Inr(no):
                                    nothing = subst(lambda b: Eq[True if b else False, True], no, only)
                                    return impossible(nothing)
                case Inr(no):
                    match further_up(blocks, place, block, successor, steps, no, there):
                        case Both(one, up):
                            match past:
                                case True:
                                    through = band_right(place == other, has(before(blocks, place), block),
                                                         band_right(source == pred, place == other and has(before(blocks, place), block), edge))
                                    above = subst(lambda n: Eq[behind(blocks, n, block, successor, monus(steps, 1)), True],
                                                  the_one(before(blocks, place), block, one, through), up)
                                    clash = not_itself(blocks, block, successor, monus(steps, 1), apart, above)
                                    return impossible(clash)
                                case False:
                                    above = subst(lambda n: Eq[behind(blocks, n, block, successor, monus(steps, 1)), True],
                                                  the_one(before(blocks, place), source, one, edge), up)
                                    match look(source == block):
                                        case Inl(same):
                                            again = subst(lambda n: Eq[behind(blocks, n, block, successor, monus(steps, 1)), True], nat_eq_true(source, block, same), above)
                                            clash = not_itself(blocks, block, successor, monus(steps, 1), apart, again)
                                            return impossible(clash)
                                        case Inr(elsewhere):
                                            before_that = still_there(
                                                blocks, earlier, entry, pred, block, successor, other, monus(steps, 1), others, start, sole, different, apart,
                                                subst(lambda n: Eq[behind(blocks, n, block, successor, monus(steps, 1)), True], sym(joined), above))
                                            return subst(lambda b: Eq[place == successor if b else left_for(earlier, block, successor), True], sym(elsewhere), before_that)


def before_change(walk: Walk, block: Nat) -> Walk:
    """The walk that the same run took before the change: through ``block`` where this one goes past it."""
    match walk:
        case Begin():
            return Begin()
        case Go(earlier, source, place, past):
            return Go(Go(before_change(earlier, block), source, block, False), block, place, False) if past else Go(
                before_change(earlier, block), source, place, False)


def the_same_last_time(blocks: Blocks, walk: Walk, entry: Nat, pred: Nat, block: Nat, successor: Nat, other: Nat,
                       ways: Eq[taken(blocks, walk, entry, pred, block, other), True], different: Eq[other == successor, False]) -> Eq[
    left_for(before_change(walk, block), block, successor), left_for(walk, block, successor)
]:
    """Both walks were last in ``block`` before the same step, or neither left it for ``successor``."""
    match walk:
        case Begin():
            return Refl()
        case Go(earlier, source, place, past):
            chosen = band_right(end(earlier, entry) == source, ((source == pred and (place == other and has(before(blocks, place), block))) if past else has(before(blocks, place), source)) and taken(blocks, earlier, entry, pred, block, other), ways)
            match past:
                case True:
                    edge = band_left(source == pred and (place == other and has(before(blocks, place), block)), taken(blocks, earlier, entry, pred, block, other), chosen)
                    to_other = nat_eq_true(place, other, band_left(place == other, has(before(blocks, place), block),
                                                                  band_right(source == pred, place == other and has(before(blocks, place), block), edge)))
                    nothing = subst(lambda n: Eq[n == successor, False], sym(to_other), different)
                    return subst(
                        lambda b: Eq[place == successor if b else left_for(Go(before_change(earlier, block), source, block, False), block, successor), False],
                        sym(nat_eq_refl(block)), nothing)
                case False:
                    match look(source == block):
                        case Inl(same):
                            return subst(lambda b: Eq[place == successor if b else left_for(before_change(earlier, block), block, successor),
                                                      place == successor if b else left_for(earlier, block, successor)], sym(same), Refl())
                        case Inr(no):
                            others = band_right(has(before(blocks, place), source), taken(blocks, earlier, entry, pred, block, other), chosen)
                            return subst(lambda b: Eq[place == successor if b else left_for(before_change(earlier, block), block, successor),
                                                      place == successor if b else left_for(earlier, block, successor)], sym(no),
                                         the_same_last_time(blocks, earlier, entry, pred, block, successor, other, others, different))
