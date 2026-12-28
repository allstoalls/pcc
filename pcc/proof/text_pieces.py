"""The loads of a test against a short literal compare its bytes and no others.

``enough``: if every load agrees, all bytes of the literal do. ``needed``: if
the bytes agree, every load does. ``inside``: no load reads past the last
byte of the literal, so none reads past the str, which is as long at least.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, both, monus_back, nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, monus, subst, sym
from pcc.proof.runtime import Bool, Fn, Nat, linear
from pcc.proof.text_pieces_source import second_place, single, size_of, taken


def alike(a: Fn[Nat, Nat], b: Fn[Nat, Nat], at: Nat, size: Nat) -> Bool:
    """``size`` bytes from ``at`` on are the same."""
    match size:
        case 0:
            return True
        case _:
            return a(at + (size - 1)) == b(at + (size - 1)) and alike(a, b, at, size - 1)


def one_place(a: Fn[Nat, Nat], b: Fn[Nat, Nat], at: Nat, size: Nat, place: Nat, same: Eq[alike(a, b, at, size), True],
              low: Eq[at <= place, True], high: Eq[place < at + size, True]) -> Eq[a(place) == b(place), True]:
    match size:
        case 0:
            return absurd(linear(low, high))
        case _:
            match look(place < at + (size - 1)):
                case Inl(before):
                    rest = band_right(a(at + (size - 1)) == b(at + (size - 1)), alike(a, b, at, size - 1), same)
                    return one_place(a, b, at, size - 1, place, rest, low, before)
                case Inr(after):
                    here: Eq[at + (size - 1), place] = linear(after, high)
                    last = band_left(a(at + (size - 1)) == b(at + (size - 1)), alike(a, b, at, size - 1), same)
                    return subst(lambda n: Eq[a(n) == b(n), True], here, last)


def of_both(a: Fn[Nat, Nat], b: Fn[Nat, Nat], size: Nat, start: Nat, n: Nat, front: Eq[alike(a, b, 0, size), True],
            back: Eq[alike(a, b, start, size), True], meet: Eq[start <= size, True], reach: Eq[n <= start + size, True]) -> Eq[alike(a, b, 0, n), True]:
    """Two loads that meet compare all bytes up to the end of the second."""
    match n:
        case 0:
            return Refl()
        case _:
            earlier = of_both(a, b, size, start, n - 1, front, back, meet, linear(reach))
            match look(0 + (n - 1) < size):
                case Inl(first):
                    return both(one_place(a, b, 0, size, 0 + (n - 1), front, linear(), linear(first)), earlier)
                case Inr(second):
                    return both(one_place(a, b, start, size, 0 + (n - 1), back, linear(second, meet), linear(reach)), earlier)


def of_all(a: Fn[Nat, Nat], b: Fn[Nat, Nat], count: Nat, at: Nat, size: Nat, whole: Eq[alike(a, b, 0, count), True],
           within: Eq[at + size <= count, True]) -> Eq[alike(a, b, at, size), True]:
    match size:
        case 0:
            return Refl()
        case _:
            here = one_place(a, b, 0, count, at + (size - 1), whole, linear(), linear(within))
            return both(here, of_all(a, b, count, at, size - 1, whole, linear(within)))


def half_or_more(count: Nat, short: Eq[taken(count), True]) -> And[Eq[size_of(count) <= count, True], Eq[count <= size_of(count) + size_of(count), True]]:
    least = band_left(1 <= count, count <= 16, short)
    most = band_right(1 <= count, count <= 16, short)
    match look(8 <= count):
        case Inl(eight):
            shape = subst(lambda b: Eq[size_of(count), 8 if b else (4 if 4 <= count else (2 if 2 <= count else 1))], eight, Refl())
            return Both(linear(shape, eight), linear(shape, most))
        case Inr(less):
            under = subst(lambda b: Eq[size_of(count), 8 if b else (4 if 4 <= count else (2 if 2 <= count else 1))], less, Refl())
            match look(4 <= count):
                case Inl(four):
                    shape = subst(lambda b: Eq[size_of(count), 4 if b else (2 if 2 <= count else 1)], four, under)
                    return Both(linear(shape, four), linear(shape, less))
                case Inr(fewer):
                    down = subst(lambda b: Eq[size_of(count), 4 if b else (2 if 2 <= count else 1)], fewer, under)
                    match look(2 <= count):
                        case Inl(two):
                            shape = subst(lambda b: Eq[size_of(count), 2 if b else 1], two, down)
                            return Both(linear(shape, two), linear(shape, fewer))
                        case Inr(one):
                            shape = subst(lambda b: Eq[size_of(count), 2 if b else 1], one, down)
                            return Both(linear(shape, least), linear(shape, one))


def loads_agree(a: Fn[Nat, Nat], b: Fn[Nat, Nat], count: Nat) -> Bool:
    return alike(a, b, 0, size_of(count)) and (True if single(count) else alike(a, b, second_place(count), size_of(count)))


def enough(a: Fn[Nat, Nat], b: Fn[Nat, Nat], count: Nat, short: Eq[taken(count), True], agree: Eq[loads_agree(a, b, count), True]) -> Eq[
    alike(a, b, 0, count), True
]:
    """All loads agree, so the str has the bytes of the literal."""
    front = band_left(alike(a, b, 0, size_of(count)), True if single(count) else alike(a, b, second_place(count), size_of(count)), agree)
    rest = band_right(alike(a, b, 0, size_of(count)), True if single(count) else alike(a, b, second_place(count), size_of(count)), agree)
    match half_or_more(count, short):
        case Both(fits, half):
            match look(single(count)):
                case Inl(whole):
                    return subst(lambda n: Eq[alike(a, b, 0, n), True], sym(nat_eq_true(count, size_of(count), whole)), front)
                case Inr(two):
                    back = subst(lambda c: Eq[True if c else alike(a, b, second_place(count), size_of(count)), True], two, rest)
                    span: Eq[count, monus(count, size_of(count)) + size_of(count)] = monus_back(count, size_of(count), fits)
                    return of_both(a, b, size_of(count), second_place(count), count, front, back, linear(span, half), linear(span))


def needed(a: Fn[Nat, Nat], b: Fn[Nat, Nat], count: Nat, short: Eq[taken(count), True], same: Eq[alike(a, b, 0, count), True]) -> Eq[
    loads_agree(a, b, count), True
]:
    """The str has the bytes of the literal, so all loads agree."""
    match half_or_more(count, short):
        case Both(fits, _):
            front = of_all(a, b, count, 0, size_of(count), same, linear(fits))
            span: Eq[count, monus(count, size_of(count)) + size_of(count)] = monus_back(count, size_of(count), fits)
            back = of_all(a, b, count, second_place(count), size_of(count), same, linear(span))
            match look(single(count)):
                case Inl(whole):
                    return both(front, subst(lambda c: Eq[True if c else alike(a, b, second_place(count), size_of(count)), True], sym(whole), Refl()))
                case Inr(two):
                    return both(front, subst(lambda c: Eq[True if c else alike(a, b, second_place(count), size_of(count)), True], sym(two), back))


def inside(count: Nat, short: Eq[taken(count), True]) -> And[Eq[0 + size_of(count) <= count, True], Eq[second_place(count) + size_of(count) <= count, True]]:
    match half_or_more(count, short):
        case Both(fits, _):
            return Both(linear(fits), linear(monus_back(count, size_of(count), fits)))
