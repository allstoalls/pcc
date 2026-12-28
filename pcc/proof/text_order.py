"""A test of a str against one ASCII character answers the order of their bytes.

``before`` and ``behind`` are the order of two rows of bytes: the first place
where they differ decides, and a row that ends there comes first. The byte
after the text of a str is NUL, and the character is not (``ends``,
``letter``), so an empty str needs no test of its own.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear
from pcc.proof.text_order_source import less, more, not_less, not_more


def other(b: Bool) -> Bool:
    return False if b else True


def before(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], at: Nat, rest: Nat) -> Bool:
    """Whether the ``n`` bytes ``a`` come before the ``at + rest`` bytes ``b``, alike up to ``at``."""
    match rest:
        case 0:
            return False
        case _:
            return True if n <= at else (True if a(at) < b(at) else (before(a, n, b, at + 1, rest - 1) if a(at) == b(at) else False))


def behind(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], at: Nat, rest: Nat) -> Bool:
    """Whether they come after them."""
    match rest:
        case 0:
            return at < n
        case _:
            return False if n <= at else (True if b(at) < a(at) else (behind(a, n, b, at + 1, rest - 1) if a(at) == b(at) else False))


def ways(ended: Bool, sure: Bool, alike: Bool, rest: Bool, at_end: Bool) -> Bool:
    return at_end if ended else (True if sure else (rest if alike else False))


def way_end(ended: Bool, sure: Bool, alike: Bool, rest: Bool, at_end: Bool, one: Eq[ended, True]) -> Eq[ways(ended, sure, alike, rest, at_end), at_end]:
    return subst(lambda c: Eq[ways(c, sure, alike, rest, at_end), at_end], sym(one), Refl())


def way_sure(ended: Bool, sure: Bool, alike: Bool, rest: Bool, at_end: Bool, one: Eq[ended, False], two: Eq[sure, True]) -> Eq[
    ways(ended, sure, alike, rest, at_end), True
]:
    inner = subst(lambda c: Eq[ways(False, c, alike, rest, at_end), True], sym(two), Refl())
    return subst(lambda c: Eq[ways(c, sure, alike, rest, at_end), True], sym(one), inner)


def way_rest(ended: Bool, sure: Bool, alike: Bool, rest: Bool, at_end: Bool, one: Eq[ended, False], two: Eq[sure, False], three: Eq[alike, True]) -> Eq[
    ways(ended, sure, alike, rest, at_end), rest
]:
    last = subst(lambda c: Eq[ways(False, False, c, rest, at_end), rest], sym(three), Refl())
    inner = subst(lambda c: Eq[ways(False, c, alike, rest, at_end), rest], sym(two), last)
    return subst(lambda c: Eq[ways(c, sure, alike, rest, at_end), rest], sym(one), inner)


def way_none(ended: Bool, sure: Bool, alike: Bool, rest: Bool, at_end: Bool, one: Eq[ended, False], two: Eq[sure, False], three: Eq[alike, False]) -> Eq[
    ways(ended, sure, alike, rest, at_end), False
]:
    last = subst(lambda c: Eq[ways(False, False, c, rest, at_end), False], sym(three), Refl())
    inner = subst(lambda c: Eq[ways(False, c, alike, rest, at_end), False], sym(two), last)
    return subst(lambda c: Eq[ways(c, sure, alike, rest, at_end), False], sym(one), inner)


def nul(a: Fn[Nat, Nat], n: Nat, ends: Eq[a(n), 0], empty: Eq[n <= 0, True]) -> Eq[a(0), 0]:
    none: Eq[n, 0] = linear(empty)
    return subst(lambda k: Eq[a(k), 0], none, ends)


def not_empty(a: Fn[Nat, Nat], n: Nat, ends: Eq[a(n), 0], there: Eq[1 <= a(0), True]) -> Eq[n <= 0, False]:
    match look(n <= 0):
        case Inl(empty):
            return absurd(linear(nul(a, n, ends, empty), there))
        case Inr(some):
            return some


def less_is_before(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[
    less(a(0), b(0), n), before(a, n, b, 0, 1)
]:
    match look(n <= 0):
        case Inl(empty):
            low: Eq[a(0) < b(0), True] = linear(nul(a, n, ends, empty), letter)
            return trans(low, sym(way_end(n <= 0, a(0) < b(0), a(0) == b(0), False, True, empty)))
        case Inr(some):
            match look(a(0) < b(0)):
                case Inl(low):
                    return trans(low, sym(way_sure(n <= 0, a(0) < b(0), a(0) == b(0), False, True, some, low)))
                case Inr(high):
                    match look(a(0) == b(0)):
                        case Inl(same):
                            return trans(high, sym(way_rest(n <= 0, a(0) < b(0), a(0) == b(0), False, True, some, high, same)))
                        case Inr(unlike):
                            return trans(high, sym(way_none(n <= 0, a(0) < b(0), a(0) == b(0), False, True, some, high, unlike)))


def not_less_is_not_before(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[
    not_less(a(0), b(0), n), other(before(a, n, b, 0, 1))
]:
    turned = subst(lambda c: Eq[other(less(a(0), b(0), n)), other(c)], less_is_before(a, n, b, letter, ends), Refl())
    match look(a(0) < b(0)):
        case Inl(low):
            here: Eq[b(0) <= a(0), False] = linear(low)
            return trans(here, trans(sym(subst(lambda c: Eq[other(c), False], sym(low), Refl())), turned))
        case Inr(high):
            there: Eq[b(0) <= a(0), True] = linear(high)
            return trans(there, trans(sym(subst(lambda c: Eq[other(c), True], sym(high), Refl())), turned))


def twice(b: Bool) -> Eq[b, other(False if b else True)]:
    if b:
        return Refl()
    else:
        return Refl()


def differ(first: Nat, second: Nat, apart: Eq[first < second, True]) -> Eq[first == second, False]:
    match look(first == second):
        case Inl(same):
            return absurd(linear(nat_eq_true(first, second, same), apart))
        case Inr(unlike):
            return unlike


def longer(n: Nat, some: Eq[n <= 0, False]) -> Eq[False if n == 1 else True, 1 < n]:
    match look(n == 1):
        case Inl(one):
            short: Eq[1 < n, False] = linear(nat_eq_true(n, 1, one))
            return subst(lambda c: Eq[False if n == 1 else True, c], sym(short), subst(lambda c: Eq[False if c else True, False], sym(one), Refl()))
        case Inr(more_than):
            match look(1 < n):
                case Inl(long):
                    return subst(lambda c: Eq[False if n == 1 else True, c], sym(long), subst(lambda c: Eq[False if c else True, True], sym(more_than), Refl()))
                case Inr(short):
                    one: Eq[n, 1] = linear(short, some)
                    return absurd(true_is_false(n == 1, subst(lambda k: Eq[k == 1, True], sym(one), Refl()), more_than))


def turned_answer(first: Nat, letter: Nat, length: Nat) -> Eq[not_more(first, letter, length), other(more(first, letter, length))]:
    match look(first < letter):
        case Inl(low):
            high: Eq[letter < first, False] = linear(low)
            unlike: Eq[first == letter, False] = differ(first, letter, linear(low))
            left = way_sure(False, first < letter, first == letter, length == 1, False, Refl(), low)
            right = way_none(False, letter < first, first == letter, False if length == 1 else True, False, Refl(), high, unlike)
            return trans(left, sym(subst(lambda c: Eq[other(c), True], sym(right), Refl())))
        case Inr(up):
            match look(first == letter):
                case Inl(same):
                    level: Eq[letter < first, False] = linear(nat_eq_true(first, letter, same))
                    left = way_rest(False, first < letter, first == letter, length == 1, False, Refl(), up, same)
                    right = way_rest(False, letter < first, first == letter, False if length == 1 else True, False, Refl(), level, same)
                    return trans(left, trans(twice(length == 1), sym(subst(lambda c: Eq[other(c), other(False if length == 1 else True)], sym(right), Refl()))))
                case Inr(unlike):
                    match look(letter < first):
                        case Inl(high):
                            left = way_none(False, first < letter, first == letter, length == 1, False, Refl(), up, unlike)
                            right = way_sure(False, letter < first, first == letter, False if length == 1 else True, False, Refl(), high)
                            return trans(left, sym(subst(lambda c: Eq[other(c), False], sym(right), Refl())))
                        case Inr(down):
                            alike: Eq[first, letter] = linear(up, down)
                            return absurd(true_is_false(first == letter, subst(lambda k: Eq[k == letter, True], sym(alike), nat_eq_refl(letter)), unlike))


def more_is_behind(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[
    more(a(0), b(0), n), behind(a, n, b, 0, 1)
]:
    match look(b(0) < a(0)):
        case Inl(high):
            some: Eq[n <= 0, False] = not_empty(a, n, ends, linear(high))
            left = way_sure(False, b(0) < a(0), a(0) == b(0), False if n == 1 else True, False, Refl(), high)
            return trans(left, sym(way_sure(n <= 0, b(0) < a(0), a(0) == b(0), 1 < n, False, some, high)))
        case Inr(low):
            match look(a(0) == b(0)):
                case Inl(same):
                    some: Eq[n <= 0, False] = not_empty(a, n, ends, linear(nat_eq_true(a(0), b(0), same), letter))
                    left = way_rest(False, b(0) < a(0), a(0) == b(0), False if n == 1 else True, False, Refl(), low, same)
                    right = way_rest(n <= 0, b(0) < a(0), a(0) == b(0), 1 < n, False, some, low, same)
                    return trans(left, trans(longer(n, some), sym(right)))
                case Inr(unlike):
                    left = way_none(False, b(0) < a(0), a(0) == b(0), False if n == 1 else True, False, Refl(), low, unlike)
                    match look(n <= 0):
                        case Inl(empty):
                            return trans(left, sym(way_end(n <= 0, b(0) < a(0), a(0) == b(0), 1 < n, False, empty)))
                        case Inr(some):
                            return trans(left, sym(way_none(n <= 0, b(0) < a(0), a(0) == b(0), 1 < n, False, some, low, unlike)))


def not_more_is_not_behind(a: Fn[Nat, Nat], n: Nat, b: Fn[Nat, Nat], letter: Eq[1 <= b(0), True], ends: Eq[a(n), 0]) -> Eq[
    not_more(a(0), b(0), n), other(behind(a, n, b, 0, 1))
]:
    turned = subst(lambda c: Eq[other(more(a(0), b(0), n)), other(c)], more_is_behind(a, n, b, letter, ends), Refl())
    return trans(turned_answer(a(0), b(0), n), turned)
