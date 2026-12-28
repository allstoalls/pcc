"""The lowest mark on a word is at the first byte that is looked for.

``pcc_memchr`` puts the complement of the target in each byte of the word, so a
byte is 255 where it is the target, and nowhere else. It takes each byte from
254 and marks those whose top bit stays set. A byte can take one from the byte
above it, and that one may then have a mark without being the target.

``same_mark``: up to the first byte that is the target there is no mark and
nothing is taken, and that byte has one. So the lowest mark is at the first
target, and a word without a target has no mark.
``counted_place``: the product by which the function counts the bytes under the
lowest mark gives their number, for each place in a word.

``first_byte_source.py`` has the arithmetic as the runtime has it. That the
words are looked at from the first to the last, and the last one only when
those before it have no target, is read there and not proved.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right
from pcc.proof.finite import each, each_holds
from pcc.proof.first_byte_source import counted, goes_on, marked, under
from pcc.proof.prelude import Eq, Refl, cong, sym
from pcc.proof.runtime import Bool, Nat, suc


def small(word: list[Nat]) -> Bool:
    match word:
        case []:
            return True
        case [byte, *rest]:
            return byte <= 255 and small(rest)


def targets(word: list[Nat]) -> list[Bool]:
    """Which bytes are the target."""
    match word:
        case []:
            return []
        case [byte, *rest]:
            return [byte == 255, *targets(rest)]


def marks(word: list[Nat], borrow: Bool) -> list[Bool]:
    """The marks that the function gives to these bytes, after this borrow from below them."""
    match word:
        case []:
            return []
        case [byte, *rest]:
            return [marked(byte, borrow), *marks(rest, goes_on(byte, borrow))]


def place(found: list[Bool]) -> Nat:
    """How many bytes there are under the first that is found."""
    match found:
        case []:
            return 0
        case [here, *rest]:
            return 0 if here else suc(place(rest))


def some(found: list[Bool]) -> Bool:
    match found:
        case []:
            return False
        case [here, *rest]:
            return here or some(rest)


def alike(a: Bool, b: Bool) -> Bool:
    return b if a else not b


def alike_same(a: Bool, b: Bool, yes: Eq[alike(a, b), True]) -> Eq[a, b]:
    if a:
        if b:
            return Refl()
        return sym(yes)
    if b:
        return yes
    return Refl()


def each_byte(byte: Nat, inside: Eq[byte <= 255, True]) -> Eq[alike(marked(byte, False), byte == 255) and alike(goes_on(byte, False), byte == 255), True]:
    """Without a borrow, a byte is marked and takes one from the next byte if it is the target, and else neither."""
    return each_holds(lambda b: alike(marked(b, False), b == 255) and alike(goes_on(b, False), b == 255), 255, byte, inside, Refl())


def mark_is_target(byte: Nat, inside: Eq[byte <= 255, True]) -> Eq[marked(byte, False), byte == 255]:
    both = each_byte(byte, inside)
    return alike_same(marked(byte, False), byte == 255, band_left(alike(marked(byte, False), byte == 255), alike(goes_on(byte, False), byte == 255), both))


def borrow_is_target(byte: Nat, inside: Eq[byte <= 255, True]) -> Eq[goes_on(byte, False), byte == 255]:
    both = each_byte(byte, inside)
    return alike_same(goes_on(byte, False), byte == 255, band_right(alike(marked(byte, False), byte == 255), alike(goes_on(byte, False), byte == 255), both))


def one_byte(
    mark: Bool, taken: Bool, target: Bool, rest: list[Nat], marks_it: Eq[mark, target], takes: Eq[taken, target],
    later: Eq[place(marks(rest, False)), place(targets(rest))]
) -> Eq[0 if mark else suc(place(marks(rest, taken))), 0 if target else suc(place(targets(rest)))]:
    match marks_it, takes:
        case Refl(), Refl():
            if target:
                return Refl()
            return cong(suc, later)


def same_mark(word: list[Nat], inside: Eq[small(word), True]) -> Eq[place(marks(word, False)), place(targets(word))]:
    """The lowest mark is at the first byte that is the target."""
    match word:
        case []:
            return Refl()
        case [byte, *rest]:
            low = band_left(byte <= 255, small(rest), inside)
            return one_byte(
                marked(byte, False), goes_on(byte, False), byte == 255, rest, mark_is_target(byte, low), borrow_is_target(byte, low),
                same_mark(rest, band_right(byte <= 255, small(rest), inside)),
            )


def one_more(
    mark: Bool, taken: Bool, target: Bool, rest: list[Nat], marks_it: Eq[mark, target], takes: Eq[taken, target],
    later: Eq[some(marks(rest, False)), some(targets(rest))]
) -> Eq[mark or some(marks(rest, taken)), target or some(targets(rest))]:
    match marks_it, takes:
        case Refl(), Refl():
            if target:
                return Refl()
            return later


def marked_if_there(word: list[Nat], inside: Eq[small(word), True]) -> Eq[some(marks(word, False)), some(targets(word))]:
    """A word has a mark if and only if it has the target."""
    match word:
        case []:
            return Refl()
        case [byte, *rest]:
            low = band_left(byte <= 255, small(rest), inside)
            return one_more(
                marked(byte, False), goes_on(byte, False), byte == 255, rest, mark_is_target(byte, low), borrow_is_target(byte, low),
                marked_if_there(rest, band_right(byte <= 255, small(rest), inside)),
            )


def unders(found: list[Bool], borrow: Bool) -> list[Nat]:
    """The bytes of ``below``: the one that is taken from ``lowest`` goes up to its first mark."""
    match found:
        case []:
            return []
        case [here, *rest]:
            return [under(here, borrow), *unders(rest, borrow and not here)]


def ones(count: Nat, found: list[Bool]) -> list[Nat]:
    """Bytes for these marks, of which this many of the lowest are 1 and the others 0."""
    match found:
        case []:
            return []
        case [_, *rest]:
            match count:
                case 0:
                    return [0, *ones(0, rest)]
                case _:
                    return [1, *ones(count - 1, rest)]


def none_above(found: list[Bool]) -> Eq[unders(found, False), ones(0, found)]:
    match found:
        case []:
            return Refl()
        case [here, *rest]:
            if here:
                return cong(lambda more: [0, *more], none_above(rest))
            return cong(lambda more: [0, *more], none_above(rest))


def ones_below(found: list[Bool]) -> Eq[unders(found, True), ones(place(found), found)]:
    """``below`` has a 1 in each byte under the lowest mark, and nothing above."""
    match found:
        case []:
            return Refl()
        case [here, *rest]:
            if here:
                return cong(lambda more: [0, *more], none_above(rest))
            return cong(lambda more: [1, *more], ones_below(rest))


def counted_place(count: Nat, inside: Eq[count <= 7, True]) -> Eq[counted(count) == count, True]:
    """The product counts them."""
    return each_holds(lambda n: counted(n) == n, 7, count, inside, Refl())
