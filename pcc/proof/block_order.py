"""Each block of a function lies in memory once, and the first one stays the first.

The order is made by trying blocks: a block that has no place yet gets the
next one. Which block is tried when is a guess about the program, and these
theorems hold for every choice. ``at_most_once``: no block gets two places.
``each_one_tried``: a block that is tried has a place in the end, and
``ordered_blocks`` tries every block after its guesses. ``first_stays``: the
block that is tried first keeps the first place.

A jump names its target, and a jump to the block that lies next is left out,
so the program does the same in every such order.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.block_order_source import placed, put
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, subst
from pcc.proof.runtime import Bool, Nat, impossible, linear, rewrite


def times(order: list[Nat], block: Nat) -> Nat:
    """How many places a block has."""
    match order:
        case []:
            return 0
        case [last, *before]:
            return times(before, block) + 1 if last == block else times(before, block)


def tried(tries: list[Nat], block: Nat) -> Bool:
    match tries:
        case []:
            return False
        case [one, *more]:
            return True if one == block else tried(more, block)


def oldest(order: list[Nat]) -> Nat:
    match order:
        case []:
            return 0
        case [last, *before]:
            match before:
                case []:
                    return last
                case _:
                    return oldest(before)


def before_it(before: list[Nat], last: Nat, block: Nat, other: Eq[last == block, False], none: Eq[placed([last, *before], block), False]) -> Eq[
        placed(before, block), False]:
    return subst(lambda same: Eq[True if same else placed(before, block), False], other, none)


def no_place(order: list[Nat], block: Nat, none: Eq[placed(order, block), False]) -> Eq[times(order, block), 0]:
    match order:
        case []:
            return Refl()
        case [last, *before]:
            match known(last == block):
                case Inl(yes):
                    clash = subst(lambda same: Eq[True if same else placed(before, block), False], yes, none)
                    return impossible(clash)
                case Inr(no):
                    return rewrite(no, no_place(before, block, before_it(before, last, block, no, none)))


def at_most_once(order: list[Nat], tries: list[Nat], block: Nat, single: Eq[times(order, block) <= 1, True]) -> Eq[
        times(put(order, tries), block) <= 1, True]:
    match tries:
        case []:
            return single
        case [one, *more]:
            match known(placed(order, one)):
                case Inl(there):
                    return rewrite(there, at_most_once(order, more, block, single))
                case Inr(new):
                    match known(one == block):
                        case Inl(same):
                            none: Eq[placed(order, block), False] = subst(lambda n: Eq[placed(order, n), False], nat_eq_true(one, block, same), new)
                            now: Eq[times([one, *order], block) <= 1, True] = rewrite(same, linear(no_place(order, block, none)))
                            return rewrite(new, at_most_once([one, *order], more, block, now))
                        case Inr(other):
                            still: Eq[times([one, *order], block) <= 1, True] = rewrite(other, single)
                            return rewrite(new, at_most_once([one, *order], more, block, still))


def stays(order: list[Nat], tries: list[Nat], block: Nat, there: Eq[placed(order, block), True]) -> Eq[placed(put(order, tries), block), True]:
    match tries:
        case []:
            return there
        case [one, *more]:
            match known(placed(order, one)):
                case Inl(yes):
                    return rewrite(yes, stays(order, more, block, there))
                case Inr(new):
                    match known(one == block):
                        case Inl(same):
                            now: Eq[placed([one, *order], block), True] = rewrite(same, Refl())
                            return rewrite(new, stays([one, *order], more, block, now))
                        case Inr(other):
                            still: Eq[placed([one, *order], block), True] = rewrite(other, there)
                            return rewrite(new, stays([one, *order], more, block, still))


def each_one_tried(order: list[Nat], tries: list[Nat], block: Nat, asked: Eq[tried(tries, block), True]) -> Eq[
        placed(put(order, tries), block), True]:
    match tries:
        case []:
            return impossible(asked)
        case [one, *more]:
            match known(one == block):
                case Inl(same):
                    here = nat_eq_true(one, block, same)
                    match known(placed(order, one)):
                        case Inl(there):
                            old: Eq[placed(order, block), True] = subst(lambda n: Eq[placed(order, n), True], here, there)
                            return rewrite(there, stays(order, more, block, old))
                        case Inr(new):
                            now: Eq[placed([one, *order], block), True] = rewrite(same, Refl())
                            return rewrite(new, stays([one, *order], more, block, now))
                case Inr(other):
                    later: Eq[tried(more, block), True] = subst(lambda same: Eq[True if same else tried(more, block), True], other, asked)
                    match known(placed(order, one)):
                        case Inl(there):
                            return rewrite(there, each_one_tried(order, more, block, later))
                        case Inr(new):
                            return rewrite(new, each_one_tried([one, *order], more, block, later))


def the_oldest(order: list[Nat], last: Nat, tries: list[Nat]) -> Eq[oldest(put([last, *order], tries)), oldest([last, *order])]:
    match tries:
        case []:
            return Refl()
        case [one, *more]:
            match known(placed([last, *order], one)):
                case Inl(there):
                    return rewrite(there, the_oldest(order, last, more))
                case Inr(new):
                    return rewrite(new, the_oldest([last, *order], one, more))


def first_stays(first: Nat, tries: list[Nat]) -> Eq[oldest(put([], [first, *tries])), first]:
    return the_oldest([], first, tries)
