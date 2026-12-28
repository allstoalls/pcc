"""min() and max() of several arguments compare them one after the other, and
of a list or tuple of numbers in one scan, with CPython's choice each time."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = r'''
import gc
import sys
import threading

NAN = float("nan")


class Loud:
    def __init__(self, n, answer=None):
        self.n = n
        self.answer = answer

    def __lt__(self, other):
        print("lt", self.n, getattr(other, "n", other))
        return self.n < getattr(other, "n", other) if self.answer is None else self.answer

    def __gt__(self, other):
        print("gt", self.n, getattr(other, "n", other))
        return self.n > getattr(other, "n", other) if self.answer is None else self.answer

    def __repr__(self):
        return "Loud(%r)" % (self.n,)


class Broken:
    def __lt__(self, other):
        raise ValueError("lt")

    def __gt__(self, other):
        raise KeyError("gt")


class Truth:
    def __bool__(self):
        raise RuntimeError("truth")


class Whole(int):
    pass


class Many(list):
    def __iter__(self):
        return iter([7, 8])


def two(a, b):
    return min(a, b), max(a, b)


def more(a, b, c, d):
    return min(a, b, c), max(a, b, c), min(a, b, c, d), max(a, b, c, d)


def said(value):
    print("said", value)
    return value


def show(name, f, *arguments):
    try:
        print(name, f(*arguments))
    except Exception as error:
        print(name, type(error).__name__, error)


VALUES = [0, 1, -1, 2 ** 62 - 1, -(2 ** 62), 2 ** 62, 10 ** 30, -(10 ** 30), True, False, 0.0, -0.0, 1.5, float("inf"), "a", "b", "", "é", b"a", (1, 2), (1, 3),
          [1], [2], {1}, None, NAN]
for a in VALUES:
    for b in VALUES:
        show("two", two, a, b)
for a, b, c, d in ((1, 2, 3, 4), (4, 3, 2, 1), (1.0, 1, True, 0), (2, 1.5, 3, 10 ** 20), (NAN, 1.0, 0.0, 2.0), (1.0, NAN, 0.0, 2.0), ("a", "b", "c", "d"), (1, 2, "a", 0)):
    show("more", more, a, b, c, d)
print(max(Loud(1), Loud(2)), min(Loud(1), Loud(2), Loud(0)))
print(max(Loud(1), Loud(2, "yes")), min(Loud(3), Loud(4, [])))
show("broken", two, Broken(), 1)
show("broken", max, 1, Broken())
show("truth", lambda: max(Loud(1), Loud(2, Truth())))
print(max(said(1), said(3), said(2)))
print(two(Whole(3), 3), type(max(Whole(3), 3)).__name__, type(max(3, Whole(3))).__name__)


def bound(x):
    first = max(x, (x := x + 5), x)
    second = min(x, (x := x - 9) or 1, x)
    return first, second, x


print(bound(3), bound(1.5))
one, same = 1.0, 1
print(type(max(one, same)).__name__, type(max(same, one)).__name__, type(min(one, same)).__name__)


def clamp(xs, low, high):
    out = []
    for x in xs:
        x = max(low, min(x, high))
        out.append(x)
    return out


print(clamp([-5, 0, 3, 99, 2.5, -0.0, 10 ** 25], 0, 10))
print(clamp(["b", "z", "a"], "b", "m"))

for source in ([3, 1, 2], (3, 1, 2), [2.5, -1.0, 7.25], (2.5, -1.0, 7.25), [0.0, -0.0], [-0.0, 0.0], [NAN, 1.0, 2.0], [1.0, NAN, 2.0], [2, 1.0, 3], [1.0, 2, 0],
               [5], (5.5,), [2 ** 70, 1, -(2 ** 70)], [1, 2 ** 70], [True, 2, False], [False, True], ["b", "a", "c"], [(2, 1), (1, 9)], [[2], [1]], Many([1, 2]),
               range(3, 9), {4, 2, 9}, {"x": 1, "w": 2}, "hello", b"hello", iter([4, 8, 6]), [], (), "", [None], [1, None], [1.0, "a"], [1, "a"], [Whole(4), 5]):
    show("whole", lambda s=source: (min(s), max(s)) if not hasattr(s, "__next__") else max(s))
print(max([Loud(1), Loud(3), Loud(2)]))
show("broken", max, [1, Broken()])


class Shrinks:
    def __init__(self, items, n):
        self.items = items
        self.n = n

    def __gt__(self, other):
        del self.items[-1]
        return True


items = []
items.extend(Shrinks(items, n) for n in range(8))
print(max(items).n, len(items))


def numbers():
    yield 3
    yield 9.5
    yield 1


def failing():
    yield 3
    raise OSError("late")


print(max(numbers()), min(numbers()))
show("failing", max, failing())
show("failing", min, failing())


class Ends:
    def __init__(self):
        self.n = 0

    def __iter__(self):
        return self

    def __next__(self):
        self.n += 1
        if self.n > 3:
            raise StopIteration("done")
        return self.n


print(max(Ends()), min(Ends()))

big, text, number = 10 ** 40, "-".join(["a", "b"]), 2.5 * len(sys.argv)
counted = [sys.getrefcount(x) for x in (big, text, number)]
held = [number, number * 2, 0.5]
for _ in range(300):
    two(big, 1)
    two(text, "zz")
    two(number, 1.0)
    more(big, number, 3, 4)
    clamp([big, number], number, big)
    max(held)
    min(held)
    max([text, "a", text])
    try:
        max(big, text)
    except TypeError:
        pass
    try:
        max([big, text])
    except TypeError:
        pass
now = [sys.getrefcount(x) for x in (big, text, number)]
print([b - a - (1 if x is number else 0) for a, b, x in zip(counted, now, (big, text, number))])

shared = [n * 0.5 for n in range(500)]
results = []


def reader():
    for _ in range(50):
        results.append(max(shared) + max(1.5, 2))


threads = [threading.Thread(target=reader) for _ in range(4)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(len(results), set(results))
gc.collect()
'''


@pytest.mark.integration
def test_the_choice_is_that_of_cpython(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "picks.py", tmp_path / "picks"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for probe in ("", "1", "3"):
        environment = dict(os.environ)
        if probe:
            environment.update(PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe, PCC_GC_DEBT_THRESHOLD="4096")
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
        assert (ran.returncode, ran.stdout.splitlines(), ran.stderr) == (0, expected.stdout.splitlines(), expected.stderr), probe
