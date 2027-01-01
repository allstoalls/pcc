"""A method object is its function and its receiver, and a call of it is a call of the function with the receiver first.

``o.add`` makes one object of the function object's type. One word has the
function, or any other callable, and one the receiver. A call hands over its
arguments in one of three ways: in a tuple for a binder, in the frame of a
compiled body, or in a short frame where the function takes as many values as
the call has. ``tuple_words``, ``frame_words``, ``frame_words_alone`` and
``short_words``: each time the function finds the receiver and then the
arguments, in order, as far as it has formals for them. What a formal is, which
default it has and what an error says is then asked of the function, as for a
call that names the receiver itself.

``every_reference_is_seen`` and ``every_reference_goes_back``: the collector goes
to each word for which the new method took a reference, and the end of the
method gives each of them back once. The word that a method of a C function has
for its address is none of them (``code_is_no_object``).

That the caller holds the method while the function runs, so that both words
stay, is a premise, and so is what the binder does with the tuple. What a
compiled body with ``*args`` gets beyond its formals is in ``keyword_words.py``.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.kept_method_source import (
    code_at, copied, holds_an_object, in_a_frame, in_a_frame_alone, in_a_short_frame, in_a_tuple, put, released, taken, visited,
)
from pcc.proof.lists import length
from pcc.proof.prelude import And, Both, Eq, Refl, cong, decided, trans
from pcc.proof.runtime import Bool, Fn, Nat, impossible, linear, rewrite


def read(frame: Fn[Nat, Nat], place: Nat, count: Nat) -> list[Nat]:
    """The words that somebody finds from ``place`` on."""
    match count:
        case 0:
            return []
        case _:
            return [frame(place), *read(frame, place + 1, count - 1)]


def never(anything: Bool, wrong: Eq[1 <= 0, True]) -> Eq[anything, False]:
    return impossible(wrong)


def below_differs(low: Nat, high: Nat, below: Eq[low < high, True]) -> Eq[low == high, False]:
    return decided(low == high,
        lambda same: never(low == high, linear(nat_eq_true(low, high, same), below)), lambda no: no)


def put_elsewhere(frame: Fn[Nat, Nat], place: Nat, value: Nat, other: Nat, below: Eq[other < place, True]) -> Eq[
    put(frame, place, value)(other), frame(other)
]:
    return rewrite(below_differs(other, place, below), Refl())


def put_here(frame: Fn[Nat, Nat], place: Nat, value: Nat) -> Eq[put(frame, place, value)(place), value]:
    return rewrite(nat_eq_refl(place), Refl())


def copied_above(frame: Fn[Nat, Nat], place: Nat, values: list[Nat], other: Nat, below: Eq[other < place, True]) -> Eq[
    copied(frame, place, values)(other), frame(other)
]:
    """A loop leaves the words before its first place."""
    match values:
        case []:
            return Refl()
        case [value, *rest]:
            return trans(
                copied_above(put(frame, place, value), place + 1, rest, other, linear(below)),
                put_elsewhere(frame, place, value, other, below),
            )


def copied_words(frame: Fn[Nat, Nat], place: Nat, values: list[Nat]) -> Eq[read(copied(frame, place, values), place, length(values)), values]:
    """A loop leaves its values one after the other."""
    match values:
        case []:
            return Refl()
        case [value, *rest]:
            return rewrite(
                trans(copied_above(put(frame, place, value), place + 1, rest, place, linear()), put_here(frame, place, value)),
                cong(lambda tail: [value, *tail], copied_words(put(frame, place, value), place + 1, rest)),
            )


# -- what a call gives -----------------------------------------------------------

def tuple_words(items: Fn[Nat, Nat], receiver: Nat, given: list[Nat]) -> Eq[
    read(in_a_tuple(items, receiver, given), 0, length(given) + 1), [receiver, *given]
]:
    """The tuple for a binder."""
    return rewrite(
        trans(copied_above(put(items, 0, receiver), 1, given, 0, Refl()), put_here(items, 0, receiver)),
        cong(lambda tail: [receiver, *tail], copied_words(put(items, 0, receiver), 1, given)),
    )


def frame_words(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, first: Nat, rest: list[Nat]) -> Eq[
    read(in_a_frame(frame, captures, receiver, first, rest), 0, length(rest) + 3), [captures, receiver, first, *rest]
]:
    """The frame of a compiled body: its captures, and then its formals."""
    before = put(put(put(frame, 0, captures), 1, receiver), 2, first)
    return rewrite(
        copied_above(before, 3, rest, 0, Refl()), rewrite(copied_above(before, 3, rest, 1, Refl()), rewrite(
            copied_above(before, 3, rest, 2, Refl()),
            cong(lambda tail: [captures, receiver, first, *tail], copied_words(before, 3, rest)),
        )),
    )


def frame_words_alone(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, given: list[Nat]) -> Eq[
    read(in_a_frame_alone(frame, captures, receiver, given), 0, length(given) + 2), [captures, receiver, *given]
]:
    """The same where all arguments come together."""
    before = put(put(frame, 0, captures), 1, receiver)
    return rewrite(
        copied_above(before, 2, given, 0, Refl()), rewrite(
            copied_above(before, 2, given, 1, Refl()),
            cong(lambda tail: [captures, receiver, *tail], copied_words(before, 2, given)),
        ),
    )


def short_words(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, given: list[Nat], few: Eq[length(given) <= 3, True]) -> Eq[
    read(in_a_short_frame(frame, captures, receiver, given), 0, length(given) + 2), [captures, receiver, *given]
]:
    """The short frame."""
    match given:
        case []:
            return Refl()
        case [_]:
            return Refl()
        case [_, _]:
            return Refl()
        case [_, _, _]:
            return Refl()
        case [_, _, _, _, *rest]:
            return impossible(few)


# -- what a method holds -----------------------------------------------------------

def objects(address: Bool, offsets: list[Nat]) -> list[Nat]:
    """Those of these words that have an object in a new method."""
    match offsets:
        case []:
            return []
        case [offset, *rest]:
            if holds_an_object(address, offset):
                return [offset, *objects(address, rest)]
            return objects(address, rest)


def every_reference_is_seen(address: Bool) -> Eq[objects(address, visited()), taken(address)]:
    match address:
        case True:
            return Refl()
        case False:
            return Refl()


def every_reference_goes_back(address: Bool) -> Eq[objects(address, released()), taken(address)]:
    match address:
        case True:
            return Refl()
        case False:
            return Refl()


def holds(offsets: list[Nat], offset: Nat) -> Bool:
    match offsets:
        case []:
            return False
        case [one, *rest]:
            return one == offset or holds(rest, offset)


def code_is_no_object() -> And[Eq[holds(visited(), code_at()), False], Eq[holds(released(), code_at()), False]]:
    return Both(Refl(), Refl())
