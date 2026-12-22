"""Nested targets unpack like CPython's, with a starred name at any depth.

``for count, (left, *_) in pairs`` had no lowering, and ``a, (b, c) = 1, 5``
stored garbage because the machine integer skipped the iteration protocol.
"""
from __future__ import annotations

import os
import subprocess
import sys

PROGRAM = '''\
import gc


def attempt(label, action):
    try:
        print(label, action())
    except (ValueError, TypeError) as error:
        print(label, type(error).__name__, error)


def items():
    yield 1
    yield 2
    yield 3


def give(value):
    return value


def literal_number():
    a, (b, c) = 1, 5
    return a, b, c


def literal_float():
    a, [b, c] = 1, 2.5
    return a, b, c


def literal_star():
    a, (b, *c) = 1, "xyz"
    return a, b, c


def from_call(value):
    a, (b, *c) = give((0, value))
    return a, b, c


def middle(values):
    out = []
    for a, (b, *c, d) in values:
        out.append((a, b, c, d))
    return out


def deep(values):
    out = []
    for a, (*b, (c, *d)) in values:
        out.append((a, b, c, d))
    return out


def comprehension(values):
    return [(a, b, c) for a, (b, *c) in values], {b: c for _, (b, *c) in values}


def generator(values):
    for a, (b, *c) in values:
        yield a
        yield b, c


def kept_across_yield(values):
    for a, *c in values:
        yield a
        yield c
    [d, [e, *f]], *g = values, 0
    yield d
    yield e, f, g


class Holder:
    pass


def places(value):
    holder = Holder()
    store = [0, 0]
    a, (holder.x, *store[1], b) = 0, value
    return holder.x, store, b


def suspended():
    a, (b, *c) = (yield 1), (yield 2)
    yield a, b, c


class Loud:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("drop", self.name)


def lifetimes():
    a, (b, *_) = 0, [Loud("b"), Loud("rest")]
    del _
    print("kept", b.name)


CASES = [(1,), (1, 2), (1, 2, 3), [1, 2, 3, 4], [], 5, None, "ab", {"k": 1, "l": 2}]
attempt("literal number", literal_number)
attempt("literal float", literal_float)
attempt("literal star", literal_star)
attempt("kept", lambda: list(kept_across_yield([(1, 2, 3), (4, 5)])))
for case in CASES:
    shown = repr(case)
    attempt("call " + shown, lambda: from_call(case))
    attempt("middle " + shown, lambda: middle([(0, case), (1, case)]))
    attempt("deep " + shown, lambda: deep([(0, (7, 8, case))]))
    attempt("comprehension " + shown, lambda: comprehension([(0, case)]))
    attempt("generator " + shown, lambda: list(generator([(0, case)])))
    attempt("places " + shown, lambda: places(case))
attempt("iterator", lambda: from_call(items()))
attempt("iterator middle", lambda: middle([(0, items())]))
steps = suspended()
print(next(steps), steps.send(None), steps.send([4, 5, 6]))
lifetimes()
x, (y, *z) = 1, (2, 3, 4)
print(x, y, z)
total = 0
for round in range(3000):
    for a, (b, *c) in [(round, (str(round), [round], round))]:
        total += len(c) + len(b)
    if round % 1000 == 0:
        gc.collect()
print(total)
'''


def test_nested_targets(tmp_path, pcc_runtime_archive):
    program = tmp_path / "unpack.py"
    program.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "unpack"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(program)],
        capture_output=True, text=True, timeout=300,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)),
    )
    assert build.returncode == 0, build.stdout + build.stderr
    expected = subprocess.run([sys.executable, str(program)], capture_output=True, text=True, timeout=60)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout) == (0, expected.stdout), actual.stderr
