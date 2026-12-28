"""Filling a constant number of bytes writes these bytes and no other.

``every_byte``: each of the ``count`` bytes is in one of the stores.
``no_other``: no store reaches behind the last of them. The stores have 16
bytes each. The last one ends at the end of the bytes, and so writes some of
them once more.

``filled_bytes_source.py`` has the loop that places the stores as the x86-64
backend runs it.
"""
from __future__ import annotations

from pcc.proof.filled_bytes_source import store_place, stored
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, monus
from pcc.proof.runtime import Bool, Nat, linear, rewrite


def taken_back(count: Nat, less: Nat, given: Eq[less <= count, True]) -> Eq[monus(count, less) + less, count]:
    match less:
        case 0:
            return linear()
        case _:
            match count:
                case 0:
                    return absurd(linear(given))
                case _:
                    return linear(taken_back(count - 1, less - 1, linear(given)))


def inside(filled: Nat, count: Nat, room: Eq[16 <= count, True]) -> Eq[store_place(filled, count) + 16 <= count, True]:
    match known(filled + 16 <= count):
        case Inl(yes):
            return rewrite(yes, yes)
        case Inr(no):
            return rewrite(no, linear(taken_back(count, 16, room)))


def no_gap(filled: Nat, count: Nat, room: Eq[16 <= count, True]) -> Eq[store_place(filled, count) <= filled, True]:
    match known(filled + 16 <= count):
        case Inl(yes):
            return rewrite(yes, linear())
        case Inr(no):
            return rewrite(no, linear(no, taken_back(count, 16, room)))


def further(filled: Nat, count: Nat, room: Eq[16 <= count, True], more: Eq[filled < count, True]) -> Eq[
        filled < store_place(filled, count) + 16, True]:
    match known(filled + 16 <= count):
        case Inl(yes):
            return rewrite(yes, linear())
        case Inr(no):
            return rewrite(no, linear(more, taken_back(count, 16, room)))


def from_here(turns: Nat, filled: Nat, count: Nat, byte: Nat, room: Eq[16 <= count, True], enough: Eq[count <= filled + turns, True],
              after: Eq[filled <= byte, True], before: Eq[byte < count, True]) -> Eq[stored(turns, filled, count, byte), True]:
    match turns:
        case 0:
            return absurd(linear(enough, after, before))
        case _:
            more: Eq[filled < count, True] = linear(after, before)
            start: Eq[store_place(filled, count) <= byte, True] = linear(no_gap(filled, count, room), after)
            match known(byte < store_place(filled, count) + 16):
                case Inl(yes):
                    return rewrite(more, rewrite(start, rewrite(yes, Refl())))
                case Inr(no):
                    return rewrite(more, rewrite(start, rewrite(no, from_here(
                        turns - 1, store_place(filled, count) + 16, count, byte, room,
                        linear(enough, further(filled, count, room, more)), linear(no), before))))


def every_byte(count: Nat, byte: Nat, room: Eq[16 <= count, True], before: Eq[byte < count, True]) -> Eq[stored(count, 0, count, byte), True]:
    return from_here(count, 0, count, byte, room, linear(), Refl(), before)


def no_other(turns: Nat, filled: Nat, count: Nat, byte: Nat, room: Eq[16 <= count, True], behind: Eq[count <= byte, True]) -> Eq[
        stored(turns, filled, count, byte), False]:
    match turns:
        case 0:
            return Refl()
        case _:
            match known(filled < count):
                case Inl(more):
                    past: Eq[byte < store_place(filled, count) + 16, False] = linear(inside(filled, count, room), behind)
                    start: Eq[store_place(filled, count) <= byte, True] = linear(inside(filled, count, room), behind)
                    return rewrite(more, rewrite(start, rewrite(past, no_other(
                        turns - 1, store_place(filled, count) + 16, count, byte, room, behind))))
                case Inr(done):
                    return rewrite(done, Refl())
