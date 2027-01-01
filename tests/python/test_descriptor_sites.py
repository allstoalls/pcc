"""A property or a field of a namedtuple at a place that already knows the class of its object."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

PROGRAM = '''from collections import namedtuple
from typing import NamedTuple
import threading, gc, weakref
class Nt(NamedTuple):
    a: int
    b: object
    c: int = 9
P = namedtuple("P", "x y z")
def fields(t): return t.x, t.y, t.z
def a_of(t): return t.a
def attempt(call, *args):
    try: return call(*args)
    except Exception as e: return type(e).__name__, str(e), getattr(e, "name", None), type(getattr(e, "obj", None)).__name__
class Odd(P):
    def __getitem__(self, i): return "asked", i
    def __len__(self): return 1
    @property
    def y(self): return "prop", super().y
class Keeps(P):
    __slots__ = ()
class Dict(P): pass
for _ in range(4):
    print(fields(P(1, "b", 3.5)), fields(Odd(1, 2, 3)), fields(Keeps([1], {}, None)), a_of(Nt(5, 6)), Nt(1, 2).c)
short = tuple.__new__(P, (1,))
print(attempt(lambda: short.x), attempt(lambda: short.y), attempt(lambda: (short.x, short.z)))
class Wrong:
    x = P.x
    def __repr__(self): return "wrong"
def x_of(o): return o.x
for o in (P(1, 2, 3), Wrong(), P(4, 5, 6), Dict(7, 8, 9), Wrong()): print(attempt(x_of, o))
d = Dict(1, 2, 3)
d.__dict__["x"] = "own"
print(d.x, attempt(setattr, d, "x", 3), P.x.__doc__)
class Item:
    def __del__(self): dead.append(1)
dead = []
def alive():
    t = P(Item(), 2, 3)
    i = t.x
    ref = weakref.ref(i)
    del t
    gc.collect()
    first = len(dead)
    del i
    return first, len(dead), ref()
print([alive() for _ in range(3)], len(dead))
class Prop:
    def __init__(self): self._v = 3; self.log = []
    @property
    def v(self): return self._v
    @property
    def bad(self): return self.missing
    @property
    def boom(self): raise ValueError("boom")
    @property
    def nested(self): return self.v + self.v
    @property
    def rec(self): self._v -= 1; return self._v if self._v < 0 else self.rec
    w = property()
class Hook(Prop):
    def __getattr__(self, name): self.log.append(name); return "hook " + name
class Store:
    def __set__(self, o, v): o.__dict__["s"] = v
class WithStore:
    s = Store()
    t = Store()
def v(o): return o.v
def bad(o): return o.bad
def boom(o): return o.boom
def nested(o): return o.nested
def w(o): return o.w
def s(o): return o.s
for _ in range(3):
    for o in (Prop(), Hook()):
        print(attempt(v, o), attempt(bad, o), attempt(boom, o), attempt(nested, o), attempt(w, o), o.log, attempt(lambda: o.rec))
    q = WithStore()
    print(type(attempt(s, q)).__name__)
    q.s = 5
    print(s(q))
class Swap:
    @property
    def p(self):
        Swap.p = property(lambda self: "second")
        gc.collect()
        return "first"
def p(o): return o.p
o = Swap(); print(p(o), p(o), p(o)); Swap.p = 7; print(p(o)); o.__dict__["p"] = 8; print(p(o)); Swap.p = property(lambda self: "third"); print(p(o)); del Swap.p; print(p(o)); del o.__dict__["p"]; print(attempt(p, o))
class Data:
    def __init__(self): self.n = 0
    def __get__(self, o, c): self.n += 1; return self.n, type(o).__name__, c.__name__
    def __set__(self, o, v): pass
class Uses: d = Data()
class Sub(Uses): pass
def d_of(o): return o.d
print([d_of(o) for o in (Uses(), Sub(), Uses(), Uses())], Uses.d)
class Kill:
    @property
    def me(self): 
        global k
        k = None
        gc.collect()
        return self
k = Kill(); print(type(k.me).__name__, k)
import functools
class Cached:
    calls = 0
    @functools.cached_property
    def c(self): Cached.calls += 1; return [1]
c = Cached(); print(c.c is c.c, Cached.calls)
def work():
    t = P(1, [2], "z"); o = Prop()
    for _ in range(20000):
        assert fields(t) == (1, [2], "z") and o.nested == 6 and o.v == 3
ts = [threading.Thread(target=work) for _ in range(4)]
for t in ts: t.start()
for t in ts: t.join()
work(); print("done")
'''


def test_descriptors_at_places_that_know_them(tmp_path: Path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "descriptor_sites.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "descriptor_sites"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout == expected.stdout
