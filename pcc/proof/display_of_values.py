"""A tuple or list made by one call has one reference to each of its items.

``py_tuple_of_values`` and ``py_list_of_values`` get the words of a display.
The caller gives its reference to the item ``i`` where bit ``i`` of ``given``
is set: the new object has that one. Each other item gets a new one. Without
memory for the object the references that were given are gone.

``count`` is that of an item before the call, ``others`` counts its references
without the one that is given. ``one_each``: afterwards the item has the
others and that of the object, whichever way it came. ``none_left``: after an
error it has the others. ``each_once``: the call looks at the words 0 to
``words - 1``, each once and in order, and ``counts`` takes those among them
that are not given.

That a word is NULL or a number has no count at all, and that no two of the
given bits stand for one reference, are premises.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, bor, cong, decided
from pcc.proof.runtime import Bool, Nat, linear, rewrite


def one(yes: Bool) -> Nat:
    if yes:
        return 1
    return 0


def new_references(given: Bool) -> Nat:
    """How often the call counts the item up."""
    if given:
        return 0
    return 1


def one_each(given: Bool, others: Nat, count: Nat, before: Eq[count, others + one(given)]) -> Eq[
    count + new_references(given), others + 1
]:
    if given:
        return linear(before)
    return linear(before)


def none_left(given: Bool, others: Nat, count: Nat, after: Nat, before: Eq[count, others + one(given)], dropped: Eq[
    after + one(given), count
]) -> Eq[after, others]:
    if given:
        return linear(before, dropped)
    return linear(before, dropped)


def holds(given: list[Nat], bit: Nat) -> Bool:
    match given:
        case []:
            return False
        case [first, *rest]:
            return bor(bit == first, holds(rest, bit))


def upto(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [index, *upto(index + 1, words - 1)]


def stored(index: Nat, words: Nat) -> list[Nat]:
    """The words that the loop puts in the object, from ``index`` on."""
    match words:
        case 0:
            return []
        case _:
            return [index, *stored(index + 1, words - 1)]


def counted(given: list[Nat], index: Nat, words: Nat) -> list[Nat]:
    """The words whose items the loop counts up."""
    match words:
        case 0:
            return []
        case _:
            if holds(given, index):
                return counted(given, index + 1, words - 1)
            return [index, *counted(given, index + 1, words - 1)]


def not_given(given: list[Nat], positions: list[Nat]) -> list[Nat]:
    match positions:
        case []:
            return []
        case [first, *rest]:
            if holds(given, first):
                return not_given(given, rest)
            return [first, *not_given(given, rest)]


def each_once(index: Nat, words: Nat) -> Eq[stored(index, words), upto(index, words)]:
    match words:
        case 0:
            return Refl()
        case _:
            return cong(lambda rest: [index, *rest], each_once(index + 1, words - 1))


def counts(given: list[Nat], index: Nat, words: Nat) -> Eq[counted(given, index, words), not_given(given, upto(index, words))]:
    match words:
        case 0:
            return Refl()
        case _:
            return decided(holds(given, index),
                lambda yes: rewrite(yes, counts(given, index + 1, words - 1)),
                lambda no: rewrite(no, cong(lambda rest: [index, *rest], counts(given, index + 1, words - 1))))
