"""pcc/stdlib/fractions.py against CPython's fractions module.

Python Library Reference, ``fractions`` (Rational numbers): the Fraction
constructor forms (ints, Rationals, floats, as_integer_ratio objects and
numeric strings), the arithmetic and comparison operators with int, float
and complex operands, hash equality with the equal int and float, the
from_* constructors, limit_denominator, round and the general and
float-style format specifications. The port replaces CPython's source for
pcc-native programs (pcc's own Go frontend keeps exact untyped constants
in Fractions), so every result, and every exception's type and message,
must equal CPython's.

The first tests run the port's source under the host CPython beside the
real module over generated operands; the last compiles a program that
imports ``fractions`` with pcc's self backend and compares its output with
CPython running the same program.
"""
from __future__ import annotations

import copy
import fractions
import importlib.util
import math
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

_PORT_PATH = Path(__file__).resolve().parents[2] / "pcc" / "stdlib" / "fractions.py"


def _load_port():
    spec = importlib.util.spec_from_file_location("pcc_port_fractions", _PORT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PORT = _load_port()
F = PORT.Fraction
C = fractions.Fraction


def _shape(value):
    """A comparable description of a result from either implementation."""
    if isinstance(value, (F, C)):
        return ("Fraction", type(value).__name__, value.numerator, value.denominator)
    if isinstance(value, tuple):
        return ("tuple",) + tuple(_shape(item) for item in value)
    if isinstance(value, (float, complex)):
        return (type(value).__name__, repr(value))
    return (type(value).__name__, value)


def _outcome(thunk):
    try:
        return ("ok", _shape(thunk()))
    except Exception as error:  # noqa: BLE001 - the exception is the result
        return ("raise", type(error).__name__, str(error))


def _same(port_thunk, cpython_thunk, label):
    assert _outcome(port_thunk) == _outcome(cpython_thunk), label


INTS = [0, 1, -1, 2, -3, 7, 10, -12, 2**61 - 1, 2**61, -(2**64) + 5, 10**30 + 7]
FLOATS = [0.0, -0.0, 0.5, -1.25, 1e-300, 3.141592653589793, 2.0**70,
          float("inf"), float("-inf"), float("nan")]
COMPLEXES = [complex(1, 0), complex(0.5, -2.0), complex(0, 0)]


def _pairs(rng, count):
    choices = INTS + [rng.randint(-10**25, 10**25) for _ in range(6)]
    result = []
    for _ in range(count):
        top = rng.choice(choices)
        bottom = rng.choice([value for value in choices if value != 0])
        result.append((top, bottom))
    return result


STRINGS = [
    "0", "-0", "+5", "3/4", " 3/4 ", "-35/4", "3 / 4", "3/ 4", "1.5", "-2.30",
    ".5", "5.", "1e3", "1E-3", "-47e-2", "1.5e+2", "1_000", "1_000.000_1",
    "1_000/3_0", "\t\n 7 \r", "1.e5", "١٢", "1/0", "-1/0",
    "", " ", ".", "e5", "1e", "1_", "_1", "1__0", "1/-2", "+-1", "1/2/3",
    "1.5/2", "1/2.0", "abc", "0x10", "1 2", "1e5.0", "3/0e1", "١/٢",
]
FORMAT_SPECS = [
    "", "10", "<10", ">10", "^11", "=10", "*^12", "+", " ", "-", "#", "+#",
    ",", "_", "20,", "0", "f", ".2f", "+.3f", "e", ".3e", "E", "g", ".10g",
    "G", "%", ".1%", "10.3f", "<12.2f", "*>15.4e", "015.3f", "=+12.2f",
    "0=12.2f", ",.2f", "_.2f", "020,.2f", ".5_f", ".7,e", "z.1f", "z.0f",
    "#.0f", "#g", "#.3g", ".0e", ".0g", "x", "10x", "05", "<05.2f", ".f",
    ".,f", "0^10.2f",
]


def test_construction_matches_cpython():
    rng = random.Random(11)
    for value in INTS + FLOATS + [True, False]:
        _same(lambda: F(value), lambda: C(value), ("one", value))
    for top, bottom in _pairs(rng, 200) + [(True, 2), (3, False), (F(1, 2), 3)]:
        port_top = F(top.numerator, top.denominator) if isinstance(top, F) else top
        cpython_top = C(top.numerator, top.denominator) if isinstance(top, F) else top
        _same(lambda: F(port_top, bottom), lambda: C(cpython_top, bottom), ("pair", top, bottom))
    for text in STRINGS:
        _same(lambda: F(text), lambda: C(text), ("string", text))
    for bad in ([1], None, "1" * 0 + "x", 1.5j):
        _same(lambda: F(bad), lambda: C(bad), ("bad", bad))
    _same(lambda: F(1, 2.0), lambda: C(1, 2.0), "float denominator")
    _same(lambda: F(F(3, 4)), lambda: C(C(3, 4)), "fraction")
    _same(lambda: F(F(1, 7), F(2, 3)), lambda: C(C(1, 7), C(2, 3)), "fraction pair")
    _same(lambda: F.from_float(0.3), lambda: C.from_float(0.3), "from_float")
    _same(lambda: F.from_float(7), lambda: C.from_float(7), "from_float int")
    _same(lambda: F.from_float("x"), lambda: C.from_float("x"), "from_float str")
    _same(lambda: F.from_number(2.5), lambda: C.from_number(2.5), "from_number")
    _same(lambda: F.from_number(9), lambda: C.from_number(9), "from_number int")
    _same(lambda: F.from_number("1"), lambda: C.from_number("1"), "from_number str")
    _same(lambda: F.from_decimal(4), lambda: C.from_decimal(4), "from_decimal int")
    _same(lambda: F.from_decimal(1.5), lambda: C.from_decimal(1.5), "from_decimal float")
    _same(lambda: F(float("inf")), lambda: C(float("inf")), "inf")
    _same(lambda: F(float("nan")), lambda: C(float("nan")), "nan")


def _huge_exponent(value):
    return isinstance(value, (int, F)) and abs(value) > 64


def test_arithmetic_matches_cpython():
    rng = random.Random(7)
    pairs = _pairs(rng, 120)
    operators = (
        ("+", lambda a, b: a + b), ("-", lambda a, b: a - b), ("*", lambda a, b: a * b),
        ("/", lambda a, b: a / b), ("//", lambda a, b: a // b), ("%", lambda a, b: a % b),
        ("divmod", divmod), ("**", lambda a, b: a ** b),
    )
    for index, (top, bottom) in enumerate(pairs):
        port, cpython = F(top, bottom), C(top, bottom)
        top2, bottom2 = pairs[(index * 7 + 3) % len(pairs)]
        others = [(F(top2, bottom2), C(top2, bottom2)), (top2, top2), (True, True)]
        others += [(value, value) for value in (rng.choice(FLOATS), rng.choice(COMPLEXES))]
        others += [(rng.randint(-6, 6), None), ("x", "x"), (None, None)]
        for name, operator in operators:
            for port_other, cpython_other in others:
                if cpython_other is None and port_other is not None:
                    cpython_other = port_other
                # An exact power with a huge exponent does not finish.
                if not (name == "**" and _huge_exponent(port_other)):
                    _same(lambda: operator(port, port_other),
                          lambda: operator(cpython, cpython_other),
                          (name, top, bottom, port_other))
                if not (name == "**" and _huge_exponent(port)):
                    _same(lambda: operator(port_other, port),
                          lambda: operator(cpython_other, cpython),
                          ("reflected", name, top, bottom, port_other))
        _same(lambda: port ** F(1, 2), lambda: cpython ** C(1, 2), ("sqrt", top, bottom))
        _same(lambda: 2 ** F(top % 5, 1), lambda: 2 ** C(top % 5, 1), ("rpow", top))
        _same(lambda: 2 ** F(-3, 2), lambda: 2 ** C(-3, 2), "rpow fractional")
        _same(lambda: F(-3, 2) ** -3, lambda: C(-3, 2) ** -3, "negative base")
        _same(lambda: F(0) ** -1, lambda: C(0) ** -1, "zero power")
        _same(lambda: pow(port, 2, 5), lambda: pow(cpython, 2, 5), "three-argument pow")
        for unary in (lambda a: -a, lambda a: +a, abs, int, float, complex, math.floor,
                      math.ceil, math.trunc, round, bool, hash, str, repr,
                      lambda a: round(a, 2), lambda a: round(a, -1), lambda a: round(a, 0),
                      lambda a: a.limit_denominator(10), lambda a: a.limit_denominator(1),
                      lambda a: a.limit_denominator(0), lambda a: a.is_integer(),
                      lambda a: a.as_integer_ratio(), lambda a: a.real, lambda a: a.imag,
                      lambda a: a.conjugate(), copy.copy, copy.deepcopy):
            _same(lambda: unary(port), lambda: unary(cpython), ("unary", top, bottom))


def test_comparisons_and_hash_match_cpython():
    rng = random.Random(3)
    for top, bottom in _pairs(rng, 150) + [(1, 2), (5, 1), (-3, 4)]:
        port, cpython = F(top, bottom), C(top, bottom)
        others = [(F(top, bottom), C(top, bottom)), (top // bottom, top // bottom)]
        others += [(value, value) for value in FLOATS + COMPLEXES + [top / bottom, "x", None]]
        for port_other, cpython_other in others:
            for name in ("==", "!=", "<", "<=", ">", ">="):
                compare = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b,
                           "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
                           ">": lambda a, b: a > b, ">=": lambda a, b: a >= b}[name]
                _same(lambda: compare(port, port_other), lambda: compare(cpython, cpython_other),
                      (name, top, bottom, port_other))
                _same(lambda: compare(port_other, port), lambda: compare(cpython_other, cpython),
                      ("reflected", name, top, bottom, port_other))
        assert hash(port) == hash(cpython)
    for value in (5, -1, 0, 2**61 - 1, 2**70):
        assert hash(F(value)) == hash(value)
    for value in (0.5, -2.25, 1e100):
        assert hash(F(value)) == hash(value)
    assert hash(F(1, 2**61 - 1)) == hash(C(1, 2**61 - 1))


def test_format_matches_cpython():
    values = [(0, 1), (1, 3), (-2, 3), (1000000, 7), (-1, 1), (5, 1), (1, 10**8),
              (123456789, 1000), (-5, 1000000), (2**70, 3)]
    for top, bottom in values:
        for spec in FORMAT_SPECS:
            _same(lambda: format(F(top, bottom), spec), lambda: format(C(top, bottom), spec),
                  (spec, top, bottom))


NATIVE_PROGRAM = '''from fractions import Fraction


def show(label, thunk):
    try:
        print(label, repr(thunk()))
    except Exception as error:
        print(label, type(error).__name__, str(error))


half = Fraction(1, 2)
third = Fraction("-1/3")
big = Fraction(10**30 + 7, 3 * 2**61)
show("construct", lambda: (Fraction(10, -8), Fraction(2.25), Fraction("1_000.5e-3"), Fraction(" 7 ")))
show("bad", lambda: Fraction("1/"))
show("zero", lambda: Fraction(1, 0))
show("arith", lambda: (half + third, half - 2, 3 * third, third / half, big * big))
show("floordiv", lambda: (big // third, divmod(big, third), 7 % third))
show("mixed", lambda: (half + 0.25, 1.5 * third, half + 2j))
show("power", lambda: (third ** 3, third ** -2, 4 ** half, half ** half))
show("compare", lambda: (half == 0.5, third < 0, big > 10**8, half == Fraction(2, 4), half != 1))
show("hash", lambda: (hash(Fraction(5)) == hash(5), hash(half) == hash(0.5), hash(big)))
show("convert", lambda: (float(big), int(-big), round(third, 3), round(Fraction(5, 2))))
show("limit", lambda: (Fraction("3.141592653589793").limit_denominator(100), big.limit_denominator(7)))
show("format", lambda: (format(third, ".5f"), format(big, ",.3e"), format(half, "*^9"), str(third)))
show("divide by zero", lambda: half / 0)
show("ratio", lambda: (third.as_integer_ratio(), half.is_integer(), Fraction(4, 2).is_integer()))
'''


def test_native_program_imports_the_port_and_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "fractions_program.py"
    source.write_text(NATIVE_PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    executable = tmp_path / "fractions_program"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == reference.stdout.splitlines()
