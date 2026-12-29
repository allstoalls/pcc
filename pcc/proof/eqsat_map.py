"""Lift a scalar certificate to all lanes of a wrapping i32 map.

The launch has 32 threads per group. Each live gid reads one immutable
input and writes the corresponding distinct output exactly once. The final
partial group guards inactive lanes before either access. The device ABI,
thread numbering, buffer sizes and the Metal implementation of unsigned
word operations remain implementation premises.
"""

from __future__ import annotations

from pcc.proof.division import division, mod_less
from pcc.proof.eqsat import accepts, evaluate, sound
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd
from pcc.proof.ring import Ring
from pcc.proof.runtime import Nat, linear, rewrite


def lanes(e: Ring, values: list[Nat]) -> list[Nat]:
    match values:
        case []:
            return []
        case [x, *rest]:
            return [evaluate(e, [x], 4294967295), *lanes(e, rest)]


def same_map(a: Ring, b: Ring, values: list[Nat], cert: list[tuple[Nat, list[Nat]]],
             ok: Eq[accepts(a, b, cert, 4294967295), True]) -> Eq[lanes(a, values), lanes(b, values)]:
    match values:
        case []:
            return Refl()
        case [x, *rest]:
            return rewrite(sound(a, b, [x], cert, 4294967295, ok), rewrite(same_map(a, b, rest, cert, ok), Refl()))


def threads(count: Nat) -> Nat:
    return 32 * ((count + 31) // 32)


def covers(count: Nat, fits: Eq[count < 4294967296, True]) -> And[
    Eq[count <= threads(count), True], Eq[threads(count) <= 4294967296, True]
]:
    parts = division(count + 31, 32, Refl())
    remainder = mod_less(count + 31, 32, Refl())
    # The padded count is a multiple of 32. Bounding the rounded numerator
    # alone would permit as many as 30 gids above the end of the u32 range.
    match known((count + 31) // 32 <= 134217728):
        case Inl(enough):
            return Both(linear(parts, remainder), linear(enough))
        case Inr(too_many):
            return absurd(linear(parts, fits, too_many))
