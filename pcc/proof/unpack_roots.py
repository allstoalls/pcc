"""Unpacking into local roots gives each item one new owner, in its own root.

``py_unpack_into_roots`` first retains the items of a tuple or list and keeps
them in the words of ``taken``. Then it stores the words in the roots of the
targets and releases the old value of each root that owned it.

``upto(0, n)`` lists the positions 0 to n-1, each once. The items retained,
the words that keep them, the words stored and the roots changed are these
positions in the same order. So root ``i`` gets the owner that was made for
item ``i``, and no other owner is made. The roots whose old value is released
are those whose bit is set in ``owned``, each once: an old value that its
root only borrowed keeps its count.

The terms come from the source of the function. That every retain stands
before the first release is checked there. It means that an item which is also
an old value, or which only the source holds, still has an owner when a
release runs a finalizer. That a set bit is an element of the list, that the
caller owns the source and that no other thread writes its roots are premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.prelude import Eq, Refl, cong, decided, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear, rewrite
from pcc.proof.unpack_roots_source import (
    holds, list_items, list_words, released, retain_from, store_from, stored_roots, stored_words, tuple_items,
    tuple_words,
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


def no_position_twice(low: Nat, index: Nat, words: Nat, below: Eq[low < index, True]) -> Eq[holds(upto(index, words), low), False]:
    """The positions after ``low`` do not name it again."""
    match words:
        case 0:
            return Refl()
        case _:
            return rewrite(low_differs(low, index, below), no_position_twice(low, index + 1, words - 1, linear(below)))
