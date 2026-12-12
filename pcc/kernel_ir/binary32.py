"""``math.sqrt`` and ``math.exp`` of ``@gpu.kernel`` code, in binary32.

A kernel computes in binary32. ``math.sqrt`` gives the correctly rounded
square root. ``math.exp`` is a fixed sequence of correctly rounded binary32
operations, defined here. The device helpers ``pcc_rt::sqrt_f32`` and
``pcc_rt::exp_f32`` in ``metal_finalize`` compute the same values, and this
module is their oracle: a kernel executed as Python with these functions gives
the device's results bit for bit. The exceptions follow CPython's ``math``
module, applied to binary32 results: a negative operand of the square root
raises ``ValueError`` naming it, and a finite operand whose exponential
overflows binary32 raises ``OverflowError``.

The exponential is not correctly rounded. Its error against ``math.exp``,
measured by ``exp_error_ulps`` over every binary32 operand with a finite,
nonzero result, is at most 0.7943 binary32 steps for a normal result and
0.8019 for a subnormal one; the unit tests pin both maxima.
"""

from __future__ import annotations

import math
import struct

# log2(e) rounded to binary32.
LOG2E = 1.4426950216293335
# ln(2) in two parts. LN2_HI has 9 significant bits, so kf * LN2_HI is exact
# for every |kf| <= 151 this sequence uses; LN2_LO is ln(2) - LN2_HI rounded
# to binary32.
LN2_HI = 0.693359375
LN2_LO = -0.00021219444170128554
# 1/7!, 1/6!, 1/5!, 1/4! and 1/3! rounded to binary32, highest degree first.
EXP_COEFFICIENTS = (
    0.00019841270113829523,
    0.0013888889225199819,
    0.008333333767950535,
    0.0416666679084301,
    0.1666666716337204,
)
# Above EXP_HIGH the exponential overflows binary32; below EXP_LOW it rounds
# to zero. Between EXP_HIGH and the overflow threshold (about 88.72) the
# sequence itself reaches infinity.
EXP_HIGH = 89.0
EXP_LOW = -104.0


def f32(value: float) -> float:
    """``value`` rounded to binary32, to nearest even.

    A value beyond the largest binary32 value by half a step or more becomes
    an infinity, as in the C conversion.
    """
    try:
        return struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError:
        return math.copysign(math.inf, value)


def sqrt_f32(x: float) -> float:
    """``math.sqrt`` of the binary32 value ``x``, correctly rounded.

    The binary64 root rounded to binary32 is the correctly rounded binary32
    root. A negative ``x`` raises CPython's ``ValueError``.
    """
    return f32(math.sqrt(x))


def exp_f32(x: float) -> float:
    """``math.exp`` of the binary32 value ``x`` as the kernel computes it.

    Every operation rounds once to binary32, in this order. ``x`` is reduced
    to ``r = x - k ln 2`` with ``|r| <= ln(2) / 2``; a degree-7 polynomial
    gives ``exp(r)``, whose leading ``1 + r_hi`` is added with its rounding
    error kept (Fast2Sum, as ``|1| >= |r_hi|``); the result is scaled by
    ``2**k`` and rounded once more. A NaN is returned unchanged.
    """
    if x != x:
        return x
    if x < EXP_LOW:
        return 0.0
    if x > EXP_HIGH:
        if x == math.inf:
            return x
        raise OverflowError("math range error")
    kf = float(math.floor(f32(f32(x * LOG2E) + 0.5)))
    rh = f32(x - f32(kf * LN2_HI))
    rl = f32(-f32(kf * LN2_LO))
    r = f32(rh + rl)
    r2 = f32(r * r)
    q = EXP_COEFFICIENTS[0]
    for coefficient in EXP_COEFFICIENTS[1:]:
        q = f32(f32(q * r) + coefficient)
    q = f32(f32(q * r) + 0.5)
    s = f32(1.0 + rh)
    err = f32(f32(1.0 - s) + rh)
    e = f32(s + f32(err + f32(rl + f32(q * r2))))
    # e * 2**k is exact in binary64; rounding it once gives the device's
    # result for a normal, subnormal or overflowing value alike.
    y = f32(math.ldexp(e, int(kf)))
    if y == math.inf:
        raise OverflowError("math range error")
    return y


def ulp_f32(value: float) -> float:
    """The binary32 step at the finite value ``value``."""
    magnitude = abs(value)
    if magnitude < 2.0 ** -126:
        return 2.0 ** -149
    return 2.0 ** (math.frexp(magnitude)[1] - 24)


def exp_error_ulps(x: float) -> float:
    """The error of ``exp_f32(x)`` against ``math.exp(x)``, in binary32 steps
    of the exact value, for a binary32 ``x`` whose exponential is finite in
    binary32; ``math.exp`` is binary64, far more precise than the bound."""
    return abs(exp_f32(x) - math.exp(x)) / ulp_f32(math.exp(x))
