"""super() kept as a value, super() errors and the __class__ cell.

``s = super(B, self)`` and ``super()`` without arguments make super objects
whose attributes follow the MRO after the given class; wrong arguments raise
CPython's TypeError, ``__class__`` reads the defining class in every operand
position, and nested classes call their own bases. A super() call borrows
the defining class; repeating it leaves the class alive. The instance that
super().__new__(cls) returns can be stored straight into a class attribute.
A super() call reaches whatever the receiver's MRO has next: a method of
another kind, signature or default than the declared parent's, one that a
metaclass or an assignment put there, or any other object.
Each program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'super_calls': '''\
import gc
class A:
    k = "A.k"
    live = 0
    def __init__(self, x=0, *, y=1): self.x = x; self.y = y; A.live += 1
    def __del__(self): A.live -= 1
    def who(self, *a): return ("A", self.x, a)
    @classmethod
    def make(cls, v): return cls.__name__, v
    @staticmethod
    def st(v): return v * 2
    @property
    def pr(self): return self.x + 1
    def __len__(self): return 9
class M(A):
    def who(self, *a):
        s = super()
        return ("M",) + s.who(*a)
class B(M):
    k = "B.k"
    def __init__(self, x):
        sup = super(B, self)
        sup.__init__(x, y=5)
        self.sup = None
    def who(self, *a): return "B"
    def parts(self):
        s = super()
        t = super(M, self)
        return s.k, t.who(1), s.who(2, 3), s.make(4), s.st(5), s.pr, type(s), s.__thisclass__, s.__self__ is self, s.__self_class__, isinstance(s, super)
    def bad(self):
        s = super()
        try: s.nope
        except AttributeError as e: return str(e)
    def special(self):
        s = super()
        try: return len(s)
        except TypeError as e: return str(e), s.__len__()
    @classmethod
    def make(cls, v):
        s = super()
        return s.make(v), s.__self__ is cls
    def keep(self): return [super(), super(B, self)]
b = B(3)
for r in b.parts(): print(r)
print(b.bad(), b.special(), B.make(7), b.who(), b.x, b.y)
ks = b.keep(); print(ks[0].who(0), ks[1].pr, getattr(ks[0], "k"), hasattr(ks[0], "zz"))
def outside(o):
    s = super(B, o); return s.who(9), super(M, o).who(8)
print(outside(b))
for f in (lambda: super(A, 5), lambda: super(5, b), lambda: super(B, A(1))):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
def noarg():
    try: s = super()
    except RuntimeError as e: return str(e)
def onearg(a):
    try: s = super()
    except RuntimeError as e: return str(e)
print(noarg(), onearg(1))
def loop():
    for i in range(50): B(i).parts(); B(i).keep(); super(M, B(i)).who(1)
loop(); del ks, b; gc.collect(); print(A.live)
def local(tag):
    class L(A):
        def who(self, *a):
            s = super()
            return tag, s.who(*a), str(__class__), [x for x in (super().pr, s.pr)]
        def later(self):
            q = [super().who(i) for i in range(2)]
            return q, (lambda: super(L, self).who("lam"))()
    return L(3)
o = local("t"); print(o.who(1), o.later())
''',
    'super_objects': '''\
class A:
    def __init__(self, x=0): self.x = x
class B(A):
    def __init__(self, x):
        sup = super(B, self)
        sup.__init__(x)
print(B(4).x)
''',
    'class_cell': '''\
class A:
    def f(self): return [__class__, (__class__, 1), str(__class__), isinstance(self, __class__)]
    def g(self, o): return id(__class__) == id(A), max(__class__, __class__, key=id), o(__class__)
print(A().f(), A().g(repr))
''',
    'nested_class_super': '''\
class Action:
    def __init__(self, option_strings, dest, help=None): self.o = option_strings; self.dest = dest; self.help = help
class Sub(Action):
    class Pseudo(Action):
        def __init__(self, name, aliases, help):
            metavar = dest = name
            if aliases:
                metavar += ' (%s)' % ', '.join(aliases)
            sup = super(Sub.Pseudo, self)
            sup.__init__(option_strings=[], dest=dest, help=help)
            self.metavar = metavar
    def __init__(self): super().__init__([], "x"); self.l = []
    def add(self, n, al):
        c = self.Pseudo(n, al, "h"); self.l.append(c); return c
s = Sub(); c = s.add("add", ["plus", "more"]); print(c.metavar, c.dest, c.help, c.o, isinstance(c, Action), type(c).__qualname__)
''',
    'repeated_super_keeps_the_class': '''\
from typing import Generic, Protocol, TypeVar
T = TypeVar("T")
class Base:
    count = 0
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        Base.count += 1
    def name(self): return "base"
class Mid(Base):
    def name(self): return "mid>" + super().name()
m = Mid()
names = [m.name() for _ in range(500)]
for i in range(300):
    class Leaf(Base): pass
    class Shape(Protocol):
        def area(self) -> float: ...
    class Box(Generic[T]): pass
print(names[-1], len(names), Base.count, Leaf.__name__, Shape._is_protocol, Box.__parameters__)
print(Base.__name__, Mid.__mro__[1].__name__, Generic.__name__, Protocol.__name__)
''',
    'super_new_of_a_known_base': '''\
class Base:
    def __new__(cls, value="0", context=None, *, scale=1):
        self = object.__new__(cls)
        self.value = value, context, scale
        return self
class Middle(Base): pass
class Short(Middle):
    def __new__(cls, value, unit="EUR"):
        self = super().__new__(cls, value)
        self.unit = unit
        return self
class Named(Base):
    def __new__(cls, value): return super(Named, cls).__new__(cls, scale=2, value=value)
class Packed(Base):
    def __new__(cls, *args, **kwargs): return super().__new__(cls, *args, **kwargs)
class Mixin:
    def extra(self): return "extra"
class Mixed(Base, Mixin):
    def __new__(cls, value): return super().__new__(cls, value)
class Other(Base):
    def __new__(cls, value): return super().__new__(Short, value)
class Lower(Short):
    def __new__(cls): return super().__new__(cls, 3, unit="USD")
for cls, args in ((Short, (1,)), (Named, (2,)), (Packed, (3, 4)), (Packed, ()), (Mixed, (5,)), (Other, (6,)), (Lower, ())):
    made = cls(*args)
    print(cls.__name__, type(made).__name__, made.value, getattr(made, "unit", None))
print(Mixed(1).extra(), Short(2, "GBP").unit)
''',
    'super_new_result_stored': '''\
class NotConstant:
    _obj = None
    def __new__(cls):
        if NotConstant._obj is None:
            NotConstant._obj = super().__new__(cls)
        return NotConstant._obj
    def __repr__(self): return "<NOT CONSTANT>"
class Plain:
    def __new__(cls, *args):
        self = super().__new__(cls)
        self.args = args
        return self
class Child(Plain): pass
a = NotConstant()
items = [Plain(i) for i in range(200)]
print(a, a is NotConstant(), type(a).__name__)
print(items[-1].args, type(Child(5)).__name__, Child(6, 7).args)
''',
    'metaclass_parents': '''\
"""super() reaches classmethods and staticmethods of a class that its metaclass made."""


class Meta(type):
    def __new__(mcs, name, bases, namespace):
        namespace["tag"] = name.lower()
        return super().__new__(mcs, name, bases, namespace)


class Made(metaclass=Meta):
    @classmethod
    def kind(cls, extra="-"):
        return "Made.kind", cls.__name__, extra

    @staticmethod
    def add(left, right=1):
        return left + right

    def plain(self, value):
        return "Made.plain", value


class Child(Made):
    def kind(self):
        return super().kind(extra="+")

    def add(self):
        return super().add(2), super().add(2, 5)

    def plain(self, value):
        return super().plain(value + 1)

    @classmethod
    def through_class(cls):
        return super().kind()


class Root:
    @classmethod
    def kind(cls, extra="-"):
        return "Root.kind", cls.__name__, extra

    @staticmethod
    def add(left, right=1):
        return "Root.add", left, right

    def plain(self, value):
        return "Root.plain", value


class Mixin(Root):
    """Its super() call reaches Middle, which no base of Mixin names."""

    def ask(self):
        return super().kind(), super().add(3), super().plain(4)


class MiddleMeta(type):
    def __new__(mcs, name, bases, namespace):
        return super().__new__(mcs, name, bases, dict(namespace))


class Middle(Root, metaclass=MiddleMeta):
    @classmethod
    def kind(cls, extra="-"):
        return "Middle.kind", cls.__name__, extra

    @staticmethod
    def add(left, right=1):
        return "Middle.add", left, right

    def plain(self, value):
        return "Middle.plain", value


class Both(Mixin, Middle):
    pass


class Swapped(type):
    """Its classes get another object than the one the body defined."""

    def __new__(mcs, name, bases, namespace):
        namespace["answer"] = classmethod(lambda cls: ("swapped", cls.__name__))
        return super().__new__(mcs, name, bases, namespace)


class Declared(metaclass=Swapped):
    def answer(self):
        return "declared"


class Asks(Declared):
    def answer(self):
        return super().answer()


child = Child()
print(child.kind(), child.add(), child.plain(1), Child.through_class(), Child.tag)
print(Mixin().ask())
print(Both().ask())
print(Asks().answer())
''',
    'cooperative_kinds': '''\
class Root:
    def f(self, a):
        return "Root.f", a

    @staticmethod
    def s(a):
        return "Root.s", a

    @classmethod
    def c(cls, a):
        return "Root.c", a

    def n(self) -> int:
        return 1

    @staticmethod
    def sn(a: int) -> int:
        return a


class Mixin(Root):
    def f(self, a):
        return "Mixin", super().f(a)

    def s(self, a):
        return "Mixin", super().s(a)

    def c(self, a):
        return "Mixin", super().c(a)

    def n(self) -> int:
        return super().n() + 100

    def sn(self, a):
        return super().sn(a) + 100


class Middle(Root):
    def f(self, a, b="default"):
        return "Middle.f", a, b

    def s(self, a, b="default"):
        return "Middle.s", type(self).__name__, a, b

    def c(self, a, b="default"):
        return "Middle.c", type(self).__name__, a, b

    def n(self) -> int:
        return 2

    @staticmethod
    def sn(a: int) -> int:
        return a * 2


class Both(Mixin, Middle):
    pass


b = Both()
print(b.f(1))
print(b.n())
print(b.sn(4))
print(b.s(1))
print(b.c(1))
''',
    'cooperative_metaclass': '''\
"""The same cooperative calls, the class in the middle made by a metaclass."""


class Copies(type):
    def __new__(mcs, name, bases, namespace):
        return super().__new__(mcs, name, bases, dict(namespace))


class Root:
    def n(self) -> int:
        return 1

    def x(self) -> float:
        return 0.5

    @staticmethod
    def sn(a: int) -> int:
        return a

    @classmethod
    def cn(cls, a: int) -> int:
        return a

    def nothing(self) -> None:
        print("Root.nothing")


class Mixin(Root):
    def n(self) -> int:
        return super().n() + 100

    def x(self) -> float:
        return super().x() + 100

    def sn(self, a):
        return super().sn(a) + 100

    def cn(self, a):
        return super().cn(a) + 100

    def nothing(self) -> None:
        super().nothing()


class Middle(Root, metaclass=Copies):
    def n(self) -> int:
        return 2

    def x(self) -> float:
        return 1.5

    @staticmethod
    def sn(a: int) -> int:
        return a * 2

    @classmethod
    def cn(cls, a: int) -> int:
        return a * 3

    def nothing(self) -> None:
        print("Middle.nothing")


class Both(Mixin, Middle):
    pass


for item in (Mixin(), Both()):
    print(item.n(), item.x(), item.sn(4), item.cn(4))
    item.nothing()
''',
    'replaced_methods': '''\
"""Cooperative calls whose target changes after the classes were made."""


class Root:
    def f(self, a):
        return "Root.f", a

    @classmethod
    def c(cls, a):
        return "Root.c", cls.__name__, a

    def keywords(self, a, *rest, key=1, **more):
        return "Root.keywords", a, rest, key, sorted(more.items())

    def fails(self, a):
        raise ValueError(a)


class Child(Root):
    def f(self, a):
        return "Child", super().f(a)

    def c(self, a):
        return super().c(a)

    def keywords(self, *args, **kwargs):
        return super().keywords(*args, **kwargs)

    def spelled(self):
        return super().keywords(1, 2, 3, key=4, other=5)

    def fails(self, a):
        return super().fails(a)

    def two(self, a):
        return super(Child, self).f(a)


class Other(Root):
    def f(self, *args, **kwargs):
        return "Other.f", args, kwargs

    def keywords(self, a, *rest, key=1, **more):
        return "Other.keywords", a, rest, key, sorted(more.items())


class Both(Child, Other):
    pass


def show():
    for item in (Child(), Both()):
        print(item.f(1), item.c(2), item.two(3))
        print(item.keywords(1, 2, key=3, z=4), item.spelled())


def text(call, *args):
    try:
        print(call(*args))
    except Exception as error:
        print(type(error).__name__, error)


show()
text(Child().fails, 9)
Root.f = lambda self, a: ("replaced", a)
Other.keywords = lambda self, *args, **kwargs: ("replaced", args, kwargs)
show()


class Callable:
    def __call__(self, *args):
        return "called", args


Root.f = Callable()
Root.c = staticmethod(lambda a: ("static", a))
Other.f = property(lambda self: lambda a: ("from property", type(self).__name__, a))
show()
Other.f = 5
text(Both().f, 1)
del Other.f
text(Both().f, 1)
del Root.f
text(Both().f, 1)


class Counted:
    """A receiver that is not the first argument any more."""

    def f(self):
        return "Counted"


class Rebound(Counted):
    def f(self):
        self = 5
        return super().f()


text(Rebound().f)


class Chain:
    made = []

    def __init__(self, **kwargs):
        self.made.append(("Chain", sorted(kwargs)))


class Left(Chain):
    def __init__(self, left=0, **kwargs):
        super().__init__(**kwargs)
        self.left = left


class Right(Chain):
    def __init__(self, right=0, **kwargs):
        super().__init__(**kwargs)
        self.right = right


class Bottom(Left, Right):
    def __init__(self, bottom, **kwargs):
        super().__init__(**kwargs)
        self.bottom = bottom


b = Bottom(1, left=2, right=3, extra=4)
print(b.left, b.right, b.bottom, b.made)
''',
    'cooperative_defaults': '''\
"""What a super() call omits is the reached method's default, not the declared parent's."""


class Root:
    def f(self, a, b=1, *, c=2, d="Root"):
        return "Root.f", a, b, c, d

    @staticmethod
    def s(a, b=1):
        return "Root.s", a, b

    @classmethod
    def k(cls, a=1, *rest, z=0):
        return "Root.k", cls.__name__, a, rest, z


class Child(Root):
    def f(self, a):
        return super().f(a), super().f(a, c=5), super().f(a, b=6), super().f(a, 7, d=8), super().f(a, 1, c=2, d=3)

    def s(self, a):
        return super().s(a), super().s(a, 5), super().s(a, b=6), super().s(b=1, a=2)

    def k(self):
        return super().k(), super().k(2), super().k(2, 3, 4), super().k(2, 3, z=4), super().k(z=4), super().k(a=4)


class Other(Root):
    def f(self, a, b="b", *, c="c", d="d", **more):
        return "Other.f", a, b, c, d, more

    @staticmethod
    def s(a, b="b"):
        return "Other.s", a, b

    @classmethod
    def k(cls, a="a", *rest, z="z"):
        return "Other.k", cls.__name__, a, rest, z


class Both(Child, Other):
    pass


for item in (Child(), Both()):
    print(item.f(1))
    print(item.s(1))
    print(item.k())
''',
    'call_operands': '''\
"""super() calls across suspension points, and what an argument's exception leaves."""
import gc


class Turn:
    def __await__(self):
        yield


def run(coroutine):
    while True:
        try:
            coroutine.send(None)
        except StopIteration as finished:
            return finished.value


class Root:
    async def work(self, value, more=1):
        await Turn()
        return "Root.work", value, more

    def steps(self, value):
        yield "Root", value
        yield value

    def plain(self, value):
        return "Root.plain", value


class Child(Root):
    async def work(self, value):
        first = await super().work(await self.given(value))
        second = await super().work(value, more=await self.given(2))
        return first, second, super().plain(await self.given(3))

    async def given(self, value):
        await Turn()
        return value + 100

    def steps(self, value):
        got = yield from super().steps(value)
        yield super().plain((yield "ask")), got


class Other(Root):
    async def work(self, value, more="Other"):
        await Turn()
        return "Other.work", value, more

    def plain(self, *values):
        return "Other.plain", values


class Both(Child, Other):
    pass


for made in (Child(), Both()):
    print(run(made.work(1)))
    steps = made.steps(5)
    print(next(steps), next(steps), next(steps), steps.send("sent"))


class Token:
    live = 0

    def __init__(self):
        Token.live += 1

    def __del__(self):
        Token.live -= 1


class Fails(Child, Token):
    def __init__(self):
        Token.__init__(self)

    def plain(self, value):
        return super().plain(self.bad())

    def dynamic(self, *values):
        return super().plain(*values, self.bad())

    def bad(self):
        raise ValueError("argument")


class FailsBetween(Fails, Other):
    pass


for kind in (Fails, FailsBetween):
    for name in ("plain", "dynamic"):
        for _ in range(3):
            item = kind()
            try:
                getattr(item, name)(1)
            except ValueError as error:
                message = str(error)
            del item
        gc.collect()
        print(kind.__name__, name, message, Token.live)


class Moves(Root):
    """An assignment expression in an argument rebinds the receiver."""

    def plain(self, value):
        return super().plain((self := None, value))


class MovesBetween(Moves, Other):
    pass


print(Moves().plain(1), MovesBetween().plain(2))


class Extra(Root):
    def plain(self, value, **more):
        return "Extra.plain", value, more


class FailsExtra(Extra, Token):
    def __init__(self):
        Token.__init__(self)

    def plain(self, value, **more):
        return super().plain(Token(), **more, extra=self.bad())

    def bad(self):
        raise ValueError("keyword")


for _ in range(3):
    try:
        FailsExtra().plain(1, a=2)
    except ValueError as error:
        message = str(error)
gc.collect()
print(message, Token.live)
''',
}


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_super_matches_cpython(tmp_path, name):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / f"{name}.py"
    binary = tmp_path / f"{name}.out"
    source.write_text(_PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    # The provenance probe reports a reference released more often than taken.
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
