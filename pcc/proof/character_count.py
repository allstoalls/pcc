"""A word has as many characters as the runtime counts for it, and four words of ASCII have 32.

A character begins at each byte but those from 128 to 191. ``_utf8_word_starts``
puts a flag in the lowest bit of each byte of a word that is one of them, and a
product adds the eight flags up in its highest byte. ``word_count``: what it
answers is the number of bytes of the word at which a character begins, and
``no_sign``: the product has no sign that the shift could spread.

``ascii_count``: where the test of four words finds nothing, that is 8 for each
of the four, and so the 32 that the runtime adds. ``begins`` is what the loop
over the last bytes asks, so all three ways count the same.

``character_count_source.py`` has the numbers as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.arithmetic import monus_back
from pcc.proof.character_count_source import begins, flag, four_words, marked, starts
from pcc.proof.finite import each_holds
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Both, Eq, Refl, cong, monus, subst, trans
from pcc.proof.runtime import Nat, linear


def nat_eq(a: Nat, b: Nat, same: Eq[a == b, True]) -> Eq[a, b]:
    return linear(same)


def one(byte: Nat) -> Nat:
    """1 for a byte at which a character begins."""
    return 1 if begins(byte) else 0


def flag_and_one(byte: Nat, inside: Eq[byte <= 255, True]) -> Eq[flag(byte) + one(byte), 1]:
    return nat_eq(flag(byte) + one(byte), 1, each_holds(lambda b: flag(b) + one(b) == 1, 255, byte, inside, Refl()))


def flags(a: Nat, b: Nat, c: Nat, d: Nat, e: Nat, f: Nat, g: Nat, h: Nat) -> Nat:
    """The number that these bytes write, the lowest first."""
    return (
        a + b * 256 + c * 65536 + d * 16777216 + e * 4294967296 + f * 1099511627776 + g * 281474976710656 + h * 72057594037927936
    )


def added_up(
    a: Nat, b: Nat, c: Nat, d: Nat, e: Nat, f: Nat, g: Nat, h: Nat,
    a1: Eq[a <= 1, True], b1: Eq[b <= 1, True], c1: Eq[c <= 1, True], d1: Eq[d <= 1, True],
    e1: Eq[e <= 1, True], f1: Eq[f <= 1, True], g1: Eq[g <= 1, True], h1: Eq[h <= 1, True],
) -> Eq[flags(a, b, c, d, e, f, g, h) * 72340172838076673 % 18446744073709551616 // 72057594037927936, a + b + c + d + e + f + g + h]:
    """The highest byte of the product has the sum of the flags."""
    whole = flags(a, b, c, d, e, f, g, h) * 72340172838076673
    under = flags(a, a + b, a + b + c, a + b + c + d, a + b + c + d + e, a + b + c + d + e + f, a + b + c + d + e + f + g, 0)
    low = flags(0, 0, 0, 0, 0, 0, 0, a + b + c + d + e + f + g + h) + under
    high = flags(b + c + d + e + f + g + h, c + d + e + f + g + h, d + e + f + g + h, e + f + g + h, f + g + h, g + h, h, 0)
    match division_unique(
        whole, 18446744073709551616, high, low, linear(), linear(a1, b1, c1, d1, e1, f1, g1, h1), Refl(),
    ):
        case Both(_, rest):
            match division_unique(
                low, 72057594037927936, a + b + c + d + e + f + g + h, under, linear(), linear(a1, b1, c1, d1, e1, f1, g1, h1), Refl(),
            ):
                case Both(top, _):
                    return trans(cong(lambda n: n // 72057594037927936, rest), top)


def left_of_eight(flagged: Nat, begun: Nat, both: Eq[flagged + begun, 8]) -> Eq[monus(8, flagged), begun]:
    return linear(both, monus_back(8, flagged, linear(both)))


def at_most_one(byte: Nat, inside: Eq[byte <= 255, True]) -> Eq[flag(byte) <= 1, True]:
    return linear(flag_and_one(byte, inside))


def word_count(
    a: Nat, b: Nat, c: Nat, d: Nat, e: Nat, f: Nat, g: Nat, h: Nat,
    a1: Eq[a <= 255, True], b1: Eq[b <= 255, True], c1: Eq[c <= 255, True], d1: Eq[d <= 255, True],
    e1: Eq[e <= 255, True], f1: Eq[f <= 255, True], g1: Eq[g <= 255, True], h1: Eq[h <= 255, True],
) -> Eq[
    starts(flags(flag(a), flag(b), flag(c), flag(d), flag(e), flag(f), flag(g), flag(h))),
    one(a) + one(b) + one(c) + one(d) + one(e) + one(f) + one(g) + one(h),
]:
    """The function counts the bytes of the word at which a character begins."""
    sum = flag(a) + flag(b) + flag(c) + flag(d) + flag(e) + flag(f) + flag(g) + flag(h)
    return trans(
        cong(lambda n: monus(8, n), added_up(
            flag(a), flag(b), flag(c), flag(d), flag(e), flag(f), flag(g), flag(h),
            at_most_one(a, a1), at_most_one(b, b1), at_most_one(c, c1), at_most_one(d, d1),
            at_most_one(e, e1), at_most_one(f, f1), at_most_one(g, g1), at_most_one(h, h1),
        )),
        left_of_eight(sum, one(a) + one(b) + one(c) + one(d) + one(e) + one(f) + one(g) + one(h), linear(
            flag_and_one(a, a1), flag_and_one(b, b1), flag_and_one(c, c1), flag_and_one(d, d1),
            flag_and_one(e, e1), flag_and_one(f, f1), flag_and_one(g, g1), flag_and_one(h, h1),
        )),
    )


def no_sign(
    a: Nat, b: Nat, c: Nat, d: Nat, e: Nat, f: Nat, g: Nat, h: Nat,
    a1: Eq[a <= 1, True], b1: Eq[b <= 1, True], c1: Eq[c <= 1, True], d1: Eq[d <= 1, True],
    e1: Eq[e <= 1, True], f1: Eq[f <= 1, True], g1: Eq[g <= 1, True], h1: Eq[h <= 1, True],
) -> Eq[flags(a, b, c, d, e, f, g, h) * 72340172838076673 % 18446744073709551616 // 72057594037927936 < 128, True]:
    """The highest byte is below 128, so a shift that keeps the sign is one that has none."""
    return linear(added_up(a, b, c, d, e, f, g, h, a1, b1, c1, d1, e1, f1, g1, h1), a1, b1, c1, d1, e1, f1, g1, h1)


def begins_there(byte: Nat, inside: Eq[byte <= 255, True], quiet: Eq[marked(byte), False]) -> Eq[one(byte), 1]:
    """An unmarked byte begins a character."""
    known = each_holds(lambda b: marked(b) or one(b) == 1, 255, byte, inside, Refl())
    return nat_eq(one(byte), 1, subst(lambda mark: Eq[mark or one(byte) == 1, True], quiet, known))


def ascii_count(
    a: Nat, b: Nat, c: Nat, d: Nat, e: Nat, f: Nat, g: Nat, h: Nat,
    a1: Eq[a <= 255, True], b1: Eq[b <= 255, True], c1: Eq[c <= 255, True], d1: Eq[d <= 255, True],
    e1: Eq[e <= 255, True], f1: Eq[f <= 255, True], g1: Eq[g <= 255, True], h1: Eq[h <= 255, True],
    a2: Eq[marked(a), False], b2: Eq[marked(b), False], c2: Eq[marked(c), False], d2: Eq[marked(d), False],
    e2: Eq[marked(e), False], f2: Eq[marked(f), False], g2: Eq[marked(g), False], h2: Eq[marked(h), False],
) -> Eq[starts(flags(flag(a), flag(b), flag(c), flag(d), flag(e), flag(f), flag(g), flag(h))), 8]:
    """A word in which the test finds nothing has eight characters."""
    return linear(
        word_count(a, b, c, d, e, f, g, h, a1, b1, c1, d1, e1, f1, g1, h1),
        begins_there(a, a1, a2), begins_there(b, b1, b2), begins_there(c, c1, c2), begins_there(d, d1, d2),
        begins_there(e, e1, e2), begins_there(f, f1, f2), begins_there(g, g1, g2), begins_there(h, h1, h2),
    )


def four_times() -> Eq[four_words(), 8 + 8 + 8 + 8]:
    return Refl()
