"""Type parameters and ``type`` statements in native programs.

Python reference 8.10 and 7.14: ``def f[T]``, ``class C[T]`` and
``type A = ...`` stopped the compiler. Each program is compiled by pcc, run
natively and compared with CPython.
"""

from __future__ import annotations

import pytest

from pcc.frontends.python.py_lift import LiftError, parse_and_lift
from tests.python.test_match_class_patterns import _cpython, _native

SCOPES = '''\
from typing import Sequence


def first[T](items: list[T], default: T | None = None) -> T | None:
    for item in items:
        chosen: T = item
        return chosen
    return default


class Box[T]:
    """A box."""

    size: int = 1

    def __init__(self, value: T) -> None:
        self.value = value

    def get(self) -> T:
        return self.value

    def param(self):
        return T

    def swap[U](self, other: U) -> "Box[U]":
        def inner():
            return (T, U)
        self.pair = inner()
        return Box(other)


class Pair[K, V: int](Box[K]):
    def __init__(self, k: K, v: V):
        super().__init__(k)
        self.v = v

    kinds = [K, V]
    lazy = staticmethod(lambda: (K, V))


class Bounded[T: "later", U: (int, str), W = Later]:
    pass


class Later:
    pass


type Number = int
type Pairs[A] = list[A]
type Loop = tuple[Loop, int] | Missing
type Seq = Sequence[int]


def add(a: Number, b: Number) -> Number:
    return a + b


class Shape[T]:
    T = 5
    seen = T

    def see(self):
        return T


def outer():
    def local[Q](x: Q):
        return Q, x

    class Inner[Q]:
        def q(self):
            return Q
    type Mine = Q2
    Q2 = 7
    return local(3), Inner().q(), Mine.__value__


def shadow[T](T):
    return T


def comp[T](xs):
    return [T for T in xs], (lambda T: T)(4)


class C2[T]:
    def f(self): return [(T, x) for x in range(2)]


T = "module T"
print(first([3, 4]), first([], "d"), T)
b = Box(3)
print(b.get(), b.param(), b.swap("x").get(), b.pair, Box.__doc__)
print(Box.__type_params__, Box.__parameters__, Box.__mro__[1:], Box[int], Box[int](4).get())
p = Pair("k", 9)
print(p.get(), p.v, Pair.kinds, Pair.lazy(), Pair.__parameters__, Pair[str, int])
print(isinstance(p, Box), hasattr(Box, "T"), b.param() is Box.__type_params__[0])
t, u, w = Bounded.__type_params__
print(t.__bound__, u.__constraints__, w.__default__ is Later, w.has_default(), t.has_default(), u.__bound__)
print(Number, Number.__value__, type(Number).__name__, Pairs.__type_params__, Pairs[int], Pairs.__value__)
try:
    Loop.__value__
except NameError as e:
    print(e)
try:
    Number[int]
except TypeError as e:
    print(e)
print(add(2**70, 1), add("a", "b"))
print(Shape.seen, Shape().see(), Shape.T)
print(outer())
print(C2[int], C2.f.__name__, Pairs[Number])
print(shadow(1), comp([1, 2]))
print(T)
print(first.__type_params__, first.__name__)
'''

DATACLASSES = '''\
from dataclasses import dataclass, fields


class Data:
    pass


@dataclass(frozen=True)
class Cons[A](Data):
    head: A
    tail: "Data"


@dataclass(frozen=True)
class Nil[A](Data):
    pass


def total[A](xs) -> int:
    match xs:
        case Cons(h, t):
            return h + total(t)
        case Nil():
            return 0


def ident[**P, *Ts](x: P) -> tuple[*Ts]:
    return x


xs = Cons(1, Cons(2, Nil()))
print(xs, total(xs), xs == Cons(1, Cons(2, Nil())), hash(xs) == hash(Cons(1, Cons(2, Nil()))))
print([(f.name) for f in fields(Cons)], Cons.__parameters__, ident(4))
'''

# A name no enclosing scope binds is a module name: looked up when the
# function runs, and no error where it is made.
LATE_NAMES = '''\
def outer(x):
    a = lambda: (x, Later)
    def b():
        def c():
            return Never, x
        return Later + 1, c
    fs = [lambda y=i: (y, x, Later) for i in range(2)]
    return a, b, fs
a, b, fs = outer(1)
Later = 5
print(a(), b()[0], [f() for f in fs])
try:
    b()[1]()
except NameError as e:
    print(e)
class K:
    def m(self):
        def inner():
            return self.v, Other
        return inner
k = K(); k.v = 3
f = k.m()
Other = 9
print(f())
def rec(n):
    def go(m):
        return 0 if m == 0 else 1 + go(m - 1)
    return go(n)
print(rec(5))
'''


ANNOTATIONS = '''\
from typing import Optional

Nat = int
Text = str
Same = Text


class Real:
    v = 4


Alias = Real


class List:
    """Shares only its name with typing.List."""

    def __class_getitem__(cls, item):
        return cls

    def __init__(self, n):
        self.n = n


def after(x: Nat) -> Nat:
    return x + 1


def zero() -> Nat:
    return 0


def text(t: Same, r: Alias) -> Text:
    v: Nat = 3
    w: Same = "s"
    return t + w * v + str(isinstance(r, Alias)) + str(r.v)


def make(n: int) -> List[int]:
    return List(n)


def same(x: List) -> Optional[List]:
    return x


class Keys:
    def __class_getitem__(cls, key):
        return key


items = (1, 2)
print(after(2), after(2.5), zero(), text("a", Real()))
print(make(3).n, same(make(4)).n)
print(Keys[*items], Keys[0, *items, 3], Keys[*[]])
'''


@pytest.mark.parametrize("program", [SCOPES, DATACLASSES, LATE_NAMES, ANNOTATIONS],
                         ids=["scopes", "dataclasses", "late-names", "annotations"])
def test_programs_agree_with_cpython(tmp_path, program):
    expected = _cpython(tmp_path, program)
    assert _native(tmp_path, program) == expected


@pytest.mark.parametrize("source", [
    "class C[*Ts]: pass\n",
    "def f[**P]():\n    return P\n",
    "type A[*Ts] = tuple[*Ts]\n",
    "class C:\n    Item = int\n    type A = Item\n",
])
def test_what_has_no_run_time_value_is_reported(source):
    with pytest.raises(LiftError, match="PCC-PY-TYPE-PARAMS-UNIMPLEMENTED"):
        parse_and_lift(source, "source.py", "source")
