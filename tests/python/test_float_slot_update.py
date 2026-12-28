"""``x += y`` on floats keeps the object of ``x`` when nobody else has it, and
makes another one whenever the program can still see the old value."""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

PROGRAM = r'''
import gc
import sys
import threading


class Box:
    def __init__(self, x):
        self.x = x


def fresh(a):
    return a * 1.0


def plain(a):
    t = fresh(a)
    u = t
    t += 1.0
    return u, t


def chosen(a, k):
    t = fresh(a)
    u = t if k else 0.5
    v = t or 7.0
    w = k and t
    t += 1.0
    t *= 2
    return u, v, w, t


def held(a):
    t = fresh(a)
    seen = [t, (t,), {t: t}, {"k": t}, Box(t)]
    t -= 0.5
    t += t
    seen.append(t)
    t *= 3.0
    return seen[0], seen[1], list(seen[2].items()), seen[3], seen[4].x, seen[5], t


def named(a):
    t = fresh(a)
    if (u := t) > 0.0:
        t += 1.5
    return u, t


def parameter(x):
    y = x
    x += 1.0
    z = x
    x += 1.0
    return y, z, x


def only_parameter(x):
    x += 1.0
    x += 1.0
    return x


def caller(a):
    t = fresh(a)
    got = only_parameter(t)
    back = parameter(t)
    return t, got, back


def default(x=2.5):
    x += 1.0
    x *= 2.0
    return x


def literal():
    out = []
    for _ in range(3):
        t = 1.5
        t += 1.0
        t += 1.0
        out.append(t)
    return out


def generator(a):
    t = fresh(a)
    for _ in range(4):
        yield t
        t += 0.25


def sender(a):
    t = fresh(a)
    while True:
        got = yield t
        if got is None:
            return t
        t += got


def cell(a):
    t = fresh(a)

    def more(k):
        nonlocal t
        t += k
        return t

    first = more(1.0)
    second = more(1.0)
    return first, second, t


def late(a):
    t = fresh(a)
    show = lambda: t
    t += 1.0
    return show(), t


def handler(a):
    t = fresh(a)
    try:
        u = t
        t += 1.0
        raise ValueError(t)
    except ValueError as error:
        t += 1.0
        return u, error.args, t


def loop(xs):
    t = 0
    states = []
    for x in xs:
        t += x
        states.append(t)
        t *= 0.5
    return states, t


def sum_of(xs):
    t = 0.0
    for x in xs:
        t += x
    return t


def swapped(a, b):
    x = fresh(a)
    y = fresh(b)
    x, y = y, x
    x += 1.0
    y -= 1.0
    return x, y


def unbound(k):
    if k:
        t = 1.0
    t += 1.5
    return t


def deleted(a):
    t = fresh(a)
    keep = t
    del t
    t = keep
    t += 1.0
    return keep, t


def order(a):
    t = fresh(a)

    def once():
        return 2.0

    t += once() * t
    t -= t * 0.5 + t
    return t


def assigned(a, xs):
    t = fresh(a)
    seen = []
    for x in xs:
        old = t
        t = t * 0.5 + x
        half = t / 2
        seen.append((old, t, half))
        half = half + 1.0
        t = -t * 1.0
        seen.append(half)
    return seen, t


def kept_apart(a):
    t = fresh(a)
    u = t
    t = u * 2.0
    u = t * 2.0
    v = u
    u = u - 1.0
    w = t, u, v
    t = t + 0.0
    return w, t


def only_assigned(x):
    y = x
    x = x * 2.0
    z = x
    x = x * 2.0
    return y, z, x


def one_way(a, k):
    if k:
        t = a * 0.5
    try:
        t = t * 2.0
    except UnboundLocalError as error:
        return str(error)
    return t


def swinging(a):
    t = "x"
    out = []
    for k in range(4):
        t = a * 0.5 + k
        out.append(t)
        t = t * 2.0
        if k % 2:
            t = "s" * k
        out.append(t)
    return out


class Loud(float):
    def __iadd__(self, other):
        print("iadd", other)
        return self

    def __radd__(self, other):
        print("radd", other)
        return 4.0


def attempt(name, f, *arguments):
    try:
        print(name, f(*arguments))
    except Exception as error:
        print(name, type(error).__name__, error)


for value in (1.25, 3, -0.0, float("inf")):
    attempt("plain", plain, value)
    attempt("chosen", chosen, value, True)
    attempt("chosen", chosen, value, False)
    attempt("held", held, value)
    attempt("named", named, value)
    attempt("parameter", parameter, value)
    attempt("caller", caller, value)
    attempt("cell", cell, value)
    attempt("late", late, value)
    attempt("handler", handler, value)
    attempt("swapped", swapped, value, 2.0)
    attempt("deleted", deleted, value)
    attempt("order", order, value)
for value in (1.25, 3, -0.0, 1 << 70, True, "a", None, Loud(3.0)):
    attempt("assigned", assigned, value, [1, 2.5, True])
    attempt("kept_apart", kept_apart, value)
    attempt("only_assigned", only_assigned, value)
    attempt("one_way", one_way, value, True)
    attempt("one_way", one_way, value, False)
    attempt("swinging", swinging, value)
attempt("default", default)
attempt("default", default)
attempt("literal", literal)
print(list(generator(1.0)))
s = sender(0.5)
print([next(s), s.send(1.5), s.send(2), s.send(0.25)])
attempt("loop", loop, [1.0, 2, 3.5, True, 1 << 70])
attempt("loop", loop, [1.0, "a"])
attempt("loop", loop, [1, Loud(2.0), 1.0])
attempt("sum", sum_of, [0.1] * 10)
attempt("sum", sum_of, [1e308, 1e308, -1e308])
attempt("sum", sum_of, [2 ** 53 + 1, 0.5, 2 ** 61 + 257])
attempt("sum", sum_of, [Loud(1.0), 2.0])
attempt("sum", sum_of, [1.0, None])
attempt("unbound", unbound, 0)
attempt("unbound", unbound, 1)

shared = 8.5


def reader(out):
    t = shared
    for _ in range(2000):
        t += 1.0
        t -= 1.0
    out.append(t)


results = []
threads = [threading.Thread(target=reader, args=(results,)) for _ in range(4)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(results, shared)

kept = fresh(6.5)
before = sys.getrefcount(kept)
for _ in range(500):
    parameter(kept)
    only_assigned(kept)
    kept_apart(kept)
    held(kept)
    caller(kept)
after = sys.getrefcount(kept)
print(after - before, kept)
gc.collect()
'''


def test_an_update_makes_no_object_of_its_own(tmp_path):
    source, ir_path = tmp_path / "slot.py", tmp_path / "slot.ll"
    source.write_text("def tree(xs):\n    t = 0.0\n    for i in xs:\n        t += i * 0.5\n    return t\n"
                      "def add(xs):\n    t = 0\n    for i in xs:\n        t += i\n    return t\n"
                      "def bits(xs):\n    t = 0\n    for i in xs:\n        t |= i\n    return t\n"
                      "def given(t):\n    t += 0.5\n    return t\n"
                      "def again(xs):\n    t = 0.0\n    for x in xs:\n        t = t * 0.5 + x\n    return t\n", encoding="utf-8")
    compile_python(str(source), str(ir_path), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    text = ir_path.read_text(encoding="utf-8")
    bodies = {name: re.search(rf"^define[^\n]*@user_slot_{name}\(.*?^}}", text, re.M | re.S).group(0)
              for name in ("tree", "add", "bits", "given", "again")}
    assert bodies["tree"].count("@py_float_store_local(ptr %t.addr") == 1
    assert bodies["again"].count("@py_float_store_local(ptr %t.addr") == 1
    assert bodies["add"].count("@py_float_update_local(ptr %t.addr") == 1
    assert "@py_float_update_local(" not in bodies["bits"]
    # What the runtime may change belongs to the slot: it gets the owned flag.
    word = re.search(r"@py_float_store_local\(ptr %t\.addr\S*, i64 (%t\.owned\.word\S+),", bodies["tree"]).group(1)
    assert re.search(re.escape(word) + r" = zext i1 %t\.owned\.\S+ to i64", bodies["tree"])


@pytest.mark.integration
def test_nobody_sees_a_float_change(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "slots.py", tmp_path / "slots"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for probe in ("", "1", "2", "3"):
        environment = dict(os.environ)
        if probe:
            environment.update(PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe, PCC_GC_DEBT_THRESHOLD="4096")
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr), probe
