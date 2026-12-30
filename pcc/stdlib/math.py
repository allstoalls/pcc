"""pcc.stdlib.math — owned replacement for ``math``.

Every function converts its real arguments as CPython's ``PyFloat_AsDouble``
does (``_real``): a float (a float subclass by its value), an int or bool,
otherwise ``__float__``, otherwise ``__index__``, else TypeError "must be
real number, not T"; integer arguments go through ``__index__``
(``py_obj_index``). Domain errors raise ValueError and overflow raises
OverflowError, with CPython's messages. Transcendentals call the runtime's
owned binary64 routines declared through :mod:`pcc.extern`; gamma,
lgamma, remainder, fsum, hypot, dist and sumprod follow CPython's
own algorithms (Modules/mathmodule.c) in Python.
"""

from __future__ import annotations

from pcc.extern import extern, c_double, c_int, c_int64, c_obj, c_ptr, c_str
from pcc.unsafe import f64_bits, load_i32, stack_alloc

# CPython has these functions in C.
__pcc_builtin_functions__ = True

# Owned binary64 routines (pcc/runtime/py/freestanding_libc_numeric.py).
sqrt_c: "extern" = extern("sqrt", (c_double,), c_double)
pow_c: "extern" = extern("pow", (c_double, c_double), c_double)
exp_c: "extern" = extern("exp", (c_double,), c_double)
exp2_c: "extern" = extern("exp2", (c_double,), c_double)
expm1_c: "extern" = extern("expm1", (c_double,), c_double)
log_c: "extern" = extern("log", (c_double,), c_double)
log2_c: "extern" = extern("log2", (c_double,), c_double)
log10_c: "extern" = extern("log10", (c_double,), c_double)
log1p_c: "extern" = extern("log1p", (c_double,), c_double)
sin_c: "extern" = extern("sin", (c_double,), c_double)
cos_c: "extern" = extern("cos", (c_double,), c_double)
tan_c: "extern" = extern("tan", (c_double,), c_double)
asin_c: "extern" = extern("asin", (c_double,), c_double)
acos_c: "extern" = extern("acos", (c_double,), c_double)
atan_c: "extern" = extern("atan", (c_double,), c_double)
atan2_c: "extern" = extern("atan2", (c_double, c_double), c_double)
sinh_c: "extern" = extern("sinh", (c_double,), c_double)
cosh_c: "extern" = extern("cosh", (c_double,), c_double)
tanh_c: "extern" = extern("tanh", (c_double,), c_double)
asinh_c: "extern" = extern("asinh", (c_double,), c_double)
acosh_c: "extern" = extern("acosh", (c_double,), c_double)
atanh_c: "extern" = extern("atanh", (c_double,), c_double)
cbrt_c: "extern" = extern("cbrt", (c_double,), c_double)
erf_c: "extern" = extern("erf", (c_double,), c_double)
erfc_c: "extern" = extern("erfc", (c_double,), c_double)
floor_c: "extern" = extern("floor", (c_double,), c_double)
ceil_c: "extern" = extern("ceil", (c_double,), c_double)
fabs_c: "extern" = extern("fabs", (c_double,), c_double)
fmod_c: "extern" = extern("fmod", (c_double, c_double), c_double)
copysign_c: "extern" = extern("copysign", (c_double, c_double), c_double)
nextafter_c: "extern" = extern("nextafter", (c_double, c_double), c_double)
ldexp_c: "extern" = extern("ldexp", (c_double, c_int), c_double)
frexp_c: "extern" = extern("frexp", (c_double, c_ptr), c_double)
float_from_bits_c: "extern" = extern("pcc_numeric_float_from_bits", (c_int64,), c_double)
index_c: "extern" = extern("py_obj_index", (c_ptr,), c_obj)
_real_c: "extern" = extern("py_real_number", (c_ptr,), c_obj)
_fsum_tuple: "extern" = extern("py_math_fsum_tuple", (c_obj,), c_obj)
_sumprod_tuple: "extern" = extern("py_math_sumprod_tuple", (c_obj, c_obj), c_obj)
# Raises TypeError with the type's full name, as CPython writes it.
_type_error_c: "extern" = extern("py_raise_type_named_error", (c_str, c_obj, c_str), c_obj)


# Constants (IEEE 754 double). The values are the same libm constants
# math.pi / math.e produce; keeping them inline means the module needs
# no runtime init.
pi: float = 3.141592653589793
e: float = 2.718281828459045
tau: float = 6.283185307179586
inf: float = float("inf")
nan: float = float("nan")

# Function bodies spell infinity as the literal 1e309 (the same IEEE-754
# value as ``inf``): the low-IR scalar path does not yet admit module-global
# loads.


def _real(x) -> float:
    """PyFloat_AsDouble: the value of a real number, by CPython's protocol."""
    kind = type(x)
    if kind is float:
        return x
    if kind is int or kind is bool:
        return float(x)
    return float(_real_c(x))


def _index(x):
    """PyNumber_Index: an exact int through the integer-index protocol."""
    if type(x) is int:
        return x
    return index_c(x)


def _finite(value: float) -> bool:
    return value - value == 0.0


def _domain(message, value: float):
    if message:
        raise ValueError(message + repr(value))
    raise ValueError("math domain error")


def _checked(x: float, r: float, can_overflow: bool, message) -> float:
    """math_1's checks: a NaN from a non-NaN is a domain error; an infinity
    from a finite argument is an overflow or (a singularity) a domain error."""
    if r != r and x == x:
        _domain(message, x)
    if (r == 1e309 or r == -1e309) and _finite(x):
        if can_overflow:
            raise OverflowError("math range error")
        _domain(message, x)
    return r


def _checked2(x: float, y: float, r: float) -> float:
    """math_2's checks for a two-argument function."""
    if r != r:
        if x == x and y == y:
            raise ValueError("math domain error")
    elif (r == 1e309 or r == -1e309) and _finite(x) and _finite(y):
        raise OverflowError("math range error")
    return r


def sqrt(x, /) -> float:
    v = _real(x)
    return _checked(v, float(sqrt_c(v)), False, "expected a nonnegative input, got ")


def exp(x, /) -> float:
    v = _real(x)
    return _checked(v, float(exp_c(v)), True, "")


def exp2(x, /) -> float:
    v = _real(x)
    return _checked(v, float(exp2_c(v)), True, "")


def expm1(x, /) -> float:
    v = _real(x)
    return _checked(v, float(expm1_c(v)), True, "")


def _log_of(value: float, which: int) -> float:
    if which == 0:
        return float(log_c(value))
    if which == 1:
        return float(log2_c(value))
    return float(log10_c(value))


def _long_frexp(n):
    """_PyLong_Frexp for an int too large for a double: (m, e) with n ~= m * 2**e,
    m in [0.5, 1) rounded half-even to 53 bits."""
    exponent = n.bit_length()
    shift = exponent - 55
    top = n >> shift
    if n & ((1 << shift) - 1):
        top = top | 1
    mantissa = float(top) / 36028797018963968.0
    if mantissa == 1.0:
        mantissa = 0.5
        exponent = exponent + 1
    return mantissa, exponent


def _loghelper(x, which: int) -> float:
    """loghelper: an int of any size by its exact value, else math_1."""
    if isinstance(x, int):
        n = _index(x)
        if n <= 0:
            raise ValueError("expected a positive input")
        try:
            value = float(n)
        except OverflowError:
            mantissa, exponent = _long_frexp(n)
            return _log_of(mantissa, which) + _log_of(2.0, which) * float(exponent)
        return _log_of(value, which)
    v = _real(x)
    return _checked(v, _log_of(v, which), False, "expected a positive input, got ")


def log(x, *base) -> float:
    if len(base) > 1:
        raise TypeError("log expected at most 2 arguments, got " + str(len(base) + 1))
    numerator = _loghelper(x, 0)
    if not base:
        return numerator
    denominator = _loghelper(base[0], 0)
    if denominator == 0.0:
        raise ZeroDivisionError("division by zero")
    return numerator / denominator


def log2(x, /) -> float:
    return _loghelper(x, 1)


def log10(x, /) -> float:
    return _loghelper(x, 2)


def log1p(x, /) -> float:
    v = _real(x)
    r = v if v == 0.0 else float(log1p_c(v))
    return _checked(v, r, False, "expected argument value > -1, got ")


def sin(x, /) -> float:
    v = _real(x)
    return _checked(v, float(sin_c(v)), False, "expected a finite input, got ")


def cos(x, /) -> float:
    v = _real(x)
    return _checked(v, float(cos_c(v)), False, "expected a finite input, got ")


def tan(x, /) -> float:
    v = _real(x)
    return _checked(v, float(tan_c(v)), False, "expected a finite input, got ")


def asin(x, /) -> float:
    v = _real(x)
    return _checked(v, float(asin_c(v)), False, "expected a number in range from -1 up to 1, got ")


def acos(x, /) -> float:
    v = _real(x)
    return _checked(v, float(acos_c(v)), False, "expected a number in range from -1 up to 1, got ")


def atan(x, /) -> float:
    v = _real(x)
    return _checked(v, float(atan_c(v)), False, "")


def _atan2(y: float, x: float) -> float:
    """m_atan2: C99's special values, independent of the platform."""
    if x != x or y != y:
        return x + y
    if y == 1e309 or y == -1e309:
        if x == 1e309 or x == -1e309:
            if _sign(x) > 0.0:
                return float(copysign_c(0.7853981633974483, y))
            return float(copysign_c(2.356194490192345, y))
        return float(copysign_c(1.5707963267948966, y))
    if x == 1e309 or x == -1e309 or y == 0.0:
        if _sign(x) > 0.0:
            return float(copysign_c(0.0, y))
        return float(copysign_c(3.141592653589793, y))
    return float(atan2_c(y, x))


def atan2(y, x, /) -> float:
    a = _real(y)
    b = _real(x)
    return _checked2(a, b, _atan2(a, b))


def sinh(x, /) -> float:
    v = _real(x)
    return _checked(v, float(sinh_c(v)), True, "")


def cosh(x, /) -> float:
    v = _real(x)
    return _checked(v, float(cosh_c(v)), True, "")


def tanh(x, /) -> float:
    v = _real(x)
    return _checked(v, float(tanh_c(v)), False, "")


def asinh(x, /) -> float:
    v = _real(x)
    return _checked(v, float(asinh_c(v)), False, "")


def acosh(x, /) -> float:
    v = _real(x)
    return _checked(v, float(acosh_c(v)), False, "expected argument value not less than 1, got ")


def atanh(x, /) -> float:
    v = _real(x)
    return _checked(v, float(atanh_c(v)), False, "expected a number between -1 and 1, got ")


def cbrt(x, /) -> float:
    v = _real(x)
    return _checked(v, float(cbrt_c(v)), False, "")


def fabs(x, /) -> float:
    return float(fabs_c(_real(x)))


def degrees(x, /) -> float:
    return _real(x) * 57.29577951308232


def radians(x, /) -> float:
    return _real(x) * 0.017453292519943295


def isnan(x, /) -> bool:
    v = _real(x)
    return v != v


def isinf(x, /) -> bool:
    v = _real(x)
    return v == 1e309 or v == -1e309


def isfinite(x, /) -> bool:
    return _finite(_real(x))


def floor(x, /):
    if type(x) is float:
        return int(float(floor_c(x)))
    kind = type(x)
    if hasattr(kind, "__floor__"):
        return kind.__floor__(x)
    return int(float(floor_c(_real(x))))


def ceil(x, /):
    if type(x) is float:
        return int(float(ceil_c(x)))
    kind = type(x)
    if hasattr(kind, "__ceil__"):
        return kind.__ceil__(x)
    return int(float(ceil_c(_real(x))))


def trunc(x, /):
    if type(x) is float:
        return int(x)
    kind = type(x)
    if hasattr(kind, "__trunc__"):
        return kind.__trunc__(x)
    return _type_error_c("type ", x, " doesn't define __trunc__ method")


def modf(x, /) -> tuple[float, float]:
    """Return signed fractional and integral parts of a real number."""
    value = _real(x)
    if value != value:
        return value, value
    if value == 1e309:
        return 0.0, value
    if value == -1e309:
        return -0.0, value
    # Every binary64 of magnitude 2**52 or more is an integer.
    integral = value
    if -4503599627370496.0 < value < 4503599627370496.0:
        integral = float(int(value))
    fractional = value - integral
    if integral == 0.0:
        integral = value * 0.0
    if fractional == 0.0:
        fractional = value * 0.0
    return fractional, integral


def frexp(x, /) -> tuple[float, int]:
    value = _real(x)
    if value != value or value == 1e309 or value == -1e309 or value == 0.0:
        return value, 0
    exponent = stack_alloc(4)
    mantissa = float(frexp_c(value, exponent))
    return mantissa, load_i32(exponent, 0)


def ldexp(x, i, /) -> float:
    value = _real(x)
    if not isinstance(i, int):
        raise TypeError("Expected an int as second argument to ldexp.")
    if value == 0.0 or not _finite(value):
        return value
    # Beyond +-2200 every finite nonzero binary64 overflows or underflows.
    exponent = int(i)
    if exponent > 2200:
        exponent = 2200
    elif exponent < -2200:
        exponent = -2200
    r = float(ldexp_c(value, exponent))
    if r == 1e309 or r == -1e309:
        raise OverflowError("math range error")
    return r


def _sign(value: float) -> float:
    """1.0 or -1.0 by the sign bit of ``value``, zeros and NaNs included."""
    if value > 0.0:
        return 1.0
    if value < 0.0:
        return -1.0
    if value == 0.0:
        # repr shows a zero's sign; host CPython can run this path too.
        return -1.0 if repr(value)[0] == "-" else 1.0
    return float(copysign_c(1.0, value))


def copysign(x, y, /) -> float:
    # Negation flips the sign bit of every value, NaN included.
    magnitude = _real(x)
    if _sign(magnitude) < 0.0:
        magnitude = -magnitude
    if _sign(_real(y)) < 0.0:
        return -magnitude
    return magnitude


def fmod(x, y, /) -> float:
    a = _real(x)
    b = _real(y)
    if (b == 1e309 or b == -1e309) and _finite(a):
        return a
    r = float(fmod_c(a, b))
    if r != r and a == a and b == b:
        raise ValueError("math domain error")
    return r


def _remainder(x: float, y: float) -> float:
    """m_remainder: IEEE 754 remainder, exact."""
    if _finite(x) and _finite(y):
        if y == 0.0:
            return 1e309 - 1e309
        absx = float(fabs_c(x))
        absy = float(fabs_c(y))
        m = float(fmod_c(absx, absy))
        c = absy - m
        r = 0.0
        if m < c:
            r = m
        elif m > c:
            r = -c
        else:
            r = m - 2.0 * float(fmod_c(0.5 * (absx - m), absy))
        return _sign(x) * r
    if x != x:
        return x
    if y != y:
        return y
    if x == 1e309 or x == -1e309:
        return 1e309 - 1e309
    return x


def remainder(x, y, /) -> float:
    a = _real(x)
    b = _real(y)
    return _checked2(a, b, _remainder(a, b))


def pow(x, y, /) -> float:
    a = _real(x)
    b = _real(y)
    r = 0.0
    if not _finite(a) or not _finite(b):
        if a != a:
            r = 1.0 if b == 0.0 else a
        elif b != b:
            r = 1.0 if a == 1.0 else b
        elif a == 1e309 or a == -1e309:
            odd = _finite(b) and float(fmod_c(float(fabs_c(b)), 2.0)) == 1.0
            if b > 0.0:
                r = a if odd else float(fabs_c(a))
            elif b == 0.0:
                r = 1.0
            else:
                r = float(copysign_c(0.0, a)) if odd else 0.0
        else:
            magnitude = float(fabs_c(a))
            if magnitude == 1.0:
                r = 1.0
            elif b > 0.0 and magnitude > 1.0:
                r = b
            elif b < 0.0 and magnitude < 1.0:
                r = -b
            else:
                r = 0.0
        return r
    r = float(pow_c(a, b))
    if r != r:
        raise ValueError("math domain error")
    if r == 1e309 or r == -1e309:
        if a == 0.0:
            raise ValueError("math domain error")
        raise OverflowError("math range error")
    return r


def nextafter(x, y, /, *, steps=None) -> float:
    a = _real(x)
    b = _real(y)
    if steps is None:
        return float(nextafter_c(a, b))
    count = _index(steps)
    if count < 0:
        raise ValueError("steps must be a non-negative integer")
    if count > 18446744073709551615:
        count = 18446744073709551615
    if count == 0 or a != a:
        return a
    if b != b:
        return b
    bits_a: int = f64_bits(a)
    bits_b: int = f64_bits(b)
    if bits_a == bits_b:
        return a
    negative_a = bits_a < 0
    negative_b = bits_b < 0
    ax = bits_a & 9223372036854775807
    ay = bits_b & 9223372036854775807
    if negative_a != negative_b:
        # ax + ay can exceed the i64 lane; compare against count - ay.
        if ax <= count - ay:
            return b
        if ax < count:
            return _from_magnitude(count - ax, negative_b)
        return _from_magnitude(ax - count, negative_a)
    if ax > ay:
        if ax - ay >= count:
            return _from_magnitude(ax - count, negative_a)
        return b
    if ay - ax >= count:
        return _from_magnitude(ax + count, negative_a)
    return b


def _from_magnitude(magnitude, negative: bool) -> float:
    bits = magnitude
    if negative:
        bits = magnitude + (-9223372036854775807 - 1)
    return float(float_from_bits_c(bits))


def ulp(x, /) -> float:
    value = _real(x)
    if value != value:
        return value
    value = float(fabs_c(value))
    if value == 1e309:
        return value
    up = float(nextafter_c(value, 1e309))
    if up == 1e309:
        return value - float(nextafter_c(value, -1e309))
    return up - value


def isclose(a, b, *, rel_tol=1e-09, abs_tol=0.0) -> bool:
    x = _real(a)
    y = _real(b)
    rt = _real(rel_tol)
    at = _real(abs_tol)
    if rt < 0.0 or at < 0.0:
        raise ValueError("tolerances must be non-negative")
    if x == y:
        return True
    if x == 1e309 or x == -1e309 or y == 1e309 or y == -1e309:
        return False
    diff = float(fabs_c(y - x))
    return (diff <= float(fabs_c(rt * y)) or diff <= float(fabs_c(rt * x))
            or diff <= at)


# Error-free transformations (mathmodule.c, after Ogita, Rump and Oishi,
# "Accurate Sum and Dot Product"). The exact product splits each factor
# with Veltkamp's constant 2**27 + 1 (Dekker), as CPython does where fma
# is unreliable.

def _dl_split(x: float) -> tuple[float, float]:
    t = x * 134217729.0
    hi = t - (t - x)
    return hi, x - hi


def _dl_mul(x: float, y: float) -> tuple[float, float]:
    xh, xl = _dl_split(x)
    yh, yl = _dl_split(y)
    p = xh * yh
    q = xh * yl + xl * yh
    z = p + q
    return z, p - z + q + xl * yl


def _dl_sum(a: float, b: float) -> tuple[float, float]:
    x = a + b
    z = x - a
    return x, (a - (x - z)) + (b - z)


def _frexp_exponent(value: float) -> int:
    """frexp's binary exponent of a finite positive value, from its bits."""
    bits: int = f64_bits(value)
    field = (bits >> 52) & 2047
    if field != 0:
        return field - 1022
    return (bits & 4503599627370495).bit_length() - 1074


def _vector_norm(values, n: int, largest: float, found_nan: bool) -> float:
    """vector_norm: the correctly rounded Euclidean norm of nonnegative values."""
    if largest == 1e309:
        return largest
    if found_nan:
        return 1e309 - 1e309
    if largest == 0.0 or n <= 1:
        return largest
    max_e = _frexp_exponent(largest)
    if max_e < -1023:
        # ldexp(1.0, -max_e) would overflow: rescale subnormals to normals.
        scaled = [v / 2.2250738585072014e-308 for v in values]
        return 2.2250738585072014e-308 * _vector_norm(scaled, n, largest / 2.2250738585072014e-308, False)
    scale = float(ldexp_c(1.0, -max_e))
    csum = 1.0
    frac1 = 0.0
    frac2 = 0.0
    for value in values:
        # hypot and dist already converted every coordinate, including
        # subclasses. Restore the scalar type lost in the list iteration.
        x: float = float(value) * scale
        # Both factors have the same split. Keep the product components
        # local instead of boxing three pairs and unpacking them again.
        t = x * 134217729.0
        xh = t - (t - x)
        xl = x - xh
        p = xh * xh
        q = xh * xl + xl * xh
        hi = p + q
        lo = p - hi + q + xl * xl
        total = csum + hi
        frac2 = frac2 + ((csum - total) + hi)
        csum = total
        frac1 = frac1 + lo
    h = float(sqrt_c(csum - 1.0 + (frac1 + frac2)))
    t = h * 134217729.0
    hh = t - (t - h)
    hl = h - hh
    p = -hh * hh
    q = -hh * hl + -hl * hh
    hi = p + q
    lo = p - hi + q + -hl * hl
    total = csum + hi
    frac2 = frac2 + ((csum - total) + hi)
    csum = total
    frac1 = frac1 + lo
    x = csum - 1.0 + (frac1 + frac2)
    h = h + x / (2.0 * h)
    return h / scale


def _as_double(item) -> float:
    """ASSIGN_DOUBLE: an exact float or int directly, else PyFloat_AsDouble."""
    if type(item) is float:
        return item
    if type(item) is int:
        return float(item)
    return _real(item)


def hypot(*coordinates) -> float:
    values = []
    largest = 0.0
    found_nan = False
    for item in coordinates:
        x = float(fabs_c(_as_double(item)))
        values.append(x)
        if x != x:
            found_nan = True
        if x > largest:
            largest = x
    return _vector_norm(values, len(values), largest, found_nan)


def dist(p, q, /) -> float:
    left = p if type(p) is tuple else tuple(p)
    right = q if type(q) is tuple else tuple(q)
    if len(left) != len(right):
        raise ValueError("both points must have the same number of dimensions")
    values = []
    largest = 0.0
    found_nan = False
    i = 0
    while i < len(left):
        px = _as_double(left[i])
        qx = _as_double(right[i])
        x = float(fabs_c(px - qx))
        values.append(x)
        if x != x:
            found_nan = True
        if x > largest:
            largest = x
        i += 1
    return _vector_norm(values, len(values), largest, found_nan)


def fsum(seq, /) -> float:
    """Shewchuk's exactly rounded sum (msum), as CPython's math.fsum."""
    fast = _fsum_tuple(seq)
    if fast is not None:
        return fast
    partials = []
    special_sum = 0.0
    inf_sum = 0.0
    for item in seq:
        x = _as_double(item)
        xsave = x
        kept = []
        for y in partials:
            if float(fabs_c(x)) < float(fabs_c(y)):
                x, y = y, x
            hi = x + y
            yr = hi - x
            lo = y - yr
            if lo != 0.0:
                kept.append(lo)
            x = hi
        partials = kept
        if x != 0.0:
            if not _finite(x):
                # Either intermediate overflow or a NaN/inf summand.
                if _finite(xsave):
                    raise OverflowError("intermediate overflow in fsum")
                if xsave == 1e309 or xsave == -1e309:
                    inf_sum = inf_sum + xsave
                special_sum = special_sum + xsave
                partials = []
            else:
                partials.append(x)
    if special_sum != 0.0:
        if inf_sum != inf_sum:
            raise ValueError("-inf + inf in fsum")
        return special_sum
    hi = 0.0
    n = len(partials)
    if n > 0:
        n -= 1
        hi = partials[n]
        lo = 0.0
        while n > 0:
            x = hi
            n -= 1
            y = partials[n]
            hi = x + y
            yr = hi - x
            lo = y - yr
            if lo != 0.0:
                break
        # Half-even rounding across partials: sum([1e-16, 1, 1e16]) rounds
        # its last digit up to two, as the 1e-16 makes the 1 nearer two.
        if n > 0 and ((lo < 0.0 and partials[n - 1] < 0.0) or (lo > 0.0 and partials[n - 1] > 0.0)):
            y = lo * 2.0
            x = hi + y
            yr = x - hi
            if y == yr:
                hi = x
    return hi


def fma(x, y, z, /) -> float:
    """Fused multiply-add operation.

    Compute (x * y) + z with a single round."""
    a = _real(x)
    b = _real(y)
    c = _real(z)
    if not (_finite(a) and _finite(b) and _finite(c)):
        if _finite(a) and _finite(b):
            return c  # a product that overflows a float is finite here
        r = a * b + c
        if r != r and a == a and b == b and c == c:
            raise ValueError("invalid operation in fma")
        return r
    if a == 0.0 or b == 0.0:
        return a * b + c
    a_top, a_bottom = a.as_integer_ratio()
    b_top, b_bottom = b.as_integer_ratio()
    c_top, c_bottom = c.as_integer_ratio()
    bottom = a_bottom * b_bottom
    top = a_top * b_top * c_bottom + c_top * bottom
    if top == 0:
        # An exact cancellation, or two exact zeros of the same sign.
        return 0.0
    try:
        return top / (bottom * c_bottom)
    except OverflowError:
        raise OverflowError("overflow in fma") from None


def fmax(x, y, /) -> float:
    """Return the larger of two floating-point arguments."""
    a = _real(x)
    b = _real(y)
    if a != a:
        return b
    if b != b or a > b:
        return a
    if a == b and _sign(b) < 0.0:
        return a
    return b


def fmin(x, y, /) -> float:
    """Return the smaller of two floating-point arguments."""
    a = _real(x)
    b = _real(y)
    if a != a:
        return b
    if b != b or a < b:
        return a
    if a == b and _sign(a) < 0.0:
        return a
    return b


def isnormal(x, /) -> bool:
    """Return True if x is normal, and False otherwise."""
    magnitude = float(fabs_c(_real(x)))
    return 2.2250738585072014e-308 <= magnitude < 1e309


def issubnormal(x, /) -> bool:
    """Return True if x is subnormal, and False otherwise."""
    magnitude = float(fabs_c(_real(x)))
    return 0.0 < magnitude < 2.2250738585072014e-308


def signbit(x, /) -> bool:
    """Return True if the sign of x is negative and False otherwise."""
    return _sign(_real(x)) < 0.0


def sumprod(p, q, /):
    """Sum of products, CPython's paths: exact ints, then a triple-length
    float accumulation, then generic arithmetic."""
    fast = _sumprod_tuple(p, q)
    if fast is not None:
        return fast
    p_items = iter(p)
    q_items = iter(q)
    total = 0
    int_enabled = True
    int_total = 0
    int_in_use = False
    flt_enabled = True
    flt_hi = 0.0
    flt_lo = 0.0
    flt_tiny = 0.0
    flt_in_use = False
    sentinel = _SENTINEL
    while True:
        p_i = next(p_items, sentinel)
        q_i = next(q_items, sentinel)
        p_stopped = p_i is sentinel
        q_stopped = q_i is sentinel
        if p_stopped != q_stopped:
            raise ValueError("Inputs are not the same length")
        finished = p_stopped and q_stopped
        if int_enabled:
            # CPython accumulates exact ints in a C long; leaving that range
            # ends the int path, and with it the float path.
            if not finished and type(p_i) is int and type(q_i) is int:
                if _long_range(p_i) and _long_range(q_i):
                    term = p_i * q_i
                    if _long_range(term) and _long_range(int_total + term):
                        int_total = int_total + term
                        int_in_use = True
                        continue
            int_enabled = False
            if int_in_use:
                total = total + int_total
                int_total = 0
                int_in_use = False
        if flt_enabled:
            if not finished:
                pair = _float_pair(p_i, q_i)
                if pair is not None:
                    fp, fq = pair
                    pr_hi, pr_lo = _dl_mul(fp, fq)
                    sm_hi, sm_lo = _dl_sum(flt_hi, pr_hi)
                    r1_hi, r1_lo = _dl_sum(flt_lo, pr_lo)
                    r2_hi, r2_lo = _dl_sum(r1_hi, sm_lo)
                    if _finite(sm_hi):
                        flt_hi = sm_hi
                        flt_lo = r2_hi
                        flt_tiny = flt_tiny + r1_lo + r2_lo
                        flt_in_use = True
                        continue
            flt_enabled = False
            if flt_in_use:
                last_hi, last_lo = _dl_sum(flt_lo, flt_hi)
                total = total + (flt_tiny + last_lo + last_hi)
                flt_hi = 0.0
                flt_lo = 0.0
                flt_tiny = 0.0
                flt_in_use = False
        if finished:
            return total
        total = total + p_i * q_i


_SENTINEL = object()


def _long_range(value) -> bool:
    return -9223372036854775807 - 1 <= value <= 9223372036854775807


def _float_pair(p_i, q_i):
    """The float path's operands: float*float, float*int and int*float pairs
    (an int beyond the double range leaves the path)."""
    p_float = type(p_i) is float
    q_float = type(q_i) is float
    if p_float and q_float:
        return p_i, q_i
    if p_float and (type(q_i) is int or type(q_i) is bool):
        try:
            return p_i, float(q_i)
        except OverflowError:
            return None
    if q_float and (type(p_i) is int or type(p_i) is bool):
        try:
            return float(p_i), q_i
        except OverflowError:
            return None
    return None


def prod(iterable, /, *, start=1):
    result = start
    for value in iterable:
        result = result * value
    return result


def factorial(n, /):
    value = _index(n)
    if value < 0:
        raise ValueError("factorial() not defined for negative values")
    if value > 9223372036854775807:
        raise OverflowError("factorial() argument should not exceed 9223372036854775807")
    out = 1
    i = 2
    while i <= value:
        out = out * i
        i += 1
    return out


def isqrt(n, /):
    """Floor square root of a nonnegative integer, exact at any size.

    Integer Newton iteration from a power of two not below the root, as
    CPython's result (never through a float, which loses bits above 2**53).
    """
    value = _index(n)
    if value < 0:
        raise ValueError("isqrt() argument must be nonnegative")
    if value == 0:
        return 0
    x = 1 << ((value.bit_length() + 1) // 2)
    y = (x + value // x) // 2
    while y < x:
        x = y
        y = (x + value // x) // 2
    return x


def _gcd_pair(a, b):
    while b != 0:
        a, b = b, a % b
    return a


def gcd(*integers):
    result = 0
    for value in integers:
        n = _index(value)
        if n < 0:
            n = -n
        result = _gcd_pair(result, n)
    return result


def lcm(*integers):
    if not integers:
        return 1
    result = _index(integers[0])
    if len(integers) == 1:
        return -result if result < 0 else result
    i = 1
    while i < len(integers):
        n = _index(integers[i])
        i += 1
        if result == 0:
            continue
        if n == 0:
            result = 0
            continue
        g = _gcd_pair(-result if result < 0 else result, -n if n < 0 else n)
        result = (result // g) * n
        if result < 0:
            result = -result
    return result


def comb(n, k, /):
    total = _index(n)
    chosen = _index(k)
    if total < 0:
        raise ValueError("n must be a non-negative integer")
    if chosen < 0:
        raise ValueError("k must be a non-negative integer")
    if chosen > total:
        return 0
    if total - chosen < chosen:
        chosen = total - chosen
    if chosen > 9223372036854775807:
        raise OverflowError("min(n - k, k) must not exceed 9223372036854775807")
    result = 1
    i = 1
    while i <= chosen:
        result = result * (total - chosen + i) // i
        i += 1
    return result


def perm(n, k=None, /):
    if k is None:
        return factorial(n)
    total = _index(n)
    chosen = _index(k)
    if total < 0:
        raise ValueError("n must be a non-negative integer")
    if chosen < 0:
        raise ValueError("k must be a non-negative integer")
    if chosen > total:
        return 0
    if chosen > 9223372036854775807:
        raise OverflowError("k must not exceed 9223372036854775807")
    result = 1
    i = 0
    while i < chosen:
        result = result * (total - i)
        i += 1
    return result


def erf(x, /) -> float:
    return float(erf_c(_real(x)))


def erfc(x, /) -> float:
    return float(erfc_c(_real(x)))


# gamma and lgamma: Lanczos' approximation with CPython's coefficients
# (mathmodule.c, m_tgamma and m_lgamma).

_LANCZOS_NUM = (
    23531376880.410759688572007674451636754734846804940,
    42919803642.649098768957899047001988850926355848959,
    35711959237.355668049440185451547166705960488635843,
    17921034426.037209699919755754458931112671403265390,
    6039542586.3520280050642916443072979210699388420708,
    1439720407.3117216736632230727949123939715485786772,
    248874557.86205415651146038641322942321632125127801,
    31426415.585400194380614231628318205362874684987640,
    2876370.6289353724412254090516208496135991145378768,
    186056.26539522349504029498971604569928220784236328,
    8071.6720023658162106380029022722506138218516325024,
    210.82427775157934587250973392071336271166969580291,
    2.5066282746310002701649081771338373386264310793408,
)
_LANCZOS_DEN = (
    0.0, 39916800.0, 120543840.0, 150917976.0, 105258076.0, 45995730.0,
    13339535.0, 2637558.0, 357423.0, 32670.0, 1925.0, 66.0, 1.0,
)
_GAMMA_INTEGRAL = (
    1.0, 1.0, 2.0, 6.0, 24.0, 120.0, 720.0, 5040.0, 40320.0, 362880.0,
    3628800.0, 39916800.0, 479001600.0, 6227020800.0, 87178291200.0,
    1307674368000.0, 20922789888000.0, 355687428096000.0,
    6402373705728000.0, 121645100408832000.0, 2432902008176640000.0,
    51090942171709440000.0, 1124000727777607680000.0,
)
_LANCZOS_G = 6.024680040776729583740234375
_LANCZOS_G_MINUS_HALF = 5.524680040776729583740234375


def _lanczos_sum(x: float) -> float:
    num = 0.0
    den = 0.0
    if x < 5.0:
        i = 12
        while i >= 0:
            num = num * x + _LANCZOS_NUM[i]
            den = den * x + _LANCZOS_DEN[i]
            i -= 1
    else:
        i = 0
        while i < 13:
            num = num / x + _LANCZOS_NUM[i]
            den = den / x + _LANCZOS_DEN[i]
            i += 1
    return num / den


def _sinpi(x: float) -> float:
    y = float(fmod_c(float(fabs_c(x)), 2.0))
    n = int(float(floor_c(2.0 * y + 0.5)))
    r = 0.0
    if n == 0:
        r = float(sin_c(3.141592653589793 * y))
    elif n == 1:
        r = float(cos_c(3.141592653589793 * (y - 0.5)))
    elif n == 2:
        r = float(sin_c(3.141592653589793 * (1.0 - y)))
    elif n == 3:
        r = -float(cos_c(3.141592653589793 * (y - 1.5)))
    else:
        r = float(sin_c(3.141592653589793 * (y - 2.0)))
    return _sign(x) * r


_GAMMA_DOMAIN = "expected a noninteger or positive integer, got "


def gamma(x, /) -> float:
    v = _real(x)
    if not _finite(v):
        if v != v or v > 0.0:
            return v
        _domain(_GAMMA_DOMAIN, v)
    if v == 0.0:
        _domain(_GAMMA_DOMAIN, v)
    if v == float(floor_c(v)):
        if v < 0.0:
            _domain(_GAMMA_DOMAIN, v)
        if v <= 23.0:
            return _GAMMA_INTEGRAL[int(v) - 1]
    absx = float(fabs_c(v))
    if absx < 1e-20:
        r = 1.0 / v
        if r == 1e309 or r == -1e309:
            raise OverflowError("math range error")
        return r
    if absx > 200.0:
        if v < 0.0:
            return 0.0 / _sinpi(v)
        raise OverflowError("math range error")
    y = absx + _LANCZOS_G_MINUS_HALF
    z = 0.0
    if absx > _LANCZOS_G_MINUS_HALF:
        q = y - absx
        z = q - _LANCZOS_G_MINUS_HALF
    else:
        q = y - _LANCZOS_G_MINUS_HALF
        z = q - absx
    z = z * _LANCZOS_G / y
    r = 0.0
    if v < 0.0:
        r = -3.141592653589793 / _sinpi(absx) / absx * float(exp_c(y)) / _lanczos_sum(absx)
        r = r - z * r
        if absx < 140.0:
            r = r / float(pow_c(y, absx - 0.5))
        else:
            sqrtpow = float(pow_c(y, absx / 2.0 - 0.25))
            r = r / sqrtpow
            r = r / sqrtpow
    else:
        r = _lanczos_sum(absx) / float(exp_c(y))
        r = r + z * r
        if absx < 140.0:
            r = r * float(pow_c(y, absx - 0.5))
        else:
            sqrtpow = float(pow_c(y, absx / 2.0 - 0.25))
            r = r * sqrtpow
            r = r * sqrtpow
    if r == 1e309 or r == -1e309:
        raise OverflowError("math range error")
    return r


def lgamma(x, /) -> float:
    v = _real(x)
    if not _finite(v):
        if v != v:
            return v
        return 1e309
    if v == float(floor_c(v)) and v <= 2.0:
        if v <= 0.0:
            _domain(_GAMMA_DOMAIN, v)
        return 0.0
    absx = float(fabs_c(v))
    if absx < 1e-20:
        return -float(log_c(absx))
    r = float(log_c(_lanczos_sum(absx))) - _LANCZOS_G
    r = r + (absx - 0.5) * (float(log_c(absx + _LANCZOS_G - 0.5)) - 1.0)
    if v < 0.0:
        # Reflection formula for negative arguments.
        r = 1.1447298858494002 - float(log_c(float(fabs_c(_sinpi(absx))))) - float(log_c(absx)) - r
    if r == 1e309 or r == -1e309:
        raise OverflowError("math range error")
    return r
