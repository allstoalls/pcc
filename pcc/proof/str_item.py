"""Character number i of a text with as many characters as bytes is its byte number i.

``py_str_index`` gives the ASCII character that stands at the byte whose number
is the index, where the text knows that it has as many characters as bytes.
``same_place``: ``_str_item``, which it asks for every other text, finds the
character at that byte too. ``one_byte``: it takes one byte for it, as every
byte there is ASCII, and asks for the same object.

``each_is_one_byte``: a text is characters of at least one byte each, so with
no more bytes than characters each has one, and a character of one byte is
ASCII in UTF-8. That the count that the text knows is that of its characters,
and that a str is UTF-8, are premises.

``str_item_source.py`` has the numbers as the runtime counts them.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, both, nat_eq_of_eq
from pcc.proof.integer import int_eq_of_eq
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Int, Nat, impossible, linear, nonneg, suc
from pcc.proof.str_item_source import byte_offset, normalise_index, width


def inside(low: Bool, high: Bool, place: Int, size: Int, beyond: Eq[size <= place, high], there: Eq[(-1 if low or high else place) < 0, False]) -> Eq[
        size <= (-1 if low or high else place), False]:
    if low:
        return impossible(there)
    if high:
        return impossible(there)
    return beyond


def before_end(i: Int, size: Int, there: Eq[normalise_index(i, size) < 0, False]) -> Eq[size <= normalise_index(i, size), False]:
    """A place that was found is less than the size."""
    place = i + size if i < 0 else i
    return inside(place < 0, size <= place, place, size, Refl(), there)


def its_number(place: Int, size: Int, skipped: Int, high: Bool, same: Bool, less: Eq[high, False], yes: Eq[same, True]) -> Eq[
        size if high else (place if same else skipped), place]:
    match less, yes:
        case Refl(), Refl():
            return Refl()


def offset_of(place: Int, size: Int, skipped: Int, there: Eq[place < 0, False], beyond: Eq[size <= place, False]) -> Eq[
        byte_offset(place, size, size, skipped), place]:
    match place:
        case nonneg(k):
            match k:
                case 0:
                    return Refl()
                case _:
                    return its_number(nonneg(k), size, skipped, size <= nonneg(k), size == size, beyond, int_eq_of_eq(size, size, Refl()))
        case _:
            return impossible(there)


def same_place(i: Int, size: Int, skipped: Int, there: Eq[normalise_index(i, size) < 0, False]) -> Eq[
        byte_offset(normalise_index(i, size), size, size, skipped), normalise_index(i, size)]:
    """The byte where ``_str_item`` finds the character is the one that ``py_str_index`` reads."""
    return offset_of(normalise_index(i, size), size, skipped, there, before_end(i, size, there))


def taken(low: Bool, high: Bool, ascii: Bool, wide: Int) -> Int:
    return 0 if low else (0 if high else (1 if ascii else wide))


def one(low: Bool, high: Bool, ascii: Bool, wide: Int, a: Eq[low, False], b: Eq[high, False], c: Eq[ascii, True]) -> Eq[
        taken(low, high, ascii, wide), nonneg(1)]:
    match a, b, c:
        case Refl(), Refl(), Refl():
            return Refl()


def one_byte(i: Int, size: Int, byte: Int, wide: Int, there: Eq[normalise_index(i, size) < 0, False], ascii: Eq[byte < 128, True]) -> Eq[
        width(normalise_index(i, size), size, byte, wide), nonneg(1)]:
    """The character takes one byte, so ``py_str_char_at_byte`` asks for the same object."""
    return one(normalise_index(i, size) < 0, size <= normalise_index(i, size), byte < 128, wide, there, before_end(i, size, there), ascii)


def total(widths: list[Nat]) -> Nat:
    """The bytes of a text, from how many each of its characters takes."""
    match widths:
        case []:
            return 0
        case [width, *rest]:
            return width + total(rest)


def characters(widths: list[Nat]) -> Nat:
    match widths:
        case []:
            return 0
        case [_, *rest]:
            return suc(characters(rest))


def some_bytes(widths: list[Nat]) -> Bool:
    match widths:
        case []:
            return True
        case [width, *rest]:
            return 1 <= width and some_bytes(rest)


def single(widths: list[Nat]) -> Bool:
    match widths:
        case []:
            return True
        case [width, *rest]:
            return width == 1 and single(rest)


def no_fewer(widths: list[Nat], full: Eq[some_bytes(widths), True]) -> Eq[characters(widths) <= total(widths), True]:
    match widths:
        case []:
            return Refl()
        case [width, *rest]:
            return linear(band_left(1 <= width, some_bytes(rest), full), no_fewer(rest, band_right(1 <= width, some_bytes(rest), full)))


def each_is_one_byte(widths: list[Nat], full: Eq[some_bytes(widths), True], alike: Eq[total(widths), characters(widths)]) -> Eq[single(widths), True]:
    """A text with as many characters as bytes has only characters of one byte."""
    match widths:
        case []:
            return Refl()
        case [width, *rest]:
            here = band_left(1 <= width, some_bytes(rest), full)
            others = band_right(1 <= width, some_bytes(rest), full)
            more = no_fewer(rest, others)
            return both(nat_eq_of_eq(width, 1, linear(here, more, alike)), each_is_one_byte(rest, others, linear(here, more, alike)))
