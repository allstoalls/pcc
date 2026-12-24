"""Values whose type depends on the path that reached them.

After ``if``/``else``, ``try``/``except``/``else`` and loops a local can hold
an int on one path and a str on another, or instances of different classes.
isinstance, method calls and attribute reads must see the value's own type,
and class facts learned in one branch must not survive into the join. Each
program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'try_else_rebinding': '''\
import itertools
def f(r):
    try:
        line = r()
    except StopIteration:
        line = ""
    else:
        if not isinstance(line, bytes): return "bad " + type(line).__name__
        line = line.decode("utf-8")
    return repr(line)
it = iter([b"a", b"b"]).__next__
print(f(it), f(it), f(it))
g = itertools.chain([b"a"], iter(iter([b"c", b""]).__next__, b"")).__next__
print(f(g), f(g), f(g))
def h(r):
    for line in iter(r, b""): yield line
g = h(iter([b"a", b""]).__next__).__next__
print(f(g), f(g))
def k(r):
    line = r()
    if not isinstance(line, bytes): return "bad"
    line = line.decode("utf-8")
    return line
print(k(lambda: b"x"))
''',
    'try_else_types': '''\
def f(r):
    try:
        line = r()
    except StopIteration:
        line = ""
    else:
        print(isinstance(line, bytes), type(line).__name__)
def f2(r):
    try:
        line = r()
    except StopIteration:
        line = ""
    print(isinstance(line, bytes), type(line).__name__)
def f3(r, c):
    if c: line = r()
    else: line = ""
    print(isinstance(line, bytes), type(line).__name__)
def f4(r, c):
    line = ""
    if c: line = r()
    print(isinstance(line, bytes), type(line).__name__)
def f5(r, c):
    line = r()
    print(isinstance(line, bytes), type(line).__name__)
    line = ""
def f6(r, c):
    line = r()
    print(isinstance(line, bytes), type(line).__name__)
    if c: line = line.decode("utf-8")
def f7(r, c):
    line = r()
    print(isinstance(line, int), type(line).__name__)
    line = 5
def f8(r):
    try:
        line = r()
    finally:
        pass
    print(isinstance(line, bytes), type(line).__name__)
    line = ""
f(lambda: b"x"); f2(lambda: b"x"); f3(lambda: b"x", 1); f4(lambda: b"x", 1); f5(lambda: b"x", 1); f6(lambda: b"x", 1); f7(lambda: b"x", 1); f8(lambda: b"x")
''',
    'if_join_isinstance': '''\
def a(c):
    if c: x = 1
    else: x = "a"
    return isinstance(x, int), isinstance(x, str), x
def b(c):
    if c: x = 1
    else: x = 2.5
    return isinstance(x, int), isinstance(x, float), x
def d(c):
    if c: x = [1]
    else: x = (1,)
    return isinstance(x, list), isinstance(x, tuple), x
def e(c):
    if c: x = None
    else: x = "a"
    return x is None, isinstance(x, str), x
def f(c):
    try: x = int(c)
    except ValueError: x = "bad"
    return isinstance(x, int), isinstance(x, str), x
def g(c):
    try: x = [int(c)]
    except ValueError: x = {}
    return isinstance(x, list), isinstance(x, dict), x
def h(c):
    if c: x = b"1"
    else: x = "a"
    return isinstance(x, bytes), isinstance(x, str), x
def i(c, v):
    if c == 1: x = v
    elif c == 2: x = "s"
    else: x = 5
    return isinstance(x, list), isinstance(x, str), isinstance(x, int), x
def j(v):
    with open("/dev/null") as fh: x = v
    for k in range(1): x = "a" if v is None else v
    while True:
        x = v; break
    else: x = "q"
    return isinstance(x, list), x
def k(v):
    x = v if v else "a"
    return isinstance(x, list), x
def l(v):
    match v:
        case 1: x = v
        case 2: x = [v]
        case _: x = "s"
    return isinstance(x, list), isinstance(x, str), isinstance(x, int), x
for fn in (a, b, d, e, h): print(fn.__name__, fn(0), fn(1))
for fn in (f, g): print(fn.__name__, fn("5"), fn("z"))
print(i(1, [1]), i(2, 0), i(3, 0), i(1, "x"), i(1, 5)); print(j([1]), k([1]), k(0), l(1), l(2), l(3))
''',
    'joined_method_calls': '''\
def t(f, *a):
    try: print(f.__name__, a, f(*a))
    except Exception as e: print(f.__name__, a, type(e).__name__, e)
def a(c, r):
    if c: x = r
    else: x = "a"
    return x.upper()
def b(c):
    if c: x = b"1b"
    else: x = "a"
    return x.upper()
def d(c):
    if c: x = None
    else: x = "a"
    return x.upper()
def e(c):
    x = None
    if c: x = "a"
    return x.upper()
def f(c, r):
    x = {}
    if c: x = r
    return x.get("a")
def g(c, r):
    x = {}
    if c: x = r
    return len(x), [k for k in x], ("a" in x), bool(x)
def h(c, r):
    x = ""
    if c: x = r
    return len(x), [k for k in x], bool(x), x + x, x[0:1], x == r
def i(c, r):
    x = None
    if c: x = r
    return x is None, x == None, isinstance(x, str), isinstance(x, dict), not x
def j(c):
    x = None
    if c: x = "a"
    return x is None, x == None, isinstance(x, str), isinstance(x, dict), not x, str(x), f"{x}"
def k(c):
    x = None
    if c: x = {"a": 1}
    return x is None, isinstance(x, dict), x["a"]
def l(c):
    x = None
    if c: x = [1]
    return x is None, isinstance(x, list), len(x)
def m(c, r):
    x = r
    if c: x = "q"
    return x.join(["a", "b"])
def n(x: str = None):
    return x is None, isinstance(x, str), not x
def o(c, r):
    try: x = r()
    except ValueError: x = "q"
    return x.decode("utf-8")
t(a, 1, b"x"); t(a, 1, "x"); t(a, 0, 1); t(a, 1, [1]); t(b, 0); t(b, 1); t(d, 0); t(d, 1); t(e, 0); t(e, 1)
t(f, 1, {"a": 2}); t(f, 1, "x"); t(f, 0, 1); t(g, 0, 1); t(g, 1, {"a": 3}); t(g, 1, ["a", "b"]); t(g, 1, "ab"); t(g, 1, 5)
t(h, 0, 1); t(h, 1, "ab"); t(h, 1, b"ab"); t(h, 1, [1, 2]); t(h, 1, 5); t(i, 0, 1); t(i, 1, "a"); t(i, 1, {}); t(j, 0); t(j, 1); t(k, 0); t(k, 1); t(l, 0); t(l, 1)
t(m, 0, "-"); t(m, 1, 5); t(m, 0, b"-"); t(n, "a"); print(o(1, lambda: b"z"))
''',
    'joined_instances': '''\
def t(f, *a):
    try: print(f.__name__, f(*a))
    except Exception as e: print(f.__name__, type(e).__name__, e)
class A:
    def __init__(self): self.v = 5
    def m(self): return "A.m"
class B:
    def __init__(self): self.w = 6; self.v = "bv"
    def m(self): return "B.m"
def a(c):
    if c: x = A()
    else: x = B()
    return x.v, x.m(), isinstance(x, A), isinstance(x, B)
def b(c):
    x = None
    if c: x = A()
    return x.v
def d(c):
    x = None
    if c: x = A()
    return x.m()
def e(c, r):
    if c: x = r
    else: x = A()
    return x.v, isinstance(x, A)
def e2(c, r):
    if c: x = A()
    else: x = r
    return x.v, isinstance(x, A)
def f(c):
    if c: x = [1]
    else: x = ["a"]
    return x[0], x[0] * 2, [k * 2 for k in x], x + x
def g(c):
    if c: x = {"a": 1}
    else: x = {"a": "b"}
    return x["a"] * 2, x.get("a"), [v * 2 for v in x.values()]
def h(c):
    if c: x = (1, "a")
    else: x = ("a", 1, 2)
    return x[0] * 2, x[1] * 2, len(x)
def i(c):
    x = None
    if c: x = lambda: 5
    return x()
def j(c):
    if c: x = (1, "a")
    else: x = ("a", 1)
    p, q = x
    return p * 2, q * 2
def k(c):
    x = None
    if c: x = A()
    return isinstance(x, A), x is None, not x
def l(c):
    x = A
    if c: x = B
    return x().w
def m(c):
    for x in (A(), B()):
        if c: break
    return x.v
def n(c):
    x = 1 if c else None
    y = "a" if c else None
    z = [1] if c else None
    return isinstance(x, int), isinstance(y, str), isinstance(z, list), x, y, z
def o(c):
    y = "a" if c else b"a"
    return y.upper()
def p(c):
    y = None or ("a" if c else None)
    return y.upper()
for fn in (a, f, g, h, i, j, k, l, m, n, o, p): t(fn, 0); t(fn, 1)
for q in (A(), B(), 5, None, "a"): t(e, 0, q); t(e, 1, q); t(e2, 0, q); t(e2, 1, q)
''',
    'joined_instance_attributes': '''\
class A:
    def __init__(self): self.v = 5
    def m(self): return "A.m"
class B:
    def __init__(self): self.w = 6; self.v = "bv"
    def m(self): return "B.m"
def a(c):
    if c: x = A()
    else: x = B()
    print(x.v)
    print(x.m())
a(1); a(0)
''',
    'class_facts_after_branches': '''\
def t(f, *a):
    try: print(f.__name__, f(*a))
    except Exception as e: print(f.__name__, type(e).__name__, e)
class A:
    def __init__(self): self.v = 5
class B:
    def __init__(self): self.w = 6; self.v = "bv"
class C(A):
    def __init__(self): self.v = 7; self.z = "cz"
def a(c):
    x = "a"
    if c: x = b"b"; return x.upper()
    return x.upper()
def b(c):
    x = 0
    try:
        x = "s"
        if c: raise ValueError
        x = 2.5
    except ValueError:
        return x, isinstance(x, str)
    finally:
        print(x, isinstance(x, float))
    return x * 2
def d(c):
    x = A()
    for i in range(3):
        print(x.v, end=" ")
        if i == c: x = B(); continue
        if i == 2: break
        x = A()
    else: x = C()
    return x.v
def e(c):
    x = C() if c else A()
    if c: y = C()
    else: y = A()
    return x.v, y.v, isinstance(y, C), y.z
def f(c):
    if c:
        if c > 1: x = "s"
        else: x = b"s"
    else: x = [1]
    return len(x), isinstance(x, list), isinstance(x, str), x[0]
def g(c):
    x = None
    with open("/dev/null") as x: pass
    try:
        y = {"a": 1}
        if c == 1: raise KeyError(y)
        y = ["a"]
        if c == 2: raise IndexError(y)
    except KeyError: z = y["a"]
    except IndexError: z = y[0]; y = "q"
    else: z = y * 2
    return z, y, isinstance(x, str)
def h(c):
    i = 0
    x = "a"
    while i < 3:
        i += 1
        if i == c: x = b"1"; break
    else: x = [5]
    return x, isinstance(x, str), isinstance(x, list), x + x
def k(c):
    try:
        try:
            x = A()
            if c: raise ValueError
            x = B()
        finally: print(x.v)
    except ValueError: return x.v
    return x.v
def l(c):
    for cls in (A, B):
        if c: cls = C
        x = cls()
        print(x.v, end=" ")
    return x.v
def m(c):
    f = len
    if c: f = abs
    return f([1]) if not c else f(-4)
for fn in (a, b, d, e, f, g, h, k, l, m): t(fn, 0); t(fn, 1); t(fn, 2)
''',
    # A value class keeps its aggregate slot when a loop or a branch rebinds
    # it; the compiler's own stack-map tables read fields this way.
    "value_classes_rebound_in_loops": '''
def valueclass(cls):
    from dataclasses import dataclass
    result = dataclass(frozen=True)(cls)
    result.__pcc_valueclass__ = True
    return result
@valueclass
class Pair:
    first: int
    second: int
class Table:
    def __init__(self) -> None:
        self.values: list[int] = [1, 2, 3, 4, 5, 6]
    def pair(self, index: int) -> Pair:
        return Pair(self.values[index * 2], self.values[index * 2 + 1])
    def rows(self, existing: bool) -> list[str]:
        group: Pair = self.pair(0)
        parts: list[str] = []
        index = 0
        while index < group.second:
            location: Pair = self.pair(group.first + index)
            if not existing:
                parts.append(str(location.first))
                parts.append("1" if location.second else "0")
            index += 1
        return parts
    def firsts(self) -> list[str]:
        parts: list[str] = []
        for index in range(3):
            location: Pair = self.pair(index)
            value = location.first
            parts.append(str(value) + ":" + str(location.second))
        return parts
    def last(self, flag: bool) -> int:
        current: Pair = self.pair(0)
        if flag:
            current = self.pair(2)
        return current.first + current.second
table = Table()
print(table.rows(False), table.rows(True), table.firsts(), table.last(False), table.last(True))
''',
}


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_joined_values_match_cpython(tmp_path, name):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / f"{name}.py"
    binary = tmp_path / f"{name}.out"
    source.write_text(_PROGRAMS[name].replace("/dev/null", os.devnull), encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout
