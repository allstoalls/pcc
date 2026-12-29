"""Check two fixed-width expressions against one polynomial certificate.

An input word is a bit pattern. With k = 2**width - 1, every operation
wraps modulo k + 1. Subtraction a - b is encoded as a + k*b. The theorem
covers all environments, independently of how the optimizer found a result.
Only the conversion between structured IR and these terms needs to know the
opcodes, argument numbering and target width.
"""

from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, monus_back, nat_eq_true
from pcc.proof.division import division, mod_less
from pcc.proof.loops import known
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import Eq, Inl, Inr, Refl, cong, monus, sym, trans
from pcc.proof.ring import (
    At, Num, Plus, Ring, Times, alike, alike_worth, form, pick, product,
    total_worth, worth, worth_form,
)
from pcc.proof.runtime import Bool, Nat, linear, rewrite, suc


def wrap(n: Nat, k: Nat) -> Nat:
    return n % suc(k)


def drop_multiple(n: Nat, r: Nat, q: Nat, k: Nat, same: Eq[n, suc(k) * q + r]) -> Eq[wrap(n, k), wrap(r, k)]:
    """Dropping any whole number of moduli preserves the low bits."""
    m = suc(k)
    return division_unique(
        n, m, q + r // m, wrap(r, k),
        linear(same, division(r, m, Refl())), mod_less(r, m, Refl()), Refl(),
    ).right


def wrap_add(x: Nat, y: Nat, k: Nat) -> Eq[wrap(x + y, k), wrap(wrap(x, k) + wrap(y, k), k)]:
    m = suc(k)
    return drop_multiple(
        x + y, wrap(x, k) + wrap(y, k), x // m + y // m, k,
        linear(division(x, m, Refl()), division(y, m, Refl())),
    )


def wrap_mul(x: Nat, y: Nat, k: Nat) -> Eq[wrap(x * y, k), wrap(wrap(x, k) * wrap(y, k), k)]:
    m = suc(k)
    left = cong(lambda a: a * y, division(x, m, Refl()))
    right = cong(lambda a: wrap(x, k) * a, division(y, m, Refl()))
    return drop_multiple(
        x * y, wrap(x, k) * wrap(y, k), (x // m) * y + wrap(x, k) * (y // m), k,
        linear(left, right),
    )


def subtract(x: Nat, y: Nat, k: Nat, fits: Eq[y <= k, True]) -> Eq[
    wrap(x + k * y, k), wrap(x + monus(suc(k), y), k)
]:
    """Encoding subtraction by multiplication gives (x + modulus - y) % modulus."""
    m = suc(k)
    both = x + k * y + m
    return trans(sym(drop_multiple(both, x + k * y, 1, k, linear())),
                 drop_multiple(both, x + monus(m, y), y, k, linear(monus_back(m, y, linear(fits)))))


def evaluate(e: Ring, env: list[Nat], k: Nat) -> Nat:
    match e:
        case Num(n):
            return wrap(n, k)
        case At(i):
            return wrap(pick(env, i), k)
        case Plus(a, b):
            return wrap(evaluate(a, env, k) + evaluate(b, env, k), k)
        case Times(a, b):
            return wrap(evaluate(a, env, k) * evaluate(b, env, k), k)


def wrap_once(e: Ring, env: list[Nat], k: Nat) -> Eq[evaluate(e, env, k), wrap(worth(e, env), k)]:
    match e:
        case Num(_):
            return Refl()
        case At(_):
            return Refl()
        case Plus(a, b):
            step = wrap_add(worth(a, env), worth(b, env), k)
            return rewrite(wrap_once(a, env, k), rewrite(wrap_once(b, env, k), sym(step)))
        case Times(a, b):
            step = wrap_mul(worth(a, env), worth(b, env), k)
            return rewrite(wrap_once(a, env, k), rewrite(wrap_once(b, env, k), sym(step)))


def reduce_terms(p: list[tuple[Nat, list[Nat]]], k: Nat) -> list[tuple[Nat, list[Nat]]]:
    """Reduce coefficients and omit zero terms, including cancelled products."""
    match p:
        case []:
            return []
        case [(n, indices), *rest]:
            if wrap(n, k) == 0:
                return reduce_terms(rest, k)
            return [(wrap(n, k), indices), *reduce_terms(rest, k)]


def reduced_worth(p: list[tuple[Nat, list[Nat]]], env: list[Nat], k: Nat) -> Eq[
    wrap(total_worth(p, env), k), wrap(total_worth(reduce_terms(p, k), env), k)
]:
    match p:
        case []:
            return Refl()
        case [(n, indices), *rest]:
            x = product(indices, env)
            y = total_worth(rest, env)
            z = total_worth(reduce_terms(rest, k), env)
            first = wrap_add(n * x, y, k)
            coeff = drop_multiple(n * x, wrap(n, k) * x, (n // suc(k)) * x, k,
                                  linear(cong(lambda a: a * x, division(n, suc(k), Refl()))))
            next_sum = wrap_add(wrap(n, k) * x, z, k)
            tail = reduced_worth(rest, env, k)
            step: Eq[wrap(n * x + y, k), wrap(wrap(n, k) * x + z, k)] = trans(
                first, rewrite(coeff, rewrite(tail, sym(next_sum)))
            )
            match known(wrap(n, k) == 0):
                case Inl(zero):
                    gone: Eq[wrap(n, k) * x + z, z] = rewrite(nat_eq_true(wrap(n, k), 0, zero), linear())
                    return rewrite(zero, trans(step, cong(lambda a: wrap(a, k), gone)))
                case Inr(nonzero):
                    return rewrite(nonzero, step)


def normal(e: Ring, k: Nat) -> list[tuple[Nat, list[Nat]]]:
    return reduce_terms(form(e), k)


def accepts(a: Ring, b: Ring, cert: list[tuple[Nat, list[Nat]]], k: Nat) -> Bool:
    return alike(normal(a, k), cert) and alike(normal(b, k), cert)


def matches(e: Ring, env: list[Nat], cert: list[tuple[Nat, list[Nat]]], k: Nat,
            yes: Eq[alike(normal(e, k), cert), True]) -> Eq[evaluate(e, env, k), wrap(total_worth(cert, env), k)]:
    return trans(wrap_once(e, env, k), trans(
        cong(lambda a: wrap(a, k), sym(worth_form(e, env))),
        trans(reduced_worth(form(e), env, k), cong(lambda a: wrap(a, k), alike_worth(normal(e, k), cert, env, yes))),
    ))


def sound(a: Ring, b: Ring, env: list[Nat], cert: list[tuple[Nat, list[Nat]]], k: Nat,
          yes: Eq[accepts(a, b, cert, k), True]) -> Eq[evaluate(a, env, k), evaluate(b, env, k)]:
    first = alike(normal(a, k), cert)
    second = alike(normal(b, k), cert)
    return trans(matches(a, env, cert, k, band_left(first, second, yes)),
                 sym(matches(b, env, cert, k, band_right(first, second, yes))))
