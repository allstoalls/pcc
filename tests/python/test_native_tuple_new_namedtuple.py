"""tuple's own methods, tuple.__new__ and collections.namedtuple.

tuple.__repr__, index, count and the other methods of the tuple type object
take their receiver as the first argument and raise CPython's errors for
wrong ones. tuple.__new__(cls, iterable) builds an instance of a tuple
subclass, also through super(), from classes made with type() and in a class
namespace built by hand; super().__new__ of list, dict and set subclasses
makes an empty instance. namedtuple
follows CPython's: field names are checked, defaults, rename, _make,
_replace, _asdict, _fields and _field_defaults, and the instances format,
compare and unpack as tuples, also under %. Each program prints the same in
CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'tuple_methods': r'''
def r(v): return tuple.__repr__(v)
print(r((1, 2)), tuple.__len__((1, 2)), tuple.__eq__((1,), (1,)), tuple.__add__((1,), (2,)), tuple.index((4, 5), 5), tuple.count((4, 4), 4), tuple.__hash__((1, 2)) == hash((1, 2)), tuple.__getitem__((7, 8), 1), tuple.__lt__((1,), (2,)), tuple.__getnewargs__((1, 2)), tuple.__contains__((1, 2), 3))
class T(tuple):
    def __eq__(self, o): return "no"
    def __len__(self): return 99
    def __repr__(self): return "T" + tuple.__repr__(self)
    __hash__ = tuple.__hash__
t = T((1, 2)); print(t, tuple.__eq__(t, (1, 2)), tuple.__len__(t), len(t), t == 1)
for f in (lambda: tuple.__repr__([1]), lambda: tuple.index((1,), 2), lambda: tuple.__len__()):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
import collections
class D(dict): pass
for f in (lambda: tuple.index(), lambda: tuple.index((1,)), lambda: tuple.index((1,), 1, 2, 3, 4), lambda: tuple.count((1,)), lambda: tuple.count([1], 1), lambda: tuple.__eq__((1,)), lambda: tuple.__len__((1,), 2), lambda: tuple.__getnewargs__((1,), 2), lambda: tuple.__new__(int), lambda: tuple.__new__(5), lambda: "%s %s" % T((1, 2)), lambda: b"%d" % T((1,)), lambda: "%s" % T((1, 2))):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
''',
    'dynamic_tuple_class': r'''
# What dynamic tuple classes can do today.
def _new(cls, x, y=5): return tuple.__new__(cls, (x, y))
def _repr(self): return "P" + tuple.__repr__(self)
ns = {"__slots__": (), "__new__": _new, "__repr__": _repr, "_fields": ("x", "y"), "x": property(lambda s: s[0]), "y": property(lambda s: s[1])}
try:
    P = type("P", (tuple,), ns)
    p = P(1)
    print(p, p.x, p.y, len(p), isinstance(p, tuple), P.__name__, p == (1, 5), P._fields)
    class Q(P):
        def more(self): return self.x + self.y
        @property
        def z(self): return self[0] * 10
    q = Q(3, 4); print(q, q.more(), q.z, type(q).__name__, isinstance(q, P), hash(q) == hash((3, 4)), q[0], q[:1], [*q])
    print(Q.__new__(Q, 8))
except Exception as e: print(type(e).__name__, e)
class T(tuple):
    __slots__ = ()
    def __new__(cls, x, y=5): return tuple.__new__(cls, (x, y))
    @property
    def x(self): return self[0]
t = T(1); print(t, t.x, len(t))
''',
    'tuple_new_receivers': r'''
class O(tuple):
    __slots__ = ()
    def s(self): return len(self)
class D(tuple):
    def s(self): return sum(self)
def t(f):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
t(lambda: (O((1, 2)), O([3]).s(), type(O()).__name__, O((1, 2)) == (1, 2)))
t(lambda: (D((1, 2)).s(), D((1, 2))[1]))
class A(tuple):
    def __new__(cls, *a): return super().__new__(cls, a)
    def s(self): return len(self)
t(lambda: (A(1, 2), type(A(1)).__name__, A(1, 2, 3).s()))
class B(tuple):
    def __new__(cls, *a): return tuple.__new__(cls, a)
    def s(self): return len(self)
t(lambda: (B(1, 2), type(B(1)).__name__, B(1, 2, 3).s()))
def f(c, v): return tuple.__new__(c, v)
t(lambda: (type(f(O, [1])).__name__, f(tuple, "ab"), f(O, "ab").s()))
t(lambda: tuple.__new__(int, (1,)))
t(lambda: tuple.__new__(O))
g = tuple.__new__
t(lambda: (type(g(O, [1, 2])).__name__, g(O, [1, 2])))
t(lambda: (type(O.__new__(O, [1, 2])).__name__, O.__new__(O, [1, 2])))
class I(int):
    def __new__(cls, v): return int.__new__(cls, v + 1)
t(lambda: (I(4), type(I(1)).__name__))
''',
    'tuple_subclass_super_new': r'''
class A(tuple):
    def __new__(cls, *a): return super().__new__(cls, a)
class B(tuple):
    def __new__(cls, *a): return tuple.__new__(cls, a)
A(1); B(1)
''',
    'container_subclass_super_new': r'''
def t(f):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
class L(list):
    def __new__(cls, *a): return super().__new__(cls)
    def s(self): return len(self)
t(lambda: (L([1, 2]).s(), L([1]), type(L()).__name__))
class M(dict):
    def __new__(cls, *a): return super().__new__(cls)
t(lambda: (M({1: 2}), type(M()).__name__))
class S(set):
    def __new__(cls, *a): return super().__new__(cls)
t(lambda: (S([1]), type(S()).__name__))
''',
    'namedtuple': r'''
import collections
from collections import namedtuple
P = namedtuple("P", "x y")
p = P(1, y=2)
print(p, p.x, p.y, p[0], len(p), isinstance(p, tuple), P.__name__, p == (1, 2), P._fields, type(p) is P, issubclass(P, tuple), P.__doc__, P.__mro__)
print(p._replace(x=5), p._asdict(), P._make([7, 8]), hash(p) == hash((1, 2)), [*p], p + (3,), p[:1], p < (1, 3), sorted([P(2, 1), p]), p.count(1), p.index(2), {p: 1}[(1, 2)])
def t(f, *a, **k):
    try: print(f(*a, **k))
    except Exception as e: print(type(e).__name__, e)
t(P); t(P, 1); t(P, 1, 2, 3); t(P, 1, z=3); t(P, 1, 2, x=3); t(P._make, [1]); t(p._replace, q=1)
D = namedtuple("D", ["a", "b", "c"], defaults=(5, 6))
print(D(1), D(1, 2), D(c=0, a=9), D._field_defaults); t(D); t(D, 1, 2, 3, 4)
t(namedtuple, "X", "a a"); t(namedtuple, "X", "_a"); t(namedtuple, "X", "class"); t(namedtuple, "1X", "a"); t(namedtuple, "X", "a", defaults=(1, 2))
print(namedtuple("R", "class _x ok ok", rename=True)._fields, namedtuple("E", "")(), namedtuple("O", "one")(3))
class TokenInfo(collections.namedtuple('TokenInfo', 'type string')):
    def __repr__(self): return "TI" + repr(self._replace(type=self.double)._asdict())
    @property
    def double(self): return self.type * 2
i = TokenInfo(3, "s"); print(i, i.double, TokenInfo._make([4, "t"]).double, type(i._replace(type=1)).__name__, isinstance(i, TokenInfo), i == (3, "s"))
a, (b, c) = 1, p; print(a, b, c)
class Q(P):
    __slots__ = ()
    def __new__(cls, v): return super().__new__(cls, v, v + 1)
    def total(self): return self.x + self.y
print(Q(3), Q(3).total())
try: p.x = 4
except AttributeError as e: print(type(e).__name__)
for x, y in [P(1, 2), P(3, 4)]: print(x, y)
print("%s-%s" % p, "{0.x}".format(p), f"{p.y}", repr([p]), str(p), P(1, P(2, 3)))
''',
    'type_made_subclass_new': r'''
def t(f):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
def mk(base): return type("B", (base,), {})
class A(mk(object)):
    def __new__(cls, *a):
        s = super().__new__(cls); s.v = a; return s
t(lambda: (type(A(1)).__name__, A(1, 2).v))
class C(mk(tuple)):
    def __new__(cls, *a): return super().__new__(cls, a)
t(lambda: (C(1, 2), type(C()).__name__))
class C0(mk(tuple)):
    def __new__(cls, *a): return super().__new__(cls)
t(lambda: (C0(1, 2), len(C0())))
class I(mk(int)):
    def __new__(cls, a): return super().__new__(cls, a + 1)
t(lambda: (I(2), I(2) + 1))
class S(mk(str)):
    def __new__(cls, a): return super().__new__(cls, a + "!")
t(lambda: (S("a"), type(S("")).__name__))
class N(mk(object)):
    def __new__(cls, k, *, w=2):
        s = object.__new__(cls); s.k = k + w; return s
    def __init__(self, k, **kw): self.j = k
class N2(N):
    def __new__(cls, k): return super().__new__(cls, k, w=5)
t(lambda: (N(1).k, N2(1).k, N2(3).j))
''',
}


def _outputs(tmp_path, name, program):
    """CPython's and the self-backend program's standard output."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_tuple_programs_match_cpython(tmp_path, name):
    expected, native = _outputs(tmp_path, name, _PROGRAMS[name])
    assert native == expected
