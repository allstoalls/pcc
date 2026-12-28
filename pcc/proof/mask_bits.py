"""A mask gives the same numbers when it is taken apart.

``self_backend_x86_mir._bits`` lists the set bits of a mask, lowest first. It
leaves out the clear bits below the lowest set one, lists the next sixty bits
by themselves and goes on with the mask above them. ``in_words_as_at_once``:
the list is the one that a walk through the whole mask gives, for a mask of any
width and for any number of bits at once. ``bits_of_both`` is the
step: the numbers of a mask are those of its low part and then those of its
high part, counted from where the low part ends.

A mask is here the list of its bits, lowest first. Below the word the function
finds the lowest set bit with ``word & -word`` as it did for the whole mask.
"""
from __future__ import annotations

from pcc.proof.lists import append, dropped, length, taken, taken_dropped
from pcc.proof.prelude import Eq, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear


def bits(mask: list[Bool], base: Nat) -> list[Nat]:
    """The numbers of the set bits, counted from ``base``."""
    match mask:
        case []:
            return []
        case [bit, *rest]:
            others: list[Nat] = bits(rest, base + 1)
            one_more: list[Nat] = [base, *others]
            return one_more if bit else others


def bits_of_both(low: list[Bool], high: list[Bool], base: Nat) -> Eq[
    bits(append(low, high), base), append(bits(low, base), bits(high, base + length(low)))
]:
    match low:
        case []:
            here: Eq[base, base + 0] = linear()
            return cong(lambda at: bits(high, at), here)
        case [bit, *rest]:
            on: Eq[base + 1 + length(rest), base + length([bit, *rest])] = linear()
            later: Eq[bits(append(rest, high), base + 1), append(bits(rest, base + 1), bits(high, base + length([bit, *rest])))] = trans(
                bits_of_both(rest, high, base + 1), cong(lambda at: append(bits(rest, base + 1), bits(high, at)), on))
            match bit:
                case True:
                    return cong(lambda numbers: [base, *numbers], later)
                case False:
                    return later


def without_clear(mask: list[Bool]) -> list[Bool]:
    """The mask from its lowest set bit on."""
    match mask:
        case []:
            return []
        case [bit, *rest]:
            whole: list[Bool] = [bit, *rest]
            return whole if bit else without_clear(rest)


def clear_below(mask: list[Bool]) -> Nat:
    match mask:
        case []:
            return 0
        case [bit, *rest]:
            return 0 if bit else 1 + clear_below(rest)


def clear_has_none(mask: list[Bool], base: Nat) -> Eq[bits(mask, base), bits(without_clear(mask), base + clear_below(mask))]:
    match mask:
        case []:
            return Refl()
        case [bit, *rest]:
            match bit:
                case True:
                    here: Eq[base, base + 0] = linear()
                    return cong(lambda at: bits([True, *rest], at), here)
                case False:
                    on: Eq[base + 1 + clear_below(rest), base + (1 + clear_below(rest))] = linear()
                    return trans(clear_has_none(rest, base + 1), cong(lambda at: bits(without_clear(rest), at), on))


def counted_from_the_word(mask: list[Bool], word: Nat, base: Nat) -> Eq[
    bits(dropped(mask, word), base + length(taken(mask, word))), bits(dropped(mask, word), base + word)
]:
    """Where the low part has fewer than ``word`` bits, no high part is left."""
    match word, mask:
        case (0, _):
            return Refl()
        case (_, []):
            return Refl()
        case (_, [bit, *rest]):
            high = dropped(rest, word - 1)
            one: Eq[base + (length(taken(rest, word - 1)) + 1), base + 1 + length(taken(rest, word - 1))] = linear()
            on: Eq[base + 1 + (word - 1), base + word] = linear()
            return trans(
                cong(lambda at: bits(high, at), one),
                trans(counted_from_the_word(rest, word - 1, base + 1), cong(lambda at: bits(high, at), on)))


def in_words(steps: Nat, word: Nat, mask: list[Bool], base: Nat) -> list[Nat]:
    """What the function lists in ``steps`` rounds, ``word`` bits at once, and
    the rest of the mask at the end."""
    match steps:
        case 0:
            return bits(mask, base)
        case _:
            low = taken(without_clear(mask), word)
            return append(
                bits(low, base + clear_below(mask)),
                in_words(steps - 1, word, dropped(without_clear(mask), word), base + clear_below(mask) + word))


def in_words_as_at_once(steps: Nat, word: Nat, mask: list[Bool], base: Nat) -> Eq[in_words(steps, word, mask, base), bits(mask, base)]:
    match steps:
        case 0:
            return Refl()
        case _:
            found = without_clear(mask)
            start = base + clear_below(mask)
            low = taken(found, word)
            high = dropped(found, word)
            rest: Eq[in_words(steps - 1, word, high, start + word), bits(high, start + length(low))] = trans(
                in_words_as_at_once(steps - 1, word, high, start + word), sym(counted_from_the_word(found, word, start)))
            return trans(
                cong(lambda numbers: append(bits(low, start), numbers), rest),
                trans(
                    sym(bits_of_both(low, high, start)),
                    trans(cong(lambda whole: bits(whole, start), taken_dropped(found, word)), sym(clear_has_none(mask, base)))))


def needs_no_bit(live: Bool, defined: Bool, crossing: Bool, used: Eq[live and not crossing, False]) -> Eq[
    live and not (defined and crossing), live and not defined
]:
    """``_liveness`` gives a definition a bit only if some block takes the value
    from another: no other value is ever live where one block goes to the next."""
    match live, crossing:
        case True, False:
            return impossible(used)
        case True, True:
            match defined:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case False, _:
            return Refl()
