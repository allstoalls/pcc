"""A number from the environment is what its digits spell, and the collector's threshold starts with it.

``digits_spell_it``: digits give the number that they spell, or ``most`` where
they spell more. ``anything_else_is_unset``: no text and one with another byte
in it give ``unset``, wherever that byte stands. ``setting_fits``: no value on
the way is above ``most``, so ten times it and a digit stay far inside 64 bits.
``threshold_read``, ``threshold_kept``: ``PCC_GC_THRESHOLD`` has the effect of
``gc.set_threshold`` with this number, and none at all where it is not one.

``gc_setting_source.py`` has the loop as the runtime runs it.
"""
from __future__ import annotations

from pcc.proof.gc_setting_source import cut, setting, spelled, threshold_at_start
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, monus
from pcc.proof.runtime import Bool, Int, Nat, impossible, linear, negsuc, nonneg, rewrite


def another(ch: Nat) -> Bool:
    """Not a digit."""
    return ch < 48 or 57 < ch


def digits(text: list[Nat]) -> Bool:
    match text:
        case []:
            return True
        case [ch, *rest]:
            return False if another(ch) else digits(rest)


def number(text: list[Nat], before: Nat) -> Nat:
    """The number in base ten, after the digits of ``before``."""
    match text:
        case []:
            return before
        case [ch, *rest]:
            return number(rest, before * 10 + monus(ch, 48))


def none_other(other: Bool, rest: Bool, both: Eq[False if other else rest, True]) -> And[Eq[other, False], Eq[rest, True]]:
    match other:
        case True:
            return impossible(both)
        case False:
            return Both(Refl(), both)


def later_one(other: Bool, rest: Bool, digit: Eq[other, False], one: Eq[False if other else rest, False]) -> Eq[rest, False]:
    match other:
        case True:
            return impossible(digit)
        case False:
            return one


def cut_within(value: Nat, most: Nat) -> Eq[cut(value, most) <= most, True]:
    match known(most < value):
        case Inl(above):
            return rewrite(above, linear())
        case Inr(here):
            return rewrite(here, linear(here))


def cut_again(value: Nat, digit: Nat, most: Nat) -> Eq[cut(cut(value, most) * 10 + digit, most), cut(value * 10 + digit, most)]:
    match known(most < value):
        case Inl(above):
            whole: Eq[most < value * 10 + digit, True] = linear(above)
            match known(most < most * 10 + digit):
                case Inl(more):
                    return rewrite(above, rewrite(whole, rewrite(more, Refl())))
                case Inr(same):
                    return rewrite(above, rewrite(whole, rewrite(same, linear(same))))
        case Inr(here):
            return rewrite(here, Refl())


def from_here(text: list[Nat], value: Nat, unset: Int, most: Nat, all_digits: Eq[digits(text), True]) -> Eq[
        spelled(text, cut(value, most), unset, most), nonneg(cut(number(text, value), most))]:
    match text:
        case []:
            return Refl()
        case [ch, *rest]:
            match none_other(another(ch), digits(rest), all_digits):
                case Both(digit, later):
                    return rewrite(digit, rewrite(cut_again(value, monus(ch, 48), most),
                                                  from_here(rest, value * 10 + monus(ch, 48), unset, most, later)))


def digits_spell_it(first: Nat, rest: list[Nat], unset: Int, most: Nat, all_digits: Eq[digits([first, *rest]), True]) -> Eq[
        setting([first, *rest], unset, most), nonneg(cut(number([first, *rest], 0), most))]:
    return from_here([first, *rest], 0, unset, most, all_digits)


def stops(text: list[Nat], value: Nat, unset: Int, most: Nat, one_other: Eq[digits(text), False]) -> Eq[spelled(text, value, unset, most), unset]:
    match text:
        case []:
            return impossible(one_other)
        case [ch, *rest]:
            match known(another(ch)):
                case Inl(no):
                    return rewrite(no, Refl())
                case Inr(digit):
                    return rewrite(digit, stops(rest, cut(value * 10 + monus(ch, 48), most), unset, most,
                                                later_one(another(ch), digits(rest), digit, one_other)))


def anything_else_is_unset(text: list[Nat], unset: Int, most: Nat, one_other: Eq[digits(text), False]) -> Eq[setting(text, unset, most), unset]:
    match text:
        case []:
            return Refl()
        case [_, *_]:
            return stops(text, 0, unset, most, one_other)


def setting_fits(value: Nat, digit: Nat, most: Nat, one: Eq[digit <= 9, True], word: Eq[most <= 2147483647, True]) -> Eq[
        cut(value, most) * 10 + digit < 21474836480, True]:
    return linear(cut_within(value, most), one, word)


def threshold_read(old: Nat, first: Nat, rest: list[Nat], all_digits: Eq[digits([first, *rest]), True]) -> Eq[
        threshold_at_start(old, [first, *rest]), cut(number([first, *rest], 0), 2147483647)]:
    return rewrite(digits_spell_it(first, rest, negsuc(0), 2147483647, all_digits), Refl())


def threshold_kept(old: Nat, text: list[Nat], one_other: Eq[digits(text), False]) -> Eq[threshold_at_start(old, text), old]:
    return rewrite(anything_else_is_unset(text, negsuc(0), 2147483647, one_other), Refl())


def threshold_kept_without_text(old: Nat) -> Eq[threshold_at_start(old, []), old]:
    return Refl()
