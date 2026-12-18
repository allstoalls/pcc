"""Overflow freedom of counted accumulator loops.

A typed-int function may run on raw 64-bit arithmetic only when no value it
computes leaves the machine range.  This module states that property for one
loop shape and proves the theorem that reduces it to closed numeric
conditions, which the kernel then decides by computation.

The shape, read on natural numbers::

    i = start
    acc = initial
    while i < n:
        acc = acc + e       # e reads the counter
        i = i + 1           # either order; ``first`` says i moves first
    return acc

:func:`runs_safely` is the meaning: the constants, the argument and every
value each turn computes are at most ``top``.  :func:`certify` is the
theorem: when every call passes ``n <= limit`` and the closed conditions on
the claimed bounds ``r`` (the largest counter a turn reads) and ``h`` (the
largest increment) hold, the loop runs safely for every such ``n``.

All values are natural numbers, so a sum is at least each of its parts.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, band, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, impossible, suc


# -- the increment ---------------------------------------------------------------

class Expr(Data):
    """What a turn adds to the accumulator, over the counter it reads."""


@dataclass(frozen=True)
class Lit(Expr):
    number: Nat


@dataclass(frozen=True)
class Counter(Expr):
    pass


@dataclass(frozen=True)
class Add(Expr):
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Mul(Expr):
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Mod(Expr):
    """``left % (below + 1)``: the divisor is never zero."""

    left: Expr
    below: Nat


@dataclass(frozen=True)
class Div(Expr):
    """``left // (below + 1)``."""

    left: Expr
    below: Nat


def mod_step(k: Nat, m: Nat, n: Nat, j: Nat) -> Nat:
    """``(k + n) % (m + 1)`` while ``k + j == m``: count ``n`` down, wrapping ``k``."""
    match n:
        case 0:
            return k
        case _:
            match j:
                case 0:
                    return mod_step(0, m, n - 1, m)
                case _:
                    return mod_step(suc(k), m, n - 1, j - 1)


def div_step(k: Nat, m: Nat, n: Nat, j: Nat) -> Nat:
    """``k + (n + m - j) // (m + 1)`` while ``j <= m``."""
    match n:
        case 0:
            return k
        case _:
            match j:
                case 0:
                    return div_step(suc(k), m, n - 1, m)
                case _:
                    return div_step(k, m, n - 1, j - 1)


def mod(n: Nat, below: Nat) -> Nat:
    return mod_step(0, below, n, below)


def div(n: Nat, below: Nat) -> Nat:
    return div_step(0, below, n, below)


def value_of(e: Expr, i: Nat) -> Nat:
    match e:
        case Lit(c):
            return c
        case Counter():
            return i
        case Add(a, b):
            return value_of(a, i) + value_of(b, i)
        case Mul(a, b):
            return value_of(a, i) * value_of(b, i)
        case Mod(a, m):
            return mod(value_of(a, i), m)
        case Div(a, m):
            return div(value_of(a, i), m)


def fits(e: Expr, i: Nat, top: Nat) -> Bool:
    """Whether ``e``, every part of it and every divisor is at most ``top``."""
    match e:
        case Lit(c):
            return c <= top
        case Counter():
            return i <= top
        case Add(a, b):
            return band(band(fits(a, i, top), fits(b, i, top)), value_of(a, i) + value_of(b, i) <= top)
        case Mul(a, b):
            return band(band(fits(a, i, top), fits(b, i, top)), value_of(a, i) * value_of(b, i) <= top)
        case Mod(a, m):
            return band(band(fits(a, i, top), suc(m) <= top), mod(value_of(a, i), m) <= top)
        case Div(a, m):
            return band(band(fits(a, i, top), suc(m) <= top), div(value_of(a, i), m) <= top)


# -- the loop ------------------------------------------------------------------

def read_at(i: Nat, first: Bool) -> Nat:
    """The counter value the increment reads in the turn that starts at ``i``."""
    return suc(i) if first else i


def reach(r: Nat, first: Bool) -> Nat:
    """The loop bound up to which every counter a turn reads is at most ``r``."""
    return r if first else suc(r)


def turn_ok(i: Nat, acc: Nat, e: Expr, first: Bool, top: Nat) -> Bool:
    """Whether the turn that starts at ``i`` computes only values up to ``top``."""
    return band(
        fits(e, read_at(i, first), top),
        band(acc + value_of(e, read_at(i, first)) <= top, suc(i) <= top),
    )


def safe(fuel: Nat, i: Nat, acc: Nat, n: Nat, e: Expr, first: Bool, top: Nat) -> Bool:
    """Whether the loop from counter ``i`` stays at most ``top`` within ``fuel`` turns.

    Running out of fuel while the loop would go on is not safe.
    """
    match fuel:
        case 0:
            return not (i < n)
        case _:
            return band(
                turn_ok(i, acc, e, first, top),
                safe(fuel - 1, suc(i), acc + value_of(e, read_at(i, first)), n, e, first, top),
            ) if i < n else True


def runs_safely(n: Nat, start: Nat, initial: Nat, e: Expr, first: Bool, top: Nat) -> Bool:
    """The function called with ``n``: constants, argument and loop stay at most ``top``.

    A loop from ``start`` takes at most ``n`` turns, so ``n`` is enough fuel.
    """
    return band(
        band(start <= top, initial <= top),
        band(n <= top, safe(n, start, initial, n, e, first, top)),
    )


# -- bounds the kernel computes --------------------------------------------------

def max2(a: Nat, b: Nat) -> Nat:
    return b if a <= b else a


def bound(e: Expr, r: Nat) -> Nat:
    """At least ``value_of(e, i)`` for every ``i <= r``."""
    match e:
        case Lit(c):
            return c
        case Counter():
            return r
        case Add(a, b):
            return bound(a, r) + bound(b, r)
        case Mul(a, b):
            return bound(a, r) * bound(b, r)
        case Mod(a, m):
            return m
        case Div(a, m):
            return bound(a, r)


def peak(e: Expr, r: Nat) -> Nat:
    """At least every value and divisor :func:`fits` checks, for every ``i <= r``."""
    match e:
        case Lit(c):
            return c
        case Counter():
            return r
        case Add(a, b):
            return max2(bound(a, r) + bound(b, r), max2(peak(a, r), peak(b, r)))
        case Mul(a, b):
            return max2(bound(a, r) * bound(b, r), max2(peak(a, r), peak(b, r)))
        case Mod(a, m):
            return max2(suc(m), peak(a, r))
        case Div(a, m):
            return max2(suc(m), peak(a, r))


# -- equations -------------------------------------------------------------------

def cong_suc[a: Nat, b: Nat](e: Eq[a, b]) -> Eq[suc(a), suc(b)]:
    match e:
        case Refl():
            return Refl()


def zero_add(n: Nat) -> Eq[0 + n, n]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong_suc(zero_add(n - 1))


def suc_add(m: Nat, n: Nat) -> Eq[suc(m) + n, suc(m + n)]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong_suc(suc_add(m, n - 1))


def add_comm(m: Nat, n: Nat) -> Eq[m + n, n + m]:
    match n:
        case 0:
            return sym(zero_add(m))
        case _:
            return trans(cong_suc(add_comm(m, n - 1)), sym(suc_add(n - 1, m)))


def add_assoc(a: Nat, b: Nat, c: Nat) -> Eq[(a + b) + c, a + (b + c)]:
    match c:
        case 0:
            return Refl()
        case _:
            return cong_suc(add_assoc(a, b, c - 1))


def add_cong_right(a: Nat, b: Nat, c: Nat, e: Eq[b, c]) -> Eq[a + b, a + c]:
    match e:
        case Refl():
            return Refl()


def both[x: Bool, y: Bool](p: Eq[x, True], q: Eq[y, True]) -> Eq[band(x, y), True]:
    match p:
        case Refl():
            return q


# -- order -----------------------------------------------------------------------

def le_refl(n: Nat) -> Eq[n <= n, True]:
    match n:
        case 0:
            return Refl()
        case _:
            return le_refl(n - 1)


def le_trans(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True], q: Eq[b <= c, True]) -> Eq[a <= c, True]:
    match a:
        case 0:
            return Refl()
        case _:
            match b:
                case 0:
                    return impossible(p)
                case _:
                    match c:
                        case 0:
                            return impossible(q)
                        case _:
                            return le_trans(a - 1, b - 1, c - 1, p, q)


def le_rewrite_right(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True], e: Eq[b, c]) -> Eq[a <= c, True]:
    match e:
        case Refl():
            return p


def le_rewrite_left(a: Nat, b: Nat, c: Nat, p: Eq[a <= c, True], e: Eq[a, b]) -> Eq[b <= c, True]:
    match e:
        case Refl():
            return p


def le_step(a: Nat, b: Nat, p: Eq[a <= b, True]) -> Eq[a <= suc(b), True]:
    match a:
        case 0:
            return Refl()
        case _:
            match b:
                case 0:
                    return impossible(p)
                case _:
                    return le_step(a - 1, b - 1, p)


def le_flip(a: Nat, b: Nat, p: Eq[a <= b, False]) -> Eq[b <= a, True]:
    match a:
        case 0:
            return impossible(p)
        case _:
            match b:
                case 0:
                    return Refl()
                case _:
                    return le_flip(a - 1, b - 1, p)


def le_add(a: Nat, b: Nat) -> Eq[a <= a + b, True]:
    match b:
        case 0:
            return le_refl(a)
        case _:
            return le_step(a, a + (b - 1), le_add(a, b - 1))


def le_add_left(a: Nat, b: Nat) -> Eq[b <= a + b, True]:
    match b:
        case 0:
            return Refl()
        case _:
            return le_add_left(a, b - 1)


def add_mono_left(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True]) -> Eq[a + c <= b + c, True]:
    match c:
        case 0:
            return p
        case _:
            return add_mono_left(a, b, c - 1, p)


def add_mono_right(a: Nat, c: Nat, d: Nat, q: Eq[c <= d, True]) -> Eq[a + c <= a + d, True]:
    match c:
        case 0:
            return le_add(a, d)
        case _:
            match d:
                case 0:
                    return impossible(q)
                case _:
                    return add_mono_right(a, c - 1, d - 1, q)


def add_mono(
    a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a <= b, True], q: Eq[c <= d, True]
) -> Eq[a + c <= b + d, True]:
    return le_trans(a + c, b + c, b + d, add_mono_left(a, b, c, p), add_mono_right(b, c, d, q))


def mul_mono(
    a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a <= b, True], q: Eq[c <= d, True]
) -> Eq[a * c <= b * d, True]:
    match c:
        case 0:
            return Refl()
        case _:
            match d:
                case 0:
                    return impossible(q)
                case _:
                    return add_mono(a * (c - 1), b * (d - 1), a, b, mul_mono(a, b, c - 1, d - 1, p, q), p)


def mul_mono_right(a: Nat, c: Nat, d: Nat, q: Eq[c <= d, True]) -> Eq[a * c <= a * d, True]:
    match c:
        case 0:
            return Refl()
        case _:
            match d:
                case 0:
                    return impossible(q)
                case _:
                    return add_mono(a * (c - 1), a * (d - 1), a, a, mul_mono_right(a, c - 1, d - 1, q), le_refl(a))


def lt_suc_le(i: Nat, n: Nat, p: Eq[i < n, True]) -> Eq[suc(i) <= n, True]:
    match n:
        case 0:
            return impossible(p)
        case _:
            match i:
                case 0:
                    return Refl()
                case _:
                    return lt_suc_le(i - 1, n - 1, p)


def not_lt(n: Nat, i: Nat, p: Eq[n <= i, True]) -> Eq[not (i < n), True]:
    match n:
        case 0:
            return Refl()
        case _:
            match i:
                case 0:
                    return impossible(p)
                case _:
                    return not_lt(n - 1, i - 1, p)


def max_cases_left(a: Nat, b: Nat, t: Bool, h: Eq[a <= b, t]) -> Eq[a <= (b if t else a), True]:
    match t:
        case True:
            return h
        case False:
            return le_refl(a)


def max_cases_right(a: Nat, b: Nat, t: Bool, h: Eq[a <= b, t]) -> Eq[b <= (b if t else a), True]:
    match t:
        case True:
            return le_refl(b)
        case False:
            return le_flip(a, b, h)


def le_max_left(a: Nat, b: Nat) -> Eq[a <= max2(a, b), True]:
    return max_cases_left(a, b, a <= b, Refl())


def le_max_right(a: Nat, b: Nat) -> Eq[b <= max2(a, b), True]:
    return max_cases_right(a, b, a <= b, Refl())


def below_left(a: Nat, b: Nat, top: Nat, q: Eq[max2(a, b) <= top, True]) -> Eq[a <= top, True]:
    return le_trans(a, max2(a, b), top, le_max_left(a, b), q)


def below_right(a: Nat, b: Nat, top: Nat, q: Eq[max2(a, b) <= top, True]) -> Eq[b <= top, True]:
    return le_trans(b, max2(a, b), top, le_max_right(a, b), q)


# -- division --------------------------------------------------------------------

def mod_step_bound(
    k: Nat, m: Nat, n: Nat, j: Nat, inv: Eq[k + j, m]
) -> Eq[mod_step(k, m, n, j) <= m, True]:
    match n:
        case 0:
            return le_rewrite_right(k, k + j, m, le_add(k, j), inv)
        case _:
            match j:
                case 0:
                    return mod_step_bound(0, m, n - 1, m, zero_add(m))
                case _:
                    return mod_step_bound(suc(k), m, n - 1, j - 1, trans(suc_add(k, j - 1), inv))


def mod_bound(n: Nat, m: Nat) -> Eq[mod(n, m) <= m, True]:
    return mod_step_bound(0, m, n, m, zero_add(m))


def div_step_bound(k: Nat, m: Nat, n: Nat, j: Nat) -> Eq[div_step(k, m, n, j) <= k + n, True]:
    match n:
        case 0:
            return le_refl(k)
        case _:
            match j:
                case 0:
                    return le_rewrite_right(
                        div_step(suc(k), m, n - 1, m), suc(k) + (n - 1), suc(k + (n - 1)),
                        div_step_bound(suc(k), m, n - 1, m), suc_add(k, n - 1),
                    )
                case _:
                    return le_step(
                        div_step(k, m, n - 1, j - 1), k + (n - 1), div_step_bound(k, m, n - 1, j - 1)
                    )


def div_bound(n: Nat, m: Nat) -> Eq[div(n, m) <= n, True]:
    return le_rewrite_right(div(n, m), 0 + n, n, div_step_bound(0, m, n, m), zero_add(n))


# -- the increment stays within its bounds -------------------------------------------

def value_bound(e: Expr, i: Nat, r: Nat, p: Eq[i <= r, True]) -> Eq[value_of(e, i) <= bound(e, r), True]:
    match e:
        case Lit(c):
            return le_refl(c)
        case Counter():
            return p
        case Add(a, b):
            return add_mono(
                value_of(a, i), bound(a, r), value_of(b, i), bound(b, r),
                value_bound(a, i, r, p), value_bound(b, i, r, p),
            )
        case Mul(a, b):
            return mul_mono(
                value_of(a, i), bound(a, r), value_of(b, i), bound(b, r),
                value_bound(a, i, r, p), value_bound(b, i, r, p),
            )
        case Mod(a, m):
            return mod_bound(value_of(a, i), m)
        case Div(a, m):
            return le_trans(
                div(value_of(a, i), m), value_of(a, i), bound(a, r),
                div_bound(value_of(a, i), m), value_bound(a, i, r, p),
            )


def bound_peak(e: Expr, r: Nat) -> Eq[bound(e, r) <= peak(e, r), True]:
    match e:
        case Lit(c):
            return le_refl(c)
        case Counter():
            return le_refl(r)
        case Add(a, b):
            return le_max_left(bound(a, r) + bound(b, r), max2(peak(a, r), peak(b, r)))
        case Mul(a, b):
            return le_max_left(bound(a, r) * bound(b, r), max2(peak(a, r), peak(b, r)))
        case Mod(a, m):
            return le_trans(
                m, suc(m), max2(suc(m), peak(a, r)),
                le_step(m, m, le_refl(m)), le_max_left(suc(m), peak(a, r)),
            )
        case Div(a, m):
            return le_trans(
                bound(a, r), peak(a, r), max2(suc(m), peak(a, r)),
                bound_peak(a, r), le_max_right(suc(m), peak(a, r)),
            )


def fits_within(
    e: Expr, i: Nat, r: Nat, top: Nat, p: Eq[i <= r, True], q: Eq[peak(e, r) <= top, True]
) -> Eq[fits(e, i, top), True]:
    match e:
        case Lit(c):
            return q
        case Counter():
            return le_trans(i, r, top, p, q)
        case Add(a, b):
            return both(
                both(
                    fits_within(a, i, r, top, p, below_left(
                        peak(a, r), peak(b, r), top,
                        below_right(bound(a, r) + bound(b, r), max2(peak(a, r), peak(b, r)), top, q),
                    )),
                    fits_within(b, i, r, top, p, below_right(
                        peak(a, r), peak(b, r), top,
                        below_right(bound(a, r) + bound(b, r), max2(peak(a, r), peak(b, r)), top, q),
                    )),
                ),
                le_trans(
                    value_of(a, i) + value_of(b, i), bound(a, r) + bound(b, r), top,
                    add_mono(
                        value_of(a, i), bound(a, r), value_of(b, i), bound(b, r),
                        value_bound(a, i, r, p), value_bound(b, i, r, p),
                    ),
                    below_left(bound(a, r) + bound(b, r), max2(peak(a, r), peak(b, r)), top, q),
                ),
            )
        case Mul(a, b):
            return both(
                both(
                    fits_within(a, i, r, top, p, below_left(
                        peak(a, r), peak(b, r), top,
                        below_right(bound(a, r) * bound(b, r), max2(peak(a, r), peak(b, r)), top, q),
                    )),
                    fits_within(b, i, r, top, p, below_right(
                        peak(a, r), peak(b, r), top,
                        below_right(bound(a, r) * bound(b, r), max2(peak(a, r), peak(b, r)), top, q),
                    )),
                ),
                le_trans(
                    value_of(a, i) * value_of(b, i), bound(a, r) * bound(b, r), top,
                    mul_mono(
                        value_of(a, i), bound(a, r), value_of(b, i), bound(b, r),
                        value_bound(a, i, r, p), value_bound(b, i, r, p),
                    ),
                    below_left(bound(a, r) * bound(b, r), max2(peak(a, r), peak(b, r)), top, q),
                ),
            )
        case Mod(a, m):
            return both(
                both(
                    fits_within(a, i, r, top, p, below_right(suc(m), peak(a, r), top, q)),
                    below_left(suc(m), peak(a, r), top, q),
                ),
                le_trans(
                    mod(value_of(a, i), m), suc(m), top,
                    le_step(mod(value_of(a, i), m), m, mod_bound(value_of(a, i), m)),
                    below_left(suc(m), peak(a, r), top, q),
                ),
            )
        case Div(a, m):
            return both(
                both(
                    fits_within(a, i, r, top, p, below_right(suc(m), peak(a, r), top, q)),
                    below_left(suc(m), peak(a, r), top, q),
                ),
                le_trans(
                    div(value_of(a, i), m), bound(a, r), top,
                    le_trans(
                        div(value_of(a, i), m), value_of(a, i), bound(a, r),
                        div_bound(value_of(a, i), m), value_bound(a, i, r, p),
                    ),
                    le_trans(
                        bound(a, r), peak(a, r), top,
                        bound_peak(a, r), below_right(suc(m), peak(a, r), top, q),
                    ),
                ),
            )


# -- the loop stays within its bounds ------------------------------------------------

def read_within(
    i: Nat, n: Nat, r: Nat, first: Bool, go: Eq[i < n, True], within: Eq[n <= reach(r, first), True]
) -> Eq[read_at(i, first) <= r, True]:
    match first:
        case True:
            return le_trans(suc(i), n, r, lt_suc_le(i, n, go), within)
        case False:
            return le_trans(suc(i), n, suc(r), lt_suc_le(i, n, go), within)


def increment_bound(
    i: Nat, n: Nat, e: Expr, first: Bool, r: Nat, h: Nat,
    go: Eq[i < n, True],
    within: Eq[n <= reach(r, first), True],
    step: Eq[bound(e, r) <= h, True],
) -> Eq[value_of(e, read_at(i, first)) <= h, True]:
    return le_trans(
        value_of(e, read_at(i, first)), bound(e, r), h,
        value_bound(e, read_at(i, first), r, read_within(i, n, r, first, go, within)),
        step,
    )


def turn_holds(
    fuel: Nat, i: Nat, acc: Nat, n: Nat, e: Expr, first: Bool, top: Nat, r: Nat, h: Nat,
    go: Eq[i < n, True],
    within: Eq[n <= reach(r, first), True],
    counter: Eq[n <= top, True],
    step: Eq[bound(e, r) <= h, True],
    parts: Eq[peak(e, r) <= top, True],
    budget: Eq[acc + h * suc(fuel) <= top, True],
) -> Eq[turn_ok(i, acc, e, first, top), True]:
    return both(
        fits_within(e, read_at(i, first), r, top, read_within(i, n, r, first, go, within), parts),
        both(
            le_trans(
                acc + value_of(e, read_at(i, first)), acc + h * suc(fuel), top,
                add_mono_right(
                    acc, value_of(e, read_at(i, first)), h * suc(fuel),
                    le_trans(
                        value_of(e, read_at(i, first)), h, h * suc(fuel),
                        increment_bound(i, n, e, first, r, h, go, within, step),
                        le_add_left(h * fuel, h),
                    ),
                ),
                budget,
            ),
            le_trans(suc(i), n, top, lt_suc_le(i, n, go), counter),
        ),
    )


def next_budget(
    fuel: Nat, i: Nat, acc: Nat, n: Nat, e: Expr, first: Bool, r: Nat, h: Nat, top: Nat,
    go: Eq[i < n, True],
    within: Eq[n <= reach(r, first), True],
    step: Eq[bound(e, r) <= h, True],
    budget: Eq[acc + h * suc(fuel) <= top, True],
) -> Eq[acc + value_of(e, read_at(i, first)) + h * fuel <= top, True]:
    return le_trans(
        acc + value_of(e, read_at(i, first)) + h * fuel, acc + h + h * fuel, top,
        add_mono_left(
            acc + value_of(e, read_at(i, first)), acc + h, h * fuel,
            add_mono_right(acc, value_of(e, read_at(i, first)), h, increment_bound(i, n, e, first, r, h, go, within, step)),
        ),
        le_rewrite_left(
            acc + (h * fuel + h), acc + h + h * fuel, top, budget,
            sym(trans(add_assoc(acc, h, h * fuel), add_cong_right(acc, h + h * fuel, h * fuel + h, add_comm(h, h * fuel)))),
        ),
    )


def turn_cases(
    go: Bool, fuel: Nat, i: Nat, acc: Nat, n: Nat, e: Expr, first: Bool, top: Nat,
    seen: Eq[i < n, go],
    now: Fn[Eq[i < n, True], Eq[turn_ok(i, acc, e, first, top), True]],
    later: Fn[
        Eq[i < n, True],
        Eq[safe(fuel, suc(i), acc + value_of(e, read_at(i, first)), n, e, first, top), True],
    ],
) -> Eq[
    band(
        turn_ok(i, acc, e, first, top),
        safe(fuel, suc(i), acc + value_of(e, read_at(i, first)), n, e, first, top),
    ) if go else True,
    True,
]:
    match go:
        case True:
            return both(now(seen), later(seen))
        case False:
            return Refl()


def loop_safe(
    fuel: Nat, i: Nat, acc: Nat, n: Nat, e: Expr, first: Bool, top: Nat, r: Nat, h: Nat,
    enough: Eq[n <= i + fuel, True],
    within: Eq[n <= reach(r, first), True],
    counter: Eq[n <= top, True],
    step: Eq[bound(e, r) <= h, True],
    parts: Eq[peak(e, r) <= top, True],
    budget: Eq[acc + h * fuel <= top, True],
) -> Eq[safe(fuel, i, acc, n, e, first, top), True]:
    match fuel:
        case 0:
            return not_lt(n, i, enough)
        case _:
            return turn_cases(
                i < n, fuel - 1, i, acc, n, e, first, top, Refl(),
                lambda go: turn_holds(
                    fuel - 1, i, acc, n, e, first, top, r, h, go, within, counter, step, parts, budget
                ),
                lambda go: loop_safe(
                    fuel - 1, suc(i), acc + value_of(e, read_at(i, first)), n, e, first, top, r, h,
                    le_rewrite_right(n, suc(i + (fuel - 1)), suc(i) + (fuel - 1), enough, sym(suc_add(i, fuel - 1))),
                    within, counter, step, parts,
                    next_budget(fuel - 1, i, acc, n, e, first, r, h, top, go, within, step, budget),
                ),
            )


def certify(
    n: Nat, start: Nat, initial: Nat, e: Expr, first: Bool, top: Nat, limit: Nat, r: Nat, h: Nat,
    called: Eq[n <= limit, True],
    constants: Eq[band(start <= top, initial <= top), True],
    reads: Eq[limit <= reach(r, first), True],
    counts: Eq[limit <= top, True],
    step: Eq[bound(e, r) <= h, True],
    parts: Eq[peak(e, r) <= top, True],
    total: Eq[initial + h * limit <= top, True],
) -> Eq[runs_safely(n, start, initial, e, first, top), True]:
    """Every closed condition is decided by the kernel when it checks ``Refl()``."""
    return both(
        constants,
        both(
            le_trans(n, limit, top, called, counts),
            loop_safe(
                n, start, initial, n, e, first, top, r, h,
                le_add_left(start, n),
                le_trans(n, limit, reach(r, first), called, reads),
                le_trans(n, limit, top, called, counts),
                step,
                parts,
                le_trans(
                    initial + h * n, initial + h * limit, top,
                    add_mono_right(initial, h * n, h * limit, mul_mono_right(h, n, limit, called)),
                    total,
                ),
            ),
        ),
    )
