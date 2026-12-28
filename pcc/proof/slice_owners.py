"""When a slice of a list changes, each owner goes out once or stays, once.

For a slice with step 1, ``each_owner_goes_or_stays`` says that every place of
the old list is in exactly one of three runs: before the slice, in it, whose
owners go out, or behind it, whose owners move. ``each_new_place_once`` says that what
stays, the new items and what moved fill the places of the new list, each
once.

``each_place_is_kept_or_free`` says that exactly the places from the new
length on are cleared.

An extended slice closes its gaps in rounds. ``each_spot_goes_or_stays`` says
that every place from the first gap on is either one that goes out or in one
of the parts that move, once. ``parts_meet`` and ``the_last_part_ends_the_list``
say that the parts lie end to end in the new list, and ``nothing_is_written_over``
that a round writes only below the place that the next one reads. With as many
new items as places, ``the_spots_go`` and ``the_spots_get_items`` say that the
same places lose their owner and get another item, ``the_next_spot_is_higher``
that none does so twice, and ``the_other_end`` that a slice with a negative step has the
same places as the one that is closed for it.

So no owner is lost, none is released that the list still has, and every new
item gets the one that ``shared_run.py`` counts.
"""
from __future__ import annotations

from pcc.proof.arithmetic import add_mul, monus_back, suc_add, suc_mul, zero_add, zero_mul
from pcc.proof.prelude import Eq, Refl, cong, decided, monus, sym, trans
from pcc.proof.runtime import Nat, linear, rewrite
from pcc.proof.set_words import once, times, upto
from pcc.proof.shared_run import next_to_each_other, times_both
from pcc.proof.shared_run_source import both, step_from, step_to
from pcc.proof.slice_owners_source import (
    between, free_from, free_words, fresh_to, fresh_words, gone, last, part_length, part_to, parts, run_length, spot, spots,
    swap_first, swapped, tail, tail_to, tail_words, wanted,
)


# -- a slice with step 1 --------------------------------------------------------

def from_start(place: Nat, first: Nat, second: Nat) -> Eq[times(place, upto(0 + first, second)), times(place, upto(first, second))]:
    return cong(lambda at: times(place, upto(at, second)), zero_add(first))


def three_runs(place: Nat, first: Nat, second: Nat, third: Nat) -> Eq[
    times(place, upto(0, first)) + times(place, upto(first, second)) + times(place, upto(first + second, third)),
    times(place, upto(0, first + second + third))]:
    return linear(next_to_each_other(place, 0, first, second), from_start(place, first, second),
                  next_to_each_other(place, 0, first + second, third), from_start(place, first + second, third))


def all_of_it(length: Nat, lo: Nat, count: Nat, room: Eq[lo + count <= length, True]) -> Eq[
    length, lo + count + monus(monus(length, lo), count)]:
    first = monus_back(length, lo, linear(room))
    return linear(first, monus_back(monus(length, lo), count, linear(room, first)))


def new_length(length: Nat, lo: Nat, count: Nat, fresh: Nat, room: Eq[lo + count <= length, True]) -> Eq[
    run_length(length, count, fresh), lo + fresh + monus(monus(length, lo), count)]:
    return linear(all_of_it(length, lo, count, room), monus_back(length, count, linear(room)))


def each_owner_goes_or_stays(place: Nat, length: Nat, lo: Nat, count: Nat, room: Eq[lo + count <= length, True],
                             within: Eq[place < length, True]) -> Eq[
    times(place, upto(0, lo)) + times(place, gone(length, lo, count)) + times(place, tail(length, lo, count)), 1]:
    whole = all_of_it(length, lo, count, room)
    return trans(three_runs(place, lo, count, monus(monus(length, lo), count)),
        once(place, 0, lo + count + monus(monus(length, lo), count), linear(), linear(within, whole)))


def each_new_place_once(place: Nat, length: Nat, lo: Nat, count: Nat, fresh: Nat, room: Eq[lo + count <= length, True],
                        within: Eq[place < run_length(length, count, fresh), True]) -> Eq[
    times(place, upto(0, lo)) + times(place, upto(fresh_to(lo), fresh_words(fresh)))
    + times(place, upto(tail_to(lo, fresh), tail_words(length, lo, count))), 1]:
    whole = new_length(length, lo, count, fresh, room)
    return trans(three_runs(place, lo, fresh, monus(monus(length, lo), count)),
        once(place, 0, lo + fresh + monus(monus(length, lo), count), linear(), linear(within, whole)))


# -- the places that are free afterwards ----------------------------------------

def the_new_length(length: Nat, count: Nat, fresh: Nat) -> Eq[wanted(length, count, fresh), run_length(length, count, fresh)]:
    return Refl()


def the_new_length_of_steps(length: Nat, count: Nat) -> Eq[wanted(length, count, 0), part_length(length, count)]:
    return linear()


def each_place_is_kept_or_free(place: Nat, length: Nat, new: Nat, shorter: Eq[new <= length, True], within: Eq[place < length, True]) -> Eq[
    times(place, upto(0, new)) + times(place, upto(free_from(length, new), free_words(length, new))), 1]:
    whole = monus_back(length, new, shorter)
    both_runs: Eq[times(place, upto(0, new)) + times(place, upto(new, monus(length, new))), times(place, upto(0, new + monus(length, new)))] = (
        linear(next_to_each_other(place, 0, new, monus(length, new)), from_start(place, new, monus(length, new))))
    return trans(both_runs,
                 once(place, 0, new + monus(length, new), linear(), linear(within, whole)))


# -- an extended slice ----------------------------------------------------------
# Its step is ``less + 1``, so that it is not 0.

def next_spot(lo: Nat, index: Nat, step: Nat) -> Eq[spot(lo, index + 1, step), spot(lo, index, step) + step]:
    return linear(suc_mul(index, step))


def one_round(place: Nat, at: Nat, less: Nat, rest: Nat, others: list[Nat], moved: list[Nat], behind: Eq[
    times(place, others) + times(place, moved), times(place, upto(at + (less + 1), rest))]) -> Eq[
    times(place, [at, *others]) + times(place, both(upto(at + 1, less), moved)), times(place, upto(at, less + 1 + rest))]:
    """One place goes, and the run up to the next one stays."""
    run: Eq[times(place, upto(at + 1, less)) + times(place, upto(at + (less + 1), rest)), times(place, upto(at + 1, less + rest))] = (
        rewrite(sym(suc_add(at, less)), next_to_each_other(place, at + 1, less, rest)))
    return rewrite(suc_add(less, rest), rewrite(times_both(place, upto(at + 1, less), moved),
        decided(place == at,
            lambda same: rewrite(same, linear(behind, run)),
            lambda other: rewrite(other, linear(behind, run)))))


def last_round(place: Nat, at: Nat, rest: Nat) -> Eq[
    times(place, [at]) + times(place, upto(at + 1, rest)), times(place, upto(at, rest + 1))]:
    return decided(place == at, lambda same: rewrite(same, linear()), lambda other: rewrite(other, linear()))


def spot_grows(lo: Nat, index: Nat, more: Nat, step: Nat) -> Eq[spot(lo, index, step) <= spot(lo, index + more, step), True]:
    match more:
        case 0:
            return linear()
        case _:
            return linear(spot_grows(lo, index, more - 1, step), next_spot(lo, index + (more - 1), step))


def words_behind(length: Nat, at: Nat, inside: Eq[at < length, True]) -> Eq[
    monus(monus(length, at), 1) + 1, monus(length, at)]:
    whole = monus_back(length, at, linear(inside))
    return sym(monus_back(monus(length, at), 1, linear(whole, inside)))


def last_spot(place: Nat, length: Nat, at: Nat, inside: Eq[at < length, True]) -> Eq[
    times(place, [at]) + times(place, upto(at + 1, monus(monus(length, at), 1))), times(place, upto(at, monus(length, at)))]:
    return trans(last_round(place, at, monus(monus(length, at), 1)),
                 cong(lambda words: times(place, upto(at, words)), words_behind(length, at, inside)))


def to_the_next(length: Nat, at: Nat, more: Nat, inside: Eq[at + more <= length, True]) -> Eq[
    more + monus(length, at + more), monus(length, at)]:
    return linear(monus_back(length, at + more, inside), monus_back(length, at, linear(inside)))


def goes_or_stays(place: Nat, length: Nat, lo: Nat, index: Nat, behind: Nat, less: Nat,
                  room: Eq[spot(lo, index + behind, less + 1) < length, True]) -> Eq[
    times(place, spots(lo, index, behind + 1, less + 1)) + times(place, parts(length, lo, index, behind, less + 1)),
    times(place, upto(spot(lo, index, less + 1), monus(length, spot(lo, index, less + 1))))]:
    match behind:
        case 0:
            return last_spot(place, length, spot(lo, index, less + 1), room)
        case _:
            following = spot(lo, index, less + 1) + (less + 1)
            moved_on: Eq[spot(lo, index + 1 + (behind - 1), less + 1) < length, True] = rewrite(suc_add(index, behind - 1), room)
            inside: Eq[following <= length, True] = linear(
                moved_on, next_spot(lo, index, less + 1), spot_grows(lo, index + 1, behind - 1, less + 1))
            others: Eq[
                times(place, spots(lo, index + 1, behind, less + 1)) + times(place, parts(length, lo, index + 1, behind - 1, less + 1)),
                times(place, upto(following, monus(length, following)))] = trans(
                    goes_or_stays(place, length, lo, index + 1, behind - 1, less, moved_on),
                    cong(lambda at: times(place, upto(at, monus(length, at))), next_spot(lo, index, less + 1)))
            return trans(
                one_round(place, spot(lo, index, less + 1), less, monus(length, following),
                          spots(lo, index + 1, behind, less + 1), parts(length, lo, index + 1, behind - 1, less + 1), others),
                cong(lambda words: times(place, upto(spot(lo, index, less + 1), words)),
                     to_the_next(length, spot(lo, index, less + 1), less + 1, inside)))


def each_spot_goes_or_stays(place: Nat, length: Nat, lo: Nat, behind: Nat, less: Nat,
                            room: Eq[spot(lo, 0 + behind, less + 1) < length, True], low: Eq[lo <= place, True],
                            within: Eq[place < length, True]) -> Eq[
    times(place, spots(lo, 0, behind + 1, less + 1)) + times(place, parts(length, lo, 0, behind, less + 1)), 1]:
    first: Eq[spot(lo, 0, less + 1), lo] = linear(zero_mul(less + 1))
    whole = monus_back(length, spot(lo, 0, less + 1), linear(low, within, first))
    return trans(goes_or_stays(place, length, lo, 0, behind, less, room),
        once(place, spot(lo, 0, less + 1), monus(length, spot(lo, 0, less + 1)), linear(low, first), linear(within, whole)))


def enough_places(lo: Nat, index: Nat, less: Nat) -> Eq[index <= spot(lo, index, less + 1), True]:
    match index:
        case 0:
            return linear()
        case _:
            return linear(enough_places(lo, index - 1, less), next_spot(lo, index - 1, less + 1))


def parts_meet(lo: Nat, index: Nat, less: Nat) -> Eq[
    part_to(lo, index + 1, less + 1), part_to(lo, index, less + 1) + between(less + 1)]:
    """A part goes where the one before it ends."""
    return linear(next_spot(lo, index, less + 1), monus_back(spot(lo, index, less + 1), index, enough_places(lo, index, less)),
                  monus_back(spot(lo, index + 1, less + 1), index + 1, enough_places(lo, index + 1, less)))


def the_first_part_follows_what_stays(lo: Nat, less: Nat) -> Eq[part_to(lo, 0, less + 1), lo]:
    return linear(zero_mul(less + 1))


def the_last_part_ends_the_list(length: Nat, lo: Nat, behind: Nat, less: Nat, room: Eq[spot(lo, behind, less + 1) < length, True]) -> Eq[
    part_to(lo, behind, less + 1) + last(length, lo, behind, less + 1), part_length(length, behind + 1)]:
    enough = enough_places(lo, behind, less)
    return linear(monus_back(spot(lo, behind, less + 1), behind, enough),
                  words_behind(length, spot(lo, behind, less + 1), room),
                  monus_back(length, spot(lo, behind, less + 1), linear(room)),
                  monus_back(length, behind + 1, linear(room, enough)))


def nothing_is_written_over(lo: Nat, index: Nat, less: Nat) -> Eq[
    part_to(lo, index, less + 1) + between(less + 1) <= spot(lo, index + 1, less + 1), True]:
    """What a round writes is below the place that the next one reads."""
    return linear(next_spot(lo, index, less + 1), monus_back(spot(lo, index, less + 1), index, enough_places(lo, index, less)))


# -- as many new items as places ------------------------------------------------

def the_spots_go(lo: Nat, index: Nat, step: Nat) -> Eq[swap_first(lo) + swapped(index, step), spot(lo, index, step)]:
    return Refl()


def the_spots_get_items(lo: Nat, index: Nat, step: Nat) -> Eq[swap_first(lo) + step_to(index, step), spot(lo, index, step)]:
    return Refl()


def each_gets_its_item(index: Nat) -> Eq[step_from(index, 1), index]:
    return linear()


def the_next_spot_is_higher(lo: Nat, index: Nat, less: Nat) -> Eq[spot(lo, index, less + 1) < spot(lo, index + 1, less + 1), True]:
    """So no place gets two items."""
    return linear(next_spot(lo, index, less + 1))


def the_other_end(lo: Nat, index: Nat, behind: Nat, down: Nat) -> Eq[
    spot(lo, index, down) + behind * down, spot(lo, index + behind, down)]:
    """Going down by ``down`` from the last place, the one that has ``behind``
    before it is the one that going up from ``lo`` reaches as number ``index``."""
    return linear(add_mul(index, behind, down))
