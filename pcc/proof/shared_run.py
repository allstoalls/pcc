"""A shared run gives each place of the new room one item and one owner.

``pcc_gc_share_run`` copies the items of a list or tuple, ``times`` times one
after the other. ``counted_at_once`` says that it leaves the count of an item
as ``times`` calls of pcc_gc_retain_alone do. ``each_place_once`` says that
exactly the ``count * times`` places of the room are written, each once, and
``copy_is_there`` that copy number k of the item at ``index`` is at
``index + count * k``, as in CPython. So there are as many new owners as places,
and none is written over. ``next_to_each_other`` is for the callers that put
one run behind another one or behind the items of a list.

``pcc_gc_share_steps`` takes every so many-th item, or fills every so many-th
place: ``one_after_the_other`` says that with steps of one word it fills a run.

``_list_extend_numbers`` gives a list the small ints of a range, or the
bytes of a bytes object at the same places, ``bytes_like_numbers``; they own
nothing. ``each_number_once`` says that each of the places behind the items is
written once, and ``the_items_stay`` that none of an item is.

The terms come from the source of the function, where a digest pins what else
it and its callers do.
"""
from __future__ import annotations

from pcc.proof.arithmetic import add_assoc, add_comm, nat_eq_true, suc_add, suc_mul, zero_add
from pcc.proof.prelude import Eq, Refl, cong, decided, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear, rewrite
from pcc.proof.set_words import later, never, once, times, upto
from pcc.proof.shared_run_source import both, byte_to, copies, item_of, more_at_once, number_to, one_more, places, step_from, step_to


# -- owners ---------------------------------------------------------------------

def in_turn(immortal: Bool, count: Nat, copies_left: Nat) -> Nat:
    """The count after one reference more for each copy."""
    match copies_left:
        case 0:
            return count
        case _:
            return one_more(immortal, in_turn(immortal, count, copies_left - 1))


def counted_at_once(immortal: Bool, count: Nat, more: Nat) -> Eq[more_at_once(immortal, count, more), in_turn(immortal, count, more)]:
    match more:
        case 0:
            match immortal:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case _:
            match immortal:
                case True:
                    return counted_at_once(True, count, more - 1)
                case False:
                    return rewrite(sym(counted_at_once(False, count, more - 1)), Refl())


# -- steps ----------------------------------------------------------------------

def stepped(index: Nat, rounds: Nat, out_step: Nat) -> list[Nat]:
    """The places that the rounds of pcc_gc_share_steps write."""
    match rounds:
        case 0:
            return []
        case _:
            return [step_to(index, out_step), *stepped(index + 1, rounds - 1, out_step)]


def one_after_the_other(index: Nat, rounds: Nat) -> Eq[stepped(index, rounds, 1), upto(index, rounds)]:
    """With steps of one word they are those of a run, for which ``once`` stands."""
    match rounds:
        case 0:
            return Refl()
        case _:
            here: Eq[step_to(index, 1), index] = linear()
            return rewrite(here, cong(lambda rest: [index, *rest], one_after_the_other(index + 1, rounds - 1)))


def the_next_item(index: Nat, step: Nat) -> Eq[step_from(index + 1, step), step_from(index, step) + step]:
    return linear(suc_mul(index, step))


# -- places ---------------------------------------------------------------------

def each_item_is_read(index: Nat) -> Eq[item_of(index), index]:
    return Refl()


def number(words: list[Nat], position: Nat, other: Nat) -> Nat:
    """The word at a position of a list, ``other`` behind its end."""
    match words:
        case []:
            return other
        case [first, *rest]:
            match position:
                case 0:
                    return first
                case _:
                    return number(rest, position - 1, other)


def nowhere(any_number: Nat, place: Nat, wrong: Eq[1 <= 0, True]) -> Eq[any_number, place]:
    return impossible(wrong)


def copy_is_there(index: Nat, count: Nat, copies_made: Nat, copy: Nat, other: Nat, within: Eq[copy < copies_made, True]) -> Eq[
    number(copies(index, count, copies_made), copy, other), index + count * copy]:
    match copies_made:
        case 0:
            return nowhere(number(copies(index, count, 0), copy, other), index + count * copy, linear(within))
        case _:
            match copy:
                case 0:
                    return Refl()
                case _:
                    return trans(copy_is_there(index + count, count, copies_made - 1, copy - 1, other, linear(within)),
                                 trans(add_assoc(index, count, count * (copy - 1)),
                                       rewrite(add_comm(count, count * (copy - 1)), Refl())))


def times_both(place: Nat, first: list[Nat], second: list[Nat]) -> Eq[
    times(place, both(first, second)), times(place, first) + times(place, second)]:
    match first:
        case []:
            return sym(zero_add(times(place, second)))
        case [head, *rest]:
            return decided(place == head,
                lambda same: rewrite(same, linear(times_both(place, rest, second))),
                lambda other: rewrite(other, times_both(place, rest, second)))


def no_copies(place: Nat, index: Nat, items: Nat, count: Nat) -> Eq[times(place, places(index, items, count, 0)), 0]:
    match items:
        case 0:
            return Refl()
        case _:
            return no_copies(place, index + 1, items - 1, count)


def peeled(place: Nat, index: Nat, items: Nat, count: Nat, more: Nat, behind: Eq[
    times(place, places(index + 1, items, count, more + 1)),
    times(place, upto(index + 1, items)) + times(place, places(index + 1 + count, items, count, more))]) -> Eq[
    times(place, places(index, items + 1, count, more + 1)),
    times(place, upto(index, items + 1)) + times(place, places(index + count, items + 1, count, more))]:
    return decided(place == index,
        lambda same: rewrite(times_both(place, copies(index, count, more + 1), places(index + 1, items, count, more + 1)),
            rewrite(times_both(place, copies(index + count, count, more), places(index + count + 1, items, count, more)),
                rewrite(same, rewrite(sym(suc_add(index, count)), linear(behind))))),
        lambda other: rewrite(times_both(place, copies(index, count, more + 1), places(index + 1, items, count, more + 1)),
            rewrite(times_both(place, copies(index + count, count, more), places(index + count + 1, items, count, more)),
                rewrite(other, rewrite(sym(suc_add(index, count)), linear(behind))))))


def first_copies(place: Nat, index: Nat, items: Nat, count: Nat, more: Nat) -> Eq[
    times(place, places(index, items, count, more + 1)),
    times(place, upto(index, items)) + times(place, places(index + count, items, count, more))]:
    """The first copy of each item is one run of places, the others follow it."""
    match items:
        case 0:
            return Refl()
        case _:
            return peeled(place, index, items - 1, count, more, first_copies(place, index + 1, items - 1, count, more))


def moved_on(place: Nat, index: Nat, left: Nat, right: Nat, behind: Eq[
    times(place, upto(index + 1, left)) + times(place, upto(index + 1 + left, right)),
    times(place, upto(index + 1, left + right))]) -> Eq[
    times(place, upto(index, left + 1)) + times(place, upto(index + (left + 1), right)),
    times(place, upto(index, left + 1 + right))]:
    return decided(place == index,
        lambda same: rewrite(suc_add(left, right), rewrite(same, rewrite(sym(suc_add(index, left)), linear(behind)))),
        lambda other: rewrite(suc_add(left, right), rewrite(other, rewrite(sym(suc_add(index, left)), linear(behind)))))


def next_to_each_other(place: Nat, index: Nat, left: Nat, right: Nat) -> Eq[
    times(place, upto(index, left)) + times(place, upto(index + left, right)), times(place, upto(index, left + right))]:
    match left:
        case 0:
            return rewrite(zero_add(right), zero_add(times(place, upto(index, right))))
        case _:
            return moved_on(place, index, left - 1, right, next_to_each_other(place, index + 1, left - 1, right))


def one_run(place: Nat, index: Nat, count: Nat, copies_made: Nat) -> Eq[
    times(place, places(index, count, count, copies_made)), times(place, upto(index, count * copies_made))]:
    match copies_made:
        case 0:
            return no_copies(place, index, count, count)
        case _:
            return trans(first_copies(place, index, count, count, copies_made - 1),
                rewrite(one_run(place, index + count, count, copies_made - 1),
                    trans(next_to_each_other(place, index, count, count * (copies_made - 1)),
                        rewrite(add_comm(count, count * (copies_made - 1)), Refl()))))


def each_place_once(place: Nat, count: Nat, copies_made: Nat, within: Eq[place < count * copies_made, True]) -> Eq[
    times(place, places(0, count, count, copies_made)), 1]:
    return trans(one_run(place, 0, count, copies_made), once(place, 0, count * copies_made, linear(), linear(within)))


def high_differs(high: Nat, low: Nat, below: Eq[low < high, True]) -> Eq[high == low, False]:
    return decided(high == low,
        lambda same: never(high == low, linear(nat_eq_true(high, low, same), below)), lambda no: no)


def behind_all(place: Nat, index: Nat, words: Nat, behind: Eq[index + words <= place, True]) -> Eq[times(place, upto(index, words)), 0]:
    match words:
        case 0:
            return Refl()
        case _:
            return rewrite(high_differs(place, index, linear(behind)), behind_all(place, index + 1, words - 1, linear(behind)))


def no_other_place(place: Nat, count: Nat, copies_made: Nat, behind: Eq[count * copies_made <= place, True]) -> Eq[
    times(place, places(0, count, count, copies_made)), 0]:
    return trans(one_run(place, 0, count, copies_made), behind_all(place, 0, count * copies_made, linear(behind)))


# -- small ints -----------------------------------------------------------------

def numbered(length: Nat, index: Nat, rounds: Nat) -> list[Nat]:
    """The places that the rounds of _list_extend_numbers write."""
    match rounds:
        case 0:
            return []
        case _:
            return [number_to(length, index), *numbered(length, index + 1, rounds - 1)]


def numbers_follow(length: Nat, index: Nat, rounds: Nat) -> Eq[numbered(length, index, rounds), upto(length + index, rounds)]:
    match rounds:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [length + index, *rest], numbers_follow(length, index + 1, rounds - 1))


def bytes_like_numbers(length: Nat, index: Nat) -> Eq[byte_to(length, index), number_to(length, index)]:
    return linear()


def each_number_once(place: Nat, length: Nat, count: Nat, behind: Eq[length <= place, True], within: Eq[place < length + count, True]) -> Eq[
    times(place, numbered(length, 0, count)), 1]:
    return rewrite(numbers_follow(length, 0, count), once(place, length, count, behind, within))


def the_items_stay(place: Nat, length: Nat, count: Nat, before: Eq[place < length, True]) -> Eq[
    times(place, numbered(length, 0, count)), 0]:
    return rewrite(numbers_follow(length, 0, count), later(place, length, count, before))
