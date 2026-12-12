"""The math module: the real-number protocol, rounding hooks and its functions.

CPython's math functions take their arguments through the real-number
protocol (Library Reference "math -- Mathematical functions"; Language
Reference 3.3.8, "Emulating numeric types"): an exact float, int or bool is
used as it is, any other object through ``__float__`` and then
``__index__``, and anything else raises TypeError "must be real number, not
T". ``floor``, ``ceil`` and ``trunc`` call ``__floor__``, ``__ceil__`` and
``__trunc__``. Domain errors are ValueError, overflow is OverflowError, and
``float(10**400)`` overflows instead of becoming inf.

pcc's compiled provider, pcc/stdlib/math.py, implements every function of
the module with these rules: isclose, hypot, fsum, lcm, comb, perm, ldexp,
frexp, nextafter (with ``steps``), ulp, remainder, cbrt, exp2, log1p,
expm1, erf, erfc, gamma, lgamma, the inverse and hyperbolic trigonometric
functions, dist and sumprod among them. The first program calls each
function on ints, floats, bools, int and float subclass instances,
``__float__`` and ``__index__`` objects, non-numbers and the edge values
(inf, nan, -0.0, subnormals, huge ints). Transcendental results print with
12 significant digits: the owned libm and the platform's differ in the last
bits.

A module compiled with ``--python-library`` has no provider binding. There
the compiler lowers math.floor, ceil, trunc, sqrt, pow, copysign, isnan,
isinf, isfinite, gcd, factorial and isqrt inline for static float, int and
bool operands, with CPython's results and errors, and declines every other
operand. The second test links such a library into a program and compares
its results with CPython's.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from tests.python.test_text_type_members import REPO_ROOT, _run_cpython, _run_pcc


PROGRAM = '''\
import math
from math import floor, gcd, sqrt


class Real:
    def __init__(self, v):
        self.v = v

    def __float__(self):
        return self.v


class Index:
    def __init__(self, v):
        self.v = v

    def __index__(self):
        return self.v


class BadFloat:
    def __float__(self):
        return "x"


class F(float):
    pass


class I(int):
    pass


class Rounder:
    def __floor__(self):
        return "floor!"

    def __ceil__(self):
        return "ceil!"

    def __trunc__(self):
        return "trunc!"


def num(v):
    if type(v) is float:
        if v != v or v == 0.0 or v == math.inf or v == -math.inf:
            return repr(v)
        return "%.12g" % v
    if type(v) is tuple:
        return "(" + ", ".join([num(x) for x in v]) + ")"
    if type(v) is list:
        return "[" + ", ".join([num(x) for x in v]) + "]"
    return repr(v)


def show(label, fn):
    try:
        value = fn()
        print(label, type(value).__name__, num(value))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


VALUES = (0, 1, -1, 2, 0.5, -0.5, 0.0, -0.0, 3.75, -2.5, 1e308, 5e-324, math.inf, -math.inf, math.nan,
          F(2.0), I(3), True, Real(0.25), Index(2), 10 ** 400, "1", None, BadFloat())
UNARY = ("sqrt", "exp", "exp2", "expm1", "log", "log2", "log10", "log1p", "sin", "cos", "tan",
         "asin", "acos", "atan", "sinh", "cosh", "tanh", "asinh", "acosh", "atanh", "cbrt",
         "erf", "erfc", "gamma", "lgamma", "fabs", "degrees", "radians", "isnan", "isinf",
         "isfinite", "floor", "ceil", "trunc", "modf", "frexp", "ulp")


def local_rounding(v):
    a = math.floor(v)
    b = math.ceil(v)
    c = math.trunc(v)
    return a, b, c


def local_alias(v):
    a = floor(v)
    return a


def big_local(x: float):
    a = math.floor(x)
    b = a + 1
    return b - 10 ** 300


def typed_root(v) -> float:
    r = math.sqrt(v)
    return r + sqrt(v)


def gcd_local(a: int, b: int):
    g = math.gcd(a, b)
    return g + gcd(a, b)


def main():
    for name in UNARY:
        fn = getattr(math, name)
        for value in VALUES:
            show(name + "(" + repr(value)[:24] + ")", lambda: fn(value))
    show("floor F", lambda: math.floor(F(-2.5)))
    show("floor I", lambda: math.floor(I(7)))
    show("floor hook", lambda: math.floor(Rounder()))
    show("ceil hook", lambda: math.ceil(Rounder()))
    show("trunc hook", lambda: math.trunc(Rounder()))
    show("trunc object", lambda: math.trunc(object()))
    show("trunc real", lambda: math.trunc(Real(2.5)))
    show("floor big", lambda: math.floor(1e300))
    show("ceil big", lambda: math.ceil(-1e300))
    show("trunc big", lambda: math.trunc(2.0 ** 80))
    show("floor bool", lambda: math.floor(True))
    show("gamma ints", lambda: [math.gamma(n) for n in (1, 2, 5, 10, 23, 30)])
    show("gamma half", lambda: math.gamma(0.5) ** 2)
    show("gamma neg", lambda: math.gamma(-1.5))
    show("gamma big", lambda: math.gamma(171.5))
    show("gamma huge", lambda: math.gamma(200))
    show("gamma tiny", lambda: math.gamma(1e-320))
    show("gamma far", lambda: math.gamma(-250.5))
    show("lgamma big", lambda: math.lgamma(1e308))
    show("lgamma neg", lambda: math.lgamma(-0.5))
    show("lgamma 1e10", lambda: math.lgamma(1e10))
    show("erf small", lambda: [math.erf(v) for v in (0.1, 1.0, 1.4, 1.6, 3.0, 6.0, -2.0)])
    show("erfc tail", lambda: [math.erfc(v) for v in (0.1, 2.0, 5.0, 10.0, 25.0, 40.0, -3.0)])
    show("log base", lambda: math.log(8, 2))
    show("log base frac", lambda: math.log(2, 8))
    show("log big base", lambda: math.log(10 ** 400, 10))
    show("log10 big", lambda: math.log10(10 ** 400))
    show("log2 big", lambda: math.log2(2 ** 2000))
    show("log big", lambda: math.log(10 ** 400))
    show("log neg big", lambda: math.log(-(10 ** 400)))
    show("log base one", lambda: math.log(10, 1))
    show("log base zero", lambda: math.log(10, 0))
    show("log base nan", lambda: math.log(math.nan, 2))
    show("log base str", lambda: math.log(10, "2"))
    show("log int one", lambda: math.log(1))
    for x, y in ((2, 3), (2, 0.5), (-2, 3), (-8, 1 / 3), (0.0, -1), (-0.0, -1), (0.0, -math.inf),
                 (math.inf, -1), (-math.inf, 3), (-math.inf, 2), (math.nan, 0), (1, math.nan),
                 (2, 1024), (0.5, math.inf), (2, -math.inf), (-1, math.inf), ("2", 1)):
        show("pow" + repr((x, y)), lambda: math.pow(x, y))
    for x, y in ((7, 2), (-7, 2), (7.5, -2), (1, 0), (1, math.inf), (math.inf, 1), (math.nan, 1),
                 (math.inf, math.inf), (-0.0, 1), (5, math.nan)):
        show("fmod" + repr((x, y)), lambda: math.fmod(x, y))
        show("remainder" + repr((x, y)), lambda: math.remainder(x, y))
    for x, y in ((7, 2), (5, 2), (-5, 2), (6, 4), (-6, 4), (1e308, 3), (3, 1e-300)):
        show("remainder" + repr((x, y)), lambda: math.remainder(x, y))
    for y, x in ((0.0, -0.0), (-0.0, -0.0), (math.inf, math.inf), (math.inf, -math.inf),
                 (-math.inf, 1), (1, math.inf), (1, -math.inf), (math.nan, 1), (1, 2), (-1, -2)):
        show("atan2" + repr((y, x)), lambda: math.atan2(y, x))
    for x, y in ((1, -0.0), (-1.5, 2), (math.inf, -1), (math.nan, -1), (0.0, -math.nan)):
        show("copysign" + repr((x, y)), lambda: math.copysign(x, y))
    show("hypot none", lambda: math.hypot())
    show("hypot one", lambda: math.hypot(-3))
    show("hypot two", lambda: math.hypot(3, 4))
    show("hypot three", lambda: math.hypot(3, 4, 12))
    show("hypot inf nan", lambda: math.hypot(math.inf, math.nan))
    show("hypot nan", lambda: math.hypot(math.nan, 1))
    show("hypot big", lambda: math.hypot(1e308, 1e308))
    show("hypot tiny", lambda: math.hypot(1e-320, 1e-320))
    show("hypot mixed", lambda: math.hypot(F(1.5), I(2), True, Real(0.5)))
    show("hypot exact", lambda: math.hypot(0.1, 0.2, 0.3))
    show("hypot str", lambda: math.hypot(1, "x"))
    show("dist", lambda: math.dist((0, 0), (3, 4)))
    show("dist list", lambda: math.dist([1.5, 2.5, -1], [0.5, 0.5, 1]))
    show("dist big", lambda: math.dist((1e308, 0), (-1e308, 0)))
    show("dist dims", lambda: math.dist((1, 2), (1,)))
    show("dist int", lambda: math.dist(1, 2))
    show("dist str", lambda: math.dist(("a",), (1,)))
    show("dist gen", lambda: math.dist((x for x in (1, 2)), [4, 6]))
    for x, i in ((1.0, 10), (1.0, -1075), (1.0, -1074), (math.inf, -10000), (0.0, 10 ** 100),
                 (1.0, 10 ** 100), (1.0, -(10 ** 100)), (1.5, 2.0), (1, True), (3, Index(1)),
                 (-0.0, 5), (math.nan, 1), (1e308, 10), ("1", 1), (0.75, I(2))):
        show("ldexp" + repr((x, i))[:30], lambda: math.ldexp(x, i))
    for x, y in ((1, 2), (0.0, -1), (1, 1), (1.0, math.inf), (math.inf, 0), (-0.0, 0.0),
                 (5e-324, 0), (math.nan, 1), (1, math.nan)):
        show("nextafter" + repr((x, y)), lambda: math.nextafter(x, y))
    show("nextafter steps", lambda: math.nextafter(1.0, 2.0, steps=3))
    show("nextafter steps zero", lambda: math.nextafter(1.0, 2.0, steps=0))
    show("nextafter steps neg", lambda: math.nextafter(1.0, 2.0, steps=-1))
    show("nextafter steps past", lambda: math.nextafter(1.0, 1.0000000000000004, steps=10))
    show("nextafter steps cross", lambda: math.nextafter(5e-324, -1.0, steps=3))
    show("nextafter steps huge", lambda: math.nextafter(0.0, math.inf, steps=10 ** 30))
    show("nextafter steps down", lambda: math.nextafter(-1.0, -2.0, steps=2))
    show("nextafter steps wide", lambda: math.nextafter(1e300, -1e300, steps=3))
    show("nextafter steps far", lambda: math.nextafter(-1e300, 1e300, steps=2 ** 63))
    show("nextafter steps float", lambda: math.nextafter(1.0, 2.0, steps=1.5))
    for a, b in ((1.0, 1.0 + 1e-10), (1.0, 1.1), (0.0, 1e-12), (math.inf, math.inf),
                 (math.inf, -math.inf), (math.nan, math.nan), (1e-300, 2e-300)):
        show("isclose" + repr((a, b)), lambda: math.isclose(a, b))
    show("isclose abs", lambda: math.isclose(0.0, 1e-12, abs_tol=1e-9))
    show("isclose rel", lambda: math.isclose(100, 101, rel_tol=0.01))
    show("isclose neg tol", lambda: math.isclose(1, 1, rel_tol=-1))
    show("isclose str", lambda: math.isclose("a", 1))
    show("fsum", lambda: math.fsum([0.1] * 10))
    show("fsum exact", lambda: math.fsum([1e100, 1.0, -1e100, 1e-100, 1e50, -1.0, -1e50]))
    show("fsum half even", lambda: math.fsum([1e-16, 1, 1e16]))
    show("fsum ints", lambda: math.fsum([1, 2, I(3), True, F(0.5), Real(0.25), Index(4)]))
    show("fsum empty", lambda: math.fsum([]))
    show("fsum inf", lambda: math.fsum([math.inf, 1.0, math.inf]))
    show("fsum infs", lambda: math.fsum([math.inf, -math.inf]))
    show("fsum nan", lambda: math.fsum([1.0, math.nan, math.inf]))
    show("fsum overflow", lambda: math.fsum([1e308, 1e308]))
    show("fsum cancel", lambda: math.fsum([1e308, 1e308, -1e308]))
    show("fsum gen", lambda: math.fsum(x / 10 for x in range(1, 11)))
    show("fsum str", lambda: math.fsum([1, "a"]))
    show("fsum neg zero", lambda: math.fsum([-0.0, -0.0]))
    show("fsum big int", lambda: math.fsum([10 ** 400]))
    show("sumprod ints", lambda: math.sumprod([1, 2, 3], [4, 5, 6]))
    show("sumprod big", lambda: math.sumprod([10 ** 20, 2], [10 ** 20, 3]))
    show("sumprod floats", lambda: math.sumprod([0.1, 0.2, 0.3], [10, 20, 30]))
    show("sumprod exact", lambda: math.sumprod([1e100, 1.0, -1e100], [1.0, 1.0, 1.0]))
    show("sumprod mixed", lambda: math.sumprod([1, 2.5, F(1.5), True], [3, 2, 2, 4]))
    show("sumprod frac", lambda: math.sumprod([I(2), 3], [Index(0) and 1, 4]))
    show("sumprod length", lambda: math.sumprod([1, 2], [1]))
    show("sumprod empty", lambda: math.sumprod([], []))
    show("sumprod inf", lambda: math.sumprod([math.inf, 1.0], [1.0, 2.0]))
    show("sumprod str", lambda: math.sumprod(["a", "b"], [2, 3]))
    show("sumprod overflow", lambda: math.sumprod([1e308, 1e308], [10.0, -10.0]))
    for n, k in ((5, 2), (10, 0), (10, 10), (3, 5), (100, 50), (True, True), (I(6), Index(3))):
        show("comb" + repr((n, k))[:24], lambda: math.comb(n, k))
        show("perm" + repr((n, k))[:24], lambda: math.perm(n, k))
    for n, k in ((-1, 2), (3, -1), (1.0, 2), (3, "1")):
        show("comb" + repr((n, k)), lambda: math.comb(n, k))
        show("perm" + repr((n, k)), lambda: math.perm(n, k))
    show("perm one", lambda: math.perm(5))
    show("perm neg one", lambda: math.perm(-1))
    show("gcd", lambda: (math.gcd(), math.gcd(12), math.gcd(-12, 18), math.gcd(0, 0), math.gcd(12, 18, 27)))
    show("gcd big", lambda: math.gcd(2 ** 100, 6 ** 40))
    show("gcd float", lambda: math.gcd(1.5))
    show("gcd index", lambda: math.gcd(Index(12), I(8), True))
    show("lcm", lambda: (math.lcm(), math.lcm(4), math.lcm(4, 6), math.lcm(-4, 6), math.lcm(4, 0), math.lcm(2, 3, 4)))
    show("lcm big", lambda: math.lcm(2 ** 70, 3 ** 40))
    show("lcm str", lambda: math.lcm(2, "x"))
    show("factorial", lambda: (math.factorial(0), math.factorial(5), math.factorial(25), math.factorial(True)))
    show("factorial neg", lambda: math.factorial(-1))
    show("factorial float", lambda: math.factorial(5.0))
    show("factorial index", lambda: math.factorial(Index(4)))
    show("isqrt", lambda: (math.isqrt(0), math.isqrt(15), math.isqrt(16), math.isqrt(10 ** 40 + 1)))
    show("isqrt neg", lambda: math.isqrt(-1))
    show("isqrt float", lambda: math.isqrt(4.0))
    show("isqrt index", lambda: math.isqrt(Index(17)))
    show("prod", lambda: (math.prod([]), math.prod([2, 3, 4]), math.prod([0.5, 4]), math.prod(range(1, 30))))
    show("prod start", lambda: math.prod([2, 3], start=5))
    show("prod start float", lambda: math.prod([2, 3], start=0.5))
    show("prod str", lambda: math.prod([2, "ab"]))
    show("prod bools", lambda: math.prod([True, True]))
    show("modf", lambda: (math.modf(3.75), math.modf(-2.5), math.modf(1e300), math.modf(7)))
    show("frexp", lambda: (math.frexp(8.0), math.frexp(-0.375), math.frexp(5e-324), math.frexp(1e308)))
    show("constants", lambda: (math.pi, math.e, math.tau, math.inf, -math.inf))
    show("nan constant", lambda: math.nan != math.nan)
    show("local hook", lambda: local_rounding(Rounder()))
    show("local float", lambda: local_rounding(-2.5))
    show("local alias", lambda: local_alias(Rounder()))
    show("local big", lambda: big_local(1e300) > 0)
    show("local root", lambda: typed_root(Real(0.25)))
    show("local gcd", lambda: gcd_local(2 ** 100, 2 ** 80))


main()
'''


LIBRARY = '''\
import math
from math import ceil, floor, sqrt, trunc


def rounding(x: float):
    return math.floor(x), math.ceil(x), math.trunc(x), floor(x), ceil(x), trunc(x)


def rounding_sum(x: float) -> int:
    return math.floor(x) + math.ceil(x) + trunc(x)


def rounding_local(x: float):
    a = math.floor(x)
    return a


def rounding_int(n: int):
    return math.floor(n), ceil(n), math.trunc(n)


def roots(x: float, n: int, b: bool) -> float:
    return math.sqrt(x) + sqrt(n) + math.sqrt(b)


def power(x: float, y: float) -> float:
    return math.pow(x, y)


def checks(x: float, n: int):
    return math.isnan(x), math.isinf(n), math.isfinite(x), math.copysign(n, x)


def counts(a: int, b: int):
    return math.gcd(a, b), math.factorial(a), math.isqrt(b)


def dyn_floor(v):
    return math.floor(v)
'''


DRIVER_BODY = '''\


def call(which, a, b):
    if which == "rounding":
        return rounding(a)
    if which == "sum":
        return rounding_sum(a)
    if which == "local":
        return rounding_local(a)
    if which == "rounding int":
        return rounding_int(a)
    if which == "roots":
        return roots(a, b, True)
    if which == "power":
        return power(a, b)
    if which == "checks":
        return checks(a, b)
    return counts(a, b)


def show(which, a, b):
    label = which + " " + repr((a, b))
    try:
        value = call(which, a, b)
        print(label, type(value).__name__, repr(value))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


def main():
    for x in (2.5, -2.5, -0.0, 1e19, 1e300, -1e300, 2.0 ** 63, float("inf"), float("-inf"), float("nan")):
        show("rounding", x, 0)
        show("sum", x, 0)
        show("local", x, 0)
    for n in (7, -7, 2 ** 62):
        show("rounding int", n, 0)
    for x, n in ((6.25, 4), (-2.5, 4), (-0.0, 0), (float("nan"), 1), (4.0, -1), (4.0, 10 ** 400)):
        show("roots", x, n)
    for x, y in ((2.0, 10.0), (-8.0, 1.0 / 3.0), (0.0, -1.0), (2.0, 1024.0), (-2.0, 3.0),
                 (float("nan"), 0.0), (1.0, float("nan")), (float("inf"), -1.0),
                 (0.5, float("inf")), (2.0, -1080.0), (-0.0, -3.0)):
        show("power", x, y)
    for x, n in ((1.5, -3), (float("nan"), 3), (float("-inf"), 10 ** 400)):
        show("checks", x, n)
    for a, b in ((12, 18), (5, 17), (-3, 4), (4, -1)):
        show("counts", a, b)


main()
'''


DRIVER_EXTERNS = '''\
from pcc.extern import extern, c_bool, c_double, c_obj

rounding = extern("user_mathlib_rounding", (c_double,), c_obj)
rounding_sum = extern("user_mathlib_rounding_sum", (c_double,), c_obj)
rounding_local = extern("user_mathlib_rounding_local", (c_double,), c_obj)
rounding_int = extern("user_mathlib_rounding_int", (c_obj,), c_obj)
roots = extern("user_mathlib_roots", (c_double, c_obj, c_bool), c_double)
power = extern("user_mathlib_power", (c_double, c_double), c_double)
checks = extern("user_mathlib_checks", (c_double, c_obj), c_obj)
counts = extern("user_mathlib_counts", (c_obj, c_obj), c_obj)
'''


DRIVER_IMPORTS = (
    "from mathlib import (checks, counts, power, roots, rounding, rounding_int,\n"
    "                     rounding_local, rounding_sum)\n"
)


@pytest.mark.pcc_gate(probe="self_backend")
def test_math_module_matches_cpython(tmp_path: Path):
    source = tmp_path / "math_module_protocol.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "sqrt(-1) ValueError expected a nonnegative input, got -1.0" in expected
    assert "sqrt('1') TypeError must be real number, not str" in expected
    assert "sqrt(<__main__.BadFloat objec) TypeError BadFloat.__float__() must return a float, not str" in expected
    assert "sqrt(<__main__.Index object a) float 1.41421356237" in expected
    assert "exp(1e+308) OverflowError math range error" in expected
    assert "floor(nan) ValueError cannot convert float NaN to integer" in expected
    assert "trunc object TypeError type object doesn't define __trunc__ method" in expected
    assert "fsum overflow OverflowError intermediate overflow in fsum" in expected
    assert "nextafter steps huge float inf" in expected
    assert "local hook tuple ('floor!', 'ceil!', 'trunc!')" in expected
    assert _run_pcc(source, tmp_path) == expected


def _function_body(ir_text: str, name: str) -> str:
    match = re.search(
        r"^define[^\n]*@" + re.escape(name) + r"\([^\n]*\{\n(.*?)^\}",
        ir_text,
        re.M | re.S,
    )
    assert match is not None, name
    return match[1]


@pytest.mark.pcc_gate(probe="self_backend")
def test_python_library_inline_math_matches_cpython(tmp_path: Path):
    library = tmp_path / "mathlib.py"
    library.write_text(LIBRARY, encoding="utf-8")
    reference = tmp_path / "reference.py"
    reference.write_text(DRIVER_IMPORTS + DRIVER_BODY, encoding="utf-8")
    expected = _run_cpython(reference)
    assert "sum (1e+19, 0) int 30000000000000000000" in expected
    assert "roots (-2.5, 4) ValueError expected a nonnegative input, got -2.5" in expected
    assert "power (2.0, 1024.0) OverflowError math range error" in expected

    ir_path = tmp_path / "mathlib.ll"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--python-library", "--backend", "self",
         "--emit-llvm", "-o", str(ir_path), str(library)],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=600,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    ir_text = ir_path.read_text(encoding="utf-8")
    # Without a provider binding a dyn operand is not converted inline:
    # __floor__ and __float__ belong to the provider.
    dyn_body = _function_body(ir_text, "user_mathlib_dyn_floor")
    assert "fptosi" not in dyn_body and "@llvm.floor.f64" not in dyn_body
    assert "@py_raise_value_error_float(" in _function_body(ir_text, "user_mathlib_roots")
    triple = re.search(r'^target triple = "([^"]+)"', ir_text, re.M)[1]
    obj = tmp_path / "mathlib.o"
    obj.write_bytes(emit_owned_object(ir_text, triple))

    driver = tmp_path / "math_inline_driver.py"
    driver.write_text(DRIVER_EXTERNS + DRIVER_BODY, encoding="utf-8")
    binary = tmp_path / "math_inline_driver.exe"
    link = subprocess.run(
        [sys.executable, "-m", "pcc", "--ir-scaffold=on", "--backend", "self",
         str(driver), "--link-arg=" + str(obj), "-o", str(binary)],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=1800,
    )
    assert link.returncode == 0, link.stdout + link.stderr
    run = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=str(tmp_path),
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert run.stdout == expected
