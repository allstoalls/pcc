"""What a method object holds and the words that a call of it gives, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_kept_method``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def put(frame: Fn[Nat, Nat], place: Nat, value: Nat) -> Fn[Nat, Nat]:
    return lambda other: value if other == place else frame(other)


def copied(frame: Fn[Nat, Nat], place: Nat, values: list[Nat]) -> Fn[Nat, Nat]:
    """A loop that writes one value after the other, from ``place`` on."""
    match values:
        case []:
            return frame
        case [value, *rest]:
            return copied(put(frame, place, value), place + 1, rest)


def in_a_tuple(items: Fn[Nat, Nat], receiver: Nat, given: list[Nat]) -> Fn[Nat, Nat]:
    """``_receiver_and``: the arguments for a binder."""
    return copied(put(items, 0, receiver), 1, given)


def in_a_frame(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, first: Nat, rest: list[Nat]) -> Fn[Nat, Nat]:
    """``_vector_call_bound`` for a method, where the first value comes apart from the others."""
    return copied(put(put(put(frame, 0, captures), 1, receiver), 2, first), 3, rest)


def in_a_frame_alone(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, given: list[Nat]) -> Fn[Nat, Nat]:
    """The same where all values come together."""
    return copied(put(put(frame, 0, captures), 1, receiver), 2, given)


def in_a_short_frame(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, given: list[Nat]) -> Fn[Nat, Nat]:
    """``_call_plain_method``, which gets three values at most. Without one, ``first`` is NULL."""
    match given:
        case []:
            return put(put(put(frame, 0, captures), 1, receiver), 2, 0)
        case [first]:
            return put(put(put(frame, 0, captures), 1, receiver), 2, first)
        case [first, second]:
            return put(put(put(put(frame, 0, captures), 1, receiver), 2, first), 3, second)
        case [first, second, third, *_]:
            return put(put(put(put(put(frame, 0, captures), 1, receiver), 2, first), 3, second), 4, third)


def holds_an_object(address: Bool, offset: Nat) -> Bool:
    """Whether this word of a new method has an object. ``address``: the method is one of a C function, which is none."""
    return offset == 80 or (offset == 64 and not address)


def taken(address: Bool) -> list[Nat]:
    """The words for which ``_new_method`` takes a reference."""
    return [80] if address else [64, 80]


def code_at() -> Nat:
    """The word with the address of a C function."""
    return 16


def visited() -> list[Nat]:
    """The words of a function object that the collector goes to."""
    return [24, 32, 64, 80, 88]


def released() -> list[Nat]:
    """The words whose references ``py_dealloc_func`` gives back."""
    return [24, 32, 64, 80, 88]
