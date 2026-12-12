"""Correct rounding of the owned exponentials, logarithms, trigonometric
and hyperbolic functions (C99 7.12.4, 7.12.5, 7.12.6).

``exp``, ``exp2``, ``expm1``, ``log``, ``log2``, ``log10``, ``log1p``,
``pow``, ``sin``, ``cos``, ``tan``, ``atan``, ``asin``, ``acos``, ``atan2``,
``sinh``, ``cosh``, ``tanh``, ``asinh``, ``acosh`` and ``atanh`` in
``pcc/runtime/py/freestanding_libc_numeric.py`` evaluate their function in
double-double arithmetic and, when that cannot decide the rounding, in
triple-double, and round once, so each result is the binary64 value nearest
the exact one. ``cbrt`` and ``hypot`` settle what the double-double cannot
by the exact sign of the difference from a midpoint, and round a
``hypot`` that is a midpoint to even. Exact cases (integer powers of integers, log2 of powers of
two, log10 of powers of ten) are exact. Before that, pow, exp and expm1
were up to one ulp off, and differed from CPython on about one argument in
ten; the hyperbolic functions missed the correctly rounded value on a fifth
(cosh) to a half (tanh) of the test arguments.

The first test calls the compiled module through its C ABI against exact
decimal references; the second runs a pcc-compiled program and compares
its ``float.hex`` output with the correctly rounded values and CPython's.
"""
from __future__ import annotations

import ast
import ctypes
import math
import platform
import random
import struct
import sys
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

import pytest

from tests.python.test_freestanding_libc_numeric import (
    NUMERIC_SOURCE,
    _int_literal,
    _native_math_functions,
    _ulp_distance,
)
from tests.python.test_text_type_members import _run_pcc


def _exact_pow(x: float, y: float) -> Decimal:
    with localcontext() as context:
        context.prec = 70
        base = Decimal(x)
        if y == int(y) and abs(y) <= 4096:
            return base ** int(y)
        return (Decimal(y) * base.ln()).exp()


def _exact(name: str, x: float) -> Decimal:
    with localcontext() as context:
        context.prec = 100
        value = Decimal(x)
        if name == "exp":
            return value.exp()
        if name == "exp2":
            return (value * Decimal(2).ln()).exp()
        if name == "expm1":
            return value.exp() - 1
        if name == "log":
            return value.ln()
        if name == "log2":
            return value.ln() / Decimal(2).ln()
        if name == "log10":
            return value.ln() / Decimal(10).ln()
        assert name == "log1p"
        return (1 + value).ln()


def _pow_corpus() -> dict[str, list[tuple[float, float]]]:
    rng = random.Random(20261208)
    corpus: dict[str, list[tuple[float, float]]] = {}
    corpus["moderate"] = [
        (math.exp(rng.uniform(-3.0, 3.0)), rng.uniform(-8.0, 8.0) + 0.125)
        for _ in range(400)
    ]
    large = []
    while len(large) < 400:
        x = rng.uniform(0.5, 2.0)
        if abs(math.log(x)) > 1e-3:
            large.append((x, rng.uniform(-700.0, 700.0) / math.log(x)))
    corpus["result near the range limits"] = large
    integers = []
    while len(integers) < 400:
        x = rng.uniform(0.5, 2.0) * rng.choice((1.0, -1.0))
        n = rng.randrange(2, 3000)
        if abs(n * math.log(abs(x))) < 700.0:
            integers.append((x, float(n * rng.choice((1, -1)))))
    corpus["integer exponent"] = integers
    corpus["base near one"] = [
        (1.0 + rng.uniform(-1e-6, 1e-6), rng.uniform(-1e8, 1e8)) for _ in range(300)
    ]
    wide = []
    for _ in range(400):
        x = math.ldexp(rng.uniform(0.5, 1.0), rng.randrange(-1070, 1024))
        limit = 700.0 / abs(math.log(x))
        wide.append((x, rng.uniform(-limit, limit)))
    corpus["subnormal to huge base"] = wide
    corpus["subnormal result"] = [
        (x, rng.uniform(-744.0, -708.0) / math.log(x))
        for x in (rng.uniform(0.1, 0.9) for _ in range(200))
    ]
    huge = []
    while len(huge) < 200:
        x = 1.0 + rng.randrange(1, 1 << 28) * rng.choice((1, -1)) * 2.0 ** -52
        y = rng.uniform(-700.0, 700.0) / math.log(x)
        if 2.0 ** 31 + 2.0 ** 12 < abs(y) < 2.0 ** 63:
            huge.append((x, y))
    corpus["|y| above 2**31"] = huge
    corpus["fractional exponent"] = [
        (rng.uniform(0.1, 100.0), y)
        for y in (1.5, 2.5, -1.5, -0.5, 0.25, -0.25, 0.75, 1.0 / 3.0)
        for _ in range(25)
    ]
    return corpus


def _dyadic_powers() -> list[tuple[float, float, Fraction]]:
    """Powers whose exact value is a dyadic rational: binary64 values and
    midpoints between two (3**34 has 54 significant bits), in the normal,
    subnormal and overflow ranges, from integer and from half and quarter
    exponents of perfect squares and fourth powers."""
    cases = []
    for odd in range(3, 400, 2):
        for exponent in range(2, 64):
            if odd ** exponent >= 2 ** 63:
                break
            for target in (-1100, -1074, -1060, -30, 0, 1000):
                x = math.ldexp(float(odd), target // exponent)
                for base in (x, -x):
                    cases.append((base, float(exponent), Fraction(base) ** exponent))
    for root in range(3, 1500, 2):
        for numerator in (1, 3, 5, 7):
            cases.append((float(root * root), numerator / 2, Fraction(root) ** numerator))
            if root ** 4 < 2 ** 53:
                cases.append((float(root ** 4), numerator / 4, Fraction(root) ** numerator))
    return cases


def _rounded(exact: Fraction) -> float:
    try:
        return float(exact)
    except OverflowError:
        return math.inf if exact > 0 else -math.inf


EXACT_POWERS = [
    (float(base), float(exponent))
    for base in range(-12, 13)
    if base not in (0, 1)
    for exponent in range(-40, 41)
    if abs(exponent * math.log(abs(base))) < 700.0
]


def _table_doubles(symbol: str) -> list[float]:
    tree = ast.parse(NUMERIC_SOURCE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "define_global_i64_array"
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == symbol
        ):
            return [
                struct.unpack("<d", struct.pack("<q", _int_literal(arg)))[0]
                for arg in node.args[1:]
            ]
    raise AssertionError(f"{symbol} is not defined")


def _bits_to_float(bits: int) -> float:
    return struct.unpack("<d", struct.pack("<q", bits))[0]


def test_fast_exp_and_log_tables_match_their_definition() -> None:
    def split(exact: Decimal) -> tuple[float, float]:
        high = float(exact)
        return high, float(exact - Decimal(high))

    with localcontext() as context:
        context.prec = 60
        ln2 = Decimal(2).ln()
        exp_table = _table_doubles("pcc_numeric_exp_table")
        assert len(exp_table) == 128
        for j in range(64):
            exact = (Decimal(j) / 64 * ln2).exp()
            assert tuple(exp_table[2 * j:2 * j + 2]) == split(exact), j

        log_table = _table_doubles("pcc_numeric_log_table")
        assert len(log_table) == 3 * 128
        offset = 0x3FE6000000000000
        for i in range(128):
            low = _bits_to_float(offset + (i << 45))
            high = _bits_to_float(offset + ((i + 1) << 45))
            if low <= 1.0 <= high:
                inverse = 1.0
            else:
                inverse = float(1 / ((Fraction(low) + Fraction(high)) / 2))
            entry = tuple(log_table[3 * i:3 * i + 3])
            assert entry == (inverse, *split(-Decimal(inverse).ln())), i
            # Every z in the interval keeps |z * invc - 1| <= 2**-7.
            assert max(abs(low * inverse - 1), abs(high * inverse - 1)) <= 2.0 ** -7, i


def test_accurate_phase_factorial_table_matches_its_definition() -> None:
    table = _table_doubles("pcc_numeric_td_factorial_table")
    assert len(table) == 3 * 38
    for index, k in enumerate(range(2, 40)):
        rest = Fraction(1, math.factorial(k))
        entry = []
        for _ in range(3):
            entry.append(float(rest))
            rest -= Fraction(entry[-1])
        assert tuple(table[3 * index:3 * index + 3]) == tuple(entry), k


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_accurate_phase_reaches_two_to_the_minus_150(tmp_path: Path) -> None:
    """The triple-double kernels carry the rounding of values that sit
    2**-100 to 2**-110 from a midpoint; 2**-150 leaves room for those."""
    memory, symbols, _fn, _errno, _errno_set = _native_math_functions(tmp_path)
    pointer = ctypes.c_void_p

    def bind(name, result, *arguments):
        function = ctypes.CFUNCTYPE(result, *arguments)(symbols["_" + name])
        function._pcc_owned_memory = memory
        return function

    td_exp = bind("pcc_numeric_td_exp", ctypes.c_int64, pointer, pointer)
    td_log = bind("pcc_numeric_td_log", None, pointer, pointer)
    td_expm1 = bind("pcc_numeric_td_expm1_kernel", None, pointer, pointer)
    value = (ctypes.c_double * 3)()
    address = ctypes.addressof(value)

    def load(x: float) -> None:
        value[0], value[1], value[2] = x, 0.0, 0.0

    def relative_error(exact: Decimal) -> Decimal:
        return abs((Decimal(value[0]) + Decimal(value[1]) + Decimal(value[2]) - exact) / exact)

    bound = Decimal(2) ** -150
    rng = random.Random(150)
    with localcontext() as context:
        context.prec = 80
        for _ in range(800):
            x = rng.choice([rng.uniform(-745.0, 709.0), rng.uniform(-1.0, 1.0)])
            load(x)
            n = td_exp(address, address)
            assert relative_error(Decimal(x).exp() / Decimal(2) ** n) <= bound, x.hex()
            r = rng.choice([rng.uniform(-0.36, 0.36), math.ldexp(1.0, -rng.randrange(20, 60))])
            load(r)
            td_expm1(address, address)
            assert relative_error(Decimal(r).exp() - 1) <= bound, r.hex()
            x = rng.choice([
                math.ldexp(rng.uniform(0.5, 1.0), rng.randrange(-1074, 1024)),
                1.0 + rng.uniform(-1e-3, 1e-3),
                1.0 + math.ldexp(1.0, -rng.randrange(30, 52)),
            ])
            load(x)
            td_log(address, address)
            assert relative_error(Decimal(x).ln()) <= bound, x.hex()


def _decimal_pi(digits: int = 900) -> Decimal:
    if digits not in _PI_CACHE:
        def arctan_inverse(n: int) -> Decimal:
            x = Decimal(1) / n
            term = x
            total = x
            k = 1
            while term:
                term = -term * x * x
                k += 2
                updated = total + term / k
                if updated == total:  # Remaining alternating terms are smaller.
                    break
                total = updated
            return total

        with localcontext() as context:
            context.prec = digits + 10
            _PI_CACHE[digits] = +(16 * arctan_inverse(5) - 4 * arctan_inverse(239))
    return _PI_CACHE[digits]


_PI_CACHE: dict[int, Decimal] = {}


def _sin_cos_series(r: Decimal) -> tuple[Decimal, Decimal]:
    sine = term = r
    cosine = cosine_term = Decimal(1)
    k = 1
    while abs(term) > Decimal(10) ** -90 or abs(cosine_term) > Decimal(10) ** -90:
        cosine_term = -cosine_term * r * r / (k * (k + 1))
        term = -term * r * r / ((k + 1) * (k + 2))
        cosine += cosine_term
        sine += term
        k += 2
    return sine, cosine


def _exact_reduction(x: float) -> tuple[Decimal, int]:
    with localcontext() as context:
        context.prec = 900
        half_pi = _decimal_pi() / 2
        k = (Decimal(x) / half_pi).to_integral_value()
        return Decimal(x) - k * half_pi, int(k)


def _exact_arctan(value: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 90
        sign = -1 if value < 0 else 1
        value = abs(value)
        inverted = value > 1
        if inverted:
            value = 1 / value
        halvings = 0
        while value > Decimal("0.01"):
            value = value / (1 + (1 + value * value).sqrt())
            halvings += 1
        term = total = value
        k = 1
        while abs(term) > value * Decimal(10) ** -85:
            term = -term * value * value
            k += 2
            total += term / k
        total *= 2 ** halvings
        if inverted:
            total = _decimal_pi() / 2 - total
        return sign * total


def _exact_trig(name: str, *arguments: float) -> Decimal:
    if name in ("sin", "cos", "tan"):
        r, k = _exact_reduction(arguments[0])
        with localcontext() as context:
            context.prec = 90
            sine, cosine = _sin_cos_series(+r)
            lane = (k + (name == "cos")) % 4
            if name == "tan":
                return sine / cosine if k % 2 == 0 else -cosine / sine
            return [sine, cosine, -sine, -cosine][lane]
    with localcontext() as context:
        context.prec = 90
        if name == "atan":
            return _exact_arctan(Decimal(arguments[0]))
        if name in ("asin", "acos"):
            x = Decimal(arguments[0])
            angle = _exact_arctan(x / (1 - x * x).sqrt())
            return angle if name == "asin" else _decimal_pi() / 2 - angle
        assert name == "atan2"
        y, x = (Decimal(value) for value in arguments)
        if x > 0:
            return _exact_arctan(y / x)
        return (_decimal_pi() - _exact_arctan(abs(y) / -x)).copy_sign(y)


def _trig_corpus(rng: random.Random) -> dict[str, list[tuple[float, ...]]]:
    def signed(value: float) -> float:
        return value * rng.choice((1.0, -1.0))

    def direct() -> float:
        return signed(rng.choice([
            rng.uniform(0.0, 4.0),
            rng.uniform(0.0, 1e6),
            math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-26, 2)),
            math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(20, 1024)),
        ]))

    def unit() -> float:
        return signed(rng.choice([
            rng.uniform(0.0, 1.0),
            math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-26, 0)),
            1.0 - math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-53, -2)),
        ]))

    def slope() -> float:
        return signed(rng.choice([
            rng.uniform(0.0, 2.0),
            math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-27, 60)),
        ]))

    # Arguments whose reduction cancels deeply: 1e22, the binary64 closest
    # to a multiple of pi/2 (Muller), the largest finite value, and the
    # binary64 values nearest to k pi/2 for k up to 2**20.
    hard = [1e22, 6381956970095103 * 2.0 ** 797, 1.7976931348623157e308, 2.0 ** 1023]
    for k in (1, 2, 3, 7, 355, 710, 33102, 52174, 104348, 1 << 19, (1 << 20) - 1):
        nearest = k * math.pi / 2
        hard += [nearest, math.nextafter(nearest, 0.0), math.nextafter(nearest, math.inf)]
    count = 500
    corpus: dict[str, list[tuple[float, ...]]] = {
        name: [(direct(),) for _ in range(count)] + [(x,) for x in hard] + [(-x,) for x in hard[:4]]
        for name in ("sin", "cos", "tan")
    }
    corpus["atan"] = [(slope(),) for _ in range(count)]
    corpus["asin"] = [(unit(),) for _ in range(count)]
    corpus["acos"] = [(unit(),) for _ in range(count)]
    corpus["atan2"] = [(slope(), slope()) for _ in range(count)] + [
        (1e-300, 1e300), (-1e-300, -1e300), (1e300, 1e-300), (5e-324, 1.0),
        (1.0, 5e-324), (3e-310, 7e-310), (1.7976931348623157e308, 1.7976931348623157e308),
    ]
    return corpus


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_owned_trigonometric_functions_round_correctly(tmp_path: Path) -> None:
    memory, symbols, _fn, _errno, _errno_set = _native_math_functions(tmp_path)
    for name, cases in _trig_corpus(random.Random(20261212)).items():
        arity = len(cases[0])
        function = ctypes.CFUNCTYPE(ctypes.c_double, *([ctypes.c_double] * arity))(symbols["_" + name])
        function._pcc_owned_memory = memory
        for arguments in cases:
            want = float(_exact_trig(name, *arguments))
            assert function(*arguments).hex() == want.hex(), (name, [a.hex() for a in arguments])


def test_trig_tables_match_their_definition() -> None:
    with localcontext() as context:
        context.prec = 60
        table = _table_doubles("pcc_numeric_trig_sincos_table")
        assert len(table) == 4 * 202
        for i in range(202):
            sine, cosine = _sin_cos_series(Decimal(i) / 256)
            for offset, exact in ((0, sine), (2, cosine)):
                high = float(exact)
                assert table[4 * i + offset] == high, (i, offset)
                assert table[4 * i + offset + 1] == float(exact - Decimal(high)), (i, offset)
        table = _table_doubles("pcc_numeric_atan_table")
        assert len(table) == 2 * 257
        for i in range(257):
            exact = _exact_arctan(Decimal(i) / 256)
            high = float(exact)
            assert (table[2 * i], table[2 * i + 1]) == (high, float(exact - Decimal(high))), i
    tree = ast.parse(NUMERIC_SOURCE.read_text(encoding="utf-8"))
    digits = next(
        [_int_literal(argument) for argument in node.args[1:]]
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "define_global_i64_array"
        and node.args[0].value == "pcc_numeric_two_over_pi_table"
    )
    assert len(digits) == 66
    with localcontext() as context:
        context.prec = 600
        scaled = 2 / _decimal_pi() * Decimal(2) ** (24 * 66)
    assert int(scaled) == sum(digit << (24 * (65 - j)) for j, digit in enumerate(digits))


def _bind(memory, symbols, name: str, result, *arguments):
    function = ctypes.CFUNCTYPE(result, *arguments)(symbols["_" + name])
    function._pcc_owned_memory = memory
    return function


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_fast_trig_phases_keep_their_error_bound(tmp_path: Path) -> None:
    """The round tests allow 2**-67 (sin, cos, atan, atan2) and 2**-66
    (tan, asin, acos); the kernels stay below 2**-69, their analysed
    bound, and the reductions below 2**-100."""
    memory, symbols, _fn, _errno, _errno_set = _native_math_functions(tmp_path)
    pointer = ctypes.c_void_p
    reduce = _bind(memory, symbols, "pcc_numeric_trig_fast_reduce", ctypes.c_int64, ctypes.c_double, pointer)
    large_reduce = _bind(memory, symbols, "pcc_numeric_dd_rem_pio2", ctypes.c_int64, ctypes.c_double, pointer)
    kernel = _bind(memory, symbols, "pcc_numeric_trig_fast_kernel", None, ctypes.c_double, ctypes.c_double, ctypes.c_int64, pointer)
    arctangent = _bind(memory, symbols, "pcc_numeric_atan_dd", None, ctypes.c_double, ctypes.c_double, pointer)
    out = (ctypes.c_double * 4)()
    address = ctypes.addressof(out)
    bound = Decimal(2) ** -69
    rng = random.Random(78)

    def relative(high: float, low: float, exact: Decimal) -> Decimal:
        return abs((Decimal(high) + Decimal(low) - exact) / exact)

    with localcontext() as context:
        context.prec = 60
        for _ in range(1500):
            x = rng.choice([rng.uniform(0.8, 1048575.0), rng.uniform(0.8, 100.0)]) * rng.choice((1.0, -1.0))
            k = reduce(x, address)
            exact, exact_k = _exact_reduction(x)
            assert k == exact_k and relative(out[0], out[1], exact) <= Decimal(2) ** -100, x.hex()
            x = math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(20, 1024)) * rng.choice((1.0, -1.0))
            k = large_reduce(x, address)
            exact, exact_k = _exact_reduction(x)
            assert k == exact_k % 4 and relative(out[0], out[1], exact) <= Decimal(2) ** -100, x.hex()
            r = rng.uniform(-0.7854, 0.7854)
            low = rng.uniform(-0.5, 0.5) * math.ulp(r)
            kernel(r, low, 3, address)
            sine, cosine = _sin_cos_series(Decimal(r) + Decimal(low))
            assert relative(out[0], out[1], sine) <= bound, (r.hex(), low)
            assert relative(out[2], out[3], cosine) <= bound, (r.hex(), low)
            u = rng.choice([rng.uniform(0.0, 1.0), math.ldexp(1.0, -rng.randrange(1, 40))])
            low = rng.uniform(-0.5, 0.5) * math.ulp(u)
            arctangent(u, low, address)
            assert relative(out[0], out[1], _exact_arctan(Decimal(u) + Decimal(low))) <= bound, (u.hex(), low)


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_accurate_trig_phase_reaches_two_to_the_minus_150(tmp_path: Path) -> None:
    memory, symbols, _fn, _errno, _errno_set = _native_math_functions(tmp_path)
    pointer = ctypes.c_void_p
    reduce = _bind(memory, symbols, "pcc_numeric_td_rem_pio2", ctypes.c_int64, ctypes.c_double, pointer)
    sincos = _bind(memory, symbols, "pcc_numeric_td_sincos", None, pointer, ctypes.c_int64, pointer, pointer)
    arctangent = _bind(memory, symbols, "pcc_numeric_atan_td", None, pointer, pointer)
    values = [(ctypes.c_double * 3)() for _ in range(3)]
    r, sine, cosine = (ctypes.addressof(value) for value in values)

    def read(index: int) -> Decimal:
        return sum((Decimal(component) for component in values[index]), Decimal(0))

    bound = Decimal(2) ** -150
    rng = random.Random(150)
    arguments = [6381956970095103 * 2.0 ** 797, 1e22, 1.7976931348623157e308, 0.7853981633974484]
    arguments += [
        rng.choice([rng.uniform(0.8, 1e6), math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(0, 1024))])
        * rng.choice((1.0, -1.0))
        for _ in range(300)
    ]
    with localcontext() as context:
        context.prec = 90
        for x in arguments:
            k = reduce(x, r)
            exact, exact_k = _exact_reduction(x)
            assert k == exact_k % 4 and abs((read(0) - exact) / exact) <= bound, x.hex()
            sincos(r, 3, sine, cosine)
            exact_sine, exact_cosine = _sin_cos_series(read(0))
            assert abs((read(1) - exact_sine) / exact_sine) <= bound, x.hex()
            assert abs((read(2) - exact_cosine) / exact_cosine) <= bound, x.hex()
        for _ in range(200):
            u = rng.choice([rng.uniform(0.0, 1.0), math.ldexp(1.0, -rng.randrange(1, 40))])
            values[0][0], values[0][1], values[0][2] = u, 0.0, 0.0
            arctangent(r, sine)
            exact = _exact_arctan(Decimal(u))
            assert abs((read(1) - exact) / exact) <= bound, u.hex()


def _near_midpoint_families() -> dict[str, list]:
    # Each value lies 2**-100 to 2**-110 from a rounding midpoint: 1 + x
    # is a midpoint and x**2/2 decides; x + x**2/2 is one and x**3/6
    # decides; (1 + u)**y has a midpoint in its first-order term.
    families: dict[str, list] = {"exp": [], "expm1": [], "log1p": [], "pow": []}
    for j in range(1, 40, 2):
        families["exp"] += [j * 2.0 ** -53, -j * 2.0 ** -54]
    for v in range(46, 53):
        for s in range(2 ** max(52 - v, 0) + 1, 2 ** (53 - v), 2):
            for sign in (1.0, -1.0):
                families["expm1"].append(sign * s * 2.0 ** -v)
                families["log1p"].append(sign * s * 2.0 ** -v)
    for j in range(1, 40, 2):
        for y in (1.5, -0.5, 0.25, 2.5, 0.75):
            families["pow"] += [(1.0 + j * 2.0 ** -52, y), (4.0 - j * 2.0 ** -51, y)]
    return families


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_owned_functions_round_values_next_to_midpoints(tmp_path: Path) -> None:
    memory, symbols, fn, _errno, _errno_set = _native_math_functions(tmp_path)
    functions = dict(fn)
    for name in ("expm1", "log1p"):
        functions[name] = ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_double)(symbols["_" + name])
        functions[name]._pcc_owned_memory = memory
    assert functions["exp"](2.0 ** -53).hex() == "0x1.0000000000001p+0"
    for name, cases in _near_midpoint_families().items():
        for case in cases:
            if name == "pow":
                x, y = case
                got = functions["pow"](x, y)
                want = float(_exact_pow(x, y))
            else:
                got = functions[name](case)
                want = float(_exact(name, case))
            assert got.hex() == want.hex(), (name, case)


def _exact_hyperbolic(name: str, x: float) -> float:
    with localcontext() as context:
        context.prec = 80
        value = Decimal(x)
        if name == "sinh":
            exact = (value.exp() - (-value).exp()) / 2
        elif name == "cosh":
            exact = (value.exp() + (-value).exp()) / 2
        elif name == "tanh":
            exact = 1 - 2 / ((2 * value).exp() + 1)
        elif name == "asinh":
            exact = (abs(value) + (value * value + 1).sqrt()).ln().copy_sign(value)
        elif name == "acosh":
            exact = (value + (value * value - 1).sqrt()).ln()
        else:
            assert name == "atanh"
            exact = ((1 + value) / (1 - value)).ln() / 2
        try:
            return float(exact)
        except OverflowError:
            return math.copysign(math.inf, x)


def _hyperbolic_corpus(rng: random.Random) -> dict[str, list[float]]:
    def small() -> float:
        return math.ldexp(rng.uniform(1.0, 2.0), -rng.randrange(5, 28))

    def signed(value: float) -> float:
        return value * rng.choice((1.0, -1.0))

    count = 700
    corpus = {
        "sinh": [signed(rng.choice([rng.uniform(0.0, 710.4), rng.uniform(0.0, 3.0), small()])) for _ in range(count)],
        "cosh": [signed(rng.choice([rng.uniform(0.0, 710.4), rng.uniform(0.0, 3.0), small()])) for _ in range(count)],
        "tanh": [signed(rng.choice([rng.uniform(0.0, 20.0), rng.uniform(0.0, 1.0), small()])) for _ in range(count)],
        "asinh": [
            signed(rng.choice([rng.uniform(0.0, 3.0), rng.uniform(0.0, 1e6), small(), math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(20, 1000))]))
            for _ in range(count)
        ],
        "acosh": [
            rng.choice([rng.uniform(1.0, 3.0), 1.0 + math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-52, -1)), math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(1, 1000))])
            for _ in range(count)
        ],
        "atanh": [
            signed(rng.choice([rng.uniform(0.0, 0.999999), small(), 1.0 - math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-53, -2))]))
            for _ in range(count)
        ],
    }
    # cosh(s * 2**-26) = 1 + s**2 * 2**-53 + s**4 * 2**-104 / 24: a
    # midpoint plus a term only the accurate phase sees.
    corpus["cosh"] += [s * 2.0 ** -26 for s in range(1, 40, 2)]
    return corpus


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_owned_hyperbolic_functions_round_correctly(tmp_path: Path) -> None:
    memory, symbols, _fn, _errno, _errno_set = _native_math_functions(tmp_path)
    for name, cases in _hyperbolic_corpus(random.Random(20261212)).items():
        function = ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_double)(symbols["_" + name])
        function._pcc_owned_memory = memory
        for x in cases:
            assert function(x).hex() == _exact_hyperbolic(name, x).hex(), (name, x.hex())


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_fast_exp_and_log_phases_keep_their_error_bound(tmp_path: Path) -> None:
    """The fast phase is trusted to 2**-63; its actual error stays below
    2**-66, so a wrong constant or table entry shows up here even when the
    final rounding happens to come out right."""
    memory, symbols, _fn, _errno, _errno_set = _native_math_functions(tmp_path)
    exp_fast = ctypes.CFUNCTYPE(
        ctypes.c_int64, ctypes.c_void_p, ctypes.c_double, ctypes.c_double
    )(symbols["_pcc_numeric_exp_fast"])
    log_fast = ctypes.CFUNCTYPE(
        None, ctypes.c_void_p, ctypes.c_double, ctypes.c_double
    )(symbols["_pcc_numeric_log_fast"])
    exp_fast._pcc_owned_memory = memory
    log_fast._pcc_owned_memory = memory
    out = (ctypes.c_double * 2)()
    rng = random.Random(66)
    with localcontext() as context:
        context.prec = 60
        for _ in range(3000):
            x = rng.choice([rng.uniform(-745.0, 709.0), rng.uniform(-1.0, 1.0)])
            k = exp_fast(ctypes.addressof(out), x, 0.0)
            exact = Decimal(x).exp() / Decimal(2) ** (k >> 6)
            error = abs(Decimal(out[0]) + Decimal(out[1]) - exact)
            assert error <= Decimal(out[0]) * Decimal(2) ** -66, x.hex()
        for _ in range(3000):
            x = rng.choice([
                math.ldexp(rng.uniform(0.5, 1.0), rng.randrange(-1021, 1024)),
                1.0 + rng.uniform(-0.3, 0.3),
                1.0 + rng.uniform(-1e-6, 1e-6),
            ])
            log_fast(ctypes.addressof(out), x, 0.0)
            exact = Decimal(x).ln()
            error = abs(Decimal(out[0]) + Decimal(out[1]) - exact)
            assert error <= abs(exact) * Decimal(2) ** -66, x.hex()
            assert abs(out[1]) <= math.ulp(out[0]), x.hex()


def _square_root_hard_cases() -> list[float]:
    # sqrt(x) sits about 2**-108 from a midpoint for x = 1 + j * 2**-52 and
    # x = 4 - j * 2**-51 with small odd j, in every even binade; a two-step
    # midpoint test that rounds its own comparison misses these.
    cases = []
    for j in range(1, 129):
        for base in (1.0 + j * 2.0 ** -52, 4.0 - j * 2.0 ** -51, 2.0 + j * 2.0 ** -51):
            for scale in (0, 2, -2, 512, -512, -1060, 1020):
                cases.append(math.ldexp(base, scale))
    return cases


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_owned_sqrt_rounds_correctly_next_to_midpoints(tmp_path: Path) -> None:
    _memory, _symbols, fn, _errno, _errno_set = _native_math_functions(tmp_path)
    sqrt = fn["sqrt"]
    assert sqrt(4.0 - 2.0 ** -51).hex() == "0x1.fffffffffffffp+0"
    rng = random.Random(53)
    corpus = _square_root_hard_cases() + [
        math.ldexp(rng.random() + 0.5, rng.randrange(-1074, 1024)) for _ in range(3000)
    ] + [rng.randrange(1, 1 << 53) * 2.0 ** -1074 for _ in range(300)]
    for x in corpus:
        with localcontext() as context:
            context.prec = 80
            exact = Decimal(x).sqrt()
        assert sqrt(x).hex() == float(exact).hex(), x.hex()


def _exact_cbrt(x: float) -> float:
    with localcontext() as context:
        context.prec = 80
        root = abs(Decimal(x)) ** (Decimal(1) / 3)
        return float(root.copy_sign(Decimal(x)))


def _exact_hypot(x: float, y: float) -> float:
    with localcontext() as context:
        context.prec = 80
        nearest = float((Decimal(x) ** 2 + Decimal(y) ** 2).sqrt())
    square = Fraction(x) ** 2 + Fraction(y) ** 2
    # Decimal rounds a midpoint that has more digits than its precision,
    # so a tie is settled with fractions.
    for lower, upper in ((math.nextafter(nearest, 0.0), nearest), (nearest, math.nextafter(nearest, math.inf))):
        if math.isinf(upper):
            continue
        middle = (Fraction(lower) + Fraction(upper)) / 2
        if middle * middle == square:
            return lower if struct.unpack("<q", struct.pack("<d", lower))[0] & 1 == 0 else upper
    return nearest


def _is_probable_prime(n: int) -> bool:
    if n % 2 == 0:
        return n == 2
    d, s = n - 1, 0
    while d % 2 == 0:
        d, s = d // 2, s + 1
    for base in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47):
        x = pow(base, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _hypot_near_midpoints(rng: random.Random, count: int) -> list[tuple[float, float]]:
    # a**2 + b**2 = c**2 + d for an odd c between 2**53 and 2**54, legs
    # below 2**53 and |d| 4 or 8: hypot is c + d / (2c), less than 2**-104
    # of c from the midpoint c, inside the round test's 2**-100. N = c**2 +
    # d is taken prime and 1 mod 4 (which an odd c allows only for d a
    # multiple of 4), so Cornacchia's algorithm splits it into two squares.
    pairs = []
    while len(pairs) < count:
        c = rng.randrange(2 ** 53 + 1, 2 ** 54, 2)
        d = rng.choice((-8, -4, 4, 8))
        n = c * c + d
        if n % 4 != 1 or not _is_probable_prime(n):
            continue
        z = 2
        while pow(z, (n - 1) // 2, n) != n - 1:
            z += 1
        x, y = n, pow(z, (n - 1) // 4, n)
        while y * y > n:
            x, y = y, x % y
        a, b = y, math.isqrt(n - y * y)
        if a * a + b * b == n and a < 2 ** 53 and b < 2 ** 53:
            pairs.append((float(a), float(b)))
    return pairs


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_owned_cbrt_and_hypot_round_correctly(tmp_path: Path) -> None:
    memory, symbols, fn, errno, _errno_set = _native_math_functions(tmp_path)
    cbrt = ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_double)(symbols["_cbrt"])
    cbrt._pcc_owned_memory = memory
    hypot = fn["hypot"]
    rng = random.Random(1074)
    roots = [math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-1074, 1024)) * rng.choice((1.0, -1.0)) for _ in range(1500)]
    roots += [rng.uniform(-30.0, 30.0) for _ in range(500)]
    roots += [float(k) ** 3 for k in range(1, 200)] + [(k / 64) ** 3 * 2.0 ** -900 for k in range(1, 200)]
    roots += [5e-324, 1e-310, 2.2250738585072014e-308, 1.7976931348623157e308, 7.999999999999999, 1.0000000000000002]
    for x in roots:
        assert cbrt(x).hex() == _exact_cbrt(x).hex(), x.hex()

    pairs = []
    for _ in range(800):
        a = math.ldexp(rng.uniform(1.0, 2.0), rng.randrange(-1074, 1024))
        pairs.append((a, a * math.ldexp(rng.uniform(0.5, 2.0), -rng.randrange(0, 64))))
        pairs.append((rng.uniform(0.0, 10.0), rng.uniform(-10.0, 10.0)))
        pairs.append((rng.randrange(1, 1 << 52) * 5e-324, rng.randrange(1, 1 << 52) * 5e-324))
    # Exact midpoints: Pythagorean triples with an odd hypotenuse above
    # 2**53, which round to even.
    while len(pairs) < 2700:
        m = rng.randrange(2 ** 26, int(2 ** 26.5))
        k = rng.randrange(1, m)
        a, b, c = m * m - k * k, 2 * m * k, m * m + k * k
        if c % 2 == 1 and 2 ** 53 < c < 2 ** 54 and a < 2 ** 53 and b < 2 ** 53:
            scale = rng.randrange(-1000, 900)
            pairs.append((math.ldexp(a, scale), math.ldexp(b, scale)))
    pairs += [(math.ldexp(a, scale), math.ldexp(b, scale)) for a, b in _hypot_near_midpoints(rng, 40) for scale in (-53, 0, 700, -1000)]
    pairs += [(1.0, 2.0 ** -60), (1.0, 2.0 ** -61), (3e-320, 4e-320), (1.7976931348623157e308, 1e292)]
    for a, b in pairs:
        assert hypot(a, b).hex() == _exact_hypot(a, b).hex(), (a.hex(), b.hex())
    errno.value = 0
    assert hypot(1.7976931348623157e308, 1.7976931348623157e308) == math.inf
    assert errno.value == 34


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_exact_midpoint_comparisons_match_fractions(tmp_path: Path) -> None:
    """cbrt and hypot decide a rounding the double-double cannot by the
    exact sign of value - c**3 and a**2 + b**2 - c**2 for a midpoint c."""
    memory, symbols, _fn, _errno, _errno_set = _native_math_functions(tmp_path)
    cbrt_side = _bind(memory, symbols, "pcc_numeric_cbrt_side", ctypes.c_int64, ctypes.c_double, ctypes.c_double, ctypes.c_double)
    hypot_side = _bind(memory, symbols, "pcc_numeric_hypot_side", ctypes.c_int64, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double)

    def sign(value: Fraction) -> int:
        return (value > 0) - (value < 0)

    rng = random.Random(159)
    for _ in range(3000):
        centre = rng.uniform(1.0, 2.0)
        offset = math.ldexp(1.0, -53)
        cube = (Fraction(centre) + Fraction(offset)) ** 3
        value = float(cube)
        for candidate in (value, math.nextafter(value, 0.0), math.nextafter(value, 9.0)):
            if 1.0 <= candidate < 8.0:
                assert cbrt_side(candidate, centre, offset) == sign(Fraction(candidate) - cube), (candidate.hex(), centre.hex())
        a = rng.uniform(1.0, 2.0)
        b = a * rng.uniform(2.0 ** -60, 1.0)
        centre = math.hypot(a, b)
        offset = math.ulp(centre) / 2 * rng.choice((1.0, -1.0))
        exact = Fraction(a) ** 2 + Fraction(b) ** 2 - (Fraction(centre) + Fraction(offset)) ** 2
        assert hypot_side(a, b, centre, offset) == sign(exact), (a.hex(), b.hex())
    assert hypot_side(3.0, 4.0, 4.5, 0.5) == 0
    assert hypot_side(float(2 ** 26), 1.0, float(2 ** 26), 0.5) == 0 - 1


def test_error_function_truncation_bounds() -> None:
    # The series tail is bounded by a geometric progression from the
    # first omitted term; all subsequent ratios are smaller.
    for x, n in ((0.5, 30), (1, 42), (2, 64), (3, 88)):
        term = Fraction(1)
        for k in range(1, n + 2):
            term *= Fraction(2 * x * x) / (2 * k + 1)
        assert term / (1 - Fraction(2 * x * x) / (2 * n + 5)) < Fraction(1, 2**168)
    # Forward recurrences for consecutive convergents, independent of
    # the backward division in the runtime. Both denominators increase
    # with x while the determinant depends on the numerators k/2 alone.
    for x, n in ((3, 224), (4, 140), (6, 80), (10, 48), (16, 32)):
        p0, p, q0, q = 0, 2, 1, 2 * x
        for k in range(1, n + 1):
            p0, p = p, 2 * x * p + 2 * k * p0
            q0, q = q, 2 * x * q + 2 * k * q0
        assert abs(p * q0 - q * p0) * 2**164 < min(p * q0, q * p0)


def _exact_error_functions(x: float) -> tuple[float, float]:
    """C99 7.12.8.1–2: integrate exp(-t*t) by its alternating series.

    At |x| <= 28 the largest term is below exp(x*x) and the tail we
    subtract from 1 is about exp(-x*x) / (sqrt(pi)*x). Keep the extra
    2*x*x/log(10) digits lost in both cancellations, plus 80 guard digits.
    """
    if x == 0.0:
        return x, 1.0
    if abs(x) >= 28.0:
        return math.copysign(1.0, x), 0.0 if x > 0.0 else 2.0
    with localcontext() as context:
        context.prec = 80 + math.ceil(0.87 * x * x)
        t = Decimal(x)
        factor = -t * t
        total = term = t
        k = 0
        while True:
            k += 1
            term = term * factor / k
            updated = total + term / (2 * k + 1)
            if updated == total:
                break
            total = updated
        erf = 2 * total / _decimal_pi().sqrt()
        return float(erf), float(1 - erf)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_owned_error_functions_round_once(tmp_path: Path) -> None:
    memory, symbols, _, errno, set_errno = _native_math_functions(tmp_path)
    unary = ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_double)
    erf = unary(symbols["_erf"])
    erfc = unary(symbols["_erfc"])
    rng = random.Random(20261212)
    values = [0.0, -0.0, math.inf, -math.inf, 5e-324, 1e-320, 1e-300, 1e300]
    for edge in (2.0**-1022, 2.0**-80, 0.5, 1.0, 2.0, 3.0, 4.0, 6.0,
                 10.0, 16.0, 26.5, 27.0, 27.22, 27.226, 27.23, 28.0):
        values.extend((math.nextafter(edge, 0.0), edge, math.nextafter(edge, math.inf)))
    values.extend(math.ldexp(rng.random(), rng.randrange(-1073, -1)) for _ in range(200))
    values.extend(rng.uniform(0.0, 6.0) for _ in range(300))
    values.extend(rng.uniform(6.0, 27.25) for _ in range(120))
    for value in values:
        for x in (value, -value):
            expected, complement = _exact_error_functions(x)
            assert erf(x).hex() == expected.hex(), x.hex()
            assert erfc(x).hex() == complement.hex(), x.hex()
    assert math.isnan(erf(math.nan)) and math.isnan(erfc(math.nan))
    set_errno(0)
    assert erfc(math.inf) == 0.0 and errno.value == 0
    assert erfc(28.0) == 0.0 and errno.value == 34


@pytest.mark.pcc_gate(probe="self_backend")
def test_compiled_error_functions_round_once(tmp_path: Path) -> None:
    source = tmp_path / "error_functions.py"
    values = (-6.0, -2.0, -0.0, 5e-324, 0.1, 0.5, 1.4, 1.6, 3.0, 5.0, 25.0, 27.0)
    source.write_text(
        "import math\n"
        "def probe(x):\n"
        "    print(math.erf(x).hex(), math.erfc(x).hex())\n"
        f"for v in {values!r}:\n"
        "    probe(v)\n", encoding="utf-8",
    )
    assert _run_pcc(source, tmp_path).splitlines() == [
        " ".join(y.hex() for y in _exact_error_functions(x)) for x in values
    ]


def _unary_corpus(rng: random.Random) -> dict[str, list[float]]:
    def uniform(low: float, high: float, count: int) -> list[float]:
        return [rng.uniform(low, high) for _ in range(count)]

    def wide(low: int, high: int, count: int) -> list[float]:
        return [
            math.ldexp(rng.uniform(0.5, 1.0), rng.randrange(low, high))
            for _ in range(count)
        ]

    logarithm = (
        wide(-1073, 1024, 1500)
        + [1.0 + x for x in uniform(-0.3, 0.3, 500)]
        + [1.0 + x for x in uniform(-1e-9, 1e-9, 200)]
    )
    return {
        "exp": uniform(-745.1, 709.7, 1500) + uniform(-1.0, 1.0, 500)
        + uniform(-745.1, -708.4, 300) + uniform(-1e-12, 1e-12, 100),
        "exp2": uniform(-1074.9, 1023.9, 1500) + uniform(-1.0, 1.0, 500)
        + uniform(-1074.9, -1022.0, 300),
        "expm1": uniform(-40.0, 709.7, 1000) + uniform(-1.0, 1.0, 500)
        + [x for x in wide(-40, -1, 500)] + [-x for x in wide(-40, -1, 300)],
        "log": logarithm,
        "log2": logarithm,
        "log10": logarithm,
        "log1p": uniform(-0.999, 4.0, 1000) + [x for x in wide(-40, -1, 500)]
        + [-x for x in wide(-40, -1, 300)] + wide(0, 1024, 500),
    }


@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64" else "owned in-process loader requires Darwin arm64; the compiled-program test covers other hosts")
def test_owned_exponentials_and_logarithms_round_correctly(tmp_path: Path) -> None:
    memory, symbols, fn, _errno, _errno_set = _native_math_functions(tmp_path)
    for name in ("exp2", "expm1", "log1p"):
        function = ctypes.CFUNCTYPE(ctypes.c_double, ctypes.c_double)(
            symbols["_" + name]
        )
        function._pcc_owned_memory = memory
        fn[name] = function

    for corpus, pairs in _pow_corpus().items():
        inexact = 0
        for x, y in pairs:
            got = fn["pow"](x, y)
            exact = _exact_pow(x, y)
            assert got.hex() == float(exact).hex(), (corpus, x.hex(), y.hex(), got.hex())
            assert _ulp_distance(got, math.pow(x, y)) <= 1, (corpus, x.hex(), y.hex())
            inexact += Decimal(got) != exact
        assert inexact > len(pairs) // 2, corpus

    # An integer power of an integer is exact whenever it is representable,
    # and its sign follows the exponent's parity.
    representable = 0
    for x, y in EXACT_POWERS:
        got = fn["pow"](x, y)
        exact = _exact_pow(x, y)
        representable += Decimal(float(exact)) == exact
        assert got.hex() == float(exact).hex(), (x, y, got.hex())
    assert representable > 400
    for x, y, exact in _dyadic_powers():
        got = fn["pow"](x, y)
        assert got.hex() == _rounded(exact).hex(), (x.hex(), y, got.hex())

    for name, values in _unary_corpus(random.Random(7)).items():
        for value in values:
            got = fn[name](value)
            assert got.hex() == float(_exact(name, value)).hex(), (name, value.hex(), got.hex())
    for power in range(-1074, 1024):
        assert fn["log2"](math.ldexp(1.0, power)) == float(power)
        assert fn["exp2"](float(power)) == math.ldexp(1.0, power)
    for power in range(-22, 23):
        assert fn["log10"](10.0 ** power) == math.log10(10.0 ** power)


PROGRAM_PAIRS = [
    (2.0, 10.0), (10.0, 22.0), (10.0, -5.0), (-2.0, 3.0), (-3.0, -7.0),
    (10.0, 2.5), (1.0001, 10000.0), (0.9999, 123456.0), (2.0, 0.5),
    (7.0, 1.0 / 3.0), (1e300, 1.01), (1e-300, 0.99), (0.5, 1074.0),
    (0.3, 600.0), (1.5, 1700.25), (3.0, -640.5), (1.0 + 2.0 ** -40, 2.0 ** 41),
    (123.456, 7.89), (0.001, -97.0), (1.7976931348623157e308, 0.999),
]
PROGRAM_VALUES = [
    0.1, 0.5, 1.0, 2.0, 3.0, 10.0, 1e-5, 1e22, 1e300, 5e-324, 2.0 ** -1022,
    0.9999999, 1.0000001, 700.0, 123.456, 1000.0, 0.7071067811865476,
]


def program() -> str:
    return f"""import math


def main() -> None:
    for x, y in {PROGRAM_PAIRS!r}:
        print("pow", math.pow(x, y).hex(), (x ** y).hex())
    for value in {PROGRAM_VALUES!r}:
        print("log", math.log(value).hex(), math.log2(value).hex(), math.log10(value).hex())
        if value < 709.0:
            print("exp", math.exp(value).hex(), math.exp(-value).hex())


main()
"""


def expected_lines() -> list[tuple[str, list[float], list[Decimal]]]:
    lines = []
    for x, y in PROGRAM_PAIRS:
        exact = _exact_pow(x, y)
        lines.append(("pow", [math.pow(x, y), x ** y], [exact, exact]))
    for value in PROGRAM_VALUES:
        names = ("log", "log2", "log10")
        lines.append((
            "log",
            [getattr(math, name)(value) for name in names],
            [_exact(name, value) for name in names],
        ))
        if value < 709.0:
            lines.append((
                "exp",
                [math.exp(value), math.exp(-value)],
                [_exact("exp", value), _exact("exp", -value)],
            ))
    return lines


@pytest.mark.pcc_gate(probe="self_backend")
def test_compiled_pow_and_logarithms_match_cpython_hex(tmp_path: Path) -> None:
    source = tmp_path / "owned_libm_accuracy.py"
    source.write_text(program(), encoding="utf-8")
    output = _run_pcc(source, tmp_path).splitlines()
    expected = expected_lines()
    assert len(output) == len(expected), output
    # Correctly rounded, and within an ulp of the host libm CPython calls.
    for line, (kind, values, exact) in zip(output, expected):
        fields = line.split()
        assert fields[0] == kind, (line, kind)
        assert fields[1:] == [float(value).hex() for value in exact], line
        for field, wanted in zip(fields[1:], values):
            assert _ulp_distance(float.fromhex(field), wanted) <= 1, (line, wanted.hex())
    # log2 of a power of two and log10 of a power of ten are exact.
    log_lines = [line.split() for line in output if line.startswith("log ")]
    by_value = dict(zip(PROGRAM_VALUES, log_lines))
    assert by_value[1.0][1:] == ["0x0.0p+0"] * 3
    assert by_value[2.0 ** -1022][2] == (-1022.0).hex()
    assert by_value[10.0][3] == "0x1.0000000000000p+0"
    assert by_value[1e22][3] == (22.0).hex()
