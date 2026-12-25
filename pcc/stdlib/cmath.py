"""This module provides access to mathematical functions for complex
numbers."""
# CPython 3.15.3's Modules/cmathmodule.c in Python. The tables are the C99
# Annex G results for arguments with an infinity or a NaN, by the kinds of the
# real and the imaginary part (_kind).
from math import (asinh as _asinh_real, atan2 as _atan2, copysign as _copysign, cos as _cos_real,
                  cosh as _cosh_real, e, exp as _exp_real, inf, isfinite as _finite, isinf as _infinite,
                  isnan as _not_a_number, ldexp as _ldexp, log as _log_real, log1p as _log1p, nan, pi,
                  sin as _sin_real, sinh as _sinh_real, sqrt as _sqrt_real, tan as _tan_real, tanh as _tanh_real,
                  tau)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

infj = complex(0.0, inf)
nanj = complex(0.0, nan)

_LN2 = 0.6931471805599453094
_LN10 = 2.302585092994045684
_MIN = 2.2250738585072014e-308
_LARGE = 1.7976931348623157e+308 / 4.0
_SQRT_LARGE = _sqrt_real(_LARGE)
_LOG_LARGE = _log_real(_LARGE)
_SQRT_MIN = _sqrt_real(_MIN)
_SCALE_UP = 53
_SCALE_DOWN = -27
_P14 = 0.25 * pi
_P12 = 0.5 * pi
_P34 = 0.75 * pi
_U = -9.5426319407711027e33  # an entry that no argument selects
_ACOS = (
    ((_P34, inf), (pi, inf), (pi, inf), (pi, -inf), (pi, -inf), (_P34, -inf), (nan, inf)),
    ((_P12, inf), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (_P12, -inf), (nan, nan)),
    ((_P12, inf), (_U, _U), (_P12, 0.0), (_P12, -0.0), (_U, _U), (_P12, -inf), (_P12, nan)),
    ((_P12, inf), (_U, _U), (_P12, 0.0), (_P12, -0.0), (_U, _U), (_P12, -inf), (_P12, nan)),
    ((_P12, inf), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (_P12, -inf), (nan, nan)),
    ((_P14, inf), (0.0, inf), (0.0, inf), (0.0, -inf), (0.0, -inf), (_P14, -inf), (nan, inf)),
    ((nan, inf), (nan, nan), (nan, nan), (nan, nan), (nan, nan), (nan, -inf), (nan, nan)),
)
_ACOSH = (
    ((inf, -_P34), (inf, -pi), (inf, -pi), (inf, pi), (inf, pi), (inf, _P34), (inf, nan)),
    ((inf, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P12), (_U, _U), (0.0, -_P12), (0.0, _P12), (_U, _U), (inf, _P12), (nan, _P12)),
    ((inf, -_P12), (_U, _U), (0.0, -_P12), (0.0, _P12), (_U, _U), (inf, _P12), (nan, _P12)),
    ((inf, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P14), (inf, -0.0), (inf, -0.0), (inf, 0.0), (inf, 0.0), (inf, _P14), (inf, nan)),
    ((inf, nan), (nan, nan), (nan, nan), (nan, nan), (nan, nan), (inf, nan), (nan, nan)),
)
_ASINH = (
    ((-inf, -_P14), (-inf, -0.0), (-inf, -0.0), (-inf, 0.0), (-inf, 0.0), (-inf, _P14), (-inf, nan)),
    ((-inf, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (-inf, _P12), (nan, nan)),
    ((-inf, -_P12), (_U, _U), (-0.0, -0.0), (-0.0, 0.0), (_U, _U), (-inf, _P12), (nan, nan)),
    ((inf, -_P12), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P14), (inf, -0.0), (inf, -0.0), (inf, 0.0), (inf, 0.0), (inf, _P14), (inf, nan)),
    ((inf, nan), (nan, nan), (nan, -0.0), (nan, 0.0), (nan, nan), (inf, nan), (nan, nan)),
)
_ATANH = (
    ((-0.0, -_P12), (-0.0, -_P12), (-0.0, -_P12), (-0.0, _P12), (-0.0, _P12), (-0.0, _P12), (-0.0, nan)),
    ((-0.0, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (-0.0, _P12), (nan, nan)),
    ((-0.0, -_P12), (_U, _U), (-0.0, -0.0), (-0.0, 0.0), (_U, _U), (-0.0, _P12), (-0.0, nan)),
    ((0.0, -_P12), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (0.0, _P12), (0.0, nan)),
    ((0.0, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (0.0, _P12), (nan, nan)),
    ((0.0, -_P12), (0.0, -_P12), (0.0, -_P12), (0.0, _P12), (0.0, _P12), (0.0, _P12), (0.0, nan)),
    ((0.0, -_P12), (nan, nan), (nan, nan), (nan, nan), (nan, nan), (0.0, _P12), (nan, nan)),
)
_COSH = (
    ((inf, nan), (_U, _U), (inf, 0.0), (inf, -0.0), (_U, _U), (inf, nan), (inf, nan)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((nan, 0.0), (_U, _U), (1.0, 0.0), (1.0, -0.0), (_U, _U), (nan, 0.0), (nan, 0.0)),
    ((nan, 0.0), (_U, _U), (1.0, -0.0), (1.0, 0.0), (_U, _U), (nan, 0.0), (nan, 0.0)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((inf, nan), (_U, _U), (inf, -0.0), (inf, 0.0), (_U, _U), (inf, nan), (inf, nan)),
    ((nan, nan), (nan, nan), (nan, 0.0), (nan, 0.0), (nan, nan), (nan, nan), (nan, nan)),
)
_EXP = (
    ((0.0, 0.0), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (0.0, 0.0), (0.0, 0.0)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((nan, nan), (_U, _U), (1.0, -0.0), (1.0, 0.0), (_U, _U), (nan, nan), (nan, nan)),
    ((nan, nan), (_U, _U), (1.0, -0.0), (1.0, 0.0), (_U, _U), (nan, nan), (nan, nan)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((inf, nan), (_U, _U), (inf, -0.0), (inf, 0.0), (_U, _U), (inf, nan), (inf, nan)),
    ((nan, nan), (nan, nan), (nan, -0.0), (nan, 0.0), (nan, nan), (nan, nan), (nan, nan)),
)
_LOG = (
    ((inf, -_P34), (inf, -pi), (inf, -pi), (inf, pi), (inf, pi), (inf, _P34), (inf, nan)),
    ((inf, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P12), (_U, _U), (-inf, -pi), (-inf, pi), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P12), (_U, _U), (-inf, -0.0), (-inf, 0.0), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P12), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (inf, _P12), (nan, nan)),
    ((inf, -_P14), (inf, -0.0), (inf, -0.0), (inf, 0.0), (inf, 0.0), (inf, _P14), (inf, nan)),
    ((inf, nan), (nan, nan), (nan, nan), (nan, nan), (nan, nan), (inf, nan), (nan, nan)),
)
_SINH = (
    ((inf, nan), (_U, _U), (-inf, -0.0), (-inf, 0.0), (_U, _U), (inf, nan), (inf, nan)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((0.0, nan), (_U, _U), (-0.0, -0.0), (-0.0, 0.0), (_U, _U), (0.0, nan), (0.0, nan)),
    ((0.0, nan), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (0.0, nan), (0.0, nan)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((inf, nan), (_U, _U), (inf, -0.0), (inf, 0.0), (_U, _U), (inf, nan), (inf, nan)),
    ((nan, nan), (nan, nan), (nan, -0.0), (nan, 0.0), (nan, nan), (nan, nan), (nan, nan)),
)
_SQRT = (
    ((inf, -inf), (0.0, -inf), (0.0, -inf), (0.0, inf), (0.0, inf), (inf, inf), (nan, inf)),
    ((inf, -inf), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (inf, inf), (nan, nan)),
    ((inf, -inf), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (inf, inf), (nan, nan)),
    ((inf, -inf), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (inf, inf), (nan, nan)),
    ((inf, -inf), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (inf, inf), (nan, nan)),
    ((inf, -inf), (inf, -0.0), (inf, -0.0), (inf, 0.0), (inf, 0.0), (inf, inf), (inf, nan)),
    ((inf, -inf), (nan, nan), (nan, nan), (nan, nan), (nan, nan), (inf, inf), (nan, nan)),
)
_TANH = (
    ((-1.0, 0.0), (_U, _U), (-1.0, -0.0), (-1.0, 0.0), (_U, _U), (-1.0, 0.0), (-1.0, 0.0)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((-0.0, nan), (_U, _U), (-0.0, -0.0), (-0.0, 0.0), (_U, _U), (-0.0, nan), (-0.0, nan)),
    ((0.0, nan), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (0.0, nan), (0.0, nan)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((1.0, 0.0), (_U, _U), (1.0, -0.0), (1.0, 0.0), (_U, _U), (1.0, 0.0), (1.0, 0.0)),
    ((nan, nan), (nan, nan), (nan, -0.0), (nan, 0.0), (nan, nan), (nan, nan), (nan, nan)),
)
_RECT = (
    ((inf, nan), (_U, _U), (-inf, 0.0), (-inf, -0.0), (_U, _U), (inf, nan), (inf, nan)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((0.0, 0.0), (_U, _U), (-0.0, 0.0), (-0.0, -0.0), (_U, _U), (0.0, 0.0), (0.0, 0.0)),
    ((0.0, 0.0), (_U, _U), (0.0, -0.0), (0.0, 0.0), (_U, _U), (0.0, 0.0), (0.0, 0.0)),
    ((nan, nan), (_U, _U), (_U, _U), (_U, _U), (_U, _U), (nan, nan), (nan, nan)),
    ((inf, nan), (_U, _U), (inf, -0.0), (inf, 0.0), (_U, _U), (inf, nan), (inf, nan)),
    ((nan, nan), (nan, nan), (nan, 0.0), (nan, 0.0), (nan, nan), (nan, nan), (nan, nan)),
)


def _complex(value):
    if type(value) is complex:
        return value
    kind = type(value)
    if (isinstance(value, (str, bytes, bytearray))
            or not (hasattr(kind, "__complex__") or hasattr(kind, "__float__") or hasattr(kind, "__index__"))):
        raise TypeError(f"must be real number, not {kind.__name__}")
    return complex(value)


def _kind(value):
    if _finite(value):
        if value != 0.0:
            return 4 if value > 0.0 else 1
        return 3 if _copysign(1.0, value) == 1.0 else 2
    if _not_a_number(value):
        return 6
    return 5 if value > 0.0 else 0


def _special(z, table):
    """The table's result, or None for a finite argument."""
    if _finite(z.real) and _finite(z.imag):
        return None
    real, imag = table[_kind(z.real)][_kind(z.imag)]
    return complex(real, imag)


def _hypot(x, y):
    return abs(complex(x, y))


def _domain_error():
    return ValueError("math domain error")


def _checked(real, imag):
    if _infinite(real) or _infinite(imag):
        raise OverflowError("math range error")
    return complex(real, imag)


def acos(z, /):
    """Return the arc cosine of z."""
    z = _complex(z)
    special = _special(z, _ACOS)
    if special is not None:
        return special
    x = z.real
    y = z.imag
    if abs(x) > _LARGE or abs(y) > _LARGE:
        return complex(_atan2(abs(y), x), -_copysign(_log_real(_hypot(x / 2.0, y / 2.0)) + _LN2 * 2.0, y))
    s1 = sqrt(complex(1.0 - x, -y))
    s2 = sqrt(complex(1.0 + x, y))
    return complex(2.0 * _atan2(s1.real, s2.real), _asinh_real(s2.real * s1.imag - s2.imag * s1.real))


def acosh(z, /):
    """Return the inverse hyperbolic cosine of z."""
    z = _complex(z)
    special = _special(z, _ACOSH)
    if special is not None:
        return special
    x = z.real
    y = z.imag
    if abs(x) > _LARGE or abs(y) > _LARGE:
        return complex(_log_real(_hypot(x / 2.0, y / 2.0)) + _LN2 * 2.0, _atan2(y, x))
    s1 = sqrt(complex(x - 1.0, y))
    s2 = sqrt(complex(x + 1.0, y))
    return complex(_asinh_real(s1.real * s2.real + s1.imag * s2.imag), 2.0 * _atan2(s1.imag, s2.real))


def asin(z, /):
    """Return the arc sine of z."""
    z = _complex(z)
    s = asinh(complex(-z.imag, z.real))
    return complex(s.imag, -s.real)


def asinh(z, /):
    """Return the inverse hyperbolic sine of z."""
    z = _complex(z)
    special = _special(z, _ASINH)
    if special is not None:
        return special
    x = z.real
    y = z.imag
    if abs(x) > _LARGE or abs(y) > _LARGE:
        size = _log_real(_hypot(x / 2.0, y / 2.0)) + _LN2 * 2.0
        if y >= 0.0:
            real = _copysign(size, x)
        else:
            real = -_copysign(size, -x)
        return complex(real, _atan2(y, abs(x)))
    s1 = sqrt(complex(1.0 + y, -x))
    s2 = sqrt(complex(1.0 - y, x))
    return complex(_asinh_real(s1.real * s2.imag - s2.real * s1.imag),
                   _atan2(y, s1.real * s2.real - s1.imag * s2.imag))


def atan(z, /):
    """Return the arc tangent of z."""
    z = _complex(z)
    s = atanh(complex(-z.imag, z.real))
    return complex(s.imag, -s.real)


def atanh(z, /):
    """Return the inverse hyperbolic tangent of z."""
    z = _complex(z)
    special = _special(z, _ATANH)
    if special is not None:
        return special
    x = z.real
    y = z.imag
    if x < 0.0:
        return -atanh(-z)
    ay = abs(y)
    if x > _SQRT_LARGE or ay > _SQRT_LARGE:
        # atanh(z) is about 1/z +- i*pi/2 for a large abs(z).
        h = _hypot(x / 2.0, y / 2.0)
        return complex(x / 4.0 / h / h, _copysign(pi / 2.0, y))
    if x == 1.0 and ay < _SQRT_MIN:
        if ay == 0.0:
            raise _domain_error()
        return complex(-_log_real(_sqrt_real(ay) / _sqrt_real(_hypot(ay, 2.0))), _copysign(_atan2(2.0, -ay) / 2, y))
    return complex(_log1p(4.0 * x / ((1 - x) * (1 - x) + ay * ay)) / 4.0,
                   -_atan2(-2.0 * y, (1 - x) * (1 + x) - ay * ay) / 2.0)


def cos(z, /):
    """Return the cosine of z."""
    z = _complex(z)
    return cosh(complex(-z.imag, z.real))


def cosh(z, /):
    """Return the hyperbolic cosine of z."""
    z = _complex(z)
    x = z.real
    y = z.imag
    if not _finite(x) or not _finite(y):
        if _infinite(y) and not _not_a_number(x):
            raise _domain_error()
        if _infinite(x) and _finite(y) and y != 0.0:
            real = _copysign(inf, _cos_real(y))
            imag = _copysign(inf, _sin_real(y))
            return complex(real, imag if x > 0 else -imag)
        return _special(z, _COSH)
    if abs(x) > _LOG_LARGE:
        # cosh(x) overflows where cosh(z) may not.
        less = x - _copysign(1.0, x)
        try:
            return _checked(_cos_real(y) * _cosh_real(less) * e, _sin_real(y) * _sinh_real(less) * e)
        except OverflowError:
            raise OverflowError("math range error") from None
    return _checked(_cos_real(y) * _cosh_real(x), _sin_real(y) * _sinh_real(x))


def exp(z, /):
    """Return the exponential value e**z."""
    z = _complex(z)
    x = z.real
    y = z.imag
    if not _finite(x) or not _finite(y):
        if _infinite(y) and (_finite(x) or x == inf):
            raise _domain_error()
        if _infinite(x) and _finite(y) and y != 0.0:
            size = inf if x > 0 else 0.0
            return complex(_copysign(size, _cos_real(y)), _copysign(size, _sin_real(y)))
        return _special(z, _EXP)
    if x > _LOG_LARGE:
        try:
            size = _exp_real(x - 1.0)
        except OverflowError:
            raise OverflowError("math range error") from None
        return _checked(size * _cos_real(y) * e, size * _sin_real(y) * e)
    size = _exp_real(x)
    return _checked(size * _cos_real(y), size * _sin_real(y))


def _log(z):
    special = _special(z, _LOG)
    if special is not None:
        return special
    ax = abs(z.real)
    ay = abs(z.imag)
    if ax > _LARGE or ay > _LARGE:
        real = _log_real(_hypot(ax / 2.0, ay / 2.0)) + _LN2
    elif ax < _MIN and ay < _MIN:
        if ax == 0.0 and ay == 0.0:
            raise _domain_error()
        # hypot(ax, ay) would be subnormal.
        real = _log_real(_hypot(_ldexp(ax, 53), _ldexp(ay, 53))) - 53 * _LN2
    else:
        size = _hypot(ax, ay)
        if 0.71 <= size and size <= 1.73:
            larger = ax if ax > ay else ay
            smaller = ay if ax > ay else ax
            real = _log1p((larger - 1) * (larger + 1) + smaller * smaller) / 2.0
        else:
            real = _log_real(size)
    return complex(real, _atan2(z.imag, z.real))


_NO_BASE = object()


def log(z, base=_NO_BASE, /):
    """log(z[, base]) -> the logarithm of z to the given base.

If the base is not specified, returns the natural logarithm (base e) of z."""
    z = _complex(z)
    if base is _NO_BASE:
        return _log(z)
    if z == 0:
        # The logarithm of the base clears the error of this one.
        result = complex(-inf, _atan2(z.imag, z.real))
    else:
        result = _log(z)
    divisor = _log(_complex(base))
    if divisor == 0:
        raise _domain_error()
    return result / divisor


def log10(z, /):
    """Return the base-10 logarithm of z."""
    result = _log(_complex(z))
    return complex(result.real / _LN10, result.imag / _LN10)


def sin(z, /):
    """Return the sine of z."""
    z = _complex(z)
    s = sinh(complex(-z.imag, z.real))
    return complex(s.imag, -s.real)


def sinh(z, /):
    """Return the hyperbolic sine of z."""
    z = _complex(z)
    x = z.real
    y = z.imag
    if not _finite(x) or not _finite(y):
        if _infinite(y) and not _not_a_number(x):
            raise _domain_error()
        if _infinite(x) and _finite(y) and y != 0.0:
            real = _copysign(inf, _cos_real(y))
            return complex(real if x > 0 else -real, _copysign(inf, _sin_real(y)))
        return _special(z, _SINH)
    if abs(x) > _LOG_LARGE:
        less = x - _copysign(1.0, x)
        try:
            return _checked(_cos_real(y) * _sinh_real(less) * e, _sin_real(y) * _cosh_real(less) * e)
        except OverflowError:
            raise OverflowError("math range error") from None
    return _checked(_cos_real(y) * _sinh_real(x), _sin_real(y) * _cosh_real(x))


def sqrt(z, /):
    """Return the square root of z."""
    z = _complex(z)
    special = _special(z, _SQRT)
    if special is not None:
        return special
    x = z.real
    y = z.imag
    if x == 0.0 and y == 0.0:
        return complex(0.0, y)
    ax = abs(x)
    ay = abs(y)
    if ax < _MIN and ay < _MIN:
        # hypot(ax, ay) would be subnormal.
        ax = _ldexp(ax, _SCALE_UP)
        s = _ldexp(_sqrt_real(ax + _hypot(ax, _ldexp(ay, _SCALE_UP))), _SCALE_DOWN)
    else:
        ax /= 8.0
        s = 2.0 * _sqrt_real(ax + _hypot(ax, ay / 8.0))
    d = ay / (2.0 * s)
    if x >= 0.0:
        return complex(s, _copysign(d, y))
    return complex(d, _copysign(s, y))


def tan(z, /):
    """Return the tangent of z."""
    z = _complex(z)
    s = tanh(complex(-z.imag, z.real))
    return complex(s.imag, -s.real)


def tanh(z, /):
    """Return the hyperbolic tangent of z."""
    z = _complex(z)
    x = z.real
    y = z.imag
    if not _finite(x) or not _finite(y):
        if _infinite(y) and _finite(x):
            raise _domain_error()
        if _infinite(x) and _finite(y) and y != 0.0:
            return complex(1.0 if x > 0 else -1.0, _copysign(0.0, 2.0 * _sin_real(y) * _cos_real(y)))
        return _special(z, _TANH)
    if abs(x) > _LOG_LARGE:
        return complex(_copysign(1.0, x), 4.0 * _sin_real(y) * _cos_real(y) * _exp_real(-2.0 * abs(x)))
    tx = _tanh_real(x)
    ty = _tan_real(y)
    cx = 1.0 / _cosh_real(x)
    product = tx * ty
    denominator = 1.0 + product * product
    return complex(tx * (1.0 + ty * ty) / denominator, ((ty / denominator) * cx) * cx)


def phase(z, /):
    """Return argument, also known as the phase angle, of a complex."""
    z = _complex(z)
    return _atan2(z.imag, z.real)


def polar(z, /):
    """Convert a complex from rectangular coordinates to polar coordinates.

r is the distance from 0 and phi the phase angle."""
    z = _complex(z)
    try:
        return abs(z), _atan2(z.imag, z.real)
    except OverflowError:
        raise OverflowError("math range error") from None


def _real(value):
    kind = type(value)
    if kind is float:
        return value
    if (isinstance(value, (str, bytes, bytearray))
            or not (hasattr(kind, "__float__") or hasattr(kind, "__index__"))):
        raise TypeError(f"must be real number, not {kind.__name__}")
    return float(value)


def rect(r, phi, /):
    """Convert from polar coordinates to rectangular coordinates."""
    r = _real(r)
    phi = _real(phi)
    if not _finite(r) or not _finite(phi):
        if r != 0.0 and not _not_a_number(r) and _infinite(phi):
            raise _domain_error()
        if _infinite(r) and _finite(phi) and phi != 0.0:
            real = _copysign(inf, _cos_real(phi))
            imag = _copysign(inf, _sin_real(phi))
            return complex(real, imag) if r > 0 else complex(-real, -imag)
        real, imag = _RECT[_kind(r)][_kind(phi)]
        return complex(real, imag)
    if phi == 0.0:
        return complex(r, r * phi)
    return complex(r * _cos_real(phi), r * _sin_real(phi))


def isfinite(z, /):
    """Return True if both the real and imaginary parts of z are finite, else False."""
    z = _complex(z)
    return _finite(z.real) and _finite(z.imag)


def isnan(z, /):
    """Checks if the real or imaginary part of z not a number (NaN)."""
    z = _complex(z)
    return _not_a_number(z.real) or _not_a_number(z.imag)


def isinf(z, /):
    """Checks if the real or imaginary part of z is infinite."""
    z = _complex(z)
    return _infinite(z.real) or _infinite(z.imag)


def _size(z):
    try:
        return abs(z)
    except OverflowError:
        return inf


def isclose(a, b, *, rel_tol=1e-09, abs_tol=0.0):
    """Determine whether two complex numbers are close in value.

  rel_tol
    maximum difference for being considered "close", relative to the
    magnitude of the input values
  abs_tol
    maximum difference for being considered "close", regardless of the
    magnitude of the input values

Return True if a is close in value to b, and False otherwise.

For the values to be considered close, the difference between them must be
smaller than at least one of the tolerances.

-inf, inf and NaN behave similarly to the IEEE 754 Standard. That is, NaN is
not close to anything, even itself. inf and -inf are only close to themselves."""
    a = _complex(a)
    b = _complex(b)
    rel_tol = _real(rel_tol)
    abs_tol = _real(abs_tol)
    if rel_tol < 0.0 or abs_tol < 0.0:
        raise ValueError("tolerances must be non-negative")
    if a.real == b.real and a.imag == b.imag:
        return True
    if _infinite(a.real) or _infinite(a.imag) or _infinite(b.real) or _infinite(b.imag):
        return False
    difference = _size(a - b)
    return difference <= rel_tol * _size(b) or difference <= rel_tol * _size(a) or difference <= abs_tol
