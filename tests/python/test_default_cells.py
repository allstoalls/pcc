"""Calls that leave out an argument whose default no literal gives."""
from __future__ import annotations

import re

import pytest

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

ONE_MODULE = r'''
import sys
def a(): return g(1)
try: a()
except NameError as e: print("ok", e)
R = [1]
def g(x, y=R, z=(), w=0.5, v=b"ab", *, k=R, big=1 << 80, f=len, neg=-1.5): return x, y, z, w, v, k, big, f, neg
R = [2]
print(a(), g(1, z=3), g(2, k=4, big=5))
print(g.__defaults__, g.__kwdefaults__)
def same(y=R): return y
print(same() is R, same() is same(), same.__defaults__[0] is same())
same().append(3)
print(same(), R)
def number(x: float = 2.5, y: int = 1 << 70, z: "int" = R): return x, y, z
print(number(), number(1.0), number(y=3))
LIMIT = 7
HALF = 0.5
def typed(x: float = HALF, y: int = LIMIT, s: str = str(LIMIT)): return x, y, s
print(typed(), typed(1.5), [type(v).__name__ for v in typed()])
class K:
    size = 4
    other = [5]
    def m(self, a, n=size, o=other, r=R, *, q=LIMIT): return a, n, o, r, q
    @staticmethod
    def s(a, r=R): return a, r
    @classmethod
    def c(cls, a, r=R, t=()): return cls.__name__, a, r, t
    def __init__(self, v=R, w=None): self.v = v
    @property
    def p(self, d=R): return d
    def __call__(self, x=R): return x
    size = 9
k = K()
print(k.m(1), k.m(1, 2, q=0), K.s(1), k.s(2), K.c(3), k.c(4), k.v, K(1).v, k.p, k(), K.m(k, 8))
class L(K):
    def m(self, a, n=LIMIT): return super().m(a), n
print(L().m(1), L.c(1))
def typed_user(k: K, x): return k.m(x), k.s(x), k.c(x), k()
print(typed_user(k, 1), typed_user(L(), 2))
def gen(n=LIMIT, s=()):
    yield n
    yield s
print(list(gen()), list(gen(1)))
def outer(n):
    def inner(x, y=n, z=R): return x, y, z
    return inner(1), inner
print(outer(1)[0], outer(2)[0], outer(3)[1](0))
def twice(x=LIMIT): return x
first = twice
def twice(x=R): return x
print(first(), twice())
if LIMIT:
    def cond(x=LIMIT): return x
else:
    def cond(x=R): return x
print(cond())
for i in range(3):
    def loop(x=i, y=LIMIT): return x, y
    print(loop())
def callee_defaults(x=R): return x
def use(): return callee_defaults()
print(use()); callee_defaults.__defaults__ = ("new",); print(use())
def deleted(x, y=LIMIT): return y
def use2(): return deleted(1)
print(use2()); del deleted
try: use2()
except NameError as e: print("gone", e)
class Meta:
    def __init__(self, o, x=object()): self.x = x
print(Meta(1).x is Meta(2).x)
def many(n):
    for _ in range(n): same(); k.m(1)
def raising(x, y=LIMIT, z=R): raise ValueError(x, y)
def many2(n):
    for _ in range(n):
        try: raising(1)
        except ValueError as e: pass
many(1); many2(1)
before = sys.getrefcount(R)
many(1000); many2(1000)
after = sys.getrefcount(R)
print(after - before)
'''

DEFS = r'''
import sys
from dataclasses import dataclass, field
from enum import IntEnum
R = [1]
LIMIT = 7
HALF = 0.5
class Level(IntEnum):
    LOW = 1
    HIGH = 2
def g(x, y=R, z=(), w=0.5, v=b"ab", *, k=R, big=1 << 80, f=len, neg=-1.5, level=Level.HIGH):
    return x, y, z, w, v, k, big, f, neg, level
def number(x: float = 2.5, y: int = 1 << 70, z: "int" = R): return x, y, z
def typed(x: float = HALF, y: int = LIMIT, s: str = str(LIMIT), t: tuple = (1, "a")): return x, y, s, t
def gen(n=LIMIT, s=()):
    yield n
    yield s
class K:
    size = 4
    other = [5]
    def __init__(self, v=R, w=None): self.v = v
    def m(self, a, n=size, o=other, r=R, *, q=LIMIT): return a, n, o, r, q
    @staticmethod
    def s(a, r=R): return a, r
    @classmethod
    def c(cls, a, r=R, t=()): return cls.__name__, a, r, t
    def __call__(self, x=R): return x
@dataclass
class D:
    a: int
    b: int = LIMIT
    c: tuple = ()
    d: list = field(default_factory=list)
    e: Level = Level.LOW
    f: float = LIMIT
    g: bool = not LIMIT
    h: object = None
    i: int = field(default=LIMIT, kw_only=True)
    j: int = b
    k: str = "text"
@dataclass(frozen=True)
class F:
    a: int = 1
    b: tuple = (1, 2)
    c: object = Level
def first_twice(x=LIMIT): return x
once = first_twice
def first_twice(x=R): return x
R2 = R
R = [2]
LIMIT = 8
def made(): R2.append(len(R2)); return len(R2)
@dataclass
class Fac:
    a: int
    b: list = field(default_factory=list)
    c: dict = field(default_factory=dict)
    d: set = field(default_factory=set)
    e: object = field(default_factory=made)
    f: object = field(default_factory=lambda: LIMIT)
    g: K = field(default_factory=K)
    def first(self): return Fac(1), Fac(2, [3], e=0)
@dataclass
class FacChild(Fac):
    z: list = field(default_factory=lambda: [1])
def broken(): return 1 // 0
@dataclass
class Bad:
    a: int
    b: int = field(default_factory=broken)
'''

MAIN = r'''
import sys
from dataclasses import dataclass, field, replace
import defs
from defs import D, F, K, g, number, typed, gen, first_twice, once
@dataclass
class E(D):
    z: int = defs.LIMIT
@dataclass
class FacChild2(defs.Fac):
    y: dict = field(default_factory=dict)
def main():
    print(g(1)); print(g(1, z=3)); print(g(2, k=4, big=5)); print(defs.g(3, neg=0))
    print(g(1)[1] is defs.R2, g(1)[5] is defs.g(2)[1], g(1)[2] is g(2)[2], g(1)[4] is g(2)[4], g(1)[3] is g(2)[3], g(1)[6] is g(2)[6])
    print(number(), number(1.0), number(y=3)); print(typed(), typed(1.5), [type(v).__name__ for v in typed()])
    print(list(gen()), list(gen(1)), first_twice(), once())
    k = K()
    print(k.m(1), k.m(1, 2, q=0), K.s(1), k.s(2), K.c(3), k.c(4), k.v, K(1).v, k(), K.m(k, 8))
    print(D(1)); print(D(1, 2, i=3)); print(D(1).d is D(1).d, D(1).c is D(2).c, D(1) == D(1)); print(F()); print(F(2).b is F(3).b)
    print(E(1)); print(E(1, z=3)); print(replace(E(4), b=1)); print(E(1).b, E(1).e)
    def typed_user(k: K, x): return k.m(x), k.s(x), k.c(x), k()
    print(typed_user(k, 1))
    def show(o): return [v if not isinstance(v, K) else "K" for v in vars(o).values()]
    x = defs.Fac(1)
    print(show(x), show(defs.Fac(2, [5])), show(defs.Fac(2, e=1, f=2)), [show(y) for y in x.first()], show(defs.FacChild(4)), show(FacChild2(5)))
    print(defs.Fac(1).b is defs.Fac(1).b, type(defs.Fac(1).g).__name__, defs.Fac(3).e)
    try: defs.Bad(1)
    except ZeroDivisionError as e: print("bad", e)
    def many(n):
        for _ in range(n): g(1); k.m(2); K.s(1); D(1); F(); defs.Fac(1, e=1)
    many(1)
    before = sys.getrefcount(defs.R2)
    many(1000)
    after = sys.getrefcount(defs.R2)
    print(after - before)
main()
'''


def test_omitted_defaults_are_the_objects_of_the_signature(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, ONE_MODULE)


def test_omitted_defaults_of_another_module(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, MAIN, defs=DEFS)


def generated(source, name="cells"):
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift

    codegen = L1CodeGen(type_infer.infer_module(parse_and_lift(source, name + ".py", name)), ir_scaffold_mode="on")
    codegen._generate_initial_module()
    return codegen


CALLS = """
from dataclasses import dataclass, field
LIMIT = 7
def f(x, y=LIMIT, *, z=()): return x, y, z
class K:
    size = 4
    def m(self, a, n=LIMIT, s=size): return a, n, s
@dataclass
class D:
    a: int
    b: int = LIMIT
    c: list = field(default_factory=list)
def {name}(k: K): return {call}
"""


@pytest.mark.parametrize("call, callee, cells", [
    ("f(1)", "f", ("f.y", "f.z")),
    ("f(1, 2)", "f", ("f.z",)),
    ("f(1, z=2)", "f", ("f.y",)),
    ("k.m(1)", "K_m", ("K.m.n",)),
    ("D(1)", "D___init__", ("D.__init__.b", "D.__init__.c")),
])
def test_the_call_is_a_direct_one(call, callee, cells):
    codegen = generated(CALLS.format(name="calls", call=call))
    text = str(codegen.module)
    body = re.search(r"(?ms)^define [^\n]*@user_cells_calls\(.*?^}", text).group(0)
    assert re.search(r"call [^\n]*@user_cells_" + callee + r"\(", body)
    found = re.findall(r"load ptr, ptr @pcc_default_cells\.\.?([\w.]+)", body)
    assert sorted(found) == sorted(cells)


@pytest.mark.parametrize("source", [
    "def f(x=LIMIT): return x\nf.__defaults__ = (1,)\n",
    "if LIMIT:\n    def f(x=LIMIT): return x\nelse:\n    def f(x=()): return x\n",
    "def f(x=LIMIT): return x\ndef f(x=()): return x\n",
    "def f(x=LIMIT): return x\ndel f\nf = len\n",
    "def f(x=LIMIT): return x\ndef change():\n    global f\n    f = len\n",
])
def test_a_default_that_may_change_stays_with_the_function(source):
    codegen = generated("LIMIT = 7\n" + source + "def calls(): return f()\n")
    body = re.search(r"(?ms)^define [^\n]*@user_cells_calls\(.*?^}", str(codegen.module)).group(0)
    assert "@pcc_default_" not in body


def test_which_functions_keep_their_defaults_in_cells():
    """Not those that a statement of the module can take away: the defaults
    go with the function."""
    from pcc.frontends.python.codegen.default_cells import functions_with_cells
    from pcc.frontends.python.py_lift import parse_and_lift

    source = """
def kept(x=()): pass
def deleted(x=()): pass
def remove():
    global deleted
    del deleted
class K:
    def kept(self, x=()): pass
    def deleted(self, x=()):
        for _ in x:
            try: pass
            except ValueError: del K.deleted
    def replaced(self, x=()): pass
    def wrapped(self, x=()): pass
    wrapped = staticmethod(wrapped)
K.replaced, other = 1, 2
"""
    found = functions_with_cells(parse_and_lift(source, "cells.py", "cells").body)
    assert set(found) == {("", "kept"), ("", "remove"), ("K", "__init__"), ("K", "kept")}
