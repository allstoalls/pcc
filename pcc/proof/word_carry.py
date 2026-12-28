"""The bits of negative ints are combined a word at a time.

``&``, ``|`` and ``^`` read a negative int as its two's complement, which is
the complement of its size plus one, without end. ``_bitop`` goes through both
ints once: it complements a word and adds the carry of that one, combines the
two words, and turns the result back in the same way where it is negative. The
carry goes on to the next word only when the word became 0.
``by_words_as_at_once``: words of any width, cut anywhere, give what the whole
ints give when one step after the other is done for all of their bits.

``goes_on`` is the question of the carry: it leaves a word that is all ones,
and then the word becomes 0; from no other word does it leave.

Bits are listed lowest first. ``flip`` says that an int is negative.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, nat_eq_true
from pcc.proof.lists import append, length
from pcc.proof.prelude import Eq, Refl, cong, cong2, sym, trans
from pcc.proof.runtime import Bool, Fn, impossible, linear


def turned(bits: list[Bool], flip: Bool) -> list[Bool]:
    """The complement for ``flip``, and the bits themselves otherwise."""
    match bits:
        case []:
            return []
        case [bit, *rest]:
            return [not bit if flip else bit, *turned(rest, flip)]


def plus(bits: list[Bool], carry: Bool) -> list[Bool]:
    """The sum of the bits and one more bit, in as many bits."""
    match bits:
        case []:
            return []
        case [bit, *rest]:
            return [not bit if carry else bit, *plus(rest, bit and carry)]


def left(bits: list[Bool], carry: Bool) -> Bool:
    """The carry that the sum has over."""
    match bits:
        case []:
            return carry
        case [bit, *rest]:
            return left(rest, bit and carry)


def zero(bits: list[Bool]) -> Bool:
    match bits:
        case []:
            return True
        case [bit, *rest]:
            return not bit and zero(rest)


def combined(op: Fn[Bool, Bool, Bool], xs: list[Bool], ys: list[Bool]) -> list[Bool]:
    match xs, ys:
        case [x, *more], [y, *others]:
            return [op(x)(y), *combined(op, more, others)]
        case _, _:
            return []


def at_once(op: Fn[Bool, Bool, Bool], a: list[Bool], b: list[Bool], flip_a: Bool, flip_b: Bool, flip_r: Bool, carry_a: Bool, carry_b: Bool, carry_r: Bool) -> list[Bool]:
    """All bits of both ints: turn them, combine them, turn the result."""
    return plus(turned(combined(op, plus(turned(a, flip_a), carry_a), plus(turned(b, flip_b), carry_b)), flip_r), carry_r)


def by_words(op: Fn[Bool, Bool, Bool], words: list[tuple[list[Bool], list[Bool]]], flip_a: Bool, flip_b: Bool, flip_r: Bool, carry_a: Bool, carry_b: Bool, carry_r: Bool) -> list[Bool]:
    """The loop of ``_bitop``."""
    match words:
        case []:
            return []
        case [(a, b), *rest]:
            x = plus(turned(a, flip_a), carry_a)
            y = plus(turned(b, flip_b), carry_b)
            z = plus(turned(combined(op, x, y), flip_r), carry_r)
            return append(z, by_words(op, rest, flip_a, flip_b, flip_r, carry_a and zero(x), carry_b and zero(y), carry_r and zero(z)))


def firsts(words: list[tuple[list[Bool], list[Bool]]]) -> list[Bool]:
    match words:
        case []:
            return []
        case [(a, _), *rest]:
            return append(a, firsts(rest))


def seconds(words: list[tuple[list[Bool], list[Bool]]]) -> list[Bool]:
    match words:
        case []:
            return []
        case [(_, b), *rest]:
            return append(b, seconds(rest))


def as_wide(words: list[tuple[list[Bool], list[Bool]]]) -> Bool:
    """Whether the two words of each step have the same width."""
    match words:
        case []:
            return True
        case [(a, b), *rest]:
            return length(a) == length(b) and as_wide(rest)


def turned_both(xs: list[Bool], ys: list[Bool], flip: Bool) -> Eq[turned(append(xs, ys), flip), append(turned(xs, flip), turned(ys, flip))]:
    match xs:
        case []:
            return Refl()
        case [bit, *rest]:
            return cong(lambda more: [not bit if flip else bit, *more], turned_both(rest, ys, flip))


def plus_both(xs: list[Bool], ys: list[Bool], carry: Bool) -> Eq[plus(append(xs, ys), carry), append(plus(xs, carry), plus(ys, left(xs, carry)))]:
    match xs:
        case []:
            return Refl()
        case [bit, *rest]:
            return cong(lambda more: [not bit if carry else bit, *more], plus_both(rest, ys, bit and carry))


def none_left(bits: list[Bool]) -> Eq[left(bits, False), False]:
    match bits:
        case []:
            return Refl()
        case [bit, *rest]:
            match bit:
                case True:
                    return none_left(rest)
                case False:
                    return none_left(rest)


def goes_on(bits: list[Bool], carry: Bool) -> Eq[carry and zero(plus(bits, carry)), left(bits, carry)]:
    """A carry goes on exactly from a word that became 0."""
    match bits, carry:
        case [], True:
            return Refl()
        case _, False:
            return sym(none_left(bits))
        case [bit, *rest], True:
            match bit:
                case True:
                    return goes_on(rest, True)
                case False:
                    return sym(none_left(rest))


def length_turned(bits: list[Bool], flip: Bool) -> Eq[length(turned(bits, flip)), length(bits)]:
    match bits:
        case []:
            return Refl()
        case [_, *rest]:
            return cong(lambda n: n + 1, length_turned(rest, flip))


def length_plus(bits: list[Bool], carry: Bool) -> Eq[length(plus(bits, carry)), length(bits)]:
    match bits:
        case []:
            return Refl()
        case [bit, *rest]:
            return cong(lambda n: n + 1, length_plus(rest, bit and carry))


def combined_both(op: Fn[Bool, Bool, Bool], xs: list[Bool], ys: list[Bool], more: list[Bool], others: list[Bool], wide: Eq[length(xs), length(ys)]) -> Eq[
    combined(op, append(xs, more), append(ys, others)), append(combined(op, xs, ys), combined(op, more, others))
]:
    match xs, ys:
        case [], []:
            return Refl()
        case [x, *rest], [y, *last]:
            same: Eq[length(rest), length(last)] = linear(wide)
            return cong(lambda bits: [op(x)(y), *bits], combined_both(op, rest, last, more, others, same))
        case [], [_, *last]:
            return impossible(wide)
        case [_, *rest], []:
            return impossible(wide)


def in_two_parts(low: list[Bool], high: list[Bool], flip: Bool, carry: Bool) -> Eq[
    plus(turned(append(low, high), flip), carry),
    append(plus(turned(low, flip), carry), plus(turned(high, flip), carry and zero(plus(turned(low, flip), carry)))),
]:
    """An operand turned at once is its low word turned, and the rest with the
    carry that the word leaves."""
    word = plus(turned(low, flip), carry)
    return trans(
        cong(lambda bits: plus(bits, carry), turned_both(low, high, flip)),
        trans(
            plus_both(turned(low, flip), turned(high, flip), carry),
            cong(lambda over: append(word, plus(turned(high, flip), over)), sym(goes_on(turned(low, flip), carry)))))


def as_long(xs: list[Bool], ys: list[Bool], flip_x: Bool, flip_y: Bool, carry_x: Bool, carry_y: Bool, same: Eq[length(xs), length(ys)]) -> Eq[
    length(plus(turned(xs, flip_x), carry_x)), length(plus(turned(ys, flip_y), carry_y))
]:
    return trans(
        trans(length_plus(turned(xs, flip_x), carry_x), length_turned(xs, flip_x)),
        trans(same, sym(trans(length_plus(turned(ys, flip_y), carry_y), length_turned(ys, flip_y)))))


def by_words_as_at_once(op: Fn[Bool, Bool, Bool], words: list[tuple[list[Bool], list[Bool]]], flip_a: Bool, flip_b: Bool, flip_r: Bool, carry_a: Bool, carry_b: Bool, carry_r: Bool, wide: Eq[as_wide(words), True]) -> Eq[
    by_words(op, words, flip_a, flip_b, flip_r, carry_a, carry_b, carry_r),
    at_once(op, firsts(words), seconds(words), flip_a, flip_b, flip_r, carry_a, carry_b, carry_r),
]:
    match words:
        case []:
            return Refl()
        case [(a, b), *rest]:
            x = plus(turned(a, flip_a), carry_a)
            y = plus(turned(b, flip_b), carry_b)
            z = plus(turned(combined(op, x, y), flip_r), carry_r)
            over_a = carry_a and zero(x)
            over_b = carry_b and zero(y)
            over_r = carry_r and zero(z)
            more_x = plus(turned(firsts(rest), flip_a), over_a)
            more_y = plus(turned(seconds(rest), flip_b), over_b)
            same: Eq[length(a), length(b)] = nat_eq_true(length(a), length(b), band_left(length(a) == length(b), as_wide(rest), wide))
            later: Eq[
                by_words(op, rest, flip_a, flip_b, flip_r, over_a, over_b, over_r),
                plus(turned(combined(op, more_x, more_y), flip_r), over_r),
            ] = by_words_as_at_once(op, rest, flip_a, flip_b, flip_r, over_a, over_b, over_r, band_right(length(a) == length(b), as_wide(rest), wide))
            operands: Eq[
                combined(op, plus(turned(append(a, firsts(rest)), flip_a), carry_a), plus(turned(append(b, seconds(rest)), flip_b), carry_b)),
                append(combined(op, x, y), combined(op, more_x, more_y)),
            ] = trans(
                cong2(lambda one: lambda other: combined(op, one, other), in_two_parts(a, firsts(rest), flip_a, carry_a), in_two_parts(b, seconds(rest), flip_b, carry_b)),
                combined_both(op, x, y, more_x, more_y, as_long(a, b, flip_a, flip_b, carry_a, carry_b, same)))
            whole: Eq[
                plus(turned(combined(op, plus(turned(append(a, firsts(rest)), flip_a), carry_a), plus(turned(append(b, seconds(rest)), flip_b), carry_b)), flip_r), carry_r),
                append(z, plus(turned(combined(op, more_x, more_y), flip_r), over_r)),
            ] = trans(
                cong(lambda bits: plus(turned(bits, flip_r), carry_r), operands),
                in_two_parts(combined(op, x, y), combined(op, more_x, more_y), flip_r, carry_r))
            return trans(cong(lambda bits: append(z, bits), later), sym(whole))


def no_carry(bits: list[Bool]) -> Eq[plus(bits, False), bits]:
    """Where no carry comes in, a word is only turned."""
    match bits:
        case []:
            return Refl()
        case [bit, *rest]:
            match bit:
                case True:
                    return cong(lambda more: [True, *more], no_carry(rest))
                case False:
                    return cong(lambda more: [False, *more], no_carry(rest))


def differ(a: Bool, b: Bool) -> Bool:
    """The xor of two bits."""
    return not b if a else b


def agree(a: Bool, b: Bool) -> Bool:
    return b if a else not b


def equal(a: Bool, b: Bool, yes: Eq[agree(a, b), True]) -> Eq[a, b]:
    match a:
        case True:
            return sym(yes)
        case False:
            match b:
                case True:
                    return yes
                case False:
                    return Refl()


def every(p: Fn[Bool, Bool]) -> Bool:
    return p(True) and p(False)


def one_of(p: Fn[Bool, Bool], all: Eq[every(p), True], x: Bool) -> Eq[p(x), True]:
    match x:
        case True:
            return band_left(p(True), p(False), all)
        case False:
            return band_right(p(True), p(False), all)


def every_four(p: Fn[Bool, Bool, Bool, Bool, Bool]) -> Bool:
    return every(lambda a: every(lambda b: every(lambda c: every(lambda d: p(a)(b)(c)(d)))))


def for_four(p: Fn[Bool, Bool, Bool, Bool, Bool], all: Eq[every_four(p), True], a: Bool, b: Bool, c: Bool, d: Bool) -> Eq[p(a)(b)(c)(d), True]:
    """What sixteen cases show is so for any four bits."""
    first = one_of(lambda x: every(lambda y: every(lambda z: every(lambda w: p(x)(y)(z)(w)))), all, a)
    second = one_of(lambda y: every(lambda z: every(lambda w: p(a)(y)(z)(w))), first, b)
    third = one_of(lambda z: every(lambda w: p(a)(b)(z)(w)), second, c)
    return one_of(lambda w: p(a)(b)(c)(w), third, d)


def or_is_and(x: Bool, y: Bool, flip_r: Bool) -> Eq[differ(x or y, flip_r), differ(not x and not y, not flip_r)]:
    """The or of two bits as the loop for the and of two bits makes it."""
    return equal(
        differ(x or y, flip_r), differ(not x and not y, not flip_r),
        for_four(lambda x: lambda y: lambda f: lambda _: agree(differ(x or y, f), differ(not x and not y, not f)), Refl(), x, y, flip_r, True))


def above_an_and(a: Bool, flip_a: Bool, flip_b: Bool, flip_r: Bool) -> Eq[
    differ(differ(a, flip_a) and flip_b, flip_r), differ(a, differ(flip_a, flip_r)) if flip_b else flip_r
]:
    """Above the last limb of ``b``: a copy, a complement or one value."""
    return equal(
        differ(differ(a, flip_a) and flip_b, flip_r), differ(a, differ(flip_a, flip_r)) if flip_b else flip_r,
        for_four(
            lambda a: lambda f: lambda g: lambda r: agree(differ(differ(a, f) and g, r), differ(a, differ(f, r)) if g else r),
            Refl(), a, flip_a, flip_b, flip_r))


def an_xor_is_not_turned(a: Bool, b: Bool, flip_a: Bool, flip_b: Bool) -> Eq[
    differ(differ(differ(a, flip_a), differ(b, flip_b)), differ(flip_a, flip_b)), differ(a, b)
]:
    """The turns of an xor undo each other."""
    return equal(
        differ(differ(differ(a, flip_a), differ(b, flip_b)), differ(flip_a, flip_b)), differ(a, b),
        for_four(
            lambda a: lambda b: lambda f: lambda g: agree(differ(differ(differ(a, f), differ(b, g)), differ(f, g)), differ(a, b)),
            Refl(), a, b, flip_a, flip_b))
