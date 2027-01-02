"""Products, quotients and machine words of integers, in order.

``linear(...)`` takes a product of two variables for one unknown. Here is what
it lacks: a product grows with its factors (``between``), Python's ``//`` and
``%`` by a positive number (``floors_grow``, ``rest_below``), and a machine word
of ``half + half`` numbers, which keeps the numbers that fit (``word_keeps``)
and adds like the integers that it stands for (``word_adds``).
"""

from __future__ import annotations

from pcc.proof.arithmetic import add_mul, one_mul, zero_mul
from pcc.proof.constant_division import floors, in_range
from pcc.proof.division import div, division, mod, mod_less
from pcc.proof.integer import add_balance, int_ext, int_mul_comm, mul_balance, neg, pos
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Int, Nat, impossible, linear, negsuc, nonneg, rewrite, suc


# -- products ------------------------------------------------------------------------

def times_both(p: Nat, n: Nat, a: Nat, b: Nat, c: Nat, d: Nat, k: Nat, e: Eq[p + (a + b), n + (c + d)]) -> Eq[
    p * k + (a * k + b * k), n * k + (c * k + d * k),
]:
    return linear(cong(lambda x: x * k, e), add_mul(p, a + b, k), add_mul(a, b, k), add_mul(n, c + d, k), add_mul(c, d, k))


def distributes(a: Int, b: Int, y: Int) -> Eq[(a + b) * y, a * y + b * y]:
    up = times_both(pos(a + b), neg(a + b), neg(a), neg(b), pos(a), pos(b), pos(y), add_balance(a, b))
    down = times_both(pos(a + b), neg(a + b), neg(a), neg(b), pos(a), pos(b), neg(y), add_balance(a, b))
    return int_ext((a + b) * y, a * y + b * y, linear(
        mul_balance(a + b, y), mul_balance(a, y), mul_balance(b, y), add_balance(a * y, b * y), up, down))


def not_negative(k: Int, y: Int, more: Eq[nonneg(0) <= k, True], up: Eq[nonneg(0) <= y, True]) -> Eq[nonneg(0) <= k * y, True]:
    match k:
        case nonneg(_):
            match y:
                case nonneg(_):
                    return Refl()
                case _:
                    return impossible(up)
        case _:
            return impossible(more)


def one_times(y: Int) -> Eq[nonneg(1) * y, y]:
    match y:
        case nonneg(n):
            return rewrite(one_mul(n), Refl())
        case _:
            return rewrite(one_mul(~y), Refl())


def times_same(a: Int, b: Int, y: Int, e: Eq[a, b]) -> Eq[a * y, b * y]:
    match e:
        case Refl():
            return Refl()


def apart(a: Int, x: Int, y: Int) -> Eq[x * y, a * y + (x + -a) * y]:
    whole: Eq[a + (x + -a), x] = linear()
    return trans(sym(times_same(a + (x + -a), x, y, whole)), distributes(a, x + -a, y))


def grows(a: Int, x: Int, y: Int, less: Eq[a <= x, True], up: Eq[nonneg(0) <= y, True]) -> Eq[a * y <= x * y, True]:
    return linear(apart(a, x, y), not_negative(x + -a, y, linear(less), up))


def nothing_times(x: Int) -> Eq[nonneg(0) * x, nonneg(0)]:
    match x:
        case nonneg(n):
            return rewrite(zero_mul(n), Refl())
        case _:
            return rewrite(zero_mul(suc(~x)), Refl())


def opposite_factor(x: Int, y: Int) -> Eq[x * -y, -(x * y)]:
    """The other sign of a factor is the other sign of the product."""
    none: Eq[y + -y, nonneg(0)] = linear()
    return linear(times_same(y + -y, nonneg(0), x, none), nothing_times(x), distributes(y, -y, x), int_mul_comm(x, y), int_mul_comm(x, -y))


def shrinks(a: Int, x: Int, y: Int, less: Eq[a <= x, True], down: Eq[y <= nonneg(0), True]) -> Eq[x * y <= a * y, True]:
    return linear(grows(a, x, -y, less, linear(down)), opposite_factor(a, y), opposite_factor(x, y))


def lesser(first: Bool, x: Int, y: Int) -> Int:
    match first:
        case True:
            return x
        case False:
            return y


def least(x: Int, y: Int) -> Int:
    return lesser(x <= y, x, y)


def most(x: Int, y: Int) -> Int:
    return lesser(y <= x, x, y)


def least_left(x: Int, y: Int) -> Eq[least(x, y) <= x, True]:
    match known(x <= y):
        case Inl(e):
            return rewrite(e, linear())
        case Inr(e):
            return rewrite(e, linear(e))


def least_right(x: Int, y: Int) -> Eq[least(x, y) <= y, True]:
    match known(x <= y):
        case Inl(e):
            return rewrite(e, e)
        case Inr(e):
            return rewrite(e, linear())


def most_left(x: Int, y: Int) -> Eq[x <= most(x, y), True]:
    match known(y <= x):
        case Inl(e):
            return rewrite(e, linear())
        case Inr(e):
            return rewrite(e, linear(e))


def most_right(x: Int, y: Int) -> Eq[y <= most(x, y), True]:
    match known(y <= x):
        case Inl(e):
            return rewrite(e, e)
        case Inr(e):
            return rewrite(e, linear())


def one_way(a: Int, c: Int, y: Int, d: Int, low: Eq[c <= y, True], high: Eq[y <= d, True]) -> And[
    Eq[least(a * c, a * d) <= a * y, True], Eq[a * y <= most(a * c, a * d), True],
]:
    below = least_left(a * c, a * d)
    under = least_right(a * c, a * d)
    above = most_left(a * c, a * d)
    over = most_right(a * c, a * d)
    first = int_mul_comm(a, c)
    here = int_mul_comm(a, y)
    last = int_mul_comm(a, d)
    match known(nonneg(0) <= a):
        case Inl(up):
            return Both(linear(below, first, here, grows(c, y, a, low, up)), linear(over, last, here, grows(y, d, a, high, up)))
        case Inr(down):
            return Both(linear(under, last, here, shrinks(y, d, a, high, linear(down))), linear(above, first, here, shrinks(c, y, a, low, linear(down))))


def lowest(a: Int, b: Int, c: Int, d: Int) -> Int:
    return least(least(a * c, a * d), least(b * c, b * d))


def highest(a: Int, b: Int, c: Int, d: Int) -> Int:
    return most(most(a * c, a * d), most(b * c, b * d))


def between(a: Int, x: Int, b: Int, c: Int, y: Int, d: Int,
            left: And[Eq[a <= x, True], Eq[x <= b, True]], right: And[Eq[c <= y, True], Eq[y <= d, True]]) -> And[
    Eq[lowest(a, b, c, d) <= x * y, True], Eq[x * y <= highest(a, b, c, d), True],
]:
    """A product of two factors lies between the products of their bounds."""
    match left:
        case Both(after, before):
            match right:
                case Both(low, high):
                    match one_way(a, c, y, d, low, high):
                        case Both(a_low, a_high):
                            match one_way(b, c, y, d, low, high):
                                case Both(b_low, b_high):
                                    first = least_left(least(a * c, a * d), least(b * c, b * d))
                                    second = least_right(least(a * c, a * d), least(b * c, b * d))
                                    third = most_left(most(a * c, a * d), most(b * c, b * d))
                                    fourth = most_right(most(a * c, a * d), most(b * c, b * d))
                                    match known(nonneg(0) <= y):
                                        case Inl(up):
                                            return Both(linear(first, a_low, grows(a, x, y, after, up)), linear(fourth, b_high, grows(x, b, y, before, up)))
                                        case Inr(down):
                                            return Both(linear(second, b_low, shrinks(x, b, y, before, linear(down))), linear(third, a_high, shrinks(a, x, y, after, linear(down))))


# -- Python's quotient and remainder by a positive number ---------------------------------------

def floor(x: Int, c: Nat) -> Int:
    """``x // c``, rounded down."""
    match x:
        case nonneg(n):
            return nonneg(div(n, c))
        case _:
            return negsuc(div(~x, c))


def rest(x: Int, c: Nat) -> Int:
    """``x % c``, never negative."""
    match x:
        case nonneg(n):
            return nonneg(mod(n, c))
        case _:
            return nonneg(monus(c, mod(~x, c) + 1))


def divided(x: Int, c: Nat, positive: Eq[0 < c, True]) -> Eq[x, nonneg(c) * floor(x, c) + rest(x, c)]:
    match x:
        case nonneg(n):
            return linear(division(n, c, positive))
        case _:
            return floors(~x, c, positive)


def rest_below(x: Int, c: Nat, positive: Eq[0 < c, True]) -> And[Eq[nonneg(0) <= rest(x, c), True], Eq[rest(x, c) < nonneg(c), True]]:
    match x:
        case nonneg(n):
            return Both(Refl(), linear(mod_less(n, c, positive)))
        case _:
            return Both(Refl(), linear(in_range(~x, c, positive)))


def not_above(c: Nat, p: Int, q: Int, r: Int, s: Int, positive: Eq[0 < c, True], less: Eq[nonneg(c) * p + r <= nonneg(c) * q + s, True],
              some: Eq[nonneg(0) <= r, True], small: Eq[s < nonneg(c), True]) -> Eq[p <= q, True]:
    """A smaller number has no greater quotient."""
    match known(p <= q):
        case Inl(e):
            return e
        case Inr(e):
            factor: Int = nonneg(c)
            more = grows(q + 1, p, factor, linear(e), linear())
            return absurd(linear(more, less, some, small, distributes(q, 1, factor), one_times(factor),
                                 int_mul_comm(factor, p), int_mul_comm(factor, q)))


def floors_grow(x: Int, y: Int, c: Nat, positive: Eq[0 < c, True], less: Eq[x <= y, True]) -> Eq[floor(x, c) <= floor(y, c), True]:
    match rest_below(x, c, positive):
        case Both(some, _):
            match rest_below(y, c, positive):
                case Both(_, small):
                    return not_above(c, floor(x, c), floor(y, c), rest(x, c), rest(y, c), positive,
                                     linear(less, divided(x, c, positive), divided(y, c, positive)), some, small)


def same_rest(c: Nat, p: Int, q: Int, r: Int, s: Int, positive: Eq[0 < c, True], same: Eq[nonneg(c) * p + r, nonneg(c) * q + s],
              first: And[Eq[nonneg(0) <= r, True], Eq[r < nonneg(c), True]], second: And[Eq[nonneg(0) <= s, True], Eq[s < nonneg(c), True]]) -> Eq[r, s]:
    match first:
        case Both(r_low, r_high):
            match second:
                case Both(s_low, s_high):
                    below = not_above(c, p, q, r, s, positive, linear(same), r_low, s_high)
                    above = not_above(c, q, p, s, r, positive, linear(same), s_low, r_high)
                    equal: Eq[p, q] = linear(below, above)
                    return linear(same, times_same(p, q, nonneg(c), equal), int_mul_comm(nonneg(c), p), int_mul_comm(nonneg(c), q))


# -- a machine word ---------------------------------------------------------------------------

def machine(half: Nat, x: Int) -> Int:
    """What the machine keeps of ``x`` in a word of ``half + half`` numbers, ``-half`` the first."""
    return rest(x + nonneg(half), half + half) + -nonneg(half)


def word_keeps(half: Nat, x: Int, some: Eq[0 < half, True], low: Eq[-nonneg(half) <= x, True], high: Eq[x < nonneg(half), True]) -> Eq[machine(half, x), x]:
    c: Nat = half + half
    positive: Eq[0 < c, True] = linear(some)
    moved: Int = x + nonneg(half)
    same = same_rest(c, floor(moved, c), nonneg(0), rest(moved, c), moved, positive,
                     linear(divided(moved, c, positive), int_mul_comm(nonneg(c), nonneg(0)), nothing_times(nonneg(c))),
                     rest_below(moved, c, positive), Both(linear(low), linear(high)))
    return linear(same)


def word_adds(half: Nat, x: Int, y: Int, some: Eq[0 < half, True]) -> Eq[machine(half, machine(half, x) + machine(half, y)), machine(half, x + y)]:
    c: Nat = half + half
    positive: Eq[0 < c, True] = linear(some)
    first: Int = x + nonneg(half)
    second: Int = y + nonneg(half)
    parts: Int = machine(half, x) + machine(half, y) + nonneg(half)
    whole: Int = x + y + nonneg(half)
    turns: Int = floor(parts, c) + (floor(first, c) + floor(second, c))
    same = same_rest(c, turns, floor(whole, c), rest(parts, c), rest(whole, c), positive,
                     linear(divided(parts, c, positive), divided(whole, c, positive), divided(first, c, positive), divided(second, c, positive),
                            int_mul_comm(nonneg(c), turns), distributes(floor(parts, c), floor(first, c) + floor(second, c), nonneg(c)),
                            distributes(floor(first, c), floor(second, c), nonneg(c)),
                            int_mul_comm(nonneg(c), floor(parts, c)), int_mul_comm(nonneg(c), floor(first, c)), int_mul_comm(nonneg(c), floor(second, c))),
                     rest_below(parts, c, positive), rest_below(whole, c, positive))
    return linear(same)
