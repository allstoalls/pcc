"""A builtin iterator hands its references over, each to one place.

``pair_fills_the_tuple``: the two items of a pair fill the two places of the
new tuple, each once, and ``pair_lets_go``: without a tuple each is released
once. ``taken_behind_the_items``: a list that takes an item has each of its
places once, the items before it stay, ``taken_and_counted``: the new length
has the item, and ``taken_in_the_room``: the place is one that the list has.
``given_once``: a new reference that
is appended is the list's, or the list counts one and the caller's is released.
``fields_apart``: a new iterator gets each of its
references into a field of its own.

A successful iterator move retains the field owner under its transaction and
then releases the caller's owner; its net counted ownership is unchanged.
The place theorem remains a statement about distinct fields of a new
iterator. ``moved_owners_source.py`` has the places from the runtime.
"""
from __future__ import annotations

from pcc.proof.moved_owners_source import (
    enumerate_fields, fields, filter_fields, given_added, given_released, iterator_added, iterator_released, pair_lost, pair_places, reversed_fields, take_length, take_to, zip_or_map_fields,
)
from pcc.proof.prelude import And, Both, Eq, Refl, trans
from pcc.proof.runtime import Bool, Nat, linear
from pcc.proof.set_words import once, times, upto
from pcc.proof.shared_run import next_to_each_other
from pcc.proof.slice_owners import from_start


def pair_fills_the_tuple(place: Nat, within: Eq[place < 2, True]) -> Eq[times(place, pair_places()), 1]:
    return once(place, 0, 2, linear(), linear(within))


def pair_lets_go(which: Nat, within: Eq[which < 2, True]) -> Eq[times(which, pair_lost()), 1]:
    return once(which, 0, 2, linear(), linear(within))


def taken_behind_the_items(place: Nat, length: Nat, within: Eq[place < take_length(length), True]) -> Eq[
    times(place, upto(0, length)) + times(place, [take_to(length)]), 1]:
    whole: Eq[times(place, upto(0, length)) + times(place, upto(length, 1)), times(place, upto(0, length + 1))] = (
        linear(next_to_each_other(place, 0, length, 1), from_start(place, length, 1)))
    return trans(whole, once(place, 0, length + 1, linear(), linear(within)))


def taken_and_counted(length: Nat) -> Eq[take_to(length) < take_length(length), True]:
    return linear()


def taken_in_the_room(length: Nat, capacity: Nat, room: Eq[length < capacity, True]) -> Eq[take_to(length) < capacity, True]:
    return linear(room)


def given_once(taken: Bool) -> Eq[given_released(taken), given_added(taken)]:
    if taken:
        return Refl()
    else:
        return Refl()


def apart(words: list[Nat], most: Nat) -> Bool:
    """Whether no word comes twice and each is less than ``most``."""
    match words:
        case []:
            return True
        case [first, *rest]:
            if first < most:
                if times(first, rest) == 0:
                    return apart(rest, most)
                return False
            return False


def fields_apart() -> And[Eq[apart(zip_or_map_fields(), fields()), True], And[Eq[apart(enumerate_fields(), fields()), True],
                          And[Eq[apart(filter_fields(), fields()), True], Eq[apart(reversed_fields(), fields()), True]]]]:
    return Both(Refl(), Both(Refl(), Both(Refl(), Refl())))


def iterator_given_once(counted: Bool) -> Eq[iterator_added(counted), iterator_released(counted)]:
    if counted:
        return Refl()
    else:
        return Refl()
