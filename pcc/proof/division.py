"""What ``//`` and ``%`` mean on natural numbers.

The checker reads ``n // m`` as :func:`div` and ``n % m`` as :func:`mod`, once it
has seen that ``m`` is not zero. Python raises for a zero divisor; these
functions return something there, and no checked program can ask for it.
"""

from __future__ import annotations

from pcc.proof.arithmetic import lt_false_le, monus_back
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, monus
from pcc.proof.runtime import Nat, linear, rewrite, suc

__all__ = ["div", "division", "mod", "mod_less"]


def quotient(fuel: Nat, n: Nat, m: Nat) -> Nat:
    match fuel:
        case 0:
            return 0
        case _:
            if n < m:
                return 0
            return suc(quotient(fuel - 1, monus(n, m), m))


def remainder(fuel: Nat, n: Nat, m: Nat) -> Nat:
    match fuel:
        case 0:
            return n
        case _:
            if n < m:
                return n
            return remainder(fuel - 1, monus(n, m), m)


def div(n: Nat, m: Nat) -> Nat:
    """How often ``m`` can be taken from ``n``."""
    return quotient(n, n, m)


def mod(n: Nat, m: Nat) -> Nat:
    """What is left of ``n`` then."""
    return remainder(n, n, m)


def division_in(
    fuel: Nat, n: Nat, m: Nat, positive: Eq[0 < m, True], enough: Eq[n <= fuel, True]
) -> Eq[n, m * quotient(fuel, n, m) + remainder(fuel, n, m)]:
    match known(n < m), fuel:
        case (_, 0):
            return linear()
        case (Inl(e), _):
            return rewrite(e, linear())
        case (Inr(e), _):
            back = monus_back(n, m, lt_false_le(n, m, e))
            less = division_in(fuel - 1, monus(n, m), m, positive, linear(back, positive, enough))
            return rewrite(e, linear(back, less))


def mod_less_in(
    fuel: Nat, n: Nat, m: Nat, positive: Eq[0 < m, True], enough: Eq[n <= fuel, True]
) -> Eq[remainder(fuel, n, m) < m, True]:
    match known(n < m), fuel:
        case (_, 0):
            return linear(positive, enough)
        case (Inl(e), _):
            return rewrite(e, e)
        case (Inr(e), _):
            back = monus_back(n, m, lt_false_le(n, m, e))
            return rewrite(
                e, mod_less_in(fuel - 1, monus(n, m), m, positive, linear(back, positive, enough))
            )


def division(n: Nat, m: Nat, positive: Eq[0 < m, True]) -> Eq[n, m * div(n, m) + mod(n, m)]:
    """Quotient and remainder give the number back."""
    return division_in(n, n, m, positive, linear())


def mod_less(n: Nat, m: Nat, positive: Eq[0 < m, True]) -> Eq[mod(n, m) < m, True]:
    """The remainder is smaller than the divisor."""
    return mod_less_in(n, n, m, positive, linear())
