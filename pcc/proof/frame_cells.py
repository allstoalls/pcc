"""Each cell of a new generator's frame is filled once.

``the_word_comes_back``: py_gen_make reads the three numbers that the codegen
packed. ``each_cell_once``: every cell of the frame gets an argument, None or
NULL, and only once, so a cell with an argument keeps the owner that
``shared_run.py`` counts for it. ``only_cells_of_the_object``: the frame says
that it has the cells that the object has room for. ``a_local_is_unbound`` and
``an_operand_is_empty`` say what the others hold; neither owns anything.
"""
from __future__ import annotations

from pcc.proof.arithmetic import monus_back
from pcc.proof.frame_cells_source import (
    argument_cells, bound_of, count_of, given_of, in_a_local, in_an_operand, length, local_cells, operand_cells, room, shape,
)
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import And, Both, Eq, Refl, cong, monus, trans
from pcc.proof.runtime import Nat, linear
from pcc.proof.set_words import once, times, upto
from pcc.proof.slice_owners import three_runs


def the_word_comes_back(given: Nat, bound: Nat, count: Nat, small: Eq[given < 1048576, True], low: Eq[bound < 1048576, True]) -> And[
    Eq[given_of(shape(given, bound, count)), given],
    And[Eq[bound_of(shape(given, bound, count)), bound], Eq[count_of(shape(given, bound, count)), count]]]:
    last = division_unique(shape(given, bound, count), 1048576, bound + 1048576 * count, given, linear(), small, linear())
    middle = division_unique(shape(given, bound, count) // 1048576, 1048576, count, bound, linear(last.left), low, linear())
    high = division_unique(shape(given, bound, count), 1099511627776, count, given + 1048576 * bound, linear(), linear(small, low), linear())
    return Both(last.right, Both(middle.right, high.left))


def all_cells(given: Nat, bound: Nat, count: Nat, first: Eq[given <= bound, True], second: Eq[bound <= count, True]) -> Eq[
    given + monus(bound, given) + monus(count, bound), count]:
    return linear(monus_back(bound, given, first), monus_back(count, bound, second))


def each_cell_once(place: Nat, given: Nat, bound: Nat, count: Nat, first: Eq[given <= bound, True], second: Eq[bound <= count, True],
                   within: Eq[place < length(given, bound, count), True]) -> Eq[
    times(place, argument_cells(given, bound, count)) + times(place, local_cells(given, bound, count))
    + times(place, operand_cells(given, bound, count)), 1]:
    behind: Eq[given + monus(bound, given), bound] = linear(monus_back(bound, given, first))
    whole: Eq[times(place, upto(0, given)) + times(place, upto(given, monus(bound, given))) + times(place, upto(bound, monus(count, bound))),
              times(place, upto(0, given + monus(bound, given) + monus(count, bound)))] = linear(
        three_runs(place, given, monus(bound, given), monus(count, bound)),
        cong(lambda at: times(place, upto(at, monus(count, bound))), behind))
    return trans(whole, once(place, 0, given + monus(bound, given) + monus(count, bound), linear(),
                             linear(within, all_cells(given, bound, count, first, second))))


def only_cells_of_the_object(given: Nat, bound: Nat, count: Nat) -> Eq[length(given, bound, count), room(given, bound, count)]:
    return Refl()


def a_local_is_unbound() -> Eq[in_a_local(), 1]:
    return Refl()


def an_operand_is_empty() -> Eq[in_an_operand(), 0]:
    return Refl()
