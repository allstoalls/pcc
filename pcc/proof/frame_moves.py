"""A generator body that moves its locals itself leaves them as one call for each does.

A word is 0 or an object. While a generator is suspended a cell of its frame
owns the value of a local or an operand, and while its body runs a slot does.
``py_gen_frame_move`` and ``py_gen_frame_take`` give one of them to the other
side: ``moved`` and ``taken`` have the new words and the references let go of.
A slot that does not own its value lends it, and the call makes a copy.

``same_cells``: where every cell is empty and every slot owns its value or has
none, the calls put the words of the slots into the cells, empty the slots and
let go of nothing, which is what the body does in one go. ``same_slots`` says
it of the way back. ``owners_stay``: there are as many references to each
object as before. The compiled code asks exactly that before it moves anything
(``may_move``), and otherwise makes the calls.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.prelude import And, Both, Eq, Refl, band, bor
from pcc.proof.runtime import Bool, Data, Nat, rewrite
from pcc.proof.set_words import times


class Pair(Data):
    pass


@dataclass(frozen=True)
class Place(Pair):
    """The cell of an entry, its slot, and whether the slot owns its value."""

    cell: Nat
    slot: Nat
    owns: Bool


def moved(place: Pair) -> And[Pair, list[Nat]]:
    """``py_gen_frame_move``."""
    match place:
        case Place(cell, slot, owns):
            if owns:
                return Both(Place(slot, 0, False), [] if cell == 0 else [cell])
            if band(slot == 0, cell == 0):
                return Both(Place(cell, slot, False), [])
            return Both(Place(slot, slot, False), [] if cell == 0 else [cell])


def by_calls(places: list[Pair]) -> And[list[Pair], list[Nat]]:
    match places:
        case []:
            return Both([], [])
        case [first, *rest]:
            match moved(first):
                case Both(place, gone):
                    match by_calls(rest):
                        case Both(others, more):
                            return Both([place, *others], [*gone, *more])


def in_one_go(places: list[Pair]) -> list[Pair]:
    """What the body does: every cell gets the word of its slot, which is empty then."""
    match places:
        case []:
            return []
        case [Place(_, slot, _), *rest]:
            return [Place(slot, 0, False), *in_one_go(rest)]


def may_move(places: list[Pair]) -> Bool:
    """What the compiled code asks first."""
    match places:
        case []:
            return True
        case [Place(cell, slot, owns), *rest]:
            return band(band(cell == 0, bor(owns, slot == 0)), may_move(rest))


def both_true(one: Bool, other: Bool, yes: Eq[band(one, other), True]) -> And[Eq[one, True], Eq[other, True]]:
    match one, other:
        case (True, True):
            return Both(Refl(), Refl())


def one_moves(cell: Nat, slot: Nat, owns: Bool, asked: Eq[band(cell == 0, bor(owns, slot == 0)), True]) -> Eq[
        moved(Place(cell, slot, owns)), Both(Place(slot, 0, False), [])]:
    match both_true(cell == 0, bor(owns, slot == 0), asked):
        case Both(empty, lent):
            match owns:
                case True:
                    return rewrite(empty, Refl())
                case False:
                    return rewrite(lent, rewrite(empty, rewrite(nat_eq_true(cell, 0, empty), rewrite(nat_eq_true(slot, 0, lent), Refl()))))


def same_cells(places: list[Pair], asked: Eq[may_move(places), True]) -> Eq[by_calls(places), Both(in_one_go(places), [])]:
    match places:
        case []:
            return Refl()
        case [Place(cell, slot, owns), *rest]:
            match both_true(band(cell == 0, bor(owns, slot == 0)), may_move(rest), asked):
                case Both(first, others):
                    return rewrite(one_moves(cell, slot, owns, first), rewrite(same_cells(rest, others), Refl()))


def taken(cell: Nat) -> And[Nat, Nat]:
    """``py_gen_frame_take``: the cell then, and the word for the slot."""
    return Both(0, cell)


def taken_by_calls(cells: list[Nat]) -> And[list[Nat], list[Nat]]:
    match cells:
        case []:
            return Both([], [])
        case [first, *rest]:
            match taken(first):
                case Both(cell, slot):
                    match taken_by_calls(rest):
                        case Both(others, slots):
                            return Both([cell, *others], [slot, *slots])


def empty(cells: list[Nat]) -> list[Nat]:
    match cells:
        case []:
            return []
        case [_, *rest]:
            return [0, *empty(rest)]


def same_slots(cells: list[Nat]) -> Eq[taken_by_calls(cells), Both(empty(cells), cells)]:
    match cells:
        case []:
            return Refl()
        case [_, *rest]:
            return rewrite(same_slots(rest), Refl())


def owned(place: Pair) -> list[Nat]:
    """The references of an entry: that of its cell and that of a slot that owns its value."""
    match place:
        case Place(cell, slot, owns):
            return [cell, slot] if owns else [cell]


def references(places: list[Pair], thing: Nat) -> Nat:
    match places:
        case []:
            return 0
        case [first, *rest]:
            return times(thing, owned(first)) + references(rest, thing)


def one_owner_stays(cell: Nat, slot: Nat, owns: Bool, thing: Nat, real: Eq[thing == 0, False],
                    asked: Eq[band(cell == 0, bor(owns, slot == 0)), True]) -> Eq[
        times(thing, [slot]), times(thing, owned(Place(cell, slot, owns)))]:
    match both_true(cell == 0, bor(owns, slot == 0), asked):
        case Both(empty, lent):
            match owns:
                case True:
                    return rewrite(nat_eq_true(cell, 0, empty), rewrite(real, Refl()))
                case False:
                    return rewrite(nat_eq_true(cell, 0, empty), rewrite(nat_eq_true(slot, 0, lent), Refl()))


def owners_stay(places: list[Pair], thing: Nat, real: Eq[thing == 0, False], asked: Eq[may_move(places), True]) -> Eq[
        references(in_one_go(places), thing), references(places, thing)]:
    match places:
        case []:
            return Refl()
        case [Place(cell, slot, owns), *rest]:
            match both_true(band(cell == 0, bor(owns, slot == 0)), may_move(rest), asked):
                case Both(first, others):
                    return rewrite(one_owner_stays(cell, slot, owns, thing, real, first),
                                   rewrite(owners_stay(rest, thing, real, others), Refl()))
