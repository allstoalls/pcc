"""Every item of a deque has one owner, and no step loses or shares it.

The items of a deque are the ``size`` words from ``first`` on; each has one
owner. An entry of py_deque.py puts an owner into a word, takes one out of a
word or moves a run of words, and then sets new bounds. For each entry two
theorems count, for any word, how often it is among some words:

``..._sources``: the words before are those that stay, those that move and
the one that is taken out, each once.

``..._ends``: the words after are those that stay, the places where the moved
ones arrive and the one that is put, each once.

So each owner before is in one word after, or is the one that the caller gets
or releases, and each word after has one owner. ``..._free`` and ``..._fits``
say that a place that gets an owner has none before and is in the room that
the list has.

The terms come from the source of the functions, where a digest pins what
else they do. That a deque is changed only under the lock of its list, and
that memmove moves words as if through a copy, are premises.
"""
from __future__ import annotations

from pcc.proof.deque_words_source import (
    slide_back_start, slide_front_start, slide_to, slide_from, slide_count, slide_first, slide_end,
    push_front_step, push_front_put, push_front_first, push_front_leaves, push_front_end, push_back_put,
    push_back_leaves, push_back_first, push_back_end, pop_front_leaves, pop_front_first, pop_back_leaves,
    pop_back_end, delete_near_leaves, delete_near_to, delete_near_from, delete_near_count, delete_near_first,
    delete_far_leaves, delete_far_to, delete_far_from, delete_far_count, delete_far_end, insert_front_put,
    insert_front_first, insert_place, insert_to, insert_from, insert_count, insert_put, insert_end,
    rotate_front_to, rotate_front_from, rotate_front_count, rotate_front_first, rotate_front_end,
    rotate_back_to, rotate_back_from, rotate_back_count, rotate_back_first, rotate_back_end, items_from,
    items_to, items_step, items_end, extend_front_first, extend_front_to, extend_front_step, extend_back_to, extend_back_count,
    extend_back_end, replace_first, replace_end, search_from, search_step,
)
from pcc.proof.prelude import Eq, Refl, decided, monus
from pcc.proof.runtime import Nat, linear, rewrite, suc


def upto(first: Nat, size: Nat) -> list[Nat]:
    match size:
        case 0:
            return []
        case _:
            return [first, *upto(first + 1, size - 1)]


def times(word: Nat, words: list[Nat]) -> Nat:
    match words:
        case []:
            return 0
        case [first, *rest]:
            if word == first:
                return suc(times(word, rest))
            return times(word, rest)


def at(word: Nat, one: Nat, other: Nat, size: Nat, same: Eq[one, other]) -> Eq[
    times(word, upto(one, size)), times(word, upto(other, size))]:
    return rewrite(same, Refl())


def cut(word: Nat, first: Nat, low: Nat, high: Nat) -> Eq[
    times(word, upto(first, high + low)), times(word, upto(first, low)) + times(word, upto(first + low, high))]:
    """A run of words is its first part and the rest."""
    match low:
        case 0:
            return linear()
        case _:
            return decided(word == first,
                lambda same: rewrite(same, linear(cut(word, first + 1, low - 1, high),
                                                  at(word, first + 1 + (low - 1), first + low, high, linear()))),
                lambda other: rewrite(other, linear(cut(word, first + 1, low - 1, high),
                                                    at(word, first + 1 + (low - 1), first + low, high, linear()))))


def two(word: Nat, start: Nat, total: Nat, first: Nat, low: Nat, second: Nat, high: Nat, begins: Eq[start, first],
        follows: Eq[second, first + low], sums: Eq[total, high + low]) -> Eq[
    times(word, upto(start, total)), times(word, upto(first, low)) + times(word, upto(second, high))]:
    """Two runs, one after the other, are one."""
    return rewrite(begins, rewrite(follows, rewrite(sums, cut(word, first, low, high))))


def three(word: Nat, start: Nat, total: Nat, first: Nat, low: Nat, second: Nat, middle: Nat, third: Nat, high: Nat,
          begins: Eq[start, first], follows: Eq[second, first + low], then: Eq[third, second + middle],
          sums: Eq[total, high + middle + low]) -> Eq[
    times(word, upto(start, total)),
    times(word, upto(first, low)) + times(word, upto(second, middle)) + times(word, upto(third, high))]:
    return linear(two(word, start, total, first, low, second, high + middle, begins, follows, linear(sums)),
                  two(word, second, high + middle, second, middle, third, high, Refl(), then, Refl()))


def at_size(word: Nat, first: Nat, one: Nat, other: Nat, same: Eq[one, other]) -> Eq[
    times(word, upto(first, one)), times(word, upto(first, other))]:
    return rewrite(same, Refl())


# Each entry with the words it has: ``gap`` are free words before the items,
# ``room`` those behind them. The first two words of the list are no items.


def slide_ends(word: Nat, start: Nat, size: Nat) -> Eq[
    times(word, upto(slide_first(start), monus(slide_end(size, start), slide_first(start)))),
    times(word, upto(slide_to(start), slide_count(size)))]:
    return at_size(word, slide_first(start), monus(slide_end(size, start), slide_first(start)), slide_count(size), linear())


def slide_sources(word: Nat, first: Nat, size: Nat) -> Eq[
    times(word, upto(first, size)), times(word, upto(slide_from(first), slide_count(size)))]:
    return Refl()


def slide_back_fits(size: Nat, more: Nat, spare: Nat) -> Eq[slide_back_start(spare) + size + more <= 2 + size + more + spare, True]:
    return linear()


def slide_back_keeps_the_first_two(spare: Nat) -> Eq[2 <= slide_back_start(spare), True]:
    return linear()


def slide_front_fits(size: Nat, more: Nat, spare: Nat) -> Eq[slide_front_start(more, spare) + size <= 2 + size + more + spare, True]:
    return linear()


def slide_front_has_room(more: Nat, spare: Nat) -> Eq[2 + more <= slide_front_start(more, spare), True]:
    return linear()


def push_front_ends(word: Nat, gap: Nat, kept: Nat) -> Eq[
    times(word, upto(push_front_first(push_front_step(3 + gap)), monus(3 + gap + kept, push_front_first(push_front_step(3 + gap))))),
    times(word, upto(push_front_put(push_front_step(3 + gap)), 1)) + times(word, upto(3 + gap, kept))]:
    return two(word, push_front_first(push_front_step(3 + gap)), monus(3 + gap + kept, push_front_first(push_front_step(3 + gap))),
        push_front_put(push_front_step(3 + gap)), 1, 3 + gap, kept, linear(), linear(), linear())


def push_front_full_sources(word: Nat, gap: Nat, kept: Nat) -> Eq[
    times(word, upto(3 + gap, kept + 1)),
    times(word, upto(3 + gap, kept)) + times(word, upto(push_front_leaves(3 + gap + (kept + 1)), 1))]:
    return two(word, 3 + gap, kept + 1,
        3 + gap, kept, push_front_leaves(3 + gap + (kept + 1)), 1, linear(), linear(), linear())


def push_front_full_ends(word: Nat, gap: Nat, kept: Nat) -> Eq[
    times(word, upto(push_front_first(push_front_step(3 + gap)), monus(push_front_end(3 + gap + (kept + 1)), push_front_first(push_front_step(3 + gap))))),
    times(word, upto(push_front_put(push_front_step(3 + gap)), 1)) + times(word, upto(3 + gap, kept))]:
    return two(word, push_front_first(push_front_step(3 + gap)), monus(push_front_end(3 + gap + (kept + 1)), push_front_first(push_front_step(3 + gap))),
        push_front_put(push_front_step(3 + gap)), 1, 3 + gap, kept, linear(), linear(), linear())


def push_front_free(gap: Nat) -> Eq[push_front_put(push_front_step(3 + gap)) + 1 <= 3 + gap, True]:
    return linear()


def push_front_fits(gap: Nat) -> Eq[2 <= push_front_put(push_front_step(3 + gap)), True]:
    return linear()


def push_back_ends(word: Nat, first: Nat, kept: Nat) -> Eq[
    times(word, upto(first, monus(push_back_end(first + kept), first))),
    times(word, upto(first, kept)) + times(word, upto(push_back_put(first + kept), 1))]:
    return two(word, first, monus(push_back_end(first + kept), first),
        first, kept, push_back_put(first + kept), 1, linear(), linear(), linear())


def push_back_full_sources(word: Nat, first: Nat, kept: Nat) -> Eq[
    times(word, upto(first, kept + 1)),
    times(word, upto(push_back_leaves(first), 1)) + times(word, upto(first + 1, kept))]:
    return two(word, first, kept + 1,
        push_back_leaves(first), 1, first + 1, kept, linear(), linear(), linear())


def push_back_full_ends(word: Nat, first: Nat, kept: Nat) -> Eq[
    times(word, upto(push_back_first(first), monus(push_back_end(first + (kept + 1)), push_back_first(first)))),
    times(word, upto(first + 1, kept)) + times(word, upto(push_back_put(first + (kept + 1)), 1))]:
    return two(word, push_back_first(first), monus(push_back_end(first + (kept + 1)), push_back_first(first)),
        first + 1, kept, push_back_put(first + (kept + 1)), 1, linear(), linear(), linear())


def push_back_free(end: Nat) -> Eq[end <= push_back_put(end), True]:
    return linear()


def push_back_fits(end: Nat, room: Nat) -> Eq[push_back_put(end) + 1 <= end + 1 + room, True]:
    return linear()


def pop_front_sources(word: Nat, first: Nat, kept: Nat) -> Eq[
    times(word, upto(first, kept + 1)),
    times(word, upto(pop_front_leaves(first), 1)) + times(word, upto(pop_front_first(first), monus(first + (kept + 1), pop_front_first(first))))]:
    return two(word, first, kept + 1,
        pop_front_leaves(first), 1, pop_front_first(first), monus(first + (kept + 1), pop_front_first(first)), linear(), linear(), linear())


def pop_back_sources(word: Nat, first: Nat, kept: Nat) -> Eq[
    times(word, upto(first, kept + 1)),
    times(word, upto(first, monus(pop_back_end(first + (kept + 1)), first))) + times(word, upto(pop_back_leaves(first + (kept + 1)), 1))]:
    return two(word, first, kept + 1,
        first, monus(pop_back_end(first + (kept + 1)), first), pop_back_leaves(first + (kept + 1)), 1, linear(), linear(), linear())


def delete_near_sources(word: Nat, first: Nat, low: Nat, high: Nat) -> Eq[
    times(word, upto(first, high + 1 + low)),
    times(word, upto(delete_near_from(first), delete_near_count(first, first + low))) + times(word, upto(delete_near_leaves(first + low), 1)) + times(word, upto(first + low + 1, high))]:
    return three(word, first, high + 1 + low,
        delete_near_from(first), delete_near_count(first, first + low), delete_near_leaves(first + low), 1, first + low + 1, high, linear(), linear(), linear(), linear())


def delete_near_ends(word: Nat, first: Nat, low: Nat, high: Nat) -> Eq[
    times(word, upto(delete_near_first(first), monus(first + low + 1 + high, delete_near_first(first)))),
    times(word, upto(delete_near_to(first), delete_near_count(first, first + low))) + times(word, upto(first + low + 1, high))]:
    return two(word, delete_near_first(first), monus(first + low + 1 + high, delete_near_first(first)),
        delete_near_to(first), delete_near_count(first, first + low), first + low + 1, high, linear(), linear(), linear())


def delete_far_sources(word: Nat, first: Nat, low: Nat, high: Nat) -> Eq[
    times(word, upto(first, high + 1 + low)),
    times(word, upto(first, low)) + times(word, upto(delete_far_leaves(first + low), 1)) + times(word, upto(delete_far_from(first + low), delete_far_count(first + low + 1 + high, first + low)))]:
    return three(word, first, high + 1 + low,
        first, low, delete_far_leaves(first + low), 1, delete_far_from(first + low), delete_far_count(first + low + 1 + high, first + low), linear(), linear(), linear(), linear())


def delete_far_ends(word: Nat, first: Nat, low: Nat, high: Nat) -> Eq[
    times(word, upto(first, monus(delete_far_end(first + low + 1 + high), first))),
    times(word, upto(first, low)) + times(word, upto(delete_far_to(first + low), delete_far_count(first + low + 1 + high, first + low)))]:
    return two(word, first, monus(delete_far_end(first + low + 1 + high), first),
        first, low, delete_far_to(first + low), delete_far_count(first + low + 1 + high, first + low), linear(), linear(), linear())


def insert_front_ends(word: Nat, gap: Nat, kept: Nat) -> Eq[
    times(word, upto(insert_front_first(3 + gap), monus(3 + gap + kept, insert_front_first(3 + gap)))),
    times(word, upto(insert_front_put(3 + gap), 1)) + times(word, upto(3 + gap, kept))]:
    return two(word, insert_front_first(3 + gap), monus(3 + gap + kept, insert_front_first(3 + gap)),
        insert_front_put(3 + gap), 1, 3 + gap, kept, linear(), linear(), linear())


def insert_front_free(gap: Nat) -> Eq[insert_front_put(3 + gap) + 1 <= 3 + gap, True]:
    return linear()


def insert_front_fits(gap: Nat) -> Eq[2 <= insert_front_put(3 + gap), True]:
    return linear()


def insert_sources(word: Nat, first: Nat, low: Nat, high: Nat) -> Eq[
    times(word, upto(first, high + low)),
    times(word, upto(first, low)) + times(word, upto(insert_from(insert_place(first, low)), insert_count(first + low + high, insert_place(first, low))))]:
    return two(word, first, high + low,
        first, low, insert_from(insert_place(first, low)), insert_count(first + low + high, insert_place(first, low)), linear(), linear(), linear())


def insert_ends(word: Nat, first: Nat, low: Nat, high: Nat) -> Eq[
    times(word, upto(first, monus(insert_end(first + low + high), first))),
    times(word, upto(first, low)) + times(word, upto(insert_put(insert_place(first, low)), 1)) + times(word, upto(insert_to(insert_place(first, low)), insert_count(first + low + high, insert_place(first, low))))]:
    return three(word, first, monus(insert_end(first + low + high), first),
        first, low, insert_put(insert_place(first, low)), 1, insert_to(insert_place(first, low)), insert_count(first + low + high, insert_place(first, low)), linear(), linear(), linear(), linear())


def insert_fits(first: Nat, low: Nat, high: Nat, room: Nat) -> Eq[insert_to(insert_place(first, low)) + insert_count(first + low + high, insert_place(first, low)) <= first + low + high + 1 + room, True]:
    return linear()


def rotate_front_sources(word: Nat, gap: Nat, kept: Nat, moved: Nat) -> Eq[
    times(word, upto(2 + gap + moved, moved + kept)),
    times(word, upto(2 + gap + moved, kept)) + times(word, upto(rotate_front_from(2 + gap + moved + kept + moved, moved), rotate_front_count(moved)))]:
    return two(word, 2 + gap + moved, moved + kept,
        2 + gap + moved, kept, rotate_front_from(2 + gap + moved + kept + moved, moved), rotate_front_count(moved), linear(), linear(), linear())


def rotate_front_ends(word: Nat, gap: Nat, kept: Nat, moved: Nat) -> Eq[
    times(word, upto(rotate_front_first(2 + gap + moved, moved), monus(rotate_front_end(2 + gap + moved + kept + moved, moved), rotate_front_first(2 + gap + moved, moved)))),
    times(word, upto(rotate_front_to(2 + gap + moved, moved), rotate_front_count(moved))) + times(word, upto(2 + gap + moved, kept))]:
    return two(word, rotate_front_first(2 + gap + moved, moved), monus(rotate_front_end(2 + gap + moved + kept + moved, moved), rotate_front_first(2 + gap + moved, moved)),
        rotate_front_to(2 + gap + moved, moved), rotate_front_count(moved), 2 + gap + moved, kept, linear(), linear(), linear())


def rotate_front_free(gap: Nat, moved: Nat) -> Eq[rotate_front_to(2 + gap + moved, moved) + rotate_front_count(moved) <= 2 + gap + moved, True]:
    return linear()


def rotate_front_fits(gap: Nat, moved: Nat) -> Eq[2 <= rotate_front_to(2 + gap + moved, moved), True]:
    return linear()


def rotate_back_sources(word: Nat, first: Nat, kept: Nat, moved: Nat) -> Eq[
    times(word, upto(first, kept + moved)),
    times(word, upto(rotate_back_from(first), rotate_back_count(moved))) + times(word, upto(first + moved, kept))]:
    return two(word, first, kept + moved,
        rotate_back_from(first), rotate_back_count(moved), first + moved, kept, linear(), linear(), linear())


def rotate_back_ends(word: Nat, first: Nat, kept: Nat, moved: Nat) -> Eq[
    times(word, upto(rotate_back_first(first, moved), monus(rotate_back_end(first + moved + kept, moved), rotate_back_first(first, moved)))),
    times(word, upto(first + moved, kept)) + times(word, upto(rotate_back_to(first + moved + kept), rotate_back_count(moved)))]:
    return two(word, rotate_back_first(first, moved), monus(rotate_back_end(first + moved + kept, moved), rotate_back_first(first, moved)),
        first + moved, kept, rotate_back_to(first + moved + kept), rotate_back_count(moved), linear(), linear(), linear())


def rotate_back_free(end: Nat) -> Eq[end <= rotate_back_to(end), True]:
    return linear()


def rotate_back_fits(end: Nat, moved: Nat, room: Nat) -> Eq[rotate_back_to(end) + rotate_back_count(moved) <= end + moved + room, True]:
    return linear()


def extend_back_ends(word: Nat, first: Nat, kept: Nat, size: Nat) -> Eq[
    times(word, upto(first, monus(extend_back_end(first + kept, size), first))),
    times(word, upto(first, kept)) + times(word, upto(extend_back_to(first + kept), extend_back_count(size)))]:
    return two(word, first, monus(extend_back_end(first + kept, size), first),
        first, kept, extend_back_to(first + kept), extend_back_count(size), linear(), linear(), linear())


def extend_back_free(end: Nat) -> Eq[end <= extend_back_to(end), True]:
    return linear()


def extended(first: Nat, index: Nat, size: Nat) -> list[Nat]:
    """The places that get the words from ``index`` on."""
    match size:
        case 0:
            return []
        case _:
            return [extend_front_to(first, index), *extended(first, extend_front_step(index), size - 1)]


def led(word: Nat, place: Nat, other: Nat, rest: list[Nat], same: Eq[place, other]) -> Eq[
    times(word, [place, *rest]), times(word, upto(other, 1)) + times(word, rest)]:
    return rewrite(same, decided(word == other,
        lambda yes: rewrite(yes, linear()),
        lambda no: rewrite(no, linear())))


def extended_words(word: Nat, first: Nat, low: Nat, index: Nat, size: Nat, starts: Eq[first, low + size + index]) -> Eq[
    times(word, extended(first, index, size)), times(word, upto(low, size))]:
    match size:
        case 0:
            return Refl()
        case _:
            return linear(
                led(word, extend_front_to(first, index), low + (size - 1),
                    extended(first, extend_front_step(index), size - 1), linear(starts)),
                extended_words(word, first, low, extend_front_step(index), size - 1, linear(starts)),
                two(word, low, size, low, size - 1, low + (size - 1), 1, linear(), linear(), linear()))


def extend_front_ends(word: Nat, gap: Nat, kept: Nat, size: Nat) -> Eq[
    times(word, upto(extend_front_first(2 + gap + size, size), monus(2 + gap + size + kept, extend_front_first(2 + gap + size, size)))),
    times(word, extended(2 + gap + size, 0, size)) + times(word, upto(2 + gap + size, kept))]:
    return linear(
        two(word, extend_front_first(2 + gap + size, size),
            monus(2 + gap + size + kept, extend_front_first(2 + gap + size, size)),
            2 + gap, size, 2 + gap + size, kept, linear(), linear(), linear()),
        extended_words(word, 2 + gap + size, 2 + gap, 0, size, linear()))


def copied_words(first: Nat, index: Nat) -> Eq[items_from(first, index), first + items_to(index)]:
    return linear()


def copied_in_order(index: Nat) -> Eq[items_step(index), index + 1]:
    return linear()


def copied_all(size: Nat) -> Eq[items_end(size), size]:
    return Refl()


def search_reads_current_word(first: Nat, index: Nat) -> Eq[search_from(first, index), first + index]:
    return linear()


def search_within_range(first: Nat, index: Nat, stop: Nat, size: Nat,
                        walking: Eq[index < stop, True], bounded: Eq[stop <= size, True]) -> Eq[
    search_from(first, index) < first + size, True]:
    return linear(walking, bounded)


def search_advances_once(index: Nat) -> Eq[search_step(index), index + 1]:
    return linear()


def replaced(word: Nat, size: Nat) -> Eq[
    times(word, upto(replace_first(), monus(replace_end(size), replace_first()))), times(word, upto(2, size))]:
    return at_size(word, 2, monus(replace_end(size), replace_first()), size, linear())
