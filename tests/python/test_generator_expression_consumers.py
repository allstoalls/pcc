"""Generator expressions that a builtin reads, compared with CPython.

``any``, ``all`` and ``next`` read a generator only as far as they need, and
the rest of it never runs. A StopIteration raised inside a generator leaves it
as RuntimeError (PEP 479), so nothing around it takes it for the end.
"""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

PROGRAMS = {
    "endless": r'''
def count(n):
    while True:
        yield n
        n += 1


def bad(s):
    return int(s)


def f():
    print(next(bad(s) for s in ["1", "x"]))
    print(any(bad(s) for s in ["1", "x"]))
    print(all(bad(s) for s in ["0", "x"]))


try:
    f()
except ValueError as e:
    print("ValueError", e)


def g():
    return next(n for n in count(1) if n % 7 == 0)


print(g())
''',
    "stops_early": r'''
def count(n):
    while True:
        yield n
        n += 1

seen = []


def note(v):
    seen.append(v)
    return v


class Falsy:
    def __bool__(self):
        seen.append("bool")
        return False


class Bad:
    def __bool__(self):
        raise RuntimeError("no truth")


def took():
    out = list(seen)
    seen.clear()
    return out


def consumers(vs):
    print(any(note(v) == 2 for v in vs), took())
    print(all(note(v) < 2 for v in vs), took())
    print(any(note(v) > 90 for v in vs), took())
    print(all(note(v) < 90 for v in vs), took())
    print(next(note(v) for v in vs), took())
    print(next(note(v) for v in vs if v > 1), took())
    print(next((note(v) for v in vs if v > 9), None), took())
    print(next((note(v) for v in vs if v > 9), -1), took())
    print(any(note(a) + note(b) == 3 for a in vs for b in vs), took())
    print(any(Falsy() for _ in vs), took())
    print(all(Falsy() for _ in vs), took())
    print(any([note(v) for v in vs]), took())
    print(any(() for v in vs), all("" for v in ()), any("x" for v in ()))
    print(next((a, b) for a in vs for b in "xy" if a > 1), took())
    print(next([x for x in range(v)] for v in vs if v == 3))
    print(any(any(note(w) == 1 for w in range(v)) for v in vs), took())


def errors(vs):
    for f in (
        lambda: next(v for v in vs if v > 50),
        lambda: any(1 / (v - 1) for v in vs),
        lambda: any(Bad() for v in vs),
        lambda: next(int("x") for v in vs),
        lambda: any(v for v in 5),
    ):
        try:
            print(f())
        except Exception as e:
            print(type(e).__name__, e)


def default_first(vs):
    d = 0

    def bump():
        nonlocal d
        d += 1
        return d

    return next((bump() for v in vs), bump()), next((v for v in ()), d), d


def locals_kept(v, w):
    s = "text"
    r = any(v > 1 for v in w), next(s for s in "abc"), all(w for w in w)
    return r, v, w, s


def stop_in_body():
    def g():
        raise StopIteration(4)

    try:
        return next(g() for _ in "a")
    except (RuntimeError, StopIteration) as e:
        return type(e).__name__


def loops(vs):
    n = 0
    for i in range(2000):
        if any(str(v + i) == str(i + 2) for v in vs):
            n += 1
        n += next(len(str(v * i)) for v in vs if v)
        n += all(str(v) != "2" for v in vs)
    return n


class C:
    xs = [1, 2, 3]
    has = any(x == 2 for x in xs)
    first = next((x for x in xs if x > 1), None)


consumers([1, 2, 3])
consumers((1, 2, 3))
errors([1, 2, 3])
print(default_first([1]), locals_kept(7, [1, 2, 3]), stop_in_body(), loops([1, 2, 3]))
print(C.has, C.first, next(n for n in count(1) if n % 7 == 0))
print(any(note(v) == 1 for v in (0, 1, 2)), took(), next(note(v) for v in "ab"), took())
x = [any(note(v) == k for v in range(5)) for k in range(3)]
print(x, took())
print((lambda vs: any(note(v) == 1 for v in vs))([0, 1, 2]), took())


def order():
    def say(text, value):
        seen.append(text)
        return value

    def items():
        seen.append("run")
        yield 5

    print(next((x for x in say("first", ())), say("default", 9)), took())
    print(next((x for x in say("first", [4]) if say("test", x)), say("default", 9)), took())
    print(next((x for x in items()), say("default", 9)), took())
    d = 3
    print(next(((d := x) for x in [8]), d), d)


order()
''',
    "stop_iteration": r'''
def g(n):
    for i in range(n):
        yield i
    raise StopIteration("early")


def h():
    it = iter([1, 2])
    while True:
        yield next(it)


def d():
    yield from h()


def f():
    try:
        yield 1
    finally:
        next(iter(()))


class It:
    def __iter__(self):
        return self

    def __next__(self):
        raise StopIteration


for make in (lambda: g(2), h, d, f, lambda: (next(iter(())) for _ in "ab")):
    try:
        print(list(make()))
    except RuntimeError as e:
        print("RuntimeError", e, repr(e.__cause__), repr(e.__context__), e.__suppress_context__)
print(list(It()), list(iter(It())))
gen = f()
next(gen)
try:
    gen.throw(StopIteration("thrown"))
except RuntimeError as e:
    print("throw", e, repr(e.__cause__))
gen = h()
gen.send(None)
try:
    gen.close()
    print("closed")
except RuntimeError as e:
    print("close", e)
''',
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_generator_expressions_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])
