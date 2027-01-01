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
from pathlib import Path
import re
import subprocess
import sys

import pytest

_PROGRAMS = {
    'evaluated_singleton': '''\
import collections.abc
import logging
import typing
exec("""
class Token:
    cached = None
    def __new__(cls):
        if cls.cached is None:
            cls.cached = super().__new__(cls)
        return cls.cached

print(Token() is Token())
proxy = super(Token, Token)
print(proxy.__thisclass__ is Token, proxy.__self_class__ is Token, proxy.__self__ is Token)
""")
''',
    'explicit_entry': '''\
class Root:
    def take(self, value):
        if value is None:
            raise ValueError("no value")
        return value

class Child(Root):
    pass

class Other(Root):
    def take(self, value):
        return ("other", value)

class Both(Child, Other):
    pass

def take(obj, value):
    return super(Child, obj).take(value)

def bound(obj, value):
    return super(Child, obj).take(obj, value)

obj = Child()
item = []
for i in range(3):
    print(take(obj, item) is item, take(Both(), i))
try:
    take(obj, None)
except ValueError as error:
    print(str(error))
print(bound(Child, 7))
original = Root.take
Root.take = staticmethod(lambda value: ("static", value))
print(take(obj, 8))
Root.take = original
print(take(obj, item) is item)
Child.__bases__ = (Other,)
print(take(obj, 9))
Child.__bases__ = (Root,)
print(take(obj, item) is item)
del Root.take
try:
    take(obj, item)
except AttributeError:
    print("removed")
''',
    'checked_keywords': '''\
"""Literal pack and super call rewrites preserve lookup, values and exceptional exits."""
import gc

events = []

class Base:
    def read(self, x, *, scale):
        return "old", x, scale

class Child(Base):
    pass

class Other(Base):
    def read(self, x, *, scale):
        return "other", x, scale

class Both(Child, Other):
    pass

def replacement(self, x, *, scale):
    return "new", x, scale

def mark(i):
    events.append(i)
    return i

def mutate():
    Base.read = replacement
    return mark(2)

def call(cls, obj):
    return super(cls, obj).read(mark(1), scale=mutate())

class Descriptor:
    def __get__(self, obj, owner):
        events.append("get")
        return bound

def bound(x, *, scale):
    return "descriptor", x, scale

child = Child()
print(call(Child, child), call(Child, child), call(Child, Both()))
Base.read = Descriptor()
print(call(Child, child), events)

def echo(a, **values):
    print(a is values["same"], list(values), values["later"])
    values["seen"] = True
    return values

def via(fn, item):
    return fn(item, **{"same": item, "later": (item := 23)})

token = []
first = via(echo, token)
second = via(echo, token)
print(first is second, first["same"] is token)

class Held:
    live = 0
    def __init__(self):
        Held.live += 1
    def __del__(self):
        Held.live -= 1

def fail():
    raise ValueError("argument")

def attempt(fn):
    return fn(**{"one": Held(), "two": fail()})

try:
    attempt(echo)
except ValueError as error:
    print(str(error))
gc.collect()
print(Held.live)
''',
    'container_lookup': '''\
class Scores(list):
    def append(self, value):
        super().append(value + 1)

class Labels(set):
    def add(self, value):
        super().add(value + 1)

class Frozen(frozenset):
    def includes(self, value):
        return super().__contains__(value)

class Middle(Scores):
    pass

class Leaf(Middle):
    pass

scores = Leaf()
scores.append(1)
super(Scores, scores).append(4)
saved = super(Scores, scores).append
saved(6)
labels = Labels()
labels.add(1)
super(Labels, labels).add(4)
print(list(scores), sorted(labels), Frozen([3]).includes(3))

class Root:
    def read(self, n):
        return n
    @staticmethod
    def multiply(n):
        return n * 2
    @classmethod
    def owner(cls):
        return cls.__name__

class Branch(Root):
    pass

def invalid(i):
    if i == 0:
        return super(Branch, Branch).read()
    if i == 1:
        return super(Branch, Branch).owner(3)
    if i == 2:
        return super(Branch, Branch()).multiply()
    return super(Scores, Scores).append(3)

for i in range(4):
    try:
        invalid(i)
    except TypeError as error:
        print(error)
''',
    'explicit_lookup': '''\
events = []

def record(label, value):
    events.append(label)
    return value

class Field:
    def __get__(self, obj, owner):
        events.append("get " + owner.__name__)
        return obj.read

class Fails:
    def __get__(self, obj, owner):
        raise LookupError("descriptor")

class Base:
    field = Field()
    fails = Fails()

    def read(self, n):
        return n + 1

    def identity(self):
        return self

    @staticmethod
    def multiply(n):
        return 2 * n

    @classmethod
    def owner(cls):
        return cls.__name__

class Row(Base):
    def read(self, n):
        return n + 10

class Next(Base):
    def read(self, n):
        return n + 100

class Both(Row, Next):
    pass

def read_after(start, obj, value):
    return super(start, obj).read(value)

def read_row(obj, value):
    return super(Row, obj).read(value)

def as_value(obj):
    proxy = super(Row, obj)
    return proxy.__self__ is obj and proxy.__thisclass__ is Row

def shadow(super, obj):
    return super(Row, obj).read(4)

def changed(self, n):
    return n + 1000

def rebind():
    Base.read = changed
    return record("arg", 3)

def mutate(row):
    return super(record("class", Row), record("object", row)).read(rebind())

row = Row()
both = Both()
print(read_after(Row, row, 2), read_after(Row, both, 2), read_after(Next, both, 2))
print(read_row(row, 2), read_row(both, 2))
print(super(Row, row).identity() is row, as_value(row), shadow(lambda cls, obj: obj, row))
print(super(Row, both).owner(), super(Row, Both).owner(), super(Row, both).multiply(4))
print(super(Row, row).field(record("bound", 1)), events)
print(mutate(row), read_after(Row, row, 3), read_row(row, 3), events)
try:
    super(Row, row).fails(record("unexpected", 1))
except LookupError as error:
    print(str(error))
try:
    super(Row, Base()).read(record("unexpected", 2))
except TypeError:
    print("wrong receiver")
try:
    super(Row, both).missing(record("unexpected", 3))
except AttributeError:
    print("missing")
print(events)
''',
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
    'proxy_members': '''\
class Parent:
    def read(self): return 1

class Child(Parent):
    def fields(self):
        print(super().__thisclass__ is Child, super().__self__ is self,
              super().__self_class__ is type(self), super().__class__ is super)
        print(type(super().__thisclass__()) is Child)

    @classmethod
    def owners(cls):
        print(super().__self__ is cls, super(Child, cls).__self_class__ is cls)

    def unbound(self):
        for proxy in (super(Child), super(Child, None)):
            print(proxy.__thisclass__ is Child, proxy.__self__ is None,
                  proxy.__self_class__ is None, proxy.__class__ is super)
        print(super(Child, None).__thisclass__ is Child)
        try:
            super(Child, None).read()
        except AttributeError as error:
            print(error)
        try:
            print(super(Child, Parent()).__class__)
        except TypeError:
            print("invalid receiver")

class Leaf(Child): pass

leaf = Leaf()
leaf.fields()
Leaf.owners()
leaf.unbound()

class Field:
    def __get__(self, obj, owner):
        return (obj is leaf, owner.__name__)

class Fails:
    def __get__(self, obj, owner):
        raise AttributeError("from descriptor")

saved = super(Child, leaf)
Parent.__self__ = Field()
Parent.__thisclass__ = "shadow"
Parent.__self_class__ = Fails()
print(saved.__self__, saved.__thisclass__, saved.read())
print(object.__getattribute__(saved, "__thisclass__") is Child,
      object.__getattribute__(saved, "__self__") is leaf,
      object.__getattribute__(saved, "__self_class__") is Leaf)
bound = saved.read
def replacement(self):
    return (self is leaf, 2)
Parent.read = replacement
print(bound(), saved.read())
for name in ("__self__", "__thisclass__", "__self_class__"):
    try:
        setattr(saved, name, None)
    except AttributeError as error:
        print(name, "set", error)
    try:
        delattr(saved, name)
    except AttributeError as error:
        print(name, "delete", error)
try:
    object.__getattribute__(saved, "__dict__")
except AttributeError:
    print("no proxy dict")
print(saved.read())
try:
    print(saved.__self_class__)
except AttributeError as error:
    print(error)

class Base:
    __class__ = "ignored"
    __thisclass__ = "base"

class Derived(Base):
    def show(self):
        print(super().__class__ is super, super().__thisclass__)

Derived().show()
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
    'local_explicit_start': '''\
class Root:
    def read(self): return 10
    @classmethod
    def owner(cls): return ("root", cls.__name__)

class Middle(Root):
    def read(self): return 20
    @classmethod
    def owner(cls): return ("middle", cls.__name__)

def make():
    class Local(Middle):
        def values(self):
            return super(Middle, self).read(), super().read()

        @classmethod
        def owners(cls):
            return super(Middle, cls).owner(), super().owner()
    return Local()

obj = make()
print(obj.values(), obj.owners())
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


def test_explicit_super_uses_the_live_mro_without_allocating_a_proxy(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from tests.owned_ir_validation import verify_ir_text

    source = tmp_path / "lookup.py"
    source.write_text(_PROGRAMS["explicit_lookup"], encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], text=True, capture_output=True, timeout=15)
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.splitlines() == [
        "3 102 3",
        "3 102",
        "True True 14",
        "Both Both 8",
        "11 ['get Row', 'bound']",
        "4 1003 1003 ['get Row', 'bound', 'class', 'object', 'arg']",
        "descriptor",
        "wrong receiver",
        "missing",
        "['get Row', 'bound', 'class', 'object', 'arg']",
    ]
    output = tmp_path / "lookup.ll"
    compile_python(str(source), str(output), backend="self", emit_llvm_only=True)
    text = output.read_text()
    verify_ir_text(text)

    def body(name):
        match = re.search(r"^define [^\n]*@user_lookup_" + name + r"\(.*?^}", text, re.M | re.S)
        assert match is not None
        return match.group()

    plain = body("read_after")
    assert plain.count("@py_super_method(") == 1
    assert plain.count("@py_obj_call_vector_borrowed_roots(") == 1
    for allocation in ("py_super_new", "py_obj_load_method", "py_tuple_new", "py_tuple_from_owned_roots"):
        assert "@" + allocation + "(" not in plain
    known = body("read_row")
    assert known.count("@py_super_method(") == 1
    assert "@user_lookup_Base_read_method_native_adapter" in known
    assert known.index("@py_super_method(") < known.index("@user_lookup_Base_read(")
    assert known.count("@py_obj_call_vector_borrowed_roots(") == 1
    assert "@py_super_new(" not in known
    assert "@user_lookup_Base_read(" not in plain
    assert "@py_super_new(" in body("as_value")
    assert "@py_super_method(" not in body("shadow")
    mutation = body("mutate")
    assert mutation.count("@user_lookup_record(") == 2
    assert mutation.rindex("@user_lookup_record(") < mutation.index("@py_super_method(")
    assert mutation.index("@py_super_method(") < mutation.index("@user_lookup_rebind(")
    assert mutation.index("@user_lookup_rebind(") < mutation.index("@py_obj_call_vector_borrowed_roots(")


def test_container_super_calls_preserve_bound_and_unbound_contracts(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from tests.owned_ir_validation import verify_ir_text

    source = tmp_path / "containers.py"
    source.write_text(_PROGRAMS["container_lookup"], encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], text=True, capture_output=True, timeout=15)
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.splitlines() == [
        "[2, 4, 6] [2, 4] True",
        "Root.read() missing 2 required positional arguments: 'self' and 'n'",
        "Root.owner() takes 1 positional argument but 2 were given",
        "Root.multiply() missing 1 required positional argument: 'n'",
        "descriptor 'append' for 'list' objects doesn't apply to a 'int' object",
    ]
    output = tmp_path / "containers.ll"
    compile_python(str(source), str(output), backend="self", emit_llvm_only=True)
    text = output.read_text()
    verify_ir_text(text)
    for method in ("Scores_append", "Labels_add", "Frozen_includes"):
        body = re.search(r"^define [^\n]*@user_containers_" + method + r"\(.*?^}", text, re.M | re.S)
        assert body is not None
        assert "@py_super_method(" in body.group()
        assert "@py_obj_call_vector_borrowed_roots(" in body.group()


@pytest.mark.parametrize("index", [2, 3, 4, 12, -1])
def test_super_only_splits_a_builtin_method_after_live_lookup(index):
    """Execute the real MRO search with recorded namespace and owner operations."""
    from pcc.runtime.py import py_abi_constants as abi
    from tests.python.runtime_body_model import load_functions

    receiver, source, start, middle, builtin = (object() for _ in range(5))
    mro = (start, source, middle, builtin)
    member, wrapped, override = (object() for _ in range(3))
    owned, bound, released, searched = [], [], [], []
    attrs = {}
    records = {}
    if index < 0:
        attrs[builtin] = {"action": member}  # str's and the numbers' own attributes

    def read(obj, offset):
        if offset == abi.PYCLASSOBJECT_N_MRO_OFFSET:
            assert obj is start
            return len(mro)
        assert offset == abi.PYOBJECTHEADER_TYPE_TAG_OFFSET
        return abi.PY_TYPE_FUNC

    def bind(function, obj, name):
        bound.append((function, obj, name))
        return wrapped

    def entries(owner, create):
        searched.append(owner)
        return attrs.get(owner)

    ns = {
        "null": lambda: None, "ptr_is_null": lambda x: x is None,
        "ptr_eq": lambda x, y: x is y, "cstr": lambda x: x,
        "is_tagged_int": lambda x: False, "_strs_eq": lambda a, b: a == b,
        "store_ptr": lambda slot, offset, value: slot.__setitem__(0, value),
        "_super_own_function": lambda *args: None, "_super_c_start": lambda *args: None,
        "_super_start_type": lambda obj, cls: start, "_ptr_is_class": lambda obj: obj in mro,
        "_special_native_instance": lambda obj: obj is receiver, "_class_attr_cache_epoch": lambda: 1,
        "_ATTR_RES_SUPER_MEMBER": 14, "ptr_to_int": lambda value: value, "_attr_res_hold": lambda found: found,
        "_attr_res_find": lambda place, name, kind: records.get((place, name, kind)),
        "_attr_res_store": lambda place, name, kind, value, epoch: records.__setitem__((place, name, kind), value),
        "load_i32": read, "load_ptr": lambda obj, offset: mro,
        "ptr_add": lambda items, offset: start if items is receiver else items[offset // abi.C_POINTER_SIZE],
        "pcc_gc_load_ptr": lambda obj, value: value, "global_load_ptr": lambda name: None,
        "pcc_cached_name_key": lambda name: name, "py_err_occurred": lambda: False,
        "py_class_attrs_dict": entries, "py_dict_get": lambda mapping, key: mapping.get(key),
        "_builtin_base_names": lambda cls: ("action",) if cls is builtin else None,
        "_names_contain": lambda table, name: name in table,
        "py_builtin_type_class_tag": lambda cls: abi.PY_TYPE_STR if cls is builtin and index < 0 else -1,
        "_builtin_namespace_index": lambda cls: index,
        "_builtin_namespace_get": lambda kind, name: member, "_function_binds_instance": lambda fn: True,
        "py_instance_bind_method": bind, "py_incref": owned.append, "py_decref": released.append,
    }
    module = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_class_members.py"
    load_functions(module, {"py_super_method", "py_super_getattr", "_super_lookup", "_super_mro_index",
                            "_super_known_member", "_super_place", "_keeps_builtin_value"},
                   ns, local_helpers=False)
    slot = [None]
    assert ns["py_super_method"](source, receiver, "action", None, slot) is member
    assert slot == [receiver] and owned == [receiver] and not bound and not released
    # The next call from the same class answers without a search, for its own instance.
    assert searched == [middle, builtin] and list(records.values()) == [member]
    assert ns["py_super_method"](source, receiver, "action", None, slot) is member
    assert slot == [receiver] and owned == [receiver, receiver] and searched == [middle, builtin]
    owned.pop()
    # super(source, cls) binds nothing and leaves no record.
    assert ns["py_super_method"](source, start, "action", None, slot) is member
    assert slot == [None] and owned == [receiver] and not bound and len(records) == 1
    assert ns["py_super_getattr"](start, source, receiver, "action") is wrapped
    assert bound == [(member, receiver, "action")] and released == [member]
    attrs[middle] = {"action": override}
    records.clear()  # a class changed
    assert ns["py_super_method"](source, receiver, "action", None, slot) is wrapped
    assert slot == [None] and owned == [receiver]
    assert bound[-1] == (override, receiver, "action") and released == [member, override] and not records


@pytest.mark.parametrize("stop", [None, 0, 1, 2, "unbound"])
def test_proxy_operands_are_physical_slots_and_release_partial_reads(stop):
    from tests.python.runtime_body_model import load_functions

    memory = {}
    frames = []
    loaded, released = [], []
    operands = [object(), object(), object()]
    receiver, result = object(), object()
    addresses = iter([100, 200])

    def read(proxy, index, address):
        assert proxy is receiver and frames == [100, 200]
        if index == stop:
            return -1
        if stop == "unbound" and index == 1:
            return 0
        memory[address] = operands[index]
        loaded.append(operands[index])
        return 0

    def resolve(start, owner, obj, text):
        assert (owner, obj, start) == tuple(operands)
        assert text == "__new__"
        return result

    def release(address, value):
        assert value is None and frames == [100, 200]
        released.append(memory.pop(address))

    def leave(frame):
        assert frame == frames.pop()

    ns = {
        "C_POINTER_SIZE": 8, "stack_alloc": lambda n: next(addresses),
        "store_ptr": lambda p, n, value: memory.__setitem__(p + n, value),
        "load_ptr": lambda p, n: memory.get(p + n), "ptr_add": lambda p, n: p + n,
        "ptr_is_null": lambda p: int(p is None), "memset": lambda *args: None,
        "cstr": str, "_strs_eq": lambda a, b: int(a == b), "null": lambda: None,
        "py_obj_getattr_default": lambda obj, name: type(obj), "global_addr": str,
        "pcc_gc_frame_enter": lambda kind, addr: frames.append(addr), "pcc_gc_frame_leave": leave,
        "py_instance_load_stored_field": read, "pcc_gc_store_root": release,
        "py_err_occurred": lambda: 0, "py_super_getattr": resolve, "_super_raise_missing": lambda name: None,
        "pcc_gc_take_slot": lambda slot: memory.pop(slot, None),
    }
    source = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_class_members.py"
    load_functions(source, {"_super_proxy_getattr"}, ns, local_helpers=False)
    assert ns["_super_proxy_getattr"](receiver, "__class__") is type(receiver)
    assert ns["_super_proxy_getattr"](receiver, "__new__") is (result if stop is None else None)
    assert released == loaded[::-1] and not frames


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
