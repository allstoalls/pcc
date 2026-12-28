"""Expressions over floats in locals answer as in CPython.

float_tree_lowering.py computes an expression of + - * / over locals and
number literals with machine floats, when each local holds an exact float at
that time. Every other operand goes the general way from the start, so no
method of the program runs twice or in another order.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = '''import math


def bits(x):
    return x.hex() if type(x) is float else repr(x)


def tree(a, b):
    return a * 2.0 + b / 4.0 - 1.5


def nested(a, b, c):
    return -(a + 1.0) * (b - c * 0.5) / (c + 3.0)


def with_ints(a):
    return (a + 1) * 2.5 - 3


def gather(values):
    s = 0.0
    for v in values:
        s += v * 2.0 + 1.0
    return s


def divide(a, b):
    return a / b


def divide_tree(a, b):
    return a * 2.0 / b + 1.0


def minus(a, b):
    a -= b * 0.5
    a *= 1.5
    a /= 4.0
    return a


class F(float):
    def __add__(self, other):
        return "F.add"

    def __radd__(self, other):
        return "F.radd"

    def __mul__(self, other):
        return "F.mul"


class Trace:
    def __init__(self, name):
        self.name = name

    def __add__(self, other):
        print("add", self.name, other)
        return self

    def __radd__(self, other):
        print("radd", self.name, other)
        return self

    def __mul__(self, other):
        print("mul", self.name, other)
        return self

    def __rmul__(self, other):
        print("rmul", self.name, other)
        return self

    def __iadd__(self, other):
        print("iadd", self.name, other)
        return self

    def __truediv__(self, other):
        print("div", self.name, other)
        return self

    def __sub__(self, other):
        print("sub", self.name, other)
        return self

    def __repr__(self):
        return "<" + self.name + ">"


def attempt(label, f, *args):
    try:
        result = f(*args)
        print(label, type(result).__name__, bits(result))
    except Exception as error:
        print(label, type(error).__name__, error)


def aliases(x):
    keep = x
    x += x * 1.0
    return keep, x


def unbound(flag):
    if flag:
        q = 2.0
    return q * 1.5 + 1.0


def rebinding(values):
    out = []
    last = 1.0
    for v in values:
        last = last * 0.5 + v
        out.append(last)
    return out


inf = float("inf")
nan = float("nan")
for pair in ((1.5, 2.5), (0.0, -0.0), (-0.0, 0.0), (inf, 1.0), (inf, -inf), (nan, 1.0),
             (1e308, 1e308), (5e-324, 3.0), (1, 2.0), (2.0, 3), (True, 2.0), (2 ** 70, 1.0),
             (10 ** 400, 1.0), ("a", 1.0), (1.0, None), (1 + 2j, 0.5), (F(2.0), 1.0), (1.0, F(2.0))):
    attempt("tree", tree, *pair)
    attempt("divide", divide, *pair)
    attempt("divide_tree", divide_tree, *pair)
    attempt("minus", minus, *pair)
attempt("nested", nested, 1.25, 2.5, 7.0)
attempt("nested", nested, 1.25, 2.5, -3.0)
attempt("nested", nested, 1, 2, 3)
attempt("ints", with_ints, 1.5)
attempt("ints", with_ints, 7)
attempt("trace tree", tree, Trace("a"), 2.0)
attempt("trace tree", tree, 1.0, Trace("b"))
attempt("trace minus", minus, Trace("a"), 2.0)
attempt("trace gather", gather, [1.0, Trace("v"), 2.0])
attempt("gather", gather, [0.5, 1.5, 2, True, 3.25])
attempt("gather", gather, [0.5, "x"])
attempt("zero", divide, 1.0, 0.0)
attempt("zero", divide, 1.0, -0.0)
attempt("zero", divide_tree, 1.0, 0.0)
attempt("nan divisor", divide, 1.0, nan)
print(aliases(1.25))
attempt("unbound", unbound, True)
attempt("unbound", unbound, False)
print(rebinding([1.0, 2.0, 3, 4.5]))
print(math.copysign(1.0, tree(-0.0, 0.0)), math.copysign(1.0, divide(-0.0, 5.0)))
shared = 1.5
shared += shared * 2.0
print(shared)


def compare(a, b):
    return [a < b * 1.0, a <= 2.0, a > -1, a >= b / 2.0, a == 2.0, a != b * 1.0, -0.0 == a, 1 < a * 1.0]


def branches(x):
    if x < 0.5:
        return "low"
    if x * 2.0 >= 3:
        return "high"
    while x > 1.0 and x != 1.25:
        x -= 0.25
    return x


def mandel(cr, ci):
    zr = 0.0
    zi = 0.0
    n = 0
    while n < 50 and zr * zr + zi * zi <= 4.0:
        zr, zi = zr * zr - zi * zi + cr, 2.0 * zr * zi + ci
        n += 1
    return n


def negatives(x):
    return -1 * x + 0.0, -x * -0 * 1.0, x - -2, -(-x) * 1.0


class Odd:
    def __lt__(self, other):
        print("lt", other)
        return "yes"

    def __gt__(self, other):
        print("gt", other)
        raise ValueError("gt")

    def __eq__(self, other):
        return NotImplemented


for pair in ((1.5, 2.5), (2.0, 4), (0.0, -0.0), (nan, 1.0), (1.0, nan), (inf, inf), (2, 2.0),
             (True, 1.0), (2 ** 70, 1e30), (F(2.0), 2.0), ("a", 1.0), (None, 1.0), (1.0, "b")):
    try:
        print("compare", compare(*pair))
    except Exception as error:
        print("compare", type(error).__name__, error)
for value in (0.25, 1.0, 1.375, 1.5, 2, 0, nan, "z", Odd()):
    attempt("branches", branches, value)
print([mandel(c * 0.25 - 2.0, 0.5) for c in range(12)])
for value in (1.5, 0.0, -0.0, 3, inf):
    print([bits(item) for item in negatives(value)])


def generated(values):
    held = 0.5
    for v in values:
        held = held * 0.5 + v * 1.0
        yield held


print(list(generated([1.0, 2, 3.5])))


def closure(a):
    def add(b):
        nonlocal a
        a = a * 1.0 + b * 2.0
        return a
    return add


adder = closure(1.5)
print(adder(2.0), adder(3), adder(0.25))
total = 0.0
for step in (0.5, 1, 1.5):
    total = total * 2.0 + step
    total += step * 0.5
print(total, total > 1.5)


def missing(flag):
    if flag:
        z = 1.0
    return z > 0.5


attempt("missing", missing, False)


def powers(x):
    return x ** 2, x ** 0.5, x % 1.5, x // 0.5, divmod(x, 0.75)


print(powers(2.25), powers(4))


def weighted(values, h):
    total = 0
    for i in values:
        total += i * 0.5 - h * 1.5
        total = total * 1.0 + i
    return total


def scaled(a, b):
    return [a * 0.5, 0.5 - a, a / 0.25, 1.0 / (a + 0.5), a * b + 0.0, (a + b) * 1.0, a - b / 2.0,
            -a * 1.0, a * 2 + 0.5, (a + 1.5) * b, a * 0.0, 0.0 * a + b]


def steps(n, h):
    s = 0.0
    for i in range(n):
        x = i * 0.25
        s += x * x + i * 1.0
        s -= i / 3.0
        s += i * h
    return s


def compared(a):
    return [a < 0.5, a * 1.0 == a, a >= 9007199254740992.0, a + 0.5 > a, a == 1.0]


for values in ([1, 2, 3], [1.5, 2], [True, 2.5], [2 ** 53 + 1, -1], [2 ** 61 + 257, 2 ** 80], [0, -0.0], ["a"], [None]):
    attempt("weighted", weighted, values, 2)
    attempt("weighted", weighted, values, 0.5)
small = 2 ** 53
edges = [0, -1, 7, small - 1, small + 1, small + 3, -small - 1, 2 ** 60 + 128, 2 ** 60 + 129, 2 ** 61 + 256 * 3,
         2 ** 62 - 1, 2 ** 62, -(2 ** 62), -(2 ** 62) - 1, 2 ** 1030, -0.0, 0.0, 1.5, inf, nan, True, F(2.0), "a"]
for a in edges:
    for b in (0, 3, -0.0, 2.5, small + 1):
        try:
            print("scaled", [bits(item) for item in scaled(a, b)])
        except Exception as error:
            print("scaled", type(error).__name__, error)
    try:
        print("compared", compared(a))
    except Exception as error:
        print("compared", type(error).__name__, error)
print(bits(steps(50, 0.125)), bits(steps(50, 2)), bits(steps(3, -0.0)), steps(0, 1))
'''


@pytest.mark.integration
def test_float_expressions_answer_as_in_cpython(tmp_path: Path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "floats.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "floats"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)


def test_a_local_beside_a_float_may_hold_a_small_int(tmp_path: Path):
    """``i * 0.5`` converts a small int in place; ``i * h`` is no float unless one of them is, so both are asked for one."""
    from pcc.frontends.python.pipeline import compile_python

    source, ir_path = tmp_path / "beside.py", tmp_path / "beside.ll"
    source.write_text("def one(i):\n    return i * 0.5\ndef two(i, h):\n    return i * h + 0.5\n"
                      "def ask(i):\n    if i < 0.5:\n        return 1\n    return 2\n", encoding="utf-8")
    compile_python(str(source), str(ir_path), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    text = ir_path.read_text(encoding="utf-8")
    bodies = {name: text[text.index(f"@user_beside_{name}("):].split("\n}", 1)[0] for name in ("one", "two", "ask")}
    assert bodies["one"].count(" = sitofp i64") == 1
    assert " = sitofp i64" not in bodies["two"] and bodies["two"].count("float.local.exact") >= 2
    # A comparison converts an int that is a double too, and no other.
    assert bodies["ask"].count(" = sitofp i64") == 1 and "icmp ule i64" in bodies["ask"]
