"""Sums and products of natural numbers in one form.

``linear`` treats a product of unknowns as one unknown. Two spellings of the
same product, such as ``(a + b) * c`` and ``c * b + a * c``, become equal here:
an expression is multiplied out into a sum of terms, each a number times a
sorted product of unknowns. :func:`ring_equal` proves that expressions with the
same form have the same value; the kernel computes the forms.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import add_mul, band_left, band_right, mul_add, mul_assoc, mul_comm, nat_eq_true
from pcc.proof.lists import same, same_true
from pcc.proof.prelude import Eq, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Nat, given, impossible, linear

__all__ = ["At", "Num", "Plus", "Ring", "Times", "ring_equal", "worth"]


class Ring(Data):
    """An expression over the numbers of a list."""


@dataclass(frozen=True)
class Num(Ring):
    n: Nat


@dataclass(frozen=True)
class At(Ring):
    i: Nat


@dataclass(frozen=True)
class Plus(Ring):
    left: Ring
    right: Ring


@dataclass(frozen=True)
class Times(Ring):
    left: Ring
    right: Ring


def pick(env: list[Nat], i: Nat) -> Nat:
    match env, i:
        case ([], _):
            return 0
        case ([x, *_], 0):
            return x
        case ([_, *rest], _):
            return pick(rest, i - 1)


def worth(e: Ring, env: list[Nat]) -> Nat:
    match e:
        case Num(n):
            return n
        case At(i):
            return pick(env, i)
        case Plus(a, b):
            return worth(a, env) + worth(b, env)
        case Times(a, b):
            return worth(a, env) * worth(b, env)


# -- products of unknowns -------------------------------------------------------

def product(m: list[Nat], env: list[Nat]) -> Nat:
    match m:
        case []:
            return 1
        case [i, *rest]:
            return pick(env, i) * product(rest, env)


def merged(a: list[Nat], b: list[Nat]) -> list[Nat]:
    match a, b:
        case ([], _):
            return b
        case ([i, *rest], []):
            return [i, *rest]
        case ([i, *rest], [j, *more]):
            if i <= j:
                return [i, *merged(rest, [j, *more])]
            return [j, *merged([i, *rest], more)]


def swap_factors(x: Nat, y: Nat, z: Nat) -> Eq[x * (y * z), y * (x * z)]:
    return trans(
        sym(mul_assoc(x, y, z)), trans(cong(lambda k: k * z, mul_comm(x, y)), mul_assoc(y, x, z))
    )


def product_merged(a: list[Nat], b: list[Nat], env: list[Nat]) -> Eq[product(merged(a, b), env), product(a, env) * product(b, env)]:
    match a, b:
        case ([], _):
            return linear(mul_comm(1, product(b, env)))
        case ([_, *_], []):
            return linear()
        case ([i, *rest], [j, *more]):
            if i <= j:
                return trans(
                    cong(lambda k: pick(env, i) * k, product_merged(rest, [j, *more], env)),
                    sym(mul_assoc(pick(env, i), product(rest, env), product([j, *more], env))),
                )
            return trans(
                cong(lambda k: pick(env, j) * k, product_merged([i, *rest], more, env)),
                swap_factors(pick(env, j), product([i, *rest], env), product(more, env)),
            )


# -- sums of terms --------------------------------------------------------------

def total_worth(p: list[tuple[Nat, list[Nat]]], env: list[Nat]) -> Nat:
    match p:
        case []:
            return 0
        case [(k, m), *rest]:
            return k * product(m, env) + total_worth(rest, env)


def before(a: list[Nat], b: list[Nat]) -> Bool:
    """The order of the terms; any order would do."""
    match a, b:
        case ([], _):
            return True
        case ([_, *_], []):
            return False
        case ([i, *rest], [j, *more]):
            return i < j or (i == j and before(rest, more))


def summed(p: list[tuple[Nat, list[Nat]]], q: list[tuple[Nat, list[Nat]]]) -> list[tuple[Nat, list[Nat]]]:
    match p, q:
        case ([], _):
            return q
        case ([s, *rest], []):
            return [s, *rest]
        case ([(k, m), *rest], [(l, n), *more]):
            if same(m, n):
                return [(k + l, m), *summed(rest, more)]
            if before(m, n):
                return [(k, m), *summed(rest, [(l, n), *more])]
            return [(l, n), *summed([(k, m), *rest], more)]


def times_term(k: Nat, m: list[Nat], p: list[tuple[Nat, list[Nat]]]) -> list[tuple[Nat, list[Nat]]]:
    match p:
        case []:
            return []
        case [(l, n), *rest]:
            return summed([(k * l, merged(m, n))], times_term(k, m, rest))


def multiplied(p: list[tuple[Nat, list[Nat]]], q: list[tuple[Nat, list[Nat]]]) -> list[tuple[Nat, list[Nat]]]:
    match p:
        case []:
            return []
        case [(k, m), *rest]:
            return summed(times_term(k, m, q), multiplied(rest, q))


def form(e: Ring) -> list[tuple[Nat, list[Nat]]]:
    match e:
        case Num(n):
            if n == 0:
                return []
            return [(n, [])]
        case At(i):
            return [(1, [i])]
        case Plus(a, b):
            return summed(form(a), form(b))
        case Times(a, b):
            return multiplied(form(a), form(b))


def worth_summed(
    p: list[tuple[Nat, list[Nat]]], q: list[tuple[Nat, list[Nat]]], env: list[Nat]
) -> Eq[total_worth(summed(p, q), env), total_worth(p, env) + total_worth(q, env)]:
    match p, q:
        case ([], _):
            return linear()
        case ([_, *_], []):
            return linear()
        case ([(k, m), *rest], [(l, n), *more]):
            if same(m, n):
                equal = same_true(m, n, given())
                return linear(
                    add_mul(k, l, product(m, env)),
                    cong(lambda o: l * product(o, env), equal),
                    worth_summed(rest, more, env),
                )
            if before(m, n):
                return linear(worth_summed(rest, [(l, n), *more], env))
            return linear(worth_summed([(k, m), *rest], more, env))


def four(a: Nat, b: Nat, c: Nat, d: Nat) -> Eq[(a * b) * (c * d), (a * c) * (b * d)]:
    return trans(
        mul_assoc(a, b, c * d),
        trans(cong(lambda o: a * o, swap_factors(b, c, d)), sym(mul_assoc(a, c, b * d))),
    )


def worth_times_term(
    k: Nat, m: list[Nat], p: list[tuple[Nat, list[Nat]]], env: list[Nat]
) -> Eq[total_worth(times_term(k, m, p), env), (k * product(m, env)) * total_worth(p, env)]:
    match p:
        case []:
            return Refl()
        case [(l, n), *rest]:
            return linear(
                worth_summed([(k * l, merged(m, n))], times_term(k, m, rest), env),
                worth_times_term(k, m, rest, env),
                cong(lambda o: (k * l) * o, product_merged(m, n, env)),
                mul_add(k * product(m, env), l * product(n, env), total_worth(rest, env)),
                four(k, l, product(m, env), product(n, env)),
            )


def worth_multiplied(
    p: list[tuple[Nat, list[Nat]]], q: list[tuple[Nat, list[Nat]]], env: list[Nat]
) -> Eq[total_worth(multiplied(p, q), env), total_worth(p, env) * total_worth(q, env)]:
    match p:
        case []:
            return linear(mul_comm(0, total_worth(q, env)))
        case [(k, m), *rest]:
            return linear(
                worth_summed(times_term(k, m, q), multiplied(rest, q), env),
                worth_times_term(k, m, q, env),
                worth_multiplied(rest, q, env),
                add_mul(k * product(m, env), total_worth(rest, env), total_worth(q, env)),
            )


def worth_form(e: Ring, env: list[Nat]) -> Eq[total_worth(form(e), env), worth(e, env)]:
    match e:
        case Num(n):
            if n == 0:
                return linear()
            return linear()
        case At(i):
            return linear(mul_comm(1, pick(env, i)))
        case Plus(a, b):
            return linear(worth_summed(form(a), form(b), env), worth_form(a, env), worth_form(b, env))
        case Times(a, b):
            return trans(
                worth_multiplied(form(a), form(b), env),
                trans(
                    cong(lambda o: o * total_worth(form(b), env), worth_form(a, env)),
                    cong(lambda o: worth(a, env) * o, worth_form(b, env)),
                ),
            )


def alike(p: list[tuple[Nat, list[Nat]]], q: list[tuple[Nat, list[Nat]]]) -> Bool:
    match p, q:
        case ([], []):
            return True
        case ([(k, m), *rest], [(l, n), *more]):
            return (k == l and same(m, n)) and alike(rest, more)
        case (_, _):
            return False


def alike_worth(
    p: list[tuple[Nat, list[Nat]]], q: list[tuple[Nat, list[Nat]]], env: list[Nat], yes: Eq[alike(p, q), True]
) -> Eq[total_worth(p, env), total_worth(q, env)]:
    match p, q:
        case ([], []):
            return Refl()
        case ([], [_, *_]):
            return impossible(yes)
        case ([_, *_], []):
            return impossible(yes)
        case ([(k, m), *rest], [(l, n), *more]):
            here = band_left(k == l and same(m, n), alike(rest, more), yes)
            return linear(
                cong(lambda o: o * product(m, env), nat_eq_true(k, l, band_left(k == l, same(m, n), here))),
                cong(lambda o: l * product(o, env), same_true(m, n, band_right(k == l, same(m, n), here))),
                alike_worth(rest, more, env, band_right(k == l and same(m, n), alike(rest, more), yes)),
            )


def ring_equal(a: Ring, b: Ring, env: list[Nat], yes: Eq[alike(form(a), form(b)), True]) -> Eq[worth(a, env), worth(b, env)]:
    """Expressions with the same form have the same value."""
    return trans(sym(worth_form(a, env)), trans(alike_worth(form(a), form(b), env, yes), worth_form(b, env)))
