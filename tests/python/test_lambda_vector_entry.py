"""A lambda's body reads its arguments from the caller's vector frame.

A lambda had only the entry that takes an argument tuple, so each call of
``sorted(items, key=lambda p: p.value)`` built a tuple, bound it against the
signature and unpacked it again: 407 ns an item where CPython takes 39. With
plain positional parameters the body is now the vector entry itself, and the
tuple adapter only moves a bound tuple into such a frame.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

import pytest

from tests.python.test_slot_call_lexical_roots import _emit

ROOT = Path(__file__).resolve().parents[2]


def _functions(text):
    return {
        match[1]: match[0]
        for match in re.finditer(r"(?ms)^define[^\n]*?@([^\s(]+)\([^\n]*\{\n.*?^\}", text)
        if "__native_lambda_" in match[1]
    }


def _lambda(source):
    return _emit(f"def main(items: list, more):\n    return sorted(items, key={source})\n")[1]


@pytest.mark.parametrize("source,arity", [
    ("lambda p: p.value", 1),
    ("lambda p, q=more: (p, q)", 2),
    ("lambda p: (p, more)", 1),
    ("lambda p, /: p", 1),
])
def test_the_body_is_the_vector_entry(source, arity):
    text = _lambda(source)
    functions = _functions(text)
    (adapter,) = [name for name in functions if name.endswith("_tuple")]
    body = adapter.removesuffix("_tuple")
    assert functions[body].splitlines()[0].count("ptr %") == 1
    assert "@py_tuple_get(ptr %.1, " not in functions[body]
    assert f"@py_func_vector_tuple_entry(ptr bitcast (ptr @{body} to ptr), ptr %.1, ptr %.2, i64 {arity})" \
        in functions[adapter]
    (descriptor,) = re.findall(rf"@{re.escape(adapter)}\.vector\.desc = [^\n]*", text)
    assert f"@{body} " in descriptor and descriptor.endswith(f"i64 {arity} }}")
    assert re.search(rf"@py_func_set_vector_entry\(ptr %[^,]+, ptr @{re.escape(adapter)}\.vector\.desc\)", text)


@pytest.mark.parametrize("source", [
    "lambda *p: p",
    "lambda p, **q: p",
    "lambda p, *, q=1: p",
    "lambda a, b=1, c=1, d=1, e=1, f=1, g=1, h=1, i=1: a",
])
def test_a_body_with_other_parameters_takes_the_argument_tuple(source):
    text = _lambda(source)
    (body,) = _functions(text).values()
    assert body.splitlines()[0].count("ptr %") == 2
    assert "@py_func_vector_tuple_entry(" not in body


PROGRAM = r'''
import sys
import traceback


class Point:
    alive = 0

    def __init__(self, value):
        self.value = value
        Point.alive += 1

    def __del__(self):
        Point.alive -= 1


def call(f, *args, **kwargs):
    try:
        return f(*args, **kwargs)
    except Exception as error:
        return type(error).__name__, str(error)


def shapes(n):
    two = lambda p, q=2: (p, q, n)
    only = lambda p, /: (p, n)
    none = lambda: n
    rest = lambda *a, k=3, **kw: (a, k, sorted(kw.items()))
    again = lambda x: (y := x + 1) * y + (x := 5)
    out = [call(two, 1), call(two, 1, 7), call(two, 1, q=8), call(two, q=1, p=2), call(two)]
    out += [call(two, 1, 2, 3), call(two, 1, z=2), call(only, 4), call(only, p=4), call(none)]
    out += [call(none, 1), call(rest, 1, 2, z=1), call(again, 3)]
    return out


def many():
    f = lambda a, b, c, d, e, f, g, h: (h, g, f, e, d, c, b, a)
    g = lambda a, b, c, d, e, f, g, h, i: (i, h, a)
    return f(*range(8)), f(*"abcdefgh"), g(*range(9))


def keys():
    points = [Point(i * 37 % 101) for i in range(300)]
    offset = 1000
    by_value = sorted(points, key=lambda p: p.value)
    points.sort(key=lambda p: (-p.value % 7, offset - p.value))
    low = min(points, key=lambda p: p.value).value
    high = max(points, key=lambda p: p.value).value
    odd = list(filter(lambda p: p.value % 2, points))
    pairs = list(map(lambda p, q: p.value + q, points, range(20)))
    return [p.value for p in by_value[:12]], [p.value for p in points[:12]], low, high, len(odd), pairs


def owners():
    kept = []
    point = Point(5)
    keep = lambda p: kept.append(p)
    same = lambda p: p
    for _ in range(50):
        same(point)
        keep(Point(6))
    held = Point.alive
    kept.clear()
    return held, Point.alive, same(point) is point


def recursion():
    fact = lambda n: 1 if n < 2 else n * fact(n - 1)
    compose = lambda f, g: lambda x: f(g(x))
    return fact(30), compose(lambda x: x + 1, lambda x: x * 2)(10)


def stored():
    table = {"add": lambda a, b: a + b, "neg": lambda a: -a}
    class Holder:
        double = lambda self, n: (self.__class__.__name__, n * 2)
    holder = Holder()
    bound = holder.double
    return table["add"](2, 3), table["add"]("a", "b"), table["neg"](4), holder.double(4), bound(5)


def failures():
    bad = lambda p: p.missing
    out = [call(bad, 1), call(lambda a: a / 0, 1)]
    try:
        sorted([3, 1, 2], key=lambda n: 1 // (n - 2))
    except ZeroDivisionError as error:
        frames = traceback.extract_tb(error.__traceback__)
        out.append((str(error), frames[-1].name, frames[-1].line))
    return out


def main():
    for part in (shapes(9), many(), keys(), owners(), recursion(), stored(), failures()):
        print(part)
    print(Point.alive)


main()
'''


@pytest.mark.integration
def test_a_compiled_program_agrees_with_cpython(tmp_path):
    source = tmp_path / "lambdas.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "lambdas"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", str(source), "-o", str(binary)],
        capture_output=True, text=True, timeout=900, cwd=ROOT,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")
