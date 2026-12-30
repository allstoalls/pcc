"""Unpacking into local roots gives each item one new owner, in its own root.

``py_unpack_into_roots`` first retains the items of a tuple or list and keeps
them in the words of ``taken``. ``_zip_unpack`` keeps there the owners that
the iterators of a zip() answer. Then ``py_unpack_store_roots`` stores the
words in the roots of the targets and releases the old value of each root
that owned it.

``upto(0, n)`` lists the positions 0 to n-1, each once. The items retained,
the words that keep them, the words stored and the roots changed are these
positions in the same order. So root ``i`` gets the owner that was made for
item ``i``, and no other owner is made. The roots whose old value is released
are those whose bit is set in ``owned``, each once: an old value that its
root only borrowed keeps its count.

An iterator of a zip that ends or fails at position ``n`` leaves n owners in
the words 0 to n-1. ``zip_dropped`` releases these words, each once and the
last first, as the end of the tuple that zip() would have made does.

``py_unpack_any_into_roots`` stores the items of any iterator in empty roots.
The first ``n`` items go to the roots 0 to n-1. It says that the source is
unpacked only when every root has its item and the iterator has no other one,
and the item after the last, which nobody gets, keeps no owner.

``py_unpack_names`` puts these together: a source that the first does not take
gives its items to the words of ``taken`` as empty roots, and
``py_unpack_store_roots`` moves them. After an error the words are dropped as
those of a zip are, and no root of a name has changed.

The terms come from the source of the functions. That every owner is made
before the first release is checked there. It means that an item which is
also an old value, or which only the source holds, still has an owner when a
release runs a finalizer. That a set bit is an element of the list, that the
caller owns the source and that no other thread writes its roots are premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.prelude import Eq, Refl, bor, cong, decided, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear, rewrite
from pcc.proof.unpack_roots_source import (
    extra_owners, given_from, given_roots, holds, list_items, list_words, released, retain_from,
    store_from, stored_roots, stored_words, tuple_items, tuple_words, unpacked, zip_dropped, zip_from,
    zip_items, zip_words,
)


def upto(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [index, *upto(index + 1, words - 1)]


def chosen(owned: list[Nat], positions: list[Nat]) -> list[Nat]:
    """The positions whose bit is set, in order."""
    match positions:
        case []:
            return []
        case [first, *rest]:
            if holds(owned, first):
                return [first, *chosen(owned, rest)]
            return chosen(owned, rest)


def tuple_items_walk(index: Nat, words: Nat) -> Eq[tuple_items(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], tuple_items_walk(index + 1, words - 1))


def tuple_words_walk(index: Nat, words: Nat) -> Eq[tuple_words(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], tuple_words_walk(index + 1, words - 1))


def list_items_walk(index: Nat, words: Nat) -> Eq[list_items(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], list_items_walk(index + 1, words - 1))


def list_words_walk(index: Nat, words: Nat) -> Eq[list_words(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], list_words_walk(index + 1, words - 1))


def zip_items_walk(index: Nat, words: Nat) -> Eq[zip_items(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], zip_items_walk(index + 1, words - 1))


def zip_words_walk(index: Nat, words: Nat) -> Eq[zip_words(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], zip_words_walk(index + 1, words - 1))


def stored_words_walk(index: Nat, words: Nat) -> Eq[stored_words(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], stored_words_walk(index + 1, words - 1))


def stored_roots_walk(index: Nat, words: Nat) -> Eq[stored_roots(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], stored_roots_walk(index + 1, words - 1))


def released_walk(
    owned: list[Nat], index: Nat, words: Nat,
) -> Eq[released(owned, index, words), chosen(owned, upto(index, words))]:
    match words:
        case 0:
            return Refl()
        case _:
            return decided(holds(owned, index),
                lambda yes: rewrite(yes, cong(lambda rest: [index, *rest], released_walk(owned, index + 1, words - 1))),
                lambda no: rewrite(no, released_walk(owned, index + 1, words - 1)))


def tuple_items_get_one_owner_each(words: Nat) -> Eq[tuple_items(retain_from(), words), upto(0, words)]:
    return tuple_items_walk(0, words)


def tuple_owners_are_kept_in_place(words: Nat) -> Eq[tuple_words(retain_from(), words), upto(0, words)]:
    return tuple_words_walk(0, words)


def list_items_get_one_owner_each(words: Nat) -> Eq[list_items(retain_from(), words), upto(0, words)]:
    return list_items_walk(0, words)


def list_owners_are_kept_in_place(words: Nat) -> Eq[list_words(retain_from(), words), upto(0, words)]:
    return list_words_walk(0, words)


def each_iterator_of_a_zip_steps_once(words: Nat) -> Eq[zip_items(zip_from(), words), upto(0, words)]:
    return zip_items_walk(0, words)


def zip_owners_are_kept_in_place(words: Nat) -> Eq[zip_words(zip_from(), words), upto(0, words)]:
    return zip_words_walk(0, words)


def below(words: Nat) -> list[Nat]:
    """The positions under ``words``, the last first."""
    match words:
        case 0:
            return []
        case _:
            return [words - 1, *below(words - 1)]


def an_ended_zip_drops_what_it_took(words: Nat) -> Eq[zip_dropped(words), below(words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [words - 1, *rest], an_ended_zip_drops_what_it_took(words - 1))


def every_root_gets_the_owner_of_its_item(
    words: Nat,
) -> Eq[stored_roots(store_from(), words), stored_words(store_from(), words)]:
    return trans(stored_roots_walk(0, words), rewrite(stored_words_walk(0, words), Refl()))


def every_owner_is_stored(words: Nat) -> Eq[stored_words(store_from(), words), upto(0, words)]:
    return stored_words_walk(0, words)


def owned_old_values_are_released(
    owned: list[Nat], words: Nat,
) -> Eq[released(owned, store_from(), words), chosen(owned, upto(0, words))]:
    return released_walk(owned, 0, words)


def never(anything: Bool, wrong: Eq[1 <= 0, True]) -> Eq[anything, False]:
    return impossible(wrong)


def low_differs(low: Nat, high: Nat, below: Eq[low < high, True]) -> Eq[low == high, False]:
    return decided(low == high,
        lambda same: never(low == high, linear(nat_eq_true(low, high, same), below)), lambda no: no)


def higher_differs(high: Nat, low: Nat, above: Eq[low < high, True]) -> Eq[high == low, False]:
    return decided(high == low,
        lambda same: never(high == low, linear(nat_eq_true(high, low, same), above)), lambda no: no)


def no_position_twice(low: Nat, index: Nat, words: Nat, below: Eq[low < index, True]) -> Eq[holds(upto(index, words), low), False]:
    """The positions after ``low`` do not name it again."""
    match words:
        case 0:
            return Refl()
        case _:
            return rewrite(low_differs(low, index, below), no_position_twice(low, index + 1, words - 1, linear(below)))


def not_dropped_twice(words: Nat, high: Nat, under: Eq[words <= high, True]) -> Eq[holds(below(words), high), False]:
    """The positions under ``words`` do not name ``words`` or a later one."""
    match words:
        case 0:
            return Refl()
        case _:
            return rewrite(higher_differs(high, words - 1, linear(under)),
                           not_dropped_twice(words - 1, high, linear(under)))


def given_roots_walk(index: Nat, words: Nat) -> Eq[given_roots(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], given_roots_walk(index + 1, words - 1))


def each_given_item_gets_its_root(words: Nat) -> Eq[given_roots(given_from(), words), upto(0, words)]:
    return given_roots_walk(0, words)


def absurd(anything: Bool, wrong: Eq[False, True]) -> Eq[anything, False]:
    return impossible(wrong)


def short_is_an_error(
    stored: Nat, count: Nat, extra: Bool, short: Eq[stored < count, True],
) -> Eq[unpacked(stored, count, extra, False), False]:
    return rewrite(short, Refl())


def more_is_an_error(
    stored: Nat, count: Nat, full: Eq[stored < count, False],
) -> Eq[unpacked(stored, count, True, False), False]:
    return rewrite(full, Refl())


def unpacked_roots_are_full(
    stored: Nat, count: Nat, extra: Bool, failed: Bool, yes: Eq[unpacked(stored, count, extra, failed), True],
) -> Eq[stored < count, False]:
    match failed:
        case True:
            return impossible(yes)
        case False:
            return decided(stored < count,
                lambda short: absurd(stored < count, trans(sym(short_is_an_error(stored, count, extra, short)), yes)),
                lambda full: full)


def unpacked_leaves_no_item(
    stored: Nat, count: Nat, extra: Bool, failed: Bool, yes: Eq[unpacked(stored, count, extra, failed), True],
) -> Eq[extra, False]:
    match failed:
        case True:
            return impossible(yes)
        case False:
            match extra:
                case False:
                    return Refl()
                case True:
                    return absurd(True, trans(
                        sym(more_is_an_error(stored, count, unpacked_roots_are_full(stored, count, True, False, yes))), yes))


def not_less(less: Bool, full: Eq[not less, True]) -> Eq[less, False]:
    match less:
        case True:
            return impossible(full)
        case False:
            return Refl()


def the_item_after_the_last_keeps_no_owner(
    stored: Nat, count: Nat, extra: Bool, failed: Bool,
    full: Eq[bor(not extra, not (stored < count)), True], given: Eq[bor(not extra, not failed), True],
) -> Eq[extra_owners(stored, count, extra, failed), 0]:
    """It is asked for when every root is full, and an iterator that gives it did not fail."""
    match extra:
        case False:
            return Refl()
        case True:
            match failed:
                case True:
                    return impossible(given)
                case False:
                    return rewrite(not_less(stored < count, full), Refl())
