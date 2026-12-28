"""Type parameters and ``type`` statements in native programs.

Python reference 8.10 and 7.14: ``def f[T]``, ``class C[T]`` and
``type A = ...`` stopped the compiler. Each program is compiled by pcc, run
natively and compared with CPython.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python.py_lift import parse_and_lift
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


def test_class_scope_alias_has_an_evaluator_and_a_namespace_cell():
    module = parse_and_lift("class C:\n    Item = int\n    type A = Item\n", "source.py", "source")
    cls = next(item for item in module.body if getattr(item, "name", None) == "C")
    cell = cls.body[-1]
    assert cell.targets[0].ident == "__classdictcell__"
    assert cell.value.ident.startswith("_pcc_type_namespace_")
    assert any(getattr(item, "name", "").startswith("_pcc_type_evaluator_") for item in module.body)


# Language Reference 4.2.3 and 4.2.4. Compare execution inside the body,
# in each construction hook and after the class name has been rebound.
CLASS_ALIASES = r"""
Item = "module"


class Hook:
    def __set_name__(self, cls, name):
        cls.Item = "hook"
        print("hook", cls.DuringHook.__value__)


class Base:
    Item = "base"

    def __init_subclass__(cls):
        print("init", cls.AtInit.__value__)


class C(Base):
    Item = int
    type Early = Item
    print("body", Early.__value__ is int)
    type DuringHook = Item
    type AtInit = Item
    type Late = Item
    type Forward = later
    type Removed = Item
    type Conditional = later if True else missing
    type Deferred[T: Item = later] = T
    type Missing = undefined
    type Hidden = __token
    __token = 23
    later = str
    hook = Hook()


def make(n):
    class Local:
        value = n
        type Alias = value
    return Local.Alias


class Descriptor:
    def __get__(self, instance, owner):
        raise AssertionError("the evaluator must read the raw namespace")


class Owner:
    entry = Descriptor()
    type A = entry


def replace(cls):
    return cls.Result


@replace
class Replaced:
    key = 37
    type Result = key


def check():
    C.Item = "new"
    print(C.Early.__value__ is int, C.Late.__value__, C.Forward.__value__ is str)
    C.Item = "changed"
    print(C.Late.__value__, C.Late.evaluate_value(), C.Conditional.__value__ is str)
    param = C.Deferred.__type_params__[0]
    print(param.__bound__, param.__default__ is str, C.Deferred.__value__ is param)
    del C.Item
    print(C.Removed.__value__, C.Hidden.__value__)
    print(Owner.A.__value__ is Owner.__dict__["entry"], Replaced.__value__)
    a, b = make(41), make(43)
    print(a.__value__, b.__value__, a is not b)
    try:
        C.Missing.__value__
    except NameError:
        print("not bound")
    C.undefined = 47
    print(C.Missing.__value__, "__classdictcell__" in C.__dict__)
    try:
        type("Broken", (), {"__classdictcell__": 7})
    except TypeError as error:
        print(str(error))


check()
"""


def test_class_scope_evaluation_matches_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "aliases.py"
    binary = tmp_path / "aliases.out"
    source.write_text(CLASS_ALIASES, encoding="utf-8")
    reference = subprocess.run([sys.executable, "-I", "-S", str(source)],
                               timeout=20, check=True, capture_output=True)
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], timeout=20, capture_output=True)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, reference.stderr)
