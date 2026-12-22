"""Linear arithmetic on natural numbers: a certificate checker and its proof.

``linear(h1, h2, ...)`` in checked source proves a goal that follows from the
given facts by linear arithmetic.  The elaborator looks for the reason outside
the kernel and writes it down as one multiplier for each fact.  This module is
what the kernel relies on: :func:`refutes` checks such multipliers by
computing with numbers, and :func:`refute` proves that a passing check means
the facts contradict each other.

A fact is ``left <= right`` between linear terms.  Multiplying the facts and
adding them up gives one more true fact ``L <= R``.  If ``L`` has at least the
coefficients of ``R`` and a larger constant, then ``R < L`` for all natural
values of the atoms, so not all facts can hold.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import (
    add_cong, add_mono, add_mul, add_swap, band_left, band_right, le_false_lt,
    le_rewrite_left, le_rewrite_right, le_trans, lt_suc_le, mul_add, mul_assoc, mul_mono_right,
    one_mul, suc_add, suc_le_self, zero_add, zero_mul,
)
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, List, Nil, Refl, Unit, absurd, band, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Nat, Type, impossible, suc


# -- linear terms ----------------------------------------------------------------

class Linear(Data):
    """A linear term over numbered atoms."""


@dataclass(frozen=True)
class Number(Linear):
    number: Nat


@dataclass(frozen=True)
class Atom(Linear):
    index: Nat


@dataclass(frozen=True)
class Plus(Linear):
    left: Linear
    right: Linear


@dataclass(frozen=True)
class Times(Linear):
    factor: Nat
    term: Linear


def nth(env: List[Nat], i: Nat) -> Nat:
    match env:
        case Nil():
            return 0
        case Cons(x, rest):
            match i:
                case 0:
                    return x
                case _:
                    return nth(rest, i - 1)


def value(t: Linear, env: List[Nat]) -> Nat:
    match t:
        case Number(k):
            return k
        case Atom(i):
            return nth(env, i)
        case Plus(a, b):
            return value(a, env) + value(b, env)
        case Times(k, a):
            return k * value(a, env)


# -- coefficients ------------------------------------------------------------------

def unit(i: Nat) -> List[Nat]:
    match i:
        case 0:
            return Cons(1, Nil())
        case _:
            return Cons(0, unit(i - 1))


def merge(a: List[Nat], b: List[Nat]) -> List[Nat]:
    match a:
        case Nil():
            return b
        case Cons(x, xs):
            match b:
                case Nil():
                    return Cons(x, xs)
                case Cons(y, ys):
                    return Cons(x + y, merge(xs, ys))


def scale(k: Nat, a: List[Nat]) -> List[Nat]:
    match a:
        case Nil():
            return Nil()
        case Cons(x, xs):
            return Cons(k * x, scale(k, xs))


def constant(t: Linear) -> Nat:
    match t:
        case Number(k):
            return k
        case Atom(_):
            return 0
        case Plus(a, b):
            return constant(a) + constant(b)
        case Times(k, a):
            return k * constant(a)


def coefficients(t: Linear) -> List[Nat]:
    match t:
        case Number(_):
            return Nil()
        case Atom(i):
            return unit(i)
        case Plus(a, b):
            return merge(coefficients(a), coefficients(b))
        case Times(k, a):
            return scale(k, coefficients(a))


def dot(a: List[Nat], env: List[Nat]) -> Nat:
    match a:
        case Nil():
            return 0
        case Cons(k, ks):
            match env:
                case Nil():
                    return 0
                case Cons(x, xs):
                    return k * x + dot(ks, xs)


def dot_unit(i: Nat, env: List[Nat]) -> Eq[nth(env, i), dot(unit(i), env)]:
    match env:
        case Nil():
            match i:
                case 0:
                    return Refl()
                case _:
                    return Refl()
        case Cons(x, xs):
            match i:
                case 0:
                    return sym(one_mul(x))
                case _:
                    return trans(
                        dot_unit(i - 1, xs),
                        trans(
                            sym(zero_add(dot(unit(i - 1), xs))),
                            add_cong(
                                0, 0 * x, dot(unit(i - 1), xs), dot(unit(i - 1), xs),
                                sym(zero_mul(x)), Refl(),
                            ),
                        ),
                    )


def dot_merge(
    a: List[Nat], b: List[Nat], env: List[Nat]
) -> Eq[dot(a, env) + dot(b, env), dot(merge(a, b), env)]:
    match a:
        case Nil():
            return zero_add(dot(b, env))
        case Cons(x, xs):
            match b:
                case Nil():
                    return Refl()
                case Cons(y, ys):
                    match env:
                        case Nil():
                            return Refl()
                        case Cons(v, vs):
                            return trans(
                                add_swap(x * v, dot(xs, vs), y * v, dot(ys, vs)),
                                add_cong(
                                    x * v + y * v, (x + y) * v,
                                    dot(xs, vs) + dot(ys, vs), dot(merge(xs, ys), vs),
                                    sym(add_mul(x, y, v)), dot_merge(xs, ys, vs),
                                ),
                            )


def dot_scale(k: Nat, a: List[Nat], env: List[Nat]) -> Eq[k * dot(a, env), dot(scale(k, a), env)]:
    match a:
        case Nil():
            return Refl()
        case Cons(x, xs):
            match env:
                case Nil():
                    return Refl()
                case Cons(v, vs):
                    return trans(
                        mul_add(k, x * v, dot(xs, vs)),
                        add_cong(
                            k * (x * v), (k * x) * v, k * dot(xs, vs), dot(scale(k, xs), vs),
                            sym(mul_assoc(k, x, v)), dot_scale(k, xs, vs),
                        ),
                    )


def times_cong(k: Nat, a: Nat, b: Nat, e: Eq[a, b]) -> Eq[k * a, k * b]:
    match e:
        case Refl():
            return Refl()


def normal(
    t: Linear, env: List[Nat]
) -> Eq[value(t, env), constant(t) + dot(coefficients(t), env)]:
    """A term's value is its constant plus its coefficients times the atoms."""
    match t:
        case Number(_):
            return Refl()
        case Atom(i):
            return trans(dot_unit(i, env), sym(zero_add(dot(unit(i), env))))
        case Plus(a, b):
            return trans(
                add_cong(
                    value(a, env), constant(a) + dot(coefficients(a), env),
                    value(b, env), constant(b) + dot(coefficients(b), env),
                    normal(a, env), normal(b, env),
                ),
                trans(
                    add_swap(
                        constant(a), dot(coefficients(a), env), constant(b), dot(coefficients(b), env)
                    ),
                    add_cong(
                        constant(a) + constant(b), constant(a) + constant(b),
                        dot(coefficients(a), env) + dot(coefficients(b), env),
                        dot(merge(coefficients(a), coefficients(b)), env),
                        Refl(), dot_merge(coefficients(a), coefficients(b), env),
                    ),
                ),
            )
        case Times(k, a):
            return trans(
                times_cong(k, value(a, env), constant(a) + dot(coefficients(a), env), normal(a, env)),
                trans(
                    mul_add(k, constant(a), dot(coefficients(a), env)),
                    add_cong(
                        k * constant(a), k * constant(a),
                        k * dot(coefficients(a), env), dot(scale(k, coefficients(a)), env),
                        Refl(), dot_scale(k, coefficients(a), env),
                    ),
                ),
            )


# -- comparing two terms by their coefficients -----------------------------------------

def dominated(a: List[Nat], b: List[Nat]) -> Bool:
    """Whether each coefficient in ``a`` is at most the one in ``b``."""
    match a:
        case Nil():
            return True
        case Cons(x, xs):
            match b:
                case Nil():
                    return band(x <= 0, dominated(xs, Nil()))
                case Cons(y, ys):
                    return band(x <= y, dominated(xs, ys))


def mul_mono_left(a: Nat, b: Nat, x: Nat, p: Eq[a <= b, True]) -> Eq[a * x <= b * x, True]:
    match x:
        case 0:
            return Refl()
        case _:
            return add_mono(a * (x - 1), b * (x - 1), a, b, mul_mono_left(a, b, x - 1, p), p)


def dot_mono(
    a: List[Nat], b: List[Nat], env: List[Nat], p: Eq[dominated(a, b), True]
) -> Eq[dot(a, env) <= dot(b, env), True]:
    match a:
        case Nil():
            return Refl()
        case Cons(x, xs):
            match env:
                case Nil():
                    return Refl()
                case Cons(v, vs):
                    match b:
                        case Nil():
                            return le_rewrite_right(
                                x * v + dot(xs, vs), 0 * v + 0, 0,
                                add_mono(
                                    x * v, 0 * v, dot(xs, vs), 0,
                                    mul_mono_left(x, 0, v, band_left(x <= 0, dominated(xs, Nil()), p)),
                                    dot_mono(
                                        xs, Nil(), vs, band_right(x <= 0, dominated(xs, Nil()), p)
                                    ),
                                ),
                                zero_mul(v),
                            )
                        case Cons(y, ys):
                            return add_mono(
                                x * v, y * v, dot(xs, vs), dot(ys, vs),
                                mul_mono_left(x, y, v, band_left(x <= y, dominated(xs, ys), p)),
                                dot_mono(xs, ys, vs, band_right(x <= y, dominated(xs, ys), p)),
                            )


def exceeds(left: Linear, right: Linear) -> Bool:
    """Whether ``right < left`` for all values of the atoms, seen from the coefficients."""
    return band(
        constant(right) < constant(left), dominated(coefficients(right), coefficients(left))
    )


def exceeds_sound(
    left: Linear, right: Linear, env: List[Nat], p: Eq[exceeds(left, right), True]
) -> Eq[suc(value(right, env)) <= value(left, env), True]:
    return le_rewrite_right(
        suc(value(right, env)),
        constant(left) + dot(coefficients(left), env),
        value(left, env),
        le_rewrite_left(
            suc(constant(right)) + dot(coefficients(right), env),
            suc(value(right, env)),
            constant(left) + dot(coefficients(left), env),
            add_mono(
                suc(constant(right)), constant(left),
                dot(coefficients(right), env), dot(coefficients(left), env),
                lt_suc_le(
                    constant(right), constant(left),
                    band_left(
                        constant(right) < constant(left),
                        dominated(coefficients(right), coefficients(left)), p,
                    ),
                ),
                dot_mono(
                    coefficients(right), coefficients(left), env,
                    band_right(
                        constant(right) < constant(left),
                        dominated(coefficients(right), coefficients(left)), p,
                    ),
                ),
            ),
            trans(
                suc_add(constant(right), dot(coefficients(right), env)),
                sym(add_cong(
                    value(right, env), constant(right) + dot(coefficients(right), env), 1, 1,
                    normal(right, env), Refl(),
                )),
            ),
        ),
        sym(normal(left, env)),
    )


# -- facts and their combination ---------------------------------------------------------

class Fact(Data):
    """``left <= right``, to be used ``times`` times."""


@dataclass(frozen=True)
class Le(Fact):
    times: Nat
    left: Linear
    right: Linear


def total_left(facts: List[Fact]) -> Linear:
    match facts:
        case Nil():
            return Number(0)
        case Cons(Le(k, a, _), rest):
            return Plus(Times(k, a), total_left(rest))


def total_right(facts: List[Fact]) -> Linear:
    match facts:
        case Nil():
            return Number(0)
        case Cons(Le(k, _, b), rest):
            return Plus(Times(k, b), total_right(rest))


def hold(facts: List[Fact], env: List[Nat]) -> Type:
    """One proof for each fact."""
    match facts:
        case Nil():
            return Unit
        case Cons(Le(_, a, b), rest):
            return And[Eq[value(a, env) <= value(b, env), True], hold(rest, env)]


def total_holds(
    facts: List[Fact], env: List[Nat], proofs: hold(facts, env)
) -> Eq[value(total_left(facts), env) <= value(total_right(facts), env), True]:
    match facts:
        case Nil():
            return Refl()
        case Cons(Le(k, a, b), rest):
            match proofs:
                case Both(first, others):
                    return add_mono(
                        k * value(a, env), k * value(b, env),
                        value(total_left(rest), env), value(total_right(rest), env),
                        mul_mono_right(k, value(a, env), value(b, env), first),
                        total_holds(rest, env, others),
                    )


def refutes(facts: List[Fact]) -> Bool:
    """The check the kernel computes."""
    return exceeds(total_left(facts), total_right(facts))


def true_is_not_false(e: Eq[True, False]) -> Empty:
    return impossible(e)


def refute(
    facts: List[Fact], env: List[Nat], check: Eq[refutes(facts), True], proofs: hold(facts, env)
) -> Empty:
    """Facts whose multipliers pass the check cannot all hold."""
    return true_is_not_false(suc_le_self(
        value(total_right(facts), env),
        le_trans(
            suc(value(total_right(facts), env)),
            value(total_left(facts), env),
            value(total_right(facts), env),
            exceeds_sound(total_left(facts), total_right(facts), env, check),
            total_holds(facts, env, proofs),
        ),
    ))


# -- goals -----------------------------------------------------------------------------

def by_contradiction(
    a: Nat, b: Nat, t: Bool, seen: Eq[a <= b, t], no: Fn[Eq[suc(b) <= a, True], Empty]
) -> Eq[t, True]:
    match t:
        case True:
            return Refl()
        case False:
            return absurd(no(le_false_lt(a, b, seen)))


def prove_le(
    goal: Linear, bound: Linear, times: Nat, facts: List[Fact], env: List[Nat],
    check: Eq[refutes(Cons(Le(times, Plus(bound, Number(1)), goal), facts)), True],
    proofs: hold(facts, env),
) -> Eq[value(goal, env) <= value(bound, env), True]:
    """``goal <= bound`` when the facts contradict ``bound + 1 <= goal``."""
    return by_contradiction(
        value(goal, env), value(bound, env), value(goal, env) <= value(bound, env), Refl(),
        lambda no: refute(
            Cons(Le(times, Plus(bound, Number(1)), goal), facts), env, check, Both(no, proofs)
        ),
    )
